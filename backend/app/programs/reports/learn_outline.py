"""양식 학습의 절 목록 초안 — 글(또는 Word 뼈대 글)에서 양식 항목과 싣지 않은 제목 후보를 원본 차례로 뽑는다. LLM 없음.

이 결과는 「초안」이자 LLM 을 쓸 수 없을 때의 대비책이다(판정 R-A2) — 절을 가리는 것은 뒤 작업의 LLM 이고 코드는 검증한다.
그래서 제목 후보였던 줄은 하나도 버리지 않고 `Outline.items` 에 까닭과 함께 남긴다.

- Word 뼈대 글(`docx=True`): 읽개(docx_reader)가 정한 표시를 그대로 읽는다 — `#`×n 은 n 단계 제목, `(목록) `·`(목차) `·`(표지) `
  는 싣지 않은 후보. 1단계 제목만 항목이다(R-H3b — 1단계가 없으면 가장 얕은 `#` 단계, 판정 I-2). 단계 · 문서 제목 · 목록 ·
  목차 · 표지를 여기서 다시 정하지 않는다. 줄은 「\n」으로만 가른다(읽개가 그렇게 잇는다).
- 그 밖의 글: 제목 줄(`_HEADING_RE`) → 단계(`#` 수, 손 번호는 문서에 나온 꼴의 순위) → 문서 제목(설계 4.1) → 항목이 될 단계
  (가장 얕은 단계, 그 단계가 3개 이하이고 더 깊은 제목이 있으면 한 단계 더).
- 둘 다: 표 열은 제목 다음 5줄 안의 `|` 머리줄이되 다음 제목 후보에서 멈춘다(R-T2). 연결 자료는 `infer_binding`.
  바로 앞 항목과 같은 제목(`norm_title`)은 한 번만, 항목은 `MAX_SECTIONS` 개까지.
"""

import re
from dataclasses import dataclass

from app.programs.reports import registry
from app.programs.reports.docx_reader import COVER_MARK, LIST_MARK, TOC_MARK
from app.programs.reports.schemas import (
    MAX_HEADING_LEVEL,
    BlockKind,
    DataBinding,
    LearnCoverage,
    LearnOutlineItem,
    TemplateSection,
)

MAX_SECTIONS = 24
HEADING_MAX = 150  # 항목 제목의 길이(TemplateSection)
PROMPT_MAX = 300
TABLE_WINDOW = 5  # 제목 다음 몇 줄 안에서 표 머리줄을 찾는가
TABLE_COLUMNS = 8

SUB_REASON = "아래 단계 — 큰 제목만 항목으로 삼고 그 절의 본문으로 접었습니다"
LIST_REASON = "목록 — 번호 목록으로 보아 제목으로 삼지 않았습니다"
TOC_REASON = "목차 — 목차 줄이라 항목으로 삼지 않았습니다"
COVER_REASON = "표지 — 첫 제목 앞의 굵은 줄이라 항목으로 삼지 않았습니다"
DUP_REASON = "같은 제목이 바로 앞에 있어 한 번만 넣었습니다"
CAP_REASON = f"항목 수 상한 {MAX_SECTIONS}개를 넘어 싣지 않았습니다"
MANUAL_REASON = "맞는 연결 자료가 없습니다"
MANUAL_TABLE_NOTE = " — 원본 표 열을 항목 지시에 남겼습니다"
_MARK_REASONS = {"list": LIST_REASON, "toc": TOC_REASON, "cover": COVER_REASON}
_MARKS = ((LIST_MARK, "list"), (TOC_MARK, "toc"), (COVER_MARK, "cover"))

