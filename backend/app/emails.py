"""Recovery email content and delivery through SendGrid."""

import html
import logging
from dataclasses import dataclass

import httpx

from .config import settings
from .models import AbandonedCart, EmailCampaign
from .security import sign

log = logging.getLogger(__name__)

SENDGRID_URL = "https://api.sendgrid.com/v3/mail/send"


@dataclass
class Email:
    to: str
    subject: str
    html: str
    text: str
    unsubscribe_url: str


def click_url(campaign_id: int) -> str:
    return f"{settings.PUBLIC_API_URL}/t/c/{sign({'c': campaign_id}, 'click')}"


def open_pixel_url(campaign_id: int) -> str:
    return f"{settings.PUBLIC_API_URL}/t/o/{sign({'c': campaign_id}, 'open')}"


def unsubscribe_url(customer_id: int) -> str:
    return f"{settings.PUBLIC_API_URL}/unsubscribe/{sign({'u': customer_id}, 'unsubscribe')}"


def _money(amount, currency: str) -> str:
    try:
        return f"${float(amount):,.2f} {currency}"
    except (TypeError, ValueError):
        return f"{amount} {currency}"


def build_email(cart: AbandonedCart, campaign: EmailCampaign, step: int) -> Email:
    store = settings.STORE_NAME
    customer = cart.customer
    first_name = (customer.first_name if customer else None) or ""
    greeting = f"Hi {first_name}," if first_name else "Hi there,"
    items = cart.cart_items or []
    first_item = items[0]["title"] if items else "your items"
    discount = settings.FINAL_EMAIL_DISCOUNT_CODE
    is_last = step >= len(settings.email_delays)

    if step == 1:
        subject = f"You left {first_item} in your cart"
        intro = f"Looks like you didn't finish checking out at {store}. Your cart is saved and ready when you are."
    elif not is_last:
        subject = "Your cart is still waiting for you"
        intro = "Just a friendly reminder that the items in your cart are still available, but we can't hold them forever."
    else:
        subject = "Last chance to complete your order"
        intro = "This is our last reminder about your cart."
    if is_last and discount:
        subject = f"{subject}: here's a discount"
        intro += f" Use code {discount} at checkout for a little something off."

    link = click_url(campaign.id)
    unsub = unsubscribe_url(customer.id)
    footer_reason = f"You're receiving this because you started a checkout at {store}."
    address = settings.BUSINESS_ADDRESS

    # Plain text
    lines = [greeting, "", intro, "", "Your cart:"]
    for it in items:
        lines.append(f"  - {it['title']} x {it['quantity']} ({it['price']})")
    lines += [
        f"Total: {_money(cart.cart_total, cart.currency)}",
        "",
        f"Complete your purchase: {link}",
        "",
        "--",
        store,
        address,
        footer_reason,
        f"Unsubscribe: {unsub}",
    ]
    text = "\n".join(lines)

    # HTML
    e = html.escape
    def row(it: dict) -> str:
        variant = f" <span style='color:#666'>({e(str(it['variant_title']))})</span>" if it.get("variant_title") else ""
        return (
            f"<tr><td style='padding:6px 0'>{e(str(it['title']))}{variant}</td>"
            f"<td style='padding:6px 0;text-align:center'>x{e(str(it['quantity']))}</td>"
            f"<td style='padding:6px 0;text-align:right'>{e(str(it['price']))}</td></tr>"
        )

    rows = "".join(row(it) for it in items)
    discount_html = (
        f"<p style='font-size:16px'>Use code <strong>{e(discount)}</strong> at checkout.</p>"
        if is_last and discount
        else ""
    )
    html_body = f"""<!DOCTYPE html>
<html><body style="margin:0;background:#f5f5f5;font-family:Arial,Helvetica,sans-serif;color:#222">
<table width="100%" cellpadding="0" cellspacing="0"><tr><td align="center" style="padding:24px">
<table width="560" cellpadding="0" cellspacing="0" style="background:#fff;border-radius:8px;padding:32px">
<tr><td>
<h2 style="margin:0 0 16px">{e(store)}</h2>
<p>{e(greeting)}</p>
<p>{e(intro)}</p>
{discount_html}
<table width="100%" style="border-top:1px solid #eee;border-bottom:1px solid #eee;margin:16px 0">{rows}</table>
<p style="text-align:right"><strong>Total: {e(_money(cart.cart_total, cart.currency))}</strong></p>
<p style="text-align:center;margin:28px 0">
<a href="{e(link)}" style="background:#111;color:#fff;text-decoration:none;padding:14px 28px;border-radius:6px;display:inline-block">Complete your purchase</a>
</p>
</td></tr></table>
<p style="font-size:12px;color:#888;max-width:560px">{e(store)}<br>{e(address)}<br>{e(footer_reason)}
<a href="{e(unsub)}" style="color:#888">Unsubscribe</a></p>
<img src="{e(open_pixel_url(campaign.id))}" width="1" height="1" alt="" style="display:block">
</td></tr></table>
</body></html>"""

    return Email(to=cart.email, subject=subject, html=html_body, text=text, unsubscribe_url=unsub)


def send_email(email: Email, campaign_id: int) -> None:
    """Send through SendGrid. Raises on failure. In development without a key, logs instead."""
    if not settings.SENDGRID_API_KEY:
        if settings.is_production:
            raise RuntimeError("SENDGRID_API_KEY is not set")
        log.warning("DRY RUN (no SENDGRID_API_KEY): would email %s: %s\n%s", email.to, email.subject, email.text)
        return

    payload = {
        "personalizations": [{"to": [{"email": email.to}]}],
        "from": {"email": settings.FROM_EMAIL, "name": settings.FROM_NAME or settings.STORE_NAME},
        "subject": email.subject,
        "content": [
            {"type": "text/plain", "value": email.text},
            {"type": "text/html", "value": email.html},
        ],
        "headers": {
            "List-Unsubscribe": f"<{email.unsubscribe_url}>",
            "List-Unsubscribe-Post": "List-Unsubscribe=One-Click",
        },
        "custom_args": {"campaign_id": str(campaign_id)},
        # We track opens/clicks ourselves so links point at our domain.
        "tracking_settings": {
            "click_tracking": {"enable": False, "enable_text": False},
            "open_tracking": {"enable": False},
        },
    }
    if settings.REPLY_TO_EMAIL:
        payload["reply_to"] = {"email": settings.REPLY_TO_EMAIL}

    resp = httpx.post(
        SENDGRID_URL,
        json=payload,
        headers={"Authorization": f"Bearer {settings.SENDGRID_API_KEY}"},
        timeout=15.0,
    )
    if resp.status_code >= 300:
        raise RuntimeError(f"SendGrid {resp.status_code}: {resp.text[:300]}")
