"""원본 양식 내보내기의 계산 쪽(설계 6절): 원본 읽기(SourceSheet)와 「고칠 목록」(EditList).

파일을 고쳐 쓰는 것은 다음 작업이다 — 여기서는 어느 칸을 무엇에서 무엇으로 바꿀지만 본다.
"""

import zipfile
from dataclasses import replace
from datetime import date, timedelta
from itertools import permutations

import pytest

from app.files import extract, original_edits, schedule_import
from app.files.original_edits import (
    BARS_KEPT,
    DURATION_KEPT,
    FORMULA,
    FORMULA_HINT,
    ISO_NOTE,
    KEPT,
    MERGES_UNREAD,
    NOT_APPENDED,
    YEAR_CHANGED,
    YEAR_HIDDEN,
    YEAR_NOTE,
    OriginalOptions,
    RawCell,
    build_edits,
    date_shape,
    edits_token,
    read_source,
)
from app.files.schedule_cells import _grounded
from app.files.schedule_import import ImportProblem, convert, read_grid, table_from
from app.programs.schedule.service import get_view
from tests import crafted_zips, schedules
from tests.export_kit import EXPORT, linked, moved, with_added, without
from tests.import_files import FIXTURES, REAL_LAYOUT, REAL_PLAN, put_fixture, truth

SHEET = "전체공정"


def _src(path, name="form.xlsx"):
    return read_source(path, "table", None) if name.endswith(".csv") else read_source(path, "sheet", SHEET)


def _edits(session, view_change=lambda v: v, name="form.xlsx", opt=None, origin_change=lambda o: o):
    view, origin, path = linked(session, name)
    return build_edits(view_change(view), origin_change(origin), _src(path, name), opt or OriginalOptions())


def _at(e, row, col):
    return next(x for x in e.edits if (x.row, x.col) == (row, col))


def test_read_source_keeps_cell_kinds_merges_and_rows(session, admin_user):
    _, _, path = linked(session)
    s = read_source(path, "sheet", SHEET)
    assert s.cells[(4, 4)] == RawCell("date", "2027-03-02") and s.cells[(4, 6)] == RawCell("number", "5")
    assert s.cells[(8, 5)].kind == "formula" and s.cells[(10, 4)] == RawCell("text", "2027.03.24")
    assert s.cells[(3, 3)] == RawCell("text", "세부 작업") and (12, 1) not in s.cells
    assert (1, 1, 1, 8) in s.merges and s.width == 8 and s.last_row == 11


def test_read_source_reads_the_footer_merge_and_rejects_a_missing_sheet(session, admin_user):
    _, _, path = linked(session, "form_footer.xlsx")
    s = read_source(path, "sheet", SHEET)
    assert (14, 6, 15, 8) in s.merges and s.cells[(12, 6)].kind == "formula" and s.last_row == 14
    with pytest.raises(ImportProblem):
        read_source(path, "sheet", "없는 시트")


def test_nothing_changes_when_the_schedule_equals_the_file(session, admin_user):
    view, origin, path = linked(session)
    e = build_edits(view, origin, read_source(path, "sheet", "전체공정"), OriginalOptions())
    assert e.edits == () and e.counts()["changed"] == 0
    assert e.missing == () and e.appended == () and e.notes == ()


def test_1904_workbook_reads_the_same_dates(session, admin_user):
    """Review Focus 3 — 1904 날짜 체계: 같은 날짜로 읽혀 바뀌는 칸이 없다."""
    view, origin, path = linked(session, "form_1904.xlsx")
    s = read_source(path, "sheet", SHEET)
    assert s.cells[(4, 4)] == RawCell("date", "2027-03-02")
    assert build_edits(view, origin, s, OriginalOptions()).edits == ()


def test_date_cell_gets_a_date_and_text_cell_keeps_its_shape(session, admin_user):
    e = _edits(session, lambda v: moved(v, **{"2": {"es": date(2027, 3, 3)}, "7": {"es": date(2027, 4, 5)}}))
    cell = _at(e, 5, 4)
    assert (cell.kind, cell.field, cell.write, cell.value, cell.old) == ("change", "start", "date", date(2027, 3, 3),
                                                                         "2027-03-02")
    text = _at(e, 10, 4)
    assert (text.write, text.new, text.value, text.old) == ("text", "2027.04.05", "2027.04.05", "2027.03.24")
    assert [(x.row, x.col) for x in e.edits] == [(5, 4), (10, 4)] and e.notes == ()


# 고침 2회차: 「27-3-2」는 두 자리 연도 꼴 가운데 새 날짜 해와 1년 안인 차례가 연-월-일 하나라 이제 그 꼴로 쓴다(controller 결정) —
# 「꼴을 못 읽음 → ISO」 몫은 시각이 붙은 글이 맡는다.
@pytest.mark.parametrize("old, new_day, shown", [("03/02/2027", date(2027, 3, 9), "03/09/2027"),
                                                  ("2027년 3월 2일", date(2027, 11, 5), "2027년 11월 5일"),
                                                  ("27-3-2", date(2027, 3, 9), "27-3-9"),
                                                  ("2027-03-02 08:00", date(2027, 3, 9), "2027-03-09")])  # 마지막: 꼴을 못 읽음 → ISO + ISO_NOTE
