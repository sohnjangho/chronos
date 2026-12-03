"""원본 양식 미리보기·파일 API · 대상×형식의 켜짐/꺼짐과 까닭(설계 2·6·10절)."""

import hashlib
import io
import zipfile
from dataclasses import replace
from datetime import UTC, date, datetime

import pytest
from openpyxl import load_workbook
from openpyxl.worksheet.formula import ArrayFormula
from openpyxl.worksheet.table import Table
from sqlalchemy import select

from app.core.model import Activity, Relation
from app.files import xlsx_patch
from app.programs.drafts.service import SAVED_MESSAGE
from app.programs.export import original, service
from app.programs.export.original import (
    BARS_ONLY,
    CPM_PDF_ONLY,
    DRAFT_ELSEWHERE,
    DRAFT_ONLY,
    FILE_CHANGED,
    FILE_GONE,
    NO_LINK,
    NO_TABLE,
    NO_XLSX,
    NOT_FOR_TARGET,
    NOT_IMPORTED,
    WORD_REPORT_ONLY,
)
from app.store import drafts
from app.store import files as files_store
from app.store.activity import ActivityLog
from app.store.files import raw_path
from app.store.sources import save_source
from app.store.tables import FileRow, User
from tests import crafted_zips, schedules
from tests.export_kit import EXPORT, linked
from tests.fixtures.export.make import FORM, SHEET, form, schedule
from tests.import_files import put_data
from tests.programs.test_draft_review_api import make_draft

# 마일스톤 창 Task 5: 여덟째 대상 「마일스톤」을 맨 끝에 더함
TARGETS = ["gantt", "table", "cpm", "progress", "report", "compare", "draft", "milestones"]
FORMATS = ["xlsx", "pdf", "original", "docx"]
TABLE_META = {"read_by": "file", "method": "표에서 읽음 · 머리줄 3행", "held": [], "promised": False, "cells": {}}


def url(sid: int, end: str) -> str:
    return f"/api/schedules/{sid}/export/{end}"


def durl(d: int, end: str) -> str:
    return f"/api/drafts/{d}/export/{end}"


def shown(c) -> str:
    """다시 읽은 칸 → 고칠 목록의 new 꼴(날짜는 ISO, 수는 글)."""
    if isinstance(c.value, datetime):
        return c.value.date().isoformat()
    return "" if c.value is None else str(c.value)


def _admin(session) -> User:
    return session.scalars(select(User).where(User.login_id == "admin")).one()


def _changed(od: dict[str, int] | None = None, added: tuple[Activity, ...] = ()):
    """FORM 일정에서 기간을 바꾸고(od) 작업을 더한(added — 8 뒤에 잇는다) 일정."""
    base = schedule()
    acts = tuple(replace(a, od=(od or {}).get(a.id, a.od)) for a in base.activities) + added
    return replace(base, activities=acts, relations=base.relations + tuple(Relation("8", a.id) for a in added))


def _linked_sid(session, name: str = "form.xlsx", sched=None, origin_change=lambda o: o):
    """name 원본에 이어진 일정(sched, 기본은 파일과 같은 FORM 일정) → (일정 id, 연결)."""
    _, origin, _ = linked(session, name)
    origin = origin_change(origin)
    sid = schedules.store(session, sched or schedule())
    assert save_source(session, sid, origin.to_json())
    session.commit()
    return sid, origin


def _saved_draft(session, sid: int, imported: dict | None) -> int:
    """일정 sid 로 저장된 초안(검토 칸 import = imported)."""
    d = make_draft(session)
    row = drafts.get_draft(session, d)
    row.review_json = {**drafts.review_of(row), "import": imported}
    row.schedule_id, row.used_at = sid, datetime.now(UTC)
    session.commit()
    return d


def _options(client, admin, sid: int) -> dict:
    r = client.get(url(sid, "options"), headers=admin)
    assert r.status_code == 200, r.text
    return r.json()


def _formats(body: dict, target: str) -> dict:
    [t] = [t for t in body["targets"] if t["target"] == target]
    return t["formats"]


def _preview(client, admin, sid: int, **body) -> dict:
    r = client.post(url(sid, "original/preview"), json=body, headers=admin)
    assert r.status_code == 200, r.text
    return r.json()


def _unavailable(r, reason: str) -> bool:
    return r.status_code == 409 and r.json()["code"] == "export_unavailable" and r.json()["message"] == reason


# ── 켜짐/꺼짐과 까닭 ─────────────────────────────────────────────────────────────


def _case(session, case: str) -> int:
    if case == "generated":
        return schedules.store(session, schedule())
    if case == "picture":
        sid = schedules.store(session, schedule())
        _saved_draft(session, sid, {**TABLE_META, "read_by": "llm", "method": "사진 판독", "source": None})
        return sid
    if case == "old_table_import":  # 이 기능 전: source 열쇠가 없다
        sid = schedules.store(session, schedule())
        _saved_draft(session, sid, TABLE_META)
        return sid
    sid, origin = _linked_sid(session, origin_change=(
        lambda o: replace(o, columns={**o.columns, "start": None, "finish": None, "duration": None}))
        if case == "bars_only" else lambda o: o)
    if case == "purged":
        files_store.purge(session, session.scalars(select(FileRow.id).where(FileRow.sha256 == origin.sha256)).one())
    return sid


