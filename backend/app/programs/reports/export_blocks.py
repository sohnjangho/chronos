"""새 블록 칸(lead · tables · 묶음 머리 · 「외 n개」 · note · 줄 주소)의 HTML · Word 조각 — export.py 의 블록 고리가 부른다.

그리는 규칙(HTML · Word 같다): ⓐ lead 는 본문 위 한 문단 ⓑ tables 가 있으면 옛 table 대신 그것을 ⓒ lead 만 있으면 lead 만
(「해당 자료가 없습니다」를 덧붙이지 않는다) ⓓ kpi 블록에 카드가 없고 text 가 있으면 그 글 한 줄 ⓔ 칸 글의 「\\n」 뒤는 작은 글
ⓕ lead · 표 · 「외 n개」 는 한 덩어리(HTML `<div class="keep">`, Word 는 lead · 표 제목 문단에 keepNext).
lead 도 tables 도 없는 블록은 옛 길 그대로다(ⓓ 만 예외 — `is_new`).

글은 모두 저장된 자료(만들개 · LLM · 사용자 문서)에서 온다: HTML 은 html.escape(따옴표 포함), Word 는 제어 문자를 지운 뒤 XML escape.
주소는 http(s) 로 시작할 때만 쓴다(`safe_href`) — 화면 · PDF 는 첫 칸의 링크, Word 는 첫 칸 글 뒤 괄호 글. 나머지는 싣지 않는다.
"""

import re
from html import escape
from xml.sax.saxutils import escape as xml_escape

from app.programs.reports.bindings import MORE

EMPTY = "해당 자료가 없습니다."  # 줄도 note 도 없는 표(옛 표의 빈 글과 같다)
GRID_TWIPS = 9600  # 옛 Word 표와 같은 폭(A4 본문)
_W_BORDERS = (
    "<w:tblBorders>"
    + "".join(f'<w:{side} w:val="single" w:sz="4" w:space="0" w:color="CFD6E0"/>' for side in ("top", "left", "bottom", "right", "insideH", "insideV"))
    + "</w:tblBorders>"
)
_W_SHD = '<w:shd w:val="clear" w:color="auto" w:fill="F3F5F8"/>'
XML_ILLEGAL = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\ud800-\udfff\ufffe\uffff]")  # XML 1.0 에 없는 글자 · 외톨이 대리 문자(UTF-8 로 못 씀)
LONE_SURROGATES = re.compile(r"[\ud800-\udfff]")  # HTML 응답의 UTF-8 인코딩을 깨는 글자
# 날짜 · 수 칸(본 글이 날짜 · 기간 · 부호 붙은 수 · 단위 하나만) — 줄바꿈하지 않는다(실행 확인 7: 「2027.03.2 / 2」). 낱말이 든 칸은 접힌다
NUM_CELL = re.compile(r"[+\-−]?\d[\d.,:/\-]*(?:~[+\-−]?\d[\d.,:/\-]*)?(?:%p|%|일|개|건|℃)?")
_W_MAR = '<w:tcMar><w:top w:w="70" w:type="dxa"/><w:left w:w="100" w:type="dxa"/><w:bottom w:w="70" w:type="dxa"/><w:right w:w="100" w:type="dxa"/></w:tcMar>'


def safe_href(url: str) -> str | None:
    """http:// · https:// 로 시작하는 주소만(대소문자 무관, 앞뒤 공백은 뗀다). javascript: · data: · 상대 주소는 None."""
    u = str(url or "").strip()
    return u if u.lower().startswith(("http://", "https://")) else None


def is_new(blk: dict) -> bool:
    """새 갈래로 그릴 블록인가 — lead 나 tables 가 있거나, kpi 인데 카드가 없고 글이 있다(ⓓ). 차트는 늘 옛 갈래(lead 만 위에 더한다)."""
    kind = blk.get("block_kind")
    if kind == "chart":
        return False
    return bool(blk.get("lead") or blk.get("tables")) or (kind == "kpi" and not blk.get("metrics") and bool(str(blk.get("text") or "").strip()))


def is_num(cell: object) -> bool:
    """칸의 본 글(「\\n」 앞)이 날짜 · 수 하나인가 — 그 칸은 줄바꿈하지 않는다(PDF class 「num」 · Word w:noWrap)."""
    return NUM_CELL.fullmatch(_cells(cell)[0].strip()) is not None


def _cells(cell: object) -> list[str]:
    """칸 글 → [본 글, 작은 글…](「\\n」 로 나눔)."""
    return ("" if cell is None else str(cell)).split("\n")


