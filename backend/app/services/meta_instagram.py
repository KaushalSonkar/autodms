"""Official Meta Instagram API client supporting BOTH login products:

1. Instagram API with Unified Login (META_CONFIG_ID set — recommended/required for new apps)
   - OAuth: https://www.facebook.com/{version}/dialog/oauth (with config_id)
   - Token: GET https://graph.facebook.com/{version}/oauth/access_token
   - Assets: GET https://graph.facebook.com/{version}/me/assigned_instagram_accounts
   - API Host: https://graph.facebook.com/{version}
   - Token Type: Business Integration System User Access Token (SUAT)

2. Legacy Instagram API with Instagram Login (META_CONFIG_ID empty)
   - OAuth: https://www.instagram.com/oauth/authorize
   - Token: POST https://api.instagram.com/oauth/access_token -> ig_exchange_token
   - API Host: https://graph.instagram.com/{version}

All access tokens and client secrets remain strictly server-side and are never logged.
"""

from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Any, Optional
from urllib.parse import urlencode

import httpx

from app.core.config import get_settings


class MetaAPIError(Exception):
    """Sanitized Meta Graph API error (never contains tokens or app secrets)."""

    def __init__(
        self,
        message: str,
        *,
        status_code: int = 502,
        error_code: Optional[int | str] = None,
        error_subcode: Optional[int | str] = None,
        error_type: Optional[str] = None,
    ) -> None:
        super().__init__(message)
        self.message = message
        self.status_code = status_code
        self.error_code = str(error_code) if error_code is not None else None
        self.error_subcode = str(error_subcode) if error_subcode is not None else None
        self.error_type = error_type

    @property
    def is_rate_limited(self) -> bool:
        return self.status_code == 429 or self.error_code in {"4", "17", "32", "613", "80002"}

    @property
    def is_token_invalid(self) -> bool:
        return self.error_code in {"190"} or self.status_code == 401

    @property
    def is_private_reply_window_or_duplicate(self) -> bool:
        msg = self.message.lower()
        return any(
            phrase in msg
            for phrase in (
                "7 day",
                "seven day",
                "already replied",
                "already sent",
                "private reply",
                "outside the allowed window",
                "cannot reply",
            )
        )


@dataclass
class TokenResult:
    access_token: str
    user_id: Optional[str] = None
    expires_in: Optional[int] = None
    permissions: Optional[str] = None


@dataclass
class InstagramProfile:
    instagram_user_id: str
    app_scoped_id: Optional[str]
    username: str
    name: Optional[str]
    account_type: Optional[str]
    profile_picture_url: Optional[str]


def parse_meta_timestamp(raw: Optional[str]) -> Optional[datetime]:
    if not raw:
        return None
    try:
        cleaned = raw.replace("Z", "+00:00")
        if len(cleaned) >= 5 and cleaned[-5] in {"+", "-"} and ":" not in cleaned[-5:]:
            cleaned = f"{cleaned[:-2]}:{cleaned[-2:]}"
        dt = datetime.fromisoformat(cleaned)
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        return dt.astimezone(timezone.utc)
    except ValueError:
        return None


def _raise_for_meta_error(response: httpx.Response, fallback: str) -> None:
    try:
        payload = response.json()
    except ValueError:
        payload = {}

    err = payload.get("error") if isinstance(payload, dict) else None
    if isinstance(err, dict):
        msg = str(err.get("message") or err.get("error_user_msg") or fallback)
        raise MetaAPIError(
            msg,
            status_code=response.status_code,
            error_code=err.get("code"),
            error_subcode=err.get("error_subcode"),
            error_type=err.get("type"),
        )
    if isinstance(payload, dict) and payload.get("error_message"):
        raise MetaAPIError(
            str(payload["error_message"]),
            status_code=response.status_code,
            error_code=payload.get("code"),
            error_type=payload.get("error_type"),
        )
    raise MetaAPIError(fallback, status_code=response.status_code)


def build_authorization_url(state: str) -> str:
    """Build Meta OAuth authorization URL (Unified Login if META_CONFIG_ID is set, else legacy)."""
    settings = get_settings()
    if not settings.meta_configured:
        raise MetaAPIError(
            "Meta Instagram OAuth is not configured. Set META_APP_ID, META_APP_SECRET, "
            "and META_REDIRECT_URI in the backend environment.",
            status_code=503,
        )

    if settings.is_unified_login:
        params = {
            "client_id": settings.meta_app_id,
            "redirect_uri": settings.meta_redirect_uri,
            "config_id": settings.meta_config_id,
            "response_type": "code",
            "state": state,
        }
        base = f"{settings.meta_fb_oauth_authorize_url.rstrip('/')}/{settings.meta_graph_api_version}/dialog/oauth"
        return f"{base}?{urlencode(params)}"

    params = {
        "client_id": settings.meta_app_id,
        "redirect_uri": settings.meta_redirect_uri,
        "response_type": "code",
        "scope": ",".join(settings.meta_oauth_scopes),
        "state": state,
        "force_reauth": "true",
    }
    return f"{settings.meta_oauth_authorize_url}?{urlencode(params)}"