# 제목 → 연결 자료(제목은 공백을 빼고 소문자로 본다). 이 표는 LLM 에 주는 초안이자 LLM 을 못 쓸 때의 대비책이다(판정 R-37).
# 등록부(registry)의 새 연결 자료 줄이 앞에 서고, 옛 10가지의 규칙은 아래 표 그대로 뒤에 선다(옛 것끼리는 위에서부터 먼저 맞는 것).
# 새 줄은 우선순위로 고르지 않는다 — 한 제목에 두 자료의 낱말이 함께 걸리면 잇지 않는다(infer_binding).
_OLD_RULES: tuple[tuple[tuple[str, ...], BlockKind, DataBinding], ...] = (
    (("s-커브", "s커브", "scurve", "누적곡선", "누적그래프"), "chart", "s_curve_month"),
    (("spi", "수행지수", "효율추이"), "chart", "spi_trend"),
    (("요약", "총평", "개요", "경영요약", "종합의견", "summary", "executive"), "prose", "summary_prose"),
    (("핵심지표", "핵심성과", "kpi", "주요지표", "공정지표", "일정지표"), "kpi", "kpi_summary"),
    (("시나리오", "만약에", "단축안", "비교안", "대안"), "table", "scenario_compare"),
    (("지연", "리스크", "위험", "만회", "이슈", "문제점", "delay", "risk"), "table", "delay_table"),
    (("마일스톤", "주요이정표", "준공전망", "완료전망", "milestone"), "table", "milestone_table"),
    (("익월", "차월", "차분기", "다음", "추진계획", "주요예정", "예정작업", "lookahead", "룩어헤드", "3주", "향후", "착수예정"),
     "table", "lookahead_3w"),
    (("wbs", "공종", "작업분류", "공정률", "진도", "진척", "실적현황", "세부일정"), "table", "wbs_table"),
)
RULES: tuple[tuple[tuple[str, ...], BlockKind, DataBinding], ...] = (
    *registry.learn_rules(),
    *_OLD_RULES,
)
# 기본 양식에서 새 연결 자료가 자리를 대신한 옛 연결 자료(설계 3.4) — 같은 자료의 옛 꼴이라 낱말이 함께 걸려도 부딪힘이 아니다
# (기본 양식의 옛 제목 「지연 현황 및 만회 대책」은 ⑥ 으로 간다)
_REPLACED: dict[str, str] = {"delay_analysis": "delay_table", "promise_table": "milestone_table"}

_HEADING_RE = re.compile(
    rf"^\s*(?:(?:#{{1,{MAX_HEADING_LEVEL}}})\s+|"
    r"(?:\d{1,2}|[ⅠⅡⅢⅣⅤⅥⅦⅧⅨⅩ])[\.\)]\s+|\(\d{1,2}\)\s+|\[)([^\]]+?)(?:\])?\s*$"
)
_PIPE_LINE_RE = re.compile(r"\|")
_DOCX_HEADING = re.compile(rf"(#{{1,{MAX_HEADING_LEVEL}}}) (.+)")
_TABLE_LINE = "| "  # 읽개의 표 줄 머리(docx_reader._table_lines)
# 손 번호 꼴의 순위(규칙 2): 로마자 → 「1.」 → 「1)」·「(1)」
_HAND = (re.compile(r"[ⅠⅡⅢⅣⅤⅥⅦⅧⅨⅩ][.)]\s"), re.compile(r"\d{1,2}\.\s"), re.compile(r"\d{1,2}\)\s|\(\d{1,2}\)\s"))
_NUMBERED = re.compile(r"\d|[Ⅰ-Ⅻ]|\(\d")
_TITLE_END = re.compile(r"(?:보고서|보고|report)$", re.IGNORECASE)
_LEAD = re.compile(r"#+|\[|\d{1,2}(?:\.\d{1,2})*[.)](?!\d)|\d{1,2}(?:\.\d{1,2})+(?=\s)|[Ⅰ-Ⅻ]+[.)]|\(\d{1,2}\)")


@dataclass(frozen=True)
class Outline:
    title: str | None  # 문서 제목(항목이 아니다)
    sections: list[TemplateSection]  # 초안 항목(id s1…)
    items: list[LearnOutlineItem]  # 원본의 모든 제목 후보(항목 · 싣지 않은 것) — 원본 차례
    tables_total: int  # 항목 아래의 표 수
    tables_with_columns: int  # 그 가운데 열 이름을 읽은 표 수
    levels: frozenset[int] = frozenset()  # 초안이 항목으로 삼은 단계(coverage 의 headings_total 을 칸으로 센다)
    table_orders: frozenset[int] = frozenset()  # 바로 아래에 표가 있는 후보의 order(열을 못 읽은 표 포함)


@dataclass
class _Cand:
    idx: int  # 줄 번호
    heading: str
    mark: str  # heading · list · toc · cover
    level: int = 1
    hashes: int = 0  # 「#」 수(글 길)
    hand: int | None = None  # 손 번호 꼴의 순위(글 길)
    bracket: bool = False  # 「[제목]」 꼴(글 길)


def _spans(h: str, words: tuple[str, ...]) -> list[tuple[int, int]]:
    """h 안에서 낱말이 걸린 자리(시작, 끝) 모두."""
    out: list[tuple[int, int]] = []
    for w in words:
        at = h.find(w)
        while at >= 0:
            out.append((at, at + len(w)))
            at = h.find(w, at + 1)
    return out