def _groups(tbl: dict, width: int) -> list[tuple[str, int]]:
    """묶음 머리 [(이름, 칸 수)] — 칸 수의 합을 열 수에 맞춘다(넘치면 자르고 모자라면 빈 칸을 더한다). 묶음이 없으면 []."""
    out: list[tuple[str, int]] = []
    left = width
    for g in tbl.get("groups") or []:
        span = g.get("span") if isinstance(g, dict) else None
        span = span if isinstance(span, int) and not isinstance(span, bool) and span >= 1 else 1
        if left <= 0:
            break
        out.append((str(g.get("label") or "") if isinstance(g, dict) else "", min(span, left)))
        left -= out[-1][1]
    if out and left > 0:
        out.append(("", left))
    return out


def _width(tbl: dict) -> int:
    """격자 칸 수 = 열 수와 가장 긴 줄 가운데 큰 것(적어도 1)."""
    return max([1, len(tbl.get("columns") or []), *(len(r or []) for r in tbl.get("rows") or [])])


def _more(tbl: dict) -> int:
    """잘린 줄 수 — 1 이상의 정수일 때만(저장된 true · 글 · 소수는 0)."""
    n = tbl.get("more")
    return n if isinstance(n, int) and not isinstance(n, bool) and n > 0 else 0


def _link(tbl: dict, i: int) -> str | None:
    links = tbl.get("row_links") or []
    return safe_href(links[i]) if i < len(links) else None


# ── HTML ──


def html_lead(blk: dict) -> str:
    lead = str(blk.get("lead") or "")
    return f'<p class="lead">{escape(lead)}</p>' if lead else ""


def _html_cell(cell: object, href: str | None) -> str:
    main, *subs = _cells(cell)
    text = escape(main)
    if href:
        text = f'<a href="{escape(href)}">{text}</a>'
    td = '<td class="num">' if is_num(cell) else "<td>"
    return td + text + "".join(f'<span class="sub">{escape(s)}</span>' for s in subs) + "</td>"


def _html_table(tbl: dict) -> str:
    rows = tbl.get("rows") or []
    if not rows:
        return f'<p class="muted">{escape(str(tbl.get("note") or EMPTY))}</p>'
    groups = "".join(f'<th class="grp"{f' colspan="{n}"' if n > 1 else ""}>{escape(label)}</th>' for label, n in _groups(tbl, _width(tbl)))
    cols = "".join(f"<th>{escape(str(c))}</th>" for c in tbl.get("columns") or [])
    head = (f"<tr>{groups}</tr>" if groups else "") + (f"<tr>{cols}</tr>" if cols else "")
    body = "".join("<tr>" + "".join(_html_cell(c, _link(tbl, i) if j == 0 else None) for j, c in enumerate(r or [""])) + "</tr>" for i, r in enumerate(rows))
    return f"<table><thead>{head}</thead><tbody>{body}</tbody></table>"


def html_tables(blk: dict) -> str:
    """tables 의 표마다: 작은 제목(caption) · 묶음 머리 줄(groups, colspan) · 열 머리 · 줄 · 「외 n개」 · note(줄이 없으면 표 대신)."""
    out = []
    for t in blk.get("tables") or []:
        cap = f'<p class="tcap">{escape(str(t["caption"]))}</p>' if t.get("caption") else ""
        more = f'<p class="more">{escape(MORE.format(_more(t)))}</p>' if _more(t) else ""
        note = f'<p class="note">{escape(str(t["note"]))}</p>' if t.get("rows") and t.get("note") else ""
        out.append(cap + _html_table(t) + more + note)
    return "".join(out)


def _html_text(blk: dict) -> str:
    text = str(blk.get("text") or "").strip()
    if blk.get("block_kind") in ("prose", "manual"):  # 옛 글 블록과 같이 줄마다 문단
        return "".join(f"<p>{escape(ln)}</p>" if ln.strip() else "<br />" for ln in text.splitlines())
    return f'<p class="muted">{escape(text)}</p>'


def html_body(blk: dict) -> str:
    """새 갈래 블록의 본문(제목 아래) — 한 덩어리 `<div class="keep">`."""
    metrics = (blk.get("metrics") or []) if blk.get("block_kind") == "kpi" else []
    out = [html_lead(blk)]
    if metrics:
        out.append('<div class="kpi-grid">' + "".join(
            f'<div class="kpi"><div class="kpi-l">{escape(str(m.get("label", "")))}</div>'
            f'<div class="kpi-v">{escape(str(m.get("value", "")))}</div>'
            f'<div class="kpi-s">{escape(str(m.get("sub", "")))}</div></div>'
            for m in metrics) + "</div>")  # fmt: skip
    old = blk.get("table") or {}
    if blk.get("tables"):
        out.append(html_tables(blk))
    elif old.get("rows"):
        out.append(_html_table({"columns": old.get("columns") or [], "rows": old["rows"]}))
    elif str(blk.get("text") or "").strip() and not metrics:
        out.append(_html_text(blk))
    return '<div class="keep">' + "".join(out) + "</div>"


