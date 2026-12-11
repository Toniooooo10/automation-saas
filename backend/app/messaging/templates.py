"""Email content for every flow step. Each template returns an EmailBuilder (see layout.py)."""

from collections.abc import Callable
from dataclasses import dataclass

from app.core.config import settings
from app.flows import seasonal
from app.messaging.layout import EmailBuilder


@dataclass
class TemplateContext:
    step: int  # 1-based
    total_steps: int
    first_name: str = ""
    cart: object | None = None  # AbandonedCart
    order: object | None = None  # Order
    campaign_key: str | None = None


def _url(value: str, path: str = "") -> str:
    return value or settings.STORE_URL.rstrip("/") + path


def _hi(ctx: TemplateContext) -> str:
    return f"Hi {ctx.first_name}," if ctx.first_name else "Hi there,"


# ---------- Abandoned cart ----------


def abandoned_cart(ctx: TemplateContext) -> EmailBuilder:
    cart = ctx.cart
    items = (cart.cart_items if cart else None) or []
    first_item = items[0]["title"] if items else "your items"
    store = settings.STORE_NAME
    discount = settings.FINAL_EMAIL_DISCOUNT_CODE
    is_last = ctx.step >= ctx.total_steps

    if ctx.step == 1:
        b = EmailBuilder(f"You left {first_item} in your cart", "Your cart is saved and ready when you are")
        b.heading("Still thinking it over?")
        b.p(_hi(ctx))
        b.p(f"Looks like you didn't finish checking out at {store}. Your cart is saved and ready when you are.")
    elif not is_last:
        b = EmailBuilder("Your cart is still waiting for you", "We can't hold your items forever")
        b.heading("Your cart misses you")
        b.p(_hi(ctx))
        b.p("Just a friendly reminder that the items in your cart are still available, but we can't hold them forever.")
    else:
        b = EmailBuilder("Last chance to complete your order", "This is our final reminder")
        b.heading("Last chance")
        b.p(_hi(ctx))
        b.p("This is our last reminder about your cart. Popular sizes sell out quickly, especially before the big day.")
    if is_last and discount:
        b.subject += ": here's a discount"
        b.code(discount, "Use this code at checkout")
    if items:
        b.items(items, cart.currency or "CAD", total=cart.cart_total)
    b.button("Complete your purchase", cart.checkout_url if cart and cart.checkout_url else settings.STORE_URL)
    b.p("Questions about sizing or delivery dates? Just reply to this email.")
    return b


# ---------- Welcome ----------


def welcome(ctx: TemplateContext) -> EmailBuilder:
    store = settings.STORE_NAME
    if ctx.step == 1:
        b = EmailBuilder(f"Welcome to {store}", "We're so glad you're here")
        b.heading("Welcome to the family")
        b.p(_hi(ctx))
        b.p(
            f"Thank you for joining {store}. We make life's special occasions a little more beautiful, with pieces chosen to be treasured long after the day itself."
        )
        b.bullets(
            [
                "Handpicked dresses and suits for christenings, communions, weddings and holidays",
                "Personal sizing help: just reply to any of our emails",
                "Early access to new collections, before anyone else",
            ]
        )
        b.button("Explore new arrivals", _url(settings.NEW_ARRIVALS_URL, "/collections/new-arrivals"))
    elif ctx.step == 2:
        b = EmailBuilder("How to find the perfect fit", "Our sizing tips for special occasions")
        b.heading("Finding the perfect fit")
        b.p(_hi(ctx))
        b.p("The most common question we get is about sizing, so here are our top tips:")
        b.bullets(
            [
                "Measure chest, waist and height, then compare with our size guide",
                "Between sizes? Size up. Children grow fast, and hems are easy to take up",
                "Order 4 to 6 weeks before the event to leave time for alterations",
            ]
        )
        b.button("View the size guide", _url(settings.SIZE_GUIDE_URL, "/pages/size-guide"))
    else:
        code = settings.WELCOME_DISCOUNT_CODE
        if code:
            b = EmailBuilder("A little welcome gift for you", "A thank-you for your first order")
            b.heading("A gift for your first order")
            b.p(_hi(ctx))
            b.p("To say thank you for joining us, here's a little something off your first order.")
            b.code(code, "Your welcome code")
        else:
            b = EmailBuilder("Our customers' favourite pieces", "The styles families love most")
            b.heading("Customer favourites")
            b.p(_hi(ctx))
            b.p("Not sure where to start? These are the pieces our customers come back for again and again.")
        b.button("Shop now", settings.STORE_URL)
    b.signoff()
    return b


# ---------- Post-purchase ----------