def infer_binding(heading: str) -> tuple[BlockKind, DataBinding]:
    """제목 → (종류, 연결 자료)의 초안. 못 맞추면 ("manual", "manual_input") — 표가 있어도 WBS 로 보내지 않는다.

    새 연결 자료(등록부의 낱말): 한 제목에 두 자료의 낱말이 함께 걸리면 한쪽을 고르지 않고 잇지 않는다(R-37 — 틀리게 잇는
    것보다 비워 두고 LLM 이 정하게 한다). 옛 규칙의 낱말이 함께 걸려도 같다 — 다만 새 낱말과 같은 글자에 걸린 것(위험등급 ⊃ 위험)
    과, 그 새 자료가 자리를 대신한 옛 자료(_REPLACED)의 낱말은 부딪힘이 아니다. 새 낱말이 없으면 옛 규칙을 위에서부터."""
    h = heading.lower().replace(" ", "")
    new = [(kind, binding, spans) for words, kind, binding in registry.learn_rules() if (spans := _spans(h, words))]
    if len(new) > 1:
        return "manual", "manual_input"
    if new:
        kind, binding, spans = new[0]
        for words, _kind, old in _OLD_RULES:
            if old != _REPLACED.get(binding) and any(not any(a < e and s < b for a, b in spans) for s, e in _spans(h, words)):
                return "manual", "manual_input"
        return kind, binding  # type: ignore[return-value]
    if "요약표" in h:  # 「요약표」(요약 + 표)는 요약 글이 아니다 — 옛 낱말 「요약」으로 글 블록에 잇지 않는다
        return "manual", "manual_input"
    for words, kind, binding in _OLD_RULES:
        if any(w in h for w in words):
            return kind, binding
    return "manual", "manual_input"


def norm_title(heading: str) -> str:
    """같은 제목 판정용 — 앞 번호(#, 1., Ⅰ., (1), [ ]) · 공백을 빼고 소문자."""
    h, pos = heading.strip(), 0
    while (m := _LEAD.match(h, pos)) is not None:  # 자리만 옮긴다 — 글을 다시 자르지 않는다(긴 제목에서도 한 번 훑기)
        pos = m.end()
        while pos < len(h) and h[pos].isspace():
            pos += 1
    return "".join(h[pos:].replace("]", "").split()).lower()


def _marked(line: str) -> tuple[str, str] | None:
    """(표시, 글) — 읽개의 「싣지 않은 후보」 줄. 읽개의 표 줄 `(표지) | … |`(표시 뒤가 「| 」)는 None."""
    for prefix, mark in _MARKS:
        if line.startswith(prefix):
            rest = line[len(prefix):]
            return None if mark == "cover" and rest.startswith(_TABLE_LINE) else (mark, rest.strip())
    return None


def _text_candidate(idx: int, line: str) -> _Cand | None:
    if len(line) > 70 or "|" in line or not _HEADING_RE.match(line):
        return None
    hashes = len(line) - len(line.lstrip("#"))
    if hashes:
        return _Cand(idx, line.lstrip("#").strip(), "heading", hashes=hashes)
    if line.startswith("["):
        return _Cand(idx, line[1:].rstrip().rstrip("]").strip(), "heading", bracket=True)
    hand = next((rank for rank, form in enumerate(_HAND) if form.match(line)), None)
    return _Cand(idx, line, "heading", hand=hand)


def _candidates(lines: list[str], docx: bool) -> list[_Cand]:
    out: list[_Cand] = []
    for idx, raw in enumerate(lines):
        line = raw.strip()
        if (marked := _marked(line)) is not None:
            cand: _Cand | None = _Cand(idx, marked[1], marked[0])
        elif docx:
            m = _DOCX_HEADING.fullmatch(line)
            cand = _Cand(idx, m.group(2).strip(), "heading", level=len(m.group(1))) if m else None
        else:
            cand = _text_candidate(idx, line) if line else None
        if cand is not None and cand.heading:
            out.append(cand)
    return out


def _take_title(cands: list[_Cand]) -> str | None:
    """글 길의 문서 제목(설계 4.1): 첫 제목 줄이 ⓐ 문서에 하나뿐인 `#` 한 개짜리 ⓑ 번호 없이 「보고서 · 보고 · Report」로 끝남."""
    heads = [c for c in cands if c.mark == "heading"]
    if not heads:
        return None
    first = heads[0]
    only_top = first.hashes == 1 and sum(c.hashes == 1 for c in heads) == 1
    plain_title = first.hand is None and not _NUMBERED.match(first.heading) and _TITLE_END.search(first.heading)
    if not (only_top or plain_title):
        return None
    cands.remove(first)
    return first.heading


def _text_levels(cands: list[_Cand]) -> None:
    heads = [c for c in cands if c.mark == "heading"]
    ranks = sorted({c.hand for c in heads if c.hand is not None})
    for c in heads:
        if c.hashes:
            c.level = c.hashes
        elif c.hand is not None:
            c.level = ranks.index(c.hand) + 1
    top = min((c.level for c in heads if not c.bracket), default=1)
    for c in heads:
        if c.bracket:
            c.level = top


