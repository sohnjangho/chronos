"""⑪ 지난 보고 이후 달라진 것 — 비교판 창과 같은 함수(scenarios.compare.compare)로 지난 보고서의 버전(첫 보고는 Plan)과
지금 일정을 견준다. 줄 · 수 · 날짜 · 차이는 그 함수가 돌려준 값 그대로(새 계산 없음), 글은 비교판 화면의 말.
"""

from app.errors import ApiError
from app.programs.reports import bindings
from app.programs.reports.bindings.context import Ctx
from app.programs.reports.fmt import MINUS
from app.programs.reports.schemas import ReportBlock, TemplateSection
from app.programs.scenarios import compare

CAP = 15
# 비교판 화면의 구분 글(frontend shared/compare/rows.ts CHANGE_LABEL — 시험이 그 파일과 견준다). same 줄은 싣지 않는다
CHANGE = {"pulled": "당겨짐", "pushed": "밀림", "added": "새로 생김", "removed": "빠짐", "duration": "기간만 바뀜"}
FIRST = "첫 보고 — Plan 과 견줍니다 · "
SINCE = "지난 보고({} · v{}) 이후 "  # 모든 상태 글이 견준 보고서를 이름으로 말한다(R-29)
SAME = "일정이 바뀌지 않았습니다"
WHAT = "작업·마일스톤"  # 비교판 줄에는 마일스톤도 든다 — 다른 블록의 「작업」(마일스톤 뺌)과 가른다(R-30)
OLD_BROKEN = "지난 보고 때의 일정(v{})을 계산할 수 없어 견주지 못했습니다"
NO_PLAN = "첫 보고 — 견줄 Plan 이 없습니다"


def delta_text(n: int | None) -> str:
    """근무일 차이 — 비교판 화면의 deltaText 그대로: −3일 · +2일 · 0 · —(없음)."""
    if n is None:
        return "—"
    if n == 0:
        return "0"
    return f"{MINUS}{-n}일" if n < 0 else f"+{n}일"


def _finish(cell: dict | None, ctx: Ctx) -> str:
    return ctx.day(cell["finish"]) if cell else "—"


def build(sec: TemplateSection, ctx: Ctx) -> ReportBlock:
    head = {"id": sec.id, "heading": sec.heading, "block_kind": sec.block_kind, "data_binding": sec.data_binding}
    prev = ctx.previous()
    since = SINCE.format(prev.period_label, prev.schedule_version) if prev else FIRST
    if prev is not None and prev.schedule_version == ctx.progress().version:  # 생성기가 이미 읽은 지금 버전
        return ReportBlock(**head, text=since + SAME)
    ref = f"v:{prev.schedule_version}" if prev else "plan"
    try:  # 같은 양식의 ⑪ 절이 여럿이어도 한 번(R-30) — 오류도 기억돼 절마다 같은 글
        cmp = ctx.once(f"compare:{ref}", lambda: compare.compare(ctx.session, ctx.schedule_id, ref, "current"))
    except ApiError as exc:  # 견줄 쪽을 계산할 수 없다(422) — 지금 일정은 생성기가 이미 계산했다
        if exc.status_code != 422:
            raise
        return ReportBlock(**head, text=OLD_BROKEN.format(prev.schedule_version) if prev else NO_PLAN)
    base, other = cmp["base"], cmp["other"]
    lead = (f"{since}{WHAT} {cmp['changed_count']}개가 달라졌습니다 — "
            f"완료일 {ctx.day(base['finish'])} → {ctx.day(other['finish'])}({delta_text(cmp['finish_delta'])})")
    changed = sorted((r for r in cmp["rows"] if r["change"] != "same"), key=lambda r: abs(r["finish_delta"] or 0), reverse=True)
    rows = [[r["name"], _finish(r["base"], ctx), _finish(r["other"], ctx), delta_text(r["finish_delta"]), CHANGE[r["change"]]]
            for r in changed]
    columns = [WHAT, "지난 보고 때 종료" if prev else "Plan 종료", "지금 종료", "차이(근무일)", "구분"]
    note = (f"크리티컬 {base['critical_count']} → {other['critical_count']}개 · "
            f"조건 위반 {base['violations']} → {other['violations']}개")
    return ReportBlock(**head, lead=lead, tables=[bindings.table(columns, rows, cap=CAP, note=note)])
