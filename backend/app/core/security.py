"""Security primitives: Argon2id password hashing, Fernet token encryption, HMAC webhook verification."""

import base64
import hashlib
import hmac
import logging
import secrets
from datetime import datetime, timezone
from functools import lru_cache

from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerifyMismatchError
from cryptography.fernet import Fernet, InvalidToken

from app.core.config import get_settings

logger = logging.getLogger(__name__)

_password_hasher = PasswordHasher(
    time_cost=2,
    memory_cost=65536,
    parallelism=1,
    hash_len=32,
)


def utc_now() -> datetime:
    return datetime.now(timezone.utc)


def ensure_utc(dt: datetime | None) -> datetime | None:
    """Normalize naive datetimes (e.g., returned by SQLite) to UTC-aware datetimes."""
    if dt is None:
        return None
    if dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


def hash_password(password: str) -> str:
    return _password_hasher.hash(password)


def verify_password(password: str, password_hash: str) -> bool:
    try:
        return _password_hasher.verify(password_hash, password)
    except (VerifyMismatchError, InvalidHashError):
        return False


def password_needs_rehash(password_hash: str) -> bool:
    try:
        return _password_hasher.check_needs_rehash(password_hash)
    except InvalidHashError:
        return False


def generate_opaque_token(nbytes: int = 32) -> str:
    return secrets.token_urlsafe(nbytes)


def hash_token(raw_token: str) -> str:
    """SHA-256 hex digest for storing session, reset, and OAuth state tokens safely."""
    return hashlib.sha256(raw_token.encode("utf-8")).hexdigest()


@lru_cache
def _get_fernet() -> Fernet:
    """Return configured Fernet cipher.

    In production, ENCRYPTION_KEY is strictly required (validated at startup).
    In development/test only, if ENCRYPTION_KEY is omitted, a deterministic key
    derived from SECRET_KEY (or an ephemeral warning key) prevents silent failures
    while logging a clear warning.
    """
    settings = get_settings()
    if settings.encryption_key:
        return Fernet(settings.encryption_key.encode("utf-8"))

    if settings.environment == "production":
        raise RuntimeError("ENCRYPTION_KEY must be set in production.")

    seed = settings.secret_key or "instadms-dev-only-ephemeral-key"
    if not settings.secret_key:
        logger.warning(
            "ENCRYPTION_KEY and SECRET_KEY are unset; deriving a dev-only encryption key. "
            "Set ENCRYPTION_KEY in .env before connecting real Instagram accounts."
        )
    derived = base64.urlsafe_b64encode(hashlib.sha256(seed.encode("utf-8")).digest())
    return Fernet(derived)


def encrypt_secret(plaintext: str) -> str:
    if not plaintext:
        raise ValueError("Cannot encrypt an empty secret.")
    return _get_fernet().encrypt(plaintext.encode("utf-8")).decode("utf-8")


def decrypt_secret(ciphertext: str) -> str:
    try:
        return _get_fernet().decrypt(ciphertext.encode("utf-8")).decode("utf-8")
    except InvalidToken as exc:
        raise ValueError(
            "Failed to decrypt stored Instagram access token. "
            "Verify ENCRYPTION_KEY matches the key used when the account was connected."
        ) from exc


def verify_meta_webhook_signature(
    raw_body: bytes,
    signature_header: str | None,
    app_secret: str,
) -> bool:
    """Validate Meta X-Hub-Signature-256 header using constant-time HMAC-SHA256."""
    if not signature_header or not app_secret:
        return False
    if not signature_header.startswith("sha256="):
        return False
    received_sig = signature_header[len("sha256=") :].strip().lower()
    expected_sig = hmac.new(
        app_secret.encode("utf-8"),
        raw_body,
        hashlib.sha256,
    ).hexdigest().lower()
    return hmac.compare_digest(received_sig, expected_sig)


def constant_time_equals(a: str, b: str) -> bool:
    return hmac.compare_digest(a.encode("utf-8"), b.encode("utf-8"))
