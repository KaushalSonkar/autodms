"""ORM entities for ReplyFlow Instagram Comment-to-DM SaaS."""

import uuid
from datetime import datetime
from typing import Optional

from sqlalchemy import (
    Boolean,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    JSON,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.database import Base
from app.core.security import utc_now


def _uuid_str() -> str:
    return str(uuid.uuid4())


class User(Base):
    __tablename__ = "users"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid_str)
    email: Mapped[str] = mapped_column(String(320), unique=True, index=True, nullable=False)
    full_name: Mapped[str] = mapped_column(String(120), nullable=False, default="")
    password_hash: Mapped[str] = mapped_column(String(512), nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utc_now, nullable=False
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utc_now, onupdate=utc_now, nullable=False
    )

    sessions: Mapped[list["UserSession"]] = relationship(
        back_populates="user", cascade="all, delete-orphan"
    )
    instagram_accounts: Mapped[list["InstagramAccount"]] = relationship(
        back_populates="user", cascade="all, delete-orphan"
    )
    automations: Mapped[list["Automation"]] = relationship(
        back_populates="user", cascade="all, delete-orphan"
    )


class UserSession(Base):
    __tablename__ = "user_sessions"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid_str)
    user_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("users.id", ondelete="CASCADE"), index=True, nullable=False
    )
    token_hash: Mapped[str] = mapped_column(String(64), unique=True, index=True, nullable=False)
    csrf_token: Mapped[str] = mapped_column(String(128), nullable=False)
    user_agent: Mapped[Optional[str]] = mapped_column(String(512), nullable=True)
    ip_address: Mapped[Optional[str]] = mapped_column(String(64), nullable=True)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), index=True, nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utc_now, nullable=False
    )

    user: Mapped["User"] = relationship(back_populates="sessions")


class PasswordResetToken(Base):
    __tablename__ = "password_reset_tokens"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid_str)
    user_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("users.id", ondelete="CASCADE"), index=True, nullable=False
    )
    token_hash: Mapped[str] = mapped_column(String(64), unique=True, index=True, nullable=False)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    used_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utc_now, nullable=False
    )


class OAuthState(Base):
    __tablename__ = "oauth_states"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid_str)
    user_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("users.id", ondelete="CASCADE"), index=True, nullable=False
    )
    state_hash: Mapped[str] = mapped_column(String(64), unique=True, index=True, nullable=False)
    redirect_after: Mapped[str] = mapped_column(String(256), nullable=False, default="/dashboard/accounts")
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    consumed_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utc_now, nullable=False
    )


class InstagramAccount(Base):
    __tablename__ = "instagram_accounts"
    __table_args__ = (
        UniqueConstraint("instagram_user_id", name="uq_instagram_accounts_ig_user_id"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid_str)
    user_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("users.id", ondelete="CASCADE"), index=True, nullable=False
    )
    # Professional IG User ID (<IG_ID>) used in graph.instagram.com and webhook entry[].id
    instagram_user_id: Mapped[str] = mapped_column(String(64), index=True, nullable=False)
    # Optional app-scoped ID returned by /me or /oauth/access_token
    app_scoped_id: Mapped[Optional[str]] = mapped_column(String(64), index=True, nullable=True)
    username: Mapped[str] = mapped_column(String(128), nullable=False)
    name: Mapped[Optional[str]] = mapped_column(String(200), nullable=True)
    account_type: Mapped[Optional[str]] = mapped_column(String(64), nullable=True)
    profile_picture_url: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    # Fernet-encrypted long-lived access token (NEVER exposed in API responses or logs)
    encrypted_access_token: Mapped[str] = mapped_column(Text, nullable=False)
    token_expires_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    token_refreshed_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    granted_scopes: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    webhook_subscribed: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    webhook_subscribed_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    webhook_last_error: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    connected_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utc_now, nullable=False
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utc_now, onupdate=utc_now, nullable=False
    )

    user: Mapped["User"] = relationship(back_populates="instagram_accounts")
    automations: Mapped[list["Automation"]] = relationship(
        back_populates="instagram_account", cascade="all, delete-orphan"
    )


class Automation(Base):
    __tablename__ = "automations"
    __table_args__ = (
        Index("ix_automations_user_status", "user_id", "status"),
        Index("ix_automations_reel_status", "reel_id", "status"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid_str)
    user_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("users.id", ondelete="CASCADE"), index=True, nullable=False
    )
    instagram_account_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("instagram_accounts.id", ondelete="CASCADE"), index=True, nullable=False
    )
    reel_id: Mapped[str] = mapped_column(String(128), index=True, nullable=False)
    reel_caption: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    reel_thumbnail_url: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    reel_permalink: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    reel_media_type: Mapped[Optional[str]] = mapped_column(String(64), nullable=True)
    reel_published_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    automation_name: Mapped[str] = mapped_column(String(160), nullable=False)
    keywords: Mapped[list[str]] = mapped_column(JSON, nullable=False, default=list)
    match_mode: Mapped[str] = mapped_column(String(24), nullable=False, default="contains")  # contains | exact
    case_sensitive: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    dm_message: Mapped[str] = mapped_column(Text, nullable=False)
    status: Mapped[str] = mapped_column(String(24), nullable=False, default="draft")  # draft | active | paused
    last_polled_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    last_poll_error: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utc_now, nullable=False
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utc_now, onupdate=utc_now, nullable=False
    )

    user: Mapped["User"] = relationship(back_populates="automations")
    instagram_account: Mapped["InstagramAccount"] = relationship(back_populates="automations")
    processed_comments: Mapped[list["ProcessedComment"]] = relationship(
        back_populates="automation", cascade="all, delete-orphan"
    )


class ProcessedComment(Base):
    __tablename__ = "processed_comments"
    __table_args__ = (
        UniqueConstraint("automation_id", "comment_id", name="uq_processed_comments_auto_comment"),
        Index("ix_processed_comments_user_status", "user_id", "reply_status"),
        Index("ix_processed_comments_processed_at", "processed_at"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid_str)
    automation_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("automations.id", ondelete="CASCADE"), index=True, nullable=False
    )
    user_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("users.id", ondelete="CASCADE"), index=True, nullable=False
    )
    instagram_account_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("instagram_accounts.id", ondelete="CASCADE"), index=True, nullable=False
    )
    reel_id: Mapped[str] = mapped_column(String(128), index=True, nullable=False)
    comment_id: Mapped[str] = mapped_column(String(128), index=True, nullable=False)
    commenter_ig_id: Mapped[Optional[str]] = mapped_column(String(128), nullable=True)
    commenter_username: Mapped[Optional[str]] = mapped_column(String(128), nullable=True)
    comment_text: Mapped[str] = mapped_column(Text, nullable=False, default="")
    comment_timestamp: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    matched_keyword: Mapped[Optional[str]] = mapped_column(String(128), nullable=True)
    detection_source: Mapped[str] = mapped_column(String(24), nullable=False, default="webhook")  # webhook | polling
    reply_status: Mapped[str] = mapped_column(String(24), nullable=False, default="pending")  # success | pending | failed | skipped
    meta_message_id: Mapped[Optional[str]] = mapped_column(String(256), nullable=True)
    error_code: Mapped[Optional[str]] = mapped_column(String(64), nullable=True)
    error_message: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    attempt_count: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    processed_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utc_now, nullable=False
    )

    automation: Mapped["Automation"] = relationship(back_populates="processed_comments")
