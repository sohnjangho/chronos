"""원본 양식 — xlsx 꾸러미에서 그 칸만 고치기(xlsx_patch). 고친 사본을 openpyxl 로 다시 열어 (가) 적은 칸은 새 값,
(나) 그 밖의 모든 칸의 값·서식·병합·시트 목록은 원본과 같고, (다) 꾸러미의 다른 부분은 바이트가 같은지 본다."""

import hashlib
import io
import re
import zipfile
from datetime import date

import pytest
from openpyxl import load_workbook

from app.files import xlsx_patch
from app.files.original_edits import OriginalOptions, build_edits, read_source
from app.files.xlsx_patch import (
    TOO_BIG,
    UNREADABLE,
    PatchProblem,
    Write,
    check_xlsx,
    patch_xlsx,
    writes_of,
)
from tests.export_kit import EXPORT, linked, moved, with_added
from tests.files.test_original_edits import _real
from tests.import_files import FIXTURES

SRC = (EXPORT / "form.xlsx").read_bytes()
SHEET = "전체공정"
SHEET_PART = "xl/worksheets/sheet2.xml"
MAIN = "http://schemas.openxmlformats.org/spreadsheetml/2006/main"


def _book(data: bytes, data_only: bool = False):
    return load_workbook(io.BytesIO(data), data_only=data_only)


def every_other_cell_is_equal(a, b, changed: set[str], sheet: str = SHEET) -> bool:
    """모든 시트의 모든 칸(changed 는 sheet 의 칸 주소): 값(수식 글 포함)·style_id·표시 꼴이 같다."""
    for name in a.sheetnames:
        wa, wb = a[name], b[name]
        coords = {c.coordinate for row in wa.iter_rows() for c in row} | {c.coordinate for row in wb.iter_rows() for c in row}
        for k in coords:
            if name == sheet and k in changed:
                continue
            ca, cb = wa[k], wb[k]
            if (ca.value, ca.style_id, ca.number_format) != (cb.value, cb.style_id, cb.number_format):
                return False
    return True


def merged_ranges(wb) -> dict[str, set[str]]:
    return {ws.title: {str(r) for r in ws.merged_cells.ranges} for ws in wb.worksheets}


def _parts(data: bytes) -> list[tuple[str, str]]:
    """(부분 이름, 푼 바이트의 sha256) — 꾸러미 안 차례대로."""
    with zipfile.ZipFile(io.BytesIO(data)) as z:
        return [(i.filename, hashlib.sha256(z.read(i)).hexdigest()) for i in z.infolist()]


def _part(data: bytes, name: str) -> str:
    with zipfile.ZipFile(io.BytesIO(data)) as z:
        return z.read(name).decode()


def _rebuilt(data: bytes, change: dict[str, object]) -> bytes:
    """꾸러미의 부분을 바꾼 사본(시험용 원본 만들기): change = {이름: 새 글 | 글을 받아 글을 내는 함수}. 없는 이름은 끝에 더한다."""
    out = io.BytesIO()
    with zipfile.ZipFile(io.BytesIO(data)) as zin, zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as zout:
        for info in zin.infolist():
            got = change.get(info.filename)
            body = zin.read(info)
            if got is not None:
                body = (got(body.decode()) if callable(got) else got).encode()
            zout.writestr(info.filename, body)
        for name, got in change.items():
            if name not in zin.namelist():
                zout.writestr(name, got)
    return out.getvalue()


def _sheet_xml(data: bytes, fn) -> bytes:
    return _rebuilt(data, {SHEET_PART: fn})


