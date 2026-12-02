"""⑧ 위험 등급 — 주의할 일정 위젯과 같은 코드(attention.service.item_of)의 등급과 수. 새 계산 없음.
늦은 수는 마일스톤까지 센다(위젯 값) — 요약 · KPI 의 「계획보다 늦은 작업」(작업만)과 같은 낱말을 쓰지 않는다(R-42 ③)."""

from app.programs.attention import service as attention_service
from app.programs.reports.bindings.context import Ctx
from app.programs.reports.schemas import ReportBlock, TemplateSection

GRADE = {"danger": "위험 ▲", "warning": "주의 ◐", "ok": "양호 ●"}
REASON = {"danger": " — 여유가 음수인 작업 또는 조건 위반이 있습니다", "warning": " — 계획보다 늦은 작업·마일스톤 또는 열린 지연이 있습니다", "ok": ""}
NO_FINISH = " — 일정을 계산할 수 없습니다"
NONE = "—"


def build(sec: TemplateSection, ctx: Ctx) -> ReportBlock:
    item = attention_service.item_of(ctx.session, ctx.schedule_id)
    lead = f"등급: {GRADE[item.level]}" + (REASON[item.level] if item.finish is not None else NO_FINISH)
    counts = [("여유가 음수인 작업", item.negative_float_count), ("조건 위반", item.violations),
              ("계획보다 늦은 작업·마일스톤", item.late_count), ("열린 지연", item.open_delays), ("관리 포인트", item.points_count)]
    metrics = [{"label": label, "value": NONE if n is None else str(n), "sub": ""} for label, n in counts]
    return ReportBlock(id=sec.id, heading=sec.heading, block_kind=sec.block_kind, data_binding=sec.data_binding,
                       lead=lead, metrics=metrics)
