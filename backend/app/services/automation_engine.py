"""Core Comment-to-DM processing engine shared by Webhooks and compliant polling fallback (MongoDB)."""

import logging
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Any, Optional

from pymongo.database import Database
from pymongo.errors import DuplicateKeyError

from app.core.security import decrypt_secret, ensure_utc, utc_now
from app.models.entities import new_id
from app.services.keyword_matcher import match_keyword
from app.services.meta_instagram import MetaAPIError, MetaInstagramClient, parse_meta_timestamp

logger = logging.getLogger(__name__)

# Meta Instagram Private Replies API window: 7 days from comment creation
PRIVATE_REPLY_MAX_AGE = timedelta(days=7)


@dataclass
class IncomingComment:
    comment_id: str
    reel_id: str
    text: str
    commenter_ig_id: Optional[str] = None
    commenter_username: Optional[str] = None
    comment_timestamp: Optional[datetime] = None
    source: str = "webhook"  # "webhook" | "polling"
    is_hidden: bool = False


@dataclass
class ProcessResult:
    status: str  # "success" | "failed" | "skipped" | "duplicate" | "no_match"
    processed_comment_id: Optional[str] = None
    error: Optional[str] = None
    rate_limited: bool = False


async def process_comment_for_automation(
    db: Database,
    automation: dict[str, Any],
    account: dict[str, Any],
    comment: IncomingComment,
    meta_client: MetaInstagramClient,
) -> ProcessResult:
    """Evaluate one comment against one active automation and send at most one private reply."""
    if automation.get("status") != "active":
        return ProcessResult(status="skipped", error="Automation is not active.")

    own_ids = {account.get("instagram_user_id"), account.get("app_scoped_id")}
    own_username = account.get("username") or ""
    if (
        (comment.commenter_ig_id and comment.commenter_ig_id in own_ids)
        or (
            comment.commenter_username
            and own_username
            and comment.commenter_username.casefold() == own_username.casefold()
        )
    ):
        return ProcessResult(status="skipped", error="Own comment ignored.")

    if comment.is_hidden:
        return ProcessResult(status="skipped", error="Hidden comment ignored.")

    existing = db.processed_comments.find_one(
        {"automation_id": automation["_id"], "comment_id": comment.comment_id},
        {"_id": 1},
    )
    if existing:
        return ProcessResult(status="duplicate", processed_comment_id=str(existing["_id"]))

    matched_kw = match_keyword(
        comment.text,
        automation.get("keywords") or [],
        match_mode=automation.get("match_mode", "contains"),
        case_sensitive=bool(automation.get("case_sensitive", False)),
    )
    if not matched_kw:
        return ProcessResult(status="no_match")

    comment_ts = ensure_utc(comment.comment_timestamp)
    now = utc_now()

    # Enforce Meta's 7-day Private Reply window before making API call
    if comment_ts and (now - comment_ts) > PRIVATE_REPLY_MAX_AGE:
        doc_id = new_id()
        err_msg = "Skipped: comment is older than Meta's 7-day Private Reply window."
        try:
            db.processed_comments.insert_one(
                {
                    "_id": doc_id,
                    "automation_id": automation["_id"],
                    "user_id": automation["user_id"],
                    "instagram_account_id": account["_id"],
                    "reel_id": comment.reel_id,
                    "comment_id": comment.comment_id,
                    "commenter_ig_id": comment.commenter_ig_id,
                    "commenter_username": comment.commenter_username,
                    "comment_text": comment.text[:2000],
                    "comment_timestamp": comment_ts,
                    "matched_keyword": matched_kw,
                    "detection_source": comment.source,
                    "reply_status": "skipped",
                    "meta_message_id": None,
                    "error_code": "PRIVATE_REPLY_WINDOW_EXPIRED",
                    "error_message": err_msg,
                    "attempt_count": 0,
                    "processed_at": now,
                }
            )
            return ProcessResult(status="skipped", processed_comment_id=doc_id, error=err_msg)
        except DuplicateKeyError:
            return ProcessResult(status="duplicate")

    # Enforce Meta's one-private-reply-per-comment limit across automations on same account
    already_replied = db.processed_comments.find_one(
        {
            "instagram_account_id": account["_id"],
            "comment_id": comment.comment_id,
            "reply_status": {"$in": ["success", "pending"]},
        },
        {"_id": 1},
    )
    if already_replied:
        doc_id = new_id()
        err_msg = "Skipped: a private reply was already sent for this comment by another automation."
        try:
            db.processed_comments.insert_one(
                {
                    "_id": doc_id,
                    "automation_id": automation["_id"],
                    "user_id": automation["user_id"],
                    "instagram_account_id": account["_id"],
                    "reel_id": comment.reel_id,
                    "comment_id": comment.comment_id,
                    "commenter_ig_id": comment.commenter_ig_id,
                    "commenter_username": comment.commenter_username,
                    "comment_text": comment.text[:2000],
                    "comment_timestamp": comment_ts,
                    "matched_keyword": matched_kw,
                    "detection_source": comment.source,
                    "reply_status": "skipped",
                    "meta_message_id": None,
                    "error_code": "ALREADY_REPLIED_TO_COMMENT",
                    "error_message": err_msg,
                    "attempt_count": 0,
                    "processed_at": now,
                }
            )
            return ProcessResult(status="skipped", processed_comment_id=doc_id, error=err_msg)
        except DuplicateKeyError:
            return ProcessResult(status="duplicate")

    # Atomically claim comment row as 'pending' before sending DM (prevents race duplicates)
    doc_id = new_id()
    try:
        db.processed_comments.insert_one(
            {
                "_id": doc_id,
                "automation_id": automation["_id"],
                "user_id": automation["user_id"],
                "instagram_account_id": account["_id"],
                "reel_id": comment.reel_id,
                "comment_id": comment.comment_id,
                "commenter_ig_id": comment.commenter_ig_id,
                "commenter_username": comment.commenter_username,
                "comment_text": comment.text[:2000],
                "comment_timestamp": comment_ts,
                "matched_keyword": matched_kw,
                "detection_source": comment.source,
                "reply_status": "pending",
                "meta_message_id": None,
                "error_code": None,
                "error_message": None,
                "attempt_count": 1,
                "processed_at": now,
            }
        )
    except DuplicateKeyError:
        return ProcessResult(status="duplicate")

    try:
        access_token = decrypt_secret(account["encrypted_access_token"])
    except ValueError as exc:
        db.processed_comments.update_one(
            {"_id": doc_id},
            {
                "$set": {
                    "reply_status": "failed",
                    "error_code": "TOKEN_DECRYPT_FAILED",
                    "error_message": str(exc),
                    "processed_at": utc_now(),
                }
            },
        )
        return ProcessResult(status="failed", processed_comment_id=doc_id, error=str(exc))

    try:
        resp = await meta_client.send_private_reply(
            access_token=access_token,
            ig_user_id=account["instagram_user_id"],
            comment_id=comment.comment_id,
            message_text=automation["dm_message"],
        )
        meta_message_id = resp.get("message_id") or resp.get("id")
        db.processed_comments.update_one(
            {"_id": doc_id},
            {
                "$set": {
                    "reply_status": "success",
                    "meta_message_id": str(meta_message_id) if meta_message_id else None,
                    "error_code": None,
                    "error_message": None,
                    "processed_at": utc_now(),
                }
            },
        )
        return ProcessResult(status="success", processed_comment_id=doc_id)
    except MetaAPIError as exc:
        final_status = "skipped" if exc.is_private_reply_window_or_duplicate else "failed"
        err_code = exc.error_code or f"HTTP_{exc.status_code}"
        err_msg = exc.message[:1000]
        db.processed_comments.update_one(
            {"_id": doc_id},
            {
                "$set": {
                    "reply_status": final_status,
                    "error_code": err_code,
                    "error_message": err_msg,
                    "processed_at": utc_now(),
                }
            },
        )
        logger.warning(
            "Private reply failed for automation=%s comment=%s code=%s",
            automation["_id"],
            comment.comment_id,
            err_code,
        )
        return ProcessResult(
            status=final_status,
            processed_comment_id=doc_id,
            error=err_msg,
            rate_limited=exc.is_rate_limited,
        )
    except Exception as exc:
        err_msg = f"Unexpected network or server error: {type(exc).__name__}"
        db.processed_comments.update_one(
            {"_id": doc_id},
            {
                "$set": {
                    "reply_status": "failed",
                    "error_code": "UNEXPECTED_ERROR",
                    "error_message": err_msg,
                    "processed_at": utc_now(),
                }
            },
        )
        logger.exception("Unexpected error sending private reply for comment=%s", comment.comment_id)
        return ProcessResult(status="failed", processed_comment_id=doc_id, error=err_msg)