def _item_levels(cands: list[_Cand], docx: bool) -> set[int]:
    if docx:  # 1단계만 항목(R-H3b). 1단계가 없으면 뼈대의 `#` 줄 가운데 가장 얕은 단계(판정 I-2)
        return {min((c.level for c in cands if c.mark == "heading"), default=1)}
    levels = sorted({c.level for c in cands if c.mark == "heading"})
    if len(levels) > 1 and sum(c.level == levels[0] for c in cands if c.mark == "heading") <= 3:
        return set(levels[:2])
    return set(levels[:1])


def _mark_levels(cands: list[_Cand]) -> None:
    """목록 줄은 바로 위 제목 + 1, 목차 · 표지 줄은 1."""
    parent = 0
    for c in cands:
        if c.mark == "heading":
            parent = c.level
        elif c.mark == "list":
            c.level = min(parent + 1, MAX_HEADING_LEVEL)


def _table_after(lines: list[str], idx: int, stops: set[int], docx: bool) -> list[str] | None:
    """제목 아래의 표 머리줄 → 열(8개까지). 표가 없으면 None, 열을 못 읽으면 []. 다음 제목 후보에서 멈춘다(R-T2)."""
    for j in range(idx + 1, min(idx + 1 + TABLE_WINDOW, len(lines))):
        if j in stops:
            return None
        line = lines[j].strip()
        if docx:
            line = line.removeprefix(COVER_MARK)
            if not line.startswith(_TABLE_LINE):
                continue
        elif not line or set(line) <= set("|-: ") or not _PIPE_LINE_RE.search(line):
            continue
        cells = [c for c in (c.strip() for c in line.strip("|").split("|")) if c]
        return cells[:TABLE_COLUMNS] if len(cells) >= 2 else []
    return None


def _section(sid: str, heading: str, cols: list[str] | None) -> TemplateSection:
    kind, binding = infer_binding(heading)
    prompt = ("원본 표 열: " + " · ".join(cols))[:PROMPT_MAX] if binding == "manual_input" and cols else ""
    return TemplateSection(id=sid, heading=heading[:HEADING_MAX], block_kind=kind, data_binding=binding,
                           table_columns=list(cols) if kind == "table" and cols else [], section_prompt=prompt)


def _drop_reason(c: _Cand, keep: set[int], carried: int, last: str | None) -> str:
    if c.mark != "heading":
        return _MARK_REASONS[c.mark]
    if c.level not in keep:
        return SUB_REASON
    if last and norm_title(c.heading) == last:  # 번호만 있는 제목(정리하면 빈 글)끼리는 같다고 보지 않는다
        return DUP_REASON
    return CAP_REASON if carried >= MAX_SECTIONS else ""


def build_outline(text: str, *, title: str | None = None, docx: bool = False) -> Outline:
    """글 → 절 목록 초안. docx=True 는 읽개의 뼈대 글(표시를 그대로 읽는다), 그 밖은 글 길의 규칙(모듈 설명)."""
    lines = text.split("\n") if docx else text.splitlines()  # 읽개는 「\n」으로만 잇는다(문단 안의 다른 줄바꿈 글자는 제목 글)
    cands = _candidates(lines, docx)
    if not docx:
        if title is None:
            title = _take_title(cands)
        _text_levels(cands)
    _mark_levels(cands)
    keep, stops = _item_levels(cands, docx), {c.idx for c in cands}
    sections: list[TemplateSection] = []
    items: list[LearnOutlineItem] = []
    tables = [0, 0]
    table_orders: set[int] = set()
    last: str | None = None
    for order, c in enumerate(cands, 1):
        cols = _table_after(lines, c.idx, stops, docx)
        if cols is not None:
            table_orders.add(order)
        common = {"order": order, "level": c.level, "heading": c.heading, "table_columns": cols or [], "mark": c.mark}
        if reason := _drop_reason(c, keep, len(sections), last):
            items.append(LearnOutlineItem(status="dropped", reason=reason, **common))
            continue
        sec = _section(f"s{len(sections) + 1}", c.heading, cols)
        sections.append(sec)
        last = norm_title(c.heading)
        tables[0] += cols is not None
        tables[1] += bool(cols)
        manual = sec.data_binding == "manual_input"
        items.append(LearnOutlineItem(status="manual" if manual else "bound", data_binding=sec.data_binding,
                                      section_id=sec.id, reason=(MANUAL_REASON + (MANUAL_TABLE_NOTE if cols else ""))
                                      if manual else "", **common))
    return Outline(title, sections, items, tables[0], tables[1], frozenset(keep), frozenset(table_orders))


def _order_kept(items: list[LearnOutlineItem], sections: list[TemplateSection]) -> bool:
    orders: dict[str, list[int]] = {}
    for i in items:
        orders.setdefault(i.heading[:HEADING_MAX], []).append(i.order)
    last = 0
    for s in sections:
        later = [o for o in orders.get(s.heading, []) if o > last]
        if later:
            last = later[0]
        elif s.heading in orders:
            return False
    return True


