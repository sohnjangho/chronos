"""일정 고침 목록(op)의 입력 모양과 그것을 일정 사본에 넣는 방법. 도구(out.submit_change·scenario.create)가 같이 쓴다.

op 는 차례대로 넣는다. 계산 확인은 하지 않는다(부르는 쪽이 run 으로 본다). 잘못된 op 는 OpError(한국어 message) —
도구는 ToolError 로, API 는 422 invalid_change 로 바꾼다.
"""

from collections.abc import Collection
from dataclasses import replace
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field

from app.agent.generation_build import MAX_LAG, MAX_OD
from app.core.model import Activity, Relation, Schedule
from app.harness.conditions import PARAM_KEYS, Condition, ConditionFormatError

Od = Annotated[int, Field(ge=0, le=MAX_OD, strict=True)]


class OpError(ValueError):
    """넣을 수 없는 op 나 조건. message 는 화면·모델에 그대로 보일 한국어."""

    def __init__(self, message: str) -> None:
        super().__init__(message)
        self.message = message


class Strict(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)


class PredIn(Strict):
    pred: str = Field(min_length=1, description="선행 액티비티 id")
    type: Literal["FS", "SS", "FF", "SF"] = "FS"
    lag: int = Field(default=0, ge=-MAX_LAG, le=MAX_LAG, strict=True)


class UpdateOp(Strict):
    """보낸 칸만 바꾼다. preds 를 보내면 이 액티비티의 선행 관계를 모두 그것으로 바꾼다."""

    op: Literal["update_activity"]
    id: str
    od: Od | None = Field(default=None, description="기간(근무일)")
    name: str | None = Field(default=None, min_length=1, max_length=200)
    preds: list[PredIn] | None = None


class NewActivity(Strict):
    id: str = Field(min_length=1, max_length=50)
    name: str = Field(min_length=1, max_length=200)
    od: Od
    preds: list[PredIn]
    wbs: str | None = Field(default=None, description="없으면 첫 선행의 WBS")
    resources: list[str] = Field(default_factory=list)
    tags: list[str] = Field(default_factory=list)


class AddOp(Strict):
    op: Literal["add_activity"]
    activity: NewActivity


class DeleteOp(Strict):
    """액티비티와 그것을 가리키는 관계를 지운다."""

    op: Literal["delete_activity"]
    id: str


Op = Annotated[UpdateOp | AddOp | DeleteOp, Field(discriminator="op")]


def _index(acts: list[Activity], aid: str) -> int:
    for n, a in enumerate(acts):
        if a.id == aid:
            return n
    raise OpError(f"없는 액티비티입니다: {aid}")


def _relations(aid: str, preds: list[PredIn]) -> list[Relation]:
    return [Relation(p.pred, aid, p.type, p.lag) for p in preds]


def _new_activity(schedule: Schedule, acts: list[Activity], new: NewActivity) -> Activity:
    wbs_of = {a.id: a.wbs for a in acts}
    first = next((wbs_of[p.pred] for p in new.preds if p.pred in wbs_of), None)
    wbs = new.wbs or first or (schedule.wbs[0].code if schedule.wbs else "")
    if new.wbs is not None and new.wbs not in {w.code for w in schedule.wbs}:
        raise OpError(f"없는 WBS 코드입니다: {new.wbs}")
    missing = [r for r in new.resources if r not in {x.id for x in schedule.resources}]
    if missing:
        raise OpError(f"없는 자원입니다: {', '.join(missing)}")
    return Activity(new.id, new.name, "task", wbs, new.od, resources=tuple(new.resources), tags=tuple(new.tags))


