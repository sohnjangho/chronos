"""milestones.read — 지금 일정의 마일스톤(약속한 날) 현황. 읽기 API 와 같은 서버 한 함수의 결과를 줄여 담을 뿐 다시 셈하지 않는다."""

from datetime import date

from pydantic import BaseModel, ConfigDict, Field

from app.errors import ApiError
from app.programs.milestones import service
from app.tools.context import ToolContext, ToolError, explained_schedule_errors
from app.tools.registry import tool

ROWS_LIMIT = 40
NOTE = "까닭은 이 결과의 사실(지연 기록 · 기준 계획 대비 일수)만 말한다. 원인을 짐작하지 않는다."
_ROW_KEYS = ("id", "name", "kind_label", "promise", "forecast", "delta", "days_left", "status_text", "critical",
             "violated", "reason")


class MilestonesIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    schedule_id: int | None = Field(default=None, description="조회할 일정 id(없으면 지금 일정)")


class MilestonesReadOut(BaseModel):
    schedule_id: int
    version: int
    data_date: date
    headline: str
    detail: str | None
    summary: dict
    total: int
    rows: list[dict]
    why: list[dict]
    note: str


@tool(
    "milestones.read",
    "지금 일정의 마일스톤(약속한 날) 현황 — 약속 몇 개 가운데 몇 개를 지킬 전망인지, 늦을 전망·빠듯한 것과 그 까닭(지연 기록·기준 계획 대비)을 읽는다.",
    program="milestones",
)
def read_milestones(args: MilestonesIn, ctx: ToolContext) -> MilestonesReadOut:
    sid = args.schedule_id if args.schedule_id is not None else ctx.require_schedule_id()
    try:
        with explained_schedule_errors():
            out = service.read(ctx.session, sid)
    except ApiError as e:
        raise ToolError(e.message) from None

    rows = [r.model_dump(mode="json") for r in out.rows]
    why = []
    for r in rows:
        if r["status"] not in ("late", "tight"):
            continue
        w = r["why"]
        why.append({
            "id": r["id"], "name": r["name"], "plan_note": w["plan_note"],
            "chain": [{k: c[k] for k in ("name", "start", "finish", "done")} for c in w["chain"]],
            "delays": w["delays"], "open_count": w["open_count"], "open_names": w["open_names"],
        })
    summary = out.summary.model_dump(mode="json")
    return MilestonesReadOut(
        schedule_id=out.schedule_id,
        version=out.version,
        data_date=out.data_date,
        headline=summary.pop("headline"),
        detail=summary.pop("detail"),
        summary=summary,
        total=len(rows),
        rows=[{k: r[k] for k in _ROW_KEYS} for r in rows[:ROWS_LIMIT]],
        why=why,
        note=NOTE,
    )
