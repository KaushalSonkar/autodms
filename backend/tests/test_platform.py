"""Comprehensive backend test suite for ReplyFlow SaaS platform (MongoDB Atlas via PyMongo)."""

import hashlib
import hmac
import json
from datetime import datetime, timedelta, timezone

import httpx
import pytest
import respx
from fastapi.testclient import TestClient

from app.core.config import get_settings
from app.core.security import encrypt_secret, hash_token, utc_now
from app.models.entities import new_id
from app.services.automation_engine import (
    IncomingComment,
    poll_automation_comments,
    process_comment_for_automation,
)
from app.services.keyword_matcher import match_keyword
from app.services.meta_instagram import MetaInstagramClient


def _register_and_headers(
    client: TestClient, email: str, password: str = "StrongPass!123"
) -> tuple[dict, dict]:
    resp = client.post(
        "/api/auth/register",
        json={"email": email, "password": password, "full_name": "Test User"},
    )
    assert resp.status_code == 201, resp.text
    data = resp.json()
    return data["user"], {"X-CSRF-Token": data["csrf_token"]}


def _seed_ig_account(
    db,
    user_id: str,
    ig_id: str = "17841400111",
    username: str = "creator_demo",
    raw_token: str = "IGQ_SECRET_TOKEN_123",
) -> dict:
    now = utc_now()
    doc = {
        "_id": new_id(),
        "user_id": user_id,
        "instagram_user_id": ig_id,
        "app_scoped_id": "999000111",
        "username": username,
        "name": username,
        "account_type": "MEDIA_CREATOR",
        "profile_picture_url": None,
        "encrypted_access_token": encrypt_secret(raw_token),
        "token_expires_at": now + timedelta(days=55),
        "token_refreshed_at": now,
        "granted_scopes": "instagram_business_basic,instagram_business_manage_comments,instagram_business_manage_messages",
        "webhook_subscribed": True,
        "webhook_subscribed_at": now,
        "webhook_last_error": None,
        "connected_at": now,
        "updated_at": now,
    }
    db.instagram_accounts.insert_one(doc)
    return doc


def _sign_webhook(raw_body: bytes, secret: str) -> str:
    digest = hmac.new(secret.encode("utf-8"), raw_body, hashlib.sha256).hexdigest()
    return f"sha256={digest}"


def test_keyword_matching_modes():
    assert match_keyword("Send me the NOTES please!", ["NOTES", "PDF"], "contains", False) == "NOTES"
    assert match_keyword("pdf?", ["PDF"], "contains", False) == "PDF"
    assert match_keyword("pdfformat guide", ["PDF"], "contains", False) is None
    assert match_keyword("NOTES", ["NOTES"], "exact", True) == "NOTES"
    assert match_keyword("notes", ["NOTES"], "exact", True) is None
    assert match_keyword("  notes  ", ["NOTES"], "exact", False) == "NOTES"
    assert match_keyword("notes please", ["NOTES"], "exact", False) is None
    assert match_keyword("Want the COURSE 🔥", ["COURSE"], "contains", False) == "COURSE"