@pytest.mark.parametrize("case, reason", [("generated", NOT_IMPORTED), ("picture", NO_TABLE), ("old_table_import", NO_LINK),
                                          ("purged", FILE_GONE), ("bars_only", BARS_ONLY)])
def test_original_is_off_with_its_reason(client, session, admin, case, reason):  # spec 10절 · Review Focus 5
    sid = _case(session, case)
    body = _options(client, admin, sid)
    for target in ("gantt", "table"):
        assert _formats(body, target)["original"] == {"on": False, "reason": reason}
        assert _formats(body, target)["xlsx"] == {"on": True, "reason": None}
    assert body["source"] is None
    r = client.post(url(sid, "original/preview"), json={}, headers=admin)
    assert _unavailable(r, reason)
    assert _unavailable(client.post(url(sid, "original/file"), json={}, headers=admin), reason)


def test_old_table_import_without_method_is_no_table(client, session, admin):
    """이 기능 전의 초안인데 읽은 길이 표가 아니면 덮어 적을 원본 표가 없다."""
    sid = schedules.store(session, schedule())
    _saved_draft(session, sid, {**TABLE_META, "method": "PDF 판독"})
    assert _formats(_options(client, admin, sid), "gantt")["original"]["reason"] == NO_TABLE


# 마일스톤 창 Task 5: 여덟째 대상 「마일스톤」(묶음 「진행·보고」, 엑셀·PDF 만)을 맨 끝에 더함
def test_static_matrix(client, session, admin, sid):
    body = _options(client, admin, sid)
    assert [t["target"] for t in body["targets"]] == TARGETS
    assert [t["group"] for t in body["targets"]] == ["일정"] * 3 + ["진행·보고"] * 2 + ["검토"] * 2 + ["진행·보고"]
    assert [t["label"] for t in body["targets"]] == ["간트", "스케줄표", "CPM 네트워크", "진도율", "보고서", "비교", "초안", "마일스톤"]
    assert all(list(t["formats"]) == FORMATS for t in body["targets"])
    on = {t["target"]: [f for f, s in t["formats"].items() if s["on"]] for t in body["targets"]}
    assert on == {"gantt": ["xlsx", "pdf"], "table": ["xlsx", "pdf"], "cpm": ["pdf"], "progress": ["xlsx", "pdf"],
                  "report": ["pdf", "docx"], "compare": ["xlsx", "pdf"], "draft": [], "milestones": ["xlsx", "pdf"]}
    reasons = {t["target"]: {f: s["reason"] for f, s in t["formats"].items() if not s["on"]} for t in body["targets"]}
    assert reasons["cpm"] == {"xlsx": CPM_PDF_ONLY, "original": CPM_PDF_ONLY, "docx": CPM_PDF_ONLY}
    assert reasons["report"] == {"xlsx": NO_XLSX.format("보고서"), "original": NOT_FOR_TARGET}
    assert reasons["progress"] == reasons["compare"] == {"original": NOT_FOR_TARGET, "docx": WORD_REPORT_ONLY}
    assert reasons["gantt"] == {"original": NOT_IMPORTED, "docx": WORD_REPORT_ONLY}
    assert reasons["draft"] == dict.fromkeys(FORMATS, DRAFT_ELSEWHERE)
    # 마일스톤 위젯 Task 2: 꺼진 까닭의 이름은 「마일스톤 추적」(용어 표 2)
    assert reasons["milestones"] == dict.fromkeys(("original", "docx"), "마일스톤 추적은 엑셀·PDF 로 냅니다")
    assert (body["schedule_id"], body["draft_id"], body["name"], body["version"], body["activities"]) == (sid, None, "시험 일정", 1, 2)


def test_linked_schedule_is_on_with_its_source(client, session, admin):
    sid, _ = _linked_sid(session)
    body = _options(client, admin, sid)
    for target in ("gantt", "table"):
        assert _formats(body, target)["original"] == {"on": True, "reason": None}
    assert _formats(body, "draft")["original"]["reason"] == DRAFT_ELSEWHERE
    assert body["source"] == {"file_name": "form.xlsx", "sheet": SHEET}
    assert body["activities"] == len(FORM)


def test_hidden_file_still_works(client, session, admin):
    sid, origin = _linked_sid(session)
    fid = session.scalars(select(FileRow.id).where(FileRow.sha256 == origin.sha256)).one()
    files_store.soft_delete(session, fid, _admin(session))
    assert _formats(_options(client, admin, sid), "gantt")["original"]["on"]
    assert _preview(client, admin, sid)["counts"]["changed"] == 0


def test_purged_then_uploaded_again_works(client, session, admin):
    sid, origin = _linked_sid(session)
    fid = session.scalars(select(FileRow.id).where(FileRow.sha256 == origin.sha256)).one()
    files_store.purge(session, fid)
    assert _formats(_options(client, admin, sid), "gantt")["original"]["reason"] == FILE_GONE
    put_data(session, (EXPORT / "form.csv").read_bytes(), "form.csv")  # 그 사이 다른 파일 — 다시 올린 줄의 id 가 달라진다
    raw = (EXPORT / "form.xlsx").read_bytes()
    again = put_data(session, raw, "form.xlsx")
    assert again != fid and hashlib.sha256(raw).hexdigest() == origin.sha256
    assert _formats(_options(client, admin, sid), "gantt")["original"] == {"on": True, "reason": None}
    assert _preview(client, admin, sid)["file_name"].startswith("form_ChronOS_")


