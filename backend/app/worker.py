"""Background worker: sends abandoned-cart and flow emails when due, and runs periodic jobs
(win-back, seasonal campaigns, daily summary).

Run it as its own process alongside the API:
    python -m app.worker           # loop forever
    python -m app.worker --once    # process what's due now, then exit

All state lives in Postgres, so the worker can restart at any time. Rows are locked with
SKIP LOCKED, so running more than one worker never double-sends.
"""

import argparse
import logging
import signal
import time
from datetime import timedelta

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.database import SessionLocal, as_utc, utcnow
from app.flows import engine, scans
from app.flows.definitions import FLOWS
from app.messaging import emails
from app.models import AbandonedCart, EmailCampaign
from app.shopify.ingest import next_email_due

log = logging.getLogger("worker")

BATCH_SIZE = 50


def _due_cart_ids(db: Session, now) -> list[int]:
    stmt = (
        select(AbandonedCart.id)
        .where(
            AbandonedCart.next_email_at.is_not(None),
            AbandonedCart.next_email_at <= now,
            AbandonedCart.completed_at.is_(None),
            AbandonedCart.email.is_not(None),
        )
        .order_by(AbandonedCart.next_email_at)
        .limit(BATCH_SIZE)
    )
    return list(db.scalars(stmt))


def process_cart(db: Session, cart_id: int) -> str:
    """Send the next email for one cart. Returns what happened (for logs/tests)."""
    now = utcnow()
    cart = db.query(AbandonedCart).filter(AbandonedCart.id == cart_id).with_for_update(skip_locked=True).first()
    if cart is None:
        db.rollback()
        return "locked"
    due = as_utc(cart.next_email_at)
    if cart.completed_at is not None or due is None or due > now or not cart.email:
        db.rollback()
        return "not_due"

    if not engine.is_enabled(db, "abandoned_cart"):
        cart.next_email_at = None
        db.commit()
        return "flow_disabled"
    customer = cart.customer
    if customer is None or customer.unsubscribed:
        cart.next_email_at = None
        db.commit()
        return "unsubscribed"
    if now - as_utc(cart.abandoned_at) > timedelta(days=settings.MAX_CART_AGE_DAYS):
        cart.next_email_at = None
        db.commit()
        return "too_old"

    step = cart.sequence_step + 1
    campaign = EmailCampaign(
        flow_key="abandoned_cart",
        abandoned_cart_id=cart.id,
        customer_id=customer.id,
        email_sequence_number=step,
        status="sending",
        created_at=now,
    )
    db.add(campaign)
    db.flush()
    email = emails.build_email(cart, campaign, step)
    cart.sequence_step = step
    cart.next_email_at = next_email_due(cart, step, now)
    # Commit before sending: if we crash mid-send, the email is not retried (never double-send).
    db.commit()

    try:
        emails.send_email(email, campaign.id)
        campaign.status = "sent"
        campaign.sent_at = now
        result = "sent"
    except Exception as exc:  # noqa: BLE001 - record any delivery failure and move on
        log.exception("Failed to send email %s for cart %s", step, cart.id)
        campaign.status = "failed"
        campaign.error = str(exc)[:1000]
        result = "failed"
    db.commit()
    return result


def run_cart_emails() -> int:
    """Process every abandoned cart that is due. Returns the number of emails attempted."""
    attempted = 0
    seen: set[int] = set()
    with SessionLocal() as db:
        while True:
            ids = [i for i in _due_cart_ids(db, utcnow()) if i not in seen]
            db.rollback()
            if not ids:
                return attempted
            seen.update(ids)
            progressed = False
            for cart_id in ids:
                result = process_cart(db, cart_id)
                if result in ("sent", "failed"):
                    attempted += 1
                if result not in ("locked", "not_due"):
                    progressed = True
            if not progressed:
                return attempted


def run_once(force_scans: bool = False) -> int:
    """One worker pass: cart emails, periodic jobs, then flow emails. Returns emails attempted."""
    attempted = run_cart_emails()
    with SessionLocal() as db:
        scans.run_scans(db, force=force_scans)
        attempted += engine.run_due_enrollments(db)
    return attempted


def main() -> None:
    parser = argparse.ArgumentParser(description="Cart recovery email worker")
    parser.add_argument("--once", action="store_true", help="process due emails once and exit")
    args = parser.parse_args()
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")

    if settings.is_production and (problems := settings.production_problems()):
        raise SystemExit("Refusing to start:\n  - " + "\n  - ".join(problems))

    if args.once:
        log.info("Processed %d email(s)", run_once(force_scans=True))
        return

    stopping = False

    def stop(*_):
        nonlocal stopping
        stopping = True

    signal.signal(signal.SIGINT, stop)
    signal.signal(signal.SIGTERM, stop)
    log.info("Worker started; flows: %s; polling every %ss", ", ".join(FLOWS), settings.WORKER_POLL_SECONDS)
    live_demo = None
    if settings.DEMO_MODE:
        from app.demo.simulator import Simulator

        live_demo = Simulator()
        with SessionLocal() as db:
            live_demo.last_campaign_id = db.query(func.max(EmailCampaign.id)).scalar() or 0
        log.info("Demo mode: simulating live shopper traffic")

    while not stopping:
        try:
            if live_demo is not None:
                with SessionLocal() as db:
                    live_demo.live_tick(db, settings.WORKER_POLL_SECONDS)
            count = run_once()
            if count:
                log.info("Processed %d email(s)", count)
        except Exception:  # noqa: BLE001 - keep the worker alive through DB blips
            log.exception("Worker iteration failed")
        for _ in range(settings.WORKER_POLL_SECONDS):
            if stopping:
                break
            time.sleep(1)
    log.info("Worker stopped")


if __name__ == "__main__":
    main()
