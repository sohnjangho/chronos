"""⑤ 조건 점검 — 조건 창과 같은 읽기(ctx.conditions() = conditions.service.get_conditions)의 수와 줄. 새 계산 없음.

줄은 겹(base → domain → mine → input) 차례로 위반 줄 먼저, 그다음 자동 점검 안 됨 줄. 낱말은 창의 상태 글(labels.ts
STATE_LABEL), 「조건」 칸은 창의 이름표(labels.ts condLabel 과 같은 규칙 — cond_label, 분야의 기한 낱말을 넘긴다)에
작업을 가리키는 조건만 작업 이름을 덧붙인 것(report_label, R-42 ⑦).
「내용」은 창의 점검 글(message) — 단 위반한 날짜 조건(finish_by · milestone_by · start_on)을 양식의 ① 표가 실제로 실은 줄이
보이면(같은 종류 · 같은 기한 날, 마일스톤 기한 · 시작 지정일은 같은 액티비티) 「— ({① 절 제목} 표 참조)」(rulings R-36). ① 절이
없는 양식은 마일스톤을 읽지 않는다.
lead 의 세 수는 창의 summary, 기본·분야 규칙(base + domain — 분야 묶음이 넣음) · 건 조건(mine + input)의 수는 겹으로 가른 것
(꺼진 조건은 summary 처럼 세지 않는다, rulings R-25).
"""

from collections.abc import Sequence
from datetime import date

from app.programs.conditions.schemas import ConditionOut, ResourceOut
from app.programs.reports import bindings, schemas
from app.programs.reports.bindings import promise_table
from app.programs.reports.bindings.context import Ctx
from app.programs.reports.schemas import ReportBlock, TemplateSection

CAP = 12
EMPTY = "이 일정에는 조건이 없습니다"
COLUMNS = ["구분", "조건", "내용"]
STATES = (("violated", "위반"), ("uncheckable", "자동 점검 안 됨"))  # 위반 먼저
COUNTED = ("passed", "violated", "uncheckable")  # summary 가 세는 상태(꺼짐 off 는 세지 않는다)
DATED = ("finish_by", "milestone_by", "start_on")  # 날짜 조건 — ① 표에 실린 기한이면 내용은 ① 표 참조
REF = "— ({} 표 참조)"
NAMED = ("milestone_by", "start_on")  # 작업을 가리키는 조건 — 보고서에서는 id 뒤에 작업 이름(R-42 ⑦)


def _s(v: object) -> str:
    return "" if v is None else str(v)


def _dot(v: object) -> str:
    return _s(v).replace("-", ".")


def _holidays(v: object) -> str:
    if v == "KR":
        return " · 한국 공휴일 쉼"
    return f" · 공휴일 {len(v)}일" if isinstance(v, list) and v else ""


def cond_label(c: ConditionOut, resources: Sequence[ResourceOut], deadline_label: str = "완료 기한") -> str:
    """조건 창의 이름표(frontend programs/conditions/labels.ts condLabel)와 같은 규칙 — 시험이 같은 고정 자료로 묶는다.
    기본 규칙과 값이 없는 종류는 조건 글(없으면 id), 자원은 자원 이름만. deadline_label 은 분야의 기한 낱말(finish_by 의 이름)."""
    p = c.params
    if c.layer == "base":
        return c.text or c.id
    if c.kind == "resource_cap":
        rid = p.get("resource_id")
        r = next((x for x in resources if x.id == rid), None)
        return r.name if r else str(rid if rid is not None else c.id)
    if c.kind == "finish_by":
        return f"{deadline_label} {_dot(p.get('date'))}"
    if c.kind == "start_after":
        return f"시작 가능일 {_dot(p.get('date'))}"
    if c.kind == "milestone_by":
        return f"{_s(p.get('activity_id'))} 마일스톤 기한 {_dot(p.get('date'))}"
    if c.kind == "start_on":
        return f"{_s(p.get('activity_id'))} 시작 지정일 {_dot(p.get('date'))}"
    if c.kind == "min_gap":
        unit = "달력일" if p.get("unit") == "calendar_days" else "근무일"
        return f"'{_s(p.get('after_tag'))}' 뒤 {unit} {p.get('days')}일 비우기"
    if c.kind == "max_duration":
        return f"액티비티 기간 {p.get('days')}일 이하"
    if c.kind == "calendar":
        return f"주 {p.get('days_per_week')}일 근무{_holidays(p.get('holidays'))}"
    return c.text or c.id