def test_changed_raw_file_is_409(client, session, admin):
    sid, origin = _linked_sid(session)
    raw_path(origin.sha256).write_bytes((EXPORT / "form_footer.xlsx").read_bytes())
    assert _formats(_options(client, admin, sid), "gantt")["original"] == {"on": False, "reason": FILE_CHANGED}
    assert _unavailable(client.post(url(sid, "original/preview"), json={}, headers=admin), FILE_CHANGED)
    assert _unavailable(client.post(url(sid, "original/file"), json={}, headers=admin), FILE_CHANGED)


def test_a_package_that_cannot_be_patched_is_off_with_the_patch_reason(client, session, admin):
    """꾸러미 자체를 고칠 수 없으면(여기선 zip 이 아님) 오류가 아니라 꺼짐 + 까닭."""
    from app.files.xlsx_patch import UNREADABLE

    fid = put_data(session, b"not a zip at all", "broken.xlsx")
    sha = session.get(FileRow, fid).sha256
    sid, _ = _linked_sid(session, origin_change=lambda o: replace(o, file_id=fid, sha256=sha))
    assert _formats(_options(client, admin, sid), "gantt")["original"] == {"on": False, "reason": UNREADABLE}
    assert _unavailable(client.post(url(sid, "original/preview"), json={}, headers=admin), UNREADABLE)  # 같은 까닭
    assert _unavailable(client.post(url(sid, "original/file"), json={}, headers=admin), UNREADABLE)


# ── 미리보기와 파일: 한 벌의 자료 ───────────────────────────────────────────────────

LONGER = _changed({"1": 7, "2": 9}, (Activity("9", "준공 청소", "task", "0", 2),))


def test_preview_shape(client, session, admin, monkeypatch):
    monkeypatch.setattr(service, "today", lambda: date(2027, 7, 16))
    sid, _ = _linked_sid(session, sched=LONGER)
    p = _preview(client, admin, sid)
    assert p["file_name"] == "form_ChronOS_2027-07-16.xlsx" and original.DRAFT_NOTE not in p["notes"]
    assert (p["sheet"], p["sheets"], p["width"]) == (SHEET, ["표지", SHEET, "공종별 집계"], 8)
    assert [r["n"] for r in p["rows"]] == list(range(1, 13))  # 1~11행 + 덧붙는 12행
    assert p["rows"][2]["cells"][:3] == ["No", "공종", "세부 작업"]
    assert p["rows"][11]["cells"][2] == "준공 청소" and len(p["rows"][11]["cells"]) == 8
    assert p["merges"] == [[1, 1, 1, 8]]
    assert p["appended"] == [{"row": 12, "activity_id": "9", "name": "준공 청소"}]
    assert (p["not_appended"], p["missing"]) == ([], [])
    f4 = next(e for e in p["edits"] if (e["row"], e["col"]) == (4, 6))
    assert {k: f4[k] for k in ("field", "kind", "old", "new", "activity_id", "name")} == {
        "field": "duration", "kind": "change", "old": "5", "new": "7", "activity_id": "1", "name": "가설 울타리 설치"}
    assert p["counts"]["appended"] == 1 and p["counts"]["changed"] == sum(e["kind"] == "change" for e in p["edits"])
    assert p["summary"].startswith(f"날짜·기간 칸 {p['counts']['changed']}개 바뀜")


def test_file_follows_the_preview(client, session, admin):  # 한 벌의 자료
    sid, origin = _linked_sid(session, sched=LONGER)
    p = _preview(client, admin, sid)
    r = client.post(url(sid, "original/file"), json={"token": p["token"]}, headers=admin)
    assert r.status_code == 200, r.text
    assert r.headers["content-type"] == "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
    wb = load_workbook(io.BytesIO(r.content))
    written = [e for e in p["edits"] if e["kind"] in ("change", "append")]
    assert len(written) >= 5
    for e in written:
        assert shown(wb[p["sheet"]].cell(e["row"], e["col"])) == e["new"], e
    before = load_workbook(io.BytesIO(raw_path(origin.sha256).read_bytes()))
    touched = {(e["row"], e["col"]) for e in written}
    for row in before[SHEET].iter_rows():
        for c in row:
            if (c.row, c.column) not in touched:
                assert wb[SHEET].cell(c.row, c.column).value == c.value
    assert hashlib.sha256(raw_path(origin.sha256).read_bytes()).hexdigest() == origin.sha256  # 원본은 그대로


def test_other_sheet_is_shown_without_edits(client, session, admin):
    sid, _ = _linked_sid(session, sched=LONGER)
    whole = _preview(client, admin, sid)
    p = _preview(client, admin, sid, sheet="공종별 집계")
    assert p["sheet"] == "공종별 집계" and p["sheets"] == whole["sheets"]
    assert p["rows"][0] == {"n": 1, "cells": ["공종", "작업 수"]}
    assert (p["edits"], p["appended"], p["not_appended"], p["missing"]) == ([], [], [], [])
    assert (p["token"], p["counts"], p["summary"]) == (whole["token"], whole["counts"], whole["summary"])
    r = client.post(url(sid, "original/preview"), json={"sheet": "없는 시트"}, headers=admin)
    assert r.status_code == 422 and r.json()["code"] == "export_sheets"


