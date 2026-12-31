"""Authentication and user account endpoints (MongoDB Atlas)."""

from datetime import timedelta
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Request, Response, status
from pymongo.database import Database
from pymongo.errors import DuplicateKeyError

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
from app.models.entities import new_id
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


def _serialize_user(doc: dict[str, Any]) -> UserResponse:
    return UserResponse(
        id=str(doc["_id"]),
        email=doc["email"],
        full_name=doc.get("full_name") or "",
        created_at=doc["created_at"],
    )


@router.post("/register", response_model=AuthResponse, status_code=status.HTTP_201_CREATED)
def register(
    payload: RegisterRequest,
    request: Request,
    response: Response,
    db: Database = Depends(get_db),
) -> AuthResponse:
    email = payload.email.strip().lower()
    now = utc_now()
    user_doc: dict[str, Any] = {
        "_id": new_id(),
        "email": email,
        "full_name": payload.full_name.strip(),
        "password_hash": hash_password(payload.password),
        "created_at": now,
        "updated_at": now,
    }
    try:
        db.users.insert_one(user_doc)
    except DuplicateKeyError:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="An account with this email address already exists.",
        )

    session = create_user_session(db, user_doc, request, response)
    return AuthResponse(user=_serialize_user(user_doc), csrf_token=session["csrf_token"])


@router.post("/login", response_model=AuthResponse)
def login(
    payload: LoginRequest,
    request: Request,
    response: Response,
    db: Database = Depends(get_db),
) -> AuthResponse:
    email = payload.email.strip().lower()
    user = db.users.find_one({"email": email})
    if not user or not verify_password(payload.password, user["password_hash"]):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid email or password.",
        )

    if password_needs_rehash(user["password_hash"]):
        db.users.update_one(
            {"_id": user["_id"]},
            {"$set": {"password_hash": hash_password(payload.password), "updated_at": utc_now()}},
        )

    session = create_user_session(db, user, request, response)
    return AuthResponse(user=_serialize_user(user), csrf_token=session["csrf_token"])


@router.post("/logout", response_model=MessageResponse)
def logout(
    response: Response,
    auth: AuthContext = Depends(get_current_auth),
    db: Database = Depends(get_db),
) -> MessageResponse:
    db.user_sessions.delete_one({"_id": auth.session["_id"]})
    clear_auth_cookies(response)
    return MessageResponse(message="Logged out successfully.")


@router.get("/me", response_model=AuthResponse)
def me(auth: AuthContext = Depends(get_current_auth)) -> AuthResponse:
    return AuthResponse(
        user=_serialize_user(auth.user),
        csrf_token=auth.session["csrf_token"],
    )


@router.patch("/me", response_model=UserResponse)
def update_profile(
    payload: UpdateProfileRequest,
    auth: AuthContext = Depends(get_current_auth),
    db: Database = Depends(get_db),
) -> UserResponse:
    full_name = payload.full_name.strip()
    now = utc_now()
    db.users.update_one(
        {"_id": auth.user["_id"]},
        {"$set": {"full_name": full_name, "updated_at": now}},
    )
    auth.user["full_name"] = full_name
    auth.user["updated_at"] = now
    return _serialize_user(auth.user)


@router.post("/change-password", response_model=MessageResponse)
def change_password(
    payload: ChangePasswordRequest,
    auth: AuthContext = Depends(get_current_auth),
    db: Database = Depends(get_db),
) -> MessageResponse:
    if not verify_password(payload.current_password, auth.user["password_hash"]):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Current password is incorrect.",
        )
    db.users.update_one(
        {"_id": auth.user["_id"]},
        {"$set": {"password_hash": hash_password(payload.new_password), "updated_at": utc_now()}},
    )
    # Revoke all other active sessions
    db.user_sessions.delete_many(
        {"user_id": auth.user["_id"], "_id": {"$ne": auth.session["_id"]}}
    )
    return MessageResponse(message="Password updated successfully.")


@router.post("/forgot-password", response_model=MessageResponse)
def forgot_password(
    payload: ForgotPasswordRequest,
    db: Database = Depends(get_db),
) -> MessageResponse:
    settings = get_settings()
    email = payload.email.strip().lower()
    user = db.users.find_one({"email": email}, {"_id": 1, "email": 1})

    # Always return identical neutral response to prevent account enumeration
    neutral_msg = (
        "If an account exists for that email address, password reset instructions have been prepared."
    )
    if not user:
        return MessageResponse(message=neutral_msg)

    raw_token = generate_opaque_token(32)
    now = utc_now()
    db.password_reset_tokens.insert_one(
        {
            "_id": new_id(),
            "user_id": user["_id"],
            "token_hash": hash_token(raw_token),
            "expires_at": now + timedelta(minutes=settings.password_reset_ttl_minutes),
            "used_at": None,
            "created_at": now,
        }
    )

    reset_url = f"{settings.frontend_url.rstrip('/')}/reset-password?token={raw_token}"
    try:
        send_password_reset_email(user["email"], reset_url)
    except Exception:
        pass

    return MessageResponse(message=neutral_msg)


@router.post("/reset-password", response_model=MessageResponse)
def reset_password(
    payload: ResetPasswordRequest,
    response: Response,
    db: Database = Depends(get_db),
) -> MessageResponse:
    token_hash = hash_token(payload.token)
    now = utc_now()
    reset_record = db.password_reset_tokens.find_one({"token_hash": token_hash})

    if (
        not reset_record
        or reset_record.get("used_at") is not None
        or ensure_utc(reset_record.get("expires_at")) <= now
    ):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="This password reset link is invalid or has expired.",
        )

    user = db.users.find_one({"_id": reset_record["user_id"]})
    if not user:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="This password reset link is invalid or has expired.",
        )

    # Mark token single-use atomically to prevent concurrent replay
    updated = db.password_reset_tokens.update_one(
        {"_id": reset_record["_id"], "used_at": None},
        {"$set": {"used_at": now}},
    )
    if updated.modified_count != 1:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="This password reset link is invalid or has expired.",
        )

    db.users.update_one(
        {"_id": user["_id"]},
        {"$set": {"password_hash": hash_password(payload.new_password), "updated_at": now}},
    )
    db.user_sessions.delete_many({"user_id": user["_id"]})
    clear_auth_cookies(response)
    return MessageResponse(
        message="Password reset successfully. Please sign in with your new password."
    )
