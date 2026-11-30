"""원본 양식 내보내기의 쓰기 쪽(설계 6절 「어떻게 적는가」): 고칠 목록(EditList)대로 원본 xlsx 꾸러미의 시트 XML 에서
**그 칸만** 고친 사본을 만든다. 표 도구로 다시 저장하지 않는다 — 그림·도형·서식·병합·다른 시트·공유 문자열 표는 바이트 그대로.

- 바이트를 받아 바이트를 낸다(원본 파일은 열지 않는다). LLM 을 부르지 않는다.
- 꼬리표는 글자로 훑는다: 칸의 글 안의 `<` 는 늘 `&lt;` 라 꼬리표의 시작은 믿을 수 있다. 주석·CDATA 가 있으면 믿을 수 없어 고치지 않는다.
- 글 칸은 inlineStr 로 적는다(공유 문자열 표를 건드리지 않는다) — `=` 로 시작하는 글도 수식이 되지 않는다.
- 날짜 값은 그 통합 문서의 날짜 체계(1900/1904)에 맞는 일련번호로 적고 칸의 서식(s)은 그대로 둔다.
- 통합 문서에 「열 때 다시 계산」(fullCalcOnLoad)을 켠다 — 수식 칸은 건드리지 않으므로 엑셀이 다시 계산하게.
- 고칠 수 없는 꾸러미면 깨진 파일을 내지 않고 PatchProblem(사용자에게 보일 까닭).
"""

import copy
import io
import posixpath
import re
import shutil
import zipfile
import zlib
from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from datetime import date
from typing import Literal
from xml.etree import ElementTree
from xml.sax.saxutils import escape

from app.files import extract
from app.files.original_edits import EditList
from app.files.schedule_import import Origin, col_letter, col_number

TOO_BIG = "파일이 커서 원본 양식으로 내보낼 수 없습니다."
UNREADABLE = "이 파일의 시트 구조를 읽을 수 없어 원본 양식으로 내보낼 수 없습니다."
FORMULA_CELL = "수식 칸({})에는 값을 적지 않습니다."  # 고칠 목록이 수식 칸을 넣지 않았어야 한다 — 마지막 방어
PATCH_LIMIT = extract.MAX_XML_BYTES  # 고칠 시트 XML 의 상한(통째로 읽는다)

_WORKBOOK = "xl/workbook.xml"
_WORKBOOK_RELS = "xl/_rels/workbook.xml.rels"
_EPOCH = {False: date(1899, 12, 30), True: date(1904, 1, 1)}  # 1900 체계 · 1904 체계의 0일
_ATTR_LIST = r"((?:\s+[\w:.-]+\s*=\s*(?:\"[^\"]*\"|'[^']*'))*)"  # 꼬리표의 속성들(앞 빈칸 포함)
_ATTRS = _ATTR_LIST + r"\s*(/?)>"  # 속성들 · 스스로 닫힘
_ATTR = re.compile(r"\s+([\w:.-]+)\s*=\s*(?:\"([^\"]*)\"|'([^']*)')")
_REF = re.compile(r"([A-Z]{1,3})([1-9]\d*)")
# XML 1.0 의 Char 밖 글자(제어 글자 · U+FFFE·U+FFFF · 짝 없는 대리 글자) — 새 글에서 지운다(깨진 시트를 내지 않게)
_NOT_XML = re.compile("[^\t\n\r\x20-\ud7ff\ue000-\ufffd\U00010000-\U0010ffff]")


# 받은 꾸러미에서 날 수 있는 라이브러리 오류(없는 부분 · 깨진 XML · 못 푸는 압축 · 암호 항목의 RuntimeError) — UNREADABLE
_BROKEN = (KeyError, ElementTree.ParseError, UnicodeDecodeError, zipfile.BadZipFile, NotImplementedError, OSError,
           RuntimeError, EOFError, zlib.error)


