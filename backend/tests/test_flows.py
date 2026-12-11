from datetime import UTC, datetime, timedelta

import pytest

from app import worker
from app.core.database import SessionLocal, as_utc, set_clock, to_local
from app.flows import engine, scans
from app.flows.seasonal import calendar, easter
from app.models import Customer, EmailCampaign, FlowEnrollment, Order

from .conftest import shopify_post

# 15:00 UTC = 10:00 in Toronto: inside the send window.
T0 = datetime(2026, 6, 10, 15, 0, tzinfo=UTC)


@pytest.fixture(autouse=True)
def frozen_clock():
    set_clock(T0)
    yield
    set_clock(None)


def at(dt: datetime) -> None:
    set_clock(dt)


def order_payload(
    oid=1, email="ana@example.com", total="150.00", when=T0, checkout_token=None, title="Ivory Lace Communion Dress"
):
    return {
        "id": oid,
        "name": f"#{1000 + oid}",
        "email": email,
        "total_price": total,
        "currency": "CAD",
        "created_at": when.isoformat(),
        "checkout_token": checkout_token,
        "order_status_url": "https://shop.example.com/orders/abc",
        "customer": {"id": 500 + oid, "email": email, "first_name": "Ana"},
        "line_items": [{"title": title, "quantity": 1, "price": total}],
    }


def signup(client, email="new@example.com", state="subscribed"):
    return shopify_post(
        client,
        "customers/create",
        {"id": 77, "email": email, "first_name": "Nina", "email_marketing_consent": {"state": state}},
    )


def subjects(outbox):
    return [e.subject for e in outbox]


# ---------- post-purchase ----------


def test_order_is_stored_and_starts_post_purchase(client, db):
    resp = shopify_post(client, "orders/create", order_payload())
    assert resp.status_code == 200
    order = db.query(Order).one()
    assert float(order.total_price) == 150.0 and order.order_number == "#1001"
    customer = db.query(Customer).one()
    assert customer.orders_count == 1 and float(customer.total_spent) == 150.0
    assert as_utc(customer.last_order_at) == T0
    en = db.query(FlowEnrollment).one()
    assert en.flow_key == "post_purchase" and as_utc(en.next_run_at) == T0 + timedelta(days=1)

    # Shopify retries: no duplicate order or enrollment.
    shopify_post(client, "orders/create", order_payload())
    assert db.query(Order).count() == 1 and db.query(FlowEnrollment).count() == 1


def test_post_purchase_sequence(client, db, sent_emails):
    shopify_post(client, "orders/create", order_payload())
    assert worker.run_once() == 0

    at(T0 + timedelta(days=1))
    assert worker.run_once() == 1
    assert sent_emails[-1].subject == "Thank you for your order, Ana"
    assert "Ivory Lace Communion Dress" in sent_emails[-1].text

    at(T0 + timedelta(days=10))
    worker.run_once()
    assert sent_emails[-1].subject == "How did we do?"

    at(T0 + timedelta(days=21))
    worker.run_once()
    assert sent_emails[-1].subject == "Complete the look"
    db.expire_all()
    assert db.query(FlowEnrollment).one().status == "completed"
    assert len(sent_emails) == 3


def test_back_to_back_orders_get_one_thank_you_series(client, db):
    shopify_post(client, "orders/create", order_payload(oid=1))
    shopify_post(client, "orders/create", order_payload(oid=2, when=T0 + timedelta(hours=2)))
    assert db.query(FlowEnrollment).filter_by(flow_key="post_purchase").count() == 1


# ---------- welcome ----------


def test_welcome_series_for_subscribers(client, db, sent_emails):
    signup(client)
    assert worker.run_once() == 1
    assert sent_emails[0].subject.startswith("Welcome to")
    at(T0 + timedelta(days=2))
    worker.run_once()
    assert sent_emails[-1].subject == "How to find the perfect fit"


def test_no_welcome_without_consent(client, db, sent_emails):
    signup(client, state="not_subscribed")
    assert db.query(FlowEnrollment).count() == 0
    assert worker.run_once() == 0


def test_subscribing_later_starts_welcome_once(client, db):
    signup(client, state="not_subscribed")
    shopify_post(
        client,
        "customers/update",
        {"id": 77, "email": "new@example.com", "email_marketing_consent": {"state": "subscribed"}},
    )
    shopify_post(
        client,
        "customers/update",
        {"id": 77, "email": "new@example.com", "email_marketing_consent": {"state": "subscribed"}},
    )
    assert db.query(FlowEnrollment).filter_by(flow_key="welcome").count() == 1


def test_shopify_unsubscribe_is_honoured(client, db):
    signup(client)
    shopify_post(
        client,
        "customers/update",
        {"id": 77, "email": "new@example.com", "email_marketing_consent": {"state": "unsubscribed"}},
    )
    db.expire_all()
    assert db.query(Customer).one().unsubscribed is True