def coverage_of(outline: Outline, sections: list[TemplateSection], source: str, llm: str) -> LearnCoverage:
    """outline 의 수 — 까닭 글이나 제목 글이 아니라 칸(mark · level · status)으로 센다.
    headings_total = 초안이 항목 단계로 본 제목 줄(mark heading · level ∈ outline.levels), captured = 그 가운데 항목이 된 것
    (늘 headings_total 이하). 에이전트가 다른 단계 · 표시에서 올린 항목은 두 수에 들지 않고 bound · manual 에만 든다."""
    items = outline.items
    level_heads = [i for i in items if i.mark == "heading" and i.level in outline.levels]
    return LearnCoverage.model_validate({
        "source": source, "headings_total": len(level_heads),
        "captured": sum(i.status != "dropped" for i in level_heads),
        "bound": sum(i.status == "bound" for i in items), "manual": sum(i.status == "manual" for i in items),
        "dropped": sum(i.status == "dropped" for i in items), "tables_total": outline.tables_total,
        "tables_with_columns": outline.tables_with_columns, "order_kept": _order_kept(items, sections), "llm": llm,
    })


# ── 에이전트(LLM)의 답을 검증해 넣기(판정 R-A2 · R-V1 [T4]) — 판단은 에이전트, 검증은 여기 ───────────────────
# 에이전트는 후보를 글이 아니라 번호로 가리킨다(R-V1): 후보 번호 = 「c」 + order(원본 차례 = Outline.items 차례).
AGENT_UP = "에이전트가 항목으로 올렸습니다"
AGENT_DOWN = "에이전트가 항목에서 뺐습니다"
AGENT_SKIP = "에이전트가 항목으로 삼지 않았습니다"  # 초안도 싣지 않았지만 그 까닭(같은 제목 · 상한)이 에이전트 판단 뒤 맞지 않게 된 후보
AGENT_BOUND = "에이전트가 연결 자료를 정했습니다"  # 초안 항목인데 연결 자료를 초안과 다르게 정한 줄(R-40 ②)
AGENT_MANUAL = "에이전트가 직접 입력으로 두었습니다"  # 그 가운데 규칙이 이은 것을 직접 입력으로 돌린 줄
AGENT_REASON_MAX = 80
_STALE = (DUP_REASON, CAP_REASON)  # 다른 항목의 운명에 따라 달라지는 초안의 까닭
_NUMBER = re.compile(r"\[?[cC]?(\d{1,6})\]?")


def candidate_id(item: LearnOutlineItem) -> str:
    """후보 번호(프롬프트의 「[c7]」 · 답의 candidate)."""
    return f"c{item.order}"


def candidate_number(raw: object) -> int | None:
    """답의 후보 번호를 너그럽게 읽는다(판정 R-V1a): 「[c5]」·「c5」·「C5」·「c05」·「5」·정수 5 → 5. 그 밖(글 · 음수 · 0 ·
    참거짓 · 소수)은 None. 범위(프롬프트에 있던 번호인가)는 부르는 쪽이 본다."""
    if isinstance(raw, bool):
        return None
    if isinstance(raw, int):
        return raw if raw > 0 else None
    m = _NUMBER.fullmatch(str(raw).strip()) if isinstance(raw, str) else None
    return int(m.group(1)) or None if m else None


@dataclass(frozen=True)
class Pick:
    """에이전트가 절로 고른 것 하나 — 종류 · 연결 자료는 값 목록 안의 값(picks_of)."""

    candidate: int | None  # 후보 번호(candidate_number). None = 번호를 내지 않은 자기 절(글 · 그림 길만), 0 = 읽을 수 없는 번호
    heading: str  # 자기 절의 제목(후보를 가리키면 쓰지 않는다 — 제목은 늘 후보의 글)
    block_kind: BlockKind
    data_binding: DataBinding
    section_prompt: str = ""
    reason: str = ""  # 초안과 다르게 정한 까닭(있으면)
    table_columns: tuple[str, ...] = ()  # 글 · 그림 길에서만 — docx 는 원본 열을 쓴다
    bad_binding: bool = False  # 등록부에 없는 연결 자료를 골라 manual_input 으로 바꿨다


@dataclass(frozen=True)
class Agreed:
    outline: Outline | None  # 검증한 결과. 받아들인 절이 없으면 None(초안으로)
    unknown: int  # 없는 후보 번호(프롬프트에 없던 번호 · 꼴이 틀린 번호)를 낸 수
    bad_bindings: list[str]  # 등록부에 없는 연결 자료를 골라 쓰지 않은 절의 제목
    raised: int = 0  # 초안이 싣지 않았는데 에이전트가 올려 실린 후보
    lowered: int = 0  # 초안이 실었는데 에이전트가 뺀 후보
    capped: int = 0  # 상한을 넘어 싣지 않은 후보(에이전트가 골랐거나 초안이 실을 것이던 것)


