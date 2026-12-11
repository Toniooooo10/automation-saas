"""Numbers for the dashboard and the owner's daily summary email."""

from collections import Counter, defaultdict
from datetime import date, datetime, time, timedelta

from sqlalchemy import Integer, cast, func
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.database import as_utc, store_tz, to_local, utcnow
from app.flows import seasonal
from app.flows.definitions import CUSTOMER_FLOWS, FLOWS
from app.messaging.layout import EmailBuilder, RenderedEmail, money
from app.models import AbandonedCart, EmailCampaign, FlowEnrollment, Order


def local_day_bounds(day: date) -> tuple[datetime, datetime]:
    """UTC start/end of a store-local calendar day."""
    start = datetime.combine(day, time.min, tzinfo=store_tz())
    end = datetime.combine(day + timedelta(days=1), time.min, tzinfo=store_tz())
    return as_utc(start), as_utc(end)


def _sum(values) -> float:
    return round(float(sum(values)), 2)


# ---------- Per-flow performance ----------


def flow_stats(db: Session, since: datetime | None = None) -> dict[str, dict]:
    stats = {
        k: {"sent": 0, "opened": 0, "clicked": 0, "failed": 0, "orders": 0, "revenue": 0.0, "enrolled": 0, "active": 0}
        for k in CUSTOMER_FLOWS
    }

    q = db.query(
        EmailCampaign.flow_key,
        EmailCampaign.status,
        func.count(),
        func.sum(cast(EmailCampaign.opened, Integer)),
        func.sum(cast(EmailCampaign.clicked, Integer)),
    )
    if since:
        q = q.filter(EmailCampaign.created_at >= since)
    for flow_key, status, count, opened, clicked in q.group_by(EmailCampaign.flow_key, EmailCampaign.status):
        s = stats.get(flow_key)
        if s is None:
            continue
        if status == "sent":
            s["sent"] += count
            s["opened"] += int(opened or 0)
            s["clicked"] += int(clicked or 0)
        elif status == "failed":
            s["failed"] += count

    oq = db.query(Order.attributed_flow, func.count(), func.coalesce(func.sum(Order.total_price), 0)).filter(
        Order.attributed_flow.is_not(None)
    )
    if since:
        oq = oq.filter(Order.placed_at >= since)
    for flow_key, count, revenue in oq.group_by(Order.attributed_flow):
        if flow_key in stats:
            stats[flow_key]["orders"] = count
            stats[flow_key]["revenue"] = round(float(revenue), 2)

    eq = db.query(FlowEnrollment.flow_key, FlowEnrollment.status, func.count())
    if since:
        eq = eq.filter(FlowEnrollment.enrolled_at >= since)
    for flow_key, status, count in eq.group_by(FlowEnrollment.flow_key, FlowEnrollment.status):
        if flow_key in stats:
            stats[flow_key]["enrolled"] += count
            if status == "active":
                stats[flow_key]["active"] += count

    # The cart flow tracks its runs on the carts themselves.
    cq = db.query(AbandonedCart).filter(AbandonedCart.sequence_step > 0)
    if since:
        cq = cq.filter(AbandonedCart.abandoned_at >= since)
    stats["abandoned_cart"]["enrolled"] = cq.count()
    stats["abandoned_cart"]["active"] = (
        db.query(func.count(AbandonedCart.id))
        .filter(AbandonedCart.next_email_at.is_not(None), AbandonedCart.completed_at.is_(None))
        .scalar()
        or 0
    )

    for s in stats.values():
        s["open_rate"] = round(100 * s["opened"] / s["sent"], 1) if s["sent"] else 0.0
        s["click_rate"] = round(100 * s["clicked"] / s["sent"], 1) if s["sent"] else 0.0
    return stats


# ---------- Dashboard overview ----------


