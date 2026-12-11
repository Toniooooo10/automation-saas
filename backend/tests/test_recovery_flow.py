from datetime import timedelta

from app import worker
from app.core.database import as_utc, utcnow
from app.core.security import sign
from app.messaging import emails
from app.messaging.emails import build_email
from app.models import AbandonedCart, Customer, EmailCampaign

from .conftest import shopify_post


def checkout(token="tok_1", email="jane@example.com", hours_ago=2.0, customer=True, **extra):
    when = (utcnow() - timedelta(hours=hours_ago)).isoformat()
    payload = {
        "id": 111,
        "token": token,
        "email": email,
        "abandoned_checkout_url": f"https://shop.example.com/checkouts/{token}/recover",
        "total_price": "129.99",
        "currency": "CAD",
        "created_at": when,
        "updated_at": when,
        "completed_at": None,
        "customer": {"id": 999, "email": email, "first_name": "Jane"} if customer else None,
        "line_items": [{"title": "Baptism Dress", "quantity": 1, "price": "129.99", "variant_title": "Size 2"}],
    }
    payload.update(extra)
    return payload


def order(token="tok_1", total="129.99", email="jane@example.com"):
    return {
        "id": 5001,
        "checkout_token": token,
        "email": email,
        "total_price": total,
        "created_at": utcnow().isoformat(),
        "customer": {"id": 999, "email": email, "orders_count": 1, "total_spent": total},
    }


# ---------- webhooks ----------


def test_webhook_rejects_bad_signature(client, db):
    resp = shopify_post(client, "checkouts/create", checkout(), secret="wrong")
    assert resp.status_code == 401
    assert db.query(AbandonedCart).count() == 0


def test_webhook_rejects_missing_signature(client):
    resp = client.post("/api/webhooks/shopify/checkouts/create", json=checkout())
    assert resp.status_code == 401


def test_webhook_rejects_oversized_body(client, db):
    payload = checkout()
    payload["note"] = "x" * 1_100_000
    resp = shopify_post(client, "checkouts/create", payload)
    assert resp.status_code == 413
    assert db.query(AbandonedCart).count() == 0


def test_security_headers_on_api_responses(client):
    resp = client.get("/")
    assert resp.headers["X-Content-Type-Options"] == "nosniff"
    assert resp.headers["X-Frame-Options"] == "DENY"


def test_guest_checkout_without_customer_object(client, db):
    resp = shopify_post(client, "checkouts/create", checkout(customer=False, email="Guest@Example.com"))
    assert resp.status_code == 200
    cart = db.query(AbandonedCart).one()
    assert cart.email == "guest@example.com"
    assert cart.customer.email == "guest@example.com"
    assert cart.next_email_at is not None


def test_checkout_without_email_is_scheduled_once_email_arrives(client, db):
    shopify_post(client, "checkouts/create", checkout(email=None, customer=False))
    cart = db.query(AbandonedCart).one()
    assert cart.email is None and cart.next_email_at is None

    shopify_post(client, "checkouts/update", checkout(email="late@example.com", customer=False))
    db.expire_all()
    cart = db.query(AbandonedCart).one()
    assert cart.email == "late@example.com"
    assert cart.next_email_at is not None


def test_duplicate_webhook_is_idempotent(client, db):
    for _ in range(3):
        assert shopify_post(client, "checkouts/create", checkout()).status_code == 200
    assert db.query(AbandonedCart).count() == 1
    assert db.query(Customer).count() == 1


def test_first_email_waits_for_delay(client, db, sent_emails):
    shopify_post(client, "checkouts/create", checkout(hours_ago=0.1))
    assert worker.run_once() == 0
    assert sent_emails == []


# ---------- worker + recovery ----------


