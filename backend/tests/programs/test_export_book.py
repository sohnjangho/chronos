"""내보내기 「책」: 간트 책·스케줄표 책·미리보기·파일 이름(설계 4절)."""

import re
from dataclasses import replace
from datetime import date, timedelta
from pathlib import Path

import pytest

from app.core.model import Relation, WbsNode
from app.programs.export.book import (
    BUMPED,
    CUT,
    FILL,
    MAX_BAR_COLS,
    PREVIEW_ROWS,
    BookOptions,
    file_name,
    preview,
    safe_file_name,
)
from app.programs.export.book_gantt import TABLE_COLUMNS, gantt_book, table_book
from app.programs.export.rows import ordered
from app.programs.schedule.service import get_view
from tests import schedules
from tests.schedules import make, task

T = date(2027, 7, 16)
HEAD = 11  # 막대 칸 앞의 고정 칸 수
FRONTEND = Path(__file__).resolve().parents[3] / "frontend" / "src"


def _view(session, schedule):
    return get_view(session, schedules.store(session, schedule))


@pytest.fixture
def view(session):
    """A(3, 실적 시작 3/1) → B(2) 는 크리티컬, C(1) 는 여유 있음. Data Date 3/2.

    계산값: A 3/1~3/4 · B 3/5~3/8 · C 3/2(Data Date 로 밀림) · 완료 3/8.
    """
    s = make(
        [task("A", 3, actual_start=date(2027, 3, 1), progress=0.3), task("B", 2), task("C", 1)],
        [Relation("A", "B")],
    )
    return _view(session, replace(s, data_date=date(2027, 3, 2)))


@pytest.fixture
def view_3_years(session):
    return _view(session, make([task("A", 750)]))


@pytest.fixture
def view_80(session):
    return _view(session, make([task(f"A{i:02d}", 1) for i in range(80)]))


def _head(sheet):
    return [c.value for c in sheet.rows[sheet.head_rows - 1]]


def _row(sheet, aid):
    return next(r for r in sheet.rows[sheet.head_rows:] if r[1].value == aid)


def _row_by_id(sheet, aid):  # 스케줄표: ID 가 첫 칸
    return next(r for r in sheet.rows[sheet.head_rows:] if r[0].value == aid)


def _act(view, aid):
    return next(a for a in view.activities if a.id == aid)


def _days(view):
    """일 단위 막대 칸의 날짜: 가장 이른 시작 ~ 완료일(달력 날)."""
    first = min(a.es for a in view.activities)
    return [first + timedelta(days=n) for n in range((view.finish - first).days + 1)]


def _bar_fills(view, aid, colour):
    """보기 자료의 es~ef 가 막대, 그 밖에서 기준일 칸만 기준일 칠."""
    a = _act(view, aid)
    return [colour if a.es <= d <= a.ef else (FILL["data_date"] if d == view.data_date else None) for d in _days(view)]


def test_gantt_book_has_three_sheets_and_the_fixed_header(view):
    b = gantt_book(view, BookOptions(), today=T)
    assert [s.name for s in b.sheets] == ["일정", "선후 관계", "요약"]
    assert [c.value for c in b.sheets[0].rows[0][:11]] == ["WBS", "ID", "작업명", "기간", "시작", "종료", "여유", "크리티컬", "진척(%)", "실적 시작", "실적 종료"]
    assert all(c.bold and c.fill == FILL["head"] for c in b.sheets[0].rows[0])
    assert len(b.sheets[0].widths) == len(b.sheets[0].rows[0])


def test_dates_and_numbers_keep_their_kind(view):
    s = gantt_book(view, BookOptions(), today=T).sheets[0]
    a = next(x for x in view.activities if x.id == "A")
    row = _row(s, "A")
    assert (row[4].kind, row[4].value) == ("date", a.es)
    assert (row[5].kind, row[5].value) == ("date", a.ef)
    assert (row[3].kind, row[3].value) == ("number", a.od)
    assert (row[6].kind, row[6].value) == ("number", a.tf)
    assert (row[2].kind, row[2].value) == ("text", "작업 A")
    assert (row[8].kind, row[8].value) == ("number", 30)
    assert (row[9].kind, row[9].value) == ("date", date(2027, 3, 1))
    assert row[10].kind == "blank"