def overview(db: Session, days: int = 30) -> dict:
    now = utcnow()
    today = to_local(now).date()
    first_day = today - timedelta(days=days - 1)
    since, _ = local_day_bounds(first_day)
    prev_since, _ = local_day_bounds(first_day - timedelta(days=days))

    orders = db.query(Order).filter(Order.placed_at >= prev_since).all()
    current = [o for o in orders if as_utc(o.placed_at) >= since]
    previous = [o for o in orders if as_utc(o.placed_at) < since]

    series = {
        first_day + timedelta(days=i): {"revenue": 0.0, "automated": 0.0, **{k: 0.0 for k in CUSTOMER_FLOWS}}
        for i in range(days)
    }
    for o in current:
        d = to_local(o.placed_at).date()
        if d in series:
            amount = float(o.total_price or 0)
            series[d]["revenue"] += amount
            if o.attributed_flow:
                series[d]["automated"] += amount
                series[d][o.attributed_flow] = series[d].get(o.attributed_flow, 0.0) + amount

    revenue = _sum(float(o.total_price or 0) for o in current)
    automated = _sum(float(o.total_price or 0) for o in current if o.attributed_flow)
    prev_revenue = _sum(float(o.total_price or 0) for o in previous)
    prev_automated = _sum(float(o.total_price or 0) for o in previous if o.attributed_flow)

    sent_q = db.query(EmailCampaign).filter(EmailCampaign.status == "sent", EmailCampaign.sent_at >= since)
    sent = sent_q.count()
    opened = sent_q.filter(EmailCampaign.opened.is_(True)).count()
    clicked = sent_q.filter(EmailCampaign.clicked.is_(True)).count()

    carts_emailed = (
        db.query(AbandonedCart).filter(AbandonedCart.sequence_step > 0, AbandonedCart.abandoned_at >= since).count()
    )
    carts_recovered = (
        db.query(AbandonedCart).filter(AbandonedCart.recovered.is_(True), AbandonedCart.abandoned_at >= since).count()
    )

    def change(cur: float, prev: float) -> float | None:
        return round(100 * (cur - prev) / prev, 1) if prev else None

    return {
        "store_name": settings.STORE_NAME,
        "currency": (current[-1].currency if current else None) or "CAD",
        "days": days,
        "revenue": revenue,
        "revenue_change": change(revenue, prev_revenue),
        "automated_revenue": automated,
        "automated_revenue_change": change(automated, prev_automated),
        "automated_share": round(100 * automated / revenue, 1) if revenue else 0.0,
        "orders": len(current),
        "automated_orders": sum(1 for o in current if o.attributed_flow),
        "aov": round(revenue / len(current), 2) if current else 0.0,
        "emails_sent": sent,
        "open_rate": round(100 * opened / sent, 1) if sent else 0.0,
        "click_rate": round(100 * clicked / sent, 1) if sent else 0.0,
        "carts_emailed": carts_emailed,
        "carts_recovered": carts_recovered,
        "cart_recovery_rate": round(100 * carts_recovered / carts_emailed, 1) if carts_emailed else 0.0,
        "series": [{"date": d.isoformat(), **{k: round(v, 2) for k, v in vals.items()}} for d, vals in series.items()],
        "flows": flow_stats(db, since),
    }


def activity(db: Session, limit: int = 25) -> list[dict]:
    """Recent events across all flows, newest first."""
    events = []
    for c in (
        db.query(EmailCampaign)
        .filter(EmailCampaign.status.in_(["sent", "failed"]))
        .order_by(EmailCampaign.id.desc())
        .limit(limit)
    ):
        email = c.customer.email if c.customer else (c.cart.email if c.cart else None)
        events.append(
            {
                "type": "email_failed" if c.status == "failed" else "email_sent",
                "at": (c.sent_at or c.created_at).isoformat() if (c.sent_at or c.created_at) else None,
                "flow": c.flow_key,
                "flow_name": FLOWS[c.flow_key].name if c.flow_key in FLOWS else c.flow_key,
                "email": email,
                "detail": c.subject,
                "clicked": bool(c.clicked),
                "opened": bool(c.opened),
            }
        )
    for o in db.query(Order).filter(Order.attributed_flow.is_not(None)).order_by(Order.placed_at.desc()).limit(limit):
        events.append(
            {
                "type": "order_attributed",
                "at": as_utc(o.placed_at).isoformat(),
                "flow": o.attributed_flow,
                "flow_name": FLOWS[o.attributed_flow].name if o.attributed_flow in FLOWS else o.attributed_flow,
                "email": o.email,
                "detail": f"Order {o.order_number or o.id}",
                "amount": float(o.total_price or 0),
                "currency": o.currency,
            }
        )
    events.sort(key=lambda ev: ev["at"] or "", reverse=True)
    return events[:limit]


# ---------- Daily summary ----------


