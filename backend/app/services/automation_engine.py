"""Core Comment-to-DM processing engine shared by Webhooks and compliant polling fallback."""

import logging
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Optional

from sqlalchemy import or_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.security import decrypt_secret, ensure_utc, utc_now
from app.models.entities import Automation, InstagramAccount, ProcessedComment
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
    db: Session,
    automation: Automation,
    account: InstagramAccount,
    comment: IncomingComment,
    meta_client: MetaInstagramClient,
) -> ProcessResult:
    """Evaluate one comment against one active automation and send at most one private reply."""
    if automation.status != "active":
        return ProcessResult(status="skipped", error="Automation is not active.")

    # Never reply to comments authored by the connected account itself
    if (
        (comment.commenter_ig_id and comment.commenter_ig_id in {account.instagram_user_id, account.app_scoped_id})
        or (
            comment.commenter_username
            and account.username
            and comment.commenter_username.casefold() == account.username.casefold()
        )
    ):
        return ProcessResult(status="skipped", error="Own comment ignored.")

    if comment.is_hidden:
        return ProcessResult(status="skipped", error="Hidden comment ignored.")

    # Check if already processed (idempotency before API call)
    existing = db.execute(
        select(ProcessedComment).where(
            ProcessedComment.automation_id == automation.id,
            ProcessedComment.comment_id == comment.comment_id,
        )
    ).scalar_one_or_none()
    if existing:
        return ProcessResult(status="duplicate", processed_comment_id=existing.id)

    matched_kw = match_keyword(
        comment.text,
        automation.keywords or [],
        match_mode=automation.match_mode,
        case_sensitive=automation.case_sensitive,
    )
    if not matched_kw:
        return ProcessResult(status="no_match")

    # Enforce Meta's 7-day Private Reply window before making API call
    comment_ts = ensure_utc(comment.comment_timestamp)
    if comment_ts and (utc_now() - comment_ts) > PRIVATE_REPLY_MAX_AGE:
        record = ProcessedComment(
            automation_id=automation.id,
            user_id=automation.user_id,
            instagram_account_id=account.id,
            reel_id=comment.reel_id,
            comment_id=comment.comment_id,
            commenter_ig_id=comment.commenter_ig_id,
            commenter_username=comment.commenter_username,
            comment_text=comment.text[:2000],
            comment_timestamp=comment_ts,
            matched_keyword=matched_kw,
            detection_source=comment.source,
            reply_status="skipped",
            error_code="PRIVATE_REPLY_WINDOW_EXPIRED",
            error_message="Skipped: comment is older than Meta's 7-day Private Reply window.",
            attempt_count=0,
            processed_at=utc_now(),
        )
        try:
            db.add(record)
            db.commit()
            db.refresh(record)
            return ProcessResult(status="skipped", processed_comment_id=record.id, error=record.error_message)
        except IntegrityError:
            db.rollback()
            return ProcessResult(status="duplicate")

    # Enforce Meta's one-private-reply-per-comment limit across multiple automations on the same account
    already_replied_same_comment = db.execute(
        select(ProcessedComment.id).where(
            ProcessedComment.instagram_account_id == account.id,
            ProcessedComment.comment_id == comment.comment_id,
            ProcessedComment.reply_status.in_(["success", "pending"]),
        )
    ).first()
    if already_replied_same_comment:
        record = ProcessedComment(
            automation_id=automation.id,
            user_id=automation.user_id,
            instagram_account_id=account.id,
            reel_id=comment.reel_id,
            comment_id=comment.comment_id,
            commenter_ig_id=comment.commenter_ig_id,
            commenter_username=comment.commenter_username,
            comment_text=comment.text[:2000],
            comment_timestamp=comment_ts,
            matched_keyword=matched_kw,
            detection_source=comment.source,
            reply_status="skipped",
            error_code="ALREADY_REPLIED_TO_COMMENT",
            error_message="Skipped: a private reply was already sent for this comment by another automation.",
            attempt_count=0,
            processed_at=utc_now(),
        )
        try:
            db.add(record)
            db.commit()
            return ProcessResult(status="skipped", processed_comment_id=record.id, error=record.error_message)
        except IntegrityError:
            db.rollback()
            return ProcessResult(status="duplicate")

    # Atomically claim comment row as 'pending' before sending DM (prevents race-condition duplicates)
    record = ProcessedComment(
        automation_id=automation.id,
        user_id=automation.user_id,
        instagram_account_id=account.id,
        reel_id=comment.reel_id,
        comment_id=comment.comment_id,
        commenter_ig_id=comment.commenter_ig_id,
        commenter_username=comment.commenter_username,
        comment_text=comment.text[:2000],
        comment_timestamp=comment_ts,
        matched_keyword=matched_kw,
        detection_source=comment.source,
        reply_status="pending",
        attempt_count=1,
        processed_at=utc_now(),
    )
    try:
        db.add(record)
        db.commit()
        db.refresh(record)
    except IntegrityError:
        db.rollback()
        return ProcessResult(status="duplicate")

    # Decrypt token safely and call official Meta Private Replies API
    try:
        access_token = decrypt_secret(account.encrypted_access_token)
    except ValueError as exc:
        record.reply_status = "failed"
        record.error_code = "TOKEN_DECRYPT_FAILED"
        record.error_message = str(exc)
        record.processed_at = utc_now()
        db.commit()
        return ProcessResult(status="failed", processed_comment_id=record.id, error=str(exc))

    try:
        resp = await meta_client.send_private_reply(
            access_token=access_token,
            ig_user_id=account.instagram_user_id,
            comment_id=comment.comment_id,
            message_text=automation.dm_message,
        )
        meta_message_id = resp.get("message_id") or resp.get("id")
        record.reply_status = "success"
        record.meta_message_id = str(meta_message_id) if meta_message_id else None
        record.error_code = None
        record.error_message = None
        record.processed_at = utc_now()
        db.commit()
        return ProcessResult(status="success", processed_comment_id=record.id)
    except MetaAPIError as exc:
        if exc.is_private_reply_window_or_duplicate:
            record.reply_status = "skipped"
        else:
            record.reply_status = "failed"
        record.error_code = exc.error_code or f"HTTP_{exc.status_code}"
        record.error_message = exc.message[:1000]
        record.processed_at = utc_now()
        db.commit()
        logger.warning(
            "Private reply failed for automation=%s comment=%s code=%s",
            automation.id,
            comment.comment_id,
            record.error_code,
        )
        return ProcessResult(
            status=record.reply_status,
            processed_comment_id=record.id,
            error=record.error_message,
            rate_limited=exc.is_rate_limited,
        )
    except Exception as exc:
        record.reply_status = "failed"
        record.error_code = "UNEXPECTED_ERROR"
        record.error_message = f"Unexpected network or server error: {type(exc).__name__}"
        record.processed_at = utc_now()
        db.commit()
        logger.exception("Unexpected error sending private reply for comment=%s", comment.comment_id)
        return ProcessResult(
            status="failed",
            processed_comment_id=record.id,
            error=record.error_message,
        )