def test_auth_lifecycle_and_csrf_protection(client: TestClient, db_session):
    user, headers = _register_and_headers(client, "alice@example.com")
    assert user["email"] == "alice@example.com"

    dup = client.post(
        "/api/auth/register",
        json={"email": "ALICE@example.com", "password": "AnotherPassword1!", "full_name": "Alice"},
    )
    assert dup.status_code == 409

    me = client.get("/api/auth/me")
    assert me.status_code == 200
    assert me.json()["user"]["email"] == "alice@example.com"

    assert client.post("/api/auth/logout").status_code == 403
    assert client.post("/api/auth/logout", headers=headers).status_code == 200
    assert client.get("/api/auth/me").status_code == 401

    assert (
        client.post(
            "/api/auth/login", json={"email": "alice@example.com", "password": "wrong"}
        ).status_code
        == 401
    )
    assert (
        client.post(
            "/api/auth/login", json={"email": "alice@example.com", "password": "StrongPass!123"}
        ).status_code
        == 200
    )

    r1 = client.post("/api/auth/forgot-password", json={"email": "nobody@example.com"})
    r2 = client.post("/api/auth/forgot-password", json={"email": "alice@example.com"})
    assert r1.status_code == 200 and r2.status_code == 200
    assert r1.json()["message"] == r2.json()["message"]

    raw_token = "raw-reset-token-for-testing-1234567890"
    db_session.password_reset_tokens.insert_one(
        {
            "_id": new_id(),
            "user_id": user["id"],
            "token_hash": hash_token(raw_token),
            "expires_at": utc_now() + timedelta(minutes=15),
            "used_at": None,
            "created_at": utc_now(),
        }
    )

    assert (
        client.post(
            "/api/auth/reset-password",
            json={"token": raw_token, "new_password": "NewStrongPassword!9"},
        ).status_code
        == 200
    )
    assert (
        client.post(
            "/api/auth/reset-password",
            json={"token": raw_token, "new_password": "YetAnotherPassword!9"},
        ).status_code
        == 400
    )
    assert client.get("/api/auth/me").status_code == 401
    assert (
        client.post(
            "/api/auth/login",
            json={"email": "alice@example.com", "password": "NewStrongPassword!9"},
        ).status_code
        == 200
    )


def test_oauth_connect_and_callback_flow(client: TestClient, db_session):
    _user, headers = _register_and_headers(client, "oauth@example.com")

    conn_resp = client.get("/api/instagram/connect-url", headers=headers)
    assert conn_resp.status_code == 200
    auth_url = conn_resp.json()["authorization_url"]
    assert "instagram.com/oauth/authorize" in auth_url
    assert "instagram_business_basic" in auth_url
    assert "instagram_business_manage_comments" in auth_url
    assert "instagram_business_manage_messages" in auth_url

    state = httpx.URL(auth_url).params["state"]
    assert state

    with respx.mock:
        respx.post("https://api.instagram.com/oauth/access_token").mock(
            return_value=httpx.Response(
                200,
                json={
                    "data": [
                        {
                            "access_token": "SHORT_LIVED_TOK",
                            "user_id": "999888777",
                            "permissions": "instagram_business_basic,instagram_business_manage_comments,instagram_business_manage_messages",
                        }
                    ]
                },
            )
        )
        respx.get("https://graph.instagram.com/access_token").mock(
            return_value=httpx.Response(
                200, json={"access_token": "LONG_LIVED_SECRET_TOK", "expires_in": 5184000}
            )
        )
        respx.get("https://graph.instagram.com/v25.0/me").mock(
            return_value=httpx.Response(
                200,
                json={
                    "id": "999888777",
                    "user_id": "17841499999",
                    "username": "real_creator",
                    "name": "Real Creator",
                    "account_type": "MEDIA_CREATOR",
                    "profile_picture_url": "https://cdn.example.com/pfp.jpg",
                },
            )
        )
        respx.post("https://graph.instagram.com/v25.0/17841499999/subscribed_apps").mock(
            return_value=httpx.Response(200, json={"success": True})
        )

        cb_resp = client.get(f"/api/instagram/callback?code=AUTH_CODE_123%23_&state={state}")
        assert cb_resp.status_code == 302
        assert "connected=1" in cb_resp.headers["location"]
        assert "real_creator" in cb_resp.headers["location"]

    replay = client.get(f"/api/instagram/callback?code=ANOTHER&state={state}")
    assert replay.status_code == 302
    assert "error=" in replay.headers["location"]

    doc = db_session.instagram_accounts.find_one({"instagram_user_id": "17841499999"})
    assert doc is not None
    assert doc["encrypted_access_token"] != "LONG_LIVED_SECRET_TOK"

    acc_list = client.get("/api/instagram/accounts")
    assert acc_list.status_code == 200
    assert "LONG_LIVED_SECRET_TOK" not in acc_list.text
    assert "encrypted_access_token" not in acc_list.text
    assert acc_list.json()[0]["username"] == "real_creator"
    assert acc_list.json()[0]["webhook_subscribed"] is True


