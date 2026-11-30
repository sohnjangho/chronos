"""내보내기 API: 책 미리보기(JSON) · 같은 책의 xlsx 파일 · 인쇄 알림 · 접속 기록(설계 4·8·10절)."""

import io
from datetime import date, datetime
from itertools import pairwise
from urllib.parse import unquote

import pytest
from openpyxl import load_workbook
from sqlalchemy import select

from app.core.model import Relation
from app.programs.export import service
from app.store.activity import ActivityLog
from app.store.tables import User
from tests import schedules
from tests.schedules import make, task

TEXT_TYPES = ("s", "inlineStr")  # 빈 글 칸은 openpyxl 이 inlineStr 로 다시 읽는다


def url(sid: int, end: str) -> str:
    return f"/api/schedules/{sid}/export/{'book/' if end in ('preview', 'file') else ''}{end}"


def shown(c):
    """다시 읽은 칸 → 미리보기 JSON 의 v 꼴(날짜는 ISO 글, 빈 글 칸은 "")."""
    if isinstance(c.value, datetime):
        return c.value.date().isoformat()
    if c.data_type in TEXT_TYPES and c.value is None:
        return ""
    return c.value


def kind(c) -> str:
    if c.data_type in TEXT_TYPES:
        return "text"
    if c.is_date:
        return "date"
    return "blank" if c.value is None else "number"


def fill(c) -> str | None:
    return c.fill.fgColor.rgb[-6:] if c.fill.fill_type == "solid" else None


def _workbook(response):
    assert response.status_code == 200, response.text
    return load_workbook(io.BytesIO(response.content))


def _features(session) -> list[ActivityLog]:
    session.expire_all()
    uid = session.scalar(select(User.id).where(User.login_id == "admin"))
    return list(session.scalars(select(ActivityLog).where(ActivityLog.user_id == uid).order_by(ActivityLog.id)))


def big_schedule(session, n: int) -> int:
    """한 줄로 이은 작업 n 개(근무일 1일씩)."""
    ids = [f"A{i:04d}" for i in range(n)]
    return schedules.store(session, make([task(i, 1) for i in ids], [Relation(a, b) for a, b in pairwise(ids)]))


def test_file_cells_equal_the_preview(client, session, admin, sid):  # spec 10절 첫 줄
    p = client.post(url(sid, "preview"), json={"target": "gantt"}, headers=admin).json()
    wb = _workbook(client.post(url(sid, "file"), json={"target": "gantt", "token": p["token"]}, headers=admin))
    assert [s["name"] for s in p["sheets"]] == wb.sheetnames == ["일정", "선후 관계", "요약"]
    seen = 0
    for s in p["sheets"]:
        ws = wb[s["name"]]
        assert ws.freeze_panes == f"A{s['head_rows'] + 1}"
        for r, row in enumerate(s["rows"], start=1):
            for c, cell in enumerate(row, start=1):
                got = ws.cell(r, c)
                assert (shown(got), kind(got), fill(got), bool(got.font.b)) == (cell["v"], cell["k"], cell["fill"], cell["bold"]), (s["name"], r, c)
                seen += 1
    assert seen > 50


def test_table_file_cells_equal_the_preview(client, admin, sid):
    body = {"target": "table", "options": {"columns": ["id", "name", "od", "es", "status"]}}
    p = client.post(url(sid, "preview"), json=body, headers=admin).json()
    wb = _workbook(client.post(url(sid, "file"), json=body, headers=admin))
    s = p["sheets"][0]
    for r, row in enumerate(s["rows"], start=1):
        for c, cell in enumerate(row, start=1):
            got = wb["일정"].cell(r, c)
            assert (shown(got), kind(got)) == (cell["v"], cell["k"])


@pytest.mark.parametrize("name", ["=1+1", "+82 담당", "-3일 당김", "@현장"])
def test_text_that_looks_like_a_formula_stays_text(client, session, admin, name):  # Review Focus 2
    sid = schedules.store(session, make([task("=A1", 1, name=name)]))
    wb = _workbook(client.post(url(sid, "file"), json={"target": "gantt"}, headers=admin))
    row = next(r for r in wb["일정"].iter_rows(min_row=2) if r[1].value == "=A1")
    assert (row[1].data_type, row[1].value) == ("s", "=A1")
    assert (row[2].data_type, row[2].value) == ("s", name)


def test_dates_are_date_cells_and_numbers_are_numbers(client, admin, sid):
    wb = _workbook(client.post(url(sid, "file"), json={"target": "gantt"}, headers=admin))
    a = next(r for r in wb["일정"].iter_rows(min_row=2) if r[1].value == "A")
    assert (a[3].data_type, a[3].value) == ("n", 3)  # 기간
    assert a[4].is_date and a[4].value == datetime(2027, 3, 1) and a[4].number_format == "yyyy-mm-dd"
    assert a[5].is_date and a[5].value == datetime(2027, 3, 3)
    assert wb["일정"].column_dimensions["C"].width == 30


