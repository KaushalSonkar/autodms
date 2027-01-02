"""Official Meta Instagram OAuth, account management, and Reels media fetching endpoints (MongoDB)."""

import logging
from datetime import timedelta
from typing import Any, Optional
from urllib.parse import urlencode

from fastapi import APIRouter, Depends, HTTPException, Query, Request, status
from fastapi.responses import RedirectResponse
from pymongo import DESCENDING
from pymongo.database import Database

from app.core.config import get_settings
from app.core.database import get_db
from app.core.deps import AuthContext, get_current_auth, get_optional_auth_context
from app.core.security import (
    decrypt_secret,
    encrypt_secret,
    ensure_utc,
    generate_opaque_token,
    hash_token,
    utc_now,
)
from app.models.entities import new_id
from app.schemas.api import (
    InstagramAccountResponse,
    MessageResponse,
    OAuthUrlResponse,
    ReelItem,
    ReelsPageResponse,
)
from app.services.meta_instagram import (
    MetaAPIError,
    MetaInstagramClient,
    build_authorization_url,
    parse_meta_timestamp,
)

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/api/instagram", tags=["Instagram"])


def _compute_token_status(expires_at) -> str:
    exp = ensure_utc(expires_at)
    if exp is None:
        return "unknown"
    now = utc_now()
    if exp <= now:
        return "expired"
    if (exp - now) <= timedelta(days=7):
        return "expiring_soon"
    return "valid"


def _serialize_account(account: dict[str, Any], automation_count: int = 0) -> InstagramAccountResponse:
    return InstagramAccountResponse(
        id=str(account["_id"]),
        instagram_user_id=account["instagram_user_id"],
        username=account["username"],
        name=account.get("name"),
        account_type=account.get("account_type"),
        profile_picture_url=account.get("profile_picture_url"),
        token_expires_at=account.get("token_expires_at"),
        token_refreshed_at=account.get("token_refreshed_at"),
        granted_scopes=account.get("granted_scopes"),
        webhook_subscribed=bool(account.get("webhook_subscribed", False)),
        webhook_subscribed_at=account.get("webhook_subscribed_at"),
        webhook_last_error=account.get("webhook_last_error"),
        connected_at=account["connected_at"],
        token_status=_compute_token_status(account.get("token_expires_at")),
        automation_count=automation_count,
    )


def _safe_redirect_path(path: Optional[str]) -> str:
    if not path or not path.startswith("/") or path.startswith("//"):
        return "/dashboard/accounts"
    return path[:256]


@router.get("/connect-url", response_model=OAuthUrlResponse)
def get_connect_url(
    redirect_after: str = Query(default="/dashboard/accounts"),
    auth: AuthContext = Depends(get_current_auth),
    db: Database = Depends(get_db),
) -> OAuthUrlResponse:
    """Create a single-use OAuth state and return Meta's official Instagram authorization URL."""
    settings = get_settings()
    if not settings.meta_configured:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail=(
                "Meta Instagram OAuth is not configured on this server. "
                "Set META_APP_ID, META_APP_SECRET, and META_REDIRECT_URI in your environment."
            ),
        )

    raw_state = generate_opaque_token(32)
    now = utc_now()
    db.oauth_states.insert_one(
        {
            "_id": new_id(),
            "user_id": auth.user["_id"],
            "state_hash": hash_token(raw_state),
            "redirect_after": _safe_redirect_path(redirect_after),
            "expires_at": now + timedelta(minutes=settings.oauth_state_ttl_minutes),
            "consumed_at": None,
            "created_at": now,
        }
    )

    authorization_url = build_authorization_url(state=raw_state)
    return OAuthUrlResponse(authorization_url=authorization_url)


