"""Periodic jobs run by the worker: win-back, seasonal campaigns, and the owner's daily summary."""

import logging
from datetime import datetime, timedelta

from sqlalchemy import or_
from sqlalchemy.orm import Session

from app.analytics import reports
from app.core.config import settings
from app.core.database import as_utc, to_local, utcnow
from app.flows import engine, seasonal
from app.messaging import emails
from app.models import Customer, FlowEnrollment, JobRun

log = logging.getLogger(__name__)

SCAN_INTERVAL = timedelta(minutes=15)


def _job(db: Session, key: str) -> JobRun:
    job = db.get(JobRun, key)
    if job is None:
        job = JobRun(key=key)
        db.add(job)
        db.flush()
    return job


def _already(db: Session, flow_key: str) -> set[tuple[int, str]]:
    return {
        (cid, key)
        for cid, key in db.query(FlowEnrollment.customer_id, FlowEnrollment.dedupe_key).filter(
            FlowEnrollment.flow_key == flow_key
        )
    }


def run_winback_scan(db: Session, now: datetime) -> int:
    """Enrol customers whose last order was WINBACK_DAYS ago (looking back 30 days, so we never hit ancient customers)."""
    if not engine.is_enabled(db, "win_back"):
        return 0
    newest = now - timedelta(days=settings.WINBACK_DAYS)
    oldest = newest - timedelta(days=30)
    done = _already(db, "win_back")
    count = 0
    for customer in db.query(Customer).filter(
        Customer.unsubscribed.is_(False),
        Customer.last_order_at <= newest,
        Customer.last_order_at > oldest,
    ):
        key = f"lapse:{to_local(customer.last_order_at).date().isoformat()}"
        if (customer.id, key) not in done and engine.enroll(db, "win_back", customer, key, now=now):
            count += 1
    db.commit()
    return count


def marketable_customers(db: Session, now: datetime):
    return db.query(Customer).filter(
        Customer.unsubscribed.is_(False),
        or_(Customer.accepts_marketing.is_(True), Customer.last_order_at >= now - engine.IMPLIED_CONSENT),
    )


def run_seasonal_scan(db: Session, now: datetime) -> int:
    if not engine.is_enabled(db, "seasonal"):
        return 0
    today = to_local(now).date()
    count = 0
    for campaign, send_date in seasonal.active_campaigns(today):
        key = f"{campaign.key}:{send_date.year}"
        done = {cid for cid, k in _already(db, "seasonal") if k == key}
        for customer in marketable_customers(db, now):
            if customer.id not in done and engine.enroll(
                db, "seasonal", customer, key, context={"campaign": campaign.key, "year": send_date.year}, now=now
            ):
                count += 1
    db.commit()
    return count


def run_daily_summary(db: Session, now: datetime) -> bool:
    """Email yesterday's numbers to the owner, once per day, after DAILY_SUMMARY_HOUR store time."""
    if not settings.OWNER_EMAIL or not engine.is_enabled(db, "daily_summary"):
        return False
    local = to_local(now)
    if local.hour < settings.DAILY_SUMMARY_HOUR:
        return False
    day = local.date() - timedelta(days=1)
    job = _job(db, "daily_summary")
    if job.last_value == day.isoformat():
        db.rollback()
        return False
    # Mark first so a send failure doesn't email the owner every 15 minutes.
    job.last_value = day.isoformat()
    job.last_run_at = now
    db.commit()
    rendered = reports.build_daily_summary(reports.daily_summary_data(db, day))
    try:
        emails.send_email(emails.OutgoingEmail(settings.OWNER_EMAIL, rendered.subject, rendered.html, rendered.text))
    except Exception:  # noqa: BLE001
        log.exception("Daily summary for %s failed to send", day)
        return False
    return True


def run_scans(db: Session, now: datetime | None = None, force: bool = False) -> dict:
    """Run the periodic jobs at most every SCAN_INTERVAL."""
    now = now or utcnow()
    job = _job(db, "scans")
    if not force and job.last_run_at and now - as_utc(job.last_run_at) < SCAN_INTERVAL:
        db.rollback()
        return {}
    job.last_run_at = now
    db.commit()
    return {
        "win_back": run_winback_scan(db, now),
        "seasonal": run_seasonal_scan(db, now),
        "daily_summary": run_daily_summary(db, now),
    }