def test_text_date_shapes(old, new_day, shown, session, admin_user):
    view, origin, path = linked(session)
    s = _src(path)
    s = replace(s, cells={**s.cells, (5, 4): RawCell("text", old)})
    origin = replace(origin, layout={**origin.layout, "date_order": "mdy"})
    e = build_edits(moved(view, **{"2": {"es": new_day}}), origin, s, OriginalOptions())
    cell = _at(e, 5, 4)
    assert (cell.kind, cell.write, cell.new, cell.value, cell.old) == ("change", "text", shown, shown, old)
    assert (ISO_NOTE.format(5, "시작") in e.notes) == (old == "2027-03-02 08:00")


def test_an_empty_date_cell_is_written_as_iso_with_a_note(session, admin_user):
    view, origin, path = linked(session)
    s = _src(path)
    s = replace(s, cells={k: v for k, v in s.cells.items() if k != (5, 4)})
    e = build_edits(view, origin, s, OriginalOptions())
    cell = _at(e, 5, 4)
    assert (cell.write, cell.new, cell.old) == ("text", "2027-03-02", "") and e.notes == (ISO_NOTE.format(5, "시작"),)


def test_formula_cells_are_reported_not_written(session, admin_user):
    """Review Focus 3 — 수식 칸(8행 완료)은 적지 않고 알린다."""
    e = _edits(session, lambda v: moved(v, **{"5": {"es": date(2027, 3, 3), "ef": date(2027, 3, 5)}}))
    f = _at(e, 8, 5)
    assert (f.kind, f.field, f.value, f.new, f.write, f.note) == ("formula", "finish", None, "", None, FORMULA)
    assert FORMULA_HINT in e.notes and e.counts()["formula"] == 1 and e.counts()["changed"] == 1
    assert not any(x.row == 9 for x in e.edits)  # 바뀌지 않은 줄의 수식 칸은 알리지 않는다


def test_formula_cell_with_a_stored_value_different_from_the_schedule_is_reported(session, admin_user):
    view, origin, path = linked(session)
    s = _src(path)
    s = replace(s, cells={**s.cells, (9, 5): RawCell("formula", "2027-03-22")})  # 엑셀이 계산해 둔 값 3/22 ≠ 일정 3/23
    e = build_edits(view, origin, s, OriginalOptions())
    assert [(x.row, x.col, x.kind) for x in e.edits] == [(9, 5, "formula")] and FORMULA_HINT in e.notes


@pytest.mark.parametrize("od, kind, new", [(12, "change", "2"), (13, "kept", "")])
def test_week_duration_is_converted_back_or_kept(od, kind, new, session, admin_user):
    e = _edits(session, lambda v: moved(v, **{"1": {"od": od}}),
               origin_change=lambda o: replace(o, duration_unit="week"))
    cell = _at(e, 4, 6)
    assert (cell.kind, cell.field, cell.new) == (kind, "duration", new)
    if kind == "change":
        assert (cell.write, cell.value) == ("number", 2)
    else:
        assert (cell.write, cell.value, cell.note) == (None, None, KEPT.format(13, "주"))


def test_month_duration_uses_the_month_days_of_the_week(session, admin_user):
    e = _edits(session, lambda v: moved(v, **{"1": {"od": 52}}),
               origin_change=lambda o: replace(o, duration_unit="month"))
    cell = _at(e, 4, 6)
    assert (cell.kind, cell.value) == ("change", 2)  # 주 6일 → 한 달 26일


def test_duration_text_keeps_its_suffix(session, admin_user):
    e = _edits(session, lambda v: moved(v, **{"1": {"od": 7}}), name="form.csv")
    cell = _at(e, 4, 6)
    assert (cell.old, cell.new, cell.value, cell.write) == ("5일", "7일", "7일", "text")


def test_calendar_day_durations_follow_the_new_dates(session, admin_user):
    e = _edits(session, lambda v: moved(v, **{"1": {"es": date(2027, 3, 2), "ef": date(2027, 3, 9)}}),
               origin_change=lambda o: replace(o, layout={**o.layout, "duration_basis": "calendar"}))
    cell = _at(e, 4, 6)
    assert (cell.kind, cell.old, cell.new, cell.value) == ("change", "5", "8", 8)


def test_added_activities_are_appended_below_the_last_row(session, admin_user):
    e = _edits(session, lambda v: with_added(with_added(v, "N1", "조경"), "N2", "준공 청소"))
    assert e.appended == ((12, "N1"), (13, "N2")) and e.not_appended == ()
    row = {x.field: x for x in e.edits if x.row == 12}
    assert set(row) == {"id", "name", "start", "finish", "duration"}
    assert all(x.kind == "append" and x.old == "" and x.activity_id == "N1" for x in row.values())
    assert (row["id"].col, row["id"].value, row["name"].col, row["name"].value) == (1, "N1", 3, "조경")
    assert (row["start"].write, row["start"].new) == ("text", "2027.03.26")  # 11행 착수가 글 꼴
    assert (row["finish"].write, row["finish"].new) == ("text", "2027.03.30")
    assert (row["duration"].write, row["duration"].value) == ("number", 4)
    assert e.counts()["appended"] == 2 and e.counts()["changed"] == 0


