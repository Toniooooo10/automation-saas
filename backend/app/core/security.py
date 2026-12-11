"""Signed tokens, dashboard auth, and Shopify webhook verification (stdlib only)."""

import base64
import hashlib
import hmac
import json
import time
from collections import defaultdict, deque

from fastapi import Depends, HTTPException, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

from app.core.config import settings


def _b64(raw: bytes) -> str:
    return base64.urlsafe_b64encode(raw).rstrip(b"=").decode()


def _unb64(text: str) -> bytes:
    return base64.urlsafe_b64decode(text + "=" * (-len(text) % 4))


def _signature(purpose: str, body: str) -> str:
    digest = hmac.new(settings.SECRET_KEY.encode(), f"{purpose}.{body}".encode(), hashlib.sha256)
    return _b64(digest.digest())


def sign(payload: dict, purpose: str) -> str:
    """Return a tamper-proof token. `purpose` stops a token of one kind being used as another."""
    body = _b64(json.dumps(payload, separators=(",", ":")).encode())
    return f"{body}.{_signature(purpose, body)}"


def unsign(token: str, purpose: str) -> dict | None:
    try:
        body, sig = token.split(".")
        if not hmac.compare_digest(_signature(purpose, body), sig):
            return None
        data = json.loads(_unb64(body))
    except (ValueError, TypeError):
        return None
    if not isinstance(data, dict):
        return None
    if "exp" in data and data["exp"] < time.time():
        return None
    return data


# ---------- Dashboard auth ----------


def create_session_token() -> str:
    return sign({"sub": "admin", "exp": int(time.time()) + settings.SESSION_HOURS * 3600}, "session")


_bearer = HTTPBearer(auto_error=False)


def require_admin(creds: HTTPAuthorizationCredentials | None = Depends(_bearer)) -> None:
    if creds is None or unsign(creds.credentials, "session") is None:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Not authenticated",
            headers={"WWW-Authenticate": "Bearer"},
        )


def check_password(password: str) -> bool:
    if not settings.ADMIN_PASSWORD:
        return False
    return hmac.compare_digest(password.encode(), settings.ADMIN_PASSWORD.encode())


class LoginRateLimiter:
    """In-memory limit on failed logins per client IP. Good enough for a single API process."""

    def __init__(self, max_failures: int = 10, window_seconds: int = 900):
        self.max_failures = max_failures
        self.window = window_seconds
        self._failures: dict[str, deque] = defaultdict(deque)

    def _prune(self, key: str) -> deque:
        q = self._failures[key]
        cutoff = time.time() - self.window
        while q and q[0] < cutoff:
            q.popleft()
        return q

    def blocked(self, key: str) -> bool:
        if key not in self._failures:
            return False
        q = self._prune(key)
        if not q:
            del self._failures[key]
            return False
        return len(q) >= self.max_failures

    def fail(self, key: str) -> None:
        self._prune(key).append(time.time())

    def reset(self, key: str) -> None:
        self._failures.pop(key, None)


login_limiter = LoginRateLimiter()


# ---------- Shopify ----------


def verify_shopify_hmac(raw_body: bytes, header_value: str | None) -> bool:
    secret = settings.webhook_secret
    if not secret or not header_value:
        return False
    digest = hmac.new(secret.encode(), raw_body, hashlib.sha256).digest()
    return hmac.compare_digest(base64.b64encode(digest).decode(), header_value)