def test_stale_token_is_refused(client, session, admin, sid):  # Review Focus 1
    p = client.post(url(sid, "preview"), json={"target": "gantt"}, headers=admin).json()
    assert p["token"] == "v1"
    assert client.patch(f"/api/schedules/{sid}/activities/A", json={"progress": 0.5, "base_version": 1}, headers=admin).status_code == 200
    r = client.post(url(sid, "file"), json={"target": "gantt", "token": p["token"]}, headers=admin)
    assert r.status_code == 409 and r.json()["code"] == "export_stale" and r.json()["message"] == service.STALE
    assert client.post(url(sid, "file"), json={"target": "gantt"}, headers=admin).status_code == 200
    assert client.post(url(sid, "file"), json={"target": "gantt", "token": "v2"}, headers=admin).status_code == 200


def test_download_is_logged_once_and_previews_are_not(client, session, admin, sid):
    client.post(url(sid, "preview"), json={"target": "gantt"}, headers=admin)
    client.post(url(sid, "preview"), json={"target": "gantt", "options": {"bar_unit": "day"}}, headers=admin)
    assert client.post(url(sid, "file"), json={"target": "gantt", "token": "v9"}, headers=admin).status_code == 409
    assert client.post(url(sid, "file"), json={"target": "gantt"}, headers=admin).status_code == 200
    rows = _features(session)
    assert [r.feature for r in rows] == ["내보내기 · 간트 · 엑셀"]
    assert (rows[0].schedule_id, rows[0].method, rows[0].status) == (sid, "POST", 200)
    assert rows[0].route == "/api/schedules/{schedule_id}/export/book/file"


def test_printed_is_logged(client, session, admin, sid):
    assert client.post(url(sid, "printed"), json={"target": "cpm"}, headers=admin).status_code == 204
    rows = _features(session)
    assert [r.feature for r in rows] == ["내보내기 · CPM 네트워크 · 인쇄용 PDF"] and rows[0].schedule_id == sid
    assert client.post(url(sid, "printed"), json={"target": "cpm", "format": "xlsx"}, headers=admin).status_code == 422


def test_file_name_header(client, admin, sid, monkeypatch):
    monkeypatch.setattr(service, "today", lambda: date(2027, 7, 16))
    r = client.post(url(sid, "file"), json={"target": "gantt"}, headers=admin)
    assert r.headers["content-type"] == "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
    head = r.headers["content-disposition"]
    assert head.startswith("attachment; filename*=UTF-8''")
    assert unquote(head.split("''", 1)[1]) == "시험 일정_v1_간트_2027-07-16.xlsx"
    p = client.post(url(sid, "preview"), json={"target": "gantt"}, headers=admin).json()
    assert p["file_name"] == "시험 일정_v1_간트_2027-07-16.xlsx"


def test_login_and_missing_schedule(client, admin):
    for end in ("preview", "file", "printed"):
        assert client.post(url(1, end), json={"target": "gantt"}).status_code == 401
        assert client.post(url(9999, end), json={"target": "gantt"}, headers=admin).status_code == 404


def test_unknown_or_no_sheets_are_refused(client, admin, sid):
    for end in ("preview", "file"):
        r = client.post(url(sid, end), json={"target": "gantt", "options": {"sheets": ["일정", "zzz"]}}, headers=admin)
        assert r.status_code == 422 and "zzz" in r.json()["message"]
        r = client.post(url(sid, end), json={"target": "table", "options": {"sheets": []}}, headers=admin)
        assert r.status_code == 422 and r.json()["code"] == "export_sheets"
    ok = client.post(url(sid, "preview"), json={"target": "gantt", "options": {"sheets": ["요약"]}}, headers=admin).json()
    assert [s["name"] for s in ok["sheets"]] == ["요약"]
    assert client.post(url(sid, "preview"), json={"target": "gantt", "zzz": 1}, headers=admin).status_code == 422


def test_two_thousand_activities(client, session, admin):  # Review Focus 4
    sid = big_schedule(session, 2000)
    p = client.post(url(sid, "preview"), json={"target": "gantt", "options": {"bar_unit": "day"}}, headers=admin).json()
    assert len(p["sheets"][0]["rows"]) == 50 and p["sheets"][0]["total_rows"] >= 2001 and len(p["sheets"][0]["rows"][0]) - 11 <= 400
    assert client.post(url(sid, "file"), json={"target": "gantt"}, headers=admin).status_code == 200
