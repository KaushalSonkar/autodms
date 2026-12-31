"""Official Meta Instagram OAuth, account management, and Reels media fetching endpoints."""

import logging
from datetime import timedelta
from typing import Optional
from urllib.parse import urlencode

from fastapi import APIRouter, Depends, HTTPException, Query, Request, status
from fastapi.responses import RedirectResponse
from sqlalchemy import func, select
from sqlalchemy.orm import Session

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
from app.models.entities import Automation, InstagramAccount, OAuthState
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


def _serialize_account(account: InstagramAccount, automation_count: int = 0) -> InstagramAccountResponse:
    return InstagramAccountResponse(
        id=account.id,
        instagram_user_id=account.instagram_user_id,
        username=account.username,
        name=account.name,
        account_type=account.account_type,
        profile_picture_url=account.profile_picture_url,
        token_expires_at=account.token_expires_at,
        token_refreshed_at=account.token_refreshed_at,
        granted_scopes=account.granted_scopes,
        webhook_subscribed=account.webhook_subscribed,
        webhook_subscribed_at=account.webhook_subscribed_at,
        webhook_last_error=account.webhook_last_error,
        connected_at=account.connected_at,
        token_status=_compute_token_status(account.token_expires_at),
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
    db: Session = Depends(get_db),
) -> OAuthUrlResponse:
    """Create a single-use OAuth state and return Meta's official Instagram authorization URL."""
    settings = get_settings()
    if not settings.meta_configured:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail=(
                "Meta Instagram OAuth is not configured on this server. "
                "Set META_APP_ID, META_APP_SECRET, and META_REDIRECT_URI in your .env file."
            ),
        )

    raw_state = generate_opaque_token(32)
    oauth_state = OAuthState(
        user_id=auth.user.id,
        state_hash=hash_token(raw_state),
        redirect_after=_safe_redirect_path(redirect_after),
        expires_at=utc_now() + timedelta(minutes=settings.oauth_state_ttl_minutes),
    )
    db.add(oauth_state)
    db.commit()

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
    db: Session = Depends(get_db),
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
    oauth_state = db.execute(
        select(OAuthState).where(OAuthState.state_hash == state_hash)
    ).scalar_one_or_none()

    if (
        not oauth_state
        or oauth_state.consumed_at is not None
        or ensure_utc(oauth_state.expires_at) <= utc_now()
    ):
        return _error_redirect("OAuth session expired or invalid. Please try connecting again.")

    # Verify browser session matches the user who initiated OAuth (prevents login CSRF)
    auth_ctx = get_optional_auth_context(request, db)
    if not auth_ctx or auth_ctx.user.id != oauth_state.user_id:
        return _error_redirect("Your session does not match this OAuth request. Please sign in and retry.")

    target_url = f"{settings.frontend_url.rstrip('/')}{_safe_redirect_path(oauth_state.redirect_after)}"
    # Mark state single-use immediately before making outbound token exchange calls
    oauth_state.consumed_at = utc_now()
    db.commit()

    meta_client = MetaInstagramClient()
    try:
        short_tok = await meta_client.exchange_code_for_short_lived_token(code)
        long_tok = await meta_client.exchange_for_long_lived_token(short_tok.access_token)
        profile = await meta_client.get_profile(long_tok.access_token)
    except MetaAPIError as exc:
        logger.warning("Instagram OAuth exchange failed: %s (code=%s)", exc.message, exc.error_code)
        return _error_redirect(exc.message, target=target_url)
    except Exception:
        logger.exception("Unexpected error during Instagram OAuth exchange.")
        return _error_redirect("Unexpected error connecting Instagram. Please try again.", target=target_url)

    # Check if IG account is already connected to a different SaaS user
    existing = db.execute(
        select(InstagramAccount).where(
            InstagramAccount.instagram_user_id == profile.instagram_user_id
        )
    ).scalar_one_or_none()

    if existing and existing.user_id != oauth_state.user_id:
        return _error_redirect(
            "This Instagram account is already connected to another workspace. "
            "Disconnect it there first before reconnecting.",
            target=target_url,
        )

    now = utc_now()
    expires_at = (
        now + timedelta(seconds=long_tok.expires_in)
        if long_tok.expires_in
        else now + timedelta(days=60)
    )
    encrypted_token = encrypt_secret(long_tok.access_token)

    # Attempt automatic webhook subscription for comments & messages
    webhook_subscribed = False
    webhook_error: Optional[str] = None
    try:
        await meta_client.subscribe_webhooks(
            access_token=long_tok.access_token,
            ig_user_id=profile.instagram_user_id,
            fields=("comments", "messages"),
        )
        webhook_subscribed = True
    except MetaAPIError as exc:
        webhook_error = exc.message[:500]
        logger.warning(
            "Connected @%s but webhook subscription failed: %s",
            profile.username,
            webhook_error,
        )

    if existing:
        existing.app_scoped_id = profile.app_scoped_id or short_tok.user_id
        existing.username = profile.username
        existing.name = profile.name
        existing.account_type = profile.account_type
        existing.profile_picture_url = profile.profile_picture_url
        existing.encrypted_access_token = encrypted_token
        existing.token_expires_at = expires_at
        existing.token_refreshed_at = now
        existing.granted_scopes = short_tok.permissions or ",".join(settings.meta_oauth_scopes)
        existing.webhook_subscribed = webhook_subscribed
        existing.webhook_subscribed_at = now if webhook_subscribed else None
        existing.webhook_last_error = webhook_error
        account = existing
    else:
        account = InstagramAccount(
            user_id=oauth_state.user_id,
            instagram_user_id=profile.instagram_user_id,
            app_scoped_id=profile.app_scoped_id or short_tok.user_id,
            username=profile.username,
            name=profile.name,
            account_type=profile.account_type,
            profile_picture_url=profile.profile_picture_url,
            encrypted_access_token=encrypted_token,
            token_expires_at=expires_at,
            token_refreshed_at=now,
            granted_scopes=short_tok.permissions or ",".join(settings.meta_oauth_scopes),
            webhook_subscribed=webhook_subscribed,
            webhook_subscribed_at=now if webhook_subscribed else None,
            webhook_last_error=webhook_error,
            connected_at=now,
        )
        db.add(account)

    db.commit()
    params = {"connected": "1", "username": profile.username}
    if webhook_error:
        params["webhook_warning"] = "Connected, but webhook subscription needs attention."
    return RedirectResponse(url=f"{target_url}?{urlencode(params)}", status_code=302)