# LLM 답의 값 목록(등록부) — 응답 스키마(learner.LEARN_SCHEMA)와 검증이 함께 쓴다
VALID_BLOCK_KINDS: set[str] = {"prose", "kpi", "table", "chart", "manual"}
VALID_BINDINGS: set[str] = set(registry.ids())
_BINDING_KIND_MAP: dict[str, BlockKind] = {s.id: s.kind for s in registry.specs()}


def _match_fallback_cols(heading: str, fallback_sections: list[TemplateSection]) -> list[str]:
    norm = heading.lower().replace(" ", "")
    for sec in fallback_sections:
        sh = sec.heading.lower().replace(" ", "")
        if (sh == norm or (len(norm) >= 3 and (norm in sh or sh in norm))) and sec.table_columns:
            return list(sec.table_columns)
    return []


def _resolve(heading: str, kind: str, binding: str, bad: bool) -> tuple[BlockKind, DataBinding]:
    """종류 · 연결 자료(값 목록 안) → 쓸 값. 에이전트의 정함이 이긴다(R-40) — 직접 입력이라 했으면 규칙이 제목을 맞춰도 직접 입력.
    규칙으로 돌아가는 것은 검증에서 떨어진 답(bad — 등록부에 없는 연결 자료)뿐이다. 그 밖은 연결 자료의 종류."""
    if binding == "manual_input":
        return infer_binding(heading) if bad else ("manual", "manual_input")
    return _BINDING_KIND_MAP.get(binding, kind), binding  # type: ignore[return-value]


def picks_of(raw: list, fallback: list[TemplateSection], docx: bool) -> list[Pick]:
    """LLM 의 sections → Pick(값 목록 밖의 종류는 manual, 연결 자료는 manual_input 으로 표시). 번호도 제목도 없으면 버린다.
    글 길의 표 열은 LLM 의 것, 없으면 (자기 절의 제목으로) 규칙 결과에서 찾는다."""
    picks: list[Pick] = []
    for item in raw:
        if not isinstance(item, dict):
            continue
        raw_id, heading = item.get("candidate"), str(item.get("heading") or "").strip()
        given = raw_id is not None and str(raw_id).strip() != ""
        if not given and not heading:
            continue
        cid = (candidate_number(raw_id) or 0) if given else None
        kind = str(item.get("block_kind") or "manual")
        binding = str(item.get("data_binding") or "manual_input")
        bad = binding not in VALID_BINDINGS
        cols: list[str] = []
        if not docx:
            raw_cols = item.get("table_columns") if isinstance(item.get("table_columns"), list) else []
            cols = [str(c).strip() for c in raw_cols if str(c).strip()][:8]
            cols = cols or (_match_fallback_cols(heading, fallback) if heading else [])
        picks.append(Pick(cid, heading, kind if kind in VALID_BLOCK_KINDS else "manual",  # type: ignore[arg-type]
                          "manual_input" if bad else binding, str(item.get("section_prompt") or ""),  # type: ignore[arg-type]
                          str(item.get("reason") or ""), tuple(cols), bad))
    return picks


def removed_of(raw: object) -> dict[int, str]:
    """not_sections → {후보 번호(candidate_number — sections 와 같은 읽기): 까닭}. 읽을 수 없는 번호는 버린다."""
    out: dict[int, str] = {}
    for item in raw if isinstance(raw, list) else []:
        if isinstance(item, dict) and (cid := candidate_number(item.get("candidate"))):
            out.setdefault(cid, str(item.get("reason") or ""))
    return out


def _agent_reason(base: str, why: str) -> str:
    why = why.strip()
    return f"{base} — {why[:AGENT_REASON_MAX]}" if why else base


def _picked_section(sid: str, heading: str, pick: Pick, cols: list[str]) -> TemplateSection:
    """에이전트가 고른 절(제목은 후보의 글). 못 맞춘 표 절은 원본 표 열을 절 지시 앞에 남긴다(규칙 6)."""
    kind, binding = _resolve(heading, pick.block_kind, pick.data_binding, pick.bad_binding)
    prompt = pick.section_prompt
    if binding == "manual_input" and cols:
        prompt = "원본 표 열: " + " · ".join(cols) + (f" — {prompt}" if prompt else "")
    return TemplateSection(id=sid, heading=heading[:HEADING_MAX], block_kind=kind, data_binding=binding,
                           table_columns=list(cols) if kind == "table" else [], section_prompt=prompt[:PROMPT_MAX])