def apply_ops(schedule: Schedule, ops: list[UpdateOp | AddOp | DeleteOp]) -> Schedule:
    """고침을 차례대로 일정 사본에 넣는다. 계산 확인은 하지 않는다."""
    acts, rels = list(schedule.activities), list(schedule.relations)
    for op in ops:
        if isinstance(op, AddOp):
            acts.append(_new_activity(schedule, acts, op.activity))
            rels += _relations(op.activity.id, op.activity.preds)
            continue
        n = _index(acts, op.id)
        if isinstance(op, DeleteOp):
            del acts[n]
            rels = [r for r in rels if op.id not in (r.pred, r.succ)]
            continue
        a = acts[n]
        acts[n] = replace(a, od=a.od if op.od is None else op.od, name=op.name or a.name)
        if op.preds is not None:
            rels = [r for r in rels if r.succ != op.id] + _relations(op.id, op.preds)
    ids = {a.id for a in acts}
    missing = sorted({r.pred for r in rels if r.pred not in ids})  # 없는 id·지운 액티비티를 선행으로 가리킴
    if missing:
        raise OpError(f"없는 액티비티를 가리킵니다: {', '.join(missing)}")
    return replace(schedule, activities=tuple(acts), relations=tuple(rels))


# 일정 전체 날짜 조건에 activity_id 를 붙였을 때 고칠 길
_WHOLE = {
    "finish_by": "finish_by 는 일정 전체의 준공 기한이라 activity_id 를 받지 않습니다 — 특정 작업·마일스톤의 기한은 "
                 "milestone_by {activity_id, date} 로 보내세요",
    "start_after": "start_after 는 일정 전체의 시작 하한이라 activity_id 를 받지 않습니다 — 특정 작업의 시작일은 "
                   "start_on {activity_id, date} 로 보내세요",
}


def _params_problem(c: Condition, ids: Collection[str]) -> str | None:
    """새로 받는 입력 조건의 params: 종류마다 정의된 칸만(정의가 없는 종류는 보지 않는다), milestone_by·start_on 의
    activity_id 는 일정의 작업. 저장된 조건을 읽을 때는 보지 않는다(validate_params 는 모르는 칸을 상관하지 않는다)."""
    known = PARAM_KEYS.get(c.kind, ())
    extra = sorted(set(c.params) - set(known)) if c.kind in PARAM_KEYS else []
    if "activity_id" in extra and c.kind in _WHOLE:
        return _WHOLE[c.kind]
    if extra:
        return f"{c.kind} 는 {'·'.join(known)} 칸만 받습니다(모르는 칸: {', '.join(extra)})"
    if c.kind in ("milestone_by", "start_on") and c.params["activity_id"] not in ids:
        return f"일정에 없는 작업입니다(activity_id {c.params['activity_id']})"
    return None


def with_inputs(stored: list[dict], given: list[dict], ids: Collection[str]) -> list[dict]:
    """저장된 조건에서 입력 겹(layer input)만 given 으로 바꾼다(다른 겹은 그 자리 그대로, 새 입력은 끝에). ids 는 고친 뒤
    일정의 작업 id — 새로 왔거나 내용(종류·params)이 바뀐 조건의 칸·대상을 본다(_params_problem). 저장된 것과 같은 조건은
    보지 않는다(옛 일정에 모르는 칸이 붙은 조건이 있어도 그대로 두면 다른 조건을 바꿀 수 있게)."""
    kept = {d.get("id"): (d.get("kind"), d.get("params")) for d in stored
            if isinstance(d, dict) and d.get("layer") == "input"}
    fresh = []
    for d in given:
        try:
            c = Condition.from_dict(d)
        except ConditionFormatError as e:
            raise OpError(f"조건을 읽을 수 없습니다: {e.condition_id}: {e.message}") from None
        if c.layer != "input":
            raise OpError(f"입력 조건(layer input)만 바꿀 수 있습니다: {c.id}")
        if kept.get(c.id) != (c.kind, c.params) and (problem := _params_problem(c, ids)):
            raise OpError(f"조건을 받을 수 없습니다: {c.id}: {problem}")
        fresh.append(c.to_dict())
    return [d for d in stored if not (isinstance(d, dict) and d.get("layer") == "input")] + fresh
