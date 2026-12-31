"""MongoDB Atlas connection management, collection accessors, and index bootstrap."""

import logging
from typing import Optional

from pymongo import ASCENDING, DESCENDING, MongoClient
from pymongo.database import Database
from pymongo.uri_parser import parse_uri

from app.core.config import get_settings

logger = logging.getLogger(__name__)

_client: Optional[MongoClient] = None
_db: Optional[Database] = None


def _resolve_db_name(uri: str, fallback: str) -> str:
    try:
        parsed = parse_uri(uri)
        db_name = parsed.get("database")
        if db_name:
            return db_name
    except Exception:
        # Never log URI (contains credentials)
        logger.warning("Could not parse database name from MongoDB URI; using MONGODB_DB_NAME.")
    return fallback


def ensure_indexes(db: Database) -> None:
    """Create all unique, lookup, and TTL indexes idempotently."""
    # users
    db.users.create_index([("email", ASCENDING)], unique=True, name="uq_users_email")

    # user_sessions (auto-expired by MongoDB TTL background monitor)
    db.user_sessions.create_index([("token_hash", ASCENDING)], unique=True, name="uq_sessions_token_hash")
    db.user_sessions.create_index([("user_id", ASCENDING)], name="ix_sessions_user_id")
    db.user_sessions.create_index([("expires_at", ASCENDING)], expireAfterSeconds=0, name="ttl_sessions_expires_at")

    # password_reset_tokens
    db.password_reset_tokens.create_index(
        [("token_hash", ASCENDING)], unique=True, name="uq_reset_tokens_token_hash"
    )
    db.password_reset_tokens.create_index([("user_id", ASCENDING)], name="ix_reset_tokens_user_id")
    db.password_reset_tokens.create_index(
        [("expires_at", ASCENDING)], expireAfterSeconds=0, name="ttl_reset_tokens_expires_at"
    )

    # oauth_states
    db.oauth_states.create_index([("state_hash", ASCENDING)], unique=True, name="uq_oauth_states_hash")
    db.oauth_states.create_index([("user_id", ASCENDING)], name="ix_oauth_states_user_id")
    db.oauth_states.create_index(
        [("expires_at", ASCENDING)], expireAfterSeconds=0, name="ttl_oauth_states_expires_at"
    )

    # instagram_accounts (one IG professional account per workspace to prevent webhook leakage)
    db.instagram_accounts.create_index(
        [("instagram_user_id", ASCENDING)],
        unique=True,
        name="uq_instagram_accounts_ig_user_id",
    )
    db.instagram_accounts.create_index([("user_id", ASCENDING)], name="ix_ig_accounts_user_id")
    db.instagram_accounts.create_index([("app_scoped_id", ASCENDING)], name="ix_ig_accounts_app_scoped_id")

    # automations
    db.automations.create_index([("user_id", ASCENDING), ("status", ASCENDING)], name="ix_automations_user_status")
    db.automations.create_index([("reel_id", ASCENDING), ("status", ASCENDING)], name="ix_automations_reel_status")
    db.automations.create_index(
        [("instagram_account_id", ASCENDING), ("reel_id", ASCENDING), ("status", ASCENDING)],
        name="ix_automations_acc_reel_status",
    )
    db.automations.create_index([("created_at", DESCENDING)], name="ix_automations_created_at")

    # processed_comments (hard deduplication across webhook + polling races)
    db.processed_comments.create_index(
        [("automation_id", ASCENDING), ("comment_id", ASCENDING)],
        unique=True,
        name="uq_processed_comments_auto_comment",
    )
    db.processed_comments.create_index(
        [("user_id", ASCENDING), ("reply_status", ASCENDING)],
        name="ix_processed_comments_user_status",
    )
    db.processed_comments.create_index(
        [("instagram_account_id", ASCENDING), ("comment_id", ASCENDING)],
        name="ix_processed_comments_acc_comment",
    )
    db.processed_comments.create_index(
        [("processed_at", DESCENDING)],
        name="ix_processed_comments_processed_at",
    )


def init_db() -> Database:
    """Initialize global MongoDB client, verify connection, and ensure indexes."""
    global _client, _db
    if _db is not None:
        return _db

    settings = get_settings()
    uri = settings.mongodb_url.strip()
    if not uri:
        raise RuntimeError(
            "MONGODB_URL is not set. Configure your MongoDB Atlas connection string in environment variables."
        )

    db_name = _resolve_db_name(uri, settings.mongodb_db_name)
    _client = MongoClient(
        uri,
        tz_aware=True,
        serverSelectionTimeoutMS=10000,
        connectTimeoutMS=10000,
        maxPoolSize=25,
        retryWrites=True,
    )
    # Fail fast if credentials/network/IP allowlist are wrong
    _client.admin.command("ping")
    _db = _client[db_name]
    ensure_indexes(_db)
    logger.info("Connected to MongoDB database '%s' and ensured indexes.", db_name)
    return _db


def close_db() -> None:
    global _client, _db
    if _client is not None:
        _client.close()
    _client = None
    _db = None


def get_database() -> Database:
    """Return active MongoDB Database (lazily connecting when needed outside lifespan)."""
    if _db is None:
        return init_db()
    return _db


def set_database_override(db: Optional[Database]) -> None:
    """Allow isolated unit tests to inject a mongomock database."""
    global _db
    _db = db
    if db is not None:
        ensure_indexes(db)


def get_db() -> Database:
    """FastAPI dependency returning the MongoDB Database instance."""
    return get_database()