def test_only_the_listed_cells_change():                         # spec 10절 둘째 줄
    out = patch_xlsx(SRC, SHEET, [Write(5, 4, date(2027, 3, 9), "date"), Write(5, 6, 7, "number"),
                                  Write(10, 4, "2027.04.05", "text")])
    a, b = _book(SRC), _book(out)
    assert (b[SHEET]["D5"].value.date(), b[SHEET]["F5"].value, b[SHEET]["D10"].value) == (date(2027, 3, 9), 7, "2027.04.05")
    assert b[SHEET]["D5"].number_format == a[SHEET]["D5"].number_format
    assert every_other_cell_is_equal(a, b, changed={"D5", "F5", "D10"})     # 모든 시트: 값·수식 글·style_id
    assert merged_ranges(a) == merged_ranges(b) and a.sheetnames == b.sheetnames
    assert (b[SHEET].page_setup.orientation, b[SHEET].page_setup.paperSize) == ("landscape", a[SHEET].page_setup.paperSize)
    assert len(b["공종별 집계"]._charts) == 1


def test_other_parts_are_byte_identical():
    """고친 시트·workbook.xml 밖의 모든 부분(차트·도형·스타일·인쇄 설정 rels …)은 푼 바이트가 같고 부분 차례도 같다."""
    src = _rebuilt(SRC, {"xl/workbook.xml": lambda x: x.replace(' fullCalcOnLoad="1"', "")})  # workbook.xml 도 바뀌게
    out = patch_xlsx(src, SHEET, [Write(5, 4, date(2027, 3, 9), "date")])
    before, after = _parts(src), _parts(out)
    assert [n for n, _ in before] == [n for n, _ in after]
    changed = {n for (n, h), (_, h2) in zip(before, after, strict=True) if h != h2}
    assert changed == {SHEET_PART, "xl/workbook.xml"}
    with zipfile.ZipFile(io.BytesIO(src)) as z1, zipfile.ZipFile(io.BytesIO(out)) as z2:
        assert [i.compress_type for i in z1.infolist()] == [i.compress_type for i in z2.infolist()]


def test_formulas_are_kept_and_recalculation_is_requested():
    src = _rebuilt(SRC, {"xl/workbook.xml": lambda x: x.replace(' fullCalcOnLoad="1"', "")})
    out = patch_xlsx(src, SHEET, [Write(8, 4, date(2027, 3, 9), "date")])
    assert _book(out)[SHEET]["E8"].value == "=D8+F8-1"
    assert '<calcPr calcId="124519" fullCalcOnLoad="1" />' in _part(out, "xl/workbook.xml")


@pytest.mark.parametrize("workbook, want", [
    ('<sheets><sheet name="a" sheetId="1" r:id="rId1"/></sheets><definedNames />',
     '<definedNames /><calcPr fullCalcOnLoad="1"/>'),
    (('<sheets><sheet name="a" sheetId="1" r:id="rId1"/></sheets><definedNames><definedName name="x">a!$A$1</definedName>'
      '</definedNames>'), '</definedNames><calcPr fullCalcOnLoad="1"/>'),
    (('<sheets><sheet name="a" sheetId="1" r:id="rId1"/></sheets><externalReferences><externalReference r:id="rId9"/>'
      '</externalReferences>'), '</externalReferences><calcPr fullCalcOnLoad="1"/>'),
    ('<sheets><sheet name="a" sheetId="1" r:id="rId1"/></sheets>', '</sheets><calcPr fullCalcOnLoad="1"/>'),
    ('<sheets><sheet name="a" sheetId="1" r:id="rId1"/></sheets><calcPr calcId="1" fullCalcOnLoad="0"/>',
     '<calcPr calcId="1" fullCalcOnLoad="1"/>'),
])
def test_recalculation_is_requested_in_every_workbook_shape(workbook, want):
    head = f'<workbook xmlns="{MAIN}" xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships">'
    got = xlsx_patch._recalc(f"{head}{workbook}</workbook>")
    assert want in got and got.count("calcPr") == 1


def test_writing_onto_a_formula_cell_is_refused():
    with pytest.raises(PatchProblem):
        patch_xlsx(SRC, SHEET, [Write(8, 5, date(2027, 3, 9), "date")])