def _carried(item: LearnOutlineItem, sec: TemplateSection, promoted: bool, why: str, rebound: bool = False) -> LearnOutlineItem:
    """항목이 된 줄. promoted = 초안이 싣지 않았는데 에이전트가 올림, rebound = 초안 항목인데 에이전트가 연결 자료를 초안과
    다르게 정함(R-40 ②) — 둘 다 에이전트의 판단(decided_by="agent")이고 까닭은 에이전트가 낸 글이다."""
    manual = sec.data_binding == "manual_input"
    if promoted:
        reason = _agent_reason(AGENT_UP, why)
    elif rebound:
        reason = _agent_reason(AGENT_MANUAL if manual else AGENT_BOUND, why)
    else:
        reason = MANUAL_REASON + (MANUAL_TABLE_NOTE if item.table_columns else "") if manual else ""
    return item.model_copy(update={"status": "manual" if manual else "bound", "data_binding": sec.data_binding,
                                   "section_id": sec.id, "reason": reason,
                                   "decided_by": "agent" if promoted or rebound else "rule"})


def _dropped(item: LearnOutlineItem, reason: str, by: str = "rule") -> LearnOutlineItem:
    return item.model_copy(update={"status": "dropped", "data_binding": None, "section_id": None, "reason": reason,
                                   "decided_by": by})


class _Builder:
    """원본 차례로 항목을 쌓는다 — 바로 앞 항목과 같은 제목은 한 번만, 상한 `MAX_SECTIONS`(넘으면 「싣지 않음」, 코드의 판정)."""

    def __init__(self, draft: Outline, removed: dict[int, str]) -> None:
        self.draft, self.removed = draft, removed
        self.raised = self.lowered = self.capped = 0
        self.sections: list[TemplateSection] = []
        self.items: list[LearnOutlineItem] = []
        self.bad: list[str] = []
        self.tables = [0, 0]
        self.last: str | None = None
        self.by_id = {s.id: s for s in draft.sections}

    def add(self, item: LearnOutlineItem, pick: Pick | None, promoted: bool, cols: list[str], table: bool) -> None:
        if self.last and norm_title(item.heading) == self.last:
            self.items.append(_dropped(item, DUP_REASON))
            return
        if len(self.sections) >= MAX_SECTIONS:
            self.items.append(_dropped(item, CAP_REASON))
            self.capped += 1
            return
        sid = f"s{len(self.sections) + 1}"
        if pick is not None:
            sec = _picked_section(sid, item.heading, pick, cols)
        elif item.section_id in self.by_id:
            sec = self.by_id[item.section_id or ""].model_copy(update={"id": sid})
        else:  # 초안이 같은 제목 · 상한으로만 뺀 뒤쪽 후보 — 초안의 규칙을 다시 적용한다
            sec = _section(sid, item.heading, cols if item.order in self.draft.table_orders else None)
        self.raised += promoted
        self.sections.append(sec)
        self.last = norm_title(item.heading)
        self.tables[0] += table
        self.tables[1] += table and bool(cols)
        self.bad += [item.heading] if pick is not None and pick.bad_binding else []
        # 초안 항목의 연결 자료를 에이전트가 다르게 정했는가 — 검증에서 떨어진 답(bad)은 규칙이 정한 것이라 아니다
        rebound = (pick is not None and not pick.bad_binding and not promoted and item.status != "dropped"
                   and sec.data_binding != item.data_binding)
        self.items.append(_carried(item, sec, promoted, pick.reason if pick else "", rebound))

    def keep(self, item: LearnOutlineItem, shown: bool) -> None:
        """에이전트가 고르지 않은 후보(에이전트에게 번호를 보인 것 shown): 초안이 실었으면 「에이전트가 뺌」, 초안이 같은 제목 · 상한으로
        뺐으면 그 까닭이 이제 맞지 않으므로 「에이전트가 삼지 않음」, 그 밖은 초안 그대로."""
        why = _agent_reason(AGENT_DOWN, self.removed.get(item.order, ""))
        if shown and item.status != "dropped":
            self.items.append(_dropped(item, why, "agent"))
            self.lowered += 1
        elif shown and item.reason in _STALE:
            self.items.append(_dropped(item, _agent_reason(AGENT_SKIP, self.removed.get(item.order, "")), "agent"))
        else:
            self.items.append(item)

    def result(self, unknown: int, items: list[LearnOutlineItem] | None = None) -> Agreed:
        d = self.draft
        out = Outline(d.title, self.sections, items or self.items, self.tables[0], self.tables[1], d.levels,
                      d.table_orders)
        return Agreed(out, unknown, self.bad, self.raised, self.lowered, self.capped)


