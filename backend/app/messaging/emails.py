"""Rendering emails for a specific send (tracked links) and delivering them through SendGrid."""

import logging
from dataclasses import dataclass

import httpx

from app.core.config import settings
from app.core.security import sign
from app.messaging import templates
from app.messaging.layout import EmailBuilder, RenderedEmail
from app.models import AbandonedCart, EmailCampaign

log = logging.getLogger(__name__)

SENDGRID_URL = "https://api.sendgrid.com/v3/mail/send"


@dataclass
class OutgoingEmail:
    to: str
    subject: str
    html: str
    text: str
    unsubscribe_url: str | None = None


def click_url(campaign_id: int) -> str:
    return f"{settings.PUBLIC_API_URL}/t/c/{sign({'c': campaign_id}, 'click')}"


def open_pixel_url(campaign_id: int) -> str:
    return f"{settings.PUBLIC_API_URL}/t/o/{sign({'c': campaign_id}, 'open')}"


def unsubscribe_url(customer_id: int) -> str:
    return f"{settings.PUBLIC_API_URL}/unsubscribe/{sign({'u': customer_id}, 'unsubscribe')}"


def render_for_send(builder: EmailBuilder, flow_key: str, campaign: EmailCampaign, customer_id: int) -> RenderedEmail:
    """Final email for one recipient: tracked button, open pixel, unsubscribe link."""
    return builder.render(
        tracked_cta_url=click_url(campaign.id) if builder.cta_url else None,
        unsubscribe_url=unsubscribe_url(customer_id),
        open_pixel_url=open_pixel_url(campaign.id),
        footer_reason=templates.footer_reason(flow_key),
    )


def render_preview(builder: EmailBuilder, flow_key: str) -> RenderedEmail:
    """For the dashboard: real links, no tracking."""
    return builder.render(
        tracked_cta_url=None,
        unsubscribe_url="#unsubscribe",
        open_pixel_url=None,
        footer_reason=templates.footer_reason(flow_key),
    )


def build_email(cart: AbandonedCart, campaign: EmailCampaign, step: int) -> OutgoingEmail:
    """Abandoned-cart email for one cart."""
    customer = cart.customer
    ctx = templates.TemplateContext(
        step=step,
        total_steps=len(settings.email_delays),
        first_name=(customer.first_name if customer else None) or "",
        cart=cart,
    )
    builder = templates.build("abandoned_cart", ctx)
    rendered = render_for_send(builder, "abandoned_cart", campaign, customer.id)
    campaign.subject = rendered.subject[:255]
    campaign.cta_url = rendered.cta_url
    return OutgoingEmail(cart.email, rendered.subject, rendered.html, rendered.text, unsubscribe_url(customer.id))


def send_email(email: OutgoingEmail, campaign_id: int | None = None) -> None:
    """Send through SendGrid. Raises on failure.
    Demo mode never sends. In development without a key, emails are logged instead."""
    if settings.DEMO_MODE:
        log.debug("DEMO: not sending %r to %s", email.subject, email.to)
        return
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
        # We track opens/clicks ourselves so links point at our domain.
        "tracking_settings": {
            "click_tracking": {"enable": False, "enable_text": False},
            "open_tracking": {"enable": False},
        },
    }
    if email.unsubscribe_url:
        payload["headers"] = {
            "List-Unsubscribe": f"<{email.unsubscribe_url}>",
            "List-Unsubscribe-Post": "List-Unsubscribe=One-Click",
        }
    if campaign_id is not None:
        payload["custom_args"] = {"campaign_id": str(campaign_id)}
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
