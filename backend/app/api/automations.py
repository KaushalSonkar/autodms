"""Comment-to-DM automation CRUD, lifecycle controls, and manual polling sync (MongoDB)."""

import re
from typing import Any, Optional

from fastapi import APIRouter, Depends, HTTPException, Query, status
from pymongo import DESCENDING
from pymongo.database import Database

from app.core.database import get_db
from app.core.deps import AuthContext, get_current_auth
from app.core.security import utc_now
from app.models.entities import new_id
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


def _get_owned_automation(
    db: Database, user_id: str, automation_id: str
) -> tuple[dict[str, Any], dict[str, Any]]:
    automation = db.automations.find_one({"_id": automation_id, "user_id": user_id})
    if not automation:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Automation not found.")
    account = db.instagram_accounts.find_one(
        {"_id": automation["instagram_account_id"], "user_id": user_id}
    )
    if not account:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="Connected Instagram account not found."
        )
    return automation, account


def _serialize_automation(
    automation: dict[str, Any],
    account: dict[str, Any],
    metrics: tuple[int, int, int] = (0, 0, 0),
) -> AutomationResponse:
    detected, sent, failed = metrics
    return AutomationResponse(
        id=str(automation["_id"]),
        instagram_account_id=str(automation["instagram_account_id"]),
        instagram_username=account["username"],
        instagram_user_id=account["instagram_user_id"],
        reel_id=automation["reel_id"],
        reel_caption=automation.get("reel_caption"),
        reel_thumbnail_url=automation.get("reel_thumbnail_url"),
        reel_permalink=automation.get("reel_permalink"),
        reel_media_type=automation.get("reel_media_type"),
        reel_published_at=automation.get("reel_published_at"),
        automation_name=automation["automation_name"],
        keywords=list(automation.get("keywords") or []),
        match_mode=automation.get("match_mode", "contains"),
        case_sensitive=bool(automation.get("case_sensitive", False)),
        dm_message=automation["dm_message"],
        status=automation.get("status", "draft"),
        last_polled_at=automation.get("last_polled_at"),
        last_poll_error=automation.get("last_poll_error"),
        comments_detected=detected,
        replies_sent=sent,
        replies_failed=failed,
        created_at=automation["created_at"],
        updated_at=automation["updated_at"],
    )


def _fetch_automation_metrics(
    db: Database, automation_ids: list[str]
) -> dict[str, tuple[int, int, int]]:
    if not automation_ids:
        return {}
    pipeline = [
        {"$match": {"automation_id": {"$in": automation_ids}}},
        {
            "$group": {
                "_id": "$automation_id",
                "detected": {"$sum": 1},
                "sent": {"$sum": {"$cond": [{"$eq": ["$reply_status", "success"]}, 1, 0]}},
                "failed": {"$sum": {"$cond": [{"$eq": ["$reply_status", "failed"]}, 1, 0]}},
            }
        },
    ]
    rows = db.processed_comments.aggregate(pipeline)
    return {
        str(r["_id"]): (int(r.get("detected", 0)), int(r.get("sent", 0)), int(r.get("failed", 0)))
        for r in rows
    }


@router.get("", response_model=list[AutomationResponse])
def list_automations(
    search: Optional[str] = Query(default=None, max_length=120),
    status_filter: Optional[str] = Query(default=None, alias="status"),
    account_id: Optional[str] = Query(default=None),
    auth: AuthContext = Depends(get_current_auth),
    db: Database = Depends(get_db),
) -> list[AutomationResponse]:
    user_id = auth.user["_id"]
    query: dict[str, Any] = {"user_id": user_id}
    if status_filter and status_filter in {"draft", "active", "paused"}:
        query["status"] = status_filter
    if account_id:
        query["instagram_account_id"] = account_id

    accounts = {
        str(acc["_id"]): acc
        for acc in db.instagram_accounts.find({"user_id": user_id})
    }

    if search and search.strip():
        pattern = re.escape(search.strip())
        regex = {"$regex": pattern, "$options": "i"}
        matching_acc_ids = [
            acc_id
            for acc_id, acc in accounts.items()
            if search.strip().casefold() in acc.get("username", "").casefold()
        ]
        or_clauses: list[dict[str, Any]] = [
            {"automation_name": regex},
            {"reel_id": regex},
            {"reel_caption": regex},
        ]
        if matching_acc_ids:
            or_clauses.append({"instagram_account_id": {"$in": matching_acc_ids}})
        query["$or"] = or_clauses

    docs = list(db.automations.find(query).sort("created_at", DESCENDING))
    metrics = _fetch_automation_metrics(db, [str(d["_id"]) for d in docs])

    result: list[AutomationResponse] = []
    for d in docs:
        acc = accounts.get(str(d["instagram_account_id"]))
        if not acc:
            continue
        result.append(_serialize_automation(d, acc, metrics.get(str(d["_id"]), (0, 0, 0))))
    return result