def test_nothing_is_appended_when_the_rows_below_are_taken(session, admin_user):
    e = _edits(session, lambda v: with_added(with_added(v, "N1", "조경"), "N2", "준공 청소"), name="form_footer.xlsx")
    assert e.appended == () and e.not_appended == ("N1", "N2") and NOT_APPENDED.format(2) in e.notes
    assert not any(x.kind == "append" for x in e.edits) and e.counts()["not_appended"] == 2


def test_a_merge_below_the_table_blocks_appending(session, admin_user):
    view, origin, path = linked(session)
    s = replace(_src(path), merges=((13, 7, 14, 8),))  # 칸 글은 없고 병합만 13행에 걸림
    e = build_edits(with_added(with_added(view, "N1", "가"), "N2", "나"), origin, s, OriginalOptions())
    assert e.appended == () and e.not_appended == ("N1", "N2")


def test_append_can_be_turned_off(session, admin_user):
    e = _edits(session, lambda v: with_added(v, "N1", "조경"), opt=OriginalOptions(append=False))
    assert e.edits == () and e.appended == () and e.not_appended == () and e.notes == ()


def test_rows_missing_from_the_schedule_are_listed(session, admin_user):
    e = _edits(session, lambda v: without(v, "3"))
    assert e.missing == (6,) and e.edits == () and e.counts()["missing"] == 1


def test_plan_option(session, admin_user):
    def plan(v):
        v = moved(v, **{a.id: {"plan_start": None, "plan_finish": None} for a in v.activities})
        return moved(v, **{"1": {"plan_start": date(2027, 3, 3), "plan_finish": date(2027, 3, 8)}})

    view, origin, path = linked(session)
    s = _src(path)
    e = build_edits(plan(view), origin, s, OriginalOptions(use_plan=True))
    assert [(x.row, x.col, x.value) for x in e.edits] == [(4, 4, date(2027, 3, 3)), (4, 5, date(2027, 3, 8))]
    assert build_edits(plan(view), origin, s, OriginalOptions()).edits == ()  # 옵션이 꺼지면 지금 일정의 값(파일과 같다)
    with pytest.raises(ValueError):
        OriginalOptions(use_plan=True, other=1)


def test_schedule_with_no_matching_row(session, admin_user):
    """Review Focus 5 — 모든 id 가 바뀐 일정 · 작업 0개: 예외 없이 모두 「찾지 못함」."""
    view, origin, path = linked(session)
    s = _src(path)
    renamed = view.model_copy(update={"activities": [a.model_copy(update={"id": f"X{a.id}"}) for a in view.activities]})
    e = build_edits(renamed, origin, s, OriginalOptions())
    assert e.missing == tuple(range(4, 12)) and {x.kind for x in e.edits} <= {"append"}
    assert e.appended == tuple((12 + k, f"X{k + 1}") for k in range(8))
    empty = build_edits(view.model_copy(update={"activities": []}), origin, s, OriginalOptions())
    assert empty.edits == () and empty.missing == tuple(range(4, 12)) and empty.appended == ()


def test_timeline_origin_keeps_the_bars(session, admin_user):
    timeline = {"first_col": "I", "last_col": "Z", "date_row": 3, "unit": "week", "anchor_date": None}
    e = _edits(session, origin_change=lambda o: replace(o, layout={**o.layout, "timeline": timeline}))
    assert e.notes == (BARS_KEPT,)


def test_summary_text(session, admin_user):
    def change(v):
        v = moved(v, **{"1": {"es": date(2027, 3, 3), "ef": date(2027, 3, 8)}, "2": {"od": 9}})
        return with_added(with_added(without(v, "3"), "N1", "조경"), "N2", "준공 청소")

    e = _edits(session, change)
    assert e.summary() == "날짜·기간 칸 3개 바뀜 · 끝에 덧붙는 작업 2개 · 일정에서 찾지 못한 줄 1개"
    assert e.counts() == {"changed": 3, "appended": 2, "missing": 1, "formula": 0, "kept": 0, "not_appended": 0}


def test_csv_source(session, admin_user):
    view, origin, path = linked(session, "form.csv")
    s = read_source(path, "table", None)
    assert {c.kind for c in s.cells.values()} == {"text"} and s.cells[(9, 3)].text == "기초 거푸집, 타설"
    assert build_edits(view, origin, s, OriginalOptions()).edits == ()
    e = build_edits(moved(view, **{"2": {"es": date(2027, 3, 3)}}), origin, s, OriginalOptions())
    assert [(x.row, x.col, x.write, x.new) for x in e.edits] == [(5, 4, "text", "2027-03-03")] and e.notes == ()


