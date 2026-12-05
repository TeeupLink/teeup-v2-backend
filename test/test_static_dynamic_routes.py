"""정적 서빙이 expo-router 동적 경로 파일을 찾는지 본다.

막으려는 버그 (2026-12-05 확인):
    /notices/3 같은 주소에 notices/[noticeId].html 이 있는데도 index.html 을 줘서
    서버 HTML(랜딩)과 클라이언트 화면(공지 상세)이 달라 React #418 이 났다.
"""

from pathlib import Path

import pytest

from static_serving import HostStaticFiles


@pytest.fixture
def root(tmp_path: Path) -> Path:
    files = [
        "index.html",
        "faq.html",
        "notices.html",
        "notices/[noticeId].html",
        "clubs/[clubId].html",
        "clubs/applications.html",
        "clubs/[clubId]/notices/[noticeId].html",
        "clubs/[clubId]/fees/[feeId]/index.html",
        "docs/[...slug].html",
    ]
    for f in files:
        p = tmp_path / f
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(f)
    return tmp_path.resolve()


def _rel(root, url):
    app = HostStaticFiles(app=None, client_dir=str(root), admin_dir="")
    found = app._resolve(root, url)
    return found.relative_to(root).as_posix() if found else None


@pytest.mark.parametrize("url, expected", [
    ("/", "index.html"),
    ("/faq", "faq.html"),
    ("/notices", "notices.html"),
    ("/notices/3", "notices/[noticeId].html"),
    ("/notices/3/", "notices/[noticeId].html"),
    ("/clubs/7", "clubs/[clubId].html"),
    ("/clubs/applications", "clubs/applications.html"),  # 고정 이름이 대괄호보다 먼저
    ("/clubs/7/notices/2", "clubs/[clubId]/notices/[noticeId].html"),
    ("/clubs/7/fees/1", "clubs/[clubId]/fees/[feeId]/index.html"),
    ("/docs/a", "docs/[...slug].html"),
    ("/없는/주소/깊이", "index.html"),
])
def test_resolve(root, url, expected):
    assert _rel(root, url) == expected


def test_루트_밖으로_못_나간다(root):
    assert _rel(root, "/../../etc/passwd") in (None, "index.html")
