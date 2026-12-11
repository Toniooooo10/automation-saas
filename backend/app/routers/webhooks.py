"""Shopify webhooks. Every request is verified with the X-Shopify-Hmac-Sha256 header.

Register these topics in Shopify, pointing at {PUBLIC_API_URL}/api/webhooks/shopify/<topic>:
  checkouts/create, checkouts/update, orders/create, customers/create, customers/update
and, for an app that handles customer data (required for public apps):
  customers/data_request, customers/redact, shop/redact
"""

import json
import logging

from fastapi import APIRouter, Depends, HTTPException, Request, status
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.security import verify_shopify_hmac
from app.shopify.ingest import record_customer, record_order, redact_customer, redact_shop, upsert_checkout

log = logging.getLogger(__name__)
router = APIRouter(prefix="/api/webhooks/shopify", tags=["webhooks"])

# Shopify payloads are a few KB; even a 250-line order is far below this.
MAX_WEBHOOK_BYTES = 1_000_000


async def read_limited_body(request: Request, limit: int = MAX_WEBHOOK_BYTES) -> bytes:
    """Read the body, refusing anything over `limit` before it is all held in memory."""
    declared = request.headers.get("content-length")
    if declared and declared.isdigit() and int(declared) > limit:
        raise HTTPException(status.HTTP_413_CONTENT_TOO_LARGE, "Payload too large")
    raw = bytearray()
    async for chunk in request.stream():
        raw += chunk
        if len(raw) > limit:
            raise HTTPException(status.HTTP_413_CONTENT_TOO_LARGE, "Payload too large")
    return bytes(raw)


async def shopify_payload(request: Request) -> dict:
    raw = await read_limited_body(request)
    if not verify_shopify_hmac(raw, request.headers.get("X-Shopify-Hmac-Sha256")):
        log.warning("Rejected Shopify webhook with bad signature from %s", request.client)
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Invalid webhook signature")
    try:
        data = json.loads(raw)
    except ValueError:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Invalid JSON") from None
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
    order = record_order(db, data)
    return {
        "status": "ok",
        "order_id": order.id if order else None,
        "attributed_flow": order.attributed_flow if order else None,
    }


@router.post("/customers/create")
@router.post("/customers/update")
def customer_event(data: dict = Depends(shopify_payload), db: Session = Depends(get_db)):
    customer = record_customer(db, data)
    return {"status": "ok", "customer_id": customer.id if customer else None}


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
