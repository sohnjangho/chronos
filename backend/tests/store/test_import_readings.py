"""확인한 읽기(import_readings): 만든 사용자·대화·파일(그때의 내용)에 묶이고, 한 번 쓰거나 오래되면 못 찾는다.
가져온 행(ImportedRows)은 JSON 으로 왕복하면 같다. 초안의 검토 칸에는 가져온 출처(import)를 둔다."""

from dataclasses import replace
from datetime import UTC, date, datetime, timedelta

from app.files.schedule_import import (
    ImportedRow,
    ImportedRows,
    Solved,
    Unread,
    calendar_of,
    settle,
)
from app.files.schedule_reading import rows_from_reading
from app.harness.checks import CheckReport
from app.store import drafts
from app.store.import_readings import (
    READING_TTL,
    claim,
    find_reading,
    latest_reading,
    release,
    save_reading,
    set_payload,
)
from app.store.tables import ImportReading
from tests.import_files import PHOTO_ROWS
from tests.schedules import sample

MINE = {"user_id": 1, "chat_session_id": 10, "file_id": 5, "sha256": "a" * 64}


def _saved(session, sheet: str | None = "공정표", payload: dict | None = None, schedule_id: int | None = None, **over) -> int:
    return save_reading(session, **{**MINE, **over}, schedule_id=schedule_id, sheet=sheet, kind="table",
                        payload={"layout": {}, "columns": {}, "shown": True} if payload is None else payload)


def test_reading_is_found_only_for_its_chat_and_file(session):
    rid = _saved(session)
    got = find_reading(session, rid, **MINE)
    assert got is not None and (got.kind, got.sheet, got.payload_json) == ("table", "공정표", {"layout": {}, "columns": {}, "shown": True})
    assert find_reading(session, rid, **{**MINE, "chat_session_id": 11}) is None  # 다른 대화
    assert find_reading(session, rid, **{**MINE, "file_id": 6}) is None  # 다른 파일
    assert find_reading(session, rid + 1, **MINE) is None  # 없는 id


def test_reading_belongs_to_its_user(session):
    rid = _saved(session)
    assert find_reading(session, rid, **{**MINE, "user_id": 2}) is None  # 다른 사용자


def test_reading_is_not_tied_to_the_schedule_window_that_was_active(session):
    """읽기는 확인할 때 활성이던 일정 창에 묶이지 않는다 — 확인과 [가져오기] 사이에 다른 일정 창을 눌러도 그 읽기를 쓴다."""
    rid = _saved(session, schedule_id=3)
    assert find_reading(session, rid, **MINE).id == rid
    assert latest_reading(session, **MINE, kind="table").id == rid


def test_reading_of_a_replaced_file_is_stale(session):
    rid = _saved(session)
    assert find_reading(session, rid, **{**MINE, "sha256": "b" * 64}) is None  # 파일 내용이 바뀌었다


def test_reading_is_used_once(session):
    rid = _saved(session)
    row = find_reading(session, rid, **MINE)
    assert claim(session, row) is True
    assert find_reading(session, rid, **MINE) is None
    assert session.get(ImportReading, rid).used_at is not None  # 줄은 남는다


def test_only_the_first_claim_wins(session):
    """「한 번」은 한 문장(UPDATE … WHERE used_at IS NULL)으로 잡는다 — 이미 잡힌 읽기는 False, 풀어 주면 다시 잡힌다."""
    rid = _saved(session)
    row = session.get(ImportReading, rid)
    assert (claim(session, row), claim(session, row)) == (True, False)
    release(session, row)
    assert find_reading(session, rid, **MINE) is not None and claim(session, row) is True


def test_latest_unused_reading_of_this_owner_and_file(session):
    old, new = _saved(session), _saved(session)
    _saved(session, chat_session_id=11)  # 다른 대화의 더 새 읽기
    assert latest_reading(session, **MINE, kind="table").id == new
    claim(session, session.get(ImportReading, new))
    assert latest_reading(session, **MINE, kind="table").id == old
    assert latest_reading(session, **MINE, kind="picture") is None
    assert latest_reading(session, **{**MINE, "sha256": "b" * 64}, kind="table") is None
    assert latest_reading(session, **MINE, kind="table", now=datetime.now(UTC) + READING_TTL + timedelta(minutes=1)) is None


def test_reading_expires(session):
    rid = _saved(session)
    later = datetime.now(UTC) + READING_TTL
    assert find_reading(session, rid, **MINE, now=later - timedelta(minutes=1)) is not None
    assert find_reading(session, rid, **MINE, now=later + timedelta(minutes=1)) is None


