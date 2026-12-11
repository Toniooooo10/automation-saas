"""Background worker: sends recovery emails when they come due.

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

from sqlalchemy import select
from sqlalchemy.orm import Session

from .config import settings
from .database import SessionLocal, as_utc, utcnow
from .emails import build_email, send_email
from .models import AbandonedCart, EmailCampaign
from .services import next_email_due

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
    cart = (
        db.query(AbandonedCart)
        .filter(AbandonedCart.id == cart_id)
        .with_for_update(skip_locked=True)
        .first()
    )
    if cart is None:
        db.rollback()
        return "locked"
    due = as_utc(cart.next_email_at)
    if cart.completed_at is not None or due is None or due > now or not cart.email:
        db.rollback()
        return "not_due"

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
    campaign = EmailCampaign(abandoned_cart_id=cart.id, email_sequence_number=step, status="sending")
    db.add(campaign)
    cart.sequence_step = step
    cart.next_email_at = next_email_due(cart, step, now)
    # Commit before sending: if we crash mid-send, the email is not retried (never double-send).
    db.commit()

    try:
        send_email(build_email(cart, campaign, step), campaign.id)
        campaign.status = "sent"
        campaign.sent_at = utcnow()
        result = "sent"
    except Exception as exc:  # noqa: BLE001 - record any delivery failure and move on
        log.exception("Failed to send email %s for cart %s", step, cart.id)
        campaign.status = "failed"
        campaign.error = str(exc)[:1000]
        result = "failed"
    db.commit()
    return result


def run_once() -> int:
    """Process every cart that is due. Returns the number of emails attempted."""
    attempted = 0
    with SessionLocal() as db:
        while True:
            ids = _due_cart_ids(db, utcnow())
            db.rollback()
            if not ids:
                return attempted
            progressed = False
            for cart_id in ids:
                result = process_cart(db, cart_id)
                if result in ("sent", "failed"):
                    attempted += 1
                if result != "locked":
                    progressed = True
            if not progressed:
                return attempted


def main() -> None:
    parser = argparse.ArgumentParser(description="Cart recovery email worker")
    parser.add_argument("--once", action="store_true", help="process due emails once and exit")
    args = parser.parse_args()
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")

    if settings.is_production and (problems := settings.production_problems()):
        raise SystemExit("Refusing to start:\n  - " + "\n  - ".join(problems))

    if args.once:
        log.info("Processed %d email(s)", run_once())
        return

    stopping = False

    def stop(*_):
        nonlocal stopping
        stopping = True

    signal.signal(signal.SIGINT, stop)
    signal.signal(signal.SIGTERM, stop)
    log.info("Worker started; polling every %ss", settings.WORKER_POLL_SECONDS)
    while not stopping:
        try:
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