def test_csv_source_downloads_csv(client, session, admin):
    sid, _ = _linked_sid(session, "form.csv", sched=_changed({"1": 7}))
    p = _preview(client, admin, sid)
    assert (p["sheet"], p["sheets"]) == (None, [])
    assert p["file_name"].startswith("form_ChronOS_") and p["file_name"].endswith(".csv")
    f4 = next(e for e in p["edits"] if (e["row"], e["col"]) == (4, 6))
    assert (f4["old"], f4["new"]) == ("5일", "7일")
    r = client.post(url(sid, "original/file"), json={"token": p["token"]}, headers=admin)
    assert r.status_code == 200 and r.headers["content-type"].startswith("text/csv")
    lines = r.content.decode("cp949").split("\r\n")
    assert lines[3].split(",")[5] == "7일"
    again = client.post(url(sid, "original/file"), json={}, headers=admin)  # token 없이도 된다(책 길과 같음)
    assert again.status_code == 200 and again.content == r.content
    r = client.post(url(sid, "original/preview"), json={"sheet": "Sheet1"}, headers=admin)  # CSV 에는 시트가 없다
    assert r.status_code == 422 and r.json()["code"] == "export_sheets"


def test_csv_preview_shows_the_quote_written_before_a_formula_like_text(client, session, admin):
    """CSV 사본은 수식처럼 보이는 글 앞에 「'」를 붙인다 — 미리보기의 새 값도 파일에 적히는 글 그대로(최종 검토 B-M2)."""
    sid, _ = _linked_sid(session, "form.csv", sched=_changed(added=(Activity("9", "=1+1", "task", "0", 2),)))
    p = _preview(client, admin, sid)
    name = next(e for e in p["edits"] if e["kind"] == "append" and e["field"] == "name")
    assert name["new"] == "'=1+1"
    r = client.post(url(sid, "original/file"), json={"token": p["token"]}, headers=admin)
    assert r.status_code == 200
    row = r.content.decode("cp949").split("\r\n")[name["row"] - 1].split(",")
    assert row[name["col"] - 1] == name["new"]


def test_tsv_source_downloads_tab_separated_values(client, session, admin):
    """.tsv 원본의 사본은 text/tab-separated-values(최종 검토 B-M6)."""
    import csv

    rows = list(csv.reader(io.StringIO((EXPORT / "form.csv").read_bytes().decode("cp949"))))
    out = io.StringIO()
    csv.writer(out, delimiter="\t", lineterminator="\r\n").writerows(rows)
    fid = put_data(session, out.getvalue().encode("cp949"), "form.csv")  # 시험 도우미는 .tsv 를 모른다 — 이름만 바꾼다
    row = session.get(FileRow, fid)
    row.name, row.ext = "form.tsv", "tsv"
    session.commit()
    sha = row.sha256
    sid, _ = _linked_sid(session, "form.csv", sched=_changed({"1": 7}),
                         origin_change=lambda o: replace(o, file_id=fid, sha256=sha))
    p = _preview(client, admin, sid)
    assert p["file_name"].endswith(".tsv")
    r = client.post(url(sid, "original/file"), json={"token": p["token"]}, headers=admin)
    assert r.status_code == 200 and r.headers["content-type"].startswith("text/tab-separated-values")
    assert r.content.decode("cp949").split("\r\n")[3].split("\t")[5] == "7일"


def test_stale_token_is_409_and_download_is_logged(client, session, admin):  # Review Focus 1
    sid, _ = _linked_sid(session)
    p = _preview(client, admin, sid, target="table")
    assert client.patch(f"/api/schedules/{sid}/activities/1", json={"od": 6, "base_version": 1}, headers=admin).status_code == 200
    r = client.post(url(sid, "original/file"), json={"target": "table", "token": p["token"]}, headers=admin)
    assert r.status_code == 409 and r.json()["code"] == "export_stale" and r.json()["message"] == service.STALE
    assert service.STALE == "미리보기와 내용이 달라졌습니다 — 다시 불러옵니다."  # 일정이 바뀌었다고 단정하지 않는다
    again = _preview(client, admin, sid, target="table")
    assert again["token"] != p["token"] and again["counts"]["changed"] >= 2
    assert client.post(url(sid, "original/file"), json={"target": "table", "token": again["token"]}, headers=admin).status_code == 200
    session.expire_all()
    logs = list(session.scalars(select(ActivityLog).where(ActivityLog.user_id == _admin(session).id)
                                .where(ActivityLog.feature.like("내보내기%"))))
    assert [x.feature for x in logs] == ["내보내기 · 스케줄표 · 원본 양식"]
    assert (logs[0].schedule_id, logs[0].route) == (sid, "/api/schedules/{schedule_id}/export/original/file")


def test_schedule_route_refuses_the_draft_target(client, session, admin):
    sid, _ = _linked_sid(session)
    r = client.post(url(sid, "original/preview"), json={"target": "draft"}, headers=admin)
    assert r.status_code == 422 and r.json()["code"] == "export_target"


