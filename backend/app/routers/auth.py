from fastapi import APIRouter, HTTPException, Request, status

from app.core.config import settings
from app.core.security import check_password, create_session_token, login_limiter
from app.schemas.auth import LoginRequest, LoginResponse

router = APIRouter(prefix="/api/auth", tags=["auth"])


@router.post("/login", response_model=LoginResponse)
def login(body: LoginRequest, request: Request):
    client = request.client.host if request.client else "unknown"
    if login_limiter.blocked(client):
        raise HTTPException(status.HTTP_429_TOO_MANY_REQUESTS, "Too many attempts. Try again later.")
    if not check_password(body.password):
        login_limiter.fail(client)
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Incorrect password")
    login_limiter.reset(client)
    return LoginResponse(token=create_session_token(), expires_in=settings.SESSION_HOURS * 3600)


@router.get("/config")
def auth_config():
    """Public: tells the login page whether to offer the demo."""
    return {"demo_mode": settings.DEMO_MODE, "store_name": settings.STORE_NAME}


@router.post("/demo", response_model=LoginResponse)
def demo_login():
    if not settings.DEMO_MODE:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Not found")
    return LoginResponse(token=create_session_token(), expires_in=settings.SESSION_HOURS * 3600)
