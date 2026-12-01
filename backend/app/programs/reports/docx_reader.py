"""양식 학습용 Word 읽개 — 원본 docx 를 뼈대 글로 바꾼다(설계 4.3, 판정 R-H1~H3c · R-T1 · R-T2). LLM 없음.

뼈대 글(한 줄에 하나, 본문 차례 그대로):
- 제목 후보: `#` × 단계 + 글(`# 1. 금월 공정 총평` · `## 3.1 토목 공사` · `##### □ 한파 대응`). 자동 번호가 걸린 문단은
  numbering 의 lvlText · numFmt 로 그린 번호를 앞에 붙인다(글이 이미 번호로 시작하면 붙이지 않는다).
- 제목 후보였으나 싣지 않는 줄(말없이 사라지지 않게 — R-H4): 목록으로 본 번호 줄 `(목록) `(R-H2) · 목차 머리와 목차 줄
  `(목차) `(R-H6) · 첫 번호 · 스타일 제목 앞의, 본문이 딸리지 않은 굵은 표지 줄 `(표지) `(R-H7 · R-H7a). 표시 뒤는 원본 글 그대로.
- 표: `| 열 | 열 |` + `(줄 n개)`(머리 밖의 줄 수). 모든 표가 남는다(R-A2) — 첫 제목 앞의 표(표지 · 결재란)는 `(표지) | … |`.
- 본문: 제목마다 앞 두 줄, `· ` + 글(줄마다 200자).

제목 후보(R-H1, 제목 스타일이 있든 없든 같은 규칙): (가) 제목 스타일 문단, 또는 (나) 표 밖의 짧은 한 줄(40자 이하,
마침표 · 「다」로 끝나지 않음)이면서 ① 문단 전체가 굵거나(스타일 · 글자 스타일에서 물려받은 굵기 포함) ② 번호 · 기호
꼴로 시작(「-」와 글머리 꼴은 굵을 때만, 「※」 로 시작하면 후보 아님 — R-H1a · N-3). 표 칸 안은 1×1 표의 제목 스타일 문단만
후보(R-H8 · N-5). 이 규칙의 결과는 초안이다(R-A2) — 절을 가리는 것은 뒤 작업의 LLM, 읽개는 잃는 것이 없게 모두 적는다.
단계(R-H3c · R-H3e): 제목 스타일의 단계, 없으면 번호 꼴이 문서에서 처음 나온 차례 — 새 꼴은 그때까지 본 제목 스타일 단계와
꼴 단계 가운데 가장 깊은 것 + 1, 아무것도 없었으면 1(자동 번호 「N.」과 손 번호 「N.」은 같은 꼴). 번호 없는 굵은 줄은
1단계(R-H3a)이고 이 셈에서 빠진다.
머리글 · 바닥글 · 각주 · 메모 파일은 열지 않는다. 읽지 않은 것은 notes 로 알린다.
"""

import logging
import re
import zipfile
import zlib
from collections.abc import Iterator
from dataclasses import dataclass, field
from itertools import takewhile
from pathlib import Path
from xml.etree import ElementTree

from app.files import extract

logger = logging.getLogger(__name__)

ENCRYPTED = "암호가 걸린 파일입니다"
BROKEN = "파일이 손상되었거나 Word 형식이 아닙니다"
TOO_BIG = "파일 안의 글이 너무 큽니다"
LIST_MARK = "(목록) "  # 목록으로 본 번호 줄(R-H2) — 학습기가 「싣지 않음(목록으로 봄)」으로 읽는다(R-H4)
TOC_MARK = "(목차) "  # 손으로 쓴 목차의 머리와 줄(R-H6) — 「싣지 않음(목차)」
COVER_MARK = "(표지) "  # 첫 번호 · 스타일 제목 앞의 번호 없는 굵은 줄(R-H7) — 「싣지 않음(표지)」

MAX_COLUMNS = 8
BODY_LINES = 2
BODY_CHARS = 200
SHORT_LINE = 40
LIST_RUN = 3
MAX_LABEL_NUMBER = 9_999  # R-L1: 이보다 큰 자동 번호 값은 로마 · 글자 꼴로 그리지 않고 아라비아 숫자로

