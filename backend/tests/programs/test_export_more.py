"""공정률·비교·초안 책(설계 4절) · 초안의 일정 보기 자료 · 초안 내보내기 길(초안을 볼 수 있는 사람만)."""

import io
from dataclasses import replace
from datetime import UTC, date, datetime
from urllib.parse import unquote

import pytest
from openpyxl import load_workbook
from sqlalchemy import select

from app.agent import context
from app.core.model import Relation
from app.core.progress import half_up
from app.harness.assemble import prepare_stored
from app.programs.drafts.service import SAVED_MESSAGE, draft_stamp
from app.programs.export import service
from app.security.passwords import hash_password
from app.security.tokens import issue_token
from app.store import drafts, scenarios
from app.store.activity import ActivityLog
from app.store.schedules import get_record, load
from app.store.tables import ScheduleDraft, User
from app.store.view import plan_of, run, view_data, view_from, view_of
from tests import schedules
from tests.helpers import auth
from tests.programs.test_draft_review_api import (
    _same_chat_draft,
    _user_id,
    imported,
    make_draft,
)
from tests.programs.test_export_api import _same_cells
from tests.programs.test_progress_api import _plan, _save, _with
from tests.schedules import make, task


@pytest.fixture
def field(session) -> dict[str, str]:
    row = User(login_id="site1", name="현장", role="field", password_hash=hash_password("field-pass"))
    session.add(row)
    session.commit()
    return auth(issue_token(row.id))


def draft_url(d: int, end: str) -> str:
    return f"/api/drafts/{d}/export/{'book/' if end in ('preview', 'file') else ''}{end}"


def book_url(sid: int, end: str) -> str:
    return f"/api/schedules/{sid}/export/book/{end}"


def _workbook(response):
    assert response.status_code == 200, response.text
    return load_workbook(io.BytesIO(response.content))


def _sheet(p: dict, name: str) -> list[list]:
    """미리보기의 시트 하나 → 칸 값의 줄들."""
    [s] = [s for s in p["sheets"] if s["name"] == name]
    return [[c["v"] for c in r] for r in s["rows"]]


def _facts(rows: list[list]) -> dict:
    """「요약」의 항목 | 값 줄 → {항목: 값}(빈 줄에서 멈춘다)."""
    out = {}
    for r in rows[rows.index(["항목", "값"]) + 1:]:
        if not r:
            break
        out[r[0]] = r[1]
    return out


# ---- store/view.py: view_of 를 둘로 가름 ----


def test_view_of_is_unchanged(session, sid):
    """view_from 은 head(일정 줄의 칸)를 받아 같은 dict 를 만든다 — view_of·view_data 는 그대로."""
    schedule, conditions, n = load(session, sid)
    ready = prepare_stored(schedule, conditions)
    cpm = run(ready)
    plan = plan_of(session, sid, n, cpm)
    record = get_record(session, sid)
    head = {"id": record.id, "name": record.name, "domain": record.domain, "level": record.level,
            "weight_mode": record.weight_mode}
    expected = view_of(session, sid, n, schedule, ready, cpm, plan)
    assert {k: expected[k] for k in (*head, "version", "finish", "plan_finish")} == {
        "id": sid, "name": "시험 일정", "domain": "construction", "level": "L3", "weight_mode": "duration",
        "version": 1, "finish": date(2027, 3, 5), "plan_finish": date(2027, 3, 5)}
    assert [(a["id"], a["es"], a["ef"], a["weight"]) for a in expected["activities"]] == [
        ("A", date(2027, 3, 1), date(2027, 3, 3), 0.6), ("B", date(2027, 3, 4), date(2027, 3, 5), 0.4)]
    # head 만 바꾸면 head 에서 오는 칸(이름·가중치 방식과 그 방식으로 센 가중치·빠진 가중치 수)만 달라진다
    other = view_from({**head, "name": "다른 이름", "weight_mode": "manual"}, n, schedule, ready, cpm, plan)
    assert {k for k in expected if other[k] != expected[k]} == {"name", "weight_mode", "activities", "summary"}
    assert view_data(session, sid) == expected


# ---- 초안 ----


