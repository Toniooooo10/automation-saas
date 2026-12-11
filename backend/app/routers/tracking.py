"""Public endpoints reached from inside emails: click tracking, open pixel, unsubscribe."""

import base64
import html

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import HTMLResponse, RedirectResponse, Response
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.database import get_db, utcnow
from app.core.security import unsign
from app.models import Customer, EmailCampaign

router = APIRouter(tags=["tracking"], include_in_schema=False)

_PIXEL = base64.b64decode("R0lGODlhAQABAIAAAAAAAP///yH5BAEAAAAALAAAAAABAAEAAAIBRAA7")


@router.get("/t/c/{token}")
def track_click(token: str, db: Session = Depends(get_db)):
    data = unsign(token, "click")
    campaign = db.get(EmailCampaign, data.get("c")) if data else None
    target = None
    if campaign is not None:
        target = campaign.cta_url or (campaign.cart.checkout_url if campaign.cart else None)
    if not target:
        raise HTTPException(404, "Link not found")
    if not campaign.clicked:
        campaign.clicked = True
        campaign.clicked_at = utcnow()
    if not campaign.opened:  # a click implies the email was opened
        campaign.opened = True
        campaign.opened_at = campaign.clicked_at
    db.commit()
    # Redirect target comes from our database, never from the URL, so this is not an open redirect.
    return RedirectResponse(target, status_code=302)


@router.get("/t/o/{token}")
def track_open(token: str, db: Session = Depends(get_db)):
    data = unsign(token, "open")
    campaign = db.get(EmailCampaign, data.get("c")) if data else None
    if campaign is not None and not campaign.opened:
        campaign.opened = True
        campaign.opened_at = utcnow()
        db.commit()
    return Response(_PIXEL, media_type="image/gif", headers={"Cache-Control": "no-store"})


def _page(title: str, body: str) -> HTMLResponse:
    store = html.escape(settings.STORE_NAME)
    return HTMLResponse(
        f"""<!DOCTYPE html><html><head><meta name="viewport" content="width=device-width,initial-scale=1">
<title>{html.escape(title)} - {store}</title></head>
<body style="font-family:Arial,sans-serif;max-width:480px;margin:60px auto;padding:0 20px;color:#222">
<h2>{store}</h2>{body}</body></html>"""
    )


def _customer_from(token: str, db: Session) -> Customer:
    data = unsign(token, "unsubscribe")
    customer = db.get(Customer, data.get("u")) if data else None
    if customer is None:
        raise HTTPException(404, "Link not found")
    return customer


@router.get("/unsubscribe/{token}")
def unsubscribe_page(token: str, db: Session = Depends(get_db)):
    # GET only shows a button: mail scanners that prefetch links must not unsubscribe people.
    customer = _customer_from(token, db)
    if customer.unsubscribed:
        return _page("Unsubscribed", "<p>You're unsubscribed. You won't get any more marketing emails from us.</p>")
    return _page(
        "Unsubscribe",
        f"""<p>Stop receiving marketing emails at <strong>{html.escape(customer.email)}</strong>?</p>
<form method="post"><button type="submit" style="padding:10px 20px;font-size:16px">Unsubscribe</button></form>""",
    )


@router.post("/unsubscribe/{token}")
def unsubscribe(token: str, db: Session = Depends(get_db)):
    # Also serves RFC 8058 one-click unsubscribe from email clients.
    customer = _customer_from(token, db)
    if not customer.unsubscribed:
        customer.unsubscribed = True
        customer.unsubscribed_at = utcnow()
        db.commit()
    return _page("Unsubscribed", "<p>You're unsubscribed. You won't get any more marketing emails from us.</p>")