_CFB = b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1"  # 암호 걸린 오피스 · 옛 doc 의 머리(extract._check_office_zip 과 같은 판정)
_ENCRYPTION_INFO = "EncryptionInfo".encode("utf-16-le")
_DOC, _STYLES, _NUMBERING = "word/document.xml", "word/styles.xml", "word/numbering.xml"
_HEADER_FOOTER = re.compile(r"word/(?:header|footer)\d*\.xml")
_HEADING_NAME = re.compile(r"(?:heading|제목|개요)([1-9])")  # 이름은 소문자 · 공백 뺌(「heading 1」·「제목 1」·한글의 「개요 1」)
_TITLE_NAMES = ("title", "제목")
_TOC_NAMES = ("toc", "목차", "contents")  # Word 「toc 1」·「TOC Heading」 · LibreOffice 「Contents 1」
_TITLE_END = re.compile(r"(?:보고서|보고|report)$", re.IGNORECASE)  # 설계 4.1 — 스타일이 없을 때의 문서 제목
_TOC_HEADS = ("목차", "차례", "contents")  # R-H6 목차 머리(빈칸 뺀 글, 소문자)
_BULLETS = frozenset("ㅇ○•◦▪·–*")  # R-H1a 글머리 꼴 — 굵을 때만 후보, R-H7 의 「첫 번호 꼴」에 들지 않음
_LEADERS = ".·…‥_-"  # 목차 줄 끝의 점줄 문자
_GANADA = "가나다라마바사아자차카타파하"
_CHOSUNG = "ㄱㄴㄷㄹㅁㅂㅅㅇㅈㅊㅋㅌㅍㅎ"
# R-H1(나)② 번호 · 기호 꼴(이름, 앞머리) — 먼저 맞는 것. 「N.N」·「N.N.N」 은 자동 번호 「%1.%2」 의 꼴(R-H3c).
_FORMS = [(name, re.compile(pat)) for name, pat in (
    ("N.N.N", r"\d{1,2}\.\d{1,2}\.\d{1,2}\.?\s"), ("N.N", r"\d{1,2}\.\d{1,2}\.?\s"), ("N.", r"\d{1,2}\.(?!\d)"),
    ("N)", r"\d{1,2}\)"), ("(N)", r"\(\d{1,2}\)"), ("①", r"[①-⑳]"), ("가.", rf"[{_GANADA}]\."), ("가)", rf"[{_GANADA}]\)"),
    ("Ⅰ.", r"[Ⅰ-Ⅻ]+\."), ("I.", r"[IVX]+\."), ("제N장", r"제\s*\d+\s*장"), ("제N절", r"제\s*\d+\s*절"),
    ("□", "□"), ("■", "■"), ("○", "○"), ("●", "●"), ("◇", "◇"), ("◆", "◆"), ("▶", "▶"), ("-", r"-\s"),
    ("ㅇ", "ㅇ"), ("•", "•"), ("◦", "◦"), ("▪", "▪"), ("·", "·"), ("–", "–"), ("*", r"\*"))]  # R-H1a 글머리


class DocxUnreadable(Exception):
    """열 수 없는 파일. reason 은 화면에 그대로 쓰는 한국어 한 줄."""

    def __init__(self, reason: str) -> None:
        super().__init__(reason)
        self.reason = reason


@dataclass(frozen=True)
class DocxRead:
    title: str | None  # 문서 제목(스타일 Title/제목, 없으면 설계 4.1 의 첫 줄 규칙). 없으면 None
    skeleton: str  # 뼈대 글(모듈 설명의 꼴)
    notes: tuple[str, ...]  # 읽지 않은 것 — 화면 글 그대로
    counts: dict[str, int]  # headings · lists · toc_lines · cover_lines · tables · cover_tables · nested_tables · textboxes ·
    # images · styled_in_tables
    styled: bool  # 제목 스타일을 쓴 문단이 하나라도 있는가


# ── XML 도우미(이름공간은 보지 않는다 — Strict OOXML · 다른 프로그램이 저장한 파일도 같게) ──────────────
def _local(tag: object) -> str:
    return tag.rsplit("}", 1)[-1] if isinstance(tag, str) else ""


def _val(el: ElementTree.Element | None, name: str = "val") -> str | None:
    if el is None:
        return None
    for key, value in el.attrib.items():
        if key == name or key.endswith("}" + name):
            return value
    return None


def _int(text: str | None, default: int) -> int:
    try:
        return int(text) if text is not None else default
    except ValueError:
        return default


def _on(el: ElementTree.Element | None) -> bool:
    return el is not None and (_val(el) or "true").lower() not in ("false", "0", "off")


def _find(el: ElementTree.Element | None, path: str) -> ElementTree.Element | None:
    return None if el is None else el.find("/".join("{*}" + p for p in path.split("/")))


def _kids(el: ElementTree.Element | None, want: str) -> Iterator[ElementTree.Element]:
    """el 의 자식 가운데 want — 내용 컨트롤(sdt) · customXml 로 감싼 것도 펴서."""
    for ch in [] if el is None else el:
        name = _local(ch.tag)
        if name == want:
            yield ch
        elif name in ("sdt", "customXml"):
            yield from _kids(_find(ch, "sdtContent") if name == "sdt" else ch, want)


def _form(text: str) -> str | None:
    return next((name for name, pat in _FORMS if pat.match(text)), None)


def _toc_tail(text: str) -> str:
    """끝의 빈칸 → 쪽 번호 숫자 → 점줄 · 빈칸을 뒤에서부터 한 번 훑어 뗀다(되돌아가는 정규식 대신 — N-6, 글 길이에 비례)."""
    end = len(text.rstrip())
    while end and text[end - 1].isdigit():
        end -= 1
    while end and (text[end - 1].isspace() or text[end - 1] in _LEADERS):
        end -= 1
    return text[:end]