def test_draft_view_has_the_review_dates(client, session, admin):
    """한 벌의 자료 — 검토 창의 날짜와 같다(뺀 작업 하나)."""
    d = make_draft(session)
    assert client.put(f"/api/drafts/{d}/review", json={"removed": ["X"]}, headers=admin).status_code == 200
    review = client.get(f"/api/drafts/{d}/review", headers=admin).json()
    res = client.get(draft_url(d, "view"), headers=admin)
    assert res.status_code == 200, res.text
    view = res.json()
    kept = {r["id"]: (r["start"], r["finish"]) for r in review["rows"] if not r["removed"]}
    assert {a["id"]: (a["es"], a["ef"]) for a in view["activities"]} == kept
    assert (view["id"], view["version"], view["name"], view["weight_mode"], view["plan_finish"]) == (
        0, 0, f"초안 #{d}", "duration", None)
    assert view["finish"] == review["summary"]["finish"]


def test_draft_view_has_the_turned_on_proposal_and_pin(client, session, admin):
    """켠 제안 작업·못 박은 날짜도 검토 계산 그대로."""
    d = imported(session)
    body = {"activities_on": ["P1"], "start_pins": {"C": "2027-03-29"}}
    assert client.put(f"/api/drafts/{d}/review", json=body, headers=admin).status_code == 200
    review = client.get(f"/api/drafts/{d}/review", headers=admin).json()
    view = client.get(draft_url(d, "view"), headers=admin).json()
    kept = {r["id"]: (r["start"], r["finish"]) for r in review["rows"] if not r["removed"]}
    assert "P1" in kept
    assert {a["id"]: (a["es"], a["ef"]) for a in view["activities"]} == kept


def test_draft_summary_is_the_review_summary(client, session, admin):
    """결과 카드·검토 창이 보이는 완료일·작업 수·크리티컬 수와 책의 「요약」이 같다."""
    d = make_draft(session)
    client.put(f"/api/drafts/{d}/review", json={"removed": ["X"], "start_pins": {"B": "2027-03-15"}}, headers=admin)
    summary = client.get(f"/api/drafts/{d}/review", headers=admin).json()["summary"]
    p = client.post(draft_url(d, "preview"), json={"target": "gantt"}, headers=admin).json()
    facts = _facts(_sheet(p, "요약"))
    assert (facts["완료일"], facts["작업 수"], facts["크리티컬 수"]) == (
        summary["finish"], summary["count"], summary["critical"])


def test_draft_book_is_stamped(client, session, admin):
    d = make_draft(session)
    stamp = draft_stamp(drafts.get_draft(session, d))
    assert stamp.startswith("초안 · 저장 전 · ")
    p = client.post(draft_url(d, "preview"), json={"target": "gantt"}, headers=admin)
    assert p.status_code == 200, p.text
    p = p.json()
    assert [s["name"] for s in p["sheets"]] == ["일정", "선후 관계", "요약"]
    for name in ("일정", "요약"):
        assert _sheet(p, name)[0] == [stamp]
    assert "초안" in p["file_name"].split("_") and "_v0_" not in p["file_name"]
    assert _facts(_sheet(p, "요약"))["버전"] == "초안"  # 초안은 버전이 없다(0 이 아니라)
    assert "더 새 초안이 있습니다" not in p["notes"]
    f = client.post(draft_url(d, "file"), json={"target": "table", "token": p["token"]}, headers=admin)  # target 은 무시
    wb = _workbook(f)
    assert _same_cells(p, wb) > 20
    assert "초안" in unquote(f.headers["content-disposition"].split("''", 1)[1]).split("_")


def test_stale_draft_book_says_a_newer_draft_exists(client, session, admin):
    """같은 대화에 더 새 초안이 있으면 「요약」과 책 알림에 한 줄 — 막지는 않는다."""
    d = make_draft(session)
    newest = _same_chat_draft(session, d)
    p = client.post(draft_url(d, "preview"), json={"target": "gantt"}, headers=admin)
    assert p.status_code == 200, p.text
    p = p.json()
    assert "더 새 초안이 있습니다" in p["notes"]
    summary = _sheet(p, "요약")
    assert summary[:2] == [[draft_stamp(drafts.get_draft(session, d))], ["더 새 초안이 있습니다"]]
    assert ["더 새 초안이 있습니다"] not in _sheet(p, "일정")
    f = client.post(draft_url(d, "file"), json={"target": "gantt", "token": p["token"]}, headers=admin)
    _same_cells(p, _workbook(f))
    assert "더 새 초안이 있습니다" not in client.post(draft_url(newest, "preview"), json={"target": "gantt"}, headers=admin).json()["notes"]