def test_full_recovery_flow(client, db, sent_emails, auth_headers):
    shopify_post(client, "checkouts/create", checkout(hours_ago=2))

    assert worker.run_once() == 1
    assert len(sent_emails) == 1
    assert sent_emails[0].to == "jane@example.com"
    assert "Baptism Dress" in sent_emails[0].subject

    cart = db.query(AbandonedCart).one()
    assert cart.sequence_step == 1
    # Email 2 is 24h after abandonment, or 23h (the configured gap) after email 1 if that went out late.
    assert as_utc(cart.next_email_at) - as_utc(cart.abandoned_at) >= timedelta(hours=24)
    campaign = db.query(EmailCampaign).one()
    assert campaign.status == "sent"

    # Running again does not resend.
    assert worker.run_once() == 0

    resp = shopify_post(client, "orders/create", order(total="119.99"))
    assert resp.json()["attributed_flow"] == "abandoned_cart"

    db.expire_all()
    cart = db.query(AbandonedCart).one()
    assert cart.recovered and cart.completed_at is not None and cart.next_email_at is None
    assert float(cart.recovered_amount) == 119.99
    assert db.query(EmailCampaign).one().converted is True

    stats = client.get("/api/stats", headers=auth_headers).json()
    assert stats["carts_emailed"] == 1
    assert stats["carts_recovered"] == 1
    assert stats["recovery_rate"] == 100.0
    assert stats["revenue_recovered"] == 119.99


def test_order_before_any_email_is_not_counted_as_recovered(client, db, sent_emails):
    shopify_post(client, "checkouts/create", checkout(hours_ago=0.1))
    shopify_post(client, "orders/create", order())
    cart = db.query(AbandonedCart).one()
    assert cart.completed_at is not None
    assert cart.recovered is False
    assert worker.run_once() == 0


def test_completed_checkout_update_stops_sequence(client, db, sent_emails):
    shopify_post(client, "checkouts/create", checkout(hours_ago=2))
    shopify_post(client, "checkouts/update", checkout(hours_ago=2, completed_at=utcnow().isoformat()))
    assert worker.run_once() == 0


def test_late_worker_keeps_spacing_between_emails(client, db, sent_emails):
    # Abandoned 30h ago: emails 1 and 2 are both overdue, but only one goes out now.
    shopify_post(client, "checkouts/create", checkout(hours_ago=30))
    assert worker.run_once() == 1
    cart = db.query(AbandonedCart).one()
    assert cart.sequence_step == 1
    assert as_utc(cart.next_email_at) >= utcnow() + timedelta(hours=22)


def test_sequence_stops_after_last_email(client, db, sent_emails):
    shopify_post(client, "checkouts/create", checkout(hours_ago=2))
    for _ in range(3):
        cart = db.query(AbandonedCart).one()
        cart.next_email_at = utcnow() - timedelta(minutes=1)
        db.commit()
        assert worker.run_once() == 1
        db.expire_all()
    cart = db.query(AbandonedCart).one()
    assert cart.sequence_step == 3
    assert cart.next_email_at is None
    assert "Last chance" in sent_emails[-1].subject
    assert worker.run_once() == 0


def test_old_carts_are_never_emailed(client, db, sent_emails):
    shopify_post(client, "checkouts/create", checkout(hours_ago=24 * 30))
    assert worker.run_once() == 0
    assert db.query(AbandonedCart).one().next_email_at is None


def test_failed_send_is_recorded(client, db, monkeypatch):
    def boom(email, campaign_id=None):
        raise RuntimeError("SendGrid 401: bad key")

    monkeypatch.setattr(emails, "send_email", boom)
    shopify_post(client, "checkouts/create", checkout(hours_ago=2))
    assert worker.run_once() == 1
    campaign = db.query(EmailCampaign).one()
    assert campaign.status == "failed" and "401" in campaign.error


# ---------- unsubscribe + tracking ----------


