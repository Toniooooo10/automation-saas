# Cart Recovery

Recovers abandoned Shopify checkouts with a timed email sequence and shows the revenue it brings back.

- `backend/`: FastAPI API (webhooks, dashboard API, email tracking) and a worker that sends the emails
- `frontend/`: Next.js dashboard

## How it works

1. Shopify sends `checkouts/create` and `checkouts/update` webhooks. Each checkout is stored, and the first email is scheduled for 1 hour after the customer's last activity.
2. The worker (`python -m app.worker`) sends emails 1, 2 and 3 at 1h, 24h and 72h (`EMAIL_DELAYS_HOURS`). It stops as soon as the customer orders or unsubscribes. Carts older than `MAX_CART_AGE_DAYS` are never emailed.
3. Shopify sends `orders/create`. If the order matches a checkout we emailed, the cart counts as **recovered** and the order total counts toward revenue recovered.
4. Every email has an unsubscribe link and the sender's address (CASL / CAN-SPAM). Clicks and opens are tracked through the API.

## Local development

```bash
cd backend
python -m venv venv && venv/Scripts/activate      # macOS/Linux: source venv/bin/activate
pip install -r requirements-dev.txt
cp .env.example .env                              # then fill it in
alembic upgrade head
uvicorn app.main:app --reload                     # API on :8000
python -m app.worker                              # in a second terminal
pytest                                            # tests (SQLite, no setup needed)
```

```bash
cd frontend
cp .env.example .env.local
npm install && npm run dev                        # dashboard on :3000, sign in with ADMIN_PASSWORD
```

With no `SENDGRID_API_KEY` in development, the worker logs emails instead of sending them.
To try the whole flow, sign in and call `POST /api/dev/simulate-checkout` from http://localhost:8000/docs, then run `python -m app.worker --once`.

## Go-live checklist

1. **Host the backend** on any host that runs Docker (Render, Railway, Fly.io, a VPS) with `docker-compose.yml`, or run the API and worker as two services from `backend/Dockerfile`. It needs HTTPS: Shopify only sends webhooks to `https://` URLs.
2. **Set the production env vars** (`ENVIRONMENT=production`). The API refuses to start if a required value is missing or unsafe, and lists what's wrong.
3. **Host the dashboard** on Vercel with `NEXT_PUBLIC_API_URL` set to the API's URL, and add the dashboard's URL to `FRONTEND_ORIGINS`.
4. **Set up SendGrid**: authenticate the sending domain (SPF, DKIM), add a DMARC record, and use an address on that domain as `FROM_EMAIL`.
5. **Register the Shopify webhooks** (JSON format) at `https://<api>/api/webhooks/shopify/<topic>`:
   `checkouts/create`, `checkouts/update`, `orders/create`, plus `customers/data_request`, `customers/redact`, `shop/redact`.
   Put the webhook signing secret in `SHOPIFY_WEBHOOK_SECRET`.
6. **Test with a real checkout**: start a checkout on the store with your own email, leave it, and check that email 1 arrives about an hour later. Then buy it and check that it shows as recovered.
7. **Turn off Shopify's built-in abandoned checkout emails** (Marketing > Automations) so customers don't get two sets of reminders.

## Existing databases

A database created before migrations were added (via the old `create_all`) needs this once:
`alembic stamp 0001_baseline && alembic upgrade head`.
