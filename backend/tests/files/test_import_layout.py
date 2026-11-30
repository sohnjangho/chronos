"""표 읽는 법(Layout) → Table, LLM 에 줄 격자 글(app.files.schedule_import). LLM 은 부르지 않는다. 자료는 모두 가상."""

import io
from dataclasses import replace
from datetime import date, datetime

import pytest
from openpyxl import Workbook
from openpyxl.styles import PatternFill

from app.files.schedule_import import (
    ANCHOR_NOTE,
    FIRST_ROW,
    GRID_CELL,
    GRID_TEXT_LIMIT,
    NO_COLOURS,
    TICKS_UNREAD,
    Grid,
    Layout,
    Plan,
    Timeline,
    card,
    convert,
    grid_text,
    layout_from,
    read_grid,
    read_table,
    table_from,
)
from tests.import_files import LAYOUTS, PLANS, put_data, put_fixture

BAR = PatternFill("solid", fgColor="4472C4")


def grid_of(session, name: str):
    return read_grid(session, put_fixture(session, name), None)


def xlsx(rows: list[list], fills: dict[int, list[int]] = (), merges: tuple[str, ...] = ()) -> bytes:
    """rows 를 1행부터 적고, fills(행 → 열 번호)를 칠하고, merges 를 병합한 xlsx 바이트."""
    wb = Workbook()
    ws = wb.active
    ws.title = "공정표"
    for values in rows:
        ws.append(values)
    for r, cols in dict(fills).items():
        for c in cols:
            ws.cell(r, c).fill = BAR
    for ref in merges:
        ws.merge_cells(ref)
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


def sheet_grid(session, data: bytes):
    return read_grid(session, put_data(session, data, "plan.xlsx"), None)


@pytest.mark.parametrize("data, name", [
    ("ID,작업,기간\nA1,터파기,5\n\nA2,기초,3\n".encode(), "plan.csv"),
    ("\n\nID,작업,,작업\nA1,터파기,5\n".encode(), "plan.csv"),  # 앞 빈 줄 · 빈 머리 · 겹친 머리
    (xlsx([["ID", "작업", "기간", None, "비고"], ["A1", "터파기", 5], [None], ["A2", "기초", 3, None, None, "끝"]]),
     "plan.xlsx"),
])
def test_first_row_layout_is_todays_table(session, admin_user, data, name):
    fid = put_data(session, data, name)
    t = table_from(read_grid(session, fid, None), FIRST_ROW)
    today = read_table(session, fid, None)
    assert (t.header, t.rows) == (today.header, today.rows)
    assert (t.spans, t.skipped, t.notes, t.layout) == (None, (), (), FIRST_ROW)


def test_title_rows_header_and_skip(session, admin_user):
    grid = grid_of(session, "titled.xlsx")
    t = table_from(grid, LAYOUTS["titled"])
    assert t.header == ["번호", "작업명", "기간(일)", "시작일", "종료일", "선행"] and len(t.rows) == 8
    assert t.skipped == (("B열이 빈 줄", 1),)
    assert t.rows[0][0] == 5 and t.rows[0][1][:3] == ["1", "가설 울타리 설치", "5"] and t.rows[-1][0] == 12
    assert t.layout == LAYOUTS["titled"] and t.spans is None


def test_two_header_rows_join_merged_cells(session, admin_user):
    t = table_from(grid_of(session, "two_row_header.xlsx"), LAYOUTS["two_row_header"])
    assert t.header == ["ID", "작업명", "계획 시작", "계획 종료"]
    assert t.rows[0] == (3, ["", "1. 토목"]) and t.rows[1][1][:2] == ["1-1", "측량·규준틀"]


def test_vertical_merge_in_data_is_filled_but_horizontal_is_not(session, admin_user):
    data = xlsx([["WBS", "작업명", "기간"], [None, "1. 토목"], ["1.1", "터파기", 5], [None, "되메우기", 3]],
                merges=("B2:C2", "A3:A4"))
    t = table_from(sheet_grid(session, data), FIRST_ROW)
    assert t.rows == [(2, ["", "1. 토목"]), (3, ["1.1", "터파기", "5"]), (4, ["1.1", "되메우기", "3"])]


def test_month_week_header_is_counted_from_the_anchor(session, admin_user):
    t = table_from(grid_of(session, "gantt_bars.xlsx"), LAYOUTS["gantt_bars"])
    assert t.header == ["번호", "작업명"] and (t.span_unit, t.span_read_by, t.needs_anchor) == ("week", "llm", False)
    assert t.spans[4] == (date(2027, 3, 1), date(2027, 3, 21)) and t.spans[8] == (None, None)  # 3주 칠한 줄 · 색 없는 줄
    assert ANCHOR_NOTE.format("2027-03-01") in t.notes
    assert t.rows[0] == (4, ["1", "가설 공사"]) and sorted(t.spans) == [n for n, _ in t.rows]


