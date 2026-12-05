"""클럽 목록 검색 회귀 테스트 (in-process, 임시 sqlite).

막으려는 버그 (2026-12-05 발견):
    앱 클럽 목록 검색창은 GET /clubs/?search=... 를 보내는데 백엔드가 search 를
    받지 않아 검색어와 상관없이 전체 목록이 나왔다.
"""

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from database import Base, SessionLocal, engine
import models  # noqa: F401
from models import Club, User
from routers.auth import get_current_active_user
from routers.clubs.base import router as clubs_router
from test_social_cancel import _row  # 같은 폴더 (pytest rootdir 기준 sys.path)

USER_ID = 9201
# 테스트 DB 는 한 프로세스에서 공유된다. 다른 파일이 쓰는 작은 id(1 등)와 겹치지 않게 고정한다.


@pytest.fixture(scope="module")
def client():
    Base.metadata.create_all(bind=engine)
    db = SessionLocal()
    if not db.get(User, USER_ID):
        db.add(_row(User, id=USER_ID, realname="검색", nickname="검색", email="s@example.com", status="ACTIVE"))
    if not db.query(Club).filter(Club.name.like("검색테스트%")).count():
        db.add(_row(Club, id=9201, name="검색테스트 강남 골프회", location="서울 강남", status="ACTIVE"))
        db.add(_row(Club, id=9202, name="검색테스트 판교 라운딩", location="성남 분당", description="주말 새벽 라운딩", status="ACTIVE"))
        db.add(_row(Club, id=9203, name="검색테스트 100%_클럽", location="부산", status="ACTIVE"))
    db.commit()
    db.close()

    app = FastAPI()
    app.include_router(clubs_router, prefix="/api/v1")

    def _user():
        session = SessionLocal()
        try:
            return session.get(User, USER_ID)
        finally:
            session.close()

    app.dependency_overrides[get_current_active_user] = _user
    return TestClient(app)


def _names(client, **params):
    res = client.get("/api/v1/clubs/", params={"limit": 50, **params})
    assert res.status_code == 200, res.text
    return {c["name"] for c in res.json()["data"] if c["name"].startswith("검색테스트")}


def test_검색어가_없으면_전부(client):
    assert len(_names(client)) == 3


def test_클럽명으로_찾는다(client):
    assert _names(client, search="판교") == {"검색테스트 판교 라운딩"}


def test_활동지역으로_찾는다(client):
    assert _names(client, search="강남") == {"검색테스트 강남 골프회"}


def test_설명으로_찾는다(client):
    assert _names(client, search="새벽") == {"검색테스트 판교 라운딩"}


def test_퍼센트와_밑줄은_글자_그대로(client):
    assert _names(client, search="%_") == {"검색테스트 100%_클럽"}