def test_token_changes_with_the_list_and_the_file_name(session, admin_user):
    view, origin, path = linked(session)
    s = _src(path)
    a = build_edits(view, origin, s, OriginalOptions())
    b = build_edits(moved(view, **{"2": {"es": date(2027, 3, 3)}}), origin, s, OriginalOptions())
    assert edits_token(a, "f.xlsx") == edits_token(build_edits(view, origin, s, OriginalOptions()), "f.xlsx")
    assert len({edits_token(a, "f.xlsx"), edits_token(b, "f.xlsx"), edits_token(a, "g.xlsx")}) == 3


def test_fixtures_exist():
    assert {p.name for p in EXPORT.iterdir()} >= {"form.xlsx", "form_footer.xlsx", "form_1904.xlsx", "form.csv"}


# ── 고침 1회차: 흔한 글 날짜 꼴 · 못 읽는 기간 글 · 병합을 못 읽은 원본 ──

@pytest.mark.parametrize("text, order, ymd", [
    ("3/6", "ymd", (None, 3, 6)), ("3-6", "ymd", (None, 3, 6)), ("3.6", "ymd", (None, 3, 6)),
    ("06/03", "dmy", (None, 3, 6)), ("3월 6일", "ymd", (None, 3, 6)),
    ("27.03.10", "ymd", (2027, 3, 10)), ("27/03/10", "ymd", (2027, 3, 10)), ("27-03-10", "ymd", (2027, 3, 10)),
    ("10/03/27", "dmy", (2027, 3, 10)), ("03/10/27", "mdy", (2027, 3, 10)),
    ("2027. 3. 2.", "ymd", (2027, 3, 2)), ("2027년 3월 2일", "ymd", (2027, 3, 2)), ("2027년3월2일", "ymd", (2027, 3, 2)),
    ("2027.03.22", "ymd", (2027, 3, 22)), ("2027/03/22", "ymd", (2027, 3, 22)), ("2027-3-2", "ymd", (2027, 3, 2)),
    ("2027-03-2", "ymd", (2027, 3, 2)), ("03/02/2027", "mdy", (2027, 3, 2)), ("02/03/2027", "dmy", (2027, 3, 2)),
])
def test_date_shapes_round_trip(text, order, ymd):
    """꼴마다 왕복: 읽은 날짜를 그 꼴로 다시 그리면 원래 글 그대로."""
    s = date_shape(text, order, date(ymd[0] or 2027, ymd[1], ymd[2]))
    assert (s.year, s.month, s.day) == ymd
    assert s.render(date(ymd[0] or 2027, ymd[1], ymd[2])) == text


@pytest.mark.parametrize("text, order, new, shown", [
    ("3/6", "ymd", date(2027, 3, 9), "3/9"), ("27.03.10", "ymd", date(2027, 3, 13), "27.03.13"),
    ("3월 6일", "ymd", date(2027, 11, 5), "11월 5일"), ("2027. 3. 2.", "ymd", date(2027, 12, 25), "2027. 12. 25."),
    ("06/03", "dmy", date(2027, 4, 1), "01/04"), ("2027-03-2", "ymd", date(2027, 3, 15), "2027-03-15"),
])
def test_date_shapes_render_a_new_day_in_the_same_shape(text, order, new, shown):
    assert date_shape(text, order, new).render(new) == shown


@pytest.mark.parametrize("text, order, near", [
    ("03/02/2027", "ymd", date(2027, 3, 2)), ("2027-03-02 08:00", "ymd", date(2027, 3, 2)), ("D+5", "ymd", date(2027, 3, 2)),
    ("13/45", "ymd", date(2027, 3, 2)), ("3/6일", "ymd", date(2027, 3, 2)), ("2027년 3/2", "ymd", date(2027, 3, 2)),
    ("2027.13.01", "ymd", date(2027, 3, 2)), ("", "ymd", date(2027, 3, 2)),
    ("10/11/12", "ymd", date(2011, 6, 1)),  # 연-월-일 2010-11-12 · 월-일-연 2012-10-11 둘 다 1년 안 → 모름
    ("27.03.10", "ymd", date(2019, 3, 10)),  # 어느 차례도 새 날짜 해와 1년 안이 아님 → 모름
    # 고침 3회차: ymd 표는 월이 일보다 앞인 뜻만 받는다(가져오기 검증과 같음) — 일-월-연은 걸러져 모름
    ("25/03/27", "ymd", date(2027, 3, 25)),
])
def test_unknown_date_shapes(text, order, near):
    assert date_shape(text, order, near) is None


@pytest.mark.parametrize("text, order, near, roles", [
    ("03/10/27", "ymd", date(2027, 3, 10), ("M", "D", "Y2")),  # 연-월-일이면 2003년 — 멀다
    ("27.03.10", "ymd", date(2027, 3, 10), ("Y2", "M", "D")),
    ("27-3-2", "mdy", date(2027, 3, 2), ("Y2", "M", "D")),  # 월이 앞인 차례 가운데 맞는 것이 하나뿐
    ("10/03/27", "dmy", date(2027, 3, 10), ("D", "M", "Y2")),  # dmy 는 일이 앞인 차례만
    ("27/02/01", "dmy", date(2027, 1, 2), ("Y2", "D", "M")),  # dmy 표의 연-일-월(가져오기도 이 뜻으로만 받는다)
])
def test_two_digit_year_shapes_take_the_one_order_near_the_new_day(text, order, near, roles):
    assert date_shape(text, order, near).roles == roles


