"""Official Meta Instagram API with Instagram Login client.

Uses graph.instagram.com (Business Login for Instagram) with updated scopes:
- instagram_business_basic
- instagram_business_manage_comments
- instagram_business_manage_messages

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
        # Meta returns ISO timestamps like "2026-10-05T12:34:56+0000"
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
    """Build official Meta Business Login for Instagram authorization URL."""
    settings = get_settings()
    if not settings.meta_configured:
        raise MetaAPIError(
            "Meta Instagram OAuth is not configured. Set META_APP_ID, META_APP_SECRET, "
            "and META_REDIRECT_URI in the backend environment.",
            status_code=503,
        )
    params = {
        "enable_fb_login": "0",
        "force_authentication": "1",
        "client_id": settings.meta_app_id,
        "redirect_uri": settings.meta_redirect_uri,
        "response_type": "code",
        "scope": ",".join(settings.meta_oauth_scopes),
        "state": state,
    }
    return f"{settings.meta_oauth_authorize_url}?{urlencode(params)}"


class MetaInstagramClient:
    """Async client wrapping official Instagram API with Instagram Login endpoints."""

    def __init__(self, http_client: Optional[httpx.AsyncClient] = None) -> None:
        self.settings = get_settings()
        self._external_client = http_client

    def _client(self) -> httpx.AsyncClient:
        if self._external_client is not None:
            return self._external_client
        return httpx.AsyncClient(timeout=self.settings.meta_http_timeout_seconds)

    async def exchange_code_for_short_lived_token(self, code: str) -> TokenResult:
        """POST https://api.instagram.com/oauth/access_token"""
        # Meta appends '#_' to authorization codes in redirect URLs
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

        async def _call(client: httpx.AsyncClient) -> httpx.Response:
            return await client.post(self.settings.meta_oauth_token_url, data=data)

        if self._external_client is not None:
            resp = await _call(self._external_client)
        else:
            async with self._client() as client:
                resp = await _call(client)

        if resp.status_code >= 400:
            _raise_for_meta_error(resp, "Failed to exchange authorization code for access token.")

        payload = resp.json()
        # Handle both {"data": [{...}]} (new Business Login format) and flat {...}
        entry = payload["data"][0] if isinstance(payload.get("data"), list) and payload["data"] else payload
        token = entry.get("access_token")
        if not token:
            raise MetaAPIError("Meta did not return an access token.", status_code=502)

        raw_perms = entry.get("permissions")
        if isinstance(raw_perms, list):
            perms_str = ",".join(str(p) for p in raw_perms)
        else:
            perms_str = str(raw_perms) if raw_perms else None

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

        async def _call(client: httpx.AsyncClient) -> httpx.Response:
            return await client.get(url, params=params)

        if self._external_client is not None:
            resp = await _call(self._external_client)
        else:
            async with self._client() as client:
                resp = await _call(client)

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
        """GET https://graph.instagram.com/refresh_access_token?grant_type=ig_refresh_token"""
        url = f"{self.settings.meta_graph_base_url.rstrip('/')}/refresh_access_token"
        params = {
            "grant_type": "ig_refresh_token",
            "access_token": long_lived_token,
        }

        async def _call(client: httpx.AsyncClient) -> httpx.Response:
            return await client.get(url, params=params)

        if self._external_client is not None:
            resp = await _call(self._external_client)
        else:
            async with self._client() as client:
                resp = await _call(client)

        if resp.status_code >= 400:
            _raise_for_meta_error(resp, "Failed to refresh long-lived Instagram access token.")

        payload = resp.json()
        token = payload.get("access_token")
        if not token:
            raise MetaAPIError("Meta did not return a refreshed access token.", status_code=502)

        expires_in = payload.get("expires_in")
        return TokenResult(
            access_token=token,
            expires_in=int(expires_in) if expires_in is not None else None,
        )

    async def get_profile(self, access_token: str) -> InstagramProfile:
        """GET /{version}/me?fields=id,user_id,username,name,account_type,profile_picture_url"""
        url = f"{self.settings.graph_api_versioned_url}/me"
        params = {"fields": "id,user_id,username,name,account_type,profile_picture_url"}
        headers = {"Authorization": f"Bearer {access_token}"}

        async def _call(client: httpx.AsyncClient) -> httpx.Response:
            return await client.get(url, params=params, headers=headers)

        if self._external_client is not None:
            resp = await _call(self._external_client)
        else:
            async with self._client() as client:
                resp = await _call(client)

        if resp.status_code >= 400:
            _raise_for_meta_error(resp, "Failed to fetch Instagram profile.")

        data = resp.json()
        ig_user_id = str(data.get("user_id") or data.get("id") or "").strip()
        if not ig_user_id:
            raise MetaAPIError("Instagram profile response did not include a user ID.", status_code=502)

        app_scoped_id = str(data["id"]) if data.get("id") is not None else None
        username = str(data.get("username") or "").strip()
        if not username:
            raise MetaAPIError("Instagram profile response did not include a username.", status_code=502)

        return InstagramProfile(
            instagram_user_id=ig_user_id,
            app_scoped_id=app_scoped_id,
            username=username,
            name=data.get("name"),
            account_type=data.get("account_type"),
            profile_picture_url=data.get("profile_picture_url"),
        )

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

        async def _call(client: httpx.AsyncClient) -> httpx.Response:
            return await client.post(url, params=params, headers=headers)

        if self._external_client is not None:
            resp = await _call(self._external_client)
        else:
            async with self._client() as client:
                resp = await _call(client)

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

        async def _call(client: httpx.AsyncClient) -> httpx.Response:
            return await client.get(url, params=params, headers=headers)

        if self._external_client is not None:
            resp = await _call(self._external_client)
        else:
            async with self._client() as client:
                resp = await _call(client)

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

        async def _call(client: httpx.AsyncClient) -> httpx.Response:
            return await client.get(url, params=params, headers=headers)

        if self._external_client is not None:
            resp = await _call(self._external_client)
        else:
            async with self._client() as client:
                resp = await _call(client)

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
        """POST /{version}/{ig-user-id}/messages using recipient.comment_id (Official Private Replies API).

        Meta policy limits:
        - One private reply per comment_id.
        - Must be sent within 7 days of comment creation (Live only during broadcast).
        - Text max length: 1000 characters.
        """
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

        async def _call(client: httpx.AsyncClient) -> httpx.Response:
            return await client.post(url, json=payload, headers=headers)

        if self._external_client is not None:
            resp = await _call(self._external_client)
        else:
            async with self._client() as client:
                resp = await _call(client)

        if resp.status_code >= 400:
            _raise_for_meta_error(resp, "Meta API rejected the private DM reply.")

        return resp.json()