@router.get("/callback")
async def oauth_callback(
    request: Request,
    code: Optional[str] = Query(default=None),
    state: Optional[str] = Query(default=None),
    error: Optional[str] = Query(default=None),
    error_reason: Optional[str] = Query(default=None),
    error_description: Optional[str] = Query(default=None),
    db: Database = Depends(get_db),
):
    """Handle Meta OAuth callback server-side, encrypt tokens, subscribe webhooks, redirect UI."""
    settings = get_settings()
    base_redirect = f"{settings.frontend_url.rstrip('/')}/dashboard/accounts"

    def _error_redirect(msg: str, target: str = base_redirect) -> RedirectResponse:
        return RedirectResponse(url=f"{target}?{urlencode({'error': msg})}", status_code=302)

    if error:
        desc = error_description or error_reason or error
        return _error_redirect(f"Instagram connection cancelled: {desc}")

    if not code or not state:
        return _error_redirect("Missing authorization code or OAuth state parameter.")

    if not settings.meta_configured:
        return _error_redirect("Meta Instagram OAuth is not configured on this server.")

    state_hash = hash_token(state)
    now = utc_now()
    oauth_state = db.oauth_states.find_one({"state_hash": state_hash})

    if (
        not oauth_state
        or oauth_state.get("consumed_at") is not None
        or ensure_utc(oauth_state.get("expires_at")) <= now
    ):
        return _error_redirect("OAuth session expired or invalid. Please try connecting again.")

    auth_ctx = get_optional_auth_context(request, db)
    if not auth_ctx or auth_ctx.user["_id"] != oauth_state["user_id"]:
        return _error_redirect(
            "Your session does not match this OAuth request. Please sign in and retry."
        )

    target_url = f"{settings.frontend_url.rstrip('/')}{_safe_redirect_path(oauth_state.get('redirect_after'))}"
    # Mark state single-use atomically before outbound token exchange
    consumed = db.oauth_states.update_one(
        {"_id": oauth_state["_id"], "consumed_at": None},
        {"$set": {"consumed_at": now}},
    )
    if consumed.modified_count != 1:
        return _error_redirect("OAuth session was already used. Please try connecting again.")

    meta_client = MetaInstagramClient()
    now = utc_now()
    connected_usernames: list[str] = []
    webhook_warnings: list[str] = []

    if settings.is_unified_login:
        try:
            tok = await meta_client.exchange_unified_code_for_token(code)
            profiles = await meta_client.get_assigned_instagram_accounts(tok.access_token)
        except MetaAPIError as exc:
            logger.warning("Unified Login OAuth failed: %s (code=%s)", exc.message, exc.error_code)
            return _error_redirect(exc.message, target=target_url)
        except Exception:
            logger.exception("Unexpected error during Unified Login OAuth exchange.")
            return _error_redirect(
                "Unexpected error connecting Instagram. Please try again.", target=target_url
            )

        if not profiles:
            return _error_redirect(
                "No Instagram account was selected during login. Please reconnect and select "
                "your Instagram professional account inside Meta's Business Login prompt.",
                target=target_url,
            )

        expires_at = now + timedelta(seconds=tok.expires_in) if tok.expires_in else None
        encrypted_token = encrypt_secret(tok.access_token)
        granted_scopes = f"unified_login:{settings.meta_config_id}"
        short_user_id = None
    else:
        try:
            short_tok = await meta_client.exchange_code_for_short_lived_token(code)
            tok = await meta_client.exchange_for_long_lived_token(short_tok.access_token)
            single_profile = await meta_client.get_profile(tok.access_token)
            profiles = [single_profile]
        except MetaAPIError as exc:
            logger.warning("Instagram OAuth exchange failed: %s (code=%s)", exc.message, exc.error_code)
            return _error_redirect(exc.message, target=target_url)
        except Exception:
            logger.exception("Unexpected error during Instagram OAuth exchange.")
            return _error_redirect(
                "Unexpected error connecting Instagram. Please try again.", target=target_url
            )

        expires_at = (
            now + timedelta(seconds=tok.expires_in) if tok.expires_in else now + timedelta(days=60)
        )
        encrypted_token = encrypt_secret(tok.access_token)
        granted_scopes = short_tok.permissions or ",".join(settings.meta_oauth_scopes)
        short_user_id = short_tok.user_id

    for profile in profiles:
        existing = db.instagram_accounts.find_one({"instagram_user_id": profile.instagram_user_id})
        if existing and existing["user_id"] != oauth_state["user_id"]:
            if len(profiles) == 1:
                return _error_redirect(
                    "This Instagram account is already connected to another workspace. "
                    "Disconnect it there first before reconnecting.",
                    target=target_url,
                )
            continue

        webhook_subscribed = False
        webhook_error: Optional[str] = None
        try:
            await meta_client.subscribe_webhooks(
                access_token=tok.access_token,
                ig_user_id=profile.instagram_user_id,
                fields=("comments", "messages"),
            )
            webhook_subscribed = True
        except MetaAPIError as exc:
            webhook_error = exc.message[:500]
            webhook_warnings.append(webhook_error)
            logger.warning(
                "Connected @%s but webhook subscription failed: %s",
                profile.username,
                webhook_error,
            )

        fields_update = {
            "app_scoped_id": profile.app_scoped_id or short_user_id,
            "username": profile.username,
            "name": profile.name,
            "account_type": profile.account_type,
            "profile_picture_url": profile.profile_picture_url,
            "encrypted_access_token": encrypted_token,
            "token_expires_at": expires_at,
            "token_refreshed_at": now,
            "granted_scopes": granted_scopes,
            "webhook_subscribed": webhook_subscribed,
            "webhook_subscribed_at": now if webhook_subscribed else None,
            "webhook_last_error": webhook_error,
            "updated_at": now,
        }

        if existing:
            db.instagram_accounts.update_one({"_id": existing["_id"]}, {"$set": fields_update})
        else:
            db.instagram_accounts.insert_one(
                {
                    "_id": new_id(),
                    "user_id": oauth_state["user_id"],
                    "instagram_user_id": profile.instagram_user_id,
                    "connected_at": now,
                    **fields_update,
                }
            )
        connected_usernames.append(profile.username)

    if not connected_usernames:
        return _error_redirect(
            "Selected Instagram account(s) are already connected to another workspace.",
            target=target_url,
        )

    params = {"connected": "1", "username": ", ".join(connected_usernames)}
    if webhook_warnings:
        params["webhook_warning"] = "Connected, but webhook subscription needs attention."
    return RedirectResponse(url=f"{target_url}?{urlencode(params)}", status_code=302)