def _by_id(draft: Outline, picks: list[Pick], seen: int) -> tuple[dict[int, Pick], int]:
    """번호가 있는 Pick → {후보 자리: Pick}(같은 번호는 앞의 것 하나) · 없는 번호 수. 프롬프트에 번호가 있던 앞 `seen` 개만 안다."""
    ids = {item.order: n for n, item in enumerate(draft.items[:seen])}
    chosen: dict[int, Pick] = {}
    unknown = 0
    for p in picks:
        if p.candidate is None:
            continue
        n = ids.get(p.candidate)
        if n is None:
            unknown += 1
        elif n not in chosen:
            chosen[n] = p
    return chosen, unknown


def _follows_draft(item: LearnOutlineItem) -> bool:
    """번호가 없던 뒤쪽 후보 가운데 초안의 규칙을 다시 적용할 것 — 초안이 실었거나, 같은 제목 · 상한으로만 뺀 것."""
    return item.status != "dropped" or item.reason in _STALE


def agree(draft: Outline, picks: list[Pick], removed: dict[int, str], seen: int) -> Agreed:
    """Word 길: 에이전트가 번호로 고른 후보를 검증해 넣는다(판정 R-V1). 받아들인 것이 없으면 outline None(초안으로).

    번호는 프롬프트에 있던 것(앞 `seen` 개 후보)만 — 그 밖 · 꼴이 틀린 번호 · 번호 없는 것은 버리고 수를 센다. 같은 번호는 한 번,
    차례는 원본 차례, 제목은 후보의 글. 번호가 없던 뒤쪽 후보는 초안의 판정 그대로. 초안과 달라진 줄은 decided_by="agent" 와 까닭
    (removed: 뺀 후보 번호 → 에이전트의 까닭).
    """
    chosen, unknown = _by_id(draft, picks, seen)
    unknown += sum(p.candidate is None for p in picks)  # Word 길에는 자기 절이 없다
    if not chosen:
        return Agreed(None, unknown, [])
    out = _Builder(draft, removed)
    for n, item in enumerate(draft.items):
        if n in chosen or (n >= seen and _follows_draft(item)):
            out.add(item, chosen.get(n), n in chosen and item.status == "dropped", item.table_columns,
                    item.order in draft.table_orders)
        else:
            out.keep(item, n < seen)
    return out.result(unknown)


def listed(draft: Outline, picks: list[Pick], removed: dict[int, str], seen: int) -> Agreed:
    """글 · 그림 길: 에이전트의 목록을 그 차례로 쓴다. 번호로 가리킨 후보는 Word 길과 같이 검증하고, 번호 없는 자기 절은 지금처럼
    받는다(제목이 초안 후보와 `norm_title` 로 같으면 그 후보로 본다). 목록에 없는 초안 항목은 「에이전트가 뺌」으로 원본 차례에
    끼우고, 번호가 없던 뒤쪽은 초안대로 뒤에 잇는다. order 는 이 목록의 차례로 다시 매긴다(원본에 없는 제목이 끼기 때문)."""
    items = draft.items
    chosen, unknown = _by_id(draft, picks, seen)
    free: dict[str, list[int]] = {}
    for n, item in enumerate(items[:seen]):
        if n not in chosen and (key := norm_title(item.heading)):
            free.setdefault(key, []).append(n)
    slot = {id(p): n for n, p in chosen.items()}
    rows: list[tuple[int | None, Pick | None]] = []
    for p in picks:
        if p.candidate is not None:
            if id(p) in slot:
                rows.append((slot[id(p)], p))
        else:
            key = norm_title(p.heading)
            rows.append((free[key].pop(0) if free.get(key) else None, p))
    if not rows:
        return Agreed(None, unknown, [])
    rows += [(n, None) for n in range(seen, len(items)) if _follows_draft(items[n])]
    matched = {n for n, _ in rows if n is not None}
    out, nxt = _Builder(draft, removed), 0

    def flush(upto: int) -> None:
        nonlocal nxt
        while nxt < upto:
            if nxt not in matched:
                out.keep(items[nxt], nxt < seen)
            nxt += 1

    for n, p in rows:
        if n is not None:
            flush(n)
            item = items[n]
            cols = list(p.table_columns) if p and p.table_columns else item.table_columns
            out.add(item, p, p is not None and item.status == "dropped", cols, item.order in draft.table_orders)
        elif p is not None:
            new = LearnOutlineItem(order=0, level=min(draft.levels, default=1), heading=p.heading[:HEADING_MAX],
                                   status="dropped", table_columns=list(p.table_columns))
            out.add(new, p, True, list(p.table_columns), bool(p.table_columns))
    flush(len(items))
    return out.result(unknown, [i.model_copy(update={"order": k}) for k, i in enumerate(out.items, 1)])
