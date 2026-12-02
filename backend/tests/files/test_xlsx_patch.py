"""원본 양식 — xlsx 꾸러미에서 그 칸만 고치기(xlsx_patch). 고친 사본을 openpyxl 로 다시 열어 (가) 적은 칸은 새 값,
(나) 그 밖의 모든 칸의 값·서식·병합·시트 목록은 원본과 같고, (다) 꾸러미의 다른 부분은 바이트가 같은지 본다."""

import hashlib
import io
import re
import zipfile
from datetime import date

import pytest
from openpyxl import load_workbook
from openpyxl.worksheet.formula import ArrayFormula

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
from tests import crafted_zips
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
            if (_value(ca), ca.style_id, ca.number_format) != (_value(cb), cb.style_id, cb.number_format):
                return False
    return True


def _value(cell):
    """칸 값(배열 수식은 객체끼리 견줄 수 없어 (범위, 수식 글)로)."""
    v = cell.value
    return (v.ref, v.text) if isinstance(v, ArrayFormula) else v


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
            zout.writestr(info.filename, body, compress_type=info.compress_type)  # 항목마다 원래 압축 방식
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
    ('<sheets><sheet name="a" sheetId="1" r:id="rId1"/></sheets><calcPr calcId="191029" iterate="1"/><oleSize ref="A1:B2"/>',
     '<calcPr calcId="191029" iterate="1" fullCalcOnLoad="1"/><oleSize'),
    ('<sheets><sheet name="a" sheetId="1" r:id="rId1"/></sheets><functionGroups builtInGroupCount="16"/>',
     '<functionGroups builtInGroupCount="16"/><calcPr fullCalcOnLoad="1"/>'),
    (('<sheets><sheet name="a" sheetId="1" r:id="rId1"/></sheets><functionGroups builtInGroupCount="16"/>'
      '<definedNames><definedName name="x">a!$A$1</definedName></definedNames><oleSize ref="A1:B2"/>'),
     '</definedNames><calcPr fullCalcOnLoad="1"/><oleSize'),
    (('<sheets><sheet name="a" sheetId="1" r:id="rId1"/></sheets><functionGroups builtInGroupCount="16"/>'
      '<oleSize ref="A1:B2"/><pivotCaches><pivotCache cacheId="1" r:id="rId8"/></pivotCaches>'),
     '<functionGroups builtInGroupCount="16"/><calcPr fullCalcOnLoad="1"/><oleSize'),
])
def test_recalculation_is_requested_in_every_workbook_shape(workbook, want):
    """calcPr 가 있으면 그 원소에 fullCalcOnLoad 만, 없으면 스키마(CT_Workbook) 차례에 맞는 자리에."""
    head = f'<workbook xmlns="{MAIN}" xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships">'
    got = xlsx_patch._recalc(f"{head}{workbook}</workbook>")
    assert want in got and got.count("calcPr") == 1
    order = ["sheets", "functionGroups", "externalReferences", "definedNames", "calcPr", "oleSize", "pivotCaches"]
    seen = [n for n in re.findall(r"<(\w+)", got) if n in order]
    assert seen == sorted(seen, key=order.index)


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


# ── 고침 1회차: 엑셀이 저장한 꼴의 원본 · XML 에 쓸 수 없는 글자 · vm · 배열 수식 · 항목 암호 · spans ─────────────