def _column(session, texts: dict[str, str], new: date):
    """form.xlsx 의 착수 열(4)을 글로 바꾼 원본: texts = 작업 id → 칸 글, 그 밖의 줄은 그 작업 시작일을 M/D 로.
    2번 작업(5행)의 시작을 new 로 옮긴 고칠 목록."""
    view, origin, path = linked(session)
    s = _src(path)
    cells = dict(s.cells)
    for a in view.activities:
        row = origin.lines[a.id]
        cells[(row, 4)] = RawCell("text", texts.get(a.id, f"{a.es.month}/{a.es.day}"))
    return build_edits(moved(view, **{"2": {"es": new}}), origin, replace(s, cells=cells), OriginalOptions())


@pytest.mark.parametrize("old, new, shown", [("12/30", date(2028, 1, 4), "1/4"), ("10/31", date(2027, 11, 1), "11/1")])
def test_unknown_padding_follows_the_same_column(old, new, shown, session, admin_user):
    """그 칸에서 0 채움을 알 수 없으면(월·일이 모두 두 자리) 같은 열의 같은 꼴(3/6 — 안 채움)을 따른다."""
    e = _column(session, {"2": old}, new)
    assert [(x.row, x.col, x.old, x.new) for x in e.edits] == [(5, 4, old, shown)]


# ── 연도 없는 꼴의 해(최종 검토 B-I2) ─────────────────────────────────────────────────
# _column 의 원본: 착수 열(4)은 「M/D」 글, 완료 열(5)은 날짜 칸(2027-03~04) — 연도 없는 칸의 원래 해는 그 표의 날짜 범위로 정한다.


def test_a_yearless_cell_moved_exactly_one_year_stays_in_the_list_unwritten(session, admin_user):
    """「3/2」 → 2028-03-02: 글은 같지만 해가 바뀌었다 — 고칠 목록에 남고(바뀌는 칸 수에도 든다) 칸은 적지 않으며 알림 한 줄."""
    e = _column(session, {}, date(2028, 3, 2))
    cell = _at(e, 5, 4)
    assert (cell.kind, cell.old, cell.new, cell.value, cell.write) == ("change", "3/2", "3/2", None, None)
    assert cell.note == YEAR_CHANGED.format(2028) and e.counts()["changed"] == 1
    assert e.notes == (YEAR_NOTE.format("5행 시작", 2028),)
    assert YEAR_NOTE.format("5행 시작", 2028) == "5행 시작 — 연도가 없는 꼴이라 2028년임이 칸에 드러나지 않습니다"


def test_a_yearless_cell_moved_into_the_next_year_is_written_with_a_note(session, admin_user):
    e = _column(session, {}, date(2028, 1, 5))
    cell = _at(e, 5, 4)
    assert (cell.kind, cell.old, cell.new, cell.value, cell.write) == ("change", "3/2", "1/5", "1/5", "text")
    assert cell.note == YEAR_HIDDEN.format(2028) and e.notes == (YEAR_NOTE.format("5행 시작", 2028),)


def test_a_yearless_cell_in_the_same_year_has_no_note(session, admin_user):
    e = _column(session, {}, date(2027, 3, 9))
    assert [(x.row, x.col, x.old, x.new, x.note) for x in e.edits] == [(5, 4, "3/2", "3/9", "")] and e.notes == ()


def test_yearless_cells_of_the_same_year_share_one_note(session, admin_user):
    view, origin, path = linked(session)
    s = _src(path)
    cells = dict(s.cells)
    for a in view.activities:
        cells[(origin.lines[a.id], 4)] = RawCell("text", f"{a.es.month}/{a.es.day}")
    later = moved(view, **{"2": {"es": date(2028, 3, 2)}, "3": {"es": date(2028, 1, 4)}})
    e = build_edits(later, origin, replace(s, cells=cells), OriginalOptions())
    assert e.notes == (YEAR_NOTE.format("5행 시작 · 6행 시작", 2028),)


def test_an_appended_yearless_cell_in_another_year_is_noted(session, admin_user):
    """덧붙는 칸은 마지막 자료 줄의 같은 열 꼴(M/D)을 따른다 — 그 칸의 해(2027)와 새 날짜의 해가 다르면 알림."""
    view, origin, path = linked(session)
    s = _src(path)
    cells = {**s.cells, (11, 4): RawCell("text", "3/30")}
    added = with_added(view, "9", "준공 청소")
    added = moved(added, **{"9": {"es": date(2028, 1, 4)}})
    e = build_edits(added, origin, replace(s, cells=cells), OriginalOptions())
    cell = _at(e, 12, 4)
    assert (cell.kind, cell.new, cell.note) == ("append", "1/4", YEAR_HIDDEN.format(2028))
    assert YEAR_NOTE.format("12행 시작", 2028) in e.notes