@router.get("/accounts", response_model=list[InstagramAccountResponse])
def list_accounts(
    auth: AuthContext = Depends(get_current_auth),
    db: Session = Depends(get_db),
) -> list[InstagramAccountResponse]:
    accounts = db.execute(
        select(InstagramAccount)
        .where(InstagramAccount.user_id == auth.user.id)
        .order_by(InstagramAccount.connected_at.desc())
    ).scalars().all()

    counts_rows = db.execute(
        select(Automation.instagram_account_id, func.count(Automation.id))
        .where(Automation.user_id == auth.user.id)
        .group_by(Automation.instagram_account_id)
    ).all()
    counts = {row[0]: int(row[1]) for row in counts_rows}

    return [_serialize_account(acc, counts.get(acc.id, 0)) for acc in accounts]


@router.post("/accounts/{account_id}/refresh-token", response_model=InstagramAccountResponse)
async def refresh_account_token(
    account_id: str,
    auth: AuthContext = Depends(get_current_auth),
    db: Session = Depends(get_db),
) -> InstagramAccountResponse:
    account = db.execute(
        select(InstagramAccount).where(
            InstagramAccount.id == account_id,
            InstagramAccount.user_id == auth.user.id,
        )
    ).scalar_one_or_none()
    if not account:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Instagram account not found.")

    try:
        current_token = decrypt_secret(account.encrypted_access_token)
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc))

    meta_client = MetaInstagramClient()
    try:
        refreshed = await meta_client.refresh_long_lived_token(current_token)
        profile = await meta_client.get_profile(refreshed.access_token)
    except MetaAPIError as exc:
        raise HTTPException(status_code=exc.status_code if 400 <= exc.status_code < 500 else 502, detail=exc.message)

    now = utc_now()
    account.encrypted_access_token = encrypt_secret(refreshed.access_token)
    account.token_refreshed_at = now
    if refreshed.expires_in:
        account.token_expires_at = now + timedelta(seconds=refreshed.expires_in)
    account.username = profile.username
    account.name = profile.name
    account.profile_picture_url = profile.profile_picture_url
    account.account_type = profile.account_type
    db.commit()
    db.refresh(account)

    count = db.execute(
        select(func.count(Automation.id)).where(Automation.instagram_account_id == account.id)
    ).scalar_one()
    return _serialize_account(account, int(count))


