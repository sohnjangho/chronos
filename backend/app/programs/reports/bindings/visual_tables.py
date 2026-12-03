"""⑩ 요약 표 — 그림 창(POST /api/schedules/{id}/visuals)이 그림의 바탕으로 쓰는 같은 두 표(store.visuals.build 의
delay_impact · scenario_compare)의 제목 · 열 · 줄 그대로, 그림 없이. 새 계산 없음 — 표마다 따로 읽고(ctx.once) 따로 잡는다:
그 표가 TableError(자료 없음)면 그 자리에 표 이름과 서버의 글 한 줄. 깨진 일정(ScheduleError)은 잡지 않는다 — 틀(bindings.build)이
이 블록만 「자료를 읽지 못했습니다 — …」 한 줄로 바꾼다. 안 비교의 준공 칸만 날짜 표기. 읽기만 한다(쓰지 않는다).
"""

from app.agent import context
from app.programs.reports import bindings, fmt
from app.programs.reports.bindings.context import Ctx
from app.programs.reports.schemas import ReportBlock, ReportTable, TemplateSection
from app.store import visuals
from app.store.visuals import TableError

CAP_DELAYS = 12
CAP_PLANS = 6
NAMES = {"delay_impact": "지연 영향", "scenario_compare": "안 비교"}  # TableError 일 때 표의 이름(VisualTable.title 과 같은 글)
FINISH = 1  # 안 비교의 「완료일」 칸


def _cell(c) -> str:
    """칸은 글 — 수는 보고서의 수 글(fmt.plain_number — 음수는 U+2212, R-33), 그 밖은 글 그대로."""
    return fmt.plain_number(c) if isinstance(c, (int, float)) and not isinstance(c, bool) else str(c)


def _table(kind: str, cap: int, ctx: Ctx) -> ReportTable:
    try:
        vt = ctx.once(f"visual:{kind}", lambda: visuals.build(ctx.session, kind, ctx.schedule_id, today=context.today()))
    except TableError as e:  # 자료 없음 — 「자료를 읽지 못했습니다」가 아니라 그 표 자리의 한 줄
        return ReportTable(caption=NAMES[kind], note=e.message)
    rows = [[ctx.day(c) if kind == "scenario_compare" and i == FINISH else _cell(c) for i, c in enumerate(r)]
            for r in vt.rows]
    return bindings.table(list(vt.columns), rows, cap=cap, caption=vt.title)


def build(sec: TemplateSection, ctx: Ctx) -> ReportBlock:
    head = {"id": sec.id, "heading": sec.heading, "block_kind": sec.block_kind, "data_binding": sec.data_binding}
    return ReportBlock(**head, tables=[_table("delay_impact", CAP_DELAYS, ctx), _table("scenario_compare", CAP_PLANS, ctx)])
