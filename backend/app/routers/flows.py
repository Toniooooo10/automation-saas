"""Dashboard API for flows: overview metrics, flow settings, email previews, seasonal calendar."""

from datetime import timedelta
from decimal import Decimal
from types import SimpleNamespace

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy import func
from sqlalchemy.orm import Session

from app.analytics import reports
from app.core.config import settings
from app.core.database import get_db, to_local, utcnow
from app.core.security import require_admin
from app.flows import engine, seasonal
from app.flows.definitions import FLOWS
from app.messaging import emails, templates
from app.models import EmailCampaign, FlowEnrollment, Order

router = APIRouter(prefix="/api", tags=["flows"], dependencies=[Depends(require_admin)])

CONSENT_LABELS = {
    "checkout": "Shoppers who started a checkout",
    "express": "Subscribers who opted in",
    "implied": "Subscribers, plus customers who bought in the last 2 years",
    "owner": "Sent to the store owner",
}

SAMPLE_ITEMS = [
    {"title": "Ivory Lace Communion Dress", "variant_title": "Size 8", "quantity": 1, "price": "149.00"},
    {"title": "Pearl Flower Headband", "variant_title": None, "quantity": 1, "price": "34.00"},
]


FIRST_STEP_EVENT = {
    "abandoned_cart": "after they leave",
    "welcome": "after they subscribe",
    "post_purchase": "after they order",
    "win_back": "after they lapse",
    "seasonal": "on the campaign date",
}


def _duration(delay: timedelta) -> str:
    hours = delay.total_seconds() / 3600
    if hours < 24:
        return f"{hours:g} hour{'s' if hours != 1 else ''}"
    days = hours / 24
    return f"{days:g} day{'s' if days != 1 else ''}"


def _wait_labels(flow_key: str, steps) -> list[str]:
    """Human timing for each step, e.g. "1 day after they order", "9 days later"."""
    event = FIRST_STEP_EVENT.get(flow_key, "after they join")
    labels, elapsed = [], timedelta(0)
    for i, step in enumerate(steps):
        elapsed += step.delay
        if flow_key == "abandoned_cart":
            # Cart delays are configured from the moment the shopper left, so show them that way.
            labels.append(f"{_duration(elapsed)} {event}")
        elif step.delay == timedelta(0):
            labels.append("Right away" if event.startswith("after") else event.capitalize())
        elif i == 0:
            labels.append(f"{_duration(step.delay)} {event}")
        else:
            labels.append(f"{_duration(step.delay)} later")
    return labels


@router.get("/overview")
def get_overview(days: int = 30, db: Session = Depends(get_db)):
    return reports.overview(db, days=min(max(days, 7), 365))


@router.get("/activity")
def get_activity(limit: int = 25, db: Session = Depends(get_db)):
    return reports.activity(db, limit=min(max(limit, 1), 100))


@router.get("/flows")
def list_flows(days: int = 30, db: Session = Depends(get_db)):
    since = utcnow() - timedelta(days=min(max(days, 1), 3650))
    stats = reports.flow_stats(db, since)
    out = []
    for key, flow in FLOWS.items():
        out.append(
            {
                "key": key,
                "name": flow.name,
                "category": flow.category,
                "description": flow.description,
                "trigger": flow.trigger,
                "audience": CONSENT_LABELS[flow.consent],
                "enabled": engine.is_enabled(db, key),
                "exit_on_order": flow.exit_on_order,
                "steps": [
                    {"number": i + 1, "name": s.name, "wait": wait}
                    for i, (s, wait) in enumerate(zip(flow.steps, _wait_labels(key, flow.steps), strict=True))
                ],
                "stats": stats.get(key),
            }
        )
    return out


class FlowUpdate(BaseModel):
    enabled: bool


@router.post("/flows/{key}")
def update_flow(key: str, body: FlowUpdate, db: Session = Depends(get_db)):
    if key not in FLOWS:
        raise HTTPException(404, "Unknown flow")
    engine.set_enabled(db, key, body.enabled)
    return {"key": key, "enabled": body.enabled}


@router.get("/flows/{key}/preview/{step}")
def preview(key: str, step: int, campaign: str | None = None, db: Session = Depends(get_db)):
    """Render a flow email with sample data, exactly as customers see it (minus tracking)."""
    if key == "daily_summary":
        day = to_local(utcnow()).date() - timedelta(days=1)
        r = reports.build_daily_summary(reports.daily_summary_data(db, day))
        return {"subject": r.subject, "preheader": r.preheader, "html": r.html}
    flow = FLOWS.get(key)
    if flow is None or not 1 <= step <= len(flow.steps):
        raise HTTPException(404, "Unknown flow step")
    if key == "seasonal" and campaign not in seasonal.BY_KEY:
        campaign = seasonal.calendar(to_local(utcnow()).date())[0][0].key
    total = sum(Decimal(i["price"]) * i["quantity"] for i in SAMPLE_ITEMS)
    sample_cart = SimpleNamespace(
        cart_items=SAMPLE_ITEMS,
        currency="CAD",
        cart_total=total,
        checkout_url=settings.STORE_URL.rstrip("/") + "/checkout",
    )
    sample_order = SimpleNamespace(line_items=SAMPLE_ITEMS, currency="CAD", total_price=total, order_status_url=None)
    ctx = templates.TemplateContext(
        step=step,
        total_steps=len(flow.steps),
        first_name="Sophia",
        cart=sample_cart,
        order=sample_order,
        campaign_key=campaign,
    )
    r = emails.render_preview(templates.build(key, ctx), key)
    return {"subject": r.subject, "preheader": r.preheader, "html": r.html}


@router.get("/seasonal")
def seasonal_calendar(db: Session = Depends(get_db)):
    today = to_local(utcnow()).date()
    out = []
    for c, send_date in seasonal.calendar(today - timedelta(days=60)):
        dedupe = f"{c.key}:{send_date.year}"
        enrollment_ids = [
            i
            for (i,) in db.query(FlowEnrollment.id).filter(
                FlowEnrollment.flow_key == "seasonal", FlowEnrollment.dedupe_key == dedupe
            )
        ]
        sent = clicked = 0
        revenue = 0.0
        if enrollment_ids:
            q = db.query(EmailCampaign).filter(
                EmailCampaign.enrollment_id.in_(enrollment_ids), EmailCampaign.status == "sent"
            )
            sent = q.count()
            clicked = q.filter(EmailCampaign.clicked.is_(True)).count()
            revenue = float(
                db.query(func.coalesce(func.sum(Order.total_price), 0))
                .join(EmailCampaign, Order.attributed_campaign_id == EmailCampaign.id)
                .filter(EmailCampaign.enrollment_id.in_(enrollment_ids))
                .scalar()
            )
        window_end = send_date + timedelta(days=seasonal.SEND_WINDOW_DAYS)
        status = "sent" if today > window_end else ("sending" if today >= send_date else "scheduled")
        out.append(
            {
                "key": c.key,
                "name": c.name,
                "date": send_date.isoformat(),
                "days_until": (send_date - today).days,
                "status": status,
                "subject": c.subject,
                "recipients": len(enrollment_ids),
                "sent": sent,
                "clicked": clicked,
                "revenue": round(revenue, 2),
            }
        )
    return sorted(out, key=lambda x: x["date"])