def test_ordering_exits_welcome(client, db, sent_emails):
    signup(client)
    worker.run_once()
    shopify_post(client, "orders/create", order_payload(email="new@example.com"))
    welcome = db.query(FlowEnrollment).filter_by(flow_key="welcome").one()
    assert welcome.status == "exited" and welcome.exit_reason == "ordered"


# ---------- timing rules ----------


def test_quiet_hours_hold_email_until_morning(client, db, sent_emails):
    night = datetime(2026, 6, 10, 7, 0, tzinfo=UTC)  # 03:00 Toronto
    at(night)
    signup(client)
    assert worker.run_once() == 0
    en = db.query(FlowEnrollment).one()
    assert to_local(en.next_run_at).hour == 8
    at(as_utc(en.next_run_at))
    assert worker.run_once() == 1


def test_frequency_cap_spaces_out_emails(client, db, sent_emails):
    signup(client)
    worker.run_once()  # welcome email 1
    customer = db.query(Customer).one()
    # Another flow wants to email them an hour later.
    at(T0 + timedelta(hours=1))
    with SessionLocal() as s:
        engine.enroll(s, "seasonal", s.get(Customer, customer.id), "christmas:2026", {"campaign": "christmas"})
        s.commit()
    assert worker.run_once() == 0
    seasonal = db.query(FlowEnrollment).filter_by(flow_key="seasonal").one()
    assert as_utc(seasonal.next_run_at) >= T0 + timedelta(hours=20)


def test_unsubscribed_customer_is_dropped_at_send_time(client, db, sent_emails):
    shopify_post(client, "orders/create", order_payload())
    c = db.query(Customer).one()
    c.unsubscribed = True
    db.commit()
    at(T0 + timedelta(days=1))
    assert worker.run_once() == 0
    db.expire_all()
    en = db.query(FlowEnrollment).one()
    assert en.status == "exited" and en.exit_reason == "unsubscribed"


def test_disabling_flow_cancels_scheduled_emails(client, db, sent_emails, auth_headers):
    shopify_post(client, "orders/create", order_payload())
    resp = client.post("/api/flows/post_purchase", json={"enabled": False}, headers=auth_headers)
    assert resp.status_code == 200
    db.expire_all()
    assert db.query(FlowEnrollment).one().status == "exited"
    shopify_post(client, "orders/create", order_payload(oid=2, email="b@example.com"))
    assert db.query(FlowEnrollment).count() == 1


# ---------- win-back ----------


def test_winback_scan(client, db, sent_emails):
    shopify_post(
        client, "orders/create", order_payload(oid=1, email="lapsed@example.com", when=T0 - timedelta(days=125))
    )
    shopify_post(
        client, "orders/create", order_payload(oid=2, email="ancient@example.com", when=T0 - timedelta(days=400))
    )
    shopify_post(
        client, "orders/create", order_payload(oid=3, email="recent@example.com", when=T0 - timedelta(days=20))
    )
    with SessionLocal() as s:
        assert scans.run_winback_scan(s, T0) == 1
        assert scans.run_winback_scan(s, T0) == 0  # never twice for the same lapse
    en = db.query(FlowEnrollment).filter_by(flow_key="win_back").one()
    assert en.customer.email == "lapsed@example.com"
    worker.run_once()
    assert any(s.startswith("We miss you") for s in subjects(sent_emails))

    # They come back: the come-back offer is cancelled.
    shopify_post(client, "orders/create", order_payload(oid=4, email="lapsed@example.com", when=T0 + timedelta(days=1)))
    db.expire_all()
    en = db.query(FlowEnrollment).filter_by(flow_key="win_back").one()
    assert en.status == "exited" and en.exit_reason == "ordered"


# ---------- seasonal ----------


def test_easter_dates():
    assert [easter(y).isoformat() for y in (2025, 2026, 2027)] == ["2025-04-20", "2026-04-05", "2027-03-28"]


def test_calendar_rolls_to_next_year():
    first = calendar(datetime(2026, 12, 11).date())[0]
    assert first[0].key == "first_communion" and first[1].isoformat() == "2027-02-01"


def test_seasonal_scan_targets_only_marketable_customers(client, db, sent_emails):
    send_day = datetime(2027, 2, 2, 15, 0, tzinfo=UTC)
    shopify_post(
        client, "orders/create", order_payload(oid=1, email="buyer@example.com", when=send_day - timedelta(days=200))
    )
    signup(client, email="subscriber@example.com")
    shopify_post(
        client,
        "customers/create",
        {"id": 90, "email": "lead@example.com", "email_marketing_consent": {"state": "not_subscribed"}},
    )
    signup(client, email="gone@example.com")
    db.query(Customer).filter_by(email="gone@example.com").one().unsubscribed = True
    db.commit()

    at(send_day)
    with SessionLocal() as s:
        assert scans.run_seasonal_scan(s, send_day) == 2
        assert scans.run_seasonal_scan(s, send_day) == 0
    keys = {e.customer.email for e in db.query(FlowEnrollment).filter_by(flow_key="seasonal")}
    assert keys == {"buyer@example.com", "subscriber@example.com"}