REL = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"
XL_SHEET = f"""<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<worksheet xmlns="{MAIN}" xmlns:r="{REL}" xmlns:mc="http://schemas.openxmlformats.org/markup-compatibility/2006" \
mc:Ignorable="x14ac xr xr2 xr3" xmlns:x14ac="http://schemas.microsoft.com/office/spreadsheetml/2009/9/ac" \
xmlns:xr="http://schemas.microsoft.com/office/spreadsheetml/2014/revision" \
xmlns:xr2="http://schemas.microsoft.com/office/spreadsheetml/2015/revision2" \
xmlns:xr3="http://schemas.microsoft.com/office/spreadsheetml/2016/revision3" xr:uid="{{00000000-0001-0000-0000-000000000000}}">\
<dimension ref="A1:E4"/><sheetViews><sheetView tabSelected="1" workbookViewId="0"/></sheetViews>\
<sheetFormatPr defaultRowHeight="16.5" x14ac:dyDescent="0.3"/><cols><col min="2" max="2" width="20" customWidth="1"/></cols>\
<sheetData>\
<row r="1" spans="1:5" x14ac:dyDescent="0.3"><c r="A1" t="s"><v>0</v></c><c r="B1" t="s"><v>1</v></c>\
<c r="C1" t="s"><v>2</v></c><c r="D1" t="s"><v>3</v></c><c r="E1" t="s"><v>4</v></c></row>\
<row r="2" spans="1:5" x14ac:dyDescent="0.3"><c r="A2"><v>1</v></c><c r="B2" t="s"><v>5</v></c>\
<c s="1" r="C2"><v>46448</v></c><c r="D2" s="2" t="s"><v>6</v></c><c r="E2"><v>5</v></c></row>\
<row r="3" spans="1:5" ht="20.25" customHeight="1" x14ac:dyDescent="0.3"><c r="A3"><v>2</v></c><c r="B3" t="s"><v>7</v></c>\
<c r="C3" s="1"><v>46453</v></c><c r="D3" s="2" t="s"><v>8</v></c><c r="E3"><f>C3-C2</f><v>5</v></c></row>\
<row r="4" spans="1:5" x14ac:dyDescent="0.3"><c r="A4"><f t="array" ref="A4:B4">{{1,2}}</f><v>1</v></c><c r="B4"><v>2</v></c>\
</row></sheetData><phoneticPr fontId="1" type="noConversion"/>\
<pageMargins left="0.7" right="0.7" top="0.75" bottom="0.75" header="0.3" footer="0.3"/>\
<pageSetup paperSize="9" orientation="landscape" r:id="rId1"/></worksheet>"""
XL_SST = (f'<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n<sst xmlns="{MAIN}" count="9" uniqueCount="9">'
          + "".join(f'<si><t xml:space="preserve">{t}</t></si>' for t in
                    ["No", "작업명", "착수", "완료", "일수", "터파기 ", "3/6", "버림 콘크리트", "3/11"]) + "</sst>")
XL_WORKBOOK = (f'<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n<workbook xmlns="{MAIN}" xmlns:r="{REL}" '
               'xmlns:mc="http://schemas.openxmlformats.org/markup-compatibility/2006" mc:Ignorable="x15">'
               '<fileVersion appName="xl" lastEdited="7" lowestEdited="7" rupBuild="27425"/>'
               '<workbookPr defaultThemeVersion="166925"/><bookViews><workbookView xWindow="0" yWindow="0" '
               'windowWidth="28800" windowHeight="12300"/></bookViews><sheets><sheet name="공정표" sheetId="1" r:id="rId1"/>'
               '</sheets><calcPr calcId="191029"/></workbook>')
XL_STYLES = (f'<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n<styleSheet xmlns="{MAIN}">'
             '<numFmts count="1"><numFmt numFmtId="176" formatCode="yyyy\\.mm\\.dd"/></numFmts>'
             '<fonts count="2"><font><sz val="11"/><name val="맑은 고딕"/><family val="2"/></font>'
             '<font><sz val="8"/><name val="맑은 고딕"/><family val="3"/></font></fonts>'
             '<fills count="2"><fill><patternFill patternType="none"/></fill><fill><patternFill patternType="gray125"/></fill>'
             '</fills><borders count="1"><border><left/><right/><top/><bottom/><diagonal/></border></borders>'
             '<cellStyleXfs count="1"><xf numFmtId="0" fontId="0" fillId="0" borderId="0"/></cellStyleXfs>'
             '<cellXfs count="3"><xf numFmtId="0" fontId="0" fillId="0" borderId="0" xfId="0"/>'
             '<xf numFmtId="176" fontId="0" fillId="0" borderId="0" xfId="0" applyNumberFormat="1"/>'
             '<xf numFmtId="49" fontId="0" fillId="0" borderId="0" xfId="0" applyNumberFormat="1"/></cellXfs>'
             '<cellStyles count="1"><cellStyle name="표준" xfId="0" builtinId="0"/></cellStyles></styleSheet>')
