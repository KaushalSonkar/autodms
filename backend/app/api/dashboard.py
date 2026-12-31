"""Dashboard overview analytics, activity logs, and system integration status endpoints."""

import math
from typing import Optional

from fastapi import APIRouter, Depends, Query
from sqlalchemy import case, func, or_, select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.database import get_db
from app.core.deps import AuthContext, get_current_auth
from app.models.entities import Automation, InstagramAccount, ProcessedComment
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
    db: Session = Depends(get_db),
) -> DashboardStatsResponse:
    user_id = auth.user.id

    connected_accounts = db.execute(
        select(func.count(InstagramAccount.id)).where(InstagramAccount.user_id == user_id)
    ).scalar_one()

    auto_row = db.execute(
        select(
            func.count(Automation.id),
            func.sum(case((Automation.status == "active", 1), else_=0)),
            func.sum(case((Automation.status == "paused", 1), else_=0)),
            func.sum(case((Automation.status == "draft", 1), else_=0)),
        ).where(Automation.user_id == user_id)
    ).one()

    log_row = db.execute(
        select(
            func.count(ProcessedComment.id),
            func.sum(case((ProcessedComment.reply_status == "success", 1), else_=0)),
            func.sum(case((ProcessedComment.reply_status == "failed", 1), else_=0)),
            func.sum(case((ProcessedComment.reply_status == "skipped", 1), else_=0)),
            func.sum(case((ProcessedComment.reply_status == "pending", 1), else_=0)),
        ).where(ProcessedComment.user_id == user_id)
    ).one()

    return DashboardStatsResponse(
        connected_accounts=int(connected_accounts or 0),
        total_automations=int(auto_row[0] or 0),
        active_automations=int(auto_row[1] or 0),
        paused_automations=int(auto_row[2] or 0),
        draft_automations=int(auto_row[3] or 0),
        comments_detected=int(log_row[0] or 0),
        dm_replies_sent=int(log_row[1] or 0),
        dm_replies_failed=int(log_row[2] or 0),
        dm_replies_skipped=int(log_row[3] or 0),
        dm_replies_pending=int(log_row[4] or 0),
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
    db: Session = Depends(get_db),
) -> LogsPageResponse:
    base_query = (
        select(ProcessedComment, Automation.automation_name, InstagramAccount.username)
        .join(Automation, ProcessedComment.automation_id == Automation.id)
        .join(InstagramAccount, ProcessedComment.instagram_account_id == InstagramAccount.id)
        .where(ProcessedComment.user_id == auth.user.id)
    )
    count_query = select(func.count(ProcessedComment.id)).where(
        ProcessedComment.user_id == auth.user.id
    )

    filters = []
    if status_filter and status_filter in {"success", "pending", "failed", "skipped"}:
        filters.append(ProcessedComment.reply_status == status_filter)
    if source and source in {"webhook", "polling"}:
        filters.append(ProcessedComment.detection_source == source)
    if automation_id:
        filters.append(ProcessedComment.automation_id == automation_id)
    if search and search.strip():
        pattern = f"%{search.strip()}%"
        filters.append(
            or_(
                ProcessedComment.comment_id.ilike(pattern),
                ProcessedComment.reel_id.ilike(pattern),
                ProcessedComment.comment_text.ilike(pattern),
                ProcessedComment.matched_keyword.ilike(pattern),
                ProcessedComment.commenter_username.ilike(pattern),
            )
        )

    for f in filters:
        base_query = base_query.where(f)
        count_query = count_query.where(f)

    total = int(db.execute(count_query).scalar_one() or 0)
    total_pages = max(1, math.ceil(total / page_size)) if total > 0 else 1
    offset = (page - 1) * page_size

    rows = db.execute(
        base_query.order_by(ProcessedComment.processed_at.desc()).offset(offset).limit(page_size)
    ).all()

    items = [
        ProcessedCommentLogResponse(
            id=pc.id,
            automation_id=pc.automation_id,
            automation_name=auto_name,
            instagram_username=ig_username,
            reel_id=pc.reel_id,
            comment_id=pc.comment_id,
            commenter_username=pc.commenter_username,
            comment_text=pc.comment_text,
            comment_timestamp=pc.comment_timestamp,
            matched_keyword=pc.matched_keyword,
            detection_source=pc.detection_source,
            reply_status=pc.reply_status,
            meta_message_id=pc.meta_message_id,
            error_code=pc.error_code,
            error_message=pc.error_message,
            attempt_count=pc.attempt_count,
            processed_at=pc.processed_at,
        )
        for pc, auto_name, ig_username in rows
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
        meta_graph_api_version=settings.meta_graph_api_version,
        meta_redirect_uri=settings.meta_redirect_uri,
        meta_oauth_scopes=list(settings.meta_oauth_scopes),
        polling_enabled=settings.enable_background_workers,
        polling_interval_seconds=settings.comment_poll_interval_seconds,
        smtp_configured=settings.smtp_configured,
        environment=settings.environment,
    )