def test_payload_can_be_replaced(session):
    rid = _saved(session)
    set_payload(session, find_reading(session, rid, **MINE), {"layout": {"data_start": 4}})
    session.expire_all()
    assert find_reading(session, rid, **MINE).payload_json == {"layout": {"data_start": 4}}


def _rows() -> ImportedRows:
    return ImportedRows(
        "공정.csv",
        (ImportedRow(2, "A", "가설 울타리", "1.1", 5, (), date(2027, 3, 2), date(2027, 3, 6), ("골조팀", "장비팀")),
         ImportedRow(3, "B", "터파기", "1.1", None, ({"pred": "A", "type": "SS", "lag": 2},), None, date(2027, 3, 12), None,
                     read_by="llm"),
         ImportedRow(4, "C", "되메우기", "0", 3, None, None, None)),
        ({"code": "1", "name": "1", "parent": None}, {"code": "1.1", "name": "토공", "parent": "1"},
         {"code": "0", "name": "공정.csv", "parent": None}),
        snet=True, fnlt=True, notes=("3행 기간 '2주' — 읽지 못해 비웠습니다",), skipped=(("이름·ID 가 없는 줄", 2),),
        duration_unit="week", span_unit="week", method="표에서 읽음 · 머리줄 1행")


def test_imported_rows_round_trip():
    rows = _rows()
    assert ImportedRows.from_json(rows.to_json()) == rows
    settled = settle(rows, calendar_of("construction"))  # od_from·hold 가 선 행도
    assert ImportedRows.from_json(settled.to_json()) == settled
    read = rows_from_reading("공정.png", "사진에서 읽음", {"rows": PHOTO_ROWS, "notes": []})
    assert ImportedRows.from_json(read.to_json()) == read


def test_duration_basis_survives_the_round_trip_and_old_json_reads_as_work():
    rows = replace(_rows(), duration_basis="calendar")
    assert ImportedRows.from_json(rows.to_json()).duration_basis == "calendar"
    old = {k: v for k, v in _rows().to_json().items() if k != "duration_basis"}  # 그 칸이 없던 때 저장한 읽기
    assert ImportedRows.from_json(old) == _rows() and ImportedRows.from_json(old).duration_basis == "work"


def test_json_of_rows_is_plain(session):
    import json

    data = _rows().to_json()
    assert json.loads(json.dumps(data)) == data  # 날짜는 ISO 글
    assert data["rows"][0]["start"] == "2027-03-02" and data["rows"][1]["start"] is None


def test_meta_says_who_read_and_what_is_held():
    rows = settle(ImportedRows(
        "간트.xlsx",
        (ImportedRow(4, "1", "가설 공사", "0", None, (), date(2027, 3, 1), date(2027, 3, 21), read_by="llm"),
         ImportedRow(5, "2", "자재 반입", "0", 3, ({"pred": "1", "type": "FS", "lag": 0},), None, None)),
        ({"code": "0", "name": "간트.xlsx", "parent": None},), snet=True, span_unit="week", method="표에서 읽음"),
        calendar_of("construction"))
    # source(원본 연결)가 더해졌다 — 손으로 만든 행이라 연결이 없다(None)
    assert rows.meta() == {
        "read_by": "llm", "method": "표에서 읽음", "held": ["1"], "promised": True,
        # 읽은 값만: 날짜에서 센 기간은 읽은 것이 아니다
        "cells": {"1": {"od": None, "start": "2027-03-02", "finish": "2027-03-20"}}, "source": None,
    }
    plain = ImportedRows("표.csv", (ImportedRow(2, "A", "울타리", "0", 5, (), None, None),), ())
    assert plain.meta() == {"read_by": "file", "method": "", "held": [], "promised": False, "cells": {},
                            "source": None}


def test_read_duration_stays_on_the_review_chip_when_the_dates_win():
    """판독 행의 기간이 날짜와 달라 날짜를 따라도(계산 기간이 바뀌어도) 검토 칩에는 사진에서 읽은 기간이 남는다 — 달력일
    기간을 근무일로 바꾼 행도 칩은 읽은 값."""
    other = {**PHOTO_ROWS[0], "duration_days": 7}  # 3/2 화 ~ 3/6 토 = 근무일 5(주 6일)
    lone = {**PHOTO_ROWS[1], "id": "9", "duration_days": 7, "finish": None}  # 시작 3/2 만 · 달력일 7 → 근무일 6
    raw = rows_from_reading("공정.png", "사진에서 읽음", {"rows": [other, lone], "duration_basis": "calendar"})
    read = settle(raw, calendar_of("construction"))
    assert [(r.od, r.od_from) for r in read.rows] == [(5, "dates"), (6, "file")]
    assert {k: v["od"] for k, v in read.meta()["cells"].items()} == {"1": 7, "9": 7}
    assert ImportedRows.from_json(read.to_json()) == read