# 재검토 N-1: 「범위가 넓으면 모름」만 굳히던 시험 — 이제 모르면 같은 줄의 연도 있는 날짜로 정하고, 그래도 모르면 None(바뀜으로 보지 않음)
def test_the_year_of_a_yearless_cell_comes_from_the_table_span_then_the_same_row():
    """표의 날짜 범위 ± CELL_SLACK_DAYS 안에 드는 해가 하나뿐이면 그 해 · 아니면 같은 줄의 연도 있는 날짜에 가장 가까운 해(시작 ≤ 종료) ·
    그 줄에도 없으면 모름(None)."""
    shape = date_shape("12/28", "ymd", date(2028, 1, 5))
    span = (date(2027, 6, 1), date(2027, 11, 30))  # ± 92일 = 2027-03-01 ~ 2028-03-01
    wide = (date(2026, 3, 2), date(2028, 11, 30))
    assert original_edits._year_of(shape, span) == 2027
    assert original_edits._year_of(shape, None) is None
    assert original_edits._year_of(shape, wide) is None
    assert original_edits._original_year(shape, "start", span, None) == 2027
    assert original_edits._original_year(shape, "start", wide, date(2028, 1, 9)) == 2027  # 시작 12/28 ≤ 종료 2028-01-09
    assert original_edits._original_year(shape, "finish", wide, date(2028, 12, 20)) == 2028  # 시작 2028-12-20 ≤ 종료 12/28
    assert original_edits._original_year(shape, "start", wide, None) is None
    assert original_edits._original_year(shape, "finish", None, None) is None


# ── 재검토 N-1: 표 기간이 반년을 넘어도 바뀌지 않은 일정은 0 ─────────────────────────────
# 착수 열(4) = 연도 없는 M/D 글, 완료 열(5) = 날짜 칸. 작업 1~5 의 날짜를 바꾸고 6~8 은 파일 그대로.
ONE_YEAR = {"1": (date(2027, 3, 2), date(2027, 3, 6)), "2": (date(2027, 3, 8), date(2027, 4, 2)),
            "3": (date(2027, 6, 7), date(2027, 9, 17)), "4": (date(2027, 12, 6), date(2027, 12, 24)),
            "5": (date(2028, 1, 10), date(2028, 2, 25))}
TWO_YEARS = {"1": (date(2027, 3, 2), date(2027, 5, 10)), "2": (date(2027, 9, 1), date(2027, 12, 20)),
             "3": (date(2028, 3, 2), date(2028, 6, 30)), "4": (date(2028, 12, 1), date(2029, 1, 15)),
             "5": (date(2029, 1, 20), date(2029, 2, 20))}


def _table(session, days: dict[str, tuple[date, date]], yearless_finish: bool = False):
    """(그 날짜의 일정 · 연결 · 원본) — 원본은 days 의 작업 줄을 착수 M/D 글 · 완료 날짜 칸(yearless_finish 면 모든 줄의 두 열이 M/D 글)으로."""
    view, origin, path = linked(session)
    s = _src(path)
    view = moved(view, **{k: {"es": a, "ef": b} for k, (a, b) in days.items()})
    md = lambda d: RawCell("text", f"{d.month}/{d.day}")
    cells = dict(s.cells)
    for a in view.activities:
        row = origin.lines[a.id]
        cells[(row, 4)] = md(a.es)
        cells[(row, 5)] = md(a.ef) if yearless_finish else RawCell("date", a.ef.isoformat())
    return view, origin, replace(s, cells=cells)


@pytest.mark.parametrize("days", [ONE_YEAR, TWO_YEARS], ids=["1년 공사", "2년 공사"])
def test_a_long_table_with_the_same_schedule_changes_nothing(days, session, admin_user):
    view, origin, s = _table(session, days)
    e = build_edits(view, origin, s, OriginalOptions())
    assert e.counts()["changed"] == 0 and e.edits == () and e.notes == ()


def test_a_long_table_with_one_task_moved_exactly_a_year_says_so(session, admin_user):
    view, origin, s = _table(session, ONE_YEAR)
    later = moved(view, **{"3": {"es": date(2028, 6, 7), "ef": date(2028, 9, 18)}})
    e = build_edits(later, origin, s, OriginalOptions())
    cell = _at(e, 6, 4)
    assert (cell.kind, cell.old, cell.new, cell.write, cell.note) == ("change", "6/7", "6/7", None, YEAR_CHANGED.format(2028))
    assert e.notes == (YEAR_NOTE.format("6행 시작", 2028),)


def test_a_long_table_moving_a_day_within_the_year_has_no_year_note(session, admin_user):
    view, origin, s = _table(session, ONE_YEAR)
    e = build_edits(moved(view, **{"1": {"es": date(2027, 3, 4)}}), origin, s, OriginalOptions())
    assert [(x.row, x.col, x.old, x.new, x.note) for x in e.edits] == [(4, 4, "3/2", "3/4", "")] and e.notes == ()