class MetaInstagramClient:
    """Async client supporting Unified Login (graph.facebook.com) and legacy Instagram Login."""

    def __init__(self, http_client: Optional[httpx.AsyncClient] = None) -> None:
        self.settings = get_settings()
        self._external_client = http_client

    def _client(self) -> httpx.AsyncClient:
        if self._external_client is not None:
            return self._external_client
        return httpx.AsyncClient(timeout=self.settings.meta_http_timeout_seconds)

    async def _request(self, method: str, url: str, **kwargs) -> httpx.Response:
        if self._external_client is not None:
            return await self._external_client.request(method, url, **kwargs)
        async with self._client() as client:
            return await client.request(method, url, **kwargs)

    # -------------------------------------------------------------------------
    # Unified Login (Facebook Login for Business -> graph.facebook.com)
    # -------------------------------------------------------------------------

    async def exchange_unified_code_for_token(self, code: str) -> TokenResult:
        """GET https://graph.facebook.com/{version}/oauth/access_token"""
        clean_code = code.split("#", 1)[0].strip()
        if not clean_code:
            raise MetaAPIError("Authorization code is empty.", status_code=400)

        url = f"{self.settings.graph_api_versioned_url}/oauth/access_token"
        params = {
            "client_id": self.settings.meta_app_id,
            "client_secret": self.settings.meta_app_secret,
            "redirect_uri": self.settings.meta_redirect_uri,
            "code": clean_code,
        }
        resp = await self._request("GET", url, params=params)
        if resp.status_code >= 400:
            _raise_for_meta_error(
                resp, "Failed to exchange Unified Login authorization code for access token."
            )

        payload = resp.json()
        token = payload.get("access_token")
        if not token:
            raise MetaAPIError("Meta did not return a System User access token.", status_code=502)

        expires_in = payload.get("expires_in")
        return TokenResult(
            access_token=token,
            expires_in=int(expires_in) if expires_in is not None else None,
        )

    async def get_assigned_instagram_accounts(self, access_token: str) -> list[InstagramProfile]:
        """GET https://graph.facebook.com/{version}/me/assigned_instagram_accounts"""
        url = f"{self.settings.graph_api_versioned_url}/me/assigned_instagram_accounts"
        params = {"fields": "id,username,name,profile_picture_url"}
        headers = {"Authorization": f"Bearer {access_token}"}
        resp = await self._request("GET", url, params=params, headers=headers)
        if resp.status_code >= 400:
            _raise_for_meta_error(
                resp, "Failed to fetch assigned Instagram accounts from Meta Business Portfolio."
            )

        data = resp.json().get("data") or []
        profiles: list[InstagramProfile] = []
        for entry in data:
            ig_id = str(entry.get("id") or "").strip()
            if not ig_id:
                continue
            username = str(entry.get("username") or "").strip()
            if not username:
                # Fetch full IG profile node if username omitted in edge response
                fetched = await self.get_profile_by_id(access_token, ig_id)
                profiles.append(fetched)
                continue
            profiles.append(
                InstagramProfile(
                    instagram_user_id=ig_id,
                    app_scoped_id=None,
                    username=username,
                    name=entry.get("name"),
                    account_type="BUSINESS",
                    profile_picture_url=entry.get("profile_picture_url"),
                )
            )
        return profiles

    async def get_profile_by_id(self, access_token: str, ig_user_id: str) -> InstagramProfile:
        """GET https://graph.facebook.com/{version}/{ig-user-id}?fields=id,username,name,profile_picture_url"""
        url = f"{self.settings.graph_api_versioned_url}/{ig_user_id}"
        params = {"fields": "id,username,name,profile_picture_url"}
        headers = {"Authorization": f"Bearer {access_token}"}
        resp = await self._request("GET", url, params=params, headers=headers)
        if resp.status_code >= 400:
            _raise_for_meta_error(resp, "Failed to fetch Instagram account profile.")

        data = resp.json()
        resolved_id = str(data.get("id") or ig_user_id).strip()
        username = str(data.get("username") or "").strip()
        if not username:
            raise MetaAPIError("Instagram profile response did not include a username.", status_code=502)

        return InstagramProfile(
            instagram_user_id=resolved_id,
            app_scoped_id=None,
            username=username,
            name=data.get("name"),
            account_type=data.get("account_type") or "PROFESSIONAL",
            profile_picture_url=data.get("profile_picture_url"),
        )

    # -------------------------------------------------------------------------
    # Legacy Instagram API with Instagram Login (graph.instagram.com)
    # -------------------------------------------------------------------------

    async def exchange_code_for_short_lived_token(self, code: str) -> TokenResult:
        """POST https://api.instagram.com/oauth/access_token"""
        clean_code = code.split("#", 1)[0].strip()
        if not clean_code:
            raise MetaAPIError("Authorization code is empty.", status_code=400)

        data = {
            "client_id": self.settings.meta_app_id,
            "client_secret": self.settings.meta_app_secret,
            "grant_type": "authorization_code",
            "redirect_uri": self.settings.meta_redirect_uri,
            "code": clean_code,
        }
        resp = await self._request("POST", self.settings.meta_oauth_token_url, data=data)
        if resp.status_code >= 400:
            _raise_for_meta_error(resp, "Failed to exchange authorization code for access token.")

        payload = resp.json()
        entry = (
            payload["data"][0]
            if isinstance(payload.get("data"), list) and payload["data"]
            else payload
        )
        token = entry.get("access_token")
        if not token:
            raise MetaAPIError("Meta did not return an access token.", status_code=502)

        raw_perms = entry.get("permissions")
        perms_str = (
            ",".join(str(p) for p in raw_perms)
            if isinstance(raw_perms, list)
            else (str(raw_perms) if raw_perms else None)
        )
        user_id = str(entry["user_id"]) if entry.get("user_id") is not None else None
        return TokenResult(access_token=token, user_id=user_id, permissions=perms_str)

    async def exchange_for_long_lived_token(self, short_lived_token: str) -> TokenResult:
        """GET https://graph.instagram.com/access_token?grant_type=ig_exchange_token"""
        url = f"{self.settings.meta_graph_base_url.rstrip('/')}/access_token"
        params = {
            "grant_type": "ig_exchange_token",
            "client_secret": self.settings.meta_app_secret,
            "access_token": short_lived_token,
        }
        resp = await self._request("GET", url, params=params)
        if resp.status_code >= 400:
            _raise_for_meta_error(resp, "Failed to upgrade to a long-lived Instagram access token.")

        payload = resp.json()
        token = payload.get("access_token")
        if not token:
            raise MetaAPIError("Meta did not return a long-lived access token.", status_code=502)

        expires_in = payload.get("expires_in")
        return TokenResult(
            access_token=token,
            expires_in=int(expires_in) if expires_in is not None else None,
        )

    async def refresh_long_lived_token(self, long_lived_token: str) -> TokenResult:
        """Refresh long-lived token (ig_refresh_token for legacy, fb_exchange_token for Unified)."""
        if self.settings.is_unified_login:
            url = f"{self.settings.graph_api_versioned_url}/oauth/access_token"
            params = {
                "grant_type": "fb_exchange_token",
                "client_id": self.settings.meta_app_id,
                "client_secret": self.settings.meta_app_secret,
                "fb_exchange_token": long_lived_token,
            }
        else:
            url = f"{self.settings.meta_graph_base_url.rstrip('/')}/refresh_access_token"
            params = {
                "grant_type": "ig_refresh_token",
                "access_token": long_lived_token,
            }

        resp = await self._request("GET", url, params=params)
        if resp.status_code >= 400:
            _raise_for_meta_error(resp, "Failed to refresh Instagram access token.")

        payload = resp.json()
        token = payload.get("access_token")
        if not token:
            raise MetaAPIError("Meta did not return a refreshed access token.", status_code=502)

        expires_in = payload.get("expires_in")
        return TokenResult(
            access_token=token,
            expires_in=int(expires_in) if expires_in is not None else None,
        )

    async def get_profile(
        self, access_token: str, ig_user_id: Optional[str] = None
    ) -> InstagramProfile:
        """Fetch Instagram profile using active API host."""
        if self.settings.is_unified_login:
            if ig_user_id:
                return await self.get_profile_by_id(access_token, ig_user_id)
            accounts = await self.get_assigned_instagram_accounts(access_token)
            if not accounts:
                raise MetaAPIError(
                    "No Instagram account was assigned during login. "
                    "Please reconnect and select your Instagram professional account.",
                    status_code=400,
                )
            return accounts[0]

        url = f"{self.settings.graph_api_versioned_url}/me"
        params = {"fields": "id,user_id,username,name,account_type,profile_picture_url"}
        headers = {"Authorization": f"Bearer {access_token}"}
        resp = await self._request("GET", url, params=params, headers=headers)
        if resp.status_code >= 400:
            _raise_for_meta_error(resp, "Failed to fetch Instagram profile.")

        data = resp.json()
        resolved_ig_id = str(data.get("user_id") or data.get("id") or "").strip()
        if not resolved_ig_id:
            raise MetaAPIError("Instagram profile response did not include a user ID.", status_code=502)

        app_scoped_id = str(data["id"]) if data.get("id") is not None else None
        username = str(data.get("username") or "").strip()
        if not username:
            raise MetaAPIError("Instagram profile response did not include a username.", status_code=502)

        return InstagramProfile(
            instagram_user_id=resolved_ig_id,
            app_scoped_id=app_scoped_id,
            username=username,
            name=data.get("name"),
            account_type=data.get("account_type"),
            profile_picture_url=data.get("profile_picture_url"),
        )

    # -------------------------------------------------------------------------
    # Shared Graph Endpoints (work on both graph.facebook.com & graph.instagram.com)
    # -------------------------------------------------------------------------

    async def subscribe_webhooks(
        self,
        access_token: str,
        ig_user_id: str,
        fields: tuple[str, ...] = ("comments", "messages"),
    ) -> dict[str, Any]:
        """POST /{version}/{ig-user-id}/subscribed_apps?subscribed_fields=comments,messages"""
        url = f"{self.settings.graph_api_versioned_url}/{ig_user_id}/subscribed_apps"
        params = {"subscribed_fields": ",".join(fields)}
        headers = {"Authorization": f"Bearer {access_token}"}
        resp = await self._request("POST", url, params=params, headers=headers)
        if resp.status_code >= 400:
            _raise_for_meta_error(resp, "Failed to subscribe Instagram account to webhook events.")
        return resp.json()

    async def list_media(
        self,
        access_token: str,
        ig_user_id: str,
        *,
        limit: int = 24,
        after: Optional[str] = None,
        before: Optional[str] = None,
    ) -> dict[str, Any]:
        """GET /{version}/{ig-user-id}/media with pagination."""
        url = f"{self.settings.graph_api_versioned_url}/{ig_user_id}/media"
        params: dict[str, Any] = {
            "fields": (
                "id,caption,media_type,media_product_type,media_url,"
                "thumbnail_url,permalink,timestamp,like_count,comments_count"
            ),
            "limit": max(1, min(limit, 50)),
        }
        if after:
            params["after"] = after
        if before:
            params["before"] = before
        headers = {"Authorization": f"Bearer {access_token}"}
        resp = await self._request("GET", url, params=params, headers=headers)
        if resp.status_code >= 400:
            _raise_for_meta_error(resp, "Failed to fetch Instagram media from Meta API.")
        return resp.json()

    async def list_media_comments(
        self,
        access_token: str,
        media_id: str,
        *,
        limit: int = 50,
        after: Optional[str] = None,
    ) -> dict[str, Any]:
        """GET /{version}/{ig-media-id}/comments (compliant polling fallback)."""
        url = f"{self.settings.graph_api_versioned_url}/{media_id}/comments"
        params: dict[str, Any] = {
            "fields": "id,text,username,timestamp,from{id,username},hidden,parent_id",
            "limit": max(1, min(limit, 50)),
        }
        if after:
            params["after"] = after
        headers = {"Authorization": f"Bearer {access_token}"}
        resp = await self._request("GET", url, params=params, headers=headers)
        if resp.status_code >= 400:
            _raise_for_meta_error(resp, "Failed to fetch comments for Instagram Reel.")
        return resp.json()

    async def send_private_reply(
        self,
        access_token: str,
        ig_user_id: str,
        comment_id: str,
        message_text: str,
    ) -> dict[str, Any]:
        """POST /{version}/{ig-user-id}/messages using recipient.comment_id."""
        if len(message_text) > 1000:
            raise MetaAPIError("DM message exceeds Meta's 1,000-character limit.", status_code=400)

        url = f"{self.settings.graph_api_versioned_url}/{ig_user_id}/messages"
        payload = {
            "recipient": {"comment_id": comment_id},
            "message": {"text": message_text},
        }
        headers = {
            "Authorization": f"Bearer {access_token}",
            "Content-Type": "application/json",
        }
        resp = await self._request("POST", url, json=payload, headers=headers)
        if resp.status_code >= 400:
            _raise_for_meta_error(resp, "Meta API rejected the private DM reply.")
        return resp.json()
