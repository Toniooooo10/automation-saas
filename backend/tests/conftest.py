import base64
import hashlib
import hmac
import json
import os
import tempfile

# Configure the app before it is imported. Tests use a throwaway SQLite file.
_tmp = tempfile.mkdtemp()
os.environ.update(
    {
        "ENVIRONMENT": "development",
        "DATABASE_URL": f"sqlite:///{_tmp}/test.db",
        "SECRET_KEY": "test-secret-key-that-is-long-enough-123",
        "ADMIN_PASSWORD": "correct-horse-battery",
        "SHOPIFY_WEBHOOK_SECRET": "shpss_test",
        "SHOPIFY_API_SECRET": "",
        "SENDGRID_API_KEY": "",
        "PUBLIC_API_URL": "https://api.example.com",
        "STORE_NAME": "Test Boutique",
        "BUSINESS_ADDRESS": "1 Main St, Toronto, ON",
        "EMAIL_DELAYS_HOURS": "1,24,72",
        "FINAL_EMAIL_DISCOUNT_CODE": "",
        "MAX_CART_AGE_DAYS": "7",
        "STORE_TIMEZONE": "America/Toronto",
        "OWNER_EMAIL": "",
        "DEMO_MODE": "false",
    }
)

import pytest  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

from app.core.database import Base, SessionLocal, engine  # noqa: E402
from app.core.security import login_limiter  # noqa: E402
from app.main import app  # noqa: E402
from app.messaging import emails  # noqa: E402

WEBHOOK_SECRET = "shpss_test"


# SQLite ignores foreign keys unless asked; enforce them like Postgres does.
from sqlalchemy import event  # noqa: E402


@event.listens_for(engine, "connect")
def _enable_sqlite_fks(dbapi_conn, _):
    dbapi_conn.execute("PRAGMA foreign_keys=ON")


@pytest.fixture(autouse=True)
def fresh_db():
    Base.metadata.drop_all(engine)
    Base.metadata.create_all(engine)
    login_limiter._failures.clear()
    yield


@pytest.fixture
def db():
    with SessionLocal() as session:
        yield session


@pytest.fixture
def client():
    return TestClient(app)


@pytest.fixture
def auth_headers(client):
    token = client.post("/api/auth/login", json={"password": "correct-horse-battery"}).json()["token"]
    return {"Authorization": f"Bearer {token}"}


@pytest.fixture
def sent_emails(monkeypatch):
    """Capture emails instead of sending them."""
    outbox = []

    def fake_send(email, campaign_id=None):
        outbox.append(email)

    monkeypatch.setattr(emails, "send_email", fake_send)
    return outbox


def shopify_post(client, topic: str, payload: dict, secret: str = WEBHOOK_SECRET):
    body = json.dumps(payload).encode()
    sig = base64.b64encode(hmac.new(secret.encode(), body, hashlib.sha256).digest()).decode()
    return client.post(
        f"/api/webhooks/shopify/{topic}",
        content=body,
        headers={"X-Shopify-Hmac-Sha256": sig, "Content-Type": "application/json"},
    )


__all__ = ["shopify_post", "emails"]