SHARED = (f'<sst xmlns="{MAIN}" count="2" uniqueCount="2"><si><t>가설 울타리 설치</t></si><si><t>3/6</t></si></sst>')


def _with_shared_strings(data: bytes) -> bytes:
    """C4 · D11 을 공유 문자열 칸(t="s")으로 바꾸고 sharedStrings.xml 을 더한 꾸러미(엑셀이 저장한 꼴)."""
    def sheet(x: str) -> str:
        x = x.replace('<c r="C4" t="inlineStr"><is><t>가설 울타리 설치</t></is></c>', '<c r="C4" t="s"><v>0</v></c>')
        return re.sub(r'<c r="D11" t="inlineStr"><is><t>[^<]*</t></is></c>', '<c r="D11" t="s"><v>1</v></c>', x)
    rel = ('<Relationship Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/sharedStrings" '
           'Target="sharedStrings.xml" Id="rId9" /></Relationships>')
    ct = ('<Override PartName="/xl/sharedStrings.xml" '
          'ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.sharedStrings+xml"/></Types>')
    return _rebuilt(data, {SHEET_PART: sheet, "xl/_rels/workbook.xml.rels": lambda x: x.replace("</Relationships>", rel),
                           "[Content_Types].xml": lambda x: x.replace("</Types>", ct), "xl/sharedStrings.xml": SHARED})


def test_shared_string_cell_becomes_inline_text():
    src = _with_shared_strings(SRC)
    assert _book(src)[SHEET]["D11"].value == "3/6"
    out = patch_xlsx(src, SHEET, [Write(11, 4, "3/9", "text")])
    assert _part(out, "xl/sharedStrings.xml") == SHARED
    b = _book(out)[SHEET]
    assert (b["D11"].value, b["D11"].data_type, b["C4"].value) == ("3/9", "s", "가설 울타리 설치")
    assert '<c r="D11" t="inlineStr"><is><t xml:space="preserve">3/9</t></is></c>' in _part(out, SHEET_PART)


def test_1904_workbook_gets_the_right_serial():                  # Review Focus 3
    src = (EXPORT / "form_1904.xlsx").read_bytes()
    out = patch_xlsx(src, SHEET, [Write(5, 4, date(2027, 3, 9), "date"), Write(12, 4, date(2027, 4, 1), "date", (7, 4))])
    b = _book(out)[SHEET]
    assert (b["D5"].value.date(), b["D12"].value.date()) == (date(2027, 3, 9), date(2027, 4, 1))
    assert '<c r="D5" s="1"><v>44993</v></c>' in _part(out, SHEET_PART)  # 1904-01-01 부터의 날 수(1900 체계면 46455)
    plain = _book(patch_xlsx(SRC, SHEET, [Write(5, 4, date(2027, 3, 9), "date")]))[SHEET]
    assert plain["D5"].value.date() == date(2027, 3, 9)


@pytest.mark.parametrize("text", ["=SUM(A1)", "+1", "-2+3", "@x", "<b>&amp;</b>"])
def test_text_that_looks_like_a_formula_is_text(text):           # Review Focus 2
    out = patch_xlsx(SRC, SHEET, [Write(12, 3, text, "text", (11, 3)), Write(5, 4, text, "text")])
    b = _book(out)[SHEET]
    assert (b["C12"].value, b["C12"].data_type, b["D5"].value, b["D5"].data_type) == (text, "s", text, "s")