def test_float_row_cells_are_the_view_values(view):
    c = _act(view, "C")
    assert not c.critical and c.tf > 0
    row = _row(gantt_book(view, BookOptions(), today=T).sheets[0], "C")
    assert [(x.kind, x.value) for x in row[4:8]] == [("date", c.es), ("date", c.ef), ("number", c.tf), ("text", "")]
    table = table_book(view, BookOptions(columns=["id", "es", "ef", "tf", "ff"]), today=T).sheets[0]
    assert [x.value for x in _row_by_id(table, "C")[1:]] == [c.es, c.ef, c.tf, c.ff]


def test_formula_like_text_stays_text(session):
    v = _view(session, make([task("=A1", 1, name="+SUM(1)")]))
    row = _row(gantt_book(v, BookOptions(), today=T).sheets[0], "=A1")
    assert (row[1].kind, row[2].kind, row[2].value) == ("text", "text", "+SUM(1)")


def test_bars_are_coloured_by_criticality_and_groups_are_bold(view):
    s = gantt_book(view, BookOptions(bar_unit="day"), today=T).sheets[0]
    group = s.rows[1]
    assert group[0].value == "1" and group[2].value == "골조"
    assert all(c.bold and c.fill == FILL["group"] for c in group[:HEAD])
    a, c = _row(s, "A"), _row(s, "C")
    assert a[7].value == "●" and c[7].value == ""
    assert _act(view, "A").critical and not _act(view, "C").critical
    # 기대값을 글자로 박지 않고 보기 자료(es·ef·finish·data_date)에서 끌어온다(Task 2 검토)
    assert _head(s)[HEAD:] == [f"{d.month}/{d.day}" for d in _days(view)]
    assert [x.fill for x in a[HEAD:]] == _bar_fills(view, "A", FILL["critical"])
    assert [x.fill for x in c[HEAD:]] == _bar_fills(view, "C", FILL["float"])


def test_data_date_column_is_marked(view):
    s = gantt_book(view, BookOptions(bar_unit="day"), today=T).sheets[0]
    col = HEAD + _days(view).index(view.data_date)
    assert _row(s, "B")[col].fill == FILL["data_date"]  # B 는 3/5 부터라 3/2 칸은 막대가 아니다
    assert s.rows[1][col].fill == FILL["data_date"]  # 묶음 줄의 막대 칸도
    assert _row(s, "A")[col].fill == FILL["critical"]  # 막대는 막대 색 그대로
    assert _row(s, "B")[col + 1].fill is None


def test_week_and_month_headers(view):
    week = gantt_book(view, BookOptions(), today=T).sheets[0]
    month = gantt_book(view, BookOptions(bar_unit="month"), today=T).sheets[0]
    assert _head(week)[HEAD:] == ["3/1", "3/8"]  # 그 주 월요일
    assert _head(month)[HEAD:] == ["27.3"]


def test_plan_option_uses_plan_dates(view):
    acts = [a.model_copy(update={"plan_start": date(2027, 2, 1), "plan_finish": date(2027, 2, 3)}) if a.id == "A" else a.model_copy(update={"plan_start": None, "plan_finish": None}) for a in view.activities]
    v = view.model_copy(update={"activities": acts})
    s = gantt_book(v, BookOptions(use_plan=True, bar_unit="day"), today=T).sheets[0]
    assert [_row(s, "A")[i].value for i in (4, 5)] == [date(2027, 2, 1), date(2027, 2, 3)]
    assert [_row(s, "B")[i].kind for i in (4, 5)] == ["blank", "blank"]
    assert _head(s)[HEAD] == "2/1"


