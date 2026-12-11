"""Turning Shopify webhooks into customers, carts and orders, and starting the right flows."""

import logging
from datetime import datetime, timedelta
from decimal import Decimal, InvalidOperation

from sqlalchemy import or_
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.database import as_utc, utcnow
from app.flows import engine
from app.models import AbandonedCart, Customer, EmailCampaign, FlowEnrollment, Order

log = logging.getLogger(__name__)

POST_PURCHASE_MAX_ORDER_AGE = timedelta(days=2)


def parse_dt(value) -> datetime | None:
    if not value:
        return None
    try:
        return as_utc(datetime.fromisoformat(str(value).replace("Z", "+00:00")))
    except ValueError:
        return None


def to_decimal(value) -> Decimal:
    try:
        return Decimal(str(value)) if value not in (None, "") else Decimal("0")
    except InvalidOperation:
        return Decimal("0")


def _clean_email(value) -> str | None:
    email = (value or "").strip().lower()
    return email if "@" in email else None


def _line_items(data: dict) -> list[dict]:
    items = []
    for item in data.get("line_items") or []:
        items.append(
            {
                "title": item.get("title") or item.get("name") or "Item",
                "variant_title": item.get("variant_title"),
                "quantity": item.get("quantity") or 1,
                "price": str(item.get("price") or "0"),
                "product_id": item.get("product_id"),
                "variant_id": item.get("variant_id"),
            }
        )
    return items


def _apply_consent(customer: Customer, data: dict) -> None:
    """Shopify's marketing consent: "subscribed" opts in; "unsubscribed" is an opt-out we must honour."""
    state = (data.get("email_marketing_consent") or {}).get("state")
    legacy = data.get("accepts_marketing")
    if state == "subscribed" or legacy is True:
        customer.accepts_marketing = True
    elif state in ("not_subscribed", "unsubscribed", "redacted") or legacy is False:
        customer.accepts_marketing = False
    if state == "unsubscribed" and not customer.unsubscribed:
        customer.unsubscribed = True
        customer.unsubscribed_at = utcnow()


def get_or_create_customer(db: Session, email: str, data: dict | None) -> Customer:
    data = data or {}
    customer = db.query(Customer).filter(Customer.email == email).first()
    if customer is None:
        customer = Customer(email=email, total_spent=0, orders_count=0, accepts_marketing=False, unsubscribed=False)
        db.add(customer)
    shopify_id = data.get("id")
    if shopify_id and customer.shopify_customer_id is None:
        taken = db.query(Customer.id).filter(Customer.shopify_customer_id == shopify_id).first()
        if not taken:
            customer.shopify_customer_id = shopify_id
    customer.first_name = data.get("first_name") or customer.first_name
    customer.last_name = data.get("last_name") or customer.last_name
    if data.get("phone"):
        customer.phone = str(data["phone"])[:32]
    _apply_consent(customer, data)
    db.flush()
    return customer


def first_email_due(cart: AbandonedCart) -> datetime | None:
    delays = settings.email_delays
    if not delays or not cart.email or not cart.checkout_url or cart.abandoned_at is None:
        return None
    return as_utc(cart.abandoned_at) + timedelta(hours=delays[0])


def next_email_due(cart: AbandonedCart, steps_done: int, now: datetime | None = None) -> datetime | None:
    """When the email after `steps_done` is due. Keeps the configured spacing even if we are
    running late (e.g. the worker was down), so a customer never gets emails back to back."""
    delays = settings.email_delays
    if steps_done >= len(delays):
        return None
    planned = as_utc(cart.abandoned_at) + timedelta(hours=delays[steps_done])
    if steps_done == 0:
        return planned
    gap = timedelta(hours=delays[steps_done] - delays[steps_done - 1])
    return max(planned, (now or utcnow()) + gap)


def mark_completed(cart: AbandonedCart, when: datetime | None, amount=None) -> None:
    """An order was placed for this checkout. Stop emailing; credit recovery if we emailed first."""
    if cart.completed_at is not None:
        return
    when = when or utcnow()
    cart.completed_at = when
    cart.next_email_at = None
    sent = [c for c in cart.campaigns if c.status == "sent" and c.sent_at and as_utc(c.sent_at) <= when]
    if sent:
        cart.recovered = True
        cart.recovered_at = when
        cart.recovered_amount = to_decimal(amount) if amount is not None else cart.cart_total
        sent[-1].converted = True