def test_unsubscribe_stops_emails(client, db, sent_emails):
    shopify_post(client, "checkouts/create", checkout(hours_ago=2))
    customer = db.query(Customer).one()
    token = sign({"u": customer.id}, "unsubscribe")

    # Viewing the page (e.g. a link scanner) must not unsubscribe.
    assert client.get(f"/unsubscribe/{token}").status_code == 200
    db.expire_all()
    assert db.query(Customer).one().unsubscribed is False

    assert client.post(f"/unsubscribe/{token}").status_code == 200
    db.expire_all()
    assert db.query(Customer).one().unsubscribed is True

    assert worker.run_once() == 0
    assert sent_emails == []


def test_unsubscribe_rejects_forged_token(client, db):
    shopify_post(client, "checkouts/create", checkout())
    forged = sign({"u": 1}, "click")  # right shape, wrong purpose
    assert client.post(f"/unsubscribe/{forged}").status_code == 404
    assert client.post("/unsubscribe/garbage").status_code == 404


def test_click_tracking_redirects_to_checkout(client, db, sent_emails):
    shopify_post(client, "checkouts/create", checkout(hours_ago=2))
    worker.run_once()
    campaign = db.query(EmailCampaign).one()
    resp = client.get(f"/t/c/{sign({'c': campaign.id}, 'click')}", follow_redirects=False)
    assert resp.status_code == 302
    assert resp.headers["location"] == "https://shop.example.com/checkouts/tok_1/recover"
    db.expire_all()
    assert db.query(EmailCampaign).one().clicked is True


def test_open_pixel(client, db, sent_emails):
    shopify_post(client, "checkouts/create", checkout(hours_ago=2))
    worker.run_once()
    campaign = db.query(EmailCampaign).one()
    resp = client.get(f"/t/o/{sign({'c': campaign.id}, 'open')}")
    assert resp.headers["content-type"] == "image/gif"
    db.expire_all()
    assert db.query(EmailCampaign).one().opened is True


def test_email_content_is_compliant_and_escaped(client, db):
    payload = checkout(hours_ago=2)
    payload["line_items"][0]["title"] = "<script>alert(1)</script>"
    shopify_post(client, "checkouts/create", payload)
    cart = db.query(AbandonedCart).one()
    campaign = EmailCampaign(abandoned_cart_id=cart.id, email_sequence_number=1)
    db.add(campaign)
    db.commit()
    email = build_email(cart, campaign, 1)
    assert "<script>" not in email.html
    assert "1 Main St, Toronto, ON" in email.html and "1 Main St, Toronto, ON" in email.text
    assert "/unsubscribe/" in email.html and "/unsubscribe/" in email.text
    assert "Hi Jane," in email.text


# ---------- auth ----------


def test_dashboard_requires_auth(client):
    for path in ("/api/customers", "/api/abandoned-carts", "/api/stats"):
        assert client.get(path).status_code == 401
        assert client.get(path, headers={"Authorization": "Bearer forged.token"}).status_code == 401


def test_login(client, auth_headers):
    assert client.post("/api/auth/login", json={"password": "nope"}).status_code == 401
    assert client.get("/api/customers", headers=auth_headers).status_code == 200


def test_login_rate_limited(client):
    for _ in range(10):
        client.post("/api/auth/login", json={"password": "nope"})
    resp = client.post("/api/auth/login", json={"password": "correct-horse-battery"})
    assert resp.status_code == 429


def test_dashboard_lists_carts(client, db, auth_headers):
    shopify_post(client, "checkouts/create", checkout(hours_ago=2))
    carts = client.get("/api/abandoned-carts", headers=auth_headers).json()
    assert len(carts) == 1
    assert carts[0]["status"] == "waiting"
    assert carts[0]["email"] == "jane@example.com"


def test_health(client):
    assert client.get("/health").json()["database"] == "connected"


# ---------- GDPR ----------


def test_customer_redact(client, db):
    shopify_post(client, "checkouts/create", checkout(hours_ago=2))
    resp = shopify_post(client, "customers/redact", {"customer": {"id": 999, "email": "jane@example.com"}})
    assert resp.status_code == 200
    db.expire_all()
    assert db.query(Customer).count() == 0
    cart = db.query(AbandonedCart).one()
    assert cart.email is None and cart.next_email_at is None
