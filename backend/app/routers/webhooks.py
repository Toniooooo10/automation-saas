"""Shopify webhooks. Every request is verified with the X-Shopify-Hmac-Sha256 header.

Register these topics in Shopify, pointing at {PUBLIC_API_URL}/api/webhooks/shopify/<topic>:
  checkouts/create, checkouts/update, orders/create
and, for an app that handles customer data (required for public apps):
  customers/data_request, customers/redact, shop/redact
"""

import json
import logging

from fastapi import APIRouter, Depends, HTTPException, Request, status
from sqlalchemy.orm import Session

from ..database import get_db
from ..security import verify_shopify_hmac
from ..services import record_order, redact_customer, redact_shop, upsert_checkout

log = logging.getLogger(__name__)
router = APIRouter(prefix="/api/webhooks/shopify", tags=["webhooks"])


async def shopify_payload(request: Request) -> dict:
    raw = await request.body()
    if not verify_shopify_hmac(raw, request.headers.get("X-Shopify-Hmac-Sha256")):
        log.warning("Rejected Shopify webhook with bad signature from %s", request.client)
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Invalid webhook signature")
    try:
        data = json.loads(raw)
    except ValueError:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Invalid JSON")
    if not isinstance(data, dict):
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Invalid payload")
    return data


@router.post("/checkouts/create")
@router.post("/checkouts/update")
def checkout_event(data: dict = Depends(shopify_payload), db: Session = Depends(get_db)):
    cart = upsert_checkout(db, data)
    return {"status": "ok", "cart_id": cart.id if cart else None}


@router.post("/orders/create")
def order_created(data: dict = Depends(shopify_payload), db: Session = Depends(get_db)):
    cart = record_order(db, data)
    return {"status": "ok", "recovered": bool(cart and cart.recovered)}


@router.post("/customers/data_request")
def customers_data_request(data: dict = Depends(shopify_payload)):
    # Shopify asks the merchant to send the customer their data; log it so it can be handled.
    customer = data.get("customer") or {}
    log.warning(
        "GDPR data request for customer id=%s (request id=%s): export their customer and cart rows",
        customer.get("id"),
        (data.get("data_request") or {}).get("id"),
    )
    return {"status": "ok"}


@router.post("/customers/redact")
def customers_redact(data: dict = Depends(shopify_payload), db: Session = Depends(get_db)):
    redact_customer(db, data)
    return {"status": "ok"}


@router.post("/shop/redact")
def shop_redact(data: dict = Depends(shopify_payload), db: Session = Depends(get_db)):
    log.warning("shop/redact received for %s: deleting all store data", data.get("shop_domain"))
    redact_shop(db)
    return {"status": "ok"}
