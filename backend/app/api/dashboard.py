"""Dashboard overview analytics, activity logs, and system integration status endpoints (MongoDB)."""

import math
import re
from typing import Any, Optional

from fastapi import APIRouter, Depends, Query
from pymongo import DESCENDING
from pymongo.database import Database

from app.core.config import get_settings
from app.core.database import get_db
from app.core.deps import AuthContext, get_current_auth
from app.schemas.api import (
    DashboardStatsResponse,
    IntegrationStatusResponse,
    LogsPageResponse,
    ProcessedCommentLogResponse,
)

router = APIRouter(prefix="/api", tags=["Dashboard & Logs"])


@router.get("/dashboard/stats", response_model=DashboardStatsResponse)
def get_dashboard_stats(
    auth: AuthContext = Depends(get_current_auth),
    db: Database = Depends(get_db),
) -> DashboardStatsResponse:
    user_id = auth.user["_id"]

    connected_accounts = db.instagram_accounts.count_documents({"user_id": user_id})

    auto_status_counts = {"active": 0, "paused": 0, "draft": 0}
    total_automations = 0
    for row in db.automations.aggregate(
        [
            {"$match": {"user_id": user_id}},
            {"$group": {"_id": "$status", "count": {"$sum": 1}}},
        ]
    ):
        cnt = int(row["count"])
        total_automations += cnt
        if row["_id"] in auto_status_counts:
            auto_status_counts[row["_id"]] = cnt

    log_status_counts = {"success": 0, "failed": 0, "skipped": 0, "pending": 0}
    comments_detected = 0
    for row in db.processed_comments.aggregate(
        [
            {"$match": {"user_id": user_id}},
            {"$group": {"_id": "$reply_status", "count": {"$sum": 1}}},
        ]
    ):
        cnt = int(row["count"])
        comments_detected += cnt
        if row["_id"] in log_status_counts:
            log_status_counts[row["_id"]] = cnt

    return DashboardStatsResponse(
        connected_accounts=int(connected_accounts),
        total_automations=total_automations,
        active_automations=auto_status_counts["active"],
        paused_automations=auto_status_counts["paused"],
        draft_automations=auto_status_counts["draft"],
        comments_detected=comments_detected,
        dm_replies_sent=log_status_counts["success"],
        dm_replies_failed=log_status_counts["failed"],
        dm_replies_skipped=log_status_counts["skipped"],
        dm_replies_pending=log_status_counts["pending"],
    )


@router.get("/logs", response_model=LogsPageResponse)
def list_activity_logs(
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=25, ge=1, le=100),
    status_filter: Optional[str] = Query(default=None, alias="status"),
    source: Optional[str] = Query(default=None),
    automation_id: Optional[str] = Query(default=None),
    search: Optional[str] = Query(default=None, max_length=120),
    auth: AuthContext = Depends(get_current_auth),
    db: Database = Depends(get_db),
) -> LogsPageResponse:
    user_id = auth.user["_id"]
    query: dict[str, Any] = {"user_id": user_id}
    if status_filter and status_filter in {"success", "pending", "failed", "skipped"}:
        query["reply_status"] = status_filter
    if source and source in {"webhook", "polling"}:
        query["detection_source"] = source
    if automation_id:
        query["automation_id"] = automation_id
    if search and search.strip():
        regex = {"$regex": re.escape(search.strip()), "$options": "i"}
        query["$or"] = [
            {"comment_id": regex},
            {"reel_id": regex},
            {"comment_text": regex},
            {"matched_keyword": regex},
            {"commenter_username": regex},
        ]

    total = int(db.processed_comments.count_documents(query))
    total_pages = max(1, math.ceil(total / page_size)) if total > 0 else 1
    skip = (page - 1) * page_size

    docs = list(
        db.processed_comments.find(query)
        .sort("processed_at", DESCENDING)
        .skip(skip)
        .limit(page_size)
    )

    # Batch-lookup automation names & IG usernames without N+1 queries
    auto_ids = list({d["automation_id"] for d in docs})
    acc_ids = list({d["instagram_account_id"] for d in docs})
    auto_names = {
        str(a["_id"]): a.get("automation_name", "Deleted automation")
        for a in db.automations.find({"_id": {"$in": auto_ids}}, {"automation_name": 1})
    } if auto_ids else {}
    acc_usernames = {
        str(a["_id"]): a.get("username", "unknown")
        for a in db.instagram_accounts.find({"_id": {"$in": acc_ids}}, {"username": 1})
    } if acc_ids else {}

    items = [
        ProcessedCommentLogResponse(
            id=str(pc["_id"]),
            automation_id=str(pc["automation_id"]),
            automation_name=auto_names.get(str(pc["automation_id"]), "Automation"),
            instagram_username=acc_usernames.get(str(pc["instagram_account_id"]), "unknown"),
            reel_id=pc["reel_id"],
            comment_id=pc["comment_id"],
            commenter_username=pc.get("commenter_username"),
            comment_text=pc.get("comment_text", ""),
            comment_timestamp=pc.get("comment_timestamp"),
            matched_keyword=pc.get("matched_keyword"),
            detection_source=pc.get("detection_source", "webhook"),
            reply_status=pc.get("reply_status", "pending"),
            meta_message_id=pc.get("meta_message_id"),
            error_code=pc.get("error_code"),
            error_message=pc.get("error_message"),
            attempt_count=int(pc.get("attempt_count", 1)),
            processed_at=pc["processed_at"],
        )
        for pc in docs
    ]

    return LogsPageResponse(
        items=items,
        total=total,
        page=page,
        page_size=page_size,
        total_pages=total_pages,
    )


@router.get("/system/status", response_model=IntegrationStatusResponse)
def get_integration_status(
    _auth: AuthContext = Depends(get_current_auth),
) -> IntegrationStatusResponse:
    """Return non-secret configuration flags so the dashboard can show truthful setup status."""
    settings = get_settings()
    return IntegrationStatusResponse(
        meta_configured=settings.meta_configured,
        meta_webhook_configured=settings.meta_webhook_configured,
        meta_auth_mode=settings.active_auth_mode,
        meta_graph_api_version=settings.meta_graph_api_version,
        meta_redirect_uri=settings.meta_redirect_uri,
        meta_oauth_scopes=list(settings.meta_oauth_scopes),
        polling_enabled=settings.enable_background_workers,
        polling_interval_seconds=settings.comment_poll_interval_seconds,
        smtp_configured=settings.smtp_configured,
        environment=settings.environment,
    )
