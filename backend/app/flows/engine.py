"""Enrolling customers in flows and sending each step when it comes due.

Rules applied to every marketing email:
- consent: unsubscribed customers never get anything; each flow states the consent it needs
- frequency cap: at most one marketing email per FREQUENCY_CAP_HOURS per customer
- send window: held outside SEND_WINDOW_START_HOUR..SEND_WINDOW_END_HOUR, store time
"""

import logging
from datetime import datetime, timedelta

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.database import as_utc, to_local, utcnow
from app.flows.definitions import FLOWS, FlowDef
from app.messaging import emails, templates
from app.models import Customer, EmailCampaign, FlowEnrollment, FlowSetting, Order

log = logging.getLogger(__name__)

IMPLIED_CONSENT = timedelta(days=730)  # CASL: purchase within 2 years
BATCH_SIZE = 100


# ---------- Settings ----------


def is_enabled(db: Session, flow_key: str) -> bool:
    row = db.get(FlowSetting, flow_key)
    return row.enabled if row else True


def set_enabled(db: Session, flow_key: str, enabled: bool) -> None:
    """Turning a flow off also cancels everything it has scheduled."""
    row = db.get(FlowSetting, flow_key)
    if row is None:
        row = FlowSetting(flow_key=flow_key, enabled=enabled)
        db.add(row)
    row.enabled = enabled
    if not enabled:
        now = utcnow()
        for en in db.query(FlowEnrollment).filter(
            FlowEnrollment.flow_key == flow_key, FlowEnrollment.status == "active"
        ):
            _finish(en, "exited", "flow_disabled", now)
        if flow_key == "abandoned_cart":
            from app.models import AbandonedCart

            db.query(AbandonedCart).filter(AbandonedCart.next_email_at.is_not(None)).update(
                {AbandonedCart.next_email_at: None}
            )
    db.commit()


# ---------- Consent and timing ----------


def can_email(customer: Customer | None, flow: FlowDef, now: datetime) -> tuple[bool, str]:
    if customer is None:
        return False, "no_customer"
    if customer.unsubscribed:
        return False, "unsubscribed"
    if flow.consent == "express" and not customer.accepts_marketing:
        return False, "no_consent"
    if flow.consent == "implied":
        recent_buyer = customer.last_order_at is not None and now - as_utc(customer.last_order_at) <= IMPLIED_CONSENT
        if not (customer.accepts_marketing or recent_buyer):
            return False, "no_consent"
    return True, ""


def _in_send_window(t: datetime) -> datetime:
    """Move t forward into the store's sending hours if it falls outside them."""
    local = to_local(t)
    start, end = settings.SEND_WINDOW_START_HOUR, settings.SEND_WINDOW_END_HOUR
    if local.hour < start:
        local = local.replace(hour=start, minute=0, second=0, microsecond=0)
    elif local.hour >= end:
        local = (local + timedelta(days=1)).replace(hour=start, minute=0, second=0, microsecond=0)
    return as_utc(local)


def hold_until(db: Session, customer_id: int, now: datetime) -> datetime | None:
    """When a marketing email to this customer may go out, or None if it can go now."""
    last_sent = db.scalar(
        select(EmailCampaign.sent_at)
        .where(EmailCampaign.customer_id == customer_id, EmailCampaign.status == "sent")
        .order_by(EmailCampaign.sent_at.desc())
        .limit(1)
    )
    candidate = now
    if last_sent is not None:
        candidate = max(candidate, as_utc(last_sent) + timedelta(hours=settings.FREQUENCY_CAP_HOURS))
    candidate = _in_send_window(candidate)
    return candidate if candidate > now else None


# ---------- Enrolment ----------


def enroll(
    db: Session,
    flow_key: str,
    customer: Customer,
    dedupe_key: str,
    context: dict | None = None,
    now: datetime | None = None,
) -> FlowEnrollment | None:
    """Start a flow for a customer. Returns None if it's off, they can't be emailed, or they already had this run."""
    flow = FLOWS[flow_key]
    now = now or utcnow()
    if not is_enabled(db, flow_key) or not can_email(customer, flow, now)[0]:
        return None
    base = db.query(FlowEnrollment).filter(
        FlowEnrollment.flow_key == flow_key, FlowEnrollment.customer_id == customer.id
    )
    if base.filter(FlowEnrollment.dedupe_key == dedupe_key).first():
        return None
    if flow.single_active and base.filter(FlowEnrollment.status == "active").first():
        return None
    enrollment = FlowEnrollment(
        flow_key=flow_key,
        customer_id=customer.id,
        dedupe_key=dedupe_key,
        status="active",
        step=0,
        next_run_at=now + flow.steps[0].delay,
        context=context or {},
        enrolled_at=now,
    )
    try:
        with db.begin_nested():
            db.add(enrollment)
    except IntegrityError:
        return None  # enrolled concurrently
    return enrollment


