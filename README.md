# Store Automations for Shopify

![CI](../../actions/workflows/ci.yml/badge.svg)

Email automations that earn revenue for small Shopify stores: abandoned-cart recovery, a welcome series, post-purchase follow-ups, win-back, seasonal campaigns, and a daily sales summary for the owner. A dashboard shows what each one earns.

Built for occasion-wear boutiques (christening gowns, communion dresses, holiday formalwear), where sales follow the church calendar. The seasonal campaigns are scheduled around it, including Easter's moving date.

![Overview dashboard](docs/screenshots/overview.png)

## Try the demo

```bash
docker compose -f docker-compose.demo.yml up --build
```

Then open **http://localhost:3000/login?demo=1**. The first start takes about two minutes while it generates the demo data.

The demo store, *Willow & Lace*, is fictional. Its history was produced by **running the real engine over five simulated months**: about 1,500 simulated shoppers start checkouts, abandon carts, subscribe, open and click emails, and buy. Every number on the dashboard comes from the same code that runs in production. Buttons at the top of the dashboard trigger new shopper events and run the worker, so you can watch the flows respond. Demo mode never sends real email.

## What it does

| Flow | Trigger | Emails |
|---|---|---|
| **Abandoned cart** | A checkout isn't completed | 1 hour, 1 day and 3 days after the shopper leaves. Stops the moment they buy. |
| **Welcome series** | Someone subscribes to marketing | Welcome, sizing guide, first-order nudge. Stops if they order. |
| **Post-purchase** | An order is placed | Thank you with care tips (day 1), review request (day 10), "complete the look" (day 21) |
| **Win-back** | No order in 120 days | "We miss you", then a come-back offer. Stops if they order. |
| **Seasonal campaigns** | Dates on a calendar | First Communion (Feb 1), Easter (3 weeks before, calculated each year), baptism season, back-to-church, Christmas |
| **Daily summary** | 7:00 store time | Emails the owner yesterday's sales, revenue from automations, abandoned carts, best sellers |

Customers are also **segmented automatically** by lifecycle (VIP, new, active, at risk, lapsed) and by product interest (communion, baptism, holiday buyers).

<table>
<tr>
<td><img src="docs/screenshots/flows.png" alt="Flows page with steps, previews and per-flow stats"></td>
<td><img src="docs/screenshots/email-post-purchase.png" alt="Post-purchase thank-you email" width="320"></td>
</tr>
</table>

### Safeguards built into every flow

