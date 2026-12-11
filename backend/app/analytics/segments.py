"""Customer segments, computed from purchase history. Shown on the dashboard and usable by flows."""

from collections import Counter, defaultdict
from datetime import datetime

from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.database import as_utc
from app.models import Customer, Order

# Product-preference segments: a customer joins one if any item they bought matches a keyword.
PRODUCT_SEGMENTS: dict[str, tuple[str, ...]] = {
    "Communion buyer": ("communion",),
    "Baptism buyer": ("baptism", "christening"),
    "Holiday buyer": ("christmas", "holiday", "velvet", "easter"),
}

LIFECYCLE = ["VIP", "New customer", "Active", "At risk", "Lapsed", "Subscriber", "Lead", "Unsubscribed"]


def lifecycle(c: Customer, now: datetime) -> str:
    if c.unsubscribed:
        return "Unsubscribed"
    orders = c.orders_count or 0
    if orders == 0 or c.last_order_at is None:
        return "Subscriber" if c.accepts_marketing else "Lead"
    since_last = (now - as_utc(c.last_order_at)).days
    if float(c.total_spent or 0) >= settings.VIP_SPEND_THRESHOLD or orders >= 4:
        if since_last <= settings.WINBACK_DAYS:
            return "VIP"
    if c.first_order_at and (now - as_utc(c.first_order_at)).days <= 30:
        return "New customer"
    if since_last <= 90:
        return "Active"
    if since_last <= settings.WINBACK_DAYS:
        return "At risk"
    return "Lapsed"


def product_segments(titles: list[str]) -> list[str]:
    text = " ".join(titles).lower()
    return [name for name, words in PRODUCT_SEGMENTS.items() if any(w in text for w in words)]


def titles_by_customer(db: Session, customer_ids: list[int]) -> dict[int, list[str]]:
    out: dict[int, list[str]] = defaultdict(list)
    if not customer_ids:
        return out
    for cid, items in db.query(Order.customer_id, Order.line_items).filter(Order.customer_id.in_(customer_ids)):
        out[cid] += [it.get("title", "") for it in items or []]
    return out


def segment_counts(db: Session, now: datetime) -> dict:
    customers = db.query(Customer).all()
    titles = titles_by_customer(db, [c.id for c in customers])
    life = Counter(lifecycle(c, now) for c in customers)
    product = Counter(seg for c in customers for seg in product_segments(titles.get(c.id, [])))
    return {
        "total": len(customers),
        "lifecycle": [{"name": n, "count": life.get(n, 0)} for n in LIFECYCLE],
        "product": [{"name": n, "count": product.get(n, 0)} for n in PRODUCT_SEGMENTS],
        "marketable": sum(1 for c in customers if not c.unsubscribed and (c.accepts_marketing or c.orders_count)),
    }