@router.get("/accounts", response_model=list[InstagramAccountResponse])
def list_accounts(
    auth: AuthContext = Depends(get_current_auth),
    db: Database = Depends(get_db),
) -> list[InstagramAccountResponse]:
    accounts = list(
        db.instagram_accounts.find({"user_id": auth.user["_id"]}).sort("connected_at", DESCENDING)
    )
    counts_cursor = db.automations.aggregate(
        [
            {"$match": {"user_id": auth.user["_id"]}},
            {"$group": {"_id": "$instagram_account_id", "count": {"$sum": 1}}},
        ]
    )
    counts = {str(row["_id"]): int(row["count"]) for row in counts_cursor}
    return [_serialize_account(acc, counts.get(str(acc["_id"]), 0)) for acc in accounts]


@router.post("/accounts/{account_id}/refresh-token", response_model=InstagramAccountResponse)
async def refresh_account_token(
    account_id: str,
    auth: AuthContext = Depends(get_current_auth),
    db: Database = Depends(get_db),
) -> InstagramAccountResponse:
    account = db.instagram_accounts.find_one({"_id": account_id, "user_id": auth.user["_id"]})
    if not account:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="Instagram account not found."
        )

    try:
        current_token = decrypt_secret(account["encrypted_access_token"])
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc))

    meta_client = MetaInstagramClient()
    try:
        refreshed = await meta_client.refresh_long_lived_token(current_token)
        profile = await meta_client.get_profile(
            refreshed.access_token, ig_user_id=account["instagram_user_id"]
        )
    except MetaAPIError as exc:
        raise HTTPException(
            status_code=exc.status_code if 400 <= exc.status_code < 500 else 502,
            detail=exc.message,
        )

    now = utc_now()
    updates: dict[str, Any] = {
        "encrypted_access_token": encrypt_secret(refreshed.access_token),
        "token_refreshed_at": now,
        "username": profile.username,
        "name": profile.name,
        "profile_picture_url": profile.profile_picture_url,
        "account_type": profile.account_type,
        "updated_at": now,
    }
    if refreshed.expires_in:
        updates["token_expires_at"] = now + timedelta(seconds=refreshed.expires_in)

    db.instagram_accounts.update_one({"_id": account["_id"]}, {"$set": updates})
    account.update(updates)
    count = db.automations.count_documents({"instagram_account_id": account["_id"]})
    return _serialize_account(account, int(count))


@router.post("/accounts/{account_id}/subscribe-webhooks", response_model=InstagramAccountResponse)
async def subscribe_account_webhooks(
    account_id: str,
    auth: AuthContext = Depends(get_current_auth),
    db: Database = Depends(get_db),
) -> InstagramAccountResponse:
    account = db.instagram_accounts.find_one({"_id": account_id, "user_id": auth.user["_id"]})
    if not account:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="Instagram account not found."
        )

    try:
        token = decrypt_secret(account["encrypted_access_token"])
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc))

    meta_client = MetaInstagramClient()
    now = utc_now()
    try:
        await meta_client.subscribe_webhooks(token, account["instagram_user_id"])
        updates = {
            "webhook_subscribed": True,
            "webhook_subscribed_at": now,
            "webhook_last_error": None,
            "updated_at": now,
        }
        db.instagram_accounts.update_one({"_id": account["_id"]}, {"$set": updates})
        account.update(updates)
    except MetaAPIError as exc:
        db.instagram_accounts.update_one(
            {"_id": account["_id"]},
            {
                "$set": {
                    "webhook_subscribed": False,
                    "webhook_last_error": exc.message[:500],
                    "updated_at": now,
                }
            },
        )
        raise HTTPException(status_code=502, detail=exc.message)

    count = db.automations.count_documents({"instagram_account_id": account["_id"]})
    return _serialize_account(account, int(count))