def _finish(en: FlowEnrollment, status: str, reason: str | None, now: datetime) -> None:
    en.status = status
    en.exit_reason = reason
    en.next_run_at = None
    en.finished_at = now


def exit_on_order(db: Session, customer_id: int, now: datetime) -> None:
    keys = [k for k, f in FLOWS.items() if f.exit_on_order]
    for en in db.query(FlowEnrollment).filter(
        FlowEnrollment.customer_id == customer_id,
        FlowEnrollment.status == "active",
        FlowEnrollment.flow_key.in_(keys),
    ):
        _finish(en, "exited", "ordered", now)


# ---------- Sending ----------


def template_context(db: Session, en: FlowEnrollment, step: int) -> templates.TemplateContext:
    flow = FLOWS[en.flow_key]
    ctx = templates.TemplateContext(
        step=step,
        total_steps=len(flow.steps),
        first_name=(en.customer.first_name or "") if en.customer else "",
        campaign_key=(en.context or {}).get("campaign"),
    )
    order_id = (en.context or {}).get("order_id")
    if order_id:
        ctx.order = db.get(Order, order_id)
    return ctx


def process_enrollment(db: Session, enrollment_id: int) -> str:
    now = utcnow()
    en = db.query(FlowEnrollment).filter(FlowEnrollment.id == enrollment_id).with_for_update(skip_locked=True).first()
    if en is None:
        db.rollback()
        return "locked"
    due = as_utc(en.next_run_at)
    if en.status != "active" or due is None or due > now:
        db.rollback()
        return "not_due"

    flow = FLOWS.get(en.flow_key)
    if flow is None or not is_enabled(db, en.flow_key):
        _finish(en, "exited", "flow_disabled", now)
        db.commit()
        return "exited"
    ok, reason = can_email(en.customer, flow, now)
    if not ok:
        _finish(en, "exited", reason, now)
        db.commit()
        return "exited"
    later = hold_until(db, en.customer_id, now)
    if later is not None:
        en.next_run_at = later
        db.commit()
        return "postponed"

    step = en.step + 1
    campaign = EmailCampaign(
        flow_key=en.flow_key,
        enrollment_id=en.id,
        customer_id=en.customer_id,
        email_sequence_number=step,
        status="sending",
        created_at=now,
    )
    db.add(campaign)
    db.flush()
    try:
        builder = templates.build(en.flow_key, template_context(db, en, step))
        rendered = emails.render_for_send(builder, en.flow_key, campaign, en.customer_id)
    except Exception:  # noqa: BLE001 - a broken template must not retry forever
        log.exception("Could not render %s step %s for enrollment %s", en.flow_key, step, en.id)
        db.rollback()
        en = db.get(FlowEnrollment, enrollment_id)
        _finish(en, "exited", "render_error", now)
        db.commit()
        return "failed"

    campaign.subject = rendered.subject[:255]
    campaign.cta_url = rendered.cta_url
    en.step = step
    if step < len(flow.steps):
        en.next_run_at = now + flow.steps[step].delay
    else:
        _finish(en, "completed", None, now)
    # Commit before sending: if we crash mid-send, the email is not retried (never double-send).
    db.commit()

    try:
        emails.send_email(
            emails.OutgoingEmail(
                en.customer.email,
                rendered.subject,
                rendered.html,
                rendered.text,
                emails.unsubscribe_url(en.customer_id),
            ),
            campaign.id,
        )
        campaign.status = "sent"
        campaign.sent_at = now
        result = "sent"
    except Exception as exc:  # noqa: BLE001
        log.exception("Failed to send %s step %s to customer %s", en.flow_key, step, en.customer_id)
        campaign.status = "failed"
        campaign.error = str(exc)[:1000]
        result = "failed"
    db.commit()
    return result


def due_enrollment_ids(db: Session, now: datetime) -> list[int]:
    return list(
        db.scalars(
            select(FlowEnrollment.id)
            .where(
                FlowEnrollment.status == "active",
                FlowEnrollment.next_run_at.is_not(None),
                FlowEnrollment.next_run_at <= now,
            )
            .order_by(FlowEnrollment.next_run_at)
            .limit(BATCH_SIZE)
        )
    )


def run_due_enrollments(db: Session) -> int:
    """Send every flow email that is due. Returns the number attempted."""
    attempted = 0
    seen: set[int] = set()
    while True:
        ids = [i for i in due_enrollment_ids(db, utcnow()) if i not in seen]
        db.rollback()
        if not ids:
            return attempted
        seen.update(ids)
        progressed = False
        for en_id in ids:
            result = process_enrollment(db, en_id)
            if result in ("sent", "failed"):
                attempted += 1
            if result not in ("locked", "not_due"):
                progressed = True
        if not progressed:
            return attempted
