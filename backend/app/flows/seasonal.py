"""The seasonal campaign calendar. Each campaign goes out once a year to every eligible customer."""

from collections.abc import Callable
from dataclasses import dataclass
from datetime import date, timedelta

# A campaign is still sent if the worker first sees it within this many days of its date.
SEND_WINDOW_DAYS = 7


def easter(year: int) -> date:
    """Western Easter Sunday (anonymous Gregorian algorithm)."""
    a = year % 19
    b, c = divmod(year, 100)
    d, e = divmod(b, 4)
    f = (b + 8) // 25
    g = (b - f + 1) // 3
    h = (19 * a + b - d - g + 15) % 30
    i, k = divmod(c, 4)
    l = (32 + 2 * e + 2 * i - h - k) % 7  # noqa: E741  (names follow the published algorithm)
    m = (a + 11 * h + 22 * l) // 451
    month, day = divmod(h + l - 7 * m + 114, 31)
    return date(year, month, day + 1)


@dataclass(frozen=True)
class SeasonalCampaign:
    key: str
    name: str
    send_date: Callable[[int], date]
    subject: str
    preheader: str
    heading: str
    paragraphs: tuple[str, ...]
    bullets: tuple[str, ...]
    button_label: str
    button_path: str


CAMPAIGNS: list[SeasonalCampaign] = [
    SeasonalCampaign(
        key="first_communion",
        name="First Communion season",
        send_date=lambda y: date(y, 2, 1),
        subject="First Communion season is here",
        preheader="Dresses, suits, veils and keepsakes for the big day",
        heading="Get ready for First Communion",
        paragraphs=(
            "Communion season runs from spring into early summer, and the most popular sizes go quickly.",
            "Order 4 to 6 weeks ahead to leave time for any alterations.",
        ),
        bullets=("Dresses and suits in every size", "Veils, headpieces and gloves", "Rosaries and keepsake boxes"),
        button_label="Shop the Communion collection",
        button_path="/collections/first-communion",
    ),
    SeasonalCampaign(
        key="easter",
        name="Easter",
        send_date=lambda y: easter(y) - timedelta(days=21),
        subject="Easter Sunday is three weeks away",
        preheader="Spring dresses and outfits for the whole family",
        heading="Dressed for Easter Sunday",
        paragraphs=(
            "Easter is three weeks away. Our spring collection is in, with soft pastels, florals and little suits for the family photo.",
        ),
        bullets=("Spring and floral dresses", "Matching sibling outfits", "Hats, bows and shoes"),
        button_label="Shop Easter outfits",
        button_path="/collections/easter",
    ),
    SeasonalCampaign(
        key="baptism",
        name="Baptism season",
        send_date=lambda y: date(y, 4, 15),
        subject="Christening gowns for baptism season",
        preheader="Heirloom gowns, blankets and gifts",
        heading="Baptism and christening season",
        paragraphs=(
            "Late spring and summer is the busiest time of year for baptisms. Find heirloom-quality gowns, rompers and blankets made to be passed down.",
        ),
        bullets=("Christening gowns and rompers", "Embroidered blankets and bonnets", "Godparent and keepsake gifts"),
        button_label="Shop christening wear",
        button_path="/collections/baptism",
    ),
    SeasonalCampaign(
        key="back_to_church",
        name="Back to church",
        send_date=lambda y: date(y, 9, 1),
        subject="Sunday best for the new season",
        preheader="Fresh fall pieces for Sunday mornings",
        heading="Back to Sunday best",
        paragraphs=(
            "Kids grow fast over the summer. Get ready for fall Sundays with dresses, cardigans and little suits that fit.",
        ),
        bullets=("Fall dresses and cardigans", "Boys' vests and trousers", "Tights, shoes and accessories"),
        button_label="Shop fall Sunday wear",
        button_path="/collections/sunday-best",
    ),
    SeasonalCampaign(
        key="christmas",
        name="Christmas",
        send_date=lambda y: date(y, 11, 15),
        subject="Christmas dresses are here",
        preheader="Velvet, tartan and sparkle for the holidays",
        heading="Holiday dressing, sorted",
        paragraphs=(
            "From Christmas Eve Mass to the family photo, our holiday collection is in. Order by mid-December for Christmas delivery.",
        ),
        bullets=("Velvet and tartan dresses", "Little suits and bow ties", "Gift cards for last-minute shoppers"),
        button_label="Shop the holiday collection",
        button_path="/collections/christmas",
    ),
]

BY_KEY = {c.key: c for c in CAMPAIGNS}


def active_campaigns(today: date) -> list[tuple[SeasonalCampaign, date]]:
    """Campaigns whose send window includes `today` (a store-local date)."""
    out = []
    for c in CAMPAIGNS:
        d = c.send_date(today.year)
        if d <= today <= d + timedelta(days=SEND_WINDOW_DAYS):
            out.append((c, d))
    return out


def calendar(today: date) -> list[tuple[SeasonalCampaign, date]]:
    """Each campaign with its next (or current) send date, soonest first."""
    out = []
    for c in CAMPAIGNS:
        d = c.send_date(today.year)
        if d + timedelta(days=SEND_WINDOW_DAYS) < today:
            d = c.send_date(today.year + 1)
        out.append((c, d))
    return sorted(out, key=lambda x: x[1])