def test_rows_are_appended_with_the_last_rows_style():
    src = _sheet_xml(SRC, lambda x: x.replace('<row r="11">', '<row r="11" ht="21" customHeight="1">'))
    writes = [Write(12, 1, 9, "number", (11, 1)), Write(12, 3, "새 작업", "text", (11, 3)),
              Write(12, 4, "2027.04.01", "text", (11, 4)), Write(12, 5, date(2027, 4, 3), "date", (7, 5)),
              Write(13, 3, "또 새 작업", "text", (11, 3)), Write(13, 4, "2027.04.06", "text", (11, 4))]
    out = patch_xlsx(src, SHEET, writes)
    a, b = _book(src)[SHEET], _book(out)[SHEET]
    assert [b.cell(12, c).value for c in (1, 3, 4)] == [9, "새 작업", "2027.04.01"]
    assert (b["E12"].value.date(), b["C13"].value, b["D13"].value) == (date(2027, 4, 3), "또 새 작업", "2027.04.06")
    assert b["D12"].number_format == a["D11"].number_format and b["E12"].number_format == a["E7"].number_format == "yyyy.mm.dd"
    assert b.row_dimensions[12].height == 21 and b.row_dimensions[13].height == 21
    assert '<dimension ref="A1:H13" />' in _part(out, SHEET_PART)
    assert every_other_cell_is_equal(_book(src), _book(out), changed={"A12", "C12", "D12", "E12", "C13", "D13"})


def test_missing_cell_in_an_existing_row_is_inserted_in_order():
    src = (EXPORT / "form_footer.xlsx").read_bytes()
    out = patch_xlsx(src, SHEET, [Write(12, 4, "중간", "text"), Write(2, 3, "끝", "text"), Write(2, 10, 1, "number")])
    xml = _part(out, SHEET_PART)
    row12 = re.search(r'<row r="12".*?</row>', xml).group(0)
    assert re.findall(r'<c r="([A-Z]+12)"', row12) == ["A12", "D12", "F12"]
    assert re.findall(r'<c r="([A-Z]+2)"', re.search(r'<row r="2".*?</row>', xml).group(0)) == ["A2", "C2", "J2"]
    b = _book(out)[SHEET]
    assert (b["D12"].value, b["F12"].value, b["C2"].value, b["J2"].value) == ("중간", "=SUM(F4:F11)", "끝", 1)
    assert '<dimension ref="A1:J15" />' in xml
    assert every_other_cell_is_equal(_book(src), _book(out), changed={"D12", "C2", "J2"})


def _prefixed(x: str) -> str:
    """시트 XML 을 접두어(x:) 꼴로: <worksheet xmlns="…"> → <x:worksheet xmlns:x="…">, 모든 꼬리표에 x:."""
    x = x.replace(f'xmlns="{MAIN}"', f'xmlns:x="{MAIN}"')
    return re.sub(r"<(/?)([A-Za-z][\w]*)(?=[\s/>])", r"<\1x:\2", x)


def test_prefixed_xml_is_patched():
    src = _sheet_xml(SRC, _prefixed)
    assert "<x:row " in _part(src, SHEET_PART) and "<row " not in _part(src, SHEET_PART)
    out = patch_xlsx(src, SHEET, [Write(5, 4, date(2027, 3, 9), "date"), Write(4, 8, "메모", "text"),
                                  Write(12, 3, "새 작업", "text", (11, 3))])
    xml = _part(out, SHEET_PART)
    assert re.search(r"<(?!x:|/x:|\?)", xml) is None  # 새로 쓴 꼬리표도 모두 x: 접두어
    b = _book(out)[SHEET]
    assert (b["D5"].value.date(), b["H4"].value, b["C12"].value) == (date(2027, 3, 9), "메모", "새 작업")
    assert every_other_cell_is_equal(_book(src), _book(out), changed={"D5", "H4", "C12"})