def _upsert_checkout(db: Session, data: dict) -> AbandonedCart | None:
    token = data.get("token")
    if not token:
        return None

    cart = db.query(AbandonedCart).filter(AbandonedCart.checkout_token == token).with_for_update().first()
    if cart is None:
        cart = AbandonedCart(checkout_token=token, sequence_step=0, recovered=False)
        db.add(cart)

    customer_data = data.get("customer") or {}
    email = _clean_email(data.get("email")) or _clean_email(customer_data.get("email"))

    cart.shopify_checkout_id = data.get("id") or cart.shopify_checkout_id
    cart.checkout_url = data.get("abandoned_checkout_url") or cart.checkout_url
    cart.cart_total = to_decimal(data.get("total_price"))
    cart.currency = data.get("currency") or data.get("presentment_currency") or cart.currency or "CAD"
    cart.cart_items = _line_items(data)

    if email:
        cart.email = email
        if not customer_data.get("phone") and data.get("phone"):
            customer_data = {**customer_data, "phone": data.get("phone")}
        cart.customer = get_or_create_customer(db, email, customer_data)
        if data.get("buyer_accepts_marketing") is True and not cart.customer.unsubscribed:
            cart.customer.accepts_marketing = True

    completed_at = parse_dt(data.get("completed_at"))
    if completed_at:
        mark_completed(cart, completed_at, data.get("total_price"))
    elif cart.completed_at is None and cart.sequence_step == 0:
        # Still active: restart the clock from the latest activity.
        cart.abandoned_at = parse_dt(data.get("updated_at")) or parse_dt(data.get("created_at")) or utcnow()
        cart.next_email_at = first_email_due(cart)

    db.commit()
    return cart


def _retry_on_race(handler, db: Session, data: dict):
    """Shopify can deliver the same webhook twice at once. If two requests insert the same
    customer/checkout/order, the loser hits a unique constraint; retrying sees the winner's row."""
    try:
        return handler(db, data)
    except IntegrityError:
        db.rollback()
        return handler(db, data)


def upsert_checkout(db: Session, data: dict) -> AbandonedCart | None:
    """Handle checkouts/create and checkouts/update. Safe to call repeatedly (Shopify retries)."""
    return _retry_on_race(_upsert_checkout, db, data)


def _update_customer_stats(customer: Customer, order: Order, data: dict) -> None:
    payload = data.get("customer") or {}
    placed = as_utc(order.placed_at)
    if payload.get("orders_count") is not None:
        customer.orders_count = payload["orders_count"]
    else:
        customer.orders_count = (customer.orders_count or 0) + 1
    if payload.get("total_spent") is not None:
        customer.total_spent = to_decimal(payload["total_spent"])
    else:
        customer.total_spent = to_decimal(customer.total_spent) + to_decimal(order.total_price)
    if customer.first_order_at is None or placed < as_utc(customer.first_order_at):
        customer.first_order_at = placed
    if customer.last_order_at is None or placed > as_utc(customer.last_order_at):
        customer.last_order_at = placed


def _attribute(db: Session, order: Order, cart: AbandonedCart | None) -> None:
    """Credit the order to a flow: cart recovery first, otherwise the last email clicked within the window."""
    if cart is not None and cart.recovered:
        sent = [c for c in cart.campaigns if c.status == "sent"]
        order.attributed_flow = "abandoned_cart"
        order.attributed_campaign_id = sent[-1].id if sent else None
        return
    if order.customer_id is None:
        return
    placed = as_utc(order.placed_at)
    clicked = (
        db.query(EmailCampaign)
        .filter(
            EmailCampaign.customer_id == order.customer_id,
            EmailCampaign.clicked_at.is_not(None),
            EmailCampaign.clicked_at <= placed,
            EmailCampaign.clicked_at >= placed - timedelta(days=settings.ATTRIBUTION_DAYS),
        )
        .order_by(EmailCampaign.clicked_at.desc())
        .first()
    )
    if clicked is not None:
        order.attributed_flow = clicked.flow_key
        order.attributed_campaign_id = clicked.id
        clicked.converted = True


def record_order(db: Session, data: dict) -> Order | None:
    """Handle orders/create. Safe to call repeatedly (Shopify retries)."""
    return _retry_on_race(_record_order, db, data)


