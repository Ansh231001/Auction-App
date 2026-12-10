from collections import defaultdict, deque
from datetime import datetime, timedelta, timezone
import logging
import re
from typing import Deque, Dict, Optional
from urllib.parse import urlparse

logger = logging.getLogger("sdcc_auction")
import bcrypt
import jwt
from fastapi import Depends, HTTPException, WebSocket, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from starlette.requests import HTTPConnection
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from app.config import get_settings
from app.database import get_db
from app.models import User, UserRole

bearer_scheme = HTTPBearer(auto_error=False)


def hash_password(password: str) -> str:
    pw_bytes = password.encode("utf-8")
    salt = bcrypt.gensalt(rounds=10)
    return bcrypt.hashpw(pw_bytes, salt).decode("utf-8")


def verify_password(password: str, password_hash: str) -> bool:
    try:
        return bcrypt.checkpw(password.encode("utf-8"), password_hash.encode("utf-8"))
    except Exception:
        return False


def create_access_token(user_id: str, username: str, role: str, expires_delta: Optional[timedelta] = None) -> str:
    settings = get_settings()
    now = datetime.now(timezone.utc)
    expire = now + (expires_delta or timedelta(minutes=settings.ACCESS_TOKEN_EXPIRE_MINUTES))
    payload = {
        "sub": user_id,
        "username": username,
        "role": role,
        "iat": int(now.timestamp()),
        "exp": int(expire.timestamp()),
    }
    return jwt.encode(payload, settings.SECRET_KEY, algorithm=settings.ALGORITHM)


def decode_access_token(token: str) -> dict:
    settings = get_settings()
    try:
        return jwt.decode(token, settings.SECRET_KEY, algorithms=[settings.ALGORITHM])
    except jwt.ExpiredSignatureError as exc:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Token has expired") from exc
    except jwt.InvalidTokenError as exc:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid authentication token") from exc


async def get_current_user(
    credentials: Optional[HTTPAuthorizationCredentials] = Depends(bearer_scheme),
    db: AsyncSession = Depends(get_db),
) -> User:
    if not credentials or not credentials.credentials:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Authentication required")
    payload = decode_access_token(credentials.credentials)
    user_id = payload.get("sub")
    if not user_id:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid token payload")
    result = await db.execute(select(User).where(User.id == user_id, User.is_active == True))  # noqa: E712
    user = result.scalar_one_or_none()
    if not user:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="User not found or inactive")
    return user


async def get_optional_user(
    credentials: Optional[HTTPAuthorizationCredentials] = Depends(bearer_scheme),
    db: AsyncSession = Depends(get_db),
) -> Optional[User]:
    if not credentials or not credentials.credentials:
        return None
    return await get_current_user(credentials, db)


def require_admin(user: User = Depends(get_current_user)) -> User:
    if user.role != UserRole.ADMIN:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Auctioneer/Admin privileges required")
    return user


def require_captain(user: User = Depends(get_current_user)) -> User:
    if user.role != UserRole.CAPTAIN:
        logger.warning("Captain privilege rejected for user=%s role=%s", user.username, user.role.value)
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Team Captain privileges required")
    return user


def validate_ws_origin(websocket: WebSocket) -> bool:
    settings = get_settings()
    origin = websocket.headers.get("origin")
    if not origin:
        return settings.ALLOW_UNORIGINED_WS
    allowed = settings.ws_origin_list
    if "*" in allowed:
        return True
    norm = origin.rstrip("/")
    if norm in [o.rstrip("/") for o in allowed]:
        return True
    if settings.ALLOW_SAME_ORIGIN_PROXY:
        origin_host = urlparse(norm).netloc.lower()
        forwarded_host = (
            websocket.headers.get("x-forwarded-host")
            or websocket.headers.get("host")
            or ""
        ).split(",")[0].strip().lower()
        if origin_host and forwarded_host and origin_host == forwarded_host:
            return True
    if settings.ORIGIN_REGEX and re.fullmatch(settings.ORIGIN_REGEX, norm):
        return True
    if settings.ENVIRONMENT == "development" and (
        norm.startswith("http://localhost:") or norm.startswith("http://127.0.0.1:")
    ):
        return True
    return False


class SlidingWindowRateLimiter:
    def __init__(self) -> None:
        self._buckets: Dict[str, Deque[float]] = defaultdict(deque)

    def check(self, key: str, limit_per_minute: int) -> None:
        if limit_per_minute <= 0:
            return
        now = datetime.now(timezone.utc).timestamp()
        window_start = now - 60.0
        q = self._buckets[key]
        while q and q[0] < window_start:
            q.popleft()
        if len(q) >= limit_per_minute:
            raise HTTPException(
                status_code=status.HTTP_429_TOO_MANY_REQUESTS,
                detail="Rate limit exceeded. Please slow down.",
            )
        q.append(now)


rate_limiter = SlidingWindowRateLimiter()


def _extract_client_ip(request: HTTPConnection) -> str:
    for header in ("cf-connecting-ip", "x-forwarded-for", "x-real-ip"):
        val = request.headers.get(header)
        if val:
            first = val.split(",")[0].strip()
            if first:
                return first
    return request.client.host if request.client else "unknown"


def enforce_rate_limit(request: HTTPConnection) -> None:
    settings = get_settings()
    client_ip = _extract_client_ip(request)
    rate_limiter.check(f"global:{client_ip}", settings.RATE_LIMIT_PER_MINUTE)


def enforce_bid_rate_limit(request: HTTPConnection) -> None:
    settings = get_settings()
    client_ip = _extract_client_ip(request)
    rate_limiter.check(f"bid:{client_ip}", settings.BID_RATE_LIMIT_PER_MINUTE)