class PatchProblem(Exception):
    def __init__(self, message: str) -> None:
        super().__init__(message)
        self.message = message  # 사용자에게 보일 한국어 글


@dataclass(frozen=True)
class Write:
    row: int
    col: int
    value: date | int | str
    write: Literal["date", "number", "text"]
    style_from: tuple[int, int] | None = None  # 없는 칸을 새로 만들 때 서식을 베낄 칸(덧붙는 줄: 마지막 자료 줄의 같은 열)


def writes_of(edits: EditList, origin: Origin) -> list[Write]:
    """고칠 목록 → 적을 칸(value 가 있는 Edit 만 — 수식·그대로 둠 칸은 값이 없다). 덧붙는 칸은 마지막 자료 줄의 같은 열 서식."""
    return [Write(e.row, e.col, e.value, e.write, (origin.last_line, e.col) if e.kind == "append" else None)
            for e in edits.edits if e.value is not None and e.write is not None]


# ── 꾸러미 열기 ──────────────────────────────────────────────────────────────────


def _local(tag: str) -> str:
    return tag.rsplit("}", 1)[-1]


def _attr(el: ElementTree.Element, name: str) -> str | None:
    """이름공간과 상관없이 속성 값(r:id 처럼 접두어 붙은 것도 지역 이름으로)."""
    return next((v for k, v in el.attrib.items() if _local(k) == name), None)


def _sheet_part(z: zipfile.ZipFile, sheet: str | None) -> tuple[str, bool]:
    """(시트 부분의 경로, 1904 체계인가) — workbook.xml 의 시트 이름 → r:id → workbook.xml.rels 의 Target."""
    book = ElementTree.fromstring(z.read(_WORKBOOK))
    sheets = [el for el in book.iter() if _local(el.tag) == "sheet"]
    pr = next((el for el in book.iter() if _local(el.tag) == "workbookPr"), None)
    date1904 = pr is not None and (_attr(pr, "date1904") or "").lower() in ("1", "true")
    chosen = next((el for el in sheets if el.get("name") == sheet), None) if sheet else (sheets[0] if sheets else None)
    rid = None if chosen is None else _attr(chosen, "id")
    rels = ElementTree.fromstring(z.read(_WORKBOOK_RELS))
    rel = next((el for el in rels.iter() if _local(el.tag) == "Relationship" and el.get("Id") == rid), None)
    if rel is None or not (rel.get("Type") or "").endswith("/worksheet") or not rel.get("Target"):
        raise PatchProblem(UNREADABLE)
    target = rel.get("Target") or ""
    path = target.lstrip("/") if target.startswith("/") else posixpath.normpath(posixpath.join("xl", target))
    return path, date1904


@dataclass
class _Cell:
    col: int
    start: int  # <c 의 자리
    end: int  # 칸 끝(</c> 뒤)
    attrs: str  # 속성들의 원래 글(앞 빈칸 포함)
    inner: str  # 안쪽 글(스스로 닫힌 칸은 "")


@dataclass
class _Row:
    num: int
    start: int
    end: int
    attrs: str
    attrs_at: tuple[int, int]  # 속성 글의 구간
    body_start: int  # 여는 꼬리표 뒤(스스로 닫힌 줄은 -1)
    cells: list[_Cell]


@dataclass
class _Sheet:
    text: str
    p: str  # 접두어("x:" 또는 "")
    data_open: re.Match  # <sheetData …>
    data_close: int  # </sheetData> 의 자리(스스로 닫힘이면 -1)
    rows: list[_Row]


def _attrs(raw: str) -> dict[str, str]:
    return {m.group(1): m.group(2) if m.group(2) is not None else m.group(3) for m in _ATTR.finditer(raw)}


def _closing(text: str, p: str, name: str, at: int, stop: int) -> tuple[int, int]:
    """at 뒤 첫 </p:name> 의 (시작, 끝). stop 안에 없으면 UNREADABLE."""
    m = re.compile(rf"</{re.escape(p)}{name}\s*>").search(text, at, stop)
    if m is None:
        raise PatchProblem(UNREADABLE)
    return m.start(), m.end()