async def process_webhook_comment_event(
    db: Session,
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

    account = db.execute(
        select(InstagramAccount).where(
            or_(
                InstagramAccount.instagram_user_id == entry_ig_id,
                InstagramAccount.app_scoped_id == entry_ig_id,
            )
        )
    ).scalar_one_or_none()
    if not account:
        logger.info("Ignoring comment webhook for unknown IG account entry_id=%s.", entry_ig_id)
        return []

    automations = db.execute(
        select(Automation).where(
            Automation.instagram_account_id == account.id,
            Automation.reel_id == reel_id,
            Automation.status == "active",
        )
    ).scalars().all()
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
    db: Session,
    automation: Automation,
    meta_client: MetaInstagramClient,
    *,
    max_pages: int = 2,
) -> dict:
    """Compliant polling fallback: GET /{reel_id}/comments for a single active automation."""
    summary = {
        "automation_id": automation.id,
        "comments_fetched": 0,
        "comments_matched": 0,
        "replies_sent": 0,
        "replies_failed": 0,
        "replies_skipped": 0,
        "error": None,
    }

    account = db.get(InstagramAccount, automation.instagram_account_id)
    if not account:
        summary["error"] = "Connected Instagram account no longer exists."
        automation.last_polled_at = utc_now()
        automation.last_poll_error = summary["error"]
        db.commit()
        return summary

    if account.token_expires_at and ensure_utc(account.token_expires_at) <= utc_now():
        summary["error"] = "Instagram access token has expired. Please reconnect your account."
        automation.last_polled_at = utc_now()
        automation.last_poll_error = summary["error"]
        db.commit()
        return summary

    try:
        access_token = decrypt_secret(account.encrypted_access_token)
    except ValueError as exc:
        summary["error"] = str(exc)
        automation.last_polled_at = utc_now()
        automation.last_poll_error = summary["error"]
        db.commit()
        return summary

    after_cursor: Optional[str] = None
    try:
        for _ in range(max_pages):
            payload = await meta_client.list_media_comments(
                access_token=access_token,
                media_id=automation.reel_id,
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
                    reel_id=automation.reel_id,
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
                    summary["error"] = "Meta API rate limit reached. Polling paused until next cycle."
                    break

            if summary["error"]:
                break

            paging = payload.get("paging") if isinstance(payload.get("paging"), dict) else {}
            cursors = paging.get("cursors") if isinstance(paging.get("cursors"), dict) else {}
            next_url = paging.get("next")
            after_cursor = cursors.get("after") if next_url else None
            if not after_cursor:
                break

        automation.last_polled_at = utc_now()
        automation.last_poll_error = summary["error"]
        db.commit()
    except MetaAPIError as exc:
        summary["error"] = f"Meta API error ({exc.error_code or exc.status_code}): {exc.message}"
        automation.last_polled_at = utc_now()
        automation.last_poll_error = summary["error"][:1000]
        db.commit()
    except Exception as exc:
        summary["error"] = f"Polling failed: {type(exc).__name__}"
        automation.last_polled_at = utc_now()
        automation.last_poll_error = summary["error"]
        db.commit()
        logger.exception("Unexpected polling error for automation=%s", automation.id)

    return summary