def post_purchase(ctx: TemplateContext) -> EmailBuilder:
    order = ctx.order
    if ctx.step == 1:
        subject = f"Thank you for your order, {ctx.first_name}" if ctx.first_name else "Thank you for your order"
        b = EmailBuilder(subject, "A personal note from our team, plus care tips")
        b.heading("Thank you!")
        b.p(_hi(ctx))
        b.p(
            f"Every order means the world to a small business like ours. Thank you for choosing {settings.STORE_NAME} for your special occasion."
        )
        if order and order.line_items:
            b.items(order.line_items, order.currency or "CAD", total=order.total_price)
        b.p("A few tips to keep your pieces beautiful:")
        b.bullets(
            [
                "Store in a breathable garment bag, away from direct sunlight",
                "Steam rather than iron lace, tulle and satin",
                "Dry clean after wearing; spot-test any stain remover first",
            ]
        )
        b.button(
            "Track your order",
            (order.order_status_url if order and order.order_status_url else None) or settings.STORE_URL,
        )
    elif ctx.step == 2:
        b = EmailBuilder("How did we do?", "Your review helps other families choose")
        b.heading("How did we do?")
        b.p(_hi(ctx))
        b.p("We hope your order arrived safely and that the day was everything you hoped for.")
        b.p(
            "Would you take a minute to leave a review? It helps other families choose with confidence, and it means a lot to us."
        )
        b.button("Leave a review", _url(settings.REVIEW_URL))
    else:
        b = EmailBuilder("Complete the look", "Finishing touches that pair perfectly")
        b.heading("Complete the look")
        b.p(_hi(ctx))
        b.p("The finishing touches make all the difference. Customers who bought similar pieces also loved:")
        b.bullets(
            [
                "Veils, headbands and hair accessories",
                "Shoes, socks and tights",
                "Keepsake boxes and personalised gifts",
            ]
        )
        b.button("Shop accessories", _url(settings.CROSS_SELL_URL, "/collections/accessories"))
    b.signoff()
    return b


# ---------- Win-back ----------


def win_back(ctx: TemplateContext) -> EmailBuilder:
    if ctx.step == 1:
        subject = f"We miss you, {ctx.first_name}" if ctx.first_name else "It's been a while"
        b = EmailBuilder(subject, "See what's new since your last visit")
        b.heading("It's been a while")
        b.p(_hi(ctx))
        b.p("We've added lots of new pieces since your last visit, for every celebration on the calendar.")
        b.button("See what's new", _url(settings.NEW_ARRIVALS_URL, "/collections/new-arrivals"))
    else:
        code = settings.WINBACK_DISCOUNT_CODE
        if code:
            b = EmailBuilder("A little something to welcome you back", "A thank-you for being a past customer")
            b.heading("Welcome back")
            b.p(_hi(ctx))
            b.p("As a thank-you for being part of our story, here's a little something off your next order.")
            b.code(code, "Your welcome-back code")
        else:
            b = EmailBuilder("Still thinking of you", "Something for every occasion this season")
            b.heading("Still thinking of you")
            b.p(_hi(ctx))
            b.p("Whatever you're celebrating next, we'd love to help you find something special for it.")
        b.button("Shop now", settings.STORE_URL)
    b.signoff()
    return b


# ---------- Seasonal ----------


def seasonal_campaign(ctx: TemplateContext) -> EmailBuilder:
    c = seasonal.BY_KEY[ctx.campaign_key or seasonal.CAMPAIGNS[0].key]
    b = EmailBuilder(c.subject, c.preheader)
    b.heading(c.heading)
    b.p(_hi(ctx))
    for para in c.paragraphs:
        b.p(para)
    if c.bullets:
        b.bullets(list(c.bullets))
    b.button(c.button_label, settings.STORE_URL.rstrip("/") + c.button_path)
    b.signoff()
    return b


TEMPLATES: dict[str, Callable[[TemplateContext], EmailBuilder]] = {
    "abandoned_cart": abandoned_cart,
    "welcome": welcome,
    "post_purchase": post_purchase,
    "win_back": win_back,
    "seasonal": seasonal_campaign,
}

FOOTER_REASONS = {
    "abandoned_cart": "You're receiving this because you started a checkout at {store}.",
    "welcome": "You're receiving this because you subscribed to emails from {store}.",
    "post_purchase": "You're receiving this because you placed an order with {store}.",
    "win_back": "You're receiving this because you're a customer of {store}.",
    "seasonal": "You're receiving this because you're a customer or subscriber of {store}.",
}


def build(flow_key: str, ctx: TemplateContext) -> EmailBuilder:
    return TEMPLATES[flow_key](ctx)


def footer_reason(flow_key: str) -> str:
    return FOOTER_REASONS[flow_key].format(store=settings.STORE_NAME)
