"""Comment-to-DM automation CRUD, lifecycle controls, and manual polling sync."""

from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import case, func, or_, select
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.deps import AuthContext, get_current_auth
from app.models.entities import Automation, InstagramAccount, ProcessedComment
from app.schemas.api import (
    AutomationCreateRequest,
    AutomationResponse,
    AutomationUpdateRequest,
    MessageResponse,
    PollSyncResult,
)
from app.services.automation_engine import poll_automation_comments
from app.services.meta_instagram import MetaInstagramClient

router = APIRouter(prefix="/api/automations", tags=["Automations"])


def _get_owned_automation(db: Session, user_id: str, automation_id: str) -> tuple[Automation, InstagramAccount]:
    row = db.execute(
        select(Automation, InstagramAccount)
        .join(InstagramAccount, Automation.instagram_account_id == InstagramAccount.id)
        .where(Automation.id == automation_id, Automation.user_id == user_id)
    ).first()
    if not row:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Automation not found.")
    return row[0], row[1]


def _serialize_automation(
    automation: Automation,
    account: InstagramAccount,
    metrics: tuple[int, int, int] = (0, 0, 0),
) -> AutomationResponse:
    detected, sent, failed = metrics
    return AutomationResponse(
        id=automation.id,
        instagram_account_id=automation.instagram_account_id,
        instagram_username=account.username,
        instagram_user_id=account.instagram_user_id,
        reel_id=automation.reel_id,
        reel_caption=automation.reel_caption,
        reel_thumbnail_url=automation.reel_thumbnail_url,
        reel_permalink=automation.reel_permalink,
        reel_media_type=automation.reel_media_type,
        reel_published_at=automation.reel_published_at,
        automation_name=automation.automation_name,
        keywords=list(automation.keywords or []),
        match_mode=automation.match_mode,
        case_sensitive=automation.case_sensitive,
        dm_message=automation.dm_message,
        status=automation.status,
        last_polled_at=automation.last_polled_at,
        last_poll_error=automation.last_poll_error,
        comments_detected=detected,
        replies_sent=sent,
        replies_failed=failed,
        created_at=automation.created_at,
        updated_at=automation.updated_at,
    )


def _fetch_automation_metrics(db: Session, automation_ids: list[str]) -> dict[str, tuple[int, int, int]]:
    if not automation_ids:
        return {}
    rows = db.execute(
        select(
            ProcessedComment.automation_id,
            func.count(ProcessedComment.id),
            func.sum(case((ProcessedComment.reply_status == "success", 1), else_=0)),
            func.sum(case((ProcessedComment.reply_status == "failed", 1), else_=0)),
        )
        .where(ProcessedComment.automation_id.in_(automation_ids))
        .group_by(ProcessedComment.automation_id)
    ).all()
    return {
        row[0]: (int(row[1] or 0), int(row[2] or 0), int(row[3] or 0))
        for row in rows
    }


@router.get("", response_model=list[AutomationResponse])
def list_automations(
    search: Optional[str] = Query(default=None, max_length=120),
    status_filter: Optional[str] = Query(default=None, alias="status"),
    account_id: Optional[str] = Query(default=None),
    auth: AuthContext = Depends(get_current_auth),
    db: Session = Depends(get_db),
) -> list[AutomationResponse]:
    stmt = (
        select(Automation, InstagramAccount)
        .join(InstagramAccount, Automation.instagram_account_id == InstagramAccount.id)
        .where(Automation.user_id == auth.user.id)
    )
    if status_filter and status_filter in {"draft", "active", "paused"}:
        stmt = stmt.where(Automation.status == status_filter)
    if account_id:
        stmt = stmt.where(Automation.instagram_account_id == account_id)
    if search and search.strip():
        pattern = f"%{search.strip()}%"
        stmt = stmt.where(
            or_(
                Automation.automation_name.ilike(pattern),
                Automation.reel_id.ilike(pattern),
                InstagramAccount.username.ilike(pattern),
                Automation.reel_caption.ilike(pattern),
            )
        )

    stmt = stmt.order_by(Automation.created_at.desc())
    rows = db.execute(stmt).all()
    metrics = _fetch_automation_metrics(db, [r[0].id for r in rows])
    return [_serialize_automation(a, acc, metrics.get(a.id, (0, 0, 0))) for a, acc in rows]


