"""Portfolio demo controls: let visitors trigger shopper events and run the worker. Only mounted with DEMO_MODE."""

import time
from collections import deque
from datetime import timedelta

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy.orm import Session

from app import worker
from app.core.config import settings
from app.core.database import get_db, to_local, utcnow
from app.core.security import require_admin
from app.demo.simulator import Simulator
from app.models import AbandonedCart
from app.shopify import ingest

router = APIRouter(prefix="/api/demo", tags=["demo"], dependencies=[Depends(require_admin)])

_sim = Simulator()
_recent: deque = deque()
MAX_ACTIONS_PER_MINUTE = 30


def _throttle() -> None:
    now = time.monotonic()
    while _recent and now - _recent[0] > 60:
        _recent.popleft()
    if len(_recent) >= MAX_ACTIONS_PER_MINUTE:
        raise HTTPException(429, "The demo is busy. Try again in a minute.")
    _recent.append(now)


class SimulateRequest(BaseModel):
    event: str  # abandoned_checkout | signup | purchase | return_to_cart


@router.post("/simulate")
def simulate(body: SimulateRequest, db: Session = Depends(get_db)):
    _throttle()
    now = utcnow()
    if body.event == "abandoned_checkout":
        person = _sim.new_person()
        # Left just over an hour ago, so the first reminder is due on the next worker run.
        _sim.on_checkout(db, now - timedelta(minutes=61), abandon=True, person=person)
        return {
            "message": f"{person['first_name']} left a checkout an hour ago. Run the worker to send their reminder."
        }
    if body.event == "signup":
        person = _sim.new_person()
        _sim.handle(db, "signup", {"person": person}, now)
        local = to_local(now)
        if not settings.SEND_WINDOW_START_HOUR <= local.hour < settings.SEND_WINDOW_END_HOUR:
            return {
                "message": f"{person['first_name']} subscribed. It's {local.hour % 12 or 12}:{local:%M %p} at the store, so quiet hours hold "
                f"the welcome email until {settings.SEND_WINDOW_START_HOUR}:00 am."
            }
        return {"message": f"{person['first_name']} subscribed. Run the worker to send the welcome email."}
    if body.event == "purchase":
        person = _sim.new_person()
        items = _sim.pick_items(_sim.season_at(now))
        order = ingest.record_order(db, _sim.order_payload(person, items, now))
        return {
            "message": f"{person['first_name']} ordered {order.order_number}. Their thank-you email is scheduled for tomorrow."
        }
    if body.event == "return_to_cart":
        cart = (
            db.query(AbandonedCart)
            .filter(
                AbandonedCart.sequence_step > 0,
                AbandonedCart.completed_at.is_(None),
                AbandonedCart.customer_id.is_not(None),
            )
            .order_by(AbandonedCart.id.desc())
            .first()
        )
        if cart is None:
            raise HTTPException(
                409, "No emailed carts waiting. Simulate an abandoned checkout and run the worker first."
            )
        c = cart.customer
        person = {"id": c.shopify_customer_id, "first_name": c.first_name, "last_name": c.last_name, "email": c.email}
        order = ingest.record_order(
            db, _sim.order_payload(person, cart.cart_items, now, cart.checkout_token, f"{float(cart.cart_total):.2f}")
        )
        return {
            "message": f"{c.first_name} came back and bought {order.order_number}: recovered ${float(order.total_price):.2f}."
        }
    raise HTTPException(400, "Unknown event")


@router.post("/run-worker")
def run_worker():
    _throttle()
    sent = worker.run_once()
    return {
        "emails_sent": sent,
        "message": f"Worker ran: {sent} email{'s' if sent != 1 else ''} sent."
        if sent
        else "Worker ran: nothing was due.",
    }