def test_all_rows_missing_still_previews(client, session, admin):  # Review Focus 5
    other = replace(schedule(), activities=tuple(replace(a, id=f"X{a.id}") for a in schedule().activities),
                    relations=tuple(replace(r, pred=f"X{r.pred}", succ=f"X{r.succ}") for r in schedule().relations))
    sid, _ = _linked_sid(session, sched=other)
    p = _preview(client, admin, sid, options={"append": False})
    assert p["counts"] == {"changed": 0, "appended": 0, "missing": 8, "formula": 0, "kept": 0, "not_appended": 0}
    assert [m["row"] for m in p["missing"]] == list(range(4, 12))
    assert p["missing"][0]["name"] == "가설 울타리 설치"
    assert client.post(url(sid, "original/file"), json={"token": p["token"], "options": {"append": False}},
                       headers=admin).status_code == 200


# ── 쓸 수 없는 칸은 미리보기 때부터 「그대로 둠」 ───────────────────────────────────


def _put_workbook(session, wb, name: str) -> tuple[int, str]:
    out = io.BytesIO()
    wb.save(out)
    fid = put_data(session, out.getvalue(), name)
    return fid, session.get(FileRow, fid).sha256


def test_a_cell_under_an_array_formula_is_kept_and_the_file_still_downloads(client, session, admin):
    wb = form()
    wb[SHEET]["E4"] = ArrayFormula("E4:E5", "=D4:D5+F4:F5-1")  # E5(2번 완료)는 배열의 딸린 칸
    fid, sha = _put_workbook(session, wb, "array.xlsx")
    sid, _ = _linked_sid(session, sched=_changed({"2": 9}),
                         origin_change=lambda o: replace(o, file_id=fid, sha256=sha))
    p = _preview(client, admin, sid)
    e5 = next(e for e in p["edits"] if (e["row"], e["col"]) == (5, 5))
    assert (e5["kind"], e5["new"], e5["note"]) == ("kept", "", original.BLOCKED)
    assert original.BLOCKED_NOTE.format(1) in p["notes"]
    r = client.post(url(sid, "original/file"), json={"token": p["token"]}, headers=admin)
    assert r.status_code == 200, r.text
    got = load_workbook(io.BytesIO(r.content))[SHEET]
    assert got["E5"].value == wb[SHEET]["E5"].value and shown(got["F5"]) == "9"


def test_a_yearless_cell_kept_under_an_array_formula_drops_its_year_note(client, session, admin):
    """재검토 N-2: 연도 없는 칸이 「그대로 둠」으로 옮겨지면(배열 수식의 딸린 칸) 그 칸의 연도 알림 줄도 빠진다."""
    from tests.fixtures.export.make import dates

    ef = dates()["2"][1]
    wb = form()
    wb[SHEET]["E4"] = ArrayFormula("E4:E5", "=D4:D5+F4:F5-1")
    wb[SHEET]["E5"] = f"{ef.month}/{ef.day}"  # 2번 완료 — 연도 없는 글, 배열의 딸린 칸
    fid, sha = _put_workbook(session, wb, "array_md.xlsx")
    sid, _ = _linked_sid(session, sched=_changed({"2": 300}),  # 완료가 이듬해로
                         origin_change=lambda o: replace(o, file_id=fid, sha256=sha))
    p = _preview(client, admin, sid)
    e5 = next(e for e in p["edits"] if (e["row"], e["col"]) == (5, 5))
    assert (e5["kind"], e5["note"]) == ("kept", original.BLOCKED)
    assert not [n for n in p["notes"] if "연도가 없는 꼴" in n], p["notes"]


def test_appending_below_an_excel_table_says_so(client, session, admin):
    wb = form()
    wb[SHEET].add_table(Table(displayName="공정표", ref="A3:H11"))
    fid, sha = _put_workbook(session, wb, "table.xlsx")
    sid, origin = _linked_sid(session, sched=LONGER, origin_change=lambda o: replace(o, file_id=fid, sha256=sha))
    assert original.TABLE_NOTE in _preview(client, admin, sid)["notes"]
    sid2 = schedules.store(session, _changed({"1": 7}))
    assert save_source(session, sid2, origin.to_json())
    session.commit()
    assert original.TABLE_NOTE not in _preview(client, admin, sid2)["notes"]  # 덧붙임이 없으면 말하지 않는다


def test_a_name_the_csv_encoding_cannot_hold_is_not_appended(client, session, admin):
    """이름을 원본 인코딩으로 적을 수 없는 작업은 덧붙이지 않는다(이름 빈 줄을 만들지 않는다) — 다음 작업이 그 자리에."""
    added = (Activity("9", "청소 🧹", "task", "0", 2), Activity("10", "준공 검사", "task", "0", 1))
    sid, _ = _linked_sid(session, "form.csv", sched=_changed(added=added))
    p = _preview(client, admin, sid)
    assert p["appended"] == [{"row": 12, "activity_id": "10", "name": "준공 검사"}]
    assert p["not_appended"] == [{"activity_id": "9", "name": "청소 🧹"}]
    assert original.ENCODING_NOT_APPENDED.format("CP949", 1) in p["notes"]
    assert not any(e["activity_id"] == "9" for e in p["edits"])
    r = client.post(url(sid, "original/file"), json={"token": p["token"]}, headers=admin)
    assert r.status_code == 200
    lines = r.content.decode("cp949").split("\r\n")
    assert lines[11].split(",")[:3] == ["10", "", "준공 검사"] and lines[12] == ""


