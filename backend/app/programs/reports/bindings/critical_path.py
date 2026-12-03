"""③ 주공정 — 일정·간트·CPM 창이 읽는 같은 view(progress_service.read_schedule, ctx.view())의 크리티컬 작업 가운데
아직 끝나지 않은 것(actual_finish 없음)을 시작(es) 순으로. 마일스톤은 싣지 않는다(①). 새 계산 없음 — calc.cpm 도구를 거치지 않고
고르고 자르고 글로 바꾸기만. 값(es · ef · od · tf)은 일정 창 표(shared/schedule/columns.tsx)처럼 그대로 글로.
"""

from app.programs.reports import bindings, fmt
from app.programs.reports.bindings.context import Ctx
from app.programs.reports.schemas import ReportBlock, TemplateSection

CAP = 20
EMPTY = "남은 크리티컬 작업이 없습니다"
COLUMNS = ["작업", "시작", "종료", "기간(일)", "여유(일)"]


def build(sec: TemplateSection, ctx: Ctx) -> ReportBlock:
    head = {"id": sec.id, "heading": sec.heading, "block_kind": sec.block_kind, "data_binding": sec.data_binding}
    view = ctx.view()
    left = sorted((a for a in view["activities"] if a["kind"] == "task" and a["critical"] and not a["actual_finish"]),
                  key=lambda a: a["es"])  # 안정 정렬 — 같은 날은 일정 차례
    if not left:
        return ReportBlock(**head, text=EMPTY)
    rows = [[a["name"], ctx.day(a["es"]), ctx.day(a["ef"]), fmt.plain_number(a["od"]), fmt.plain_number(a["tf"])] for a in left]
    table = bindings.table(list(COLUMNS), rows, cap=CAP)
    lead = f"남은 크리티컬 작업 {len(table.rows) + table.more}개 · 여유가 음수인 작업 {view['summary']['negative_float_count']}개"
    if table.more:  # 상한에서 잘랐으면 무엇을 남겼는지 말한다
        lead += f" — 표는 시작이 빠른 순 {len(table.rows)}개"
    return ReportBlock(**head, lead=lead, tables=[table])