- **Consent (CASL / CAN-SPAM).** Each flow declares the consent it needs. The welcome series only goes to people who opted in. Post-purchase, win-back and seasonal emails also reach customers who bought in the last two years (CASL's implied consent). Unsubscribed customers are never emailed, and unsubscribes in Shopify are honoured.
- **Compliance in every email:** a one-click unsubscribe link (RFC 8058 header plus a confirmation page that link scanners can't trigger) and the business's mailing address.
- **Frequency cap:** at most one marketing email per customer per 20 hours, across all flows.
- **Quiet hours:** marketing emails wait until 8 am store time instead of arriving at 3 am.
- **No double sends:** each send is recorded before the email goes out, and rows are claimed with `SELECT … FOR UPDATE SKIP LOCKED`, so retries and parallel workers can't duplicate an email.
- **No stale emails:** old carts and late-arriving old orders never trigger emails.

### Revenue attribution

An order is credited to a flow when it completes an emailed abandoned cart, or when the customer clicked one of that flow's emails in the 5 days before ordering (last click). Opens aren't used, because Apple Mail Privacy Protection makes them unreliable.

## How it works

```mermaid
flowchart LR
    S[Shopify] -- "signed webhooks<br/>checkouts · orders · customers" --> API
    subgraph Backend [FastAPI backend]
      API[API] --> DB[(Postgres)]
      W[Worker] --> DB
    end
    W -- "due emails" --> SG[SendGrid]
    SG --> C[Customer inbox]
    C -- "click / open / unsubscribe" --> API
    D[Next.js dashboard] -- "authenticated API" --> API
```

1. **Webhooks** (HMAC-verified) record checkouts, orders and customers, and **enrol** customers in flows. An enrolment is a row holding the customer's current step and when the next one is due.
2. **The worker** polls Postgres every minute. It sends whatever is due, applying consent, the frequency cap and quiet hours. It also runs the periodic jobs: win-back, seasonal campaigns and the daily summary.
3. **Tracking links** record opens, clicks and unsubscribes, and redirect to a URL stored in the database, so they can't be used as an open redirect.
4. **The dashboard** reads aggregated stats, renders exact email previews, and lets the owner turn flows on and off.

All scheduling state lives in Postgres, so the worker can restart or redeploy at any time without losing a scheduled email. There's no Redis or queue service to run.

### Design decisions

- **No n8n or Zapier.** A visual workflow tool was the first prototype. Moving the flows into code made them testable, removed a service to host and secure, and avoided n8n's licence restrictions on resale.
- **Flows are data plus templates.** A flow is a list of steps with delays and a consent rule ([definitions.py](backend/app/flows/definitions.py)). Every email is built from blocks in one branded, accessible layout that renders both HTML and plain text ([layout.py](backend/app/messaging/layout.py)).
- **An injectable clock.** All code reads time from one `utcnow()`. The demo generator moves that clock to simulate months in about 90 seconds, and the tests freeze it to check quiet hours, delays and date windows exactly.

## Tech

**Backend:** Python 3.13, FastAPI, SQLAlchemy 2, Alembic, Postgres, SendGrid, pytest
**Frontend:** Next.js 16 (App Router), React 19, TypeScript, Tailwind CSS 4, Recharts
**Ops:** Docker, Docker Compose, GitHub Actions

## Project layout

```
backend/
  app/
    main.py           FastAPI app: routers, CORS, security headers
    worker.py         background worker (python -m app.worker)
    core/             settings, database and clock, signed tokens and auth
    shopify/          webhook payloads → customers, carts, orders, attribution
    flows/            definitions, engine (enrol and send), seasonal calendar, periodic scans
    messaging/        email layout (HTML + text), templates for every flow, sending via SendGrid
    analytics/        dashboard metrics, daily summary, lifecycle and product segments
    models/           SQLAlchemy tables
    schemas/          API request and response models
    routers/          webhooks, dashboard API, flows API, tracking links, auth, demo
    demo/             shopper simulator and demo seeder
  alembic/            database migrations
  tests/              50 tests: webhooks, every flow, timing rules, attribution, API, demo
frontend/
  app/(app)/          overview, flows, campaigns, carts, customers
  app/login/          sign-in and demo entry
  components/         app shell, chart, email preview, demo controls
  lib/                API client, formatting, data hook
docs/screenshots/     images used in this README
docker-compose.yml        production backend (Postgres, API, worker)
docker-compose.demo.yml   one-command demo
```

## Development

```bash
cd backend
python -m venv venv && venv/Scripts/activate      # macOS/Linux: source venv/bin/activate
pip install -r requirements-dev.txt
cp .env.example .env                              # then fill it in
alembic upgrade head
uvicorn app.main:app --reload                     # API on :8000 (docs at /docs)
python -m app.worker                              # in a second terminal
pytest                                            # tests use SQLite; no setup needed
ruff check . && ruff format .                     # lint and format
```

```bash
cd frontend
cp .env.example .env.local
npm install && npm run dev                        # dashboard on :3000
npm run lint && npm run format                    # lint and format
```

Without a `SENDGRID_API_KEY` in development, emails are printed to the worker's log instead of being sent.

To build a demo database locally, set `DEMO_MODE=true` and a separate `DATABASE_URL`, then run `python -m app.demo.seed --reset`. It refuses to run unless `DEMO_MODE` is on, because it wipes the database.

## Going live for a store

1. **Host the backend** with `docker-compose.yml`, or run the API and worker as two services from `backend/Dockerfile` (Render, Railway, Fly.io or a VPS). It needs HTTPS, because Shopify only sends webhooks to `https://` URLs.
2. **Set the production environment** (`ENVIRONMENT=production`; see `backend/.env.example`). The API refuses to start if a required value is missing or unsafe, and lists what to fix. Behind a reverse proxy, set `FORWARDED_ALLOW_IPS` to the proxy's address so the login rate limit sees real client IPs.
3. **Host the dashboard** on Vercel with `NEXT_PUBLIC_API_URL` set to the API's URL, and add the dashboard's URL to `FRONTEND_ORIGINS`.
4. **Set up SendGrid:** authenticate the sending domain (SPF, DKIM) and add a DMARC record.
5. **Register these Shopify webhooks** (JSON) at `https://<api>/api/webhooks/shopify/<topic>`: `checkouts/create`, `checkouts/update`, `orders/create`, `customers/create`, `customers/update`, `customers/data_request`, `customers/redact`, `shop/redact`. Put the signing secret in `SHOPIFY_WEBHOOK_SECRET`.
6. **Turn off Shopify's built-in abandoned-checkout email**, so shoppers don't get two sets of reminders.
7. **Test with a real checkout:** abandon one with your own email, check that the reminder arrives about an hour later, then buy and check that the order shows as recovered.

To host the demo publicly, run the same stack with `DEMO_MODE=true`. Schedule `python -m app.demo.seed --reset` nightly so the data stays current.

## Status and next steps

This version runs one store per deployment. Next on the roadmap: multi-store support (Shopify OAuth install and per-store data), SMS through Twilio, back-in-stock alerts, and owner-editable email copy.

## About this project

I built this project myself and used Claude (Anthropic's AI assistant) to review, fix bugs and prepare the code for publishing on GitHub.