def _cells(text: str, p: str, row: int, start: int, stop: int) -> list[_Cell]:
    out: list[_Cell] = []
    tag = re.compile(rf"<{re.escape(p)}c\b{_ATTRS}")
    pos = start
    while (m := tag.search(text, pos, stop)) is not None:
        ref = _REF.fullmatch(_attrs(m.group(1)).get("r", ""))
        if ref is None or int(ref.group(2)) != row:
            raise PatchProblem(UNREADABLE)  # 칸 주소가 빠졌거나 줄과 맞지 않는다
        col = col_number(ref.group(1)) or 0
        if out and col <= out[-1].col:
            raise PatchProblem(UNREADABLE)
        if m.group(2):
            out.append(_Cell(col, m.start(), m.end(), m.group(1), ""))
            pos = m.end()
        else:
            close, end = _closing(text, p, "c", m.end(), stop)
            out.append(_Cell(col, m.start(), end, m.group(1), text[m.end():close]))
            pos = end
    return out


def _parse(xml: bytes) -> _Sheet:
    """시트 XML → 줄·칸의 글자 구간. 주석·CDATA · r 이 없는 줄·칸 · 차례가 어긋난 줄·칸이면 UNREADABLE."""
    try:
        text = xml.decode("utf-8")
    except UnicodeDecodeError:
        raise PatchProblem(UNREADABLE) from None
    if "<!--" in text or "<![CDATA[" in text:
        raise PatchProblem(UNREADABLE)
    opened = re.compile(rf"<(?:([A-Za-z_][\w.-]*):)?sheetData\b{_ATTRS}").search(text)
    if opened is None:
        raise PatchProblem(UNREADABLE)
    p = f"{opened.group(1)}:" if opened.group(1) else ""
    if opened.group(3):
        return _Sheet(text, p, opened, -1, [])
    close, _ = _closing(text, p, "sheetData", opened.end(), len(text))
    rows: list[_Row] = []
    tag = re.compile(rf"<{re.escape(p)}row\b{_ATTRS}")
    pos = opened.end()
    while (m := tag.search(text, pos, close)) is not None:
        r = _attrs(m.group(1)).get("r", "")
        if not r.isascii() or not r.isdigit() or int(r) < 1 or (rows and int(r) <= rows[-1].num):
            raise PatchProblem(UNREADABLE)  # 줄 번호가 빠졌거나 차례가 어긋났다
        if m.group(2):
            rows.append(_Row(int(r), m.start(), m.end(), m.group(1), m.span(1), -1, []))
            pos = m.end()
            continue
        row_close, end = _closing(text, p, "row", m.end(), close)
        rows.append(_Row(int(r), m.start(), end, m.group(1), m.span(1), m.end(),
                         _cells(text, p, int(r), m.end(), row_close)))
        pos = end
    return _Sheet(text, p, opened, close, rows)


def _open(data: bytes, sheet: str | None) -> tuple[zipfile.ZipFile, str, bool, _Sheet]:
    """(열린 꾸러미, 시트 부분 경로, 1904 체계, 훑은 시트). 고칠 수 없으면 PatchProblem."""
    try:
        z = zipfile.ZipFile(io.BytesIO(data))
    except (zipfile.BadZipFile, OSError):
        raise PatchProblem(UNREADABLE) from None
    try:
        infos = z.infolist()
        if any(i.flag_bits & 0x1 for i in infos):
            raise PatchProblem(extract.ENCRYPTED)  # 항목 암호(zip) — 풀 수 없다
        whole = sum(i.file_size for i in infos if not extract._SHEET_MEMBER.fullmatch(i.filename))
        if whole > extract.MAX_XML_BYTES or sum(i.file_size for i in infos) > extract.MAX_SHEET_XML_BYTES:
            raise PatchProblem(TOO_BIG)  # 가져오기(_check_sheet_size)와 같은 압축 폭탄 막기
        part, date1904 = _sheet_part(z, sheet)
        if z.getinfo(part).file_size > PATCH_LIMIT:
            raise PatchProblem(TOO_BIG)
        parsed = _parse(z.read(part))
        _recalc(z.read(_WORKBOOK).decode("utf-8"))
        return z, part, date1904, parsed
    except PatchProblem:
        z.close()
        raise
    except _BROKEN:
        z.close()  # 없는 부분 · 깨진 XML · 못 푸는 압축
        raise PatchProblem(UNREADABLE) from None


