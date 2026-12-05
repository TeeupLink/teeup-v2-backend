"""소셜 모임 취소 API 회귀 테스트 (in-process, 임시 sqlite).

막으려는 버그 (2026-12-05 발견):
    앱은 POST /socials/{id}/cancel 에 사유를 JSON 본문 {"reason": ...} 으로 보낸다
    (teeup-v2-reactnative src/lib/api/api.js cancelSocial, 라운딩 취소와 같은 모양).
    그런데 백엔드는 reason 을 필수 쿼리 파라미터로만 받아서 앱의 모임 취소가 전부 422 였다.
"""

import datetime as dt

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import Boolean, Date, DateTime, Enum as SAEnum, Integer, String, Text
from sqlalchemy.sql.sqltypes import Numeric

from database import Base, SessionLocal, engine
import models  # noqa: F401  (모든 모델을 Base.metadata 에 등록)
from models import Meeting, User
from routers.auth import get_current_user_allow_both
from routers.meetings.types.socials import router as socials_router

OWNER_ID = 9101
OTHER_ID = 9102
BASE_MEETING_ID = 9100


def _dummy(column):
    t = column.type
    if isinstance(t, SAEnum):
        return list(t.enums)[0]
    if isinstance(t, Boolean):
        return False
    if isinstance(t, (Integer, Numeric)):
        return 0
    if isinstance(t, DateTime):
        return dt.datetime(2026, 1, 1, 9, 0)
    if isinstance(t, Date):
        return dt.date(2026, 1, 1)
    if isinstance(t, (String, Text)):
        return "x"
    return None


def _row(model, **values):
    kwargs = {}
    for column in model.__table__.columns:
        if column.name in values:
            kwargs[column.name] = values[column.name]
        elif (
            not column.nullable
            and column.default is None
            and column.server_default is None
            and not column.primary_key
        ):
            kwargs[column.name] = _dummy(column)
    return model(**kwargs)


_current = {"id": OWNER_ID}
_next_id = [BASE_MEETING_ID]


@pytest.fixture(scope="module")
def client():
    Base.metadata.create_all(bind=engine)
    db = SessionLocal()
    for uid in (OWNER_ID, OTHER_ID):
        if not db.get(User, uid):
            db.add(_row(User, id=uid, realname=f"u{uid}", nickname=f"u{uid}",
                        email=f"u{uid}@example.com", status="ACTIVE"))
    db.commit()
    db.close()

    app = FastAPI()
    app.include_router(socials_router, prefix="/api/v1")

    def _user():
        session = SessionLocal()
        try:
            return session.query(User).filter(User.id == _current["id"]).first()
        finally:
            session.close()

    app.dependency_overrides[get_current_user_allow_both] = _user
    return TestClient(app)


def _new_social(status="SCHEDULED"):
    _next_id[0] += 1
    mid = _next_id[0]
    db = SessionLocal()
    db.add(_row(Meeting, id=mid, name="테스트모임", meeting_type="SOCIAL",
                created_by=OWNER_ID, status=status))
    db.commit()
    db.close()
    return mid


def _meeting(mid):
    db = SessionLocal()
    try:
        m = db.get(Meeting, mid)
        return str(getattr(m.status, "value", m.status)), m.cancel_reason
    finally:
        db.close()


@pytest.fixture(autouse=True)
def _as_owner():
    _current["id"] = OWNER_ID
    yield


def test_앱처럼_본문으로_사유를_보내면_취소된다(client):
    mid = _new_social()
    res = client.post(f"/api/v1/socials/{mid}/cancel", json={"reason": "개설자에 의한 취소"})
    assert res.status_code == 200, res.text
    assert _meeting(mid) == ("CANCELED", "개설자에 의한 취소")


def test_예전처럼_쿼리로_보내도_된다(client):
    mid = _new_social()
    res = client.post(f"/api/v1/socials/{mid}/cancel", params={"reason": "쿼리 사유"})
    assert res.status_code == 200, res.text
    assert _meeting(mid) == ("CANCELED", "쿼리 사유")


def test_사유가_없으면_기본_사유로_취소된다(client):
    mid = _new_social()
    res = client.post(f"/api/v1/socials/{mid}/cancel")
    assert res.status_code == 200, res.text
    assert _meeting(mid) == ("CANCELED", "개설자에 의한 모임 취소")


def test_개설자가_아니면_403(client):
    mid = _new_social()
    _current["id"] = OTHER_ID
    res = client.post(f"/api/v1/socials/{mid}/cancel", json={"reason": "x"})
    assert res.status_code == 403, res.text
    assert _meeting(mid)[0] != "CANCELED"