XL_PARTS = [  # (이름, 내용, 압축) — 엑셀이 쓰는 차례 · STORED 와 DEFLATED 가 섞임
    ("[Content_Types].xml", ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n<Types xmlns="http://schemas.'
     'openxmlformats.org/package/2006/content-types"><Default Extension="png" ContentType="image/png"/><Default '
     'Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/><Default Extension="xml" '
     'ContentType="application/xml"/><Override PartName="/xl/workbook.xml" ContentType="application/vnd.openxmlformats-'
     'officedocument.spreadsheetml.sheet.main+xml"/><Override PartName="/xl/worksheets/sheet1.xml" ContentType="application/'
     'vnd.openxmlformats-officedocument.spreadsheetml.worksheet+xml"/><Override PartName="/xl/styles.xml" ContentType='
     '"application/vnd.openxmlformats-officedocument.spreadsheetml.styles+xml"/><Override PartName="/xl/sharedStrings.xml" '
     'ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.sharedStrings+xml"/><Override PartName='
     '"/xl/calcChain.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.calcChain+xml"/></Types>'),
     zipfile.ZIP_DEFLATED),
    ("_rels/.rels", ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n<Relationships xmlns="http://schemas.'
     f'openxmlformats.org/package/2006/relationships"><Relationship Id="rId1" Type="{REL}/officeDocument" '
     'Target="xl/workbook.xml"/></Relationships>'), zipfile.ZIP_DEFLATED),
    ("xl/workbook.xml", XL_WORKBOOK, zipfile.ZIP_STORED),
    ("xl/_rels/workbook.xml.rels", ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n<Relationships xmlns='
     f'"http://schemas.openxmlformats.org/package/2006/relationships"><Relationship Id="rId3" Type="{REL}/styles" '
     f'Target="styles.xml"/><Relationship Id="rId1" Type="{REL}/worksheet" Target="worksheets/sheet1.xml"/>'
     f'<Relationship Id="rId4" Type="{REL}/sharedStrings" Target="sharedStrings.xml"/><Relationship Id="rId5" '
     f'Type="{REL}/calcChain" Target="calcChain.xml"/></Relationships>'), zipfile.ZIP_DEFLATED),
    ("xl/worksheets/sheet1.xml", XL_SHEET, zipfile.ZIP_DEFLATED),
    ("xl/styles.xml", XL_STYLES, zipfile.ZIP_STORED),
    ("xl/sharedStrings.xml", XL_SST, zipfile.ZIP_DEFLATED),
    ("xl/calcChain.xml", (f'<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n<calcChain xmlns="{MAIN}">'
     '<c r="E3" i="1"/><c r="A4"/></calcChain>'), zipfile.ZIP_DEFLATED),
    ("xl/media/image1.png", b"\x89PNG\r\n\x1a\n" + bytes(range(256)) * 4, zipfile.ZIP_STORED),
]


def _excel_like() -> bytes:
    """엑셀이 저장한 꼴의 꾸러미(시험 안에서 만든다): 공유 문자열 칸 · spans · s 가 앞인 속성 차례 · x14ac:dyDescent ·
    xml:space · mc:Ignorable · calcChain · 배열 수식 · STORED/DEFLATED 섞임."""
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w") as z:
        for name, body, kind in XL_PARTS:
            z.writestr(name, body if isinstance(body, bytes) else body.encode(), compress_type=kind)
    return out.getvalue()


def test_an_excel_saved_package_is_patched_cell_by_cell():
    src = _excel_like()
    writes = [Write(2, 3, date(2027, 3, 9), "date"), Write(2, 4, "3/9", "text"), Write(2, 5, 8, "number"),
              Write(3, 4, "3/14", "text"), Write(2, 6, "메모", "text"),
              Write(5, 1, 3, "number", (3, 1)), Write(5, 2, "새 작업", "text", (3, 2)),
              Write(5, 3, date(2027, 3, 20), "date", (3, 3))]
    out = patch_xlsx(src, "공정표", writes)
    a, b = _book(src)["공정표"], _book(out)["공정표"]
    assert a["D2"].value == "3/6" and a["C2"].value.date() == date(2027, 3, 2)
    assert (b["C2"].value.date(), b["D2"].value, b["E2"].value, b["D3"].value, b["F2"].value) == (
        date(2027, 3, 9), "3/9", 8, "3/14", "메모")
    assert (b["A5"].value, b["B5"].value, b["C5"].value.date()) == (3, "새 작업", date(2027, 3, 20))
    assert b["C2"].number_format == b["C5"].number_format == "yyyy\\.mm\\.dd" and b["D3"].number_format == "@"
    assert b.row_dimensions[5].height == 20.25
    assert every_other_cell_is_equal(_book(src), _book(out), {"C2", "D2", "E2", "D3", "F2", "A5", "B5", "C5"}, "공정표")
    xml = _part(out, "xl/worksheets/sheet1.xml")
    assert '<c s="1" r="C2"><v>46455</v></c>' in xml  # 속성 차례 그대로, t 없음
    assert '<c r="D2" s="2" t="inlineStr"><is><t xml:space="preserve">3/9</t></is></c>' in xml
    assert '<row r="2" x14ac:dyDescent="0.3">' in xml  # 범위(1:5) 밖에 칸(F2)을 더한 줄은 spans 를 지운다
    assert '<row r="3" spans="1:5" ht="20.25" customHeight="1" x14ac:dyDescent="0.3">' in xml
    assert xml.startswith('<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n<worksheet') and "mc:Ignorable" in xml
    assert '<calcPr calcId="191029" fullCalcOnLoad="1"/>' in _part(out, "xl/workbook.xml")
    with zipfile.ZipFile(io.BytesIO(src)) as z1, zipfile.ZipFile(io.BytesIO(out)) as z2:
        assert [(i.filename, i.compress_type) for i in z1.infolist()] == [(i.filename, i.compress_type) for i in z2.infolist()]
        assert {i.filename for i in z1.infolist() if z1.read(i) != z2.read(i.filename)} == {
            "xl/worksheets/sheet1.xml", "xl/workbook.xml"}