def check_xlsx(data: bytes, sheet: str) -> None:
    """고칠 수 없는 꾸러미면 PatchProblem(Task 7 의 켜짐/꺼짐이 쓴다). patch_xlsx 도 같은 검사를 먼저 지난다."""
    _open(data, sheet)[0].close()


def blocked_cells(data: bytes, sheet: str, cells: Iterable[tuple[int, int]]) -> tuple[set[tuple[int, int]], bool]:
    """(cells 가운데 patch_xlsx 가 FORMULA_CELL 로 거부할 칸 — 수식 칸과 배열 수식·데이터 표 범위 안의 칸, 시트에 엑셀 표(table)가
    있는가). 미리보기 때 그런 칸을 「그대로 둠」으로 옮겨 파일이 거부되지 않게 한다. 꾸러미를 고칠 수 없으면 check_xlsx 와 같은 PatchProblem."""
    z, _, _, sh = _open(data, sheet)
    z.close()
    ranges = _formula_ranges(sh)
    formula = re.compile(rf"<{re.escape(sh.p)}f\b")
    formulas = {(r.num, c.col) for r in sh.rows for c in r.cells if formula.search(c.inner)}
    blocked = {(r, c) for r, c in cells
               if (r, c) in formulas or any(r1 <= r <= r2 and c1 <= c <= c2 for r1, c1, r2, c2 in ranges)}
    return blocked, re.search(rf"<{re.escape(sh.p)}tablePart\b", sh.text) is not None


# ── 칸 쓰기 ───────────────────────────────────────────────────────────────────


def _inner(w: Write, p: str, date1904: bool) -> tuple[str, str]:
    """(t 속성 글, 안쪽 XML)."""
    if w.write == "text":
        text = escape(_NOT_XML.sub("", str(w.value)))
        return ' t="inlineStr"', f'<{p}is><{p}t xml:space="preserve">{text}</{p}t></{p}is>'
    if w.write == "date":
        if not isinstance(w.value, date):
            raise PatchProblem(UNREADABLE)
        return "", f"<{p}v>{w.value.toordinal() - _EPOCH[date1904].toordinal()}</{p}v>"
    if isinstance(w.value, bool) or not isinstance(w.value, int):
        raise PatchProblem(UNREADABLE)
    return "", f"<{p}v>{w.value}</{p}v>"


def _rewritten(cell: _Cell, w: Write, p: str, date1904: bool, ref: str) -> str:
    """있는 칸: r·s 등 속성은 그대로 두고 t 와 안쪽만 바꾼다(값 메타 vm 은 새 값과 맞지 않아 뺀다). 수식 칸이면 PatchProblem."""
    if re.search(rf"<{re.escape(p)}f\b", cell.inner):
        raise PatchProblem(FORMULA_CELL.format(ref))
    kept = "".join(m.group(0) for m in _ATTR.finditer(cell.attrs) if m.group(1) not in ("t", "vm"))
    t, inner = _inner(w, p, date1904)
    return f"<{p}c{kept}{t}>{inner}</{p}c>"


def _new_cell(w: Write, p: str, date1904: bool, style: str | None) -> str:
    t, inner = _inner(w, p, date1904)
    s = f' s="{style}"' if style else ""
    return f'<{p}c r="{col_letter(w.col)}{w.row}"{s}{t}>{inner}</{p}c>'


