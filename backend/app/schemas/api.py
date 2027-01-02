"""Pydantic request and response schemas."""

from datetime import datetime
from typing import Literal, Optional

from pydantic import BaseModel, ConfigDict, EmailStr, Field, field_validator


# -----------------------------------------------------------------------------
# Auth & User
# -----------------------------------------------------------------------------


class RegisterRequest(BaseModel):
    email: EmailStr
    password: str = Field(min_length=8, max_length=128)
    full_name: str = Field(default="", max_length=120)


class LoginRequest(BaseModel):
    email: EmailStr
    password: str = Field(min_length=1, max_length=128)


class ForgotPasswordRequest(BaseModel):
    email: EmailStr


class ResetPasswordRequest(BaseModel):
    token: str = Field(min_length=16, max_length=256)
    new_password: str = Field(min_length=8, max_length=128)


class UpdateProfileRequest(BaseModel):
    full_name: str = Field(min_length=1, max_length=120)


class ChangePasswordRequest(BaseModel):
    current_password: str = Field(min_length=1, max_length=128)
    new_password: str = Field(min_length=8, max_length=128)


class UserResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    email: EmailStr
    full_name: str
    created_at: datetime


class AuthResponse(BaseModel):
    user: UserResponse
    csrf_token: str


class MessageResponse(BaseModel):
    message: str


# -----------------------------------------------------------------------------
# System / Integration Status
# -----------------------------------------------------------------------------


class IntegrationStatusResponse(BaseModel):
    meta_configured: bool
    meta_webhook_configured: bool
    meta_auth_mode: str = "instagram_login"
    meta_graph_api_version: str
    meta_redirect_uri: str
    meta_oauth_scopes: list[str]
    polling_enabled: bool
    polling_interval_seconds: int
    smtp_configured: bool
    environment: str


# -----------------------------------------------------------------------------
# Instagram Accounts & Reels
# -----------------------------------------------------------------------------


class InstagramAccountResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    instagram_user_id: str
    username: str
    name: Optional[str] = None
    account_type: Optional[str] = None
    profile_picture_url: Optional[str] = None
    token_expires_at: Optional[datetime] = None
    token_refreshed_at: Optional[datetime] = None
    granted_scopes: Optional[str] = None
    webhook_subscribed: bool
    webhook_subscribed_at: Optional[datetime] = None
    webhook_last_error: Optional[str] = None
    connected_at: datetime
    token_status: Literal["valid", "expiring_soon", "expired", "unknown"] = "valid"
    automation_count: int = 0


class OAuthUrlResponse(BaseModel):
    authorization_url: str


class ReelItem(BaseModel):
    id: str
    caption: Optional[str] = None
    media_type: Optional[str] = None
    media_product_type: Optional[str] = None
    thumbnail_url: Optional[str] = None
    media_url: Optional[str] = None
    permalink: Optional[str] = None
    timestamp: Optional[datetime] = None
    like_count: Optional[int] = None
    comments_count: Optional[int] = None


class ReelsPageResponse(BaseModel):
    items: list[ReelItem]
    next_cursor: Optional[str] = None
    previous_cursor: Optional[str] = None
    has_next: bool = False
    account_id: str
    instagram_user_id: str
    total_fetched: int


# -----------------------------------------------------------------------------
# Automations
# -----------------------------------------------------------------------------


MatchMode = Literal["contains", "exact"]
AutomationStatus = Literal["draft", "active", "paused"]


def _clean_keywords(raw: list[str]) -> list[str]:
    cleaned: list[str] = []
    seen: set[str] = set()
    for item in raw:
        kw = item.strip()
        if not kw:
            continue
        if len(kw) > 80:
            raise ValueError("Each keyword must be 80 characters or fewer.")
        dedupe_key = kw.casefold()
        if dedupe_key not in seen:
            seen.add(dedupe_key)
            cleaned.append(kw)
    if not cleaned:
        raise ValueError("Provide at least one non-empty trigger keyword.")
    if len(cleaned) > 30:
        raise ValueError("Maximum 30 trigger keywords per automation.")
    return cleaned


