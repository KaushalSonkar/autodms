"""Official Meta Instagram Webhook receiver with X-Hub-Signature-256 verification."""

import json
import logging

from fastapi import APIRouter, BackgroundTasks, HTTPException, Query, Request, status
from fastapi.responses import JSONResponse, PlainTextResponse

from app.core.config import get_settings
from app.core.database import SessionLocal
from app.core.security import constant_time_equals, verify_meta_webhook_signature
from app.services.automation_engine import process_webhook_comment_event
from app.services.meta_instagram import MetaInstagramClient

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/api/webhooks", tags=["Webhooks"])


@router.get("/instagram")
def verify_instagram_webhook(
    hub_mode: str = Query(default="", alias="hub.mode"),
    hub_verify_token: str = Query(default="", alias="hub.verify_token"),
    hub_challenge: str = Query(default="", alias="hub.challenge"),
):
    """Meta webhook subscription verification handshake."""
    settings = get_settings()
    if not settings.meta_webhook_verify_token:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Webhook verify token is not configured.",
        )

    if hub_mode == "subscribe" and constant_time_equals(
        hub_verify_token, settings.meta_webhook_verify_token
    ):
        return PlainTextResponse(content=hub_challenge, status_code=200)

    raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Webhook verification failed.")


async def _handle_webhook_events(events: list[tuple[str, dict]]) -> None:
    db = SessionLocal()
    meta_client = MetaInstagramClient()
    try:
        for entry_ig_id, comment_value in events:
            try:
                await process_webhook_comment_event(db, entry_ig_id, comment_value, meta_client)
            except Exception:
                logger.exception(
                    "Error processing Instagram webhook comment for entry_id=%s", entry_ig_id
                )
    finally:
        db.close()


@router.post("/instagram")
async def receive_instagram_webhook(
    request: Request,
    background_tasks: BackgroundTasks,
):
    """Verify HMAC-SHA256 signature and enqueue Instagram comment webhook events."""
    settings = get_settings()
    if not settings.meta_app_secret:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="META_APP_SECRET is not configured; refusing unverified webhook.",
        )

    raw_body = await request.body()
    signature = request.headers.get("x-hub-signature-256")
    if not verify_meta_webhook_signature(raw_body, signature, settings.meta_app_secret):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid webhook signature.",
        )

    try:
        payload = json.loads(raw_body.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError):
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Invalid JSON payload.")

    if payload.get("object") != "instagram":
        return JSONResponse({"status": "ignored"}, status_code=200)

    comment_events: list[tuple[str, dict]] = []
    for entry in payload.get("entry") or []:
        if not isinstance(entry, dict):
            continue
        entry_ig_id = str(entry.get("id") or "").strip()
        if not entry_ig_id:
            continue
        for change in entry.get("changes") or []:
            if not isinstance(change, dict):
                continue
            if change.get("field") == "comments" and isinstance(change.get("value"), dict):
                comment_events.append((entry_ig_id, change["value"]))

    if comment_events:
        # Acknowledge Meta promptly with 200 OK to prevent duplicate retries
        background_tasks.add_task(_handle_webhook_events, comment_events)

    return JSONResponse({"status": "received", "queued_events": len(comment_events)}, status_code=200)