@router.delete("/accounts/{account_id}", response_model=MessageResponse)
def disconnect_account(
    account_id: str,
    auth: AuthContext = Depends(get_current_auth),
    db: Database = Depends(get_db),
) -> MessageResponse:
    account = db.instagram_accounts.find_one({"_id": account_id, "user_id": auth.user["_id"]})
    if not account:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="Instagram account not found."
        )

    username = account["username"]
    # Explicit cascade delete for MongoDB
    db.processed_comments.delete_many(
        {"instagram_account_id": account["_id"], "user_id": auth.user["_id"]}
    )
    db.automations.delete_many(
        {"instagram_account_id": account["_id"], "user_id": auth.user["_id"]}
    )
    db.instagram_accounts.delete_one({"_id": account["_id"], "user_id": auth.user["_id"]})
    return MessageResponse(
        message=f"Disconnected @{username} and removed its encrypted access token and automations."
    )


@router.get("/accounts/{account_id}/reels", response_model=ReelsPageResponse)
async def list_account_reels(
    account_id: str,
    limit: int = Query(default=24, ge=1, le=50),
    after: Optional[str] = Query(default=None),
    before: Optional[str] = Query(default=None),
    search: Optional[str] = Query(default=None, max_length=120),
    include_all_media: bool = Query(default=False),
    auth: AuthContext = Depends(get_current_auth),
    db: Database = Depends(get_db),
) -> ReelsPageResponse:
    """Fetch real authenticated account media/Reels from Meta Graph API with pagination."""
    account = db.instagram_accounts.find_one({"_id": account_id, "user_id": auth.user["_id"]})
    if not account:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="Instagram account not found."
        )

    expires_at = ensure_utc(account.get("token_expires_at"))
    if expires_at and expires_at <= utc_now():
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Instagram access token has expired. Please reconnect your account.",
        )

    try:
        access_token = decrypt_secret(account["encrypted_access_token"])
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc))

    meta_client = MetaInstagramClient()
    try:
        payload = await meta_client.list_media(
            access_token=access_token,
            ig_user_id=account["instagram_user_id"],
            limit=limit,
            after=after,
            before=before,
        )
    except MetaAPIError as exc:
        status_code = exc.status_code if exc.status_code in {400, 401, 403, 429} else 502
        raise HTTPException(status_code=status_code, detail=exc.message)

    raw_items = payload.get("data") or []
    items: list[ReelItem] = []
    search_q = search.strip().casefold() if search else None

    for m in raw_items:
        product_type = (m.get("media_product_type") or "").upper()
        media_type = (m.get("media_type") or "").upper()
        is_reel = product_type == "REELS" or media_type == "VIDEO"
        if not include_all_media and not is_reel:
            continue

        caption = m.get("caption") or ""
        item_id = str(m.get("id") or "")
        if search_q and search_q not in caption.casefold() and search_q not in item_id.casefold():
            continue

        thumb = m.get("thumbnail_url") or (m.get("media_url") if media_type == "IMAGE" else None)
        items.append(
            ReelItem(
                id=item_id,
                caption=m.get("caption"),
                media_type=media_type or None,
                media_product_type=product_type or None,
                thumbnail_url=thumb,
                media_url=m.get("media_url"),
                permalink=m.get("permalink"),
                timestamp=parse_meta_timestamp(m.get("timestamp")),
                like_count=m.get("like_count"),
                comments_count=m.get("comments_count"),
            )
        )

    paging = payload.get("paging") if isinstance(payload.get("paging"), dict) else {}
    cursors = paging.get("cursors") if isinstance(paging.get("cursors"), dict) else {}
    has_next = bool(paging.get("next"))

    return ReelsPageResponse(
        items=items,
        next_cursor=cursors.get("after") if has_next else None,
        previous_cursor=cursors.get("before"),
        has_next=has_next,
        account_id=str(account["_id"]),
        instagram_user_id=account["instagram_user_id"],
        total_fetched=len(items),
    )