@router.post("", response_model=AutomationResponse, status_code=status.HTTP_201_CREATED)
def create_automation(
    payload: AutomationCreateRequest,
    auth: AuthContext = Depends(get_current_auth),
    db: Database = Depends(get_db),
) -> AutomationResponse:
    user_id = auth.user["_id"]
    account = db.instagram_accounts.find_one(
        {"_id": payload.instagram_account_id, "user_id": user_id}
    )
    if not account:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Selected Instagram account was not found in your workspace.",
        )

    now = utc_now()
    doc: dict[str, Any] = {
        "_id": new_id(),
        "user_id": user_id,
        "instagram_account_id": account["_id"],
        "reel_id": payload.reel_id.strip(),
        "reel_caption": payload.reel_caption,
        "reel_thumbnail_url": payload.reel_thumbnail_url,
        "reel_permalink": payload.reel_permalink,
        "reel_media_type": payload.reel_media_type,
        "reel_published_at": payload.reel_published_at,
        "automation_name": payload.automation_name,
        "keywords": payload.keywords,
        "match_mode": payload.match_mode,
        "case_sensitive": payload.case_sensitive,
        "dm_message": payload.dm_message,
        "status": payload.status,
        "last_polled_at": None,
        "last_poll_error": None,
        "created_at": now,
        "updated_at": now,
    }
    db.automations.insert_one(doc)
    return _serialize_automation(doc, account)


@router.get("/{automation_id}", response_model=AutomationResponse)
def get_automation(
    automation_id: str,
    auth: AuthContext = Depends(get_current_auth),
    db: Database = Depends(get_db),
) -> AutomationResponse:
    automation, account = _get_owned_automation(db, auth.user["_id"], automation_id)
    metrics = _fetch_automation_metrics(db, [str(automation["_id"])])
    return _serialize_automation(automation, account, metrics.get(str(automation["_id"]), (0, 0, 0)))


@router.patch("/{automation_id}", response_model=AutomationResponse)
def update_automation(
    automation_id: str,
    payload: AutomationUpdateRequest,
    auth: AuthContext = Depends(get_current_auth),
    db: Database = Depends(get_db),
) -> AutomationResponse:
    automation, account = _get_owned_automation(db, auth.user["_id"], automation_id)
    update_data = payload.model_dump(exclude_unset=True)
    for field_name, val in list(update_data.items()):
        if field_name in {"automation_name", "dm_message", "reel_id"} and isinstance(val, str):
            val = val.strip()
            if not val:
                raise HTTPException(status_code=400, detail=f"{field_name} cannot be blank.")
            update_data[field_name] = val
    update_data["updated_at"] = utc_now()
    db.automations.update_one({"_id": automation["_id"]}, {"$set": update_data})
    automation.update(update_data)
    metrics = _fetch_automation_metrics(db, [str(automation["_id"])])
    return _serialize_automation(automation, account, metrics.get(str(automation["_id"]), (0, 0, 0)))


@router.post("/{automation_id}/start", response_model=AutomationResponse)
def start_automation(
    automation_id: str,
    auth: AuthContext = Depends(get_current_auth),
    db: Database = Depends(get_db),
) -> AutomationResponse:
    automation, account = _get_owned_automation(db, auth.user["_id"], automation_id)
    now = utc_now()
    db.automations.update_one(
        {"_id": automation["_id"]}, {"$set": {"status": "active", "updated_at": now}}
    )
    automation["status"] = "active"
    automation["updated_at"] = now
    metrics = _fetch_automation_metrics(db, [str(automation["_id"])])
    return _serialize_automation(automation, account, metrics.get(str(automation["_id"]), (0, 0, 0)))


@router.post("/{automation_id}/pause", response_model=AutomationResponse)
def pause_automation(
    automation_id: str,
    auth: AuthContext = Depends(get_current_auth),
    db: Database = Depends(get_db),
) -> AutomationResponse:
    automation, account = _get_owned_automation(db, auth.user["_id"], automation_id)
    now = utc_now()
    db.automations.update_one(
        {"_id": automation["_id"]}, {"$set": {"status": "paused", "updated_at": now}}
    )
    automation["status"] = "paused"
    automation["updated_at"] = now
    metrics = _fetch_automation_metrics(db, [str(automation["_id"])])
    return _serialize_automation(automation, account, metrics.get(str(automation["_id"]), (0, 0, 0)))


@router.post("/{automation_id}/resume", response_model=AutomationResponse)
def resume_automation(
    automation_id: str,
    auth: AuthContext = Depends(get_current_auth),
    db: Database = Depends(get_db),
) -> AutomationResponse:
    automation, account = _get_owned_automation(db, auth.user["_id"], automation_id)
    if automation.get("status") == "draft":
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Draft automations must be started before they can be resumed.",
        )
    now = utc_now()
    db.automations.update_one(
        {"_id": automation["_id"]}, {"$set": {"status": "active", "updated_at": now}}
    )
    automation["status"] = "active"
    automation["updated_at"] = now
    metrics = _fetch_automation_metrics(db, [str(automation["_id"])])
    return _serialize_automation(automation, account, metrics.get(str(automation["_id"]), (0, 0, 0)))


@router.post("/{automation_id}/poll", response_model=PollSyncResult)
async def poll_now(
    automation_id: str,
    auth: AuthContext = Depends(get_current_auth),
    db: Database = Depends(get_db),
) -> PollSyncResult:
    """Manually trigger compliant comment polling via Meta Graph API for an active automation."""
    automation, _account = _get_owned_automation(db, auth.user["_id"], automation_id)
    if automation.get("status") != "active":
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
    db: Database = Depends(get_db),
) -> MessageResponse:
    automation, _account = _get_owned_automation(db, auth.user["_id"], automation_id)
    db.processed_comments.delete_many(
        {"automation_id": automation["_id"], "user_id": auth.user["_id"]}
    )
    db.automations.delete_one({"_id": automation["_id"], "user_id": auth.user["_id"]})
    return MessageResponse(message="Automation deleted.")