def test_real_date_ticks_are_read_from_the_file(session, admin_user):
    ticks = [datetime(2027, 3, 1), datetime(2027, 3, 8), datetime(2027, 3, 15), "?"]
    data = xlsx([["번호", "작업명", *ticks], [1, "터파기"], [2, "기초"], [3, "골조"], [4, "자재"]],
                fills={2: [3, 4], 3: [5], 4: [6], 5: []})
    layout = Layout(timeline=Timeline(first_col="C", last_col="F", date_row=1, unit="week",
                                      anchor_date=date(2030, 1, 1)))
    t = table_from(sheet_grid(session, data), layout)
    assert t.header == ["번호", "작업명"] and (t.span_unit, t.span_read_by, t.needs_anchor) == ("week", "file", False)
    assert t.spans == {2: (date(2027, 3, 1), date(2027, 3, 14)), 3: (date(2027, 3, 15), date(2027, 3, 21)),
                       4: (None, None), 5: (None, None)}
    assert t.notes == ("눈금 날짜를 읽지 못한 작업 1개는 날짜 없이 가져옵니다.",)


def test_day_ticks_end_on_the_same_day(session, admin_user):
    data = xlsx([["작업명", "2027-03-02", "2027-03-03"], ["터파기"]], fills={2: [2, 3]})
    t = table_from(sheet_grid(session, data), Layout(timeline=Timeline(first_col="B", last_col="C", date_row=1,
                                                                       unit="day")))
    assert t.spans == {2: (date(2027, 3, 2), date(2027, 3, 3))} and t.header == ["작업명"]


def test_month_unit_from_anchor_and_month_end(session, admin_user):
    data = xlsx([["번호", "작업명", "1월", "2월", "3월"], [1, "터파기"], [2, "기초"]], fills={2: [4], 3: [3, 4, 5]})
    layout = Layout(timeline=Timeline(first_col="C", last_col="E", date_row=1, unit="month",
                                      anchor_date=date(2027, 1, 1)))
    t = table_from(sheet_grid(session, data), layout)
    assert t.spans == {2: (date(2027, 2, 1), date(2027, 2, 28)), 3: (date(2027, 1, 1), date(2027, 3, 31))}
    assert (t.span_unit, t.span_read_by) == ("month", "llm")


def test_text_ticks_without_anchor_need_an_answer(session, admin_user):
    layout = LAYOUTS["gantt_bars"]
    layout = layout.model_copy(update={"timeline": layout.timeline.model_copy(update={"anchor_date": None})})
    t = table_from(grid_of(session, "gantt_bars.xlsx"), layout)
    assert t.spans is None and t.needs_anchor is True and TICKS_UNREAD in t.notes
    assert t.header == ["번호", "작업명"] and not any(n.startswith("눈금이 날짜 칸이 아니어서") for n in t.notes)


def test_bad_anchor_is_only_that_field(session, admin_user):
    grid = grid_of(session, "gantt_bars.xlsx")
    base = {"header_rows": [2, 3], "data_start": 4, "timeline": {"first_col": "C", "last_col": "N", "date_row": 3,
                                                                 "unit": "week"}}
    for bad in ("2027-13", "1899-12-31", "2200-01-01", "3월", 20270301):
        got = layout_from({**base, "timeline": {**base["timeline"], "anchor_date": bad}}, grid)
        assert got is not None and got.timeline.anchor_date is None and got.timeline.last_col == "N", bad
    good = layout_from({**base, "timeline": {**base["timeline"], "anchor_date": "2027-03-01"}}, grid)
    assert good == LAYOUTS["gantt_bars"]


def test_no_colours_drop_the_timeline(session, admin_user):
    grid = replace(grid_of(session, "gantt_bars.xlsx"), fills={})
    t = table_from(grid, LAYOUTS["gantt_bars"])
    assert t.spans is None and NO_COLOURS in t.notes and t.needs_anchor is False and t.header == ["번호", "작업명"]


def test_grid_notes_are_kept(session, admin_user):
    grid = replace(grid_of(session, "gantt_bars.xlsx"), fills={}, notes=("앞 알림",))
    assert table_from(grid, LAYOUTS["gantt_bars"]).notes == ("앞 알림", NO_COLOURS)


@pytest.mark.parametrize("bad", [{"header_rows": []}, {"header_rows": [3]}, {"header_rows": [4], "data_start": 4},
                                 {"header_rows": [1, 2, 4, 5]}, {"skip_if_blank_col": "ZZZ"}, {"header_rows": "4"},
                                 {"timeline": {"first_col": "N", "last_col": "C", "date_row": 2, "unit": "week"}}])