def test_draft_unknown_sheet_names_are_422(client, session, admin):
    d = make_draft(session)
    for sheets in (["zzz"], []):
        r = client.post(draft_url(d, "preview"), json={"target": "gantt", "options": {"sheets": sheets}}, headers=admin)
        assert r.status_code == 422 and r.json()["code"] == "export_sheets", r.text


def test_draft_stamp_is_seoul_time():
    row = ScheduleDraft(created_at=datetime(2026, 11, 30, 5, 20, tzinfo=UTC))
    assert draft_stamp(row) == "초안 · 저장 전 · 2026-11-30 14:20"
    row = ScheduleDraft(created_at=datetime(2026, 11, 30, 5, 20))  # SQLite 가 돌려주는 시간대 없는 UTC
    assert draft_stamp(row) == "초안 · 저장 전 · 2026-11-30 14:20"


def test_draft_file_is_refused_after_the_review_changed(client, session, admin):  # Review Focus 1
    d = make_draft(session)
    p = client.post(draft_url(d, "preview"), json={"target": "gantt"}, headers=admin).json()
    assert client.put(f"/api/drafts/{d}/review", json={"removed": ["X"]}, headers=admin).status_code == 200
    r = client.post(draft_url(d, "file"), json={"target": "gantt", "token": p["token"]}, headers=admin)
    assert r.status_code == 409 and r.json()["code"] == "export_stale" and r.json()["message"] == service.STALE
    again = client.post(draft_url(d, "preview"), json={"target": "gantt"}, headers=admin).json()["token"]
    assert again != p["token"]
    assert client.post(draft_url(d, "file"), json={"target": "gantt", "token": again}, headers=admin).status_code == 200


def test_saved_draft_is_409(client, session, admin):
    d = make_draft(session)
    sid = schedules.store(session, make([task("A", 1)]))
    row = drafts.get_draft(session, d)
    row.used_at, row.schedule_id = datetime.now(UTC), sid
    session.commit()
    for res in (client.get(draft_url(d, "view"), headers=admin),
                client.post(draft_url(d, "preview"), json={"target": "gantt"}, headers=admin),
                client.post(draft_url(d, "file"), json={"target": "gantt"}, headers=admin),
                client.post(draft_url(d, "printed"), json={"target": "draft"}, headers=admin)):
        assert res.status_code == 409, res.text
        assert (res.json()["code"], res.json()["message"]) == ("draft_saved", SAVED_MESSAGE)


def test_other_users_draft_is_404_and_field_is_403(client, session, user, admin, field):
    mine = make_draft(session, owner_id=_user_id(session, "user1"))
    others = make_draft(session, owner_id=_user_id(session, "admin"))

    def calls(d: int, who: dict) -> list:
        return [client.get(draft_url(d, "view"), headers=who),
                client.post(draft_url(d, "preview"), json={"target": "gantt"}, headers=who),
                client.post(draft_url(d, "file"), json={"target": "gantt"}, headers=who),
                client.post(draft_url(d, "printed"), json={"target": "draft"}, headers=who)]

    assert [r.status_code for r in calls(mine, user)] == [200, 200, 200, 204]
    for d in (others, 999):
        for res in calls(d, user):
            assert res.status_code == 404 and res.json()["message"] == "초안을 찾을 수 없습니다."
    for res in calls(mine, field):
        assert res.status_code == 403
    assert [r.status_code for r in calls(others, admin)] == [200, 200, 200, 204]  # 관리자는 남의 초안도


def test_draft_download_and_print_are_logged(client, session, admin):
    d = make_draft(session)
    client.post(draft_url(d, "preview"), json={"target": "gantt"}, headers=admin)
    assert client.post(draft_url(d, "file"), json={"target": "gantt"}, headers=admin).status_code == 200
    assert client.post(draft_url(d, "printed"), json={"target": "gantt"}, headers=admin).status_code == 204
    session.expire_all()
    uid = session.scalar(select(User.id).where(User.login_id == "admin"))
    rows = list(session.scalars(select(ActivityLog).where(ActivityLog.user_id == uid).order_by(ActivityLog.id)))
    assert [(r.feature, r.route, r.schedule_id) for r in rows] == [
        ("내보내기 · 초안 · 엑셀", "/api/drafts/{draft_id}/export/book/file", None),
        ("내보내기 · 초안 · 인쇄용 PDF", "/api/drafts/{draft_id}/export/printed", None),
    ]


