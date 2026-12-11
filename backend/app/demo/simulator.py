"""A shopper simulator for the portfolio demo.

It produces Shopify-shaped webhook payloads (checkouts, orders, sign-ups) and feeds them through
the real services, runs the real worker, and has simulated customers open, click and buy in
response to the emails the flows send. All demo numbers come from the actual engine.

Used two ways:
- seed.py runs it over months of simulated time (moving the app clock) to build history
- the demo worker runs it live at a gentle pace so the dashboard keeps moving
"""

import heapq
import itertools
import logging
import random
import zlib
from datetime import datetime, timedelta

from sqlalchemy.orm import Session

from app import worker
from app.core.database import SessionLocal, as_utc, set_clock, to_local, utcnow
from app.flows import engine, scans
from app.models import AbandonedCart, Customer, EmailCampaign
from app.shopify import ingest

log = logging.getLogger(__name__)

FIRST = [
    "Sophia",
    "Olivia",
    "Isabella",
    "Mia",
    "Emma",
    "Ava",
    "Lucia",
    "Grace",
    "Chloe",
    "Elena",
    "Maria",
    "Sofia",
    "Gabriela",
    "Natalie",
    "Hannah",
    "Claire",
    "Anna",
    "Teresa",
    "Julia",
    "Rosa",
    "Daniela",
    "Camila",
    "Victoria",
    "Amelia",
    "Leah",
    "Michael",
    "Daniel",
    "James",
    "Luca",
    "Marco",
    "Joseph",
    "David",
    "Anthony",
    "Matthew",
]
LAST = [
    "Rossi",
    "Silva",
    "Kowalski",
    "Nguyen",
    "Santos",
    "Murphy",
    "Garcia",
    "Russo",
    "Costa",
    "Novak",
    "Martin",
    "Fernandes",
    "Walsh",
    "Lopez",
    "Ricci",
    "Brennan",
    "Dubois",
    "Moreau",
    "Kelly",
    "Pereira",
    "Romano",
    "Byrne",
    "Ferreira",
    "Esposito",
    "Gallagher",
    "Reyes",
    "Bianchi",
    "Doyle",
    "Marino",
    "Oliveira",
]

# (title, price, season tag, weight)
CATALOG = [
    ("Ivory Lace Communion Dress", "149.00", "communion", 6),
    ("Satin Tea-Length Communion Dress", "179.00", "communion", 4),
    ("Boys' Linen Communion Suit", "169.00", "communion", 3),
    ("Tulle Communion Veil", "39.00", "communion", 5),
    ("Heirloom Christening Gown", "189.00", "baptism", 4),
    ("Embroidered Baptism Romper", "89.00", "baptism", 4),
    ("Personalised Baptism Blanket", "64.00", "baptism", 4),
    ("Silk Christening Bonnet", "34.00", "baptism", 3),
    ("Flower Girl Tulle Dress", "119.00", "any", 5),
    ("Floral Easter Dress", "79.00", "easter", 3),
    ("Velvet Christmas Dress", "89.00", "christmas", 4),
    ("Tartan Holiday Dress", "84.00", "christmas", 3),
    ("Boys' Holiday Vest Set", "72.00", "christmas", 2),
    ("Pearl Flower Headband", "34.00", "any", 6),
    ("White Mary Jane Shoes", "45.00", "any", 5),
    ("Rosary Keepsake Box", "38.00", "any", 4),
    ("Knit Sunday Cardigan", "52.00", "any", 3),
]

# Seasonal demand by month (shop traffic multiplier).
MONTH_DEMAND = {1: 0.8, 2: 1.2, 3: 1.5, 4: 1.7, 5: 1.6, 6: 1.1, 7: 0.8, 8: 0.9, 9: 1.1, 10: 1.0, 11: 1.3, 12: 1.4}
SEASON_BY_MONTH = {
    2: "communion",
    3: "communion",
    4: "baptism",
    5: "baptism",
    6: "baptism",
    11: "christmas",
    12: "christmas",
}
CAMPAIGN_SEASON = {"first_communion": "communion", "easter": "easter", "baptism": "baptism", "christmas": "christmas"}

# Customer response to each flow: P(open), P(click | open), P(buy | click)
RESPONSE = {
    "abandoned_cart": (0.52, 0.34, 0.42),
    "welcome": (0.58, 0.22, 0.20),
    "post_purchase": (0.62, 0.16, 0.14),
    "win_back": (0.40, 0.18, 0.22),
    "seasonal": (0.46, 0.20, 0.16),
}

CHECKOUTS_PER_DAY = 5.5
SIGNUPS_PER_DAY = 1.4
COMPLETION_RATE = 0.66  # checkouts that finish without help
UNSUBSCRIBE_RATE = 0.006  # of opened emails