def daily_summary_data(db: Session, day: date) -> dict:
    start, end = local_day_bounds(day)
    prev_start, _ = local_day_bounds(day - timedelta(days=1))
    orders = db.query(Order).filter(Order.placed_at >= start, Order.placed_at < end).all()
    prev_orders = db.query(Order).filter(Order.placed_at >= prev_start, Order.placed_at < start).all()

    revenue = _sum(float(o.total_price or 0) for o in orders)
    prev_revenue = _sum(float(o.total_price or 0) for o in prev_orders)
    by_flow: dict[str, float] = defaultdict(float)
    for o in orders:
        if o.attributed_flow:
            by_flow[o.attributed_flow] += float(o.total_price or 0)

    products: Counter = Counter()
    for o in orders:
        for it in o.line_items or []:
            products[it.get("title", "Item")] += int(it.get("quantity") or 1)

    emails_by_flow = dict(
        db.query(EmailCampaign.flow_key, func.count())
        .filter(EmailCampaign.status == "sent", EmailCampaign.sent_at >= start, EmailCampaign.sent_at < end)
        .group_by(EmailCampaign.flow_key)
        .all()
    )
    abandoned = (
        db.query(AbandonedCart)
        .filter(
            AbandonedCart.abandoned_at >= start,
            AbandonedCart.abandoned_at < end,
            AbandonedCart.email.is_not(None),
            (AbandonedCart.completed_at.is_(None)) | (AbandonedCart.recovered.is_(True)),
        )
        .count()
    )
    recovered = (
        db.query(AbandonedCart).filter(AbandonedCart.recovered_at >= start, AbandonedCart.recovered_at < end).count()
    )
    upcoming = seasonal.calendar(day + timedelta(days=1))[0]

    return {
        "day": day,
        "currency": (orders[0].currency if orders else None) or "CAD",
        "orders": len(orders),
        "revenue": revenue,
        "prev_revenue": prev_revenue,
        "aov": round(revenue / len(orders), 2) if orders else 0.0,
        "automated_revenue": _sum(by_flow.values()),
        "by_flow": {k: round(v, 2) for k, v in sorted(by_flow.items(), key=lambda kv: -kv[1])},
        "top_products": products.most_common(3),
        "emails_by_flow": emails_by_flow,
        "carts_abandoned": abandoned,
        "carts_recovered": recovered,
        "next_campaign": (upcoming[0].name, upcoming[1]),
    }


def build_daily_summary(data: dict) -> RenderedEmail:
    cur = data["currency"]
    day: date = data["day"]
    label = f"{day:%A, %B} {day.day}"
    b = EmailBuilder(
        f"{settings.STORE_NAME}: {money(data['revenue'], cur)} in sales {label}",
        f"{data['orders']} orders, {money(data['automated_revenue'], cur)} from automations",
    )
    b.heading(f"Your day: {label}")
    if data["prev_revenue"]:
        pct = 100 * (data["revenue"] - data["prev_revenue"]) / data["prev_revenue"]
        trend = f"{'up' if pct >= 0 else 'down'} {abs(pct):.0f}% on the day before"
    else:
        trend = "no sales the day before"
    b.p(
        f"You made {money(data['revenue'], cur)} from {data['orders']} orders ({trend}). Average order: {money(data['aov'], cur)}."
    )
    b.p(f"Your automations earned {money(data['automated_revenue'], cur)} of that.")
    if data["by_flow"]:
        b.bullets([f"{FLOWS[k].name if k in FLOWS else k}: {money(v, cur)}" for k, v in data["by_flow"].items()])
    b.p(f"Abandoned carts: {data['carts_abandoned']} new, {data['carts_recovered']} recovered.")
    if data["top_products"]:
        b.p("Best sellers:")
        b.bullets([f"{title} ({qty} sold)" for title, qty in data["top_products"]])
    sent = sum(data["emails_by_flow"].values())
    if sent:
        b.p(f"{sent} automated emails went out:")
        b.bullets(
            [
                f"{FLOWS[k].name if k in FLOWS else k}: {n}"
                for k, n in sorted(data["emails_by_flow"].items(), key=lambda kv: -kv[1])
            ]
        )
    name, when = data["next_campaign"]
    b.p(f"Next seasonal campaign: {name} on {when:%B} {when.day}.")
    b.button("Open your dashboard", settings.frontend_origins[0] if settings.frontend_origins else settings.STORE_URL)
    return b.render(
        tracked_cta_url=None,
        unsubscribe_url=None,
        open_pixel_url=None,
        footer_reason="Your daily summary from your store automations dashboard.",
    )