def _in_spans(spans: str, cols: list[int]) -> bool:
    """cols 가 모두 줄의 spans(「1:5」 · 「1:3 5:8」) 안인가. 읽을 수 없으면 False."""
    ranges = [re.fullmatch(r"(\d+):(\d+)", x) for x in spans.split()]
    if not ranges or any(r is None for r in ranges):
        return False
    return all(any(int(r.group(1)) <= c <= int(r.group(2)) for r in ranges if r) for c in cols)


def _row_body(sh: _Sheet, row: _Row, writes: dict[int, Write], date1904: bool, style) -> list[tuple[int, int, str]]:
    """있는 줄 하나의 [(바꿀 구간 시작, 끝, 새 글)]: 칸 사이 글은 그대로, 바꾸는 칸만 새로, 없는 칸은 열 차례 자리에.
    새 칸이 줄의 spans(최적화용 힌트) 밖이면 그 속성을 지운다(빠진 spans 는 늘 맞다)."""
    p, text = sh.p, sh.text
    added = [c for c in writes if c not in {cell.col for cell in row.cells}]
    spans = _attrs(row.attrs).get("spans")
    attrs = row.attrs
    if added and spans is not None and not _in_spans(spans, added):
        attrs = "".join(m.group(0) for m in _ATTR.finditer(row.attrs) if m.group(1) != "spans")
    head = [(*row.attrs_at, attrs)] if attrs != row.attrs else []
    if row.body_start < 0:  # 스스로 닫힌 줄 <row r="5"/> → 여닫는 꼬리표로
        cells = "".join(_new_cell(w, p, date1904, style(w)) for _, w in sorted(writes.items()))
        return [(row.start, row.end, f"<{p}row{attrs}>{cells}</{p}row>")]
    if not row.cells:
        cells = "".join(_new_cell(w, p, date1904, style(w)) for _, w in sorted(writes.items()))
        return [*head, (row.body_start, row.body_start, cells)]
    out, pos = [], row.cells[0].start
    pending = [w for _, w in sorted(writes.items())]
    for cell in row.cells:
        out.append(text[pos:cell.start])
        while pending and pending[0].col < cell.col:  # 이 칸 앞에 끼울 새 칸
            w = pending.pop(0)
            out.append(_new_cell(w, p, date1904, style(w)))
        if pending and pending[0].col == cell.col:
            out.append(_rewritten(cell, pending.pop(0), p, date1904, f"{col_letter(cell.col)}{row.num}"))
        else:
            out.append(text[cell.start:cell.end])
        pos = cell.end
    out += [_new_cell(w, p, date1904, style(w)) for w in pending]  # 마지막 칸 뒤(extLst 앞)
    return [*head, (row.cells[0].start, row.cells[-1].end, "".join(out))]


def _new_row(num: int, writes: dict[int, Write], sh: _Sheet, date1904: bool, style, height_from: _Row | None) -> str:
    """없는 줄: <row r="n"> + 칸들. 줄 높이(ht·customHeight)는 style_from 줄의 것."""
    a = _attrs(height_from.attrs) if height_from else {}
    height = "".join(f' {k}="{a[k]}"' for k in ("ht", "customHeight") if k in a)
    cells = "".join(_new_cell(w, sh.p, date1904, style(w)) for _, w in sorted(writes.items()))
    return f'<{sh.p}row r="{num}"{height}>{cells}</{sh.p}row>'