def test_too_many_bar_columns_bumps_the_unit(view_3_years):  # 일 단위 1,000일 → 주 단위
    b = gantt_book(view_3_years, BookOptions(bar_unit="day"), today=T)
    assert len(b.sheets[0].rows[0]) - 11 <= MAX_BAR_COLS and BUMPED.format("주") in b.notes


def test_too_many_weeks_bumps_twice_to_months(session):  # 2,200 근무일 ≈ 440주
    v = _view(session, make([task("A", 2200)]))
    for unit in ("day", "week"):
        b = gantt_book(v, BookOptions(bar_unit=unit), today=T)
        assert b.notes == (BUMPED.format("월"),)
        first = _act(v, "A").es
        assert _head(b.sheets[0])[HEAD] == f"{first.year % 100:02d}.{first.month}"
        assert len(b.sheets[0].rows[0]) - HEAD <= MAX_BAR_COLS


def test_more_than_400_months_is_cut(session):  # 9,000 근무일 ≈ 34년 > 400달
    v = _view(session, make([task("A", 9000)]))
    a = _act(v, "A")
    assert (v.finish.year - a.es.year) * 12 + v.finish.month - a.es.month + 1 > MAX_BAR_COLS
    b = gantt_book(v, BookOptions(), today=T)
    s = b.sheets[0]
    end = a.es.year * 12 + a.es.month - 1 + MAX_BAR_COLS - 1  # 400번째 달
    assert len(s.rows[0]) - HEAD == MAX_BAR_COLS == len(s.widths) - HEAD
    assert _head(s)[-1] == f"{end // 12 % 100:02d}.{end % 12 + 1}"
    assert b.notes == (BUMPED.format("월"), CUT.format(f"{end // 12}년 {end % 12 + 1}월"))
    assert all(x.fill == FILL["critical"] for x in _row(s, "A")[HEAD:])


def test_sheet_filter(view):
    assert [s.name for s in gantt_book(view, BookOptions(sheets=["일정"]), today=T).sheets] == ["일정"]


def test_relations_and_summary_sheets(view):
    b = gantt_book(view, BookOptions(), today=T)
    rel = b.sheets[1]
    assert [c.value for c in rel.rows[0]] == ["선행", "후행", "종류", "간격"]
    assert [(c.value, c.kind) for c in rel.rows[1]] == [("A", "text"), ("B", "text"), ("FS", "text"), (0, "number")]
    summary = {r[0].value: r[1].value for r in b.sheets[2].rows if len(r) > 1}
    assert summary["일정 이름"] == "시험 일정" and summary["버전"] == view.version
    assert summary["기준일"] == date(2027, 3, 2) and summary["완료일"] == view.finish
    assert summary["작업 수"] == 3 and summary["크리티컬 수"] == view.summary.critical_count
    rows = b.sheets[2].rows
    i = next(n for n, r in enumerate(rows) if r and r[0].value == "묶음")
    assert [c.value for c in rows[i]] == ["묶음", "시작", "종료"]
    assert [c.value for c in rows[i + 1]] == ["1 골조", date(2027, 3, 1), view.finish]


def test_table_book_follows_the_visible_columns(view):
    s = table_book(view, BookOptions(columns=["id", "name", "od", "es", "zzz"]), today=T)
    assert [c.value for c in s.sheets[0].rows[0]] == ["ID", "이름", "OD", "ES"] and any("zzz" in n for n in s.notes)


def test_table_book_texts_match_the_screen(view):
    s = table_book(view, BookOptions(columns=["id", "kind", "status", "preds", "wbs", "progress", "es"]), today=T).sheets[0]
    assert [r[0].value for r in s.rows[1:]] == ["A", "B", "C"]  # 작업 줄만
    b = next(r for r in s.rows if r[0].value == "B")
    assert [c.value for c in b[1:5]] == ["작업", "계획 내", "A", "1 골조"]
    assert (b[5].kind, b[6].kind) == ("number", "date")


def test_table_book_default_columns(view):
    s = table_book(view, BookOptions(), today=T).sheets[0]
    assert [c.value for c in s.rows[0]] == ["ID", "이름", "유형", "WBS", "가중치(%)", "OD", "RD", "Plan 시작", "Plan 종료", "Actual 시작", "Actual 종료", "진도(%)", "상태", "TF", "FF", "선행"]