def test_rows_read_from_a_picture_are_held_like_table_rows():
    """판독(사진·PDF) 행도 표 파일과 같은 규칙: 선행 없는 날짜 작업은 시작을 고정한다(가져온 직후의 날짜 = 판독한 날짜)."""
    raw = rows_from_reading("공정.png", "사진에서 읽음", {"rows": PHOTO_ROWS, "notes": []})
    read = settle(raw, calendar_of("construction"))
    assert [r.id for r in read.rows if r.hold] == ["1", "2", "5"] and read.meta()["held"] == ["1", "2", "5"]
    assert "unpinned" not in read.meta()
    assert read.rows[0].start == date(2027, 3, 2) and read.rows[0].preds == ()  # 날짜는 그대로, 선행은 추정하지 않는다
    assert [r.hold for r in read.rows if r.preds] == [False] * 5  # 선행이 적힌 작업은 관계가 날짜를 정한다
    table = settle(ImportedRows("표.csv", (ImportedRow(2, "A", "울타리", "0", 5, (), date(2027, 3, 2), None),), ()),
                   calendar_of("construction"))
    assert [r.hold for r in table.rows] == [True]
    # 예전에 저장한 읽기에 남은 칸(hold_starts)은 읽을 때 무시한다
    assert ImportedRows.from_json({**raw.to_json(), "hold_starts": False}) == raw and "hold_starts" not in raw.to_json()


def _draft(session, **k) -> int:
    return drafts.create_draft(session, chat_session_id=None, domain="construction", level="L3", schedule=sample(),
                               conditions=[], report=CheckReport([], [], []), assumptions=[], **k)


def test_draft_keeps_where_it_was_imported_from(session):
    meta = {"read_by": "file", "method": "표에서 읽음 · 머리줄 1행", "held": ["A"], "promised": False, "cells": {}}
    row = drafts.get_draft(session, _draft(session, imported=meta))
    assert drafts.review_of(row)["import"] == meta
    assert drafts.review_of(drafts.get_draft(session, _draft(session)))["import"] is None
    drafts.set_edits(session, row, {"removed": ["A"]})  # 검토 고침이 출처를 지우지 않는다
    session.expire_all()
    assert drafts.review_of(drafts.get_draft(session, row.id))["import"] == meta


def test_latest_reading_follows_the_sheet_the_call_named(session):
    """호출이 시트를 주었으면 그 시트의 읽기만 고른다(주지 않았으면 가장 새 것)."""
    first, second = _saved(session, sheet="공정표"), _saved(session, sheet="메모")
    assert latest_reading(session, **MINE, kind="table").id == second
    assert latest_reading(session, **MINE, kind="table", sheet="공정표").id == first
    assert latest_reading(session, **MINE, kind="table", sheet="없는 시트") is None


def test_latest_reading_skips_one_that_never_showed_a_card(session):
    """시작 연·월 질문만 띄운 읽기(카드를 낸 적 없음 — shown 없음)는 id 없는 가져오기가 고르지 않는다. id 로는 찾는다."""
    shown = _saved(session)
    asked = _saved(session, payload={"layout": {}, "columns": {}})
    assert latest_reading(session, **MINE, kind="table").id == shown
    assert find_reading(session, asked, **MINE) is not None


def test_interpreted_cells_survive_the_round_trip_and_old_json_reads_as_none():
    """LLM 해석(F1): 못 읽은 칸(unread)·해석한 칸(solved)·줄의 interpreted·날짜 차례(date_order)가 JSON 왕복에 남고,
    그 칸들이 없던 옛 JSON 도 읽힌다(date_order 는 ymd)."""
    base = _rows()
    rows = replace(base, rows=(replace(base.rows[0], interpreted=("start", "finish")), *base.rows[1:]),
                   unread=(Unread(3, "od", "2주", "3행 기간 '2주' — 읽지 못해 비웠습니다"),),
                   solved=(Solved(2, "start", "3/2", "2027-03-02"), Solved(2, "finish", "3/6", "2027-03-06")),
                   date_order="dmy")
    assert ImportedRows.from_json(rows.to_json()) == rows
    old = base.to_json()
    for key in ("unread", "solved", "date_order"):
        del old[key]
    for r in old["rows"]:
        del r["interpreted"]
    assert ImportedRows.from_json(old) == base
