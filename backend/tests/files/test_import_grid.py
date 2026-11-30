"""격자 읽기(app.files.schedule_import.read_grid): 파일 행 번호·병합 칸·칸 색. LLM 은 부르지 않는다. 자료는 모두 가상."""

import io

from openpyxl import Workbook
from openpyxl.formatting.rule import CellIsRule
from openpyxl.styles import PatternFill

from app.files import schedule_import
from app.files.schedule_import import (
    BIG_NO_STYLE,
    CF_NOTE,
    col_letter,
    col_number,
    read_grid,
)
from tests.import_files import put_data, put_fixture


def test_lines_keep_file_row_numbers(session, admin_user):
    g = read_grid(session, put_fixture(session, "titled.xlsx"), None)
    assert [n for n, _ in g.lines][:4] == [1, 2, 4, 5] and g.lines[2][1][:2] == ["번호", "작업명"]
    assert (g.sheet, g.sheets, g.name) == ("공정표", ["공정표"], "titled.xlsx")
    assert g.lines[-1] == (13, ["※ 우천 시 순연"])
    assert g.merges == ((1, 1, 1, 6),) and g.notes == ()


def test_merges(session, admin_user):
    g = read_grid(session, put_fixture(session, "two_row_header.xlsx"), None)
    assert (1, 1, 2, 1) in g.merges and (1, 3, 1, 4) in g.merges and (1, 2, 2, 2) in g.merges
    assert list(g.merges) == sorted(g.merges)
    assert g.fills == {}


def test_fills_are_coloured_columns_only(session, admin_user):
    g = read_grid(session, put_fixture(session, "gantt_bars.xlsx"), None)
    assert g.fills[4] == (3, 4, 5)
    assert 8 not in g.fills
    assert g.fills[9] == (12, 13, 14) and 11 not in g.fills[9]  # K9 는 흰색 채움
    assert set(g.fills) == {4, 5, 6, 7, 9}
    assert (2, 3, 2, 6) in g.merges and (1, 1, 1, 14) in g.merges


def test_csv_has_no_merges_or_fills(session, admin_user):
    g = read_grid(session, put_data(session, "ID,작업\n\nA1,터파기\n".encode(), "plan.csv"), None)
    assert (g.merges, g.fills, g.notes, g.sheet, g.sheets) == ((), {}, (), None, [])
    assert g.lines == [(1, ["ID", "작업"]), (3, ["A1", "터파기"])]


def test_big_workbook_reads_values_without_styles(session, admin_user, monkeypatch):
    fid = put_fixture(session, "gantt_bars.xlsx")
    usual = read_grid(session, fid, None)
    monkeypatch.setattr(schedule_import, "FULL_LOAD_LIMIT", 0)
    g = read_grid(session, fid, None)
    assert g.merges == () and g.fills == {} and BIG_NO_STYLE in g.notes and g.lines == usual.lines


def test_conditional_format_is_noted(session, admin_user):
    wb = Workbook()
    ws = wb.active
    ws.append(["ID", "작업", "기간"])
    ws.append(["A1", "터파기", 5])
    ws.conditional_formatting.add("C2:C9", CellIsRule(operator="greaterThan", formula=["3"],
                                                      fill=PatternFill("solid", fgColor="FF0000")))
    buf = io.BytesIO()
    wb.save(buf)
    g = read_grid(session, put_data(session, buf.getvalue(), "cf.xlsx"), None)
    assert CF_NOTE in g.notes and g.fills == {}


def test_col_letters():
    assert (col_letter(28), col_number("AB"), col_number("a1")) == ("AB", 28, None)
    assert (col_letter(1), col_letter(26), col_letter(27), col_number("A"), col_number("z")) == ("A", "Z", "AA", 1, 26)