def test_unified_login_oauth_flow(client: TestClient, db_session, monkeypatch):
    monkeypatch.setenv("META_CONFIG_ID", "111222333444555")
    get_settings.cache_clear()
    try:
        _user, headers = _register_and_headers(client, "unified@example.com")

        conn_resp = client.get("/api/instagram/connect-url", headers=headers)
        assert conn_resp.status_code == 200
        auth_url = conn_resp.json()["authorization_url"]
        assert "facebook.com/v25.0/dialog/oauth" in auth_url
        assert "config_id=111222333444555" in auth_url

        status_resp = client.get("/api/system/status")
        assert status_resp.json()["meta_auth_mode"] == "unified_login"

        state = httpx.URL(auth_url).params["state"]
        with respx.mock:
            respx.get("https://graph.facebook.com/v25.0/oauth/access_token").mock(
                return_value=httpx.Response(200, json={"access_token": "SUAT_SECRET_TOKEN"})
            )
            respx.get("https://graph.facebook.com/v25.0/me/assigned_instagram_accounts").mock(
                return_value=httpx.Response(
                    200,
                    json={
                        "data": [
                            {
                                "id": "17841488888",
                                "username": "unified_creator",
                                "name": "Unified Creator",
                                "profile_picture_url": "https://cdn.example.com/u.jpg",
                            }
                        ]
                    },
                )
            )
            respx.post("https://graph.facebook.com/v25.0/17841488888/subscribed_apps").mock(
                return_value=httpx.Response(200, json={"success": True})
            )

            cb_resp = client.get(f"/api/instagram/callback?code=FB_CODE_123&state={state}")
            assert cb_resp.status_code == 302
            assert "connected=1" in cb_resp.headers["location"]
            assert "unified_creator" in cb_resp.headers["location"]

        doc = db_session.instagram_accounts.find_one({"instagram_user_id": "17841488888"})
        assert doc is not None
        assert doc["encrypted_access_token"] != "SUAT_SECRET_TOKEN"
        assert doc["granted_scopes"] == "unified_login:111222333444555"
        assert doc["token_expires_at"] is None
        assert doc["webhook_subscribed"] is True
    finally:
        monkeypatch.delenv("META_CONFIG_ID", raising=False)
        get_settings.cache_clear()


def test_reels_fetching_and_multi_tenant_isolation(client: TestClient, db_session):
    user_a, headers_a = _register_and_headers(client, "usera@example.com")
    acc_a = _seed_ig_account(db_session, user_a["id"], ig_id="17841400001", username="acct_a")

    with respx.mock:
        respx.get("https://graph.instagram.com/v25.0/17841400001/media").mock(
            return_value=httpx.Response(
                200,
                json={
                    "data": [
                        {
                            "id": "reel_101",
                            "caption": "Comment NOTES for the Python cheat sheet",
                            "media_type": "VIDEO",
                            "media_product_type": "REELS",
                            "thumbnail_url": "https://cdn.example.com/reel101.jpg",
                            "timestamp": "2026-12-28T10:00:00+0000",
                        },
                        {
                            "id": "img_202",
                            "caption": "Regular photo post",
                            "media_type": "IMAGE",
                            "media_product_type": "FEED",
                            "media_url": "https://cdn.example.com/img202.jpg",
                            "timestamp": "2026-12-27T10:00:00+0000",
                        },
                    ],
                    "paging": {
                        "cursors": {"after": "CURSOR_NEXT"},
                        "next": "https://graph.instagram.com/next",
                    },
                },
            )
        )
        reels_resp = client.get(f"/api/instagram/accounts/{acc_a['_id']}/reels")
        assert reels_resp.status_code == 200
        reels = reels_resp.json()
        assert len(reels["items"]) == 1
        assert reels["items"][0]["id"] == "reel_101"
        assert reels["has_next"] is True

    create_resp = client.post(
        "/api/automations",
        headers=headers_a,
        json={
            "instagram_account_id": acc_a["_id"],
            "reel_id": "reel_101",
            "automation_name": "Python Notes Funnel",
            "keywords": ["NOTES", "PDF"],
            "match_mode": "contains",
            "case_sensitive": False,
            "dm_message": "Hey! Here is your PDF: https://example.com/notes",
            "status": "active",
        },
    )
    assert create_resp.status_code == 201
    auto_id = create_resp.json()["id"]

    assert (
        client.post(f"/api/automations/{auto_id}/pause", headers=headers_a).json()["status"]
        == "paused"
    )
    assert (
        client.post(f"/api/automations/{auto_id}/resume", headers=headers_a).json()["status"]
        == "active"
    )
    assert len(client.get("/api/automations?search=acct_a").json()) == 1
    assert client.get("/api/dashboard/stats").json()["active_automations"] == 1

    # Switch to User B: strict tenant isolation
    client.post("/api/auth/logout", headers=headers_a)
    _user_b, headers_b = _register_and_headers(client, "userb@example.com")
    assert client.get("/api/instagram/accounts").json() == []
    assert client.get(f"/api/instagram/accounts/{acc_a['_id']}/reels").status_code == 404
    assert client.get("/api/automations").json() == []
    assert client.get(f"/api/automations/{auto_id}").status_code == 404
    assert client.delete(f"/api/automations/{auto_id}", headers=headers_b).status_code == 404
    assert client.get("/api/dashboard/stats").json()["total_automations"] == 0


