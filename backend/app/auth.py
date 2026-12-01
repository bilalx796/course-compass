"""Sessions, roles, CSRF and sign-in limits (docs/spec.md, Roles and access control → Enforcement,
Cookies and CSRF, Sign-up and sign-in).

- `current_user` reads the `cc_session` cookie and loads the session and its user in one query; the
  role comes from `users` on every request, so a promotion takes effect at once.
- `require_role(...)` builds on it. Every router declares one; `tests/auth` fails CI otherwise.
"""

from __future__ import annotations

import hashlib
import secrets
import time
from collections import defaultdict, deque
from collections.abc import Callable
from datetime import timedelta
from typing import Annotated

from fastapi import Depends, FastAPI, Request, Response
from fastapi.responses import JSONResponse
from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from app.config import Settings
from app.db import get_session
from app.errors import error_response
from app.models import Session as SessionRow
from app.models import User
from app.users import utcnow

COOKIE = "cc_session"
SESSION_DAYS = 7
CSRF_HEADER = "X-Compass-Client"
WRITE_METHODS = {"POST", "PUT", "PATCH", "DELETE"}
TOO_MANY = "Too many attempts; try again later."


class Unauthorized(Exception):
    pass


class UserMismatch(Exception):
    """The tab expects another user than the session's (docs/spec.md, API → Conventions)."""


# The tab sends the user it shows; another tab may have signed in as someone else since.
EXPECTED_USER_HEADER = "X-Compass-User"
# How a tab learns who is signed in, and ending whatever session the browser has.
EXPECTED_USER_EXEMPT = {("GET", "/api/me"), ("POST", "/api/auth/signout")}
USER_MISMATCH = "You're signed in as a different account in another tab."


class Forbidden(Exception):
    pass


def token_hash(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


# --- sessions -------------------------------------------------------------------------------


def start_session(db: Session, user: User, response: Response, settings: Settings) -> None:
    """A new token on every sign-in; only its SHA-256 is stored."""
    token = secrets.token_urlsafe(32)
    now = utcnow()
    db.add(SessionRow(token_hash=token_hash(token), user_id=user.id, created_at=now,
                      expires_at=now + timedelta(days=SESSION_DAYS)))
    db.commit()
    response.set_cookie(COOKIE, token, max_age=SESSION_DAYS * 24 * 3600, path="/",
                        httponly=True, samesite="lax", secure=not settings.is_dev)


def end_session(db: Session, request: Request, response: Response) -> None:
    token = request.cookies.get(COOKIE)
    if token:
        db.execute(delete(SessionRow).where(SessionRow.token_hash == token_hash(token)))
        db.commit()
    response.delete_cookie(COOKIE, path="/")


def delete_expired_sessions(db: Session) -> int:
    result = db.execute(delete(SessionRow).where(SessionRow.expires_at <= utcnow()))
    db.commit()
    return result.rowcount or 0


def current_user(request: Request, db: Annotated[Session, Depends(get_session)]) -> User:
    token = request.cookies.get(COOKIE)
    if not token:
        raise Unauthorized
    user = db.execute(
        select(User).join(SessionRow, SessionRow.user_id == User.id)
        .where(SessionRow.token_hash == token_hash(token), SessionRow.expires_at > utcnow())
    ).scalar_one_or_none()
    if user is None:
        raise Unauthorized
    expected = request.headers.get(EXPECTED_USER_HEADER)
    if (expected is not None and expected != str(user.id)
            and (request.method, request.url.path) not in EXPECTED_USER_EXEMPT):
        raise UserMismatch
    return user


CurrentUser = Annotated[User, Depends(current_user)]


def require_role(*roles: str) -> Callable[[User], User]:
    """A dependency that allows only these roles (403 otherwise; 401 if not signed in)."""

    def check(user: CurrentUser) -> User:
        if user.role not in roles:
            raise Forbidden
        return user

    check.compass_roles = roles  # type: ignore[attr-defined]  # read by the route-coverage test
    return check


# --- limits ---------------------------------------------------------------------------------


class Limiter:
    """In-memory sliding-window counters, one uvicorn worker; they reset on restart."""

    def __init__(self, limit: int, window_s: float, clock: Callable[[], float] = time.monotonic):
        self.limit, self.window_s, self.clock = limit, window_s, clock
        self._hits: dict[str, deque[float]] = defaultdict(deque)

    def _live(self, key: str) -> deque[float]:
        hits, cutoff = self._hits[key], self.clock() - self.window_s
        while hits and hits[0] <= cutoff:
            hits.popleft()
        return hits

    def full(self, key: str) -> bool:
        return len(self._live(key)) >= self.limit

    def hit(self, key: str) -> None:
        self._live(key).append(self.clock())


class Limits:
    def __init__(self, clock: Callable[[], float] = time.monotonic):
        self.failed_signins = Limiter(10, 15 * 60, clock)  # per username
        self.signin_attempts = Limiter(30, 15 * 60, clock)  # per IP
        self.signups = Limiter(5, 60 * 60, clock)  # per IP


def client_ip(request: Request) -> str:
    # Nginx always overwrites X-Real-IP, and the API only listens behind it.
    return request.headers.get("x-real-ip") or (request.client.host if request.client else "")


# --- wiring ---------------------------------------------------------------------------------


def install_auth(app: FastAPI) -> None:
    app.state.limits = Limits()

    @app.middleware("http")
    async def csrf_header(request: Request, call_next):  # noqa: ANN001, ANN202
        if (request.method in WRITE_METHODS and request.url.path.startswith("/api/")
                and request.headers.get(CSRF_HEADER) != "web"):
            return error_response(403, "forbidden", "Not available for your account.")
        return await call_next(request)

    @app.exception_handler(Unauthorized)
    async def _unauthorized(_: Request, __: Unauthorized) -> JSONResponse:
        return error_response(401, "not_signed_in", "Please sign in.")

    @app.exception_handler(UserMismatch)
    async def _user_mismatch(_: Request, __: UserMismatch) -> JSONResponse:
        return error_response(409, "user_mismatch", USER_MISMATCH)

    @app.exception_handler(Forbidden)
    async def _forbidden(_: Request, __: Forbidden) -> JSONResponse:
        return error_response(403, "forbidden", "Not available for your account.")
