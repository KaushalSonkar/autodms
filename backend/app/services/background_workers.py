"""Background workers for compliant Reel comment polling fallback and token refresh."""

import asyncio
import logging
from datetime import timedelta

from sqlalchemy import select

from app.core.config import get_settings
from app.core.database import SessionLocal
from app.core.security import decrypt_secret, encrypt_secret, ensure_utc, utc_now
from app.models.entities import Automation, InstagramAccount
from app.services.automation_engine import poll_automation_comments
from app.services.meta_instagram import MetaAPIError, MetaInstagramClient

logger = logging.getLogger(__name__)


async def run_comment_polling_cycle() -> None:
    """Poll active automations for new comments (compliant fallback for webhook gaps)."""
    db = SessionLocal()
    client = MetaInstagramClient()
    try:
        active_automations = db.execute(
            select(Automation).where(Automation.status == "active")
        ).scalars().all()
        if not active_automations:
            return
        logger.info("Polling %d active automation(s) for comments.", len(active_automations))
        for auto in active_automations:
            await poll_automation_comments(db, auto, client, max_pages=1)
            # Gentle pacing between API calls to stay well within Meta rate limits
            await asyncio.sleep(0.5)
    finally:
        db.close()


async def run_token_refresh_cycle() -> None:
    """Refresh long-lived Instagram tokens that are >= 24h old and expiring soon."""
    settings = get_settings()
    now = utc_now()
    threshold = now + timedelta(days=settings.token_refresh_threshold_days)

    db = SessionLocal()
    client = MetaInstagramClient()
    try:
        accounts = db.execute(select(InstagramAccount)).scalars().all()
        for account in accounts:
            expires_at = ensure_utc(account.token_expires_at)
            refreshed_at = ensure_utc(account.token_refreshed_at or account.connected_at)
            # Meta requires long-lived token to be >= 24h old and NOT expired
            if expires_at is None or expires_at <= now or expires_at > threshold:
                continue
            if refreshed_at and (now - refreshed_at) < timedelta(hours=24):
                continue

            try:
                current_token = decrypt_secret(account.encrypted_access_token)
                result = await client.refresh_long_lived_token(current_token)
                account.encrypted_access_token = encrypt_secret(result.access_token)
                account.token_refreshed_at = now
                if result.expires_in:
                    account.token_expires_at = now + timedelta(seconds=result.expires_in)
                db.commit()
                logger.info("Refreshed long-lived token for IG account @%s", account.username)
            except (MetaAPIError, ValueError) as exc:
                logger.warning(
                    "Could not refresh token for IG account @%s: %s",
                    account.username,
                    exc,
                )
    finally:
        db.close()


async def polling_worker_loop(stop_event: asyncio.Event) -> None:
    settings = get_settings()
    interval = max(30, settings.comment_poll_interval_seconds)
    logger.info("Comment polling fallback worker started (interval=%ss).", interval)
    # Wait briefly after boot before first poll
    try:
        await asyncio.wait_for(stop_event.wait(), timeout=15)
        return
    except asyncio.TimeoutError:
        pass

    while not stop_event.is_set():
        try:
            await run_comment_polling_cycle()
        except Exception:
            logger.exception("Unhandled error in comment polling cycle.")
        try:
            await asyncio.wait_for(stop_event.wait(), timeout=interval)
        except asyncio.TimeoutError:
            continue


async def token_refresh_worker_loop(stop_event: asyncio.Event) -> None:
    settings = get_settings()
    interval = max(60, settings.token_refresh_check_interval_seconds)
    logger.info("Instagram token refresh worker started (interval=%ss).", interval)
    try:
        await asyncio.wait_for(stop_event.wait(), timeout=30)
        return
    except asyncio.TimeoutError:
        pass

    while not stop_event.is_set():
        try:
            await run_token_refresh_cycle()
        except Exception:
            logger.exception("Unhandled error in token refresh cycle.")
        try:
            await asyncio.wait_for(stop_event.wait(), timeout=interval)
        except asyncio.TimeoutError:
            continue
