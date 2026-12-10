"""클럽 정보 수정 권한 + 회원 id 를 Admin.id 로 오인하지 않는지 (in-process, 임시 sqlite).

2026-12-10 운영 점검에서 발견:
    1. 매니저가 PUT /clubs/{id} 로 클럽 설명을 바꿀 수 있었다. 사용설명서는 클럽 정보 수정을
       리더만 하게 한다 (모임 설정 = 정산 기능 사용 여부는 리더·매니저).
    2. 앱 API 여러 곳이 `Admin.id == current_user.id` 로 관리자를 판단했다. 회원과 관리자는
       번호 공간이 달라서, 관리자와 번호가 같은 일반 회원이 관리자로 통과했다.
"""

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from database import Base, SessionLocal, engine
import models  # noqa: F401
from models import Admin, Club, ClubMembership, User
from routers.auth import get_current_active_user, get_current_user
from routers.clubs.base import router as clubs_router
from routers.terms import router as terms_router
from routers.users import router as users_router
from test_social_cancel import _row

CLUB_ID = 9401
LEADER_ID = 9401
MANAGER_ID = 9402
MEMBER_ID = 9403
# 이 회원과 같은 번호의 관리자를 만든다. 예전 코드는 이 회원을 관리자로 봤다.
COLLIDING_ID = 9404
OTHER_USER_ID = 9405

_current = {"id": LEADER_ID}


@pytest.fixture(scope="module")
def client():
    Base.metadata.create_all(bind=engine)
    db = SessionLocal()
    for uid in (LEADER_ID, MANAGER_ID, MEMBER_ID, COLLIDING_ID, OTHER_USER_ID):
        if not db.get(User, uid):
            db.add(_row(User, id=uid, realname=f"u{uid}", nickname=f"u{uid}",
                        email=f"u{uid}@example.com", status="ACTIVE",
                        terms_agreement=True, privacy_policy=True, privacy_collection=True))
    if not db.get(Admin, COLLIDING_ID):
        db.add(_row(Admin, id=COLLIDING_ID, email="admin9404@example.com", name="관리자", status="ACTIVE"))
    if not db.get(Club, CLUB_ID):
        db.add(_row(Club, id=CLUB_ID, name="권한테스트 클럽", description="원래 설명", status="ACTIVE"))
    db.flush()
    # 멤버십 id 를 고정한다. 자동 번호는 id 를 직접 넣는 다른 테스트와 겹친다.
    for mid, (uid, role) in enumerate(((LEADER_ID, "LEADER"), (MANAGER_ID, "MANAGER"),
                                       (MEMBER_ID, "MEMBER"), (COLLIDING_ID, "MEMBER")), start=94011):
        if not db.get(ClubMembership, mid):
            db.add(_row(ClubMembership, id=mid, club_id=CLUB_ID, user_id=uid, role=role, status="ACTIVE"))
    db.commit()
    db.close()

    app = FastAPI()
    app.include_router(clubs_router, prefix="/api/v1")
    app.include_router(users_router, prefix="/api/v1")
    app.include_router(terms_router, prefix="/api/v1")

    def _user():
        session = SessionLocal()
        try:
            return session.query(User).filter(User.id == _current["id"]).first()
        finally:
            session.close()

    app.dependency_overrides[get_current_active_user] = _user
    app.dependency_overrides[get_current_user] = _user
    return TestClient(app, headers={"X-Client-Type": "ios"})


def _as(uid):
    _current["id"] = uid


def _description():
    db = SessionLocal()
    try:
        return db.get(Club, CLUB_ID).description
    finally:
        db.close()


def test_리더는_클럽_정보를_수정한다(client):
    _as(LEADER_ID)
    res = client.put(f"/api/v1/clubs/{CLUB_ID}", json={"description": "리더가 바꾼 설명"})
    assert res.status_code == 200, res.text
    assert _description() == "리더가 바꾼 설명"


def test_매니저는_클럽_정보를_못_바꾼다(client):
    before = _description()
    _as(MANAGER_ID)
    res = client.put(f"/api/v1/clubs/{CLUB_ID}", json={"description": "x"})
    assert res.status_code == 403, res.text
    assert _description() == before


def test_매니저도_모임_설정은_바꾼다(client):
    _as(MANAGER_ID)
    res = client.put(f"/api/v1/clubs/{CLUB_ID}", json={"settlement_enabled": False})
    assert res.status_code == 200, res.text


def test_모임_설정에_다른_값을_섞으면_리더만(client):
    _as(MANAGER_ID)
    res = client.put(f"/api/v1/clubs/{CLUB_ID}", json={"settlement_enabled": True, "name": "몰래 바꾼 이름"})
    assert res.status_code == 403, res.text


def test_일반_멤버는_둘_다_못_한다(client):
    _as(MEMBER_ID)
    assert client.put(f"/api/v1/clubs/{CLUB_ID}", json={"description": "x"}).status_code == 403
    assert client.put(f"/api/v1/clubs/{CLUB_ID}", json={"settlement_enabled": True}).status_code == 403


def test_관리자와_번호가_같은_회원도_클럽을_못_바꾼다(client):
    before = _description()
    _as(COLLIDING_ID)
    res = client.put(f"/api/v1/clubs/{CLUB_ID}", json={"description": "x"})
    assert res.status_code == 403, res.text
    assert _description() == before


def test_관리자와_번호가_같은_회원도_남의_핸디캡을_못_바꾼다(client):
    _as(COLLIDING_ID)
    res = client.put(f"/api/v1/users/{OTHER_USER_ID}/handicap", json={"handicap": 10})
    assert res.status_code == 403, res.text


def test_관리자와_번호가_같은_회원도_남의_스코어_기록을_못_본다(client):
    _as(COLLIDING_ID)
    assert client.get(f"/api/v1/users/{OTHER_USER_ID}/score-history").status_code == 403
    assert client.get(f"/api/v1/users/{OTHER_USER_ID}/last-meeting-result").status_code == 403


def test_약관_관리는_관리자_토큰_없이는_막힌다(client):
    _as(COLLIDING_ID)
    assert client.get("/api/v1/terms/").status_code in (401, 403)
    assert client.post("/api/v1/terms/", json={"type": "TERMS_OF_SERVICE", "title": "x", "content": "x"}).status_code in (401, 403)
