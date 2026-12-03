"""② 계획 이행률과 편차 — 진행 화면과 같은 값(ctx.progress().cpm · .finish)을 카드 넷으로. 새 계산 없음."""

from app.programs.reports.bindings.context import Ctx
from app.programs.reports.fmt import deadline_margin, signed_days
from app.programs.reports.schemas import ReportBlock, TemplateSection

EMPTY = "Plan 이 없어 이행률과 편차를 내지 않았습니다"
NONE = "—"


def _card(label: str, value: str, sub: str) -> dict:
    return {"label": label, "value": value, "sub": sub}


def build(sec: TemplateSection, ctx: Ctx) -> ReportBlock:
    prog = ctx.progress()
    cpm, finish = prog.cpm, prog.finish
    head = {"id": sec.id, "heading": sec.heading, "block_kind": sec.block_kind, "data_binding": sec.data_binding}
    if cpm.plan_compliance is None and cpm.critical_variance is None and cpm.finish_variance is None:
        return ReportBlock(**head, text=EMPTY)

    pc, cv, fv = cpm.plan_compliance, cpm.critical_variance, cpm.finish_variance
    cards = [
        _card("계획 이행률(누계)", f"{pc.pct}%", f"Plan 상 기준일 전에 끝났어야 할 {pc.due}개 중 {pc.done}개를 제때 끝냄")
        if pc else _card("계획 이행률(누계)", NONE, ""),
    ]
    if cv:
        names = {a["id"]: a["name"] for a in ctx.view()["activities"]}
        cards.append(_card("크리티컬 패스 편차(근무일)", signed_days(cv.days), f"가장 큰 작업: {names.get(cv.max_id, cv.max_id)}"))
    else:
        cards.append(_card("크리티컬 패스 편차(근무일)", NONE, ""))
    cards.append(_card("완료일 편차(근무일)", signed_days(fv.days), f"Plan {ctx.day(fv.plan)} → 지금 {ctx.day(fv.current)}")
                 if fv else _card("완료일 편차(근무일)", NONE, ""))
    if finish.deadline is not None:
        label = ctx.view()["display"]["deadline_label"]
        if finish.deadline_float is None:
            cards.append(_card(f"{label}까지 여유", NONE, ""))  # _finish 상 닿지 않는 갈래(방어)
        else:
            cards.append(_card(*deadline_margin(finish.deadline_float, label), f"{label} {ctx.day(finish.deadline)}"))
    return ReportBlock(**head, metrics=cards)
