"""⑭ 기간 안의 실적 — 보고 기간 [시작, cut] 안(두 끝 모두 포함)에 실제로 착수 · 완료한 작업과, 기간 안에서 진도가 바뀐 작업
(기간 시작 때의 버전 → 기간 끝(cut) 때의 버전, R-31). 작업만 싣는다(마일스톤은 ①). 날짜는 공정률 창과 같은 읽기
(progress_service.bars_of(ctx.view()))에서, 차이는 공정률 창과 같은 달력 · 꼬리표의 근무일 셈(완료 = forecast_delta,
착수 = 같은 workdays_between)에서, 진도 변화는 store.diff.schedule_changes 의 progress 줄에서 — 새 계산 없음, 글로 바꾸기만.
"""

from app.programs.progress import service as progress_service
from app.programs.reports import bindings, columns
from app.programs.reports import period as periods
from app.programs.reports.bindings.context import Ctx
from app.programs.reports.fmt import signed_number
from app.programs.reports.schemas import ReportBlock, TemplateSection
from app.store import diff as diff_store
from app.store import schedules as schedule_store

CAP = 20  # 넘으면 뒤(진행 → 착수)부터 뺀다 — 줄이 그 차례로 서 있다
EMPTY = "이 기간에 착수·완료한 작업이 없습니다"
NO_START = " · 기간 시작 때의 버전이 없어 진도 변화는 싣지 않았습니다"
COLUMNS = ["구분", "작업", "실적 날짜", "Plan 날짜", "차이(근무일)", "진도(기간 시작 → 기간 끝)"]
KINDS = ("완료", "착수·완료", "착수", "진행")  # 표의 차례
NONE = "—"


def signed(n: int | None) -> str:
    """근무일 차이 — 공정률 창 마일스톤 표의 「차이」(signed(delta, 0)) 그대로: +2 · 0 · −5 · —(없음)."""
    return NONE if n is None else signed_number(n)


def _dated(ctx: Ctx, p: periods.Period, names: dict[str, str], tasks: list) -> list[tuple[int, object, str, list]]:
    """(차례, 날짜, id, 줄) — 실제 완료 또는 착수가 [start, cut] 안인 작업."""
    cal = ctx.calendar()
    inside = lambda d: d is not None and p.start <= d <= p.cut  # 두 끝(시작 · cut)을 모두 넣는다
    out = []
    for b in tasks:
        if inside(b.actual_finish):
            kind, day, plan = ("착수·완료" if inside(b.actual_start) else "완료"), b.actual_finish, b.plan_finish
            delta = progress_service.forecast_delta(cal, b, b.plan_finish)  # 끝난 작업의 finish = 실제 완료일
        elif inside(b.actual_start):
            kind, day, plan = "착수", b.actual_start, b.plan_start
            delta = None if plan is None else cal.workdays_between(plan, b.actual_start, b.tags)
        else:
            continue
        out.append((KINDS.index(kind), day, b.id, [kind, names[b.id], ctx.day(day), ctx.day(plan), signed(delta), NONE]))
    return sorted(out, key=lambda x: (x[0], x[1]))  # 안정 정렬 — 같은 날은 일정 차례


def _moved(ctx: Ctx, first: int, last: int, names: dict[str, str], keep: set[str]) -> tuple[list[list[str]], str]:
    """시작 버전 → 끝 버전의 progress 줄(keep 에 있는 작업만)과 lead 의 기준 글 「 · 진도 v2(…) → v3(…)」.
    끝 버전이 지금 버전이면 그 줄은 view 를 읽을 때 세션에 이미 있어 DB 를 다시 읽지 않는다."""
    old = schedule_store.load(ctx.session, ctx.schedule_id, first)[0]
    new = schedule_store.load(ctx.session, ctx.schedule_id, last)[0]
    rows = [["진행", names[c["id"]], NONE, NONE, NONE, f"{c['from'] * 100:.0f} → {c['to'] * 100:.0f}%"]
            for c in diff_store.schedule_changes(old, new) if c["field"] == "progress" and c["id"] in keep]
    return rows, f" · 진도 v{first}({ctx.day(old.data_date)}) → v{last}({ctx.day(new.data_date)})"


def build(sec: TemplateSection, ctx: Ctx) -> ReportBlock:
    head = {"id": sec.id, "heading": sec.heading, "block_kind": sec.block_kind, "data_binding": sec.data_binding}
    p = ctx.period or periods.resolve(ctx.progress().data_date, ctx.cadence, None, None)  # 생성기를 바로 부르는 길
    if p.cut < p.start:  # 기간 전체가 기준일 뒤 — 실적이 아직 없다(R-28)
        return ReportBlock(**head, text=EMPTY)
    view = ctx.view()
    names = {a["id"]: a["name"] for a in view["activities"]}
    tasks = [b for b in progress_service.bars_of(view) if b.kind == "task"]
    dated = _dated(ctx, p, names, tasks)
    first = periods.start_version(ctx.session, ctx.schedule_id, p.start)
    last = None if first is None else periods.end_version(ctx.session, ctx.schedule_id, p.cut)  # first 가 있으면 늘 있다
    listed = {i for _, _, i, _ in dated}
    # 진행 후보: 착수 · 완료 줄에 없고, 기간 앞에 이미 끝나지도 cut 뒤에 착수하지도 않은 작업(같은 실적 날짜로, R-31)
    keep = {b.id for b in tasks if b.id not in listed and not (b.actual_finish and b.actual_finish < p.start)
            and not (b.actual_start and b.actual_start > p.cut)}
    moved, basis = ([], NO_START) if first is None or last is None else _moved(ctx, first, last, names, keep)
    rows = [r for *_, r in dated] + moved
    if not rows:
        return ReportBlock(**head, text=EMPTY)
    started = sum(r[0] in ("착수·완료", "착수") for r in rows)
    finished = sum(r[0] in ("완료", "착수·완료") for r in rows)
    # 시작 버전이 없으면 진도 변화를 싣지 않았다고만 말한다 — 「진도 변화 0개」와 함께 쓰지 않는다(전체 검토 M-4)
    changed = "" if basis == NO_START else f" · 진도 변화 {len(moved)}개"
    lead = f"{periods.text(p, ctx.style.date_format)} 착수 {started}개 · 완료 {finished}개{changed}{basis}"
    cols, picks = columns.fit_columns("period_actuals", sec.table_columns, COLUMNS)  # 양식의 열 이름을 따라 한다(설계 4.2)
    return ReportBlock(**head, lead=lead, tables=[bindings.table(cols, [columns.pick(r, picks) for r in rows], cap=CAP)])
