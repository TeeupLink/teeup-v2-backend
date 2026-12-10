"""팀 편성 히스토리 API 테스트 (in-process, 임시 sqlite).

사용설명서: "히스토리 저장 — 이번 결과를 기록으로 남깁니다. 나중에 [편성 히스토리]에서 다시 봅니다".
예전에는 앱 화면 상태에만 있어서 다른 기기·다른 운영진에게 보이지 않았다.
"""

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from database import Base, SessionLocal, engine
import models  # noqa: F401
from models import Club, ClubMembership, Meeting, User
from routers.auth import get_current_active_user
from routers.meetings.formation_history import FORMATION_HISTORY_LIMIT, router
from test_social_cancel import _row

OWNER_ID = 9301      # 모임 개설자
LEADER_ID = 9302     # 클럽 리더 (다른 운영진)
MEMBER_ID = 9303     # 일반 멤버
CLUB_ID = 9301
MEETING_ID = 9301
EMPTY_MEETING_ID = 9302

TEAMS = [[{"id": 1, "nickname": "가"}, {"id": 2, "nickname": "나"}], [{"id": 3, "nickname": "다"}]]

_current = {"id": OWNER_ID}


@pytest.fixture(scope="module")
def client():
    Base.metadata.create_all(bind=engine)
    db = SessionLocal()
    for uid in (OWNER_ID, LEADER_ID, MEMBER_ID):
        if not db.get(User, uid):
            db.add(_row(User, id=uid, realname=f"u{uid}", nickname=f"u{uid}",
                        email=f"u{uid}@example.com", status="ACTIVE"))
    if not db.get(Club, CLUB_ID):
        db.add(_row(Club, id=CLUB_ID, name="편성히스토리 테스트 클럽", status="ACTIVE"))
    db.flush()
    # 멤버십 id 를 고정한다. 자동 번호는 id 를 직접 넣는 다른 테스트와 겹친다.
    for mid, (uid, role) in enumerate(((OWNER_ID, "MEMBER"), (LEADER_ID, "LEADER"), (MEMBER_ID, "MEMBER")), start=93011):
        if not db.get(ClubMembership, mid):
            db.add(_row(ClubMembership, id=mid, club_id=CLUB_ID, user_id=uid, role=role, status="ACTIVE"))
    for mid in (MEETING_ID, EMPTY_MEETING_ID):
        if not db.get(Meeting, mid):
            db.add(_row(Meeting, id=mid, name="편성 테스트 라운딩", meeting_type="ROUND",
                        club_id=CLUB_ID, created_by=OWNER_ID, status="SCHEDULED"))
    db.commit()
    db.close()

    app = FastAPI()
    app.include_router(router, prefix="/api/v1")

    def _user():
        session = SessionLocal()
        try:
            return session.query(User).filter(User.id == _current["id"]).first()
        finally:
            session.close()

    app.dependency_overrides[get_current_active_user] = _user
    return TestClient(app)


@pytest.fixture(autouse=True)
def _as_owner():
    _current["id"] = OWNER_ID
    yield


def _url(mid=MEETING_ID):
    return f"/api/v1/meetings/{mid}/formation-history"


def test_저장하면_다른_운영진도_같은_기록을_본다(client):
    res = client.post(_url(), json={"teams": TEAMS})
    assert res.status_code == 201, res.text
    saved = res.json()
    assert saved["title"] == "편성 1"
    assert saved["teams"] == TEAMS

    _current["id"] = LEADER_ID
    listed = client.get(_url())
    assert listed.status_code == 200, listed.text
    assert [h["id"] for h in listed.json()] == [saved["id"]]
    assert listed.json()[0]["teams"] == TEAMS


def test_최신순이고_제목은_순번으로_붙는다(client):
    client.post(_url(), json={"teams": TEAMS})
    res = client.post(_url(), json={"teams": TEAMS, "title": "  "})
    assert res.json()["title"] == "편성 3"
    titles = [h["title"] for h in client.get(_url()).json()]
    assert titles[:2] == ["편성 3", "편성 2"]


def test_최대_개수를_넘으면_오래된_것부터_지운다(client):
    for _ in range(FORMATION_HISTORY_LIMIT + 2):
        assert client.post(_url(), json={"teams": TEAMS}).status_code == 201
    listed = client.get(_url()).json()
    assert len(listed) == FORMATION_HISTORY_LIMIT
    db = SessionLocal()
    try:
        from models import MeetingFormationHistory
        stored = db.query(MeetingFormationHistory).filter(
            MeetingFormationHistory.meeting_id == MEETING_ID).count()
    finally:
        db.close()
    assert stored == FORMATION_HISTORY_LIMIT


def test_빈_편성안은_저장하지_않는다(client):
    res = client.post(_url(EMPTY_MEETING_ID), json={"teams": []})
    assert res.status_code == 400
    assert client.get(_url(EMPTY_MEETING_ID)).json() == []


def test_일반_멤버는_보지도_저장하지도_못한다(client):
    _current["id"] = MEMBER_ID
    assert client.get(_url()).status_code == 403
    assert client.post(_url(), json={"teams": TEAMS}).status_code == 403


def test_없는_모임은_404(client):
    assert client.get(_url(999999)).status_code == 404