def _record_order(db: Session, data: dict) -> Order | None:
    """Store the order, complete its checkout, credit the flow that earned it,
    stop flows that end on purchase, and start the post-purchase flow. Safe to call repeatedly."""
    shopify_id = data.get("id")
    if shopify_id and db.query(Order.id).filter(Order.shopify_order_id == shopify_id).first():
        return db.query(Order).filter(Order.shopify_order_id == shopify_id).first()

    customer_data = data.get("customer") or {}
    email = _clean_email(data.get("email")) or _clean_email(customer_data.get("email"))
    customer = get_or_create_customer(db, email, customer_data) if email else None
    if customer is not None and data.get("buyer_accepts_marketing") is True and not customer.unsubscribed:
        customer.accepts_marketing = True

    placed = parse_dt(data.get("created_at")) or utcnow()
    order = Order(
        shopify_order_id=shopify_id,
        order_number=str(data.get("name") or data.get("order_number") or "") or None,
        customer_id=customer.id if customer else None,
        email=email,
        total_price=to_decimal(data.get("total_price")),
        currency=data.get("currency") or "CAD",
        line_items=_line_items(data),
        checkout_token=data.get("checkout_token"),
        order_status_url=data.get("order_status_url"),
        placed_at=placed,
        created_at=utcnow(),
    )
    db.add(order)

    cart = None
    if order.checkout_token:
        cart = (
            db.query(AbandonedCart)
            .filter(AbandonedCart.checkout_token == order.checkout_token)
            .with_for_update()
            .first()
        )
        if cart is not None:
            mark_completed(cart, placed, data.get("total_price"))
    db.flush()
    _attribute(db, order, cart)

    if customer is not None:
        _update_customer_stats(customer, order, data)
        engine.exit_on_order(db, customer.id, placed)
        # Only recent orders: an old order arriving late (retry, import) must not get a stale thank-you.
        if utcnow() - placed <= POST_PURCHASE_MAX_ORDER_AGE:
            engine.enroll(
                db, "post_purchase", customer, f"order:{order.id}", context={"order_id": order.id}, now=placed
            )
    db.commit()
    return order


def record_customer(db: Session, data: dict) -> Customer | None:
    """Handle customers/create and customers/update. Starts the welcome series when someone opts in."""
    return _retry_on_race(_record_customer, db, data)


def _record_customer(db: Session, data: dict) -> Customer | None:
    email = _clean_email(data.get("email"))
    if not email:
        return None
    existing = db.query(Customer).filter(Customer.email == email).first()
    was_subscribed = bool(existing and existing.accepts_marketing)
    customer = get_or_create_customer(db, email, data)
    if customer.accepts_marketing and not was_subscribed and not customer.orders_count:
        engine.enroll(db, "welcome", customer, "welcome")
    db.commit()
    return customer


def redact_customer(db: Session, data: dict) -> None:
    """GDPR customers/redact: remove a customer's personal data."""
    customer_data = data.get("customer") or {}
    email = _clean_email(customer_data.get("email"))
    shopify_id = customer_data.get("id")
    q = db.query(Customer)
    customer = None
    if shopify_id:
        customer = q.filter(Customer.shopify_customer_id == shopify_id).first()
    if customer is None and email:
        customer = q.filter(Customer.email == email).first()

    carts_q = db.query(AbandonedCart)
    conds = []
    if customer is not None:
        conds.append(AbandonedCart.customer_id == customer.id)
    if email:
        conds.append(AbandonedCart.email == email)
    if conds:
        for cart in carts_q.filter(or_(*conds)).all():
            cart.email = None
            cart.customer_id = None
            cart.next_email_at = None
    if customer is not None:
        db.query(EmailCampaign).filter(EmailCampaign.customer_id == customer.id).update(
            {EmailCampaign.customer_id: None, EmailCampaign.enrollment_id: None}, synchronize_session=False
        )
        db.query(FlowEnrollment).filter(FlowEnrollment.customer_id == customer.id).delete(synchronize_session=False)
    order_conds = [Order.customer_id == customer.id] if customer is not None else []
    if email:
        order_conds.append(Order.email == email)
    if order_conds:
        db.query(Order).filter(or_(*order_conds)).update(
            {Order.customer_id: None, Order.email: None}, synchronize_session=False
        )
    if customer is not None:
        db.flush()
        db.delete(customer)
    db.commit()


def redact_shop(db: Session) -> None:
    """GDPR shop/redact: the store uninstalled 48h+ ago. Delete everything (single-store deployment)."""
    db.query(Order).delete()
    db.query(EmailCampaign).delete()
    db.query(FlowEnrollment).delete()
    db.query(AbandonedCart).delete()
    db.query(Customer).delete()
    db.commit()
