"""팀 편성 히스토리 API.

사용설명서: "히스토리 저장 — 이번 결과를 기록으로 남깁니다. 나중에 [편성 히스토리]에서 다시 봅니다".
예전에는 앱 화면 상태에만 있어서 모임 상세를 떠나면 사라졌고, 다른 기기·다른 운영진에게 보이지 않았다.
팀 편성을 할 수 있는 사람(모임 개설자, 클럽 리더·매니저)만 읽고 쓴다.
"""

import json
from typing import Any, Optional

from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from database import get_db
from models import Meeting, MeetingFormationHistory, User
from routers.auth import get_current_active_user
from utils.datetime_utils import get_kst_now
from utils.permissions import is_meeting_organizer_or_manager

router = APIRouter(prefix="/meetings", tags=["meeting-formation-history"])

# 모임 하나에 남기는 최대 개수. 넘으면 오래된 것부터 지운다.
FORMATION_HISTORY_LIMIT = 20
# 편성안 하나의 최대 크기 (JSON 직렬화 기준). 정상 편성안은 수 KB 다.
MAX_TEAMS_BYTES = 200_000


class FormationHistoryCreate(BaseModel):
    title: str | None = Field(None, max_length=100)
    teams: list[Any]


def _serialize(row: MeetingFormationHistory) -> dict:
    return {
        "id": row.id,
        "meeting_id": row.meeting_id,
        "title": row.title,
        "teams": row.teams,
        "created_by": row.created_by,
        "created_at": row.created_at.isoformat() if row.created_at else None,
    }


def _check_meeting_and_permission(meeting_id: int, current_user: User, db: Session) -> Meeting:
    meeting = db.query(Meeting).filter(Meeting.id == meeting_id).first()
    if not meeting:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="모임을 찾을 수 없습니다.")
    user_id = current_user.get("id") if isinstance(current_user, dict) else current_user.id
    if meeting.created_by != user_id and not is_meeting_organizer_or_manager(meeting_id, user_id, db):
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="매니저/리더만 편성 히스토리를 볼 수 있습니다.")
    return meeting


@router.get("/{meeting_id}/formation-history")
async def list_formation_history(meeting_id: int,
                                 db: Session = Depends(get_db),
                                 current_user: User = Depends(get_current_active_user)):
    """편성 히스토리 목록 (최신순)"""
    _check_meeting_and_permission(meeting_id, current_user, db)
    rows = (
        db.query(MeetingFormationHistory)
        .filter(MeetingFormationHistory.meeting_id == meeting_id)
        .order_by(MeetingFormationHistory.created_at.desc(), MeetingFormationHistory.id.desc())
        .limit(FORMATION_HISTORY_LIMIT)
        .all()
    )
    return [_serialize(r) for r in rows]


@router.post("/{meeting_id}/formation-history", status_code=status.HTTP_201_CREATED)
async def create_formation_history(meeting_id: int,
                                   body: FormationHistoryCreate,
                                   db: Session = Depends(get_db),
                                   current_user: User = Depends(get_current_active_user)):
    """지금 편성안을 히스토리에 남긴다"""
    _check_meeting_and_permission(meeting_id, current_user, db)
    if not body.teams:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="저장할 편성안이 없습니다.")
    if len(json.dumps(body.teams, ensure_ascii=False).encode("utf-8")) > MAX_TEAMS_BYTES:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="편성안이 너무 큽니다.")

    query = db.query(MeetingFormationHistory).filter(MeetingFormationHistory.meeting_id == meeting_id)
    count = query.count()
    title = (body.title or "").strip() or f"편성 {count + 1}"
    user_id = current_user.get("id") if isinstance(current_user, dict) else current_user.id

    row = MeetingFormationHistory(
        meeting_id=meeting_id,
        title=title,
        teams=body.teams,
        created_by=user_id,
        created_at=get_kst_now().replace(tzinfo=None),
    )
    db.add(row)
    db.flush()

    # 최대 개수를 넘으면 오래된 것부터 지운다.
    stale = (
        query.order_by(MeetingFormationHistory.created_at.desc(), MeetingFormationHistory.id.desc())
        .offset(FORMATION_HISTORY_LIMIT)
        .all()
    )
    for old in stale:
        db.delete(old)

    db.commit()
    db.refresh(row)
    return _serialize(row)
