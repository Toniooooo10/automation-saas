"""Turning Shopify checkout/order payloads into carts, and tracking recovery."""

import logging
from datetime import datetime, timedelta
from decimal import Decimal, InvalidOperation

from sqlalchemy import or_
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from .config import settings
from .database import as_utc, utcnow
from .models import AbandonedCart, Customer, EmailCampaign

log = logging.getLogger(__name__)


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


def get_or_create_customer(db: Session, email: str, data: dict | None) -> Customer:
    data = data or {}
    customer = db.query(Customer).filter(Customer.email == email).first()
    if customer is None:
        customer = Customer(email=email, total_spent=0, orders_count=0)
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
    if data.get("orders_count") is not None:
        customer.orders_count = data["orders_count"]
    if data.get("total_spent") is not None:
        customer.total_spent = to_decimal(data["total_spent"])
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

    cart = (
        db.query(AbandonedCart)
        .filter(AbandonedCart.checkout_token == token)
        .with_for_update()
        .first()
    )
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

    completed_at = parse_dt(data.get("completed_at"))
    if completed_at:
        mark_completed(cart, completed_at, data.get("total_price"))
    elif cart.completed_at is None and cart.sequence_step == 0:
        # Still active: restart the clock from the latest activity.
        cart.abandoned_at = parse_dt(data.get("updated_at")) or parse_dt(data.get("created_at")) or utcnow()
        cart.next_email_at = first_email_due(cart)

    db.commit()
    return cart


def upsert_checkout(db: Session, data: dict) -> AbandonedCart | None:
    """Handle checkouts/create and checkouts/update. Safe to call repeatedly (Shopify retries)."""
    try:
        return _upsert_checkout(db, data)
    except IntegrityError:
        # Two webhooks for the same checkout/customer raced; the second attempt sees the first's row.
        db.rollback()
        return _upsert_checkout(db, data)


def record_order(db: Session, data: dict) -> AbandonedCart | None:
    """Handle orders/create: mark the matching checkout completed (and recovered if we emailed)."""
    token = data.get("checkout_token")
    customer_data = data.get("customer") or {}
    email = _clean_email(data.get("email")) or _clean_email(customer_data.get("email"))
    if email and customer_data:
        get_or_create_customer(db, email, customer_data)

    cart = None
    if token:
        cart = (
            db.query(AbandonedCart)
            .filter(AbandonedCart.checkout_token == token)
            .with_for_update()
            .first()
        )
        if cart is not None:
            mark_completed(cart, parse_dt(data.get("created_at")), data.get("total_price"))
    db.commit()
    return cart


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
        db.delete(customer)
    db.commit()


def redact_shop(db: Session) -> None:
    """GDPR shop/redact: the store uninstalled 48h+ ago. Delete everything (single-store deployment)."""
    db.query(EmailCampaign).delete()
    db.query(AbandonedCart).delete()
    db.query(Customer).delete()
    db.commit()