async def process_webhook_comment_event(
    db: Database,
    entry_ig_id: str,
    comment_value: dict,
    meta_client: MetaInstagramClient,
) -> list[ProcessResult]:
    """Process a single `changes[field='comments']` event from Meta Webhooks."""
    comment_id = str(comment_value.get("id") or "").strip()
    media = comment_value.get("media") if isinstance(comment_value.get("media"), dict) else {}
    reel_id = str(media.get("id") or "").strip()
    comment_text = str(comment_value.get("text") or "")

    if not comment_id or not reel_id:
        logger.info("Ignoring comment webhook event missing comment_id or media.id.")
        return []

    account = db.instagram_accounts.find_one(
        {"$or": [{"instagram_user_id": entry_ig_id}, {"app_scoped_id": entry_ig_id}]}
    )
    if not account:
        logger.info("Ignoring comment webhook for unknown IG account entry_id=%s.", entry_ig_id)
        return []

    automations = list(
        db.automations.find(
            {
                "instagram_account_id": account["_id"],
                "reel_id": reel_id,
                "status": "active",
            }
        )
    )
    if not automations:
        return []

    from_obj = comment_value.get("from") if isinstance(comment_value.get("from"), dict) else {}
    incoming = IncomingComment(
        comment_id=comment_id,
        reel_id=reel_id,
        text=comment_text,
        commenter_ig_id=str(from_obj["id"]) if from_obj.get("id") is not None else None,
        commenter_username=from_obj.get("username"),
        comment_timestamp=utc_now(),
        source="webhook",
    )

    results: list[ProcessResult] = []
    for auto in automations:
        res = await process_comment_for_automation(db, auto, account, incoming, meta_client)
        results.append(res)
        if res.rate_limited:
            break
    return results