def test_unusable_layout_is_none(bad, session, admin_user):
    assert layout_from(bad, grid_of(session, "titled.xlsx")) is None  # ①: 3행은 빈 줄


@pytest.mark.parametrize("bad", [
    None, "layout", [], {"header_rows": [3, 2], "data_start": 4}, {"header_rows": [0, 2], "data_start": 4},
    {"header_rows": [2, 3], "data_start": 4, "skip_if_blank_col": "b"},
    {"header_rows": [2, 3], "data_start": 4, "timeline": {"first_col": "N", "last_col": "C", "date_row": 3,
                                                          "unit": "week"}},
    {"header_rows": [2, 3], "data_start": 4, "timeline": {"first_col": "C", "last_col": "O", "date_row": 3,
                                                          "unit": "week"}},
    {"header_rows": [2, 3], "data_start": 4, "timeline": {"first_col": "C", "last_col": "N", "date_row": 4,
                                                          "unit": "week"}},
    {"header_rows": [2, 3], "data_start": 4, "timeline": {"first_col": "C", "last_col": "N", "date_row": 0,
                                                          "unit": "week"}},
    {"header_rows": [2, 3], "data_start": 4, "timeline": {"first_col": "C", "last_col": "N", "date_row": 3,
                                                          "unit": "year"}},
])
def test_unusable_gantt_layout_is_none(bad, session, admin_user):
    assert layout_from(bad, grid_of(session, "gantt_bars.xlsx")) is None


def test_layout_ignores_unknown_keys(session, admin_user):
    got = layout_from({"header_rows": [4], "data_start": 5, "skip_if_blank_col": "B", "reason": "제목 두 줄"},
                      grid_of(session, "titled.xlsx"))
    assert got == LAYOUTS["titled"]
    base = {"header_rows": [2, 3], "data_start": 4, "sheet": "공정표"}
    timeline = {"first_col": "C", "last_col": "N", "date_row": 3, "unit": "week", "anchor_date": "2027-03-01", "x": 1}
    got = layout_from({**base, "timeline": timeline}, grid_of(session, "gantt_bars.xlsx"))
    assert got == LAYOUTS["gantt_bars"].model_copy(update={"sheet": "공정표"})


def test_grid_text_shape(session, admin_user):
    text = grid_text(grid_of(session, "titled.xlsx"))
    lines = text.split("\n")
    assert lines[:5] == ["파일: titled.xlsx · 시트: 공정표 (모든 시트: 공정표)",
                         "전체 13줄 · 열 A~F · 앞 40줄(빈 줄 포함, 칸은 30자까지):",
                         "   | A | B | C | D | E | F",
                         " 1 | 5층 사무동 신축공사 공정표",
                         " 2 | 작성: 가상건설 공무팀"]
    assert " 3 |" in lines and " 4 | 번호 | 작업명 | 기간(일) | 시작일 | 종료일 | 선행" in lines
    assert "13 | ※ 우천 시 순연" in lines and "병합: A1:F1" in lines and not any(x.startswith("색칠") for x in lines)
    csv_text = grid_text(read_grid(session, put_data(session, "ID,작업\nA1,터파기\n".encode(), "plan.csv"), None))
    assert csv_text.split("\n")[:3] == ["파일: plan.csv", "전체 2줄 · 열 A~B · 앞 40줄(빈 줄 포함, 칸은 30자까지):",
                                        "   | A | B"]
    assert not any(x.startswith("병합") for x in csv_text.split("\n"))


def test_grid_text_shows_colour_runs_and_cuts_at_40_rows_and_30_cols(session, admin_user):
    gantt = grid_text(grid_of(session, "gantt_bars.xlsx")).split("\n")
    assert gantt[-1] == "색칠(행: 열 범위): 4: C~E · 5: E~G · 6: G~I · 7: J~M · 9: L~N"
    long = "가" * 40
    rows = [["작업명", long], *[[f"작업 {k}"] for k in range(2, 36)], [f"v{k}" for k in range(1, 36)],
            *[[f"작업 {k}"] for k in range(37, 51)]]
    data = xlsx(rows, fills={3: [2, 3, 5], 45: [2]}, merges=("B10:C10", "B45:C45"))
    lines = grid_text(sheet_grid(session, data)).split("\n")
    assert lines[1] == "전체 50줄 · 열 A~AI · 앞 40줄(빈 줄 포함, 칸은 30자까지):"
    assert lines[2] == ("   | A | B | C | D | E | F | G | H | I | J | K | L | M | N | O | P | Q | R | S | T | U | V | W | X"
                        " | Y | Z | AA | AB | AC | AD")
    assert lines[3] == f" 1 | 작업명 | {long[:GRID_CELL]}…"
    assert lines[38] == "36 | " + " | ".join(f"v{k}" for k in range(1, 31)) + " … (+5칸, 끝 열 AI, 끝 값 v35)"
    assert lines[42] == "40 | 작업 40" and not any(x.startswith("41 |") for x in lines)
    assert lines[43:] == ["병합: B10:C10", "색칠(행: 열 범위): 3: B~C, E"]