def test_an_id_the_csv_encoding_cannot_hold_is_kept(client, session, admin):
    sid, _ = _linked_sid(session, "form.csv", sched=_changed(added=(Activity("🧹9", "준공 청소", "task", "0", 2),)))
    p = _preview(client, admin, sid)
    cell = next(e for e in p["edits"] if e["field"] == "id")
    assert (cell["kind"], cell["note"]) == ("kept", original.ENCODING_KEPT.format("CP949"))
    assert original.BLOCKED_NOTE.format(1) in p["notes"]
    r = client.post(url(sid, "original/file"), json={"token": p["token"]}, headers=admin)
    assert r.status_code == 200
    assert r.content.decode("cp949").split("\r\n")[11].split(",")[:3] == ["", "", "준공 청소"]


# ── 초안 길 ────────────────────────────────────────────────────────────────────


def _imported_draft(session, sched=None) -> int:
    """FORM 원본에 이어진, 저장 전 가져온 초안."""
    _, origin, _ = linked(session)
    d = make_draft(session, schedule=sched or schedule())
    row = drafts.get_draft(session, d)
    row.review_json = {**drafts.review_of(row), "import": {**TABLE_META, "source": origin.to_json()}}
    session.commit()
    return d


def test_imported_draft_route(client, session, admin):
    d = _imported_draft(session, LONGER)
    r = client.get(durl(d, "options"), headers=admin)
    assert r.status_code == 200, r.text
    body = r.json()
    assert (body["schedule_id"], body["draft_id"], body["version"], body["activities"]) == (None, d, None, 9)
    on = {t["target"]: [f for f, s in t["formats"].items() if s["on"]] for t in body["targets"]}
    assert on == {t: ["xlsx", "pdf", "original"] if t == "draft" else [] for t in TARGETS}
    assert _formats(body, "gantt")["xlsx"]["reason"] == DRAFT_ONLY
    assert _formats(body, "draft")["docx"]["reason"] == WORD_REPORT_ONLY
    assert body["source"] == {"file_name": "form.xlsx", "sheet": SHEET}
    p = client.post(durl(d, "original/preview"), json={}, headers=admin).json()
    assert len(p["rows"]) == 12 and p["appended"][0]["activity_id"] == "9"
    assert "_ChronOS_초안_" in p["file_name"] and p["notes"][0] == original.DRAFT_NOTE  # 저장 전 초안임을 밝힌다
    f = client.post(durl(d, "original/file"), json={"token": p["token"]}, headers=admin)
    assert f.status_code == 200 and "_ChronOS_%EC%B4%88%EC%95%88_" in f.headers["content-disposition"]
    session.expire_all()
    logs = list(session.scalars(select(ActivityLog).where(ActivityLog.feature.like("내보내기%"))))
    assert [(x.feature, x.schedule_id) for x in logs] == [("내보내기 · 초안 · 원본 양식", None)]


def test_draft_without_import_is_not_imported(client, session, admin):
    d = make_draft(session)
    body = client.get(durl(d, "options"), headers=admin).json()
    assert _formats(body, "draft")["original"] == {"on": False, "reason": NOT_IMPORTED}
    assert _formats(body, "draft")["xlsx"]["on"]


def test_saved_draft_is_all_off_and_its_original_is_409(client, session, admin):
    d = _imported_draft(session)
    drafts.get_draft(session, d).used_at = datetime.now(UTC)
    session.commit()
    body = client.get(durl(d, "options"), headers=admin).json()
    assert all(s == {"on": False, "reason": SAVED_MESSAGE} for t in body["targets"] for s in t["formats"].values())
    r = client.post(durl(d, "original/preview"), json={}, headers=admin)
    assert r.status_code == 409 and r.json()["code"] == "draft_saved"


def test_other_users_draft_is_404(client, session, admin, user):
    d = _imported_draft(session)
    for end in ("options", "original/preview", "original/file"):
        r = (client.get if end == "options" else client.post)(durl(d, end), **({} if end == "options" else {"json": {}}),
                                                               headers=user)
        assert r.status_code == 404, end


def test_any_signed_in_user_can_read_the_schedule_options(client, session, user, sid):
    assert client.get(url(sid, "options"), headers=user).status_code == 200
    assert client.get(url(sid, "options")).status_code == 401
    assert client.get(url(99999, "options"), headers=user).status_code == 404


def test_a_draft_that_cannot_be_computed_still_answers_options(client, session, admin):
    d = _imported_draft(session)
    row = drafts.get_draft(session, d)
    row.review_json = {**drafts.review_of(row), "edits": {"removed": ["ZZ"]}}  # 없는 작업 — 검토 계산 422
    session.commit()
    r = client.get(durl(d, "options"), headers=admin)
    assert r.status_code == 200, r.text
    body = r.json()
    assert all(s == {"on": False, "reason": original.DRAFT_BROKEN} for t in body["targets"] for s in t["formats"].values())
    assert body["activities"] == len(FORM) and body["source"] is None


# ── 미리보기 상한(줄·열·글) · 숨긴 시트 ──────────────────────────────────────────────


