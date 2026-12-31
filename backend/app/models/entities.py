"""MongoDB document helpers & collection name constants."""

import uuid
from typing import Any


def new_id() -> str:
    return str(uuid.uuid4())


def doc_id(doc: dict[str, Any]) -> str:
    return str(doc["_id"])


USERS = "users"
USER_SESSIONS = "user_sessions"
PASSWORD_RESET_TOKENS = "password_reset_tokens"
OAUTH_STATES = "oauth_states"
INSTAGRAM_ACCOUNTS = "instagram_accounts"
AUTOMATIONS = "automations"
PROCESSED_COMMENTS = "processed_comments"
