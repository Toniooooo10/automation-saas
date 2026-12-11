from fastapi import APIRouter, HTTPException, Request, status

from ..config import settings
from ..schemas.cart import LoginRequest, LoginResponse
from ..security import check_password, create_session_token, login_limiter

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