def test_a_formula_filled_column_keeps_the_preview_small(client, session, admin):
    """작업 줄 아래로 수식을 100,000줄 채우고 먼 열(GL)에 글 하나 — 미리보기는 상한 안, 고칠 목록은 그대로."""
    wb = form()
    ws = wb[SHEET]
    for n in range(2, 100_001):
        ws.cell(n, 9, f'=IF(A{n}="","",A{n})')
    ws["GL1"] = "먼 칸"
    ws["A50000"] = "메모"
    fid, sha = _put_workbook(session, wb, "tall.xlsx")
    sid, _ = _linked_sid(session, sched=_changed({"1": 7}), origin_change=lambda o: replace(o, file_id=fid, sha256=sha))
    r = client.post(url(sid, "original/preview"), json={}, headers=admin)
    assert r.status_code == 200, r.text
    p = r.json()
    assert len(r.content) < 60_000, len(r.content)
    assert len(p["rows"]) <= 11 + original.MARGIN and p["width"] == original.MAX_COLS
    assert all(len(row["cells"]) == original.MAX_COLS for row in p["rows"])
    assert original.CUT_NOTE.format(f"1줄·{194 - original.MAX_COLS}열") in p["notes"]
    f4 = next(e for e in p["edits"] if (e["row"], e["col"]) == (4, 6))
    assert (f4["kind"], f4["old"], f4["new"]) == ("change", "5", "7")
    assert p["counts"]["changed"] == sum(e["kind"] == "change" for e in p["edits"]) >= 2
    f = client.post(url(sid, "original/file"), json={"token": p["token"]}, headers=admin)
    assert f.status_code == 200
    got = load_workbook(io.BytesIO(f.content), read_only=True)[SHEET]
    assert next(got.iter_rows(min_row=4, max_row=4, min_col=6, max_col=6, values_only=True))[0] == 7


def test_long_cell_text_is_cut_in_the_preview(client, session, admin):
    wb = form()
    wb[SHEET]["H4"] = "가" * 500
    fid, sha = _put_workbook(session, wb, "long.xlsx")
    sid, _ = _linked_sid(session, origin_change=lambda o: replace(o, file_id=fid, sha256=sha))
    cell = _preview(client, admin, sid)["rows"][3]["cells"][7]
    assert len(cell) == original.MAX_TEXT and cell.endswith("…")


def test_a_long_other_sheet_and_hidden_sheets(client, session, admin):
    """다른 시트가 2,000줄을 넘어도 409 가 아니라 앞 200줄 + 알림. 엑셀에서 숨긴 시트는 탭에 없다."""
    wb = form()
    big = wb.create_sheet("큰 시트")
    for n in range(1, 2_501):
        big.append([n, f"줄 {n}"])
    for name, state in (("숨김", "hidden"), ("아주 숨김", "veryHidden")):
        wb.create_sheet(name).sheet_state = state
    fid, sha = _put_workbook(session, wb, "many.xlsx")
    sid, _ = _linked_sid(session, origin_change=lambda o: replace(o, file_id=fid, sha256=sha))
    whole = _preview(client, admin, sid)
    assert whole["sheets"] == ["표지", SHEET, "공종별 집계", "큰 시트"]
    assert original.HIDDEN_NOTE.format(2) in whole["notes"]
    p = _preview(client, admin, sid, sheet="큰 시트")
    assert [r["n"] for r in p["rows"]] == list(range(1, original.OTHER_ROWS + 1))
    assert p["rows"][-1]["cells"] == ["200", "줄 200"]
    # 다른 시트는 앞 200줄·60열만 읽는다(최종 검토 B-I1) — 정확한 줄 수를 세지 않는 알림
    assert original.OTHER_CUT_NOTE in p["notes"]
    r = client.post(url(sid, "original/preview"), json={"sheet": "숨김"}, headers=admin)
    assert r.status_code == 422 and r.json()["code"] == "export_sheets"


def test_a_wide_and_tall_other_sheet_is_read_only_up_to_the_preview_bounds(client, session, admin):
    """줄마다 먼 열(XFD)에 칸이 있는 2만 줄 다른 시트 — 앞 200줄·60열만 읽어 1초 안, 알림은 수를 세지 않는다(최종 검토 B-I1)."""
    import time

    wb = form()
    far = wb.create_sheet("넓은 시트")
    for n in range(1, 20_001):
        far.cell(n, 1, f"줄 {n}")
        far.cell(n, 16_384, "끝")
    fid, sha = _put_workbook(session, wb, "wide.xlsx")
    sid, _ = _linked_sid(session, origin_change=lambda o: replace(o, file_id=fid, sha256=sha))
    started = time.perf_counter()
    width, rows, _, cut = original._other(raw_path(sha), raw_path(sha).read_bytes(), "넓은 시트")
    assert time.perf_counter() - started < 1.0
    assert (width, len(rows), rows[-1]["cells"][0]) == (1, original.OTHER_ROWS, "줄 200")
    assert cut == original.OTHER_CUT_NOTE == "앞 200줄 · 60열까지만 보입니다"
    p = _preview(client, admin, sid, sheet="넓은 시트")
    assert original.OTHER_CUT_NOTE in p["notes"] and len(p["rows"]) == original.OTHER_ROWS


def test_a_small_other_sheet_has_no_cut_note(client, session, admin):
    sid, _ = _linked_sid(session, sched=LONGER)
    p = _preview(client, admin, sid, sheet="공종별 집계")
    assert original.OTHER_CUT_NOTE not in p["notes"]


