"""Development-only helpers. Not mounted when ENVIRONMENT=production."""

import secrets
from datetime import timedelta

from fastapi import APIRouter, Depends
from pydantic import BaseModel
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.database import get_db, utcnow
from app.core.security import require_admin
from app.shopify.ingest import upsert_checkout

router = APIRouter(prefix="/api/dev", tags=["dev"], dependencies=[Depends(require_admin)])


class SimulateCheckout(BaseModel):
    email: str = "test@example.com"
    first_name: str = "Test"
    # Pretend the customer left this many hours ago (default: first email is due now).
    hours_ago: float | None = None


@router.post("/simulate-checkout")
def simulate_checkout(body: SimulateCheckout, db: Session = Depends(get_db)):
    """Feed a fake Shopify checkout through the real webhook logic. Then run `python -m app.worker --once`."""
    hours_ago = body.hours_ago if body.hours_ago is not None else (settings.email_delays or [1])[0]
    when = (utcnow() - timedelta(hours=hours_ago)).isoformat()
    token = f"dev_{secrets.token_hex(8)}"
    payload = {
        "id": None,
        "token": token,
        "email": body.email,
        "abandoned_checkout_url": f"https://example.com/checkouts/{token}/recover",
        "total_price": "129.99",
        "currency": "CAD",
        "created_at": when,
        "updated_at": when,
        "completed_at": None,
        "customer": {"email": body.email, "first_name": body.first_name},
        "line_items": [{"title": "Sample Product", "quantity": 1, "price": "129.99"}],
    }
    cart = upsert_checkout(db, payload)
    return {"status": "ok", "cart_id": cart.id, "checkout_token": token, "next_email_at": cart.next_email_at}