# ---------- attribution ----------


def test_click_attribution_window(client, db, sent_emails):
    signup(client)
    worker.run_once()
    campaign = db.query(EmailCampaign).one()
    campaign.clicked, campaign.clicked_at = True, T0 + timedelta(hours=1)
    db.commit()

    shopify_post(client, "orders/create", order_payload(oid=1, email="new@example.com", when=T0 + timedelta(days=2)))
    shopify_post(client, "orders/create", order_payload(oid=2, email="new@example.com", when=T0 + timedelta(days=9)))
    first, second = db.query(Order).order_by(Order.id).all()
    assert first.attributed_flow == "welcome" and first.attributed_campaign_id == campaign.id
    assert second.attributed_flow is None


# ---------- daily summary ----------


def test_daily_summary_sent_once_per_day(client, db, sent_emails, monkeypatch):
    from app.core.config import settings

    monkeypatch.setattr(settings, "OWNER_EMAIL", "owner@example.com")
    yesterday = datetime(2026, 6, 9, 16, 0, tzinfo=UTC)
    shopify_post(client, "orders/create", order_payload(oid=1, total="100.00", when=yesterday))
    shopify_post(client, "orders/create", order_payload(oid=2, email="b@example.com", total="50.00", when=yesterday))
    early = datetime(2026, 6, 10, 9, 0, tzinfo=UTC)  # 05:00 Toronto, before 07:00
    with SessionLocal() as s:
        assert scans.run_daily_summary(s, early) is False
        assert scans.run_daily_summary(s, T0) is True
        assert scans.run_daily_summary(s, T0 + timedelta(hours=1)) is False
    summary = [e for e in sent_emails if e.to == "owner@example.com"]
    assert len(summary) == 1
    assert "$150.00 CAD" in summary[0].subject
    assert "2 orders" in summary[0].text


# ---------- dashboard API ----------


def test_previews_render_for_every_step(client, auth_headers):
    flows = client.get("/api/flows", headers=auth_headers).json()
    assert {f["key"] for f in flows} >= {
        "abandoned_cart",
        "welcome",
        "post_purchase",
        "win_back",
        "seasonal",
        "daily_summary",
    }
    for f in flows:
        for step in f["steps"]:
            r = client.get(f"/api/flows/{f['key']}/preview/{step['number']}", headers=auth_headers)
            assert r.status_code == 200, (f["key"], step)
            body = r.json()
            assert body["subject"] and "<html" in body["html"] and "Unsubscribe" in body["html"]
    for key in ("christmas", "easter", "first_communion", "baptism", "back_to_church"):
        r = client.get(f"/api/flows/seasonal/preview/1?campaign={key}", headers=auth_headers)
        assert r.status_code == 200
    r = client.get("/api/flows/daily_summary/preview/1", headers=auth_headers)
    assert r.status_code == 200 and "Your day" in r.json()["html"]


def test_dashboard_endpoints(client, db, auth_headers, sent_emails):
    shopify_post(client, "orders/create", order_payload())
    signup(client)
    worker.run_once()
    for path in ("/api/overview", "/api/activity", "/api/flows", "/api/seasonal", "/api/segments", "/api/customers"):
        assert client.get(path, headers=auth_headers).status_code == 200, path
        assert client.get(path).status_code == 401, path
    overview = client.get("/api/overview?days=30", headers=auth_headers).json()
    assert overview["revenue"] == 150.0 and len(overview["series"]) == 30
    customers = client.get("/api/customers", headers=auth_headers).json()
    ana = next(c for c in customers if c["email"] == "ana@example.com")
    assert ana["lifecycle"] == "New customer" and "Communion buyer" in ana["segments"]


def test_demo_routes_hidden_outside_demo_mode(client, auth_headers):
    assert client.post("/api/demo/run-worker", headers=auth_headers).status_code == 404
    assert client.post("/api/auth/demo").status_code == 404
    assert client.get("/api/auth/config").json()["demo_mode"] is False


def test_redact_customer_with_orders_and_flows(client, db):
    shopify_post(client, "orders/create", order_payload())
    resp = shopify_post(client, "customers/redact", {"customer": {"id": 501, "email": "ana@example.com"}})
    assert resp.status_code == 200
    db.expire_all()
    assert db.query(Customer).count() == 0
    assert db.query(FlowEnrollment).count() == 0
    assert db.query(Order).one().email is None


# ---------- demo generator ----------


def test_demo_simulator_runs_the_real_engine():
    from app.demo.seed import seed

    set_clock(None)
    result = seed(days=6, history_days=20, quiet=True)
    assert result["orders"] > 0 and result["emails_sent"] > 0


def test_old_orders_arriving_late_get_no_thank_you(client, db):
    shopify_post(client, "orders/create", order_payload(when=T0 - timedelta(days=30)))
    assert db.query(Order).count() == 1
    assert db.query(FlowEnrollment).count() == 0