# ── Word ──


def _w_text(val: object) -> str:
    return xml_escape(XML_ILLEGAL.sub("", "" if val is None else str(val)))


def _w_p(text: object, *, size: int = 21, color: str = "182132", after: int = 80, bold: bool = False, keep: bool = False) -> str:
    ppr = ("<w:keepNext/>" if keep else "") + f'<w:spacing w:after="{after}"/>'
    rpr = ("<w:b/>" if bold else "") + f'<w:color w:val="{color}"/><w:sz w:val="{size}"/><w:szCs w:val="{size}"/>'
    return f'<w:p><w:pPr>{ppr}</w:pPr><w:r><w:rPr>{rpr}</w:rPr><w:t xml:space="preserve">{_w_text(text)}</w:t></w:r></w:p>'


def _w_cell(cell: object, *, header: bool = False, span: int = 1, href: str | None = None) -> str:
    main, *subs = _cells(cell)
    if href:
        main = f"{main} ({href})"
    nowrap = "<w:noWrap/>" if not header and is_num(cell) else ""  # tcPr 차례(OOXML 스키마): gridSpan · shd · noWrap · tcMar
    pr = (f'<w:gridSpan w:val="{span}"/>' if span > 1 else "") + (_W_SHD if header else "") + nowrap + _W_MAR
    paras = _w_p(main, size=19, after=0, bold=header) + "".join(_w_p(s, size=16, color="566175", after=0) for s in subs)
    return f"<w:tc><w:tcPr>{pr}</w:tcPr>{paras}</w:tc>"


def _w_table(tbl: dict) -> str:
    rows, width = tbl.get("rows") or [], _width(tbl)
    grid = "<w:tblGrid>" + f'<w:gridCol w:w="{GRID_TWIPS // width}"/>' * width + "</w:tblGrid>"
    groups = _groups(tbl, width)
    head = ("<w:tr>" + "".join(_w_cell(label, header=True, span=n) for label, n in groups) + "</w:tr>" if groups else "")
    if tbl.get("columns"):
        head += "<w:tr>" + "".join(_w_cell(c, header=True) for c in tbl["columns"]) + "</w:tr>"
    body = "".join(  # Word 의 줄에는 칸이 적어도 하나 있어야 한다
        "<w:tr>" + "".join(_w_cell(c, href=_link(tbl, i) if j == 0 else None) for j, c in enumerate(r or [""])) + "</w:tr>" for i, r in enumerate(rows)
    )
    return f'<w:tbl><w:tblPr><w:tblW w:w="{GRID_TWIPS}" w:type="dxa"/>{_W_BORDERS}</w:tblPr>{grid}{head}{body}</w:tbl>'


def docx_lead(blk: dict) -> list[str]:
    lead = str(blk.get("lead") or "")
    return [_w_p(lead, keep=True)] if lead else []


def docx_tables(blk: dict) -> list[str]:
    """표마다: 제목 문단 · (묶음 머리 = 가로 병합(w:gridSpan) 칸 한 줄 + 열 이름 한 줄 + 줄) · 「외 n개」 · note. 주소는 첫 칸 글 뒤 괄호 글."""
    out: list[str] = []
    for t in blk.get("tables") or []:
        if t.get("caption"):
            out.append(_w_p(t["caption"], size=19, color="1B2845", after=40, bold=True, keep=True))
        if t.get("rows"):
            out.append(_w_table(t))
        else:
            out.append(_w_p(t.get("note") or EMPTY, color="566175"))
        if _more(t):
            out.append(_w_p(MORE.format(_more(t)), size=19, color="566175"))
        if t.get("rows") and t.get("note"):
            out.append(_w_p(t["note"], size=19, color="566175"))
    return out


def docx_body(blk: dict) -> list[str]:
    """새 갈래 블록의 본문 문단 · 표(제목 문단은 export 가 먼저 넣는다)."""
    metrics = (blk.get("metrics") or []) if blk.get("block_kind") == "kpi" else []
    out = docx_lead(blk)
    if metrics:
        out.append(_w_table({"columns": ["지표", "값", "참고"], "rows": [[m.get("label", ""), m.get("value", ""), m.get("sub", "")] for m in metrics]}))
    old = blk.get("table") or {}
    text = str(blk.get("text") or "").strip()
    if blk.get("tables"):
        out += docx_tables(blk)
    elif old.get("rows"):
        out.append(_w_table({"columns": old.get("columns") or [], "rows": old["rows"]}))
    elif text and not metrics and blk.get("block_kind") in ("prose", "manual"):
        out += [_w_p(ln, after=60) for ln in text.splitlines() if ln.strip()]
    elif text and not metrics:
        out.append(_w_p(text, color="566175"))
    return out