@router.post("/accounts/{account_id}/subscribe-webhooks", response_model=InstagramAccountResponse)
async def subscribe_account_webhooks(
    account_id: str,
    auth: AuthContext = Depends(get_current_auth),
    db: Session = Depends(get_db),
) -> InstagramAccountResponse:
    account = db.execute(
        select(InstagramAccount).where(
            InstagramAccount.id == account_id,
            InstagramAccount.user_id == auth.user.id,
        )
    ).scalar_one_or_none()
    if not account:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Instagram account not found.")

    try:
        token = decrypt_secret(account.encrypted_access_token)
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc))

    meta_client = MetaInstagramClient()
    try:
        await meta_client.subscribe_webhooks(token, account.instagram_user_id)
        account.webhook_subscribed = True
        account.webhook_subscribed_at = utc_now()
        account.webhook_last_error = None
        db.commit()
    except MetaAPIError as exc:
        account.webhook_subscribed = False
        account.webhook_last_error = exc.message[:500]
        db.commit()
        raise HTTPException(status_code=502, detail=exc.message)

    db.refresh(account)
    count = db.execute(
        select(func.count(Automation.id)).where(Automation.instagram_account_id == account.id)
    ).scalar_one()
    return _serialize_account(account, int(count))


@router.delete("/accounts/{account_id}", response_model=MessageResponse)
def disconnect_account(
    account_id: str,
    auth: AuthContext = Depends(get_current_auth),
    db: Session = Depends(get_db),
) -> MessageResponse:
    account = db.execute(
        select(InstagramAccount).where(
            InstagramAccount.id == account_id,
            InstagramAccount.user_id == auth.user.id,
        )
    ).scalar_one_or_none()
    if not account:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Instagram account not found.")

    username = account.username
    db.delete(account)
    db.commit()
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
    db: Session = Depends(get_db),
) -> ReelsPageResponse:
    """Fetch real authenticated account media/Reels from Meta Graph API with pagination."""
    account = db.execute(
        select(InstagramAccount).where(
            InstagramAccount.id == account_id,
            InstagramAccount.user_id == auth.user.id,
        )
    ).scalar_one_or_none()
    if not account:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Instagram account not found.")

    if account.token_expires_at and ensure_utc(account.token_expires_at) <= utc_now():
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Instagram access token has expired. Please reconnect your account.",
        )

    try:
        access_token = decrypt_secret(account.encrypted_access_token)
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc))

    meta_client = MetaInstagramClient()
    try:
        payload = await meta_client.list_media(
            access_token=access_token,
            ig_user_id=account.instagram_user_id,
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
        if search_q:
            if search_q not in caption.casefold() and search_q not in item_id.casefold():
                continue

        # Prefer thumbnail_url for Reels/Videos; fall back to media_url for image media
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
        account_id=account.id,
        instagram_user_id=account.instagram_user_id,
        total_fetched=len(items),
    )
