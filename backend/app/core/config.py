"""Application configuration loaded strictly from environment variables."""

import os
from functools import lru_cache
from typing import Literal

from cryptography.fernet import Fernet
from pydantic import Field, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=(".env", "../.env"),
        env_file_encoding="utf-8",
        extra="ignore",
        case_sensitive=False,
    )

    # Environment
    app_name: str = "ReplyFlow"
    environment: Literal["development", "staging", "production", "test"] = "development"
    debug: bool = False

    # MongoDB Atlas connection string (never hardcoded; set via env)
    mongodb_url: str = ""
    mongodb_db_name: str = "replyflow"
    # Optional fallback aliases supported automatically via model_post_init
    mongo_url: str = ""

    # Security keys (never hardcoded; must be set via env in production)
    secret_key: str = ""
    encryption_key: str = ""

    # Meta / Instagram API (supports both Unified Login [recommended for new apps]
    # and legacy Instagram API with Instagram Login)
    meta_app_id: str = ""
    meta_app_secret: str = ""
    # Set META_CONFIG_ID for "API setup with Unified login" (graph.facebook.com)
    meta_config_id: str = ""
    meta_redirect_uri: str = ""
    meta_webhook_verify_token: str = ""
    meta_graph_api_version: str = "v25.0"

    meta_oauth_authorize_url: str = "https://www.instagram.com/oauth/authorize"
    meta_oauth_token_url: str = "https://api.instagram.com/oauth/access_token"
    meta_graph_base_url: str = "https://graph.instagram.com"
    meta_fb_oauth_authorize_url: str = "https://www.facebook.com"
    meta_fb_graph_base_url: str = "https://graph.facebook.com"
    meta_http_timeout_seconds: float = 20.0

    # Minimum required scopes for legacy Instagram API with Instagram Login
    meta_oauth_scopes: tuple[str, ...] = (
        "instagram_business_basic",
        "instagram_business_manage_comments",
        "instagram_business_manage_messages",
    )

    # Frontend / CORS / Cookies
    frontend_url: str = ""
    cors_origins: str = ""
    cookie_secure: bool = False
    cookie_samesite: Literal["lax", "strict", "none"] = "lax"
    session_cookie_name: str = "instadms_session"
    csrf_cookie_name: str = "instadms_csrf"
    session_ttl_hours: int = 168  # 7 days
    password_reset_ttl_minutes: int = 30
    oauth_state_ttl_minutes: int = 10

    # Rate Limiting
    rate_limit_per_minute: int = 120
    auth_rate_limit_per_minute: int = 20

    # Background Processing
    enable_background_workers: bool = True
    comment_poll_interval_seconds: int = Field(default=120, ge=30, le=3600)
    token_refresh_check_interval_seconds: int = Field(default=21600, ge=60)
    token_refresh_threshold_days: int = Field(default=15, ge=1, le=55)

    # Optional SMTP for password reset emails
    smtp_host: str = ""
    smtp_port: int = 587
    smtp_username: str = ""
    smtp_password: str = ""
    smtp_from_email: str = ""
    smtp_use_tls: bool = True

    @field_validator("meta_graph_api_version", mode="before")
    @classmethod
    def normalize_api_version(cls, value: str) -> str:
        v = (value or "v25.0").strip().lstrip("/")
        if not v.startswith("v"):
            v = f"v{v}"
        return v

    def model_post_init(self, __context) -> None:
        """Auto-resolve Railway public URLs and MongoDB URI aliases."""
        if not self.mongodb_url.strip() and self.mongo_url.strip():
            self.mongodb_url = self.mongo_url.strip()

        railway_domain = os.environ.get("RAILWAY_PUBLIC_DOMAIN", "").strip().strip("/")
        default_base = f"https://{railway_domain}" if railway_domain else "http://localhost:3000"
        if not self.frontend_url.strip():
            self.frontend_url = default_base
        if not self.cors_origins.strip():
            if self.frontend_url.startswith("https://") or railway_domain:
                self.cors_origins = self.frontend_url.rstrip("/")
            else:
                self.cors_origins = "http://localhost:3000,http://127.0.0.1:3000"
        if not self.meta_redirect_uri.strip():
            self.meta_redirect_uri = f"{self.frontend_url.rstrip('/')}/api/instagram/callback"

    @property
    def cors_origin_list(self) -> list[str]:
        origins = [o.strip().rstrip("/") for o in self.cors_origins.split(",") if o.strip()]
        frontend = self.frontend_url.strip().rstrip("/")
        if frontend and frontend not in origins:
            origins.append(frontend)
        return origins

    @property
    def meta_configured(self) -> bool:
        return bool(
            self.meta_app_id.strip()
            and self.meta_app_secret.strip()
            and self.meta_redirect_uri.strip()
        )

    @property
    def meta_webhook_configured(self) -> bool:
        return bool(self.meta_app_secret.strip() and self.meta_webhook_verify_token.strip())

    @property
    def smtp_configured(self) -> bool:
        return bool(self.smtp_host.strip() and self.smtp_from_email.strip())

    @property
    def is_unified_login(self) -> bool:
        """True when using Meta's newer Instagram API with Unified Login (config_id)."""
        return bool(self.meta_config_id.strip())

    @property
    def active_auth_mode(self) -> str:
        return "unified_login" if self.is_unified_login else "instagram_login"

    @property
    def graph_api_versioned_url(self) -> str:
        base = self.meta_fb_graph_base_url if self.is_unified_login else self.meta_graph_base_url
        return f"{base.rstrip('/')}/{self.meta_graph_api_version}"

    def validate_runtime_secrets(self) -> None:
        """Validate required secrets at startup without logging credential values."""
        if self.environment == "production":
            missing = []
            if not self.mongodb_url.strip():
                missing.append("MONGODB_URL (MongoDB Atlas connection string)")
            elif not (
                self.mongodb_url.startswith("mongodb://")
                or self.mongodb_url.startswith("mongodb+srv://")
            ):
                missing.append("MONGODB_URL (must start with mongodb:// or mongodb+srv://)")
            if not self.secret_key or len(self.secret_key) < 32:
                missing.append("SECRET_KEY (min 32 chars)")
            if not self.encryption_key:
                missing.append("ENCRYPTION_KEY (valid Fernet key)")
            if missing:
                raise RuntimeError(
                    "Missing or invalid production environment variables: " + ", ".join(missing)
                )
        if self.encryption_key:
            try:
                Fernet(self.encryption_key.encode("utf-8"))
            except Exception as exc:
                raise RuntimeError(
                    "ENCRYPTION_KEY must be a valid URL-safe base64-encoded 32-byte Fernet key."
                ) from exc


@lru_cache
def get_settings() -> Settings:
    return Settings()