# ── 자료 시작 줄(화면의 「바뀐 줄만 보기」가 그 위 줄을 머리로 남긴다) ─────────────────────────────


def test_data_start_of_the_linked_sheet_csv_and_other_tab(client, session, admin):
    sid, _ = _linked_sid(session, sched=LONGER)
    assert _preview(client, admin, sid)["data_start"] == 4  # 머리 3행 · 작업 4행부터
    assert _preview(client, admin, sid, sheet="표지")["data_start"] is None  # 다른 시트 탭은 이 옵션을 쓰지 않는다
    sid, _ = _linked_sid(session, "form.csv", sched=_changed({"1": 7}))
    assert _preview(client, admin, sid)["data_start"] == 4


def test_data_start_of_the_real_form_is_its_layout(client, session, admin):
    """실측 양식(머리 5·6행 · 묶음 제목 7행 · 첫 작업 8행) → 7."""
    from app.files.schedule_import import convert, read_grid, table_from
    from tests.import_files import REAL_LAYOUT, REAL_PLAN, put_fixture

    got = convert(table_from(read_grid(session, put_fixture(session, "real_form.xlsx"), None), REAL_LAYOUT), REAL_PLAN)
    sid = schedules.store(session, schedules.make([schedules.task(r.id, 1) for r in got.rows]))
    assert save_source(session, sid, got.origin.to_json())
    session.commit()
    assert _preview(client, admin, sid)["data_start"] == 7


@pytest.mark.parametrize("top, start", [(1, 2), (2, 3)])  # 첫 줄 머리 표 · 1행이 빈 파일(기본 읽는 법 — 가져오기는 첫 내용 줄을 머리로)
def test_data_start_with_the_default_layout(client, session, admin, top, start):
    from openpyxl import Workbook

    from app.files.schedule_import import Layout, Origin
    from tests.export_kit import COLUMNS

    wb = Workbook()  # 날짜는 일정의 것과 달라도 된다(바뀌는 칸만 생긴다)
    ws = wb.active
    ws.title = SHEET
    for col, text in enumerate(["No", "공종", "세부 작업", "착수", "완료", "일수"], start=1):
        ws.cell(top, col, text)
    for k, (i, trade, name, od, _, _) in enumerate(FORM, start=top + 1):
        ws.cell(k, 1, i), ws.cell(k, 2, trade), ws.cell(k, 3, name), ws.cell(k, 4, "2027-03-02"), ws.cell(k, 5, "2027-03-09")
        ws.cell(k, 6, od)
    buf = io.BytesIO()
    wb.save(buf)
    fid = put_data(session, buf.getvalue(), "top.xlsx")
    row = session.get(FileRow, fid)
    origin = Origin(fid, row.sha256, "sheet", SHEET, Layout(sheet=SHEET).model_dump(mode="json"), dict(COLUMNS),
                    {r[0]: top + 1 + k for k, r in enumerate(FORM)}, top + len(FORM), "day", 6)
    sid = schedules.store(session, schedule())
    assert save_source(session, sid, origin.to_json())
    session.commit()
    assert _preview(client, admin, sid)["data_start"] == start


# ── 받은 꾸러미 막기(업로드 보강): 원본이 수상한 꾸러미면 꺼짐 + 까닭(500 아님) ─────────────────────────────────


@pytest.mark.parametrize("crafted", [
    lambda raw: crafted_zips.rebuilt(raw, {"xl/worksheets/sheet2.xml": zipfile.ZIP_BZIP2}),
    lambda raw: crafted_zips.rebuilt(raw, change={"xl/workbook.xml": crafted_zips.with_dtd(
        crafted_zips.part(raw, "xl/workbook.xml"))}),
])
def test_crafted_original_is_off_with_the_unreadable_reason(client, session, admin, tmp_path, crafted):
    path = tmp_path / "form.xlsx"
    path.write_bytes(crafted((EXPORT / "form.xlsx").read_bytes()))
    sid, _ = _linked_sid(session, name=str(path))  # EXPORT / 절대 경로 = 그 경로
    with crafted_zips.within():
        body = _options(client, admin, sid)
        assert _formats(body, "gantt")["original"] == {"on": False, "reason": xlsx_patch.UNREADABLE}
        assert _unavailable(client.post(url(sid, "original/preview"), json={}, headers=admin), xlsx_patch.UNREADABLE)
        assert _unavailable(client.post(url(sid, "original/file"), json={}, headers=admin), xlsx_patch.UNREADABLE)


@pytest.mark.parametrize("encoding", ["euc-kr", "x-nope"])
def test_linked_original_with_an_odd_encoding_part_stays_on(client, session, admin, tmp_path, encoding):
    """연결된 원본에 expat 이 못 읽는 encoding 의 곁 부분(customXml)이 있어도 켜짐 — 500 이 아니다."""
    path = tmp_path / "form.xlsx"
    path.write_bytes(crafted_zips.rebuilt((EXPORT / "form.xlsx").read_bytes(), extra={
        "customXml/item1.xml": f'<?xml version="1.0" encoding="{encoding}"?><a/>'.encode()}))
    sid, _ = _linked_sid(session, name=str(path))
    with crafted_zips.within():
        assert _formats(_options(client, admin, sid), "gantt")["original"] == {"on": True, "reason": None}
        assert _preview(client, admin, sid)["counts"]["changed"] == 0