def test_a_table_with_no_year_anywhere_and_the_same_schedule_changes_nothing(session, admin_user):
    view, origin, s = _table(session, ONE_YEAR, yearless_finish=True)
    e = build_edits(view, origin, s, OriginalOptions())
    assert e.counts()["changed"] == 0 and e.edits == () and e.notes == ()


def test_padding_follows_a_padded_column(session, admin_user):
    view_texts = {i: f"03/{k:02d}" for k, i in enumerate("1345678", start=1)}
    e = _column(session, {**view_texts, "2": "12/30"}, date(2028, 1, 4))
    assert _at(e, 5, 4).new == "01/04"


def test_a_lone_korean_locale_date_is_not_padded():
    assert date_shape("2027. 12. 30.", "ymd", date(2028, 1, 4)).render(date(2028, 1, 4)) == "2028. 1. 4."
    assert date_shape("2027.12.30", "ymd", date(2028, 1, 4)).render(date(2028, 1, 4)) == "2028.01.04"


def test_ymd_table_keeps_a_month_day_year_cell(session, admin_user):
    """I-1 — ymd 표의 03/02/27(월-일-연): 같은 날짜면 바뀌지 않고, 3일 미루면 03/05/27."""
    view, origin, path = linked(session)
    s = replace(_src(path), cells={**_src(path).cells, (5, 4): RawCell("text", "03/02/27")})
    assert build_edits(view, origin, s, OriginalOptions()).edits == ()
    e = build_edits(moved(view, **{"2": {"es": date(2027, 3, 5)}}), origin, s, OriginalOptions())
    assert [(x.row, x.col, x.new, x.write) for x in e.edits] == [(5, 4, "03/05/27", "text")] and e.notes == ()


def test_an_ambiguous_two_digit_year_cell_is_written_as_iso(session, admin_user):
    view, origin, path = linked(session)
    s = replace(_src(path), cells={**_src(path).cells, (5, 4): RawCell("text", "10/11/12")})
    e = build_edits(moved(view, **{"2": {"es": date(2011, 6, 1)}}), origin, s, OriginalOptions())
    assert (_at(e, 5, 4).new, _at(e, 5, 4).write) == ("2011-06-01", "text") and ISO_NOTE.format(5, "시작") in e.notes


def _real(session):
    """실측 양식(real_form.xlsx)을 REAL_LAYOUT·REAL_PLAN 으로 가져온 연결 · 정답과 같은 날짜의 일정 보기 자료 · 원본."""
    fid = put_fixture(session, "real_form.xlsx")
    got = convert(table_from(read_grid(session, fid, None), REAL_LAYOUT), REAL_PLAN)
    answer = {str(t["no"]): t for t in truth("real_form")["tasks"]}
    view = get_view(session, schedules.store(session, schedules.make([schedules.task(r.id, 1) for r in got.rows])))
    view = moved(view, **{r.id: {"es": date.fromisoformat(answer[r.id]["start"]),
                                 "ef": date.fromisoformat(answer[r.id]["end"]),
                                 "od": answer[r.id]["duration_days"] if r.od is None else r.od} for r in got.rows})
    return view, got.origin, read_source(FIXTURES / "real_form.xlsx", "sheet", got.origin.sheet)


def test_real_form_with_the_same_schedule_changes_nothing(session, admin_user):
    """실측 양식 — 날짜 칸 · M/D · YY.MM.DD · YYYY-MM-DD 가 섞여도 일정이 파일과 같으면 바뀌는 칸 0 · 알림 0."""
    view, origin, s = _real(session)
    e = build_edits(view, origin, s, OriginalOptions())
    assert e.counts()["changed"] == 0 and e.edits == () and e.notes == ()


def test_real_form_moving_finishes_changes_only_those_cells_in_their_shape(session, admin_user):
    view, origin, s = _real(session)
    later = moved(view, **{"1": {"ef": date(2027, 3, 9)}, "2": {"ef": date(2027, 3, 13)}})
    e = build_edits(later, origin, s, OriginalOptions())
    assert [(x.activity_id, x.field, x.old, x.new, x.write) for x in e.edits] == [
        ("1", "finish", "3/6", "3/9", "text"), ("2", "finish", "27.03.10", "27.03.13", "text")]
    assert e.notes == ()


@pytest.mark.parametrize("text, unit", [("1.5주", "week"), ("5~6일", "day"), ("D+5", "day")])
def test_unreadable_duration_text_is_kept(text, unit, session, admin_user):
    view, origin, path = linked(session, "form.csv")
    s = _src(path, "form.csv")
    s = replace(s, cells={**s.cells, (4, 6): RawCell("text", text)})
    e = build_edits(view, replace(origin, duration_unit=unit), s, OriginalOptions())
    cell = _at(e, 4, 6)
    assert (cell.kind, cell.old, cell.new, cell.value, cell.write) == ("kept", text, "", None, None)
    assert cell.note == DURATION_KEPT.format(text)