@pytest.mark.parametrize("change", [
    lambda x: x.replace('<c r="D5" s="1" t="n">', '<c s="1" t="n">'),        # 칸 주소가 빠짐
    lambda x: x.replace('<row r="5">', "<row>"),                             # 줄 번호가 빠짐
    lambda x: x.replace("<sheetData>", "<sheetData><!-- 주석 -->"),            # 주석
    lambda x: x.replace("<t>터파기</t>", "<t><![CDATA[터파기]]></t>"),          # CDATA
])
def test_unreadable_or_big_sheets_raise(change, monkeypatch):
    src = _sheet_xml(SRC, change)
    for call in (lambda: check_xlsx(src, SHEET), lambda: patch_xlsx(src, SHEET, [Write(5, 4, date(2027, 3, 9), "date")])):
        with pytest.raises(PatchProblem) as got:
            call()
        assert got.value.message == UNREADABLE
    check_xlsx(SRC, SHEET)  # 멀쩡한 꾸러미는 지나간다
    monkeypatch.setattr(xlsx_patch, "PATCH_LIMIT", 0)
    with pytest.raises(PatchProblem) as got:
        check_xlsx(SRC, SHEET)
    assert got.value.message == TOO_BIG


@pytest.mark.parametrize("data, sheet", [(b"not a zip", SHEET), (SRC, "없는 시트")])
def test_broken_packages_and_missing_sheets_are_unreadable(data, sheet):
    with pytest.raises(PatchProblem) as got:
        check_xlsx(data, sheet)
    assert got.value.message == UNREADABLE


def test_input_bytes_are_not_touched():
    before = hashlib.sha256((EXPORT / "form.xlsx").read_bytes()).hexdigest()
    data = (EXPORT / "form.xlsx").read_bytes()
    patch_xlsx(data, SHEET, [Write(5, 4, date(2027, 3, 9), "date"), Write(12, 3, "새 작업", "text", (11, 3))])
    assert hashlib.sha256(data).hexdigest() == hashlib.sha256((EXPORT / "form.xlsx").read_bytes()).hexdigest() == before


def test_writes_of_takes_valued_edits_and_points_appended_cells_at_the_last_row(session, admin_user):
    """Task 5 의 고칠 목록 → 적을 칸: 값이 있는 것만, 덧붙는 칸의 서식은 마지막 자료 줄(11행)의 같은 열."""
    view, origin, path = linked(session)
    later = with_added(moved(view, **{"2": {"es": date(2027, 3, 9)}}), "N1", "새 작업")
    e = build_edits(later, origin, read_source(path, "sheet", SHEET), OriginalOptions())
    writes = writes_of(e, origin)
    assert len(writes) == len([x for x in e.edits if x.value is not None]) > 0
    assert all(w.style_from == (11, w.col) for w in writes if w.row == 12)
    assert all(w.style_from is None for w in writes if w.row != 12)
    out = patch_xlsx(path.read_bytes(), SHEET, writes)
    b = _book(out)[SHEET]
    assert b["D5"].value.date() == date(2027, 3, 9) and b["C12"].value == "새 작업"


def test_real_form_moving_two_finishes_changes_only_those_two_cells(session, admin_user):
    """실측 양식(병합 머리줄·날짜 꼴 넷): 작업 둘의 종료를 3일 미룬 목록을 적용하면 그 두 칸만 바뀐다."""
    view, origin, s = _real(session)
    later = moved(view, **{"1": {"ef": date(2027, 3, 9)}, "2": {"ef": date(2027, 3, 13)}})
    writes = writes_of(build_edits(later, origin, s, OriginalOptions()), origin)
    src = (FIXTURES / "real_form.xlsx").read_bytes()
    out = patch_xlsx(src, origin.sheet, writes)
    a, b = _book(src), _book(out)
    assert (b[origin.sheet]["E8"].value, b[origin.sheet]["E9"].value) == ("3/9", "27.03.13")
    assert every_other_cell_is_equal(a, b, changed={"E8", "E9"}, sheet=origin.sheet)
    assert merged_ranges(a) == merged_ranges(b) and a.sheetnames == b.sheetnames
    assert {n for (n, h), (_, h2) in zip(_parts(src), _parts(out), strict=True) if h != h2} == {"xl/worksheets/sheet1.xml"}
