"""⑦ 근거 자료 — 근거 목록 API(GET /api/evidence?schedule_id=)가 읽는 같은 함수(evidence.service.list_evidence)의 줄에서
날씨 근거를 뺀 것. 근거 id 차례, 줄마다 [제목, 출처(사이트), 날짜, 쓰인 곳]과 제목의 링크(근거의 주소 — 그리는 쪽의 safe_href 가 거른다).

보이는 범위: list_evidence 는 일정의 근거를 로그인한 누구에게나 같게 준다(사용자를 보지 않는다) — 보고서도 누르는 사람과 무관하다.
다시 쓰지 않기(retired)로 한 근거도 그 목록처럼 그대로 싣는다. 요약글 · 검색어 · 근거 id · 저장 경로는 싣지 않는다.
쓰인 곳 = 링크마다 가정 이름표 또는 조건 창의 조건 이름표(못 찾으면 조건 id) — 조건 이름이 필요할 때만 조건 창을 읽는다. 읽기만 한다.
"""

import re

from app.programs.conditions.schemas import ConditionsOut
from app.programs.evidence import service as evidence_service
from app.programs.evidence.schemas import EvidenceOut
from app.programs.reports import bindings, schemas
from app.programs.reports.bindings.condition_check import cond_label
from app.programs.reports.bindings.context import Ctx
from app.programs.reports.schemas import ReportBlock, TemplateSection
from app.store.evidence import WEATHER_MODE

CAP = 15
EMPTY = "이 일정에 붙은 근거가 없습니다"
COLUMNS = ["제목", "출처", "날짜", "쓰인 곳"]
ISO_DAY = re.compile(r"\d{4}-\d{2}-\d{2}")


def _text(value: str) -> str:
    """칸 글 — 줄바꿈 · 연속 공백을 한 칸으로, 칸 한도(R-17)에서 자른다(길이 하나가 블록 전체를 실패시키지 않게)."""
    line = " ".join(str(value).split())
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
    return {c.id: cond_label(c, out.resources, out.deadline_label) for layer in layers for c in layer}  # ⑤ 와 같은 이름표


def _where(e: EvidenceOut, names: dict[str, str]) -> str:
    used = [link.assumption_label or names.get(link.condition_id or "", link.condition_id) for link in e.links
            if link.assumption_label or link.condition_id]
    return _text(" · ".join(dict.fromkeys(used))) or "—"


def build(sec: TemplateSection, ctx: Ctx) -> ReportBlock:
    head = {"id": sec.id, "heading": sec.heading, "block_kind": sec.block_kind, "data_binding": sec.data_binding}
    listed = ctx.once("evidence", lambda: evidence_service.list_evidence(ctx.session, ctx.user, ctx.schedule_id, None))
    rows = [e for e in listed if e.mode != WEATHER_MODE]
    if not rows:
        return ReportBlock(**head, text=EMPTY)
    names = _names(ctx, rows)
    cells = [[_text(e.title), _text(e.hostname), _day(ctx, e.date), _where(e, names)] for e in rows]
    links = [e.url if len(e.url) <= schemas.MAX_CELL_CHARS else "" for e in rows]
    t = bindings.table(COLUMNS, cells, cap=CAP, row_links=links[:CAP])
    return ReportBlock(**head, lead=f"이 일정의 조건·가정을 받친 근거 {len(rows)}건", tables=[t])
