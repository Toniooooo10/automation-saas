"""Build the portfolio demo database by simulating a boutique's history through the real engine.

    python -m app.demo.seed --reset

Only runs with DEMO_MODE=true, because --reset wipes every table.
Phase 1: a year of order history before the app was "installed" (flows off).
Phase 2: about five months with every flow on, worker running hourly, customers responding to emails.
"""

import argparse
import heapq
import logging
import sys
import time as clock
from datetime import datetime, time, timedelta

from app.core.config import settings
from app.core.database import SessionLocal, as_utc, set_clock, store_tz, to_local, utcnow
from app.demo.simulator import MONTH_DEMAND, Simulator
from app.flows import engine
from app.flows.definitions import FLOWS
from app.models import AbandonedCart, Customer, EmailCampaign, FlowEnrollment, FlowSetting, JobRun, Order


def reset(db) -> None:
    for model in (Order, EmailCampaign, FlowEnrollment, AbandonedCart, Customer, FlowSetting, JobRun):
        db.query(model).delete()
    db.commit()


def local_midnights(start: datetime, end: datetime):
    day = to_local(start).date()
    while True:
        midnight = as_utc(datetime.combine(day, time.min, tzinfo=store_tz()))
        if midnight > end:
            return
        yield midnight
        day += timedelta(days=1)


def seed(days: int = 150, history_days: int = 365, rng_seed: int = 7, quiet: bool = False) -> dict:
    say = (lambda *a: None) if quiet else (lambda *a: print(*a, flush=True))
    started = clock.monotonic()
    now = utcnow()
    install = now - timedelta(days=days)
    history_start = install - timedelta(days=history_days)
    sim = Simulator(seed=rng_seed)

    with SessionLocal() as db:
        # Phase 1: order history from before the app was installed. No flows, no emails.
        for key in FLOWS:
            engine.set_enabled(db, key, False)
        for midnight in local_midnights(history_start, install):
            demand = MONTH_DEMAND[to_local(midnight).month]
            for _ in range(sim._poisson(2.6 * demand)):
                at = sim._shop_time(midnight)
                person = (sim.rng.random() < 0.3 and sim.existing_person(db)) or sim.new_person()
                sim.schedule(at, "order", {"payload": sim.order_payload(person, sim.pick_items(sim.season_at(at)), at)})
            while sim.events and sim.events[0][0] < midnight + timedelta(days=1):
                at, _, kind, data = heapq.heappop(sim.events)
                set_clock(at)
                sim.handle(db, kind, data, at)
        say(f"History: {db.query(Order).count()} orders from {db.query(Customer).count()} customers")

        # Phase 2: install the app. Turn every flow on and simulate day by day.
        set_clock(install)
        for key in FLOWS:
            engine.set_enabled(db, key, True)
        for midnight in local_midnights(install, now):
            sim.schedule_day(db, midnight)

    last_report = [install]

    def progress(t: datetime) -> None:
        if t - last_report[0] >= timedelta(days=30):
            last_report[0] = t
            say(f"  simulated up to {to_local(t):%Y-%m-%d}")

    sim.run_until(now, progress=progress)
    set_clock(None)

    with SessionLocal() as db:
        result = {
            "customers": db.query(Customer).count(),
            "orders": db.query(Order).count(),
            "automated_orders": db.query(Order).filter(Order.attributed_flow.is_not(None)).count(),
            "carts": db.query(AbandonedCart).count(),
            "recovered_carts": db.query(AbandonedCart).filter(AbandonedCart.recovered.is_(True)).count(),
            "emails_sent": db.query(EmailCampaign).filter(EmailCampaign.status == "sent").count(),
            "active_enrollments": db.query(FlowEnrollment).filter(FlowEnrollment.status == "active").count(),
            "seconds": round(clock.monotonic() - started, 1),
        }
    say("Done:", ", ".join(f"{k}={v}" for k, v in result.items()))
    return result


def main() -> None:
    parser = argparse.ArgumentParser(description="Generate the portfolio demo data")
    parser.add_argument("--reset", action="store_true", help="wipe all data first")
    parser.add_argument("--if-empty", action="store_true", help="only seed when there are no orders yet")
    parser.add_argument("--days", type=int, default=150, help="days of simulated activity with flows on")
    parser.add_argument("--seed", type=int, default=7, help="random seed")
    args = parser.parse_args()
    logging.basicConfig(level=logging.WARNING)

    if not settings.DEMO_MODE:
        sys.exit("Refusing to seed: set DEMO_MODE=true (seeding is for demo databases only).")
    with SessionLocal() as db:
        if args.if_empty and db.query(Order).count():
            print("Demo data already present; skipping.")
            return
        if args.reset:
            reset(db)
        elif db.query(Order).count():
            sys.exit("Database already has data. Use --reset to replace it.")
    seed(days=args.days, rng_seed=args.seed)


if __name__ == "__main__":
    main()