def test_webhook_verify_and_signature_validation(client: TestClient):
    settings = get_settings()

    ok_verify = client.get(
        "/api/webhooks/instagram",
        params={
            "hub.mode": "subscribe",
            "hub.verify_token": settings.meta_webhook_verify_token,
            "hub.challenge": "CHALLENGE_987",
        },
    )
    assert ok_verify.status_code == 200 and ok_verify.text == "CHALLENGE_987"

    assert (
        client.get(
            "/api/webhooks/instagram",
            params={
                "hub.mode": "subscribe",
                "hub.verify_token": "wrong_token",
                "hub.challenge": "CHALLENGE_987",
            },
        ).status_code
        == 403
    )

    payload = json.dumps({"object": "instagram", "entry": []}).encode("utf-8")
    assert client.post("/api/webhooks/instagram", content=payload).status_code == 401
    assert (
        client.post(
            "/api/webhooks/instagram",
            content=payload,
            headers={"X-Hub-Signature-256": "sha256=deadbeef"},
        ).status_code
        == 401
    )

    valid_sig = _sign_webhook(payload, settings.meta_app_secret)
    assert (
        client.post(
            "/api/webhooks/instagram",
            content=payload,
            headers={"X-Hub-Signature-256": valid_sig, "Content-Type": "application/json"},
        ).status_code
        == 200
    )


@pytest.mark.asyncio
async def test_private_reply_deduplication_and_window_rules(client: TestClient, db_session):
    user, _headers = _register_and_headers(client, "engine@example.com")
    acc = _seed_ig_account(db_session, user["id"], ig_id="17841455555", username="dm_host")

    now = utc_now()
    auto = {
        "_id": new_id(),
        "user_id": user["id"],
        "instagram_account_id": acc["_id"],
        "reel_id": "reel_777",
        "automation_name": "Course Link",
        "keywords": ["COURSE", "LINK"],
        "match_mode": "contains",
        "case_sensitive": False,
        "dm_message": "Here is the course link: https://example.com/course",
        "status": "active",
        "created_at": now,
        "updated_at": now,
    }
    db_session.automations.insert_one(auto)

    with respx.mock:
        msg_route = respx.post("https://graph.instagram.com/v25.0/17841455555/messages").mock(
            return_value=httpx.Response(200, json={"recipient_id": "222", "message_id": "m_abc123"})
        )
        async with httpx.AsyncClient() as http_client:
            meta = MetaInstagramClient(http_client=http_client)

            c1 = IncomingComment(
                comment_id="c_001",
                reel_id="reel_777",
                text="Send me the COURSE please!",
                commenter_ig_id="888001",
                commenter_username="learner_one",
                comment_timestamp=now - timedelta(hours=2),
                source="webhook",
            )
            r1 = await process_comment_for_automation(db_session, auto, acc, c1, meta)
            assert r1.status == "success"
            assert msg_route.call_count == 1
            sent_body = json.loads(msg_route.calls[0].request.content.decode("utf-8"))
            assert sent_body["recipient"] == {"comment_id": "c_001"}

            r_dup = await process_comment_for_automation(db_session, auto, acc, c1, meta)
            assert r_dup.status == "duplicate"
            assert msg_route.call_count == 1

            c_own = IncomingComment(
                comment_id="c_002",
                reel_id="reel_777",
                text="Comment COURSE below!",
                commenter_ig_id="17841455555",
                commenter_username="dm_host",
                comment_timestamp=now,
                source="webhook",
            )
            assert (await process_comment_for_automation(db_session, auto, acc, c_own, meta)).status == "skipped"
            assert msg_route.call_count == 1

            c_old = IncomingComment(
                comment_id="c_003",
                reel_id="reel_777",
                text="LINK please",
                commenter_ig_id="888003",
                commenter_username="late_user",
                comment_timestamp=now - timedelta(days=9),
                source="polling",
            )
            assert (await process_comment_for_automation(db_session, auto, acc, c_old, meta)).status == "skipped"
            assert msg_route.call_count == 1

    logs_resp = client.get("/api/logs")
    assert logs_resp.status_code == 200
    assert logs_resp.json()["total"] == 2
    by_comment = {l["comment_id"]: l for l in logs_resp.json()["items"]}
    assert by_comment["c_001"]["reply_status"] == "success"
    assert by_comment["c_001"]["meta_message_id"] == "m_abc123"
    assert by_comment["c_003"]["reply_status"] == "skipped"
    assert by_comment["c_003"]["error_code"] == "PRIVATE_REPLY_WINDOW_EXPIRED"

    # Disconnecting IG account cascades automations & logs
    del_resp = client.delete(f"/api/instagram/accounts/{acc['_id']}", headers=_register_csrf(client))
    assert del_resp.status_code == 200
    assert db_session.automations.count_documents({}) == 0
    assert db_session.processed_comments.count_documents({}) == 0