def _toc_key(text: str) -> str:
    """목차 줄과 본문 제목을 견주는 글: 끝의 점줄 · 쪽 번호만 떼고(앞 꼴은 남김 — 「1. 개요」 ≠ 「2.1 개요」) 빈칸을 뺀다(R-H6)."""
    return "".join(_toc_tail(text).split()).lower()


# ── 스타일 · 자동 번호 ──────────────────────────────────────────────────────
@dataclass
class _Style:
    name: str
    based: str | None
    level: int | None  # 0 = 본문(outlineLvl 9), 1~9 = 제목 단계, None = 이 스타일에 적혀 있지 않음
    bold: bool | None
    num: tuple[str | None, str | None] | None


class _Styles:
    def __init__(self, root: ElementTree.Element | None) -> None:
        self.by_id: dict[str, _Style] = {}
        for st in [] if root is None else root.iter():
            if _local(st.tag) != "style" or _val(st, "styleId") is None:
                continue
            name = (_val(_find(st, "name")) or "").lower().replace(" ", "")
            outline, heading = _find(st, "pPr/outlineLvl"), _HEADING_NAME.fullmatch(name)
            level = (_lvl(outline) if outline is not None else int(heading.group(1)) if heading else None)
            num = _find(st, "pPr/numPr")
            b = _find(st, "rPr/b")
            self.by_id[_val(st, "styleId")] = _Style(
                name, _val(_find(st, "basedOn")), level, None if b is None else _on(b),
                None if num is None else (_val(_find(num, "numId")), _val(_find(num, "ilvl"))))

    def _chain(self, sid: str | None) -> Iterator[_Style]:
        seen: set[str] = set()
        while sid is not None and sid not in seen and sid in self.by_id:  # basedOn 을 끝까지(고리는 끊는다)
            seen.add(sid)
            yield self.by_id[sid]
            sid = self.by_id[sid].based

    def name(self, sid: str | None) -> str:
        return self.by_id[sid].name if sid in self.by_id else ""

    def level(self, sid: str | None) -> int | None:
        found = next((s.level for s in self._chain(sid) if s.level is not None), None)
        return found or None

    def bold(self, sid: str | None) -> bool | None:
        return next((s.bold for s in self._chain(sid) if s.bold is not None), None)

    def num(self, sid: str | None) -> tuple[str | None, str | None] | None:
        return next((s.num for s in self._chain(sid) if s.num is not None), None)


def _lvl(outline: ElementTree.Element) -> int:
    n = _int(_val(outline), 9)
    return n + 1 if 0 <= n <= 8 else 0


def _roman(n: int) -> str:
    out = ""
    for value, sign in ((1000, "M"), (900, "CM"), (500, "D"), (400, "CD"), (100, "C"), (90, "XC"), (50, "L"),
                        (40, "XL"), (10, "X"), (9, "IX"), (5, "V"), (4, "IV"), (1, "I")):
        while n >= value:
            out, n = out + sign, n - value
    return out