def test_cells_under_an_array_formula_are_refused():
    """배열 수식(A4:B4)의 머리 칸도 딸린 칸(B4 — <f> 가 없다)도 적지 않는다(수식 칸과 같은 대접)."""
    for cell in (Write(4, 1, 9, "number"), Write(4, 2, 9, "number")):
        with pytest.raises(PatchProblem) as got:
            patch_xlsx(_excel_like(), "공정표", [cell])
        assert got.value.message == xlsx_patch.FORMULA_CELL.format(f"{'AB'[cell.col - 1]}4")


def test_text_xml_cannot_hold_is_dropped():
    """XML 1.0 에 없는 글자(U+FFFE·U+FFFF·제어 글자·짝 없는 대리 글자)는 지우고 쓴다 — 깨진 파일도 예외도 없다."""
    bad = "가￾나￿\x01다\ud800라"
    out = patch_xlsx(SRC, SHEET, [Write(10, 4, bad, "text"), Write(12, 3, bad, "text", (11, 3))])
    b = _book(out)[SHEET]
    assert b["D10"].value == b["C12"].value == "가나다라"


def test_a_rewritten_cell_drops_its_value_metadata():
    src = _sheet_xml(SRC, lambda x: x.replace('<c r="D5" s="1" t="n">', '<c r="D5" s="1" t="n" vm="1">'))
    xml = _part(patch_xlsx(src, SHEET, [Write(5, 4, "3/9", "text")]), SHEET_PART)
    assert '<c r="D5" s="1" t="inlineStr"><is>' in xml and "vm=" not in xml


def _encrypted_flag(data: bytes, name: str) -> bytes:
    """중앙 목록에서 그 항목의 「암호」 플래그(bit 0)를 세운 사본."""
    raw, at = bytearray(data), 0
    while (at := raw.find(b"PK\x01\x02", at)) >= 0:
        size = int.from_bytes(raw[at + 28:at + 30], "little")
        if raw[at + 46:at + 46 + size] == name.encode():
            raw[at + 8] |= 1
            return bytes(raw)
        at += 4
    raise AssertionError(name)


@pytest.mark.parametrize("name", ["xl/styles.xml", SHEET_PART])
def test_an_encrypted_entry_is_a_patch_problem(name):
    src = _encrypted_flag(SRC, name)
    for call in (lambda: check_xlsx(src, SHEET), lambda: patch_xlsx(src, SHEET, [Write(5, 4, "x", "text")])):
        with pytest.raises(PatchProblem):
            call()


# ── 받은 꾸러미 막기(업로드 보강): 고치기 전에 같은 검사 — 압축 방식 · DTD(workbook.xml 은 ElementTree 로 읽는다) · 항목 수 ──


@pytest.mark.parametrize("crafted, message", [
    (lambda: crafted_zips.rebuilt(SRC, {SHEET_PART: zipfile.ZIP_BZIP2}), UNREADABLE),
    (lambda: crafted_zips.rebuilt(SRC, {"xl/theme/theme1.xml": zipfile.ZIP_LZMA}), UNREADABLE),
    (lambda: crafted_zips.rebuilt(SRC, change={"xl/workbook.xml": crafted_zips.with_dtd(
        crafted_zips.part(SRC, "xl/workbook.xml"))}), UNREADABLE),
    (lambda: crafted_zips.rebuilt(SRC, change={"xl/_rels/workbook.xml.rels": crafted_zips.with_dtd(
        crafted_zips.part(SRC, "xl/_rels/workbook.xml.rels"))}), UNREADABLE),
    (lambda: crafted_zips.rebuilt(SRC, extra={"a.txt": b"a"}), TOO_BIG),
])
def test_crafted_packages_are_refused_before_patching(monkeypatch, crafted, message):
    from app.files import extract

    monkeypatch.setattr(extract, "MAX_MEMBERS", len(zipfile.ZipFile(io.BytesIO(SRC)).infolist()))  # 하나 더하면 넘는다
    data = crafted()
    for call in (lambda: check_xlsx(data, SHEET), lambda: patch_xlsx(data, SHEET, [Write(5, 4, date(2027, 3, 9), "date")])):
        with crafted_zips.within(), pytest.raises(PatchProblem) as got:
            call()
        assert got.value.message == message
    check_xlsx(SRC, SHEET)  # 진짜 꾸러미는 그대로 지나간다
