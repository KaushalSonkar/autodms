"""Auth & CSRF FastAPI dependencies enforcing strict multi-tenant isolation."""

from dataclasses import dataclass
from datetime import timedelta

from fastapi import Depends, HTTPException, Request, Response, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.database import get_db
from app.core.security import (
    constant_time_equals,
    ensure_utc,
    generate_opaque_token,
    hash_token,
    utc_now,
)
from app.models.entities import User, UserSession

UNSAFE_METHODS = {"POST", "PUT", "PATCH", "DELETE"}


@dataclass
class AuthContext:
    user: User
    session: UserSession


def create_user_session(
    db: Session,
    user: User,
    request: Request,
    response: Response,
) -> UserSession:
    settings = get_settings()
    raw_session = generate_opaque_token(32)
    csrf_token = generate_opaque_token(24)
    expires_at = utc_now() + timedelta(hours=settings.session_ttl_hours)

    user_agent = (request.headers.get("user-agent") or "")[:512] or None
    forwarded = request.headers.get("x-forwarded-for")
    ip_addr = forwarded.split(",")[0].strip()[:64] if forwarded else (
        request.client.host[:64] if request.client else None
    )

    session = UserSession(
        user_id=user.id,
        token_hash=hash_token(raw_session),
        csrf_token=csrf_token,
        user_agent=user_agent,
        ip_address=ip_addr,
        expires_at=expires_at,
    )
    db.add(session)
    db.commit()
    db.refresh(session)

    max_age = settings.session_ttl_hours * 3600
    response.set_cookie(
        key=settings.session_cookie_name,
        value=raw_session,
        max_age=max_age,
        httponly=True,
        secure=settings.cookie_secure,
        samesite=settings.cookie_samesite,
        path="/",
    )
    # Non-HttpOnly CSRF cookie paired with X-CSRF-Token header check
    response.set_cookie(
        key=settings.csrf_cookie_name,
        value=csrf_token,
        max_age=max_age,
        httponly=False,
        secure=settings.cookie_secure,
        samesite=settings.cookie_samesite,
        path="/",
    )
    return session


def clear_auth_cookies(response: Response) -> None:
    settings = get_settings()
    response.delete_cookie(key=settings.session_cookie_name, path="/")
    response.delete_cookie(key=settings.csrf_cookie_name, path="/")


def get_optional_auth_context(
    request: Request,
    db: Session = Depends(get_db),
) -> AuthContext | None:
    settings = get_settings()
    raw_token = request.cookies.get(settings.session_cookie_name)
    if not raw_token:
        return None

    token_hash = hash_token(raw_token)
    stmt = select(UserSession).where(UserSession.token_hash == token_hash)
    session = db.execute(stmt).scalar_one_or_none()
    if not session:
        return None

    if ensure_utc(session.expires_at) <= utc_now():
        db.delete(session)
        db.commit()
        return None

    user = db.get(User, session.user_id)
    if not user:
        db.delete(session)
        db.commit()
        return None

    return AuthContext(user=user, session=session)


def get_current_auth(
    request: Request,
    db: Session = Depends(get_db),
) -> AuthContext:
    ctx = get_optional_auth_context(request, db)
    if not ctx:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Authentication required.",
        )

    # CSRF protection for state-changing requests authenticated by cookies
    if request.method in UNSAFE_METHODS:
        csrf_header = request.headers.get("x-csrf-token") or ""
        if not csrf_header or not constant_time_equals(csrf_header, ctx.session.csrf_token):
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Invalid or missing CSRF token.",
            )

    return ctx


def get_current_user(auth: AuthContext = Depends(get_current_auth)) -> User:
    return auth.user