def _number(n: int, fmt: str) -> str:
    """numFmt 대로 그린 수. 모르는 꼴 · 1 아래 · 9,999 넘는 값(R-L1)은 아라비아 숫자."""
    if not 1 <= n <= MAX_LABEL_NUMBER:
        return str(n)
    if fmt in ("upperRoman", "lowerRoman"):
        return _roman(n) if fmt == "upperRoman" else _roman(n).lower()
    if fmt in ("upperLetter", "lowerLetter"):
        letter = chr(ord("A" if fmt == "upperLetter" else "a") + (n - 1) % 26)
        return letter * ((n - 1) // 26 + 1)
    if fmt == "ganada":
        return _GANADA[(n - 1) % len(_GANADA)]
    if fmt == "chosung":
        return _CHOSUNG[(n - 1) % len(_CHOSUNG)]
    if fmt.startswith("decimalEnclosedCircle") and n <= 20:
        return chr(0x245F + n)
    return f"{n:02d}" if fmt == "decimalZero" else str(n)


def _clean(label: str) -> str:
    """글꼴 기호(Symbol · Wingdings 의 사용자 영역 글자)는 뺀다 — 꼴로 셀 수 없다."""
    return "".join(c for c in label if not 0xE000 <= ord(c) <= 0xF8FF).strip()


class _Numbering:
    """numbering.xml 의 자동 번호 — 문단마다 Word 처럼 세어 「1.」·「3.1」·「가.」·「Ⅰ.」 를 그린다(R-H3c)."""

    def __init__(self, root: ElementTree.Element | None) -> None:
        self.levels: dict[str, dict[int, tuple[str, str, int]]] = {}  # abstractNumId → ilvl → (numFmt, lvlText, start)
        self.nums: dict[str, tuple[str, dict[int, int]]] = {}  # numId → (abstractNumId, ilvl → startOverride)
        self.counters: dict[str, dict[int, int]] = {}
        self.started: set[str] = set()
        self.missing = False  # 문단이 가리키는 번호 정의가 없다
        links, styled = {}, {}
        for el in [] if root is None else root:
            if _local(el.tag) == "abstractNum":
                aid = _val(el, "abstractNumId") or ""
                self.levels[aid] = {_int(_val(lv, "ilvl"), 0): (
                    _val(_find(lv, "numFmt")) or "decimal", _val(_find(lv, "lvlText")) or "",
                    _int(_val(_find(lv, "start")), 1)) for lv in el if _local(lv.tag) == "lvl"}
                links[aid] = _val(_find(el, "numStyleLink"))
                if (name := _val(_find(el, "styleLink"))) is not None:
                    styled[name] = aid
            elif _local(el.tag) == "num":
                overrides = {_int(_val(o, "ilvl"), 0): _int(_val(_find(o, "startOverride")), 1)
                             for o in el if _local(o.tag) == "lvlOverride" and _find(o, "startOverride") is not None}
                self.nums[_val(el, "numId") or ""] = (_val(_find(el, "abstractNumId")) or "", overrides)
        for num_id, (aid, overrides) in self.nums.items():  # 목록 스타일로 이어진 정의(numStyleLink → styleLink)
            if links.get(aid) in styled:
                self.nums[num_id] = (styled[links[aid]], overrides)

    def label(self, num_id: str | None, ilvl: int) -> str:
        if num_id is None or num_id == "0":
            return ""
        if num_id not in self.nums:
            self.missing = True
            return ""
        aid, overrides = self.nums[num_id]
        levels = self.levels.get(aid, {})
        if ilvl not in levels:
            return ""
        counters = self.counters.setdefault(aid, {})
        if num_id not in self.started:
            self.started.add(num_id)
            counters.update({lv: start - 1 for lv, start in overrides.items()})
        fmt, text, start = levels[ilvl]
        counters[ilvl] = counters.get(ilvl, start - 1) + 1
        for deeper in [k for k in counters if k > ilvl]:
            del counters[deeper]
        if fmt == "bullet":
            return _clean(text)

        def one(m: re.Match) -> str:
            k = int(m.group(1)) - 1
            f, _, st = levels.get(k, ("decimal", "", 1))
            return "" if f == "none" else _number(counters.get(k, st), f)

        return _clean(re.sub(r"%([1-9])", one, text))


# ── 문단 · 표 읽기 ─────────────────────────────────────────────────────────
@dataclass
class _Line:
    kind: str  # "cand"(제목 후보) | "body" | "table"
    text: str = ""
    source: str = ""  # cand: "style" | "hand"(번호 · 기호 꼴) | "bold"(번호 없는 굵은 줄)
    form: str | None = None
    bold: bool = False
    level: int | None = None
    listed: bool = False  # R-H2 목록으로 봄
    toc: bool = False  # R-H6 목차 머리 · 목차 줄
    cover: bool = False  # R-H7 표지 줄
    columns: list[str] = field(default_factory=list)
    rows: int = 0


@dataclass
class _Doc:
    styles: _Styles
    numbering: _Numbering
    title: str | None = None
    deleted: bool = False
    toc: bool = False
    tables: int = 0
    nested: int = 0
    textboxes: int = 0
    styled_in_tables: int = 0  # 1×1 이 아닌 표 칸 안의 제목 스타일 문단(N-5 — 표로 읽음)


def _gather(el: ElementTree.Element, runs: list, boxes: list, doc: _Doc) -> None:
    """문단 안의 글 조각(r)과 글상자(txbxContent). 지운 글 · 옮겨 간 글 · mc:Fallback 은 읽지 않는다."""
    for ch in el:
        name = _local(ch.tag)
        if name in ("del", "moveFrom"):
            doc.deleted = True
            continue
        if name in ("pPr", "rPr", "sdtPr", "Fallback"):
            if name == "pPr" and any(_local(x.tag) == "del" for x in ch.iter()):
                doc.deleted = True
            continue
        if name == "txbxContent":
            boxes.append(ch)
            continue
        if name == "r":
            runs.append(ch)
        _gather(ch, runs, boxes, doc)


def _run_text(run: ElementTree.Element) -> str:
    out = []
    for ch in run:
        name = _local(ch.tag)
        if name == "t":
            out.append(ch.text or "")
        elif name == "tab":
            out.append(" ")
        elif name in ("br", "cr") and _val(ch, "type") in (None, "textWrapping"):
            out.append("\n")
        elif name == "noBreakHyphen":
            out.append("-")
    return "".join(out)


def _text(p: ElementTree.Element, doc: _Doc) -> str:
    runs: list = []
    _gather(p, runs, [], doc)
    return "".join(_run_text(r) for r in runs).strip()


def _run_bold(run: ElementTree.Element, sid: str | None, styles: _Styles) -> bool:
    b = _find(run, "rPr/b")
    if b is not None:
        return _on(b)
    char_style = styles.bold(_val(_find(run, "rPr/rStyle")))
    return char_style if char_style is not None else bool(styles.bold(sid))


def _candidate(text: str, bold: bool, form: str | None) -> bool:
    """R-H1(나): 표 밖의 짧은 한 줄이면서 굵거나 번호 · 기호 꼴로 시작(「-」 · 글머리 꼴은 굵을 때만). 「※」 는 주석(R-H1a)."""
    if "\n" in text or len(text) > SHORT_LINE or text.endswith((".", "다")) or text.startswith("※"):
        return False
    return bold if form is None or form == "-" or form in _BULLETS else True


def _style_level(p: ElementTree.Element, doc: _Doc) -> int | None:
    """제목 스타일의 단계(문단의 outlineLvl 가 앞선다). 제목 스타일이 아니면 None."""
    ppr = _find(p, "pPr")
    outline = _find(ppr, "outlineLvl")
    return (_lvl(outline) or None) if outline is not None else doc.styles.level(_val(_find(ppr, "pStyle")))


def _paragraph(p: ElementTree.Element, doc: _Doc, in_table: bool = False) -> tuple[_Line | None, list[str]]:
    """본문의 문단 하나 → (줄 또는 None, 그 안 글상자의 문단 글들). 표 칸 안은 제목 스타일 문단만 후보(R-H8)."""
    ppr = _find(p, "pPr")
    sid = _val(_find(ppr, "pStyle"))
    sname = doc.styles.name(sid)
    if sname.startswith(_TOC_NAMES):
        doc.toc = True
        return None, []
    runs: list = []
    boxes: list = []
    _gather(p, runs, boxes, doc)
    doc.textboxes += len(boxes)
    box_lines = [t for box in boxes for q in _kids(box, "p") if (t := _text(q, doc))]
    style_num = doc.styles.num(sid) or (None, None)
    num = _find(ppr, "numPr")
    num_id = _val(_find(num, "numId")) or style_num[0]
    ilvl = _int(_val(_find(num, "ilvl")) or style_num[1], 0)
    label = doc.numbering.label(num_id, ilvl)
    pieces = [(t, r) for r in runs if (t := _run_text(r))]
    text = "".join(t for t, _ in pieces).strip()
    if not text:
        return None, box_lines
    if sname in _TITLE_NAMES:
        if doc.title is None:
            doc.title = text.replace("\n", " ")
            return None, box_lines
        return _Line("body", text), box_lines
    display = f"{label} {text}" if label and _form(text) is None else text
    form = _form(display)
    if level := _style_level(p, doc):
        return _Line("cand", display, "style", form, level=level), box_lines
    if in_table:
        return _Line("body", display), box_lines
    bold = all(_run_bold(r, sid, doc.styles) for t, r in pieces if t.strip())
    if _candidate(display, bold, form):
        return _Line("cand", display, "hand" if form else "bold", form, bold), box_lines
    return _Line("body", display), box_lines


def _span(tc: ElementTree.Element) -> int:
    return min(max(_int(_val(_find(tc, "tcPr/gridSpan")), 1), 1), 64)


def _head_rows(rows: list[ElementTree.Element]) -> list[ElementTree.Element]:
    """머리 줄: 「머리글 행 반복」 표시가 붙은 앞 줄들. 없으면 첫 줄 — 단 첫 줄에 가로 병합이 있고 둘째 줄의 칸이 더 많으면 두 줄."""
    marked = list(takewhile(lambda tr: _on(_find(tr, "trPr/tblHeader")), rows))
    if marked or not rows:
        return marked
    first = list(_kids(rows[0], "tc"))
    if len(rows) > 1 and any(_span(tc) > 1 for tc in first) and len(list(_kids(rows[1], "tc"))) > len(first):
        return rows[:2]
    return rows[:1]


def _columns(head: list[ElementTree.Element], doc: _Doc) -> list[str]:
    """열 이름 — 여러 머리 줄은 「위 · 아래」, 세로 병합의 이어지는 칸은 위 칸, 가로 병합은 한 칸 · 글 한 번(R-T1)."""
    grid: list[list[tuple[object, str]]] = []
    for r, tr in enumerate(head):
        row: list[tuple[object, str]] = [(None, "")] * min(max(_int(_val(_find(tr, "trPr/gridBefore")), 0), 0), 64)
        for c, tc in enumerate(_kids(tr, "tc")):
            merge = _find(tc, "tcPr/vMerge")
            if merge is not None and _val(merge) != "restart" and grid and len(row) < len(grid[-1]):
                cell = (grid[-1][len(row)][0], "")
            else:
                text = " ".join(t for q in _kids(tc, "p") if (t := _text(q, doc)))
                cell = ((r, c), text.replace("\n", " ").replace("|", "/").strip())
            row += [cell] * _span(tc)
        grid.append(row)
    names: list[str] = []
    last = None
    for i in range(max(map(len, grid), default=0)):
        cells = [row[i] if i < len(row) else (None, "") for row in grid]
        key = tuple(k for k, _ in cells)
        if key != last:
            names.append(" · ".join(dict.fromkeys(t for _, t in cells if t)))
            last = key
    return names


def _table(tbl: ElementTree.Element, doc: _Doc) -> _Line:
    doc.tables += 1
    doc.nested += sum(1 for x in tbl.iter() if _local(x.tag) == "tbl") - 1
    rows = list(_kids(tbl, "tr"))
    head = _head_rows(rows)
    return _Line("table", columns=_columns(head, doc)[:MAX_COLUMNS], rows=len(rows) - len(head))


def _boxed_headings(tbl: ElementTree.Element, doc: _Doc) -> list[_Line] | None:
    """R-H8 · N-5: 칸이 하나뿐인 표(1×1)에 제목 스타일 문단이 있으면 표가 아니라 그 칸의 문단으로 읽는다(상자 제목).
    그 밖의 표는 None(보통 표 — 열 줄을 남긴다). 칸 안 제목 스타일 문단은 그때 세어 알린다."""
    rows = list(_kids(tbl, "tr"))
    cells = [tc for tr in rows for tc in _kids(tr, "tc")]
    paras = [p for tc in cells for p in _kids(tc, "p")]
    styled = sum(1 for p in paras if _style_level(p, doc))
    if not styled or len(rows) != 1 or len(cells) != 1:
        doc.styled_in_tables += styled
        return None
    doc.tables += 1
    doc.nested += sum(1 for x in tbl.iter() if _local(x.tag) == "tbl") - 1
    out: list[_Line] = []
    for p in paras:
        line, box_lines = _paragraph(p, doc, in_table=True)
        out += ([line] if line else []) + [_Line("body", t) for t in box_lines]
    return out


def _blocks(el: ElementTree.Element, doc: _Doc) -> Iterator[ElementTree.Element]:
    """본문의 문단 · 표를 차례대로. 목차 내용 컨트롤은 건너뛰고, 다른 내용 컨트롤 · customXml 은 편다."""
    for ch in el:
        name = _local(ch.tag)
        if name in ("p", "tbl"):
            yield ch
        elif name == "sdt":
            if "contents" in (_val(_find(ch, "sdtPr/docPartObj/docPartGallery")) or "").lower():
                doc.toc = True
            elif (content := _find(ch, "sdtContent")) is not None:
                yield from _blocks(content, doc)
        elif name == "customXml":
            yield from _blocks(ch, doc)


def _pictures(el: ElementTree.Element) -> int:
    """그림 · 차트 · 도형의 수(글상자 · mc:Fallback 은 빼고)."""
    n = 0
    for ch in el:
        name = _local(ch.tag)
        if name == "Fallback":
            continue
        if name in ("drawing", "pict", "object"):
            n += not any(_local(x.tag) == "txbxContent" for x in ch.iter())
            continue
        n += _pictures(ch)
    return n


# ── 판단(R-H6 · 설계 4.1 · R-H2 · R-H7 · R-H3) · 뼈대 쓰기 ─────────────────────────────
def _real(x: _Line) -> bool:
    """제목으로 남는 후보(목록 · 목차 · 표지가 아닌 것)."""
    return x.kind == "cand" and not (x.listed or x.toc or x.cover)


def _mark_toc(seq: list[_Line]) -> None:
    """R-H6: 글이 「목차 · 차례 · Contents」 인 후보는 목차 머리. 그 뒤로 이어지는 후보 가운데 글이 뒤쪽 후보로 다시 나오는
    것은 목차 줄 — 다시 나오지 않는 후보나 표를 만나면 목차가 끝난다(본문 줄은 건너뛴다). 문서를 한 번만 걷는다(N-2)."""
    keys = {id(x): _toc_key(x.text) for x in seq if x.kind == "cand"}
    later: dict[str, int] = {}
    for key in keys.values():
        later[key] = later.get(key, 0) + 1
    in_toc = False
    for x in seq:
        if x.kind == "table":
            in_toc = False
        if x.kind != "cand":
            continue
        key = keys[id(x)]
        later[key] -= 1  # 이제 later 는 이 줄 뒤의 후보만 센다
        if re.sub(r"\s", "", x.text).lower() in _TOC_HEADS:
            x.toc = in_toc = True
        elif in_toc and key and later[key]:
            x.toc = True
        else:
            in_toc = False


def _take_title(seq: list[_Line], doc: _Doc) -> list[_Line]:
    """설계 4.1: 제목 스타일이 없으면 첫 번호 · 스타일 제목 앞의 번호 없는 후보 가운데 「보고서 · 보고 · Report」로 끝나는
    첫 줄(그런 제목이 없는 문서는 첫 후보만 본다)이 문서 제목 — 항목이 아니다."""
    if doc.title is not None:
        return seq
    cands = [x for x in seq if x.kind == "cand" and not x.toc]
    first = next((i for i, x in enumerate(cands) if x.source == "style" or (x.form and x.form not in _BULLETS)), None)
    pool = cands[:1] if first is None else cands[:first]
    title = next((x for x in pool if x.form is None and _TITLE_END.search(x.text)), None)
    if title is None:
        return seq
    doc.title = title.text
    return [x for x in seq if x is not title]


def _mark_lists(seq: list[_Line]) -> None:
    """R-H2: 굵지 않은 같은 꼴의 번호 줄이 본문 · 표 없이 셋 이상 잇달면 목록."""
    def listable(x: _Line) -> bool:
        return x.kind == "cand" and x.source == "hand" and not x.bold and not x.toc

    i = 0
    while i < len(seq):
        j = i
        while j < len(seq) and listable(seq[j]) and seq[j].form == seq[i].form:
            j += 1
        if j - i >= LIST_RUN:
            for x in seq[i:j]:
                x.listed = True
        i = max(j, i + 1)


def _mark_cover(seq: list[_Line]) -> None:
    """R-H7 · R-H7a: 첫 번호 꼴 · 제목 스타일 제목 앞의 번호 없는 굵은 줄 가운데 바로 아래에 본문 글이 없는 것(다음이 후보 ·
    표 · 문서 끝)은 표지 줄. 본문이 한 줄이라도 딸리면 절이다. 그런 제목이 없는 문서에서는 쓰지 않는다."""
    first = next((i for i, x in enumerate(seq) if _real(x) and (x.source == "style" or (x.form and x.form not in _BULLETS))),
                 None)
    for i in range(0 if first is None else first):
        x, nxt = seq[i], seq[i + 1] if i + 1 < len(seq) else None
        if _real(x) and x.source == "bold" and (nxt is None or nxt.kind != "body"):
            x.cover = True


def _levels(seq: list[_Line]) -> None:
    """R-H3c · R-H3e · R-H3a: 스타일 단계가 앞서고, 새 꼴은 그때까지 본 제목 스타일 단계와 꼴 단계 가운데 가장 깊은 것 + 1
    (아무것도 없었으면 1). 번호 없는 굵은 줄은 1단계이고 이 셈에서 빠진다. 목록 · 목차 · 표지 줄도 셈에 들지 않는다."""
    rank: dict[str, int] = {}
    deepest = 0
    for x in seq:
        if not _real(x):
            continue
        if x.source == "style":
            if x.form:
                rank.setdefault(x.form, x.level or 1)
            deepest = max(deepest, x.level or 1)
        elif x.form is None:
            x.level = 1
        else:
            if x.form not in rank:
                rank[x.form] = deepest + 1
            x.level = rank[x.form]
            deepest = max(deepest, x.level)


def _decide(seq: list[_Line], doc: _Doc) -> list[_Line]:
    _mark_toc(seq)
    seq = _take_title(seq, doc)
    _mark_lists(seq)
    _mark_cover(seq)
    _levels(seq)
    return seq


def _table_lines(x: _Line, mark: str = "") -> list[str]:
    return [mark + "| " + " | ".join(x.columns or [""]) + " |", f"(줄 {x.rows}개)"]


def _skeleton(seq: list[_Line]) -> tuple[str, int]:
    """(뼈대 글, 첫 제목 앞의 표 수). 모든 표의 열 줄이 남는다(R-A2) — 첫 제목 앞의 표는 `(표지) | … |`."""
    lines: list[str] = []
    started, left, cover = False, 0, 0
    for x in seq:
        text = x.text.replace("\n", " ")
        if x.kind == "cand" and (x.toc or x.cover):
            lines.append((TOC_MARK if x.toc else COVER_MARK) + text)
        elif x.kind == "cand":
            started = True
            if x.listed:
                lines.append(LIST_MARK + text)
            else:
                lines.append("#" * (x.level or 1) + " " + text)
                left = BODY_LINES
        elif x.kind == "table":
            lines += _table_lines(x) if started else _table_lines(x, COVER_MARK)
            cover += not started
        elif not started:
            continue
        elif left:
            lines.append("· " + text[:BODY_CHARS])
            left -= 1
    return "\n".join(lines), cover


def _notes(doc: _Doc, counts: dict[str, int], styled: bool, header_footer: bool, styles_ok: bool) -> tuple[str, ...]:
    notes = [] if styled else ["제목 스타일이 없어 굵은 글과 번호로 제목을 짐작했습니다"]
    if counts["cover_tables"]:
        notes.append(f"첫 제목 앞의 표 {counts['cover_tables']}개(표지 · 결재란)는 항목으로 삼지 않았습니다")
    if counts["nested_tables"]:
        notes.append(f"표 안의 표 {counts['nested_tables']}개는 바깥 칸의 글로만 읽었습니다")
    if counts["textboxes"]:
        notes.append(f"글상자 {counts['textboxes']}개는 본문 글로 읽었습니다")
    if counts["images"]:
        notes.append(f"그림 {counts['images']}개와 머리글·바닥글은 읽지 않았습니다" if header_footer
                     else f"그림 {counts['images']}개는 읽지 않았습니다")
    elif header_footer:
        notes.append("머리글·바닥글은 읽지 않았습니다")
    if doc.toc or doc.deleted:
        what = "자동 목차와 지운 글(변경 내용 추적)" if doc.toc and doc.deleted else "자동 목차" if doc.toc else \
            "지운 글(변경 내용 추적)"
        notes.append(f"{what}은 읽지 않았습니다" if doc.deleted else f"{what}는 읽지 않았습니다")
    if counts["lists"]:
        notes.append(f"번호 목록으로 본 줄 {counts['lists']}개는 제목으로 보지 않았습니다 — 아래 목록의 「싣지 않음」에 있습니다")
    if counts["toc_lines"]:
        notes.append(f"목차로 본 줄 {counts['toc_lines']}개는 항목으로 삼지 않았습니다")
    if counts["styled_in_tables"]:
        notes.append(f"표 안에 제목 스타일 {counts['styled_in_tables']}곳이 있어 표로 읽었습니다")
    if counts["cover_lines"]:
        notes.append(f"첫 제목 앞의 굵은 줄 {counts['cover_lines']}개(표지)는 항목으로 삼지 않았습니다")
    if not styles_ok:
        notes.append("스타일 정보를 읽지 못해 제목 스타일 없이 읽었습니다")
    if doc.numbering.missing:
        notes.append("자동 번호 정보를 읽지 못해 번호 없이 읽었습니다")
    return tuple(notes)


# ── 열기 ──────────────────────────────────────────────────────────────────
def _part(z: zipfile.ZipFile, names: set[str], name: str) -> tuple[ElementTree.Element | None, bool]:
    """(곁 파일의 뿌리 또는 None, 읽었거나 없어서 괜찮은가). 깨진 곁 파일은 읽개를 멈추지 않는다."""
    if name not in names:
        return None, True
    try:
        return ElementTree.fromstring(z.read(name)), True
    except (ElementTree.ParseError, zipfile.BadZipFile, zlib.error, EOFError, RuntimeError, NotImplementedError):
        # 깨진 XML · 압축 오류 — 그 정보 없이 읽는다(알림)
        return None, False


def _open(path: Path) -> tuple[ElementTree.Element, tuple, bool, bool, bool]:
    try:
        with path.open("rb") as f:
            head = f.read(len(_CFB))
    except OSError as exc:
        raise DocxUnreadable(BROKEN) from exc
    if head == _CFB:
        raise DocxUnreadable(ENCRYPTED if _ENCRYPTION_INFO in path.read_bytes() else BROKEN)
    try:
        z = zipfile.ZipFile(path)
    except zipfile.BadZipFile as exc:
        raise DocxUnreadable(BROKEN) from exc
    with z:
        names = set(z.namelist())
        if _DOC not in names:
            raise DocxUnreadable(BROKEN)
        if sum(z.getinfo(n).file_size for n in (_DOC, _STYLES, _NUMBERING) if n in names) > extract.MAX_XML_BYTES:
            raise DocxUnreadable(TOO_BIG)
        try:
            body = _find(ElementTree.fromstring(z.read(_DOC)), "body")
        except ElementTree.ParseError as exc:
            raise DocxUnreadable(BROKEN) from exc
        if body is None:
            raise DocxUnreadable(BROKEN)
        styles, styles_ok = _part(z, names, _STYLES)
        numbering, numbering_ok = _part(z, names, _NUMBERING)
        header_footer = any(_HEADER_FOOTER.fullmatch(n) for n in names)
    return body, (styles, numbering), styles_ok, numbering_ok, header_footer


def _read(path: Path) -> DocxRead:
    body, (styles_root, numbering_root), styles_ok, numbering_ok, header_footer = _open(path)
    doc = _Doc(_Styles(styles_root), _Numbering(numbering_root))
    seq: list[_Line] = []
    for el in _blocks(body, doc):
        if _local(el.tag) == "tbl":
            boxed = _boxed_headings(el, doc)
            seq += [_table(el, doc)] if boxed is None else boxed
            continue
        line, box_lines = _paragraph(el, doc)
        seq += ([line] if line else []) + [_Line("body", t) for t in box_lines]
    seq = _decide(seq, doc)
    doc.numbering.missing |= not numbering_ok
    skeleton, cover = _skeleton(seq)
    heads = [x for x in seq if x.kind == "cand"]
    counts = {"headings": sum(map(_real, heads)), "lists": sum(x.listed for x in heads),
              "toc_lines": sum(x.toc for x in heads), "cover_lines": sum(x.cover for x in heads),
              "tables": doc.tables, "cover_tables": cover, "nested_tables": doc.nested,
              "textboxes": doc.textboxes, "images": _pictures(body), "styled_in_tables": doc.styled_in_tables}
    styled = any(x.source == "style" and not x.toc for x in heads)
    return DocxRead(doc.title, skeleton, _notes(doc, counts, styled, header_footer, styles_ok), counts, styled)


def read_docx(path: Path) -> DocxRead:
    """원본 docx 를 뼈대 글로. 열 수 없으면 DocxUnreadable(reason) — 읽을 수 있는 docx 는 모르는 것이 있어도 멈추지 않는다."""
    try:
        return _read(path)
    except DocxUnreadable:
        raise
    except Exception as exc:  # 받은 파일은 무엇이든 될 수 있다 — 뜻밖의 오류도 「손상」으로 알린다(학습기는 글만으로 분석)
        logger.warning("Word 구조를 읽지 못했습니다 (%s)", type(exc).__name__, exc_info=True)
        raise DocxUnreadable(BROKEN) from exc
