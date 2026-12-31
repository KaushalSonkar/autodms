"""Authentication and user account endpoints."""

from datetime import timedelta

from fastapi import APIRouter, Depends, HTTPException, Request, Response, status
from sqlalchemy import delete, func, select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.database import get_db
from app.core.deps import AuthContext, clear_auth_cookies, create_user_session, get_current_auth
from app.core.security import (
    ensure_utc,
    generate_opaque_token,
    hash_password,
    hash_token,
    password_needs_rehash,
    utc_now,
    verify_password,
)
from app.models.entities import PasswordResetToken, User, UserSession
from app.schemas.api import (
    AuthResponse,
    ChangePasswordRequest,
    ForgotPasswordRequest,
    LoginRequest,
    MessageResponse,
    RegisterRequest,
    ResetPasswordRequest,
    UpdateProfileRequest,
    UserResponse,
)
from app.services.email_service import send_password_reset_email

router = APIRouter(prefix="/api/auth", tags=["Authentication"])


@router.post("/register", response_model=AuthResponse, status_code=status.HTTP_201_CREATED)
def register(
    payload: RegisterRequest,
    request: Request,
    response: Response,
    db: Session = Depends(get_db),
) -> AuthResponse:
    email = payload.email.strip().lower()
    existing = db.execute(select(User.id).where(func.lower(User.email) == email)).first()
    if existing:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="An account with this email address already exists.",
        )

    user = User(
        email=email,
        full_name=payload.full_name.strip(),
        password_hash=hash_password(payload.password),
    )
    db.add(user)
    db.commit()
    db.refresh(user)

    session = create_user_session(db, user, request, response)
    return AuthResponse(user=UserResponse.model_validate(user), csrf_token=session.csrf_token)


@router.post("/login", response_model=AuthResponse)
def login(
    payload: LoginRequest,
    request: Request,
    response: Response,
    db: Session = Depends(get_db),
) -> AuthResponse:
    email = payload.email.strip().lower()
    user = db.execute(select(User).where(func.lower(User.email) == email)).scalar_one_or_none()
    if not user or not verify_password(payload.password, user.password_hash):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid email or password.",
        )

    if password_needs_rehash(user.password_hash):
        user.password_hash = hash_password(payload.password)
        db.commit()

    session = create_user_session(db, user, request, response)
    return AuthResponse(user=UserResponse.model_validate(user), csrf_token=session.csrf_token)


@router.post("/logout", response_model=MessageResponse)
def logout(
    response: Response,
    auth: AuthContext = Depends(get_current_auth),
    db: Session = Depends(get_db),
) -> MessageResponse:
    db.delete(auth.session)
    db.commit()
    clear_auth_cookies(response)
    return MessageResponse(message="Logged out successfully.")


@router.get("/me", response_model=AuthResponse)
def me(auth: AuthContext = Depends(get_current_auth)) -> AuthResponse:
    return AuthResponse(
        user=UserResponse.model_validate(auth.user),
        csrf_token=auth.session.csrf_token,
    )


@router.patch("/me", response_model=UserResponse)
def update_profile(
    payload: UpdateProfileRequest,
    auth: AuthContext = Depends(get_current_auth),
    db: Session = Depends(get_db),
) -> UserResponse:
    auth.user.full_name = payload.full_name.strip()
    db.commit()
    db.refresh(auth.user)
    return UserResponse.model_validate(auth.user)


@router.post("/change-password", response_model=MessageResponse)
def change_password(
    payload: ChangePasswordRequest,
    auth: AuthContext = Depends(get_current_auth),
    db: Session = Depends(get_db),
) -> MessageResponse:
    if not verify_password(payload.current_password, auth.user.password_hash):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Current password is incorrect.",
        )
    auth.user.password_hash = hash_password(payload.new_password)
    # Revoke all other sessions for security
    db.execute(
        delete(UserSession).where(
            UserSession.user_id == auth.user.id,
            UserSession.id != auth.session.id,
        )
    )
    db.commit()
    return MessageResponse(message="Password updated successfully.")


@router.post("/forgot-password", response_model=MessageResponse)
def forgot_password(
    payload: ForgotPasswordRequest,
    db: Session = Depends(get_db),
) -> MessageResponse:
    settings = get_settings()
    email = payload.email.strip().lower()
    user = db.execute(select(User).where(func.lower(User.email) == email)).scalar_one_or_none()

    # Always return identical neutral response to prevent account enumeration
    neutral_msg = (
        "If an account exists for that email address, password reset instructions have been prepared."
    )
    if not user:
        return MessageResponse(message=neutral_msg)

    raw_token = generate_opaque_token(32)
    reset_record = PasswordResetToken(
        user_id=user.id,
        token_hash=hash_token(raw_token),
        expires_at=utc_now() + timedelta(minutes=settings.password_reset_ttl_minutes),
    )
    db.add(reset_record)
    db.commit()

    reset_url = f"{settings.frontend_url.rstrip('/')}/reset-password?token={raw_token}"
    try:
        send_password_reset_email(user.email, reset_url)
    except Exception:
        # Avoid leaking SMTP state or user existence
        pass

    return MessageResponse(message=neutral_msg)


@router.post("/reset-password", response_model=MessageResponse)
def reset_password(
    payload: ResetPasswordRequest,
    response: Response,
    db: Session = Depends(get_db),
) -> MessageResponse:
    token_hash = hash_token(payload.token)
    reset_record = db.execute(
        select(PasswordResetToken).where(PasswordResetToken.token_hash == token_hash)
    ).scalar_one_or_none()

    if (
        not reset_record
        or reset_record.used_at is not None
        or ensure_utc(reset_record.expires_at) <= utc_now()
    ):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="This password reset link is invalid or has expired.",
        )

    user = db.get(User, reset_record.user_id)
    if not user:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="This password reset link is invalid or has expired.",
        )

    user.password_hash = hash_password(payload.new_password)
    reset_record.used_at = utc_now()
    # Revoke all active sessions after password reset
    db.execute(delete(UserSession).where(UserSession.user_id == user.id))
    db.commit()
    clear_auth_cookies(response)
    return MessageResponse(message="Password reset successfully. Please sign in with your new password.")