def _dimension(sh: _Sheet, writes: Sequence[Write]) -> tuple[int, int, str] | None:
    """<dimension ref> 가 있으면 새 줄·열을 품게 고친 (시작, 끝, 새 꼬리표). 품고 있거나 읽을 수 없으면 None."""
    m = re.compile(rf"<{re.escape(sh.p)}dimension\b{_ATTRS}").search(sh.text, 0, sh.data_open.start())
    if m is None or not writes:
        return None
    ref = _attrs(m.group(1)).get("ref", "")
    ends = [_REF.fullmatch(x) for x in ref.split(":")]
    if not 1 <= len(ends) <= 2 or any(e is None for e in ends):
        return None
    cols = [col_number(e.group(1)) or 1 for e in ends if e]
    rows = [int(e.group(2)) for e in ends if e]
    c1, r1 = min(cols + [w.col for w in writes]), min(rows + [w.row for w in writes])
    c2, r2 = max(cols + [w.col for w in writes]), max(rows + [w.row for w in writes])
    if (c1, r1, c2, r2) == (min(cols), min(rows), max(cols), max(rows)):
        return None
    new = f"{col_letter(c1)}{r1}:{col_letter(c2)}{r2}"
    attrs = re.sub(r"""(\sref\s*=\s*)(["'])[^"']*\2""", lambda x: f"{x.group(1)}{x.group(2)}{new}{x.group(2)}", m.group(1))
    return m.start(1), m.end(1), attrs  # 속성 글만 바꾼다(꼬리표의 나머지 글자는 그대로)


def _formula_ranges(sh: _Sheet) -> list[tuple[int, int, int, int]]:
    """시트의 배열 수식(t="array")·데이터 표(t="dataTable")가 덮는 범위 (첫 행, 첫 열, 끝 행, 끝 열)."""
    out = []
    end = sh.data_close if sh.data_close >= 0 else sh.data_open.end()
    for m in re.compile(rf"<{re.escape(sh.p)}f\b{_ATTRS}").finditer(sh.text, sh.data_open.end(), end):
        a = _attrs(m.group(1))
        ends = [_REF.fullmatch(x) for x in a.get("ref", "").split(":")]
        if a.get("t") in ("array", "dataTable") and 1 <= len(ends) <= 2 and all(ends):
            cols, rows = [col_number(e.group(1)) or 0 for e in ends if e], [int(e.group(2)) for e in ends if e]
            out.append((min(rows), min(cols), max(rows), max(cols)))
    return out


def _patched_sheet(sh: _Sheet, writes: Sequence[Write], date1904: bool) -> str:
    """시트 XML 에 writes 를 적은 글 — 바뀌는 구간(칸·줄·dimension)만 갈아 끼운다."""
    by_row: dict[int, dict[int, Write]] = {}
    for w in writes:
        by_row.setdefault(w.row, {})[w.col] = w  # 같은 칸이 둘이면 뒤의 것
    rows = {r.num: r for r in sh.rows}
    styles = {(r.num, c.col): _attrs(c.attrs).get("s") for r in sh.rows for c in r.cells}

    def style(w: Write) -> str | None:
        return styles.get(w.style_from) if w.style_from else None

    ranges = _formula_ranges(sh)
    for w in writes:  # 배열 수식·데이터 표가 덮는 칸(딸린 칸엔 <f> 가 없다)도 수식 칸처럼 적지 않는다
        if any(r1 <= w.row <= r2 and c1 <= w.col <= c2 for r1, c1, r2, c2 in ranges):
            raise PatchProblem(FORMULA_CELL.format(f"{col_letter(w.col)}{w.row}"))

    cuts: list[tuple[int, int, str]] = []
    new_rows: dict[int, list[str]] = {}  # 끼울 자리 → 새 줄들
    for num, cells in sorted(by_row.items()):
        if num in rows:
            cuts += _row_body(sh, rows[num], cells, date1904, style)
            continue
        frm = next((w.style_from for _, w in sorted(cells.items()) if w.style_from), None)
        row = _new_row(num, cells, sh, date1904, style, rows.get(frm[0]) if frm else None)
        after = next((r for r in sh.rows if r.num > num), None)
        at = after.start if after else (sh.rows[-1].end if sh.rows else sh.data_open.end())
        new_rows.setdefault(at, []).append(row)
    if sh.data_close < 0 and new_rows:  # <sheetData/> → 여닫는 꼬리표로
        o = sh.data_open
        cuts.append((o.start(), o.end(), f"<{sh.p}sheetData{o.group(2)}>{''.join(new_rows.pop(o.end()))}</{sh.p}sheetData>"))
    cuts += [(at, at, "".join(rs)) for at, rs in new_rows.items()]
    if (dim := _dimension(sh, writes)) is not None:
        cuts.append(dim)
    text = sh.text
    for start, end, new in sorted(cuts, key=lambda c: (c[0], c[1]), reverse=True):
        text = text[:start] + new + text[end:]
    return text


