from dataclasses import dataclass
from datetime import timedelta

from app.core.config import settings


@dataclass(frozen=True)
class Step:
    name: str
    # Wait before this step: after enrolment for the first step, after the previous email otherwise.
    delay: timedelta


@dataclass(frozen=True)
class FlowDef:
    key: str
    name: str
    category: str
    description: str
    trigger: str
    steps: tuple[Step, ...]
    # "checkout": started a checkout (abandoned cart). "express": opted in to marketing.
    # "implied": opted in, or bought within the last 2 years (CASL implied consent).
    # "owner": internal report to the store owner.
    consent: str
    exit_on_order: bool = False
    # Only one active run per customer (e.g. don't stack thank-you series for back-to-back orders).
    single_active: bool = False


def _cart_steps() -> tuple[Step, ...]:
    """Cart delays are configured as hours after abandonment; steps store the gap from the previous one."""
    hours = settings.email_delays
    steps = []
    for i, h in enumerate(hours):
        name = "Reminder" if i == 0 else ("Last chance" if i == len(hours) - 1 else "Follow-up")
        steps.append(Step(name, timedelta(hours=h - (hours[i - 1] if i else 0))))
    return tuple(steps)


FLOWS: dict[str, FlowDef] = {
    f.key: f
    for f in [
        FlowDef(
            key="abandoned_cart",
            name="Abandoned cart",
            category="Recovery",
            description="Brings shoppers back to checkouts they left behind. Stops the moment they buy.",
            trigger="Shopper starts a checkout and doesn't finish",
            steps=_cart_steps(),
            consent="checkout",
        ),
        FlowDef(
            key="welcome",
            name="Welcome series",
            category="Nurture",
            description="Introduces new subscribers to the store, helps with sizing, and nudges a first order.",
            trigger="Customer subscribes to email marketing",
            steps=(
                Step("Welcome", timedelta(0)),
                Step("Finding the perfect fit", timedelta(days=2)),
                Step("First-order nudge", timedelta(days=3)),
            ),
            consent="express",
            exit_on_order=True,
        ),
        FlowDef(
            key="post_purchase",
            name="Post-purchase",
            category="Retention",
            description="Thanks the customer, asks for a review once the order has arrived, then suggests pieces to complete the look.",
            trigger="Customer places an order",
            steps=(
                Step("Thank you", timedelta(days=1)),
                Step("Review request", timedelta(days=9)),
                Step("Complete the look", timedelta(days=11)),
            ),
            consent="implied",
            single_active=True,
        ),
        FlowDef(
            key="win_back",
            name="Win-back",
            category="Retention",
            description=f"Re-engages customers who haven't ordered in {settings.WINBACK_DAYS} days.",
            trigger=f"No order for {settings.WINBACK_DAYS} days",
            steps=(
                Step("We miss you", timedelta(0)),
                Step("Come-back offer", timedelta(days=7)),
            ),
            consent="implied",
            exit_on_order=True,
        ),
        FlowDef(
            key="seasonal",
            name="Seasonal campaigns",
            category="Campaigns",
            description="Sends each campaign on the seasonal calendar (First Communion, Easter, baptism season, back-to-church, Christmas) to every eligible customer.",
            trigger="Campaign date on the seasonal calendar",
            steps=(Step("Campaign email", timedelta(0)),),
            consent="implied",
        ),
        FlowDef(
            key="daily_summary",
            name="Daily sales summary",
            category="Owner reports",
            description="Emails the owner yesterday's sales, recovered revenue and top products every morning.",
            trigger=f"Every day at {settings.DAILY_SUMMARY_HOUR}:00 store time",
            steps=(),
            consent="owner",
        ),
    ]
}

CUSTOMER_FLOWS = [k for k, f in FLOWS.items() if f.consent != "owner"]