class Simulator:
    def __init__(self, seed: int | None = None, store_domain: str = "demo-boutique.example.com"):
        self.rng = random.Random(seed)
        self.domain = store_domain
        self.events: list = []
        self.counter = itertools.count()
        self.id_seq = itertools.count(int(self.rng.random() * 1e6) + 1_000_000)
        self.last_campaign_id = 0
        self.email_n = itertools.count(1)

    # ---------- people and products ----------

    def new_person(self) -> dict:
        first, last = self.rng.choice(FIRST), self.rng.choice(LAST)
        return {
            "id": next(self.id_seq),
            "first_name": first,
            "last_name": last,
            "email": f"{first}.{last}{next(self.email_n)}@example.com".lower(),
        }

    def existing_person(self, db: Session) -> dict | None:
        count = db.query(Customer).count()
        if not count:
            return None
        c = db.query(Customer).offset(self.rng.randrange(count)).first()
        return {"id": c.shopify_customer_id, "first_name": c.first_name, "last_name": c.last_name, "email": c.email}

    def pick_items(self, season: str | None) -> list[dict]:
        weights = [w * (4 if season and tag == season else 1) for _, _, tag, w in CATALOG]
        picks = self.rng.choices(CATALOG, weights=weights, k=self.rng.choices([1, 2, 3], [0.55, 0.33, 0.12])[0])
        items = {}
        for title, price, _, _ in picks:
            items.setdefault(
                title, {"title": title, "price": price, "quantity": 0, "product_id": zlib.crc32(title.encode())}
            )
            items[title]["quantity"] += 1
        return list(items.values())

    @staticmethod
    def total(items: list[dict]) -> str:
        return f"{sum(float(i['price']) * i['quantity'] for i in items):.2f}"

    # ---------- payloads ----------

    def checkout_payload(self, person: dict, items: list[dict], at: datetime, marketing: bool) -> dict:
        token = f"demo{next(self.id_seq)}"
        return {
            "id": next(self.id_seq),
            "token": token,
            "email": person["email"],
            "abandoned_checkout_url": f"https://{self.domain}/checkouts/{token}/recover",
            "total_price": self.total(items),
            "currency": "CAD",
            "created_at": at.isoformat(),
            "updated_at": at.isoformat(),
            "completed_at": None,
            "buyer_accepts_marketing": marketing,
            "customer": person,
            "line_items": items,
        }

    def order_payload(
        self, person: dict, items: list[dict], at: datetime, checkout_token: str | None = None, total: str | None = None
    ) -> dict:
        oid = next(self.id_seq)
        return {
            "id": oid,
            "name": f"#{1000 + oid % 100000}",
            "email": person["email"],
            "total_price": total or self.total(items),
            "currency": "CAD",
            "created_at": at.isoformat(),
            "checkout_token": checkout_token,
            "order_status_url": f"https://{self.domain}/orders/{oid}",
            "customer": {k: person[k] for k in ("id", "first_name", "last_name", "email")},
            "line_items": items,
        }

    # ---------- event queue ----------

    def schedule(self, at: datetime, kind: str, data: dict) -> None:
        heapq.heappush(self.events, (at, next(self.counter), kind, data))

    def season_at(self, at: datetime) -> str | None:
        return SEASON_BY_MONTH.get(to_local(at).month)

    def schedule_day(self, db: Session, day_start: datetime, scale: float = 1.0) -> None:
        """Queue one day of shopper arrivals."""
        demand = MONTH_DEMAND[to_local(day_start).month] * scale
        for _ in range(self._poisson(CHECKOUTS_PER_DAY * demand)):
            self.schedule(self._shop_time(day_start), "checkout", {})
        for _ in range(self._poisson(SIGNUPS_PER_DAY * scale)):
            self.schedule(self._shop_time(day_start), "signup", {})

    def _shop_time(self, day_start: datetime) -> datetime:
        # Busiest in the evening, store time.
        hour = min(23.9, max(7.0, self.rng.gauss(19, 3.5)))
        return day_start + timedelta(hours=hour)

    def _poisson(self, lam: float) -> int:
        n, p, limit = 0, 1.0, pow(2.718281828, -lam)
        while True:
            p *= self.rng.random()
            if p <= limit:
                return n
            n += 1

    # ---------- handlers ----------

    def handle(self, db: Session, kind: str, data: dict, at: datetime) -> str:
        if kind == "checkout":
            return self.on_checkout(db, at, **data)
        if kind == "order":
            ingest.record_order(db, data["payload"])
            return "order"
        if kind == "signup":
            person = data.get("person") or self.new_person()
            ingest.record_customer(db, {**person, "email_marketing_consent": {"state": "subscribed"}})
            return "signup"
        if kind == "unsubscribe":
            c = db.get(EmailCampaign, data["campaign_id"])
            if c is not None and c.customer is not None and not c.customer.unsubscribed:
                c.customer.unsubscribed, c.customer.unsubscribed_at = True, at
                db.commit()
            return kind
        if kind in ("open", "click"):
            c = db.get(EmailCampaign, data["campaign_id"])
            if c is not None:
                if not c.opened:
                    c.opened, c.opened_at = True, at
                if kind == "click" and not c.clicked:
                    c.clicked, c.clicked_at = True, at
                db.commit()
            return kind
        return "unknown"

    def on_checkout(self, db: Session, at: datetime, abandon: bool | None = None, person: dict | None = None) -> str:
        if person is None:
            person = (self.rng.random() < 0.35 and self.existing_person(db)) or self.new_person()
        items = self.pick_items(self.season_at(at))
        payload = self.checkout_payload(person, items, at, marketing=self.rng.random() < 0.45)
        ingest.upsert_checkout(db, payload)
        if abandon is None:
            abandon = self.rng.random() > COMPLETION_RATE
        if not abandon:
            self.schedule(
                at + timedelta(minutes=self.rng.uniform(3, 25)),
                "order",
                {
                    "payload": self.order_payload(
                        person, items, at + timedelta(minutes=25), payload["token"], payload["total_price"]
                    )
                },
            )
        return "abandoned_checkout" if abandon else "checkout"

    def react_to_new_emails(self, db: Session) -> None:
        """Simulated recipients open, click and sometimes buy."""
        new = (
            db.query(EmailCampaign)
            .filter(EmailCampaign.id > self.last_campaign_id, EmailCampaign.status == "sent")
            .order_by(EmailCampaign.id)
            .all()
        )
        for c in new:
            self.last_campaign_id = max(self.last_campaign_id, c.id)
            p_open, p_click, p_buy = RESPONSE.get(c.flow_key, (0.4, 0.1, 0.1))
            if self.rng.random() > p_open:
                continue
            opened = as_utc(c.sent_at) + timedelta(minutes=self.rng.expovariate(1 / 150))
            self.schedule(opened, "open", {"campaign_id": c.id})
            if self.rng.random() < UNSUBSCRIBE_RATE:
                self.schedule(opened + timedelta(minutes=2), "unsubscribe", {"campaign_id": c.id})
                continue
            if self.rng.random() > p_click:
                continue
            clicked = opened + timedelta(minutes=self.rng.uniform(0.5, 20))
            self.schedule(clicked, "click", {"campaign_id": c.id})
            if self.rng.random() > p_buy or c.customer is None:
                continue
            person = {
                "id": c.customer.shopify_customer_id,
                "first_name": c.customer.first_name,
                "last_name": c.customer.last_name,
                "email": c.customer.email,
            }
            if c.flow_key == "abandoned_cart" and c.cart is not None:
                cart: AbandonedCart = c.cart
                at = clicked + timedelta(minutes=self.rng.uniform(4, 60))
                self.schedule(
                    at,
                    "order",
                    {
                        "payload": self.order_payload(
                            person, cart.cart_items, at, cart.checkout_token, f"{float(cart.cart_total):.2f}"
                        )
                    },
                )
            else:
                season = None
                if c.flow_key == "seasonal" and c.enrollment is not None:
                    season = CAMPAIGN_SEASON.get((c.enrollment.context or {}).get("campaign"))
                at = clicked + timedelta(minutes=self.rng.uniform(10, 60 * 36))
                self.schedule(at, "order", {"payload": self.order_payload(person, self.pick_items(season), at)})

    def run_worker(self, db: Session) -> None:
        worker.run_cart_emails()
        scans.run_scans(db)
        engine.run_due_enrollments(db)
        self.react_to_new_emails(db)

    # ---------- driving ----------

    def run_until(self, end: datetime, tick: timedelta = timedelta(hours=1), progress=None) -> None:
        """Simulated time: advance the app clock from event to event, running the worker every tick."""
        next_tick = utcnow()
        with SessionLocal() as db:
            while True:
                next_event = self.events[0][0] if self.events else None
                if next_tick > end and (next_event is None or next_event > end):
                    break
                if next_event is not None and next_event <= end and next_event < next_tick:
                    at, _, kind, data = heapq.heappop(self.events)
                    set_clock(at)
                    self.handle(db, kind, data, at)
                else:
                    set_clock(next_tick)
                    self.run_worker(db)
                    if progress:
                        progress(next_tick)
                    next_tick += tick

    def run_due_live(self, db: Session) -> int:
        """Real time: handle events that have come due. Used by the demo worker."""
        now = utcnow()
        handled = 0
        while self.events and self.events[0][0] <= now:
            at, _, kind, data = heapq.heappop(self.events)
            self.handle(db, kind, data, now)
            handled += 1
        return handled

    def live_tick(self, db: Session, seconds: float) -> None:
        """Gentle ambient traffic for a running demo: about a checkout every 45 minutes."""
        now = utcnow()
        rate = seconds / (45 * 60)
        if self.rng.random() < rate:
            self.schedule(now, "checkout", {})
        if self.rng.random() < rate / 3:
            self.schedule(now, "signup", {})
        self.run_due_live(db)
        self.react_to_new_emails(db)