def test_schedule_print_of_a_draft_is_refused(client, admin, sid):
    """일정 길의 /printed 는 초안을 받지 않는다 — 초안은 초안 길(초안을 볼 수 있는 사람만)."""
    r = client.post(f"/api/schedules/{sid}/export/printed", json={"target": "draft"}, headers=admin)
    assert r.status_code == 422 and r.json()["code"] == "export_target"


# ---- 공정률 ----


def test_progress_book_rows(client, session, admin):
    plan = _plan()
    sid = schedules.store(session, plan)
    _save(session, sid, _with(plan, date(2027, 3, 3), actual_start=date(2027, 3, 1), progress=0.2, rd=4), 1)
    out = client.get(f"/api/schedules/{sid}/progress", headers=admin).json()
    p = client.post(book_url(sid, "preview"), json={"target": "progress"}, headers=admin)
    assert p.status_code == 200, p.text
    p = p.json()
    assert [s["name"] for s in p["sheets"]] == ["진도율", "요약"]
    rows = _sheet(p, "진도율")
    assert rows[0] == ["기간", "계획 누계(%)", "실적 누계(%)", "차이(%p)"]
    assert len(rows) == len(out["curve"]) + 1
    for r, c in zip(rows[1:], out["curve"], strict=True):
        assert r[:3] == [c["date"], c["plan_cum"], c["actual_cum"]]
        if c["actual_cum"] is None:
            assert r[3] is None
        else:
            assert r[3] == half_up(c["actual_cum"] - c["plan_cum"], 1)
    assert any(r[2] is not None for r in rows[1:]) and any(r[2] is None for r in rows[1:])
    facts = _facts(_sheet(p, "요약"))
    assert facts == {"일정 이름": "시험 일정", "버전": 2, "기준일": "2027-03-03", "단위": "주", "가중치 방식": "기간 비례",
                     "계획(%)": out["plan_now"], "실적(%)": out["actual_now"], "차이(%p)": out["gap"]}
    month = client.post(book_url(sid, "preview"), json={"target": "progress", "unit": "month"}, headers=admin).json()
    assert _facts(_sheet(month, "요약"))["단위"] == "월"
    f = client.post(book_url(sid, "file"), json={"target": "progress", "token": p["token"]}, headers=admin)
    _same_cells(p, _workbook(f))
    assert unquote(f.headers["content-disposition"].split("''", 1)[1]) == "시험 일정_v2_진도율_2027-03-03.xlsx"


def test_progress_book_marks_an_assumed_data_date(client, admin, sid, monkeypatch):
    """Data Date 가 없어 오늘로 센 기준일은 화면처럼 「오늘로 가정」을 붙인다."""
    monkeypatch.setattr(context, "today", lambda: date(2027, 3, 3))
    p = client.post(book_url(sid, "preview"), json={"target": "progress"}, headers=admin).json()
    assert _facts(_sheet(p, "요약"))["기준일"] == "2027-03-03 (오늘로 가정)"


# ---- 비교 ----


def _wider_copy(session, sid: int) -> int:
    """복사본: D 의 기간 3 → 6. A(2) → B(4) → C(2), A → D → C — D 가 크리티컬이 되고 C 가 밀린다."""
    current, stored, n = load(session, sid)
    wider = replace(current, activities=tuple(replace(a, od=6) if a.id == "D" else a for a in current.activities))
    row = scenarios.create(session, schedule_id=sid, base_version=n, name="D 늘림", source="shorten", schedule=wider,
                           conditions=stored, moves=[], created_by="김하늘")
    session.commit()
    return row.id


