from datetime import timedelta

from fastapi import APIRouter, Depends
from sqlalchemy import func, or_
from sqlalchemy.orm import Session

from app.analytics import segments
from app.core.config import settings
from app.core.database import get_db, utcnow
from app.core.security import require_admin
from app.models import AbandonedCart, Customer, EmailCampaign
from app.schemas.dashboard import AbandonedCartResponse, CustomerResponse, StatsResponse

router = APIRouter(prefix="/api", tags=["dashboard"], dependencies=[Depends(require_admin)])


def cart_status(cart: AbandonedCart) -> str:
    if cart.recovered:
        return "recovered"
    if cart.completed_at is not None:
        return "purchased"
    if not cart.email:
        return "no_email"
    if cart.next_email_at is not None:
        return "waiting" if cart.sequence_step == 0 else "in_sequence"
    return "sequence_done" if cart.sequence_step else "stopped"


def _cart_response(cart: AbandonedCart) -> AbandonedCartResponse:
    return AbandonedCartResponse(
        id=cart.id,
        customer_id=cart.customer_id,
        email=cart.email,
        checkout_url=cart.checkout_url,
        cart_total=float(cart.cart_total or 0),
        currency=cart.currency or "CAD",
        cart_items=cart.cart_items,
        abandoned_at=cart.abandoned_at,
        sequence_step=cart.sequence_step,
        sequence_length=len(settings.email_delays),
        next_email_at=cart.next_email_at,
        completed_at=cart.completed_at,
        recovered=cart.recovered,
        recovered_amount=float(cart.recovered_amount) if cart.recovered_amount is not None else None,
        status=cart_status(cart),
    )


@router.get("/abandoned-carts", response_model=list[AbandonedCartResponse])
def list_abandoned_carts(limit: int = 200, db: Session = Depends(get_db)):
    """Carts that were not bought straight away (pending, being emailed, or recovered)."""
    carts = (
        db.query(AbandonedCart)
        .filter(AbandonedCart.email.is_not(None))
        .filter(or_(AbandonedCart.completed_at.is_(None), AbandonedCart.recovered.is_(True)))
        .order_by(AbandonedCart.abandoned_at.desc())
        .limit(min(max(limit, 1), 1000))
        .all()
    )
    return [_cart_response(c) for c in carts]


@router.get("/customers")
def list_customers(limit: int = 200, segment: str | None = None, db: Session = Depends(get_db)):
    """Customers with their lifecycle and product segments, most valuable first."""
    now = utcnow()
    customers = (
        db.query(Customer)
        .order_by(Customer.total_spent.desc().nulls_last(), Customer.created_at.desc())
        .limit(5000 if segment else min(max(limit, 1), 1000))
        .all()
    )
    titles = segments.titles_by_customer(db, [c.id for c in customers])
    out = []
    for c in customers:
        life = segments.lifecycle(c, now)
        products = segments.product_segments(titles.get(c.id, []))
        if segment and segment != life and segment not in products:
            continue
        row = CustomerResponse.model_validate(c).model_dump()
        row.update(
            lifecycle=life, segments=products, last_order_at=c.last_order_at, accepts_marketing=c.accepts_marketing
        )
        out.append(row)
    return out[: min(max(limit, 1), 1000)]


@router.get("/segments")
def get_segments(db: Session = Depends(get_db)):
    return segments.segment_counts(db, utcnow())


@router.get("/stats", response_model=StatsResponse)
def stats(db: Session = Depends(get_db)):
    sent = db.query(EmailCampaign).filter(EmailCampaign.status == "sent")
    carts_emailed = (
        db.query(func.count(func.distinct(EmailCampaign.abandoned_cart_id)))
        .filter(EmailCampaign.status == "sent")
        .scalar()
        or 0
    )
    carts_recovered = db.query(func.count(AbandonedCart.id)).filter(AbandonedCart.recovered.is_(True)).scalar() or 0
    revenue_recovered = (
        db.query(func.coalesce(func.sum(AbandonedCart.recovered_amount), 0))
        .filter(AbandonedCart.recovered.is_(True))
        .scalar()
    )
    now = utcnow()
    first_delay = settings.email_delays[0] if settings.email_delays else 1
    revenue_at_risk = (
        db.query(func.coalesce(func.sum(AbandonedCart.cart_total), 0))
        .filter(
            AbandonedCart.completed_at.is_(None),
            AbandonedCart.email.is_not(None),
            AbandonedCart.abandoned_at <= now - timedelta(hours=first_delay),
            AbandonedCart.abandoned_at >= now - timedelta(days=settings.MAX_CART_AGE_DAYS),
        )
        .scalar()
    )
    latest_currency = db.query(AbandonedCart.currency).order_by(AbandonedCart.id.desc()).limit(1).scalar() or "CAD"
    return StatsResponse(
        store_name=settings.STORE_NAME,
        carts_emailed=carts_emailed,
        carts_recovered=carts_recovered,
        recovery_rate=round(100 * carts_recovered / carts_emailed, 1) if carts_emailed else 0.0,
        revenue_recovered=float(revenue_recovered or 0),
        revenue_at_risk=float(revenue_at_risk or 0),
        emails_sent=sent.count(),
        emails_failed=db.query(EmailCampaign).filter(EmailCampaign.status == "failed").count(),
        emails_opened=sent.filter(EmailCampaign.opened.is_(True)).count(),
        emails_clicked=sent.filter(EmailCampaign.clicked.is_(True)).count(),
        currency=latest_currency,
    )