def test_nothing_is_appended_when_the_merges_were_not_read(session, admin_user):
    view, origin, path = linked(session)
    s = replace(_src(path), merges_read=False)
    e = build_edits(with_added(with_added(view, "N1", "가"), "N2", "나"), origin, s, OriginalOptions())
    assert e.appended == () and e.not_appended == ("N1", "N2") and MERGES_UNREAD.format(2) in e.notes
    assert not any(x.kind == "append" for x in e.edits)


def test_read_source_records_that_the_merges_were_not_read(session, admin_user, monkeypatch):
    _, _, path = linked(session)
    assert _src(path).merges_read
    monkeypatch.setattr(schedule_import, "_read_styles", lambda *_: None)  # 차례 대기 초과·자식 실패와 같다
    s = _src(path)
    assert (s.merges_read, s.merges) == (False, ())
    assert read_source(EXPORT / "form.csv", "table", None).merges_read


def test_dmy_table_reads_a_year_first_cell_as_year_day_month(session, admin_user):
    """N-1 — dmy 표의 27/02/03 은 가져오기와 같이 2027-03-02(연-일-월): 같은 날짜면 0, 3일 미루면 27/05/03."""
    view, origin, path = linked(session)
    s = replace(_src(path), cells={**_src(path).cells, (5, 4): RawCell("text", "27/02/03")})
    origin = replace(origin, layout={**origin.layout, "date_order": "dmy"})
    assert build_edits(view, origin, s, OriginalOptions()).edits == ()
    e = build_edits(moved(view, **{"2": {"es": date(2027, 3, 5)}}), origin, s, OriginalOptions())
    assert [(x.row, x.col, x.new) for x in e.edits] == [(5, 4, "27/05/03")] and e.notes == ()


def test_a_cell_whose_only_order_breaks_the_table_order_is_written_as_iso(session, admin_user):
    view, origin, path = linked(session)
    s = replace(_src(path), cells={**_src(path).cells, (5, 4): RawCell("text", "25/03/27")})  # 일-월-연으로만 날짜가 된다
    e = build_edits(view, origin, s, OriginalOptions())  # ymd 표 — 월이 앞인 차례는 2025년(멀다)이거나 없는 날짜
    assert [(x.row, x.col, x.new) for x in e.edits] == [(5, 4, "2027-03-02")] and ISO_NOTE.format(5, "시작") in e.notes


def _texts(d: date) -> list[str]:
    """두 자리 연도·월·일을 자리 바꿔(여섯 차례) · 0 채움 둘로 만든 글."""
    parts = [(f"{d.year % 100:02d}", f"{d.month:02d}", f"{d.day:02d}"), (f"{d.year % 100:02d}", str(d.month), str(d.day))]
    return list(dict.fromkeys("/".join(p[i] for i in perm) for p in parts for perm in permutations(range(3))))


def _meanings(text: str) -> set[date]:
    """그 글의 수 셋을 연(두 자리)·월·일로 나눠 읽을 수 있는 모든 날짜."""
    out = set()
    for perm in permutations(text.split("/")):
        try:
            out.add(date(2000 + int(perm[0]), int(perm[1]), int(perm[2])))
        except ValueError:
            pass
    return out


@pytest.mark.parametrize("order", ["ymd", "mdy", "dmy"])
def test_export_reads_a_two_digit_text_as_the_import_accepted_it(order):
    """가져오기 검증(_grounded)이 받아들인 (글, 날짜) 짝마다 내보내기는 같은 날짜로 읽거나 꼴 모름 — 다른 날짜로 읽는 경우 0."""
    checked, same, wrong = 0, 0, []
    day0 = date(2027, 1, 1)
    for k in range(365):
        for text in _texts(day0 + timedelta(days=k)):
            for got in _meanings(text):
                if not _grounded(got, text, order):
                    continue
                checked += 1
                shape = date_shape(text, order, got)
                if shape is not None and (shape.year, shape.month, shape.day) != (got.year, got.month, got.day):
                    wrong.append((text, got, shape.roles))
                same += shape is not None and (shape.year, shape.month, shape.day) == (got.year, got.month, got.day)
    assert checked > 3000 and wrong == []
    assert same > 0.5 * checked  # 「꼴 모름」으로만 비켜 가지 않는다 — 절반 넘게 같은 날짜로 읽는다


# ── 받은 꾸러미 막기(업로드 보강): 원본 읽기도 같은 검사 — 까닭 있는 ImportProblem(500 아님) ─────────────────────


@pytest.mark.parametrize("crafted", [
    lambda book: crafted_zips.rebuilt(book, {"xl/worksheets/sheet2.xml": zipfile.ZIP_BZIP2}),
    lambda book: crafted_zips.rebuilt(book, change={"xl/styles.xml": crafted_zips.with_dtd(
        crafted_zips.part(book, "xl/styles.xml"))}),
])
def test_crafted_original_is_refused_with_the_usual_reason(tmp_path, crafted):
    path = tmp_path / "form.xlsx"
    path.write_bytes(crafted((EXPORT / "form.xlsx").read_bytes()))
    with crafted_zips.within(), pytest.raises(ImportProblem) as e:
        read_source(path, "sheet", SHEET)
    assert e.value.message == extract.BROKEN
