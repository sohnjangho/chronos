"""⑦ 근거 자료 — 근거 목록 API(GET /api/evidence?schedule_id=)가 읽는 같은 함수(evidence.service.list_evidence)의 줄에서
날씨 근거를 뺀 것. 근거 id 차례, 줄마다 [제목, 출처(사이트), 날짜, 쓰인 곳]과 제목의 링크(근거의 주소 — 그리는 쪽의 safe_href 가 거른다).

보이는 범위: list_evidence 는 일정의 근거를 로그인한 누구에게나 같게 준다(사용자를 보지 않는다) — 보고서도 누르는 사람과 무관하다.
링크는 그 일정(과 그 일정을 만든 초안)의 것만 온다 — 다른 일정의 가정 이름은 실리지 않는다.
고객이 읽는 문서라 목록 화면보다 좁힌다(판정 R-35): 「다시 쓰지 않기」(retired)로 한 근거는 싣지 않고, 정보 API · 관리 포인트
겨냥 검색 줄(mode info · knowledge)은 줄만 싣고 링크는 싣지 않는다(키 없는 API 주소 · 서비스 첫 화면은 출처가 아니다).
요약글 · 검색어 · 근거 id · 저장 경로 · 조건의 내부 id 는 싣지 않는다.
쓰인 곳 = 링크마다 가정 이름표 또는 조건 창의 조건 이름표(못 찾으면 「(지워진 조건)」) — 조건 이름이 필요할 때만 조건 창을 읽는다. 읽기만 한다.
"""

import re

from sqlalchemy import select

from app.programs.conditions.schemas import ConditionsOut
from app.programs.evidence import service as evidence_service
from app.programs.evidence.schemas import EvidenceOut
from app.programs.reports import bindings, schemas
from app.programs.reports.bindings.condition_check import activity_names, report_label
from app.programs.reports.bindings.context import Ctx
from app.programs.reports.schemas import ReportBlock, TemplateSection
from app.store.evidence import INFO_MODE, KNOWLEDGE_MODE, WEATHER_MODE
from app.store.tables import EvidenceItem

CAP = 15
EMPTY = "이 일정에 붙은 근거가 없습니다"
COLUMNS = ["제목", "출처", "날짜", "쓰인 곳"]
GONE = "(지워진 조건)"  # 이름을 못 찾은 조건 — 내부 id 를 싣지 않는다
NO_LINK_MODES = (INFO_MODE, KNOWLEDGE_MODE)  # 이 줄의 주소는 출처 링크가 아니다
ISO_DAY = re.compile(r"\d{4}-\d{2}-\d{2}")
# 제어 글자(탭 · 줄바꿈 밖의 \x00–\x1f)와 양방향 제어 글자(U+202A–202E · U+2066–2069) — 밖에서 온 글이 문서의 글자 차례를 뒤집지 못하게
_UNSAFE = re.compile("[\x00-\x08\x0b-\x1f\u202a-\u202e\u2066-\u2069]")


def _text(value: str) -> str:
    """칸 글 — 제어 · 양방향 제어 글자를 지우고, 줄바꿈 · 연속 공백을 한 칸으로, 칸 한도(R-17)에서 자른다(길이 하나가 블록
    전체를 실패시키지 않게). ⑯ 날씨도 이 함수를 쓴다."""
    line = " ".join(_UNSAFE.sub("", str(value)).split())
    limit = schemas.MAX_CELL_CHARS
    return line if len(line) <= limit else line[: limit - 1] + "…"


def _day(ctx: Ctx, published: str | None) -> str:
    if not published or not published.strip():
        return "—"
    day = published.strip()
    if ISO_DAY.fullmatch(day):
        try:
            return ctx.day(day)
        except ValueError:  # 2027-02-31 같은 날은 글 그대로
            pass
    return _text(day)


def _names(ctx: Ctx, rows: list[EvidenceOut]) -> dict[str, str]:
    """조건 id → 조건 창의 이름표. 조건에 붙은 링크가 있을 때만 읽는다."""
    if not any(link.condition_id for e in rows for link in e.links):
        return {}
    out: ConditionsOut = ctx.conditions()
    layers = (out.layers.base, out.layers.domain, out.layers.mine, out.layers.input)
    names = activity_names(ctx)
    return {c.id: report_label(c, out.resources, out.deadline_label, names) for layer in layers for c in layer}  # ⑤ 와 같은 이름표


def _where(e: EvidenceOut, names: dict[str, str]) -> str:
    used = [link.assumption_label or names.get(link.condition_id or "", GONE) for link in e.links
            if link.assumption_label or link.condition_id]
    return _text(" · ".join(dict.fromkeys(used))) or "—"


def _retired(ctx: Ctx, ids: list[int]) -> set[int]:
    """「다시 쓰지 않기」로 한 근거 id — 목록 API 의 줄에는 그 칸이 없어 근거 줄에서 읽는다(양식에 ⑦ 절이 여럿이어도 한 번)."""
    if not ids:
        return set()
    return ctx.once("evidence_retired", lambda: set(ctx.session.scalars(
        select(EvidenceItem.id).where(EvidenceItem.id.in_(ids), EvidenceItem.retired.is_(True)))))


def build(sec: TemplateSection, ctx: Ctx) -> ReportBlock:
    head = {"id": sec.id, "heading": sec.heading, "block_kind": sec.block_kind, "data_binding": sec.data_binding}
    listed = ctx.once("evidence", lambda: evidence_service.list_evidence(ctx.session, ctx.user, ctx.schedule_id, None))
    retired = _retired(ctx, [e.id for e in listed])
    rows = [e for e in listed if e.mode != WEATHER_MODE and e.id not in retired]
    if not rows:
        return ReportBlock(**head, text=EMPTY)
    names = _names(ctx, rows)
    cells = [[_text(e.title), _text(e.hostname), _day(ctx, e.date), _where(e, names)] for e in rows]
    links = ["" if e.mode in NO_LINK_MODES or len(e.url) > schemas.MAX_CELL_CHARS else e.url for e in rows]
    t = bindings.table(COLUMNS, cells, cap=CAP, row_links=links[:CAP])
    return ReportBlock(**head, lead=f"이 일정의 조건·가정을 받친 근거 {len(rows)}건", tables=[t])
