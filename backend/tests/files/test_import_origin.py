"""가져온 행의 원본 연결(Origin): 파일·시트·읽는 법·열 번호·작업 id ↔ 원본 줄 — 표 파일(엑셀·CSV)에만 남는다.

뒤 작업(원본 양식 내보내기)이 이 연결로 원본의 칸을 찾는다. 판독 행(사진·PDF)에는 연결이 없다.
"""

from datetime import date

from app.files.schedule_import import (
    Grid,
    ImportedRow,
    ImportedRows,
    Layout,
    Origin,
    Timeline,
    calendar_of,
    convert,
    read_grid,
    settle,
    table_from,
)
from app.store.tables import FileRow
from tests.import_files import LAYOUTS, PLANS, put_fixture


def rows(session, name: str) -> tuple[ImportedRows, int]:
    fid = put_fixture(session, f"{name}.xlsx")
    return convert(table_from(read_grid(session, fid, None), LAYOUTS[name]), PLANS[name]), fid


def test_convert_keeps_the_origin(session, admin_user):
    got, fid = rows(session, "titled")
    o = got.origin
    assert o.columns == {"id": 1, "name": 2, "duration": 3, "start": 4, "finish": 5}
    assert o.lines == {str(i): i + 4 for i in range(1, 9)} and o.last_line == 12
    assert (o.sheet, o.kind, o.file_id, o.duration_unit, o.days_per_week) == ("공정표", "sheet", fid, "day", None)
    assert o.sha256 == session.get(FileRow, fid).sha256 and o.layout["header_rows"] == [4]
    assert o.layout == LAYOUTS["titled"].model_dump(mode="json")


def test_columns_after_a_timeline_keep_their_file_column():
    ticks = [f"2027-03-{d:02d}" for d in range(1, 13)]
    grid = Grid(1, "막대.xlsx", "S", ["S"], [
        (1, ["번호", "작업명", *[""] * 12, "종료일"]),
        (2, ["", "", *ticks]),
        (3, ["1", "터파기", *[""] * 12, "2027-03-10"]),
    ], sha256="ab" * 32)
    t = table_from(grid, Layout(header_rows=[1], data_start=3,
                                timeline=Timeline(first_col="C", last_col="N", date_row=2, unit="day")))
    assert t.header == ["번호", "작업명", "종료일"] and t.cols == (1, 2, 15)
    assert (t.column_number("종료일"), t.column_number("작업명"), t.column_number(None)) == (15, 2, None)
    assert t.column_number("없는 열") is None and t.sha256 == "ab" * 32


def test_a_table_without_a_timeline_counts_columns_in_order(session, admin_user):
    t = table_from(read_grid(session, put_fixture(session, "titled.xlsx"), None), LAYOUTS["titled"])
    assert t.cols == () and t.column_number("선행") == 6 and t.sha256


def test_gantt_only_file_has_no_date_columns(session, admin_user):
    o = rows(session, "gantt_bars")[0].origin
    assert o.columns["start"] is None and o.columns["finish"] is None and o.duration_unit == "day"


def test_settle_records_days_per_week(session, admin_user):
    got = settle(rows(session, "titled")[0], calendar_of("construction"))
    assert got.origin.days_per_week == 6


ORIGIN = Origin(7, "cd" * 32, "table", None, Layout().model_dump(mode="json"),
                {"id": 1, "name": 2, "duration": None, "start": None, "finish": None}, {"A": 2, "B": 3}, 3, "week", 5)
PLAIN = ImportedRows("표.csv", (ImportedRow(2, "A", "울타리", "0", 5, (), None, None),), (), origin=ORIGIN)


def test_json_round_trip_and_old_payload():
    assert Origin.from_json(ORIGIN.to_json()) == ORIGIN
    assert ImportedRows.from_json(PLAIN.to_json()).origin == ORIGIN
    old = PLAIN.to_json()
    del old["origin"]  # 이 기능 전에 저장한 읽기
    assert ImportedRows.from_json(old).origin is None
    assert ImportedRows.from_json({**old, "origin": None}).origin is None


def test_broken_origin_is_refused():
    for broken in ({"file_id": 1}, {**ORIGIN.to_json(), "kind": "pdf"}, {**ORIGIN.to_json(), "lines": ["A"]},
                   {**ORIGIN.to_json(), "last_line": "끝"}, {**ORIGIN.to_json(), "duration_unit": "year"}):
        try:
            Origin.from_json(broken)
        except (KeyError, TypeError, ValueError):
            continue
        raise AssertionError(broken)


def test_meta_always_has_the_source_key(session, admin_user):
    got, fid = rows(session, "titled")
    assert got.meta()["source"]["file_id"] == fid and got.meta()["source"]["lines"]["1"] == 5
    read = ImportedRows("판독한 일정", (ImportedRow(1, "1", "터파기", "0", 3, None, date(2027, 3, 2), None,
                                                read_by="llm"),), ())
    assert "source" in read.meta() and read.meta()["source"] is None