def test_status_and_preds_text():
    from app.programs.export.book_gantt import status_text

    assert status_text("late +3") == "지연 +3일" and status_text("early -2") == "선행 -2일" and status_text("done") == "완료" and status_text("weird") == "weird"


@pytest.mark.skipif(not FRONTEND.is_dir(), reason="frontend 폴더가 없다(Docker backend 컨테이너)")
def test_table_columns_match_the_screen():
    text = (FRONTEND / "shared/schedule/columns.tsx").read_text(encoding="utf-8")
    keys = re.findall(r"key: '(\w+)'", text)
    assert set(keys) <= set(TABLE_COLUMNS)
    for key, header in re.findall(r"key: '(\w+)', header: '([^']+)'", text):
        assert TABLE_COLUMNS[key] == header


def test_draft_stamp_is_the_first_row(view):
    stamp = "초안 · 저장 전 · 2026-11-30 14:20"
    b = gantt_book(view, BookOptions(), today=T, stamp=stamp)
    # 최종 검토 B-M3: 「선후 관계」에도 — 초안 책의 모든 시트 첫 줄(전에는 「일정」·「요약」만)
    for s in b.sheets:
        assert s.rows[0][0].value == stamp and len(s.rows[0]) == 1 and s.head_rows == 2
    assert _head(b.sheets[0])[0] == "WBS"


def test_file_names(view):
    assert file_name("5층/사무동: 신축", 5, "gantt", date(2027, 7, 16)) == "5층사무동 신축_v5_간트_2027-07-16.xlsx"
    assert file_name("일정", None, "table", date(2027, 7, 16)) == "일정_스케줄표_2027-07-16.xlsx"
    assert safe_file_name('..\\a:b*?"<>|\n') == "ab" and safe_file_name(" . ") == "내보내기"
    assert gantt_book(view, BookOptions(), today=T).file_name == f"시험 일정_v{view.version}_간트_2027-03-02.xlsx"
    assert table_book(view, BookOptions(file_name="내/보고"), today=T).file_name == "내보고.xlsx"
    assert table_book(view, BookOptions(file_name="a.XLSX"), today=T).file_name == "a.XLSX"


def test_preview_cuts_at_fifty_rows_and_counts_all(view_80):
    p = preview(gantt_book(view_80, BookOptions(), today=T))
    s = p["sheets"][0]
    assert len(s["rows"]) == PREVIEW_ROWS and s["total_rows"] == 82  # 머리 + 묶음 + 80
    assert s["rows"][0][0] == {"v": "WBS", "k": "text", "fill": FILL["head"], "bold": True}
    assert s["rows"][2][4] == {"v": "2027-03-01", "k": "date", "fill": None, "bold": False}
    # Task 10: 화면의 시트 고르기가 쓸 all_sheets(이 대상의 모든 시트 이름)를 더했다
    assert set(p) == {"file_name", "notes", "all_sheets", "sheets"}
    assert set(s) == {"name", "widths", "head_rows", "total_rows", "rows"}


def test_ordered_walks_groups_then_own_activities_then_subgroups(session):
    s = make([task("A", 1, wbs="1.1"), task("B", 1), task("C", 1)])
    v = _view(session, replace(s, wbs=(*s.wbs, WbsNode("1.1", "기초", "1"))))
    v = v.model_copy(update={"activities": [a.model_copy(update={"wbs": "9"}) if a.id == "C" else a for a in v.activities]})
    got = [(k, d, x.code if k == "group" else x.id) for k, d, x in ordered(v)]
    assert got == [("group", 0, "1"), ("activity", 1, "B"), ("group", 1, "1.1"), ("activity", 2, "A"), ("group", 0, "9"), ("activity", 1, "C")]


def test_book_options_reject_unknown_keys():
    with pytest.raises(ValueError):
        BookOptions(zzz=1)