def report_label(c: ConditionOut, resources: Sequence[ResourceOut], deadline_label: str, names: dict[str, str]) -> str:
    """보고서의 「조건」 칸 — 창의 이름표(cond_label)에 작업을 가리키는 조건(마일스톤 기한 · 시작 지정일)만 id 뒤에 작업 이름을
    덧붙인다(「M2 골조 완료 · 마일스톤 기한 2027.03.22」, R-42 ⑦ — 고객은 「M2」를 찾을 수 없다). 창과 다른 것은 이것뿐이다.
    names = 작업 id → 이름(ctx.view() 의 작업 목록). 이름을 못 찾으면 창의 이름표 그대로."""
    label = cond_label(c, resources, deadline_label)
    aid = _s(c.params.get("activity_id"))
    name = names.get(aid) if c.layer != "base" and c.kind in NAMED else None
    if not name or not label.startswith(f"{aid} "):
        return label
    return f"{aid} {name} · {label[len(aid) + 1:]}"


def activity_names(ctx: Ctx) -> dict[str, str]:
    """작업 id → 이름(ctx.view() — 생성기 · 다른 만들개와 같은 한 번 읽기). 읽지 못하면 빈 사전(이름 없이 창의 이름표)."""
    try:
        return {str(a.get("id")): str(a.get("name")) for a in ctx.view()["activities"] if a.get("name")}
    except Exception:  # noqa: BLE001 — 이름 덧붙임 때문에 블록을 실패시키지 않는다(prose_facts.gather 와 같은 처리)
        ctx.session.rollback()
        return {}


def _cell(text: str) -> str:
    """칸 한도(schemas.MAX_CELL_CHARS)에서 자른다(R-17) — 긴 조건 글 하나가 블록 전체를 실패 줄로 만들지 않게."""
    limit = schemas.MAX_CELL_CHARS
    return text if len(text) <= limit else text[: limit - 1] + "…"


def _key(kind: str, activity_id: object, day: object) -> tuple:
    """짝짓는 열쇠: 종류 · 기한 날 · (마일스톤 기한 · 시작 지정일이면) 액티비티. 준공 기한은 액티비티를 보지 않는다."""
    return kind, None if kind == "finish_by" else activity_id, day


def _shown_deadlines(ctx: Ctx) -> set[tuple]:
    """양식의 ① 표에 실린 줄의 기한 열쇠. ① 절이 없거나 ① 이 읽지 못하면(그 블록은 실패 한 줄) 빈 집합."""
    try:
        rows, _ = promise_table.shown(ctx.milestones())
    except Exception:  # noqa: BLE001 — ① 블록이 그 까닭을 보인다. ⑤ 는 점검 글 그대로
        return set()
    return {_key(r.kind, r.id, r.deadline) for r in rows if r.deadline is not None}


def _dated_key(c: ConditionOut) -> tuple | None:
    try:
        return _key(c.kind, c.params.get("activity_id"), date.fromisoformat(str(c.params.get("date"))))
    except ValueError:
        return None


def build(sec: TemplateSection, ctx: Ctx) -> ReportBlock:
    out = ctx.conditions()
    s = out.summary
    head = {"id": sec.id, "heading": sec.heading, "block_kind": sec.block_kind, "data_binding": sec.data_binding}
    if s.passed + s.violated + s.uncheckable == 0:
        return ReportBlock(**head, text=EMPTY)
    layers = (out.layers.base, out.layers.domain, out.layers.mine, out.layers.input)
    rules = sum(c.state in COUNTED for layer in layers[:2] for c in layer)
    mine = sum(c.state in COUNTED for layer in layers[2:] for c in layer)
    counts = f"통과 {s.passed} · 위반 {s.violated} · 자동 점검 안 됨 {s.uncheckable}"
    if mine == 0:
        lead = f"이 일정에 따로 건 조건은 없습니다 — 기본·분야 규칙 {rules}개: {counts}"
    else:
        lead = f"기본·분야 규칙 {rules}개 · 건 조건 {mine}개 — {counts}"
    listed = [(word, c) for state, word in STATES for layer in layers for c in layer if c.state == state]
    dated = [c for _, c in listed if c.state == "violated" and c.kind in DATED]
    shown = _shown_deadlines(ctx) if ctx.promise_heading is not None and dated else set()
    refer = {c.id for c in dated if _dated_key(c) in shown}
    names = activity_names(ctx) if any(c.kind in NAMED for _, c in listed) else {}
    rows = [[word, _cell(report_label(c, out.resources, out.deadline_label, names)),
             _cell(REF.format(ctx.promise_heading) if c.id in refer else c.message or "")] for word, c in listed]
    tables = [bindings.table(COLUMNS, rows, cap=CAP)] if rows else []
    return ReportBlock(**head, lead=lead, tables=tables)