def _recalc(book: str) -> str:
    """workbook.xml 에 「열 때 다시 계산」: <calcPr> 가 있으면 그 원소에 fullCalcOnLoad="1" 만(있으면 값만, 다른 속성은
    그대로), 없으면 스키마(CT_Workbook: sheets · functionGroups · externalReferences · definedNames · calcPr …) 차례에 맞게
    definedNames → externalReferences → functionGroups → sheets 가운데 있는 첫 원소 뒤에 <calcPr fullCalcOnLoad="1"/>."""
    root = re.search(r"<(?:([A-Za-z_][\w.-]*):)?workbook\b", book)
    if root is None:
        raise PatchProblem(UNREADABLE)
    p = re.escape(f"{root.group(1)}:" if root.group(1) else "")
    calc = re.compile(rf"<{p}calcPr\b{_ATTRS}").search(book)
    if calc is not None:  # 속성 글만 바꾼다(꼬리표의 나머지 글자는 그대로)
        attrs = calc.group(1)
        if re.search(r"\sfullCalcOnLoad\s*=", attrs):
            attrs = re.sub(r"""(\sfullCalcOnLoad\s*=\s*)(["'])[^"']*\2""", r"\g<1>\g<2>1\g<2>", attrs)
        else:
            attrs += ' fullCalcOnLoad="1"'
        return book[:calc.start(1)] + attrs + book[calc.end(1):]
    for name in ("definedNames", "externalReferences", "functionGroups", "sheets"):
        m = re.compile(rf"</{p}{name}\s*>|<{p}{name}\b{_ATTR_LIST}\s*/>").search(book)
        if m is not None:
            new = f'<{root.group(1) + ":" if root.group(1) else ""}calcPr fullCalcOnLoad="1"/>'
            return book[:m.end()] + new + book[m.end():]
    raise PatchProblem(UNREADABLE)


def patch_xlsx(data: bytes, sheet: str, writes: Sequence[Write]) -> bytes:
    """원본 꾸러미(바이트) + 적을 칸 → 그 칸만 고친 사본(바이트). 부분의 차례·이름·압축 방식은 원본 그대로이고,
    시트 부분과 workbook.xml 밖의 부분은 푼 바이트가 원본과 같다. 고칠 수 없으면 PatchProblem."""
    z, part, date1904, sh = _open(data, sheet)
    with z:
        sheet_xml = _patched_sheet(sh, writes, date1904).encode("utf-8")
        book_xml = _recalc(z.read(_WORKBOOK).decode("utf-8")).encode("utf-8")
        out = io.BytesIO()
        try:
            with zipfile.ZipFile(out, "w") as w:
                for info in z.infolist():
                    new = copy.copy(info)
                    if info.filename in (part, _WORKBOOK):
                        w.writestr(new, sheet_xml if info.filename == part else book_xml)
                        continue
                    with z.open(info) as src, w.open(new, "w") as dst:
                        shutil.copyfileobj(src, dst)
        except _BROKEN:  # 옮기다 못 푸는 항목(깨진 압축 등) — 반쯤 쓴 꾸러미를 내지 않는다
            raise PatchProblem(UNREADABLE) from None
    return out.getvalue()