@router.post("", response_model=AutomationResponse, status_code=status.HTTP_201_CREATED)
def create_automation(
    payload: AutomationCreateRequest,
    auth: AuthContext = Depends(get_current_auth),
    db: Session = Depends(get_db),
) -> AutomationResponse:
    account = db.execute(
        select(InstagramAccount).where(
            InstagramAccount.id == payload.instagram_account_id,
            InstagramAccount.user_id == auth.user.id,
        )
    ).scalar_one_or_none()
    if not account:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Selected Instagram account was not found in your workspace.",
        )

    automation = Automation(
        user_id=auth.user.id,
        instagram_account_id=account.id,
        reel_id=payload.reel_id.strip(),
        reel_caption=payload.reel_caption,
        reel_thumbnail_url=payload.reel_thumbnail_url,
        reel_permalink=payload.reel_permalink,
        reel_media_type=payload.reel_media_type,
        reel_published_at=payload.reel_published_at,
        automation_name=payload.automation_name,
        keywords=payload.keywords,
        match_mode=payload.match_mode,
        case_sensitive=payload.case_sensitive,
        dm_message=payload.dm_message,
        status=payload.status,
    )
    db.add(automation)
    db.commit()
    db.refresh(automation)
    return _serialize_automation(automation, account)


@router.get("/{automation_id}", response_model=AutomationResponse)
def get_automation(
    automation_id: str,
    auth: AuthContext = Depends(get_current_auth),
    db: Session = Depends(get_db),
) -> AutomationResponse:
    automation, account = _get_owned_automation(db, auth.user.id, automation_id)
    metrics = _fetch_automation_metrics(db, [automation.id])
    return _serialize_automation(automation, account, metrics.get(automation.id, (0, 0, 0)))


@router.patch("/{automation_id}", response_model=AutomationResponse)
def update_automation(
    automation_id: str,
    payload: AutomationUpdateRequest,
    auth: AuthContext = Depends(get_current_auth),
    db: Session = Depends(get_db),
) -> AutomationResponse:
    automation, account = _get_owned_automation(db, auth.user.id, automation_id)
    update_data = payload.model_dump(exclude_unset=True)
    for field_name, val in update_data.items():
        if field_name in {"automation_name", "dm_message", "reel_id"} and isinstance(val, str):
            val = val.strip()
            if not val:
                raise HTTPException(status_code=400, detail=f"{field_name} cannot be blank.")
        setattr(automation, field_name, val)
    db.commit()
    db.refresh(automation)
    metrics = _fetch_automation_metrics(db, [automation.id])
    return _serialize_automation(automation, account, metrics.get(automation.id, (0, 0, 0)))


@router.post("/{automation_id}/start", response_model=AutomationResponse)
def start_automation(
    automation_id: str,
    auth: AuthContext = Depends(get_current_auth),
    db: Session = Depends(get_db),
) -> AutomationResponse:
    automation, account = _get_owned_automation(db, auth.user.id, automation_id)
    automation.status = "active"
    db.commit()
    db.refresh(automation)
    metrics = _fetch_automation_metrics(db, [automation.id])
    return _serialize_automation(automation, account, metrics.get(automation.id, (0, 0, 0)))


@router.post("/{automation_id}/pause", response_model=AutomationResponse)
def pause_automation(
    automation_id: str,
    auth: AuthContext = Depends(get_current_auth),
    db: Session = Depends(get_db),
) -> AutomationResponse:
    automation, account = _get_owned_automation(db, auth.user.id, automation_id)
    automation.status = "paused"
    db.commit()
    db.refresh(automation)
    metrics = _fetch_automation_metrics(db, [automation.id])
    return _serialize_automation(automation, account, metrics.get(automation.id, (0, 0, 0)))


@router.post("/{automation_id}/resume", response_model=AutomationResponse)
def resume_automation(
    automation_id: str,
    auth: AuthContext = Depends(get_current_auth),
    db: Session = Depends(get_db),
) -> AutomationResponse:
    automation, account = _get_owned_automation(db, auth.user.id, automation_id)
    if automation.status == "draft":
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Draft automations must be started before they can be resumed.",
        )
    automation.status = "active"
    db.commit()
    db.refresh(automation)
    metrics = _fetch_automation_metrics(db, [automation.id])
    return _serialize_automation(automation, account, metrics.get(automation.id, (0, 0, 0)))


@router.post("/{automation_id}/poll", response_model=PollSyncResult)
async def poll_now(
    automation_id: str,
    auth: AuthContext = Depends(get_current_auth),
    db: Session = Depends(get_db),
) -> PollSyncResult:
    """Manually trigger compliant comment polling via Meta Graph API for an active automation."""
    automation, _account = _get_owned_automation(db, auth.user.id, automation_id)
    if automation.status != "active":
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Start or resume the automation before syncing comments.",
        )
    summary = await poll_automation_comments(db, automation, MetaInstagramClient(), max_pages=2)
    return PollSyncResult(**summary)


@router.delete("/{automation_id}", response_model=MessageResponse)
def delete_automation(
    automation_id: str,
    auth: AuthContext = Depends(get_current_auth),
    db: Session = Depends(get_db),
) -> MessageResponse:
    automation, _account = _get_owned_automation(db, auth.user.id, automation_id)
    db.delete(automation)
    db.commit()
    return MessageResponse(message="Automation deleted.")