def test_compare_book_lists_changed_dates_and_critical_changes(client, session, admin):
    """날짜가 달라졌거나 크리티컬이 바뀐 줄 — 날짜는 그대로이고 크리티컬에서 빠진 B 도 있다(첫 줄이 그 뜻)."""
    s = make([task("A", 2), task("B", 4), task("C", 2), task("D", 3)],
             [Relation("A", "B"), Relation("B", "C"), Relation("A", "D"), Relation("D", "C")])
    sid = schedules.store(session, s)
    copy = _wider_copy(session, sid)
    body = {"target": "compare", "base": "current", "other": f"s:{copy}"}
    out = client.get(f"/api/schedules/{sid}/compare?base=current&other=s:{copy}", headers=admin).json()
    cells = {r["activity_id"]: r for r in out["rows"]}
    assert (cells["D"]["base"]["critical"], cells["D"]["other"]["critical"]) == (False, True)  # RowCell 의 critical
    p = client.post(book_url(sid, "preview"), json=body, headers=admin)
    assert p.status_code == 200, p.text
    p = p.json()
    assert [s["name"] for s in p["sheets"]] == ["달라진 작업", "요약"]
    rows = _sheet(p, "달라진 작업")
    assert rows[0] == ["날짜나 크리티컬이 달라진 작업"]
    assert rows[1] == ["ID", "작업", "기준 시작", "기준 종료", "견줄 시작", "견줄 종료", "시작 차이(일)", "종료 차이(일)",
                       "바뀜", "크리티컬 바뀜"]
    by_id = {r[0]: r for r in rows[2:]}
    assert list(by_id) == ["B", "C", "D"]  # 기준 차례, A(날짜·크리티컬 그대로)만 빠짐
    b, c, d = cells["B"], cells["C"], cells["D"]
    assert (b["change"], b["base"]["critical"], b["other"]["critical"]) == ("same", True, False)
    assert by_id["B"][2:] == [b["base"]["start"], b["base"]["finish"], b["other"]["start"], b["other"]["finish"],
                              0, 0, "같음", "크리티컬에서 빠짐"]
    assert by_id["D"] == ["D", "작업 D", d["base"]["start"], d["base"]["finish"], d["other"]["start"],
                          d["other"]["finish"], d["start_delta"], d["finish_delta"], "밀림", "크리티컬이 됨"]
    assert by_id["C"][6:] == [c["start_delta"], c["finish_delta"], "밀림", ""]
    assert (by_id["C"][6], by_id["C"][7]) == (2, 2)
    facts = _facts(_sheet(p, "요약"))
    assert out["finish_delta"] == 2
    assert facts == {"기준 안": out["base"]["label"], "기준 완료일": out["base"]["finish"],
                     "견줄 안": out["other"]["label"], "견줄 완료일": out["other"]["finish"],
                     "완료일 차이(근무일)": out["finish_delta"]}
    f = client.post(book_url(sid, "file"), json={**body, "token": p["token"]}, headers=admin)
    _same_cells(p, _workbook(f))


def test_compare_needs_the_other_side(client, admin, sid):
    r = client.post(book_url(sid, "preview"), json={"target": "compare"}, headers=admin)
    assert r.status_code == 422 and r.json()["code"] == "export_other"
    r = client.post(book_url(sid, "preview"), json={"target": "compare", "other": "s:999"}, headers=admin)
    assert r.status_code == 422 and r.json()["code"] == "invalid_ref"


def test_unknown_sheet_names_are_422_for_the_new_books(client, admin, sid):
    for target in ("progress", "compare"):
        body = {"target": target, "other": "plan", "options": {"sheets": ["일정"]}}
        r = client.post(book_url(sid, "preview"), json=body, headers=admin)
        assert r.status_code == 422 and r.json()["code"] == "export_sheets", (target, r.text)


def test_draft_preview_lists_all_sheet_names(client, session, admin):  # 화면의 시트 고르기(Task 10)
    d = make_draft(session)
    p = client.post(draft_url(d, "preview"), json={"target": "gantt", "options": {"sheets": ["선후 관계"]}}, headers=admin).json()
    assert [s["name"] for s in p["sheets"]] == ["선후 관계"]
    assert p["all_sheets"] == ["일정", "선후 관계", "요약"]


def test_a_draft_book_of_one_sheet_with_a_typed_name_is_still_stamped(client, session, admin):
    """최종 검토 B-M3: 「선후 관계」만 고르고 파일 이름을 직접 적어도 시트 첫 줄에 초안 표시가 남는다."""
    d = make_draft(session)
    body = {"target": "gantt", "options": {"sheets": ["선후 관계"], "file_name": "공정표"}}
    p = client.post(draft_url(d, "preview"), json=body, headers=admin).json()
    assert _sheet(p, "선후 관계")[0] == [draft_stamp(drafts.get_draft(session, d))]