class AutomationCreateRequest(BaseModel):
    instagram_account_id: str = Field(min_length=1, max_length=64)
    reel_id: str = Field(min_length=1, max_length=128)
    reel_caption: Optional[str] = Field(default=None, max_length=5000)
    reel_thumbnail_url: Optional[str] = Field(default=None, max_length=2000)
    reel_permalink: Optional[str] = Field(default=None, max_length=2000)
    reel_media_type: Optional[str] = Field(default=None, max_length=64)
    reel_published_at: Optional[datetime] = None
    automation_name: str = Field(min_length=2, max_length=160)
    keywords: list[str] = Field(min_length=1)
    match_mode: MatchMode = "contains"
    case_sensitive: bool = False
    # Meta Instagram Private Replies text limit is 1000 characters
    dm_message: str = Field(min_length=1, max_length=1000)
    status: Literal["draft", "active"] = "draft"

    @field_validator("keywords")
    @classmethod
    def validate_keywords(cls, v: list[str]) -> list[str]:
        return _clean_keywords(v)

    @field_validator("automation_name", "dm_message")
    @classmethod
    def strip_required_text(cls, v: str) -> str:
        stripped = v.strip()
        if not stripped:
            raise ValueError("Field cannot be blank.")
        return stripped


class AutomationUpdateRequest(BaseModel):
    automation_name: Optional[str] = Field(default=None, min_length=2, max_length=160)
    keywords: Optional[list[str]] = None
    match_mode: Optional[MatchMode] = None
    case_sensitive: Optional[bool] = None
    dm_message: Optional[str] = Field(default=None, min_length=1, max_length=1000)
    reel_id: Optional[str] = Field(default=None, min_length=1, max_length=128)
    reel_caption: Optional[str] = Field(default=None, max_length=5000)
    reel_thumbnail_url: Optional[str] = Field(default=None, max_length=2000)
    reel_permalink: Optional[str] = Field(default=None, max_length=2000)
    reel_media_type: Optional[str] = Field(default=None, max_length=64)
    reel_published_at: Optional[datetime] = None

    @field_validator("keywords")
    @classmethod
    def validate_keywords(cls, v: Optional[list[str]]) -> Optional[list[str]]:
        if v is None:
            return None
        return _clean_keywords(v)


class AutomationResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    instagram_account_id: str
    instagram_username: str
    instagram_user_id: str
    reel_id: str
    reel_caption: Optional[str] = None
    reel_thumbnail_url: Optional[str] = None
    reel_permalink: Optional[str] = None
    reel_media_type: Optional[str] = None
    reel_published_at: Optional[datetime] = None
    automation_name: str
    keywords: list[str]
    match_mode: str
    case_sensitive: bool
    dm_message: str
    status: str
    last_polled_at: Optional[datetime] = None
    last_poll_error: Optional[str] = None
    comments_detected: int = 0
    replies_sent: int = 0
    replies_failed: int = 0
    created_at: datetime
    updated_at: datetime


class PollSyncResult(BaseModel):
    automation_id: str
    comments_fetched: int
    comments_matched: int
    replies_sent: int
    replies_failed: int
    replies_skipped: int
    error: Optional[str] = None


# -----------------------------------------------------------------------------
# Dashboard & Activity Logs
# -----------------------------------------------------------------------------


class DashboardStatsResponse(BaseModel):
    connected_accounts: int
    total_automations: int
    active_automations: int
    paused_automations: int
    draft_automations: int
    comments_detected: int
    dm_replies_sent: int
    dm_replies_failed: int
    dm_replies_skipped: int
    dm_replies_pending: int


class ProcessedCommentLogResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    automation_id: str
    automation_name: str
    instagram_username: str
    reel_id: str
    comment_id: str
    commenter_username: Optional[str] = None
    comment_text: str
    comment_timestamp: Optional[datetime] = None
    matched_keyword: Optional[str] = None
    detection_source: str
    reply_status: str
    meta_message_id: Optional[str] = None
    error_code: Optional[str] = None
    error_message: Optional[str] = None
    attempt_count: int
    processed_at: datetime


class LogsPageResponse(BaseModel):
    items: list[ProcessedCommentLogResponse]
    total: int
    page: int
    page_size: int
    total_pages: int