def odd_grid(cell: str = "a") -> Grid:
    """이상한 격자: 이름 200자 · 시트 200개(이름 60자) · 앞 40줄에 병합 500개 · 1행은 한 칸 건너 색칠 1000구간."""
    merges = sorted((1 + k % 40, 2 * (k // 40) + 1, 1 + k % 40, 2 * (k // 40) + 2) for k in range(500))
    return Grid(1, "가" * 200 + ".xlsx", "시" * 60, ["시" * 60] + [f"시트{k}" for k in range(199)],
                [(n, [cell] * 30) for n in range(1, 41)], tuple(merges), {1: tuple(range(1, 2000, 2)), 2: (1, 2)})


def test_grid_text_caps_every_line():
    lines = grid_text(odd_grid()).split("\n")
    assert lines[0].startswith(f"파일: {'가' * 80} … (+125) · 시트: {'시' * 40} … (+20) (모든 시트: {'시' * 40} … (+20), 시트0,")
    assert lines[0].endswith(", 시트28 … (+170))")
    merges = next(x for x in lines if x.startswith("병합: "))
    assert merges.count(":") == 101 and merges.endswith(" … (+400)")
    colours = next(x for x in lines if x.startswith("색칠"))
    assert colours.startswith("색칠(행: 열 범위): 1: A, C, E,") and colours.endswith(" … (+980) · 2: A~B")
    assert len("\n".join(lines)) <= GRID_TEXT_LIMIT


def test_grid_text_has_a_total_limit():
    text = grid_text(odd_grid("나" * 40))
    assert len(text) <= GRID_TEXT_LIMIT and text.endswith("\n(길어서 줄였습니다)")


@pytest.mark.parametrize("name", ["titled.xlsx", "two_row_header.xlsx", "gantt_bars.xlsx", "p6_export.xlsx"])
def test_fixture_grid_texts_are_not_cut(session, admin_user, name):
    text = grid_text(grid_of(session, name))
    assert " … (+" not in text and "길어서 줄였습니다" not in text


@pytest.mark.parametrize("parsed, usable", [
    ({"header_rows": [10**9], "data_start": 10**9 + 1}, False),
    ({"header_rows": [2, 3], "data_start": 4, "timeline": {"first_col": "C", "last_col": "N", "date_row": 10**9,
                                                           "unit": "week"}}, False),
    ({"header_rows": [2, 3], "data_start": 10**9}, True),
])
def test_huge_numbers_in_a_layout(session, admin_user, parsed, usable):
    grid = grid_of(session, "gantt_bars.xlsx")
    got = layout_from(parsed, grid)
    assert (got is not None) is usable
    if got is not None:
        assert table_from(grid, got).rows == []


@pytest.mark.parametrize("name", ["titled", "two_row_header", "gantt_bars", "p6_export"])
def test_card_counts_the_rows_that_convert_imports(session, admin_user, name):
    """카드의 작업 수 = 가져올 작업 수(convert) — 묶음 제목 줄(two_row_header)은 작업이 아니다."""
    t = table_from(grid_of(session, f"{name}.xlsx"), LAYOUTS[name])
    assert card(t, PLANS[name])["rows"] == len(convert(t, PLANS[name]).rows)


def test_group_title_rows_are_not_counted_as_tasks_or_blank_durations(session, admin_user):
    data = xlsx([["번호", "작업명", "기간"], [None, "1. 토목"], [1, "터파기", 5], [2, "되메우기", 3], [None, "2. 골조"],
                 [3, "기초 타설", 4]])
    t = table_from(sheet_grid(session, data), Layout(group_rows=True))
    plan = Plan(id_col="번호", name_col="작업명", duration_col="기간")
    got = card(t, plan)
    assert got["rows"] == len(convert(t, plan).rows) == 3
    assert not any(m.startswith("기간 빈 칸") for m in got["missing"]) and got["blank_rows"] == 3  # 선행 열이 없어 셋 다 빈 칸


def test_table_keeps_the_skipped_rows(session, admin_user):
    t = table_from(grid_of(session, "titled.xlsx"), LAYOUTS["titled"])
    assert t.skipped_rows == ((13, ["※ 우천 시 순연"]),) and t.skipped == (("B열이 빈 줄", len(t.skipped_rows)),)


def test_detect_prompt_says_the_two_judgments_are_independent():
    from app.agent.generation_steps import PROMPTS
    text = (PROMPTS / "import_detect.md").read_text(encoding="utf-8")
    assert "함께 쓸 수 있다" in text and "duration_basis" in text