async def poll_automation_comments(
    db: Database,
    automation: dict[str, Any],
    meta_client: MetaInstagramClient,
    *,
    max_pages: int = 2,
) -> dict:
    """Compliant polling fallback: GET /{reel_id}/comments for a single active automation."""
    summary = {
        "automation_id": str(automation["_id"]),
        "comments_fetched": 0,
        "comments_matched": 0,
        "replies_sent": 0,
        "replies_failed": 0,
        "replies_skipped": 0,
        "error": None,
    }

    account = db.instagram_accounts.find_one({"_id": automation["instagram_account_id"]})
    if not account:
        summary["error"] = "Connected Instagram account no longer exists."
        db.automations.update_one(
            {"_id": automation["_id"]},
            {"$set": {"last_polled_at": utc_now(), "last_poll_error": summary["error"]}},
        )
        return summary

    expires_at = ensure_utc(account.get("token_expires_at"))
    if expires_at and expires_at <= utc_now():
        summary["error"] = "Instagram access token has expired. Please reconnect your account."
        db.automations.update_one(
            {"_id": automation["_id"]},
            {"$set": {"last_polled_at": utc_now(), "last_poll_error": summary["error"]}},
        )
        return summary

    try:
        access_token = decrypt_secret(account["encrypted_access_token"])
    except ValueError as exc:
        summary["error"] = str(exc)
        db.automations.update_one(
            {"_id": automation["_id"]},
            {"$set": {"last_polled_at": utc_now(), "last_poll_error": summary["error"]}},
        )
        return summary

    after_cursor: Optional[str] = None
    try:
        for _ in range(max_pages):
            payload = await meta_client.list_media_comments(
                access_token=access_token,
                media_id=automation["reel_id"],
                limit=50,
                after=after_cursor,
            )
            items = payload.get("data") or []
            for raw in items:
                summary["comments_fetched"] += 1
                comment_id = str(raw.get("id") or "").strip()
                if not comment_id:
                    continue
                from_obj = raw.get("from") if isinstance(raw.get("from"), dict) else {}
                incoming = IncomingComment(
                    comment_id=comment_id,
                    reel_id=automation["reel_id"],
                    text=str(raw.get("text") or ""),
                    commenter_ig_id=str(from_obj["id"]) if from_obj.get("id") is not None else None,
                    commenter_username=raw.get("username") or from_obj.get("username"),
                    comment_timestamp=parse_meta_timestamp(raw.get("timestamp")),
                    source="polling",
                    is_hidden=bool(raw.get("hidden", False)),
                )
                result = await process_comment_for_automation(
                    db, automation, account, incoming, meta_client
                )
                if result.status == "success":
                    summary["comments_matched"] += 1
                    summary["replies_sent"] += 1
                elif result.status == "failed":
                    summary["comments_matched"] += 1
                    summary["replies_failed"] += 1
                elif result.status == "skipped" and result.processed_comment_id:
                    summary["comments_matched"] += 1
                    summary["replies_skipped"] += 1

                if result.rate_limited:
                    summary["error"] = (
                        "Meta API rate limit reached. Polling paused until next cycle."
                    )
                    break

            if summary["error"]:
                break

            paging = payload.get("paging") if isinstance(payload.get("paging"), dict) else {}
            cursors = paging.get("cursors") if isinstance(paging.get("cursors"), dict) else {}
            after_cursor = cursors.get("after") if paging.get("next") else None
            if not after_cursor:
                break

        db.automations.update_one(
            {"_id": automation["_id"]},
            {"$set": {"last_polled_at": utc_now(), "last_poll_error": summary["error"]}},
        )
    except MetaAPIError as exc:
        summary["error"] = f"Meta API error ({exc.error_code or exc.status_code}): {exc.message}"
        db.automations.update_one(
            {"_id": automation["_id"]},
            {"$set": {"last_polled_at": utc_now(), "last_poll_error": summary["error"][:1000]}},
        )
    except Exception as exc:
        summary["error"] = f"Polling failed: {type(exc).__name__}"
        db.automations.update_one(
            {"_id": automation["_id"]},
            {"$set": {"last_polled_at": utc_now(), "last_poll_error": summary["error"]}},
        )
        logger.exception("Unexpected polling error for automation=%s", automation["_id"])

    return summary