def _register_csrf(client: TestClient) -> dict:
    return {"X-CSRF-Token": client.get("/api/auth/me").json()["csrf_token"]}


@pytest.mark.asyncio
async def test_polling_fallback_handles_api_error_cleanly(client: TestClient, db_session):
    user, _headers = _register_and_headers(client, "poll@example.com")
    acc = _seed_ig_account(db_session, user["id"], ig_id="17841466666", username="poll_host")
    now = utc_now()
    auto = {
        "_id": new_id(),
        "user_id": user["id"],
        "instagram_account_id": acc["_id"],
        "reel_id": "reel_888",
        "automation_name": "PDF Drop",
        "keywords": ["PDF"],
        "match_mode": "contains",
        "case_sensitive": False,
        "dm_message": "Here is your PDF!",
        "status": "active",
        "created_at": now,
        "updated_at": now,
    }
    db_session.automations.insert_one(auto)

    recent_iso = (datetime.now(timezone.utc) - timedelta(minutes=10)).strftime("%Y-%m-%dT%H:%M:%S+0000")
    with respx.mock:
        respx.get("https://graph.instagram.com/v25.0/reel_888/comments").mock(
            return_value=httpx.Response(
                200,
                json={
                    "data": [
                        {
                            "id": "c_poll_1",
                            "text": "pdf please!",
                            "username": "fan_1",
                            "timestamp": recent_iso,
                            "from": {"id": "777111", "username": "fan_1"},
                        },
                        {
                            "id": "c_poll_2",
                            "text": "Nice video!",
                            "username": "fan_2",
                            "timestamp": recent_iso,
                            "from": {"id": "777222", "username": "fan_2"},
                        },
                    ]
                },
            )
        )
        respx.post("https://graph.instagram.com/v25.0/17841466666/messages").mock(
            return_value=httpx.Response(
                403,
                json={
                    "error": {
                        "message": "Requires instagram_business_manage_messages permission",
                        "type": "OAuthException",
                        "code": 10,
                    }
                },
            )
        )
        async with httpx.AsyncClient() as http_client:
            summary = await poll_automation_comments(
                db_session, auto, MetaInstagramClient(http_client=http_client)
            )

    assert summary["comments_fetched"] == 2
    assert summary["comments_matched"] == 1
    assert summary["replies_failed"] == 1
    log = db_session.processed_comments.find_one({"comment_id": "c_poll_1"})
    assert log["reply_status"] == "failed"
    assert log["error_code"] == "10"
    assert "instagram_business_manage_messages" in log["error_message"]
