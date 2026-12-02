"""milestones.read — 지금 일정의 마일스톤 추적. 읽기 API 와 같은 서버 한 함수의 결과를 줄여 담을 뿐 다시 셈하지 않는다.

결과 글(JSON)은 루프가 설정 tool_output_limit 자에서 자르므로 그 안에 들게 담는다(최종 검토 B-I1):
요약 → 지연 분석(focus_id 줄 먼저, 그다음 줄 차례 = 늦는 순으로 들어가는 만큼) → 줄(위험한 줄 먼저, 들어가는 만큼).
뺀 것은 note 에 밝힌다. 줄은 줄마다 한 줄 글(설계 7절), 지연 분석의 경로는 작업마다 한 줄 글 — 값은 읽기 결과 그대로 옮긴다.
summary 의 basis 는 한글 글로 바꿔 싣는다(모델이 칸 이름 promise 를 옛 말로 옮겨 답하지 않게 — 설계 3-10).
"""

import json
from datetime import date

from pydantic import BaseModel, ConfigDict, Field

from app.errors import ApiError
from app.programs.milestones import service
from app.store import settings as settings_store
from app.tools.context import ToolContext, ToolError, explained_schedule_errors
from app.tools.registry import tool

ROWS_LIMIT = 40
NOTE = "사유는 이 결과의 사실(반영된 지연 사건 · Plan 대비 일수)만 말한다. 원인을 짐작하지 않는다."
WHY_CUT = " 지연 분석 외 {}개는 공정률 창의 마일스톤 추적에서."
ROWS_CUT = " 외 {}줄은 공정률 창의 마일스톤 추적에서."
BASIS_TEXT = {"promise": "기한 마일스톤", "plan": "Plan(기한 없음)", "none": "마일스톤 없음"}


class MilestonesIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    schedule_id: int | None = Field(default=None, description="조회할 일정 id(없으면 지금 일정)")


class MilestonesReadOut(BaseModel):
    """note·why 를 rows 앞에 둔다 — 담는 차례와 같다."""

    schedule_id: int
    version: int
    data_date: date
    data_date_assumed: bool
    headline: str
    detail: str | None
    summary: dict
    total: int
    note: str
    why: list[dict]
    rows: list[str]


def _row_line(r: dict) -> str:
    """줄 하나 → 한 줄 글. 칸 값을 그대로 잇기만 한다(다시 세지 않는다).
    기한 없는 줄의 둘째 조각은 「기한 없음(Plan …)」, Plan 도 없으면 「Plan 없음」(판정 R-10)."""
    if r["deadline"] is not None:
        where = f"{r['kind_label']} {r['deadline']}"
    else:
        where = f"기한 없음(Plan {r['plan']})" if r["plan"] is not None else "Plan 없음"
    parts = [f"{r['id']} {r['name']}", where, f"실적·예측 {r['forecast']}"]
    parts += [f"기한 대비 {r['deadline_delta']:+d}근무일"] if r["deadline_delta"] is not None else []
    parts += [f"Plan 대비 {r['plan_delta']:+d}근무일"] if r["plan_delta"] is not None else []
    parts += [f"잔여 {r['days_left']}일"] if r["days_left"] is not None else []
    parts += [r["status_text"], *(["조건 위반"] if r["violated"] else []), *(["크리티컬"] if r["critical"] else [])]
    return " | ".join(parts + ([f"사유: {r['reason']}"] if r["reason"] else []))


def _chain_line(c: dict) -> str:
    return f"{c['name']} {c['start']}~{c['finish']}" + (" 완료" if c["done"] else "")


def _size(out: MilestonesReadOut) -> int:
    return len(json.dumps(out.model_dump(mode="json"), ensure_ascii=False))


def _fit(out: MilestonesReadOut, why: list[dict], rows: list[str], budget: int) -> MilestonesReadOut:
    """지연 분석을 앞에서부터 들어가는 만큼, 그다음 줄을 앞에서부터 들어가는 만큼 담는다. 뺀 수는 note 에."""

    def build(n_why: int, n_rows: int) -> MilestonesReadOut:
        note = NOTE + (WHY_CUT.format(len(why) - n_why) if n_why < len(why) else "")
        note += ROWS_CUT.format(out.total - n_rows) if n_rows < out.total else ""
        return out.model_copy(update={"why": why[:n_why], "rows": rows[:n_rows], "note": note})

    n_why = 0
    while n_why < len(why) and _size(build(n_why + 1, 0)) <= budget:
        n_why += 1
    n_rows = 0
    while n_rows < len(rows) and _size(build(n_why, n_rows + 1)) <= budget:
        n_rows += 1
    return build(n_why, n_rows)


@tool(
    "milestones.read",
    "지금 일정의 마일스톤 추적 — 기한 마일스톤 가운데 몇 개가 기한 내 전망인지, 지연 전망·여유 부족인 것과 그 사유(반영된 지연 사건·Plan 대비)를 읽는다.",
    program="progress",
)
def read_milestones(args: MilestonesIn, ctx: ToolContext) -> MilestonesReadOut:
    sid = args.schedule_id if args.schedule_id is not None else ctx.require_schedule_id()
    try:
        with explained_schedule_errors():
            out = service.read(ctx.session, sid)
    except ApiError as e:
        raise ToolError(e.message) from None

    rows = [r.model_dump(mode="json") for r in out.rows]
    focus = out.summary.focus_id
    why = []
    for r in sorted(rows, key=lambda r: r["id"] != focus):  # focus_id 줄 먼저, 그 밖은 줄 차례(안정 정렬)
        if r["status"] not in ("late", "tight"):
            continue
        w = r["why"]
        why.append({
            "id": r["id"], "name": r["name"], "plan_note": w["plan_note"],
            "chain": [_chain_line(c) for c in w["chain"]],
            "delays": w["delays"], "open_count": w["open_count"], "open_names": w["open_names"],
        })
    summary = out.summary.model_dump(mode="json")
    summary["basis"] = BASIS_TEXT[summary["basis"]]
    head = MilestonesReadOut(
        schedule_id=out.schedule_id,
        version=out.version,
        data_date=out.data_date,
        data_date_assumed=out.data_date_assumed,
        headline=summary.pop("headline"),
        detail=summary.pop("detail"),
        summary=summary,
        total=len(rows),
        note=NOTE,
        why=[],
        rows=[],
    )
    lines = [_row_line(r) for r in rows[:ROWS_LIMIT]]
    return _fit(head, why, lines, settings_store.get_agent_config(ctx.session)["tool_output_limit"])
