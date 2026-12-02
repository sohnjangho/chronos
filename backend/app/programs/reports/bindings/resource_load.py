"""⑨ 자원 부하 — 그림 창(POST /api/schedules/{id}/visuals, kind resource_load)이 그림의 바탕으로 쓰는 같은 표
(store.visuals.build → 자원 맞춤 core.resources.level 의 peaks · overloads)의 열 · 줄 그대로. 새 계산 없음 — 줄을 한도 넘은
날 많은 순(같으면 화면 표의 차례)으로 다시 놓고 최고 사용일만 날짜 표기로 바꾼다. 보고 기간은 쓰지 않는다(전 기간 집계는 그 표 안에서
일정의 자원 사용 날짜만 훑는다 — 이 만들개는 날짜를 훑지 않는다).
"""

from app.agent import context
from app.programs.reports import bindings
from app.programs.reports.bindings.context import Ctx
from app.programs.reports.schemas import ReportBlock, TemplateSection
from app.store import visuals
from app.store.visuals import TableError

CAP = 15
NONE_OVER = "한도를 넘는 자원이 없습니다"
SCOPE = "(일정 전체 기준)"  # 집계 범위 — 보고 기간이 아니다
WHEN, OVER = 3, 4  # 표의 「최고 사용일」 · 「한도 넘은 날(일)」 칸


def build(sec: TemplateSection, ctx: Ctx) -> ReportBlock:
    head = {"id": sec.id, "heading": sec.heading, "block_kind": sec.block_kind, "data_binding": sec.data_binding}
    try:
        vt = ctx.once("resource_load", lambda: visuals.build(ctx.session, "resource_load", ctx.schedule_id,
                                                              today=context.today()))
    except TableError as e:  # 쓰는 자원이 없다 — 「자료를 읽지 못했습니다」가 아니다
        return ReportBlock(**head, text=e.message)
    ordered = sorted(vt.rows, key=lambda r: -r[OVER])  # 안정 정렬 — 같으면 받은 차례
    rows = [[ctx.day(c) if i == WHEN else str(c) for i, c in enumerate(r)] for r in ordered]
    over = sum(r[OVER] > 0 for r in vt.rows)
    lead = (f"한도를 넘는 자원 {over}개" if over else NONE_OVER) + SCOPE
    return ReportBlock(**head, lead=lead, tables=[bindings.table(list(vt.columns), rows, cap=CAP)])
