"""약속 정하기: 날짜 조건이 걸린 마일스톤만 「약속」이고, 나머지는 「기준 계획」(Plan 종료)과 견준다.

- 세는 조건: 켜져 있고(조립에서 진 조건은 꺼져 있다) 같은 id 가 뒤에 다시 있지 않고 형식이 맞는
  finish_by · milestone_by · start_on.
- finish_by 는 후행이 없는 종료 마일스톤(kind == "finish_ms")에만. milestone_by · start_on 은 대상이 마일스톤일 때만.
- 한 마일스톤에 둘 이상이면 가장 이른 날짜, 같은 날이면 finish_by → milestone_by → start_on 차례.
"""

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date
from typing import Literal

from app.core.progress import Bar
from app.harness.conditions import Condition, condition_problem, duplicated_later

PromiseKind = Literal["finish_by", "milestone_by", "start_on", "plan"]
KIND_LABEL = {"finish_by": "준공 기한", "milestone_by": "기한 조건", "start_on": "시작 못 박기", "plan": "기준 계획"}
_TIE_ORDER = ("finish_by", "milestone_by", "start_on")


@dataclass(frozen=True)
class Promise:
    kind: PromiseKind
    date: date | None  # plan 이고 Plan 이 없으면 None
    condition_id: str | None  # plan 이면 None


def _usable(conditions: Sequence[Condition]) -> list[Condition]:
    return [
        c
        for c, dup in zip(conditions, duplicated_later(conditions), strict=True)
        if c.kind in _TIE_ORDER and c.enabled and not dup and condition_problem(c) is None
    ]


def _targets(c: Condition, milestones: set[str], terminal: list[str]) -> list[str]:
    if c.kind == "finish_by":
        return terminal
    target = c.params["activity_id"]
    return [target] if target in milestones else []


def promises(bars: list[Bar], relations: list[dict], conditions: Sequence[Condition]) -> dict[str, Promise]:
    """마일스톤 id → 약속. bars = 일정의 모든 막대, relations = view["relations"], conditions = assemble_all 을 거친 목록."""
    ms = [b for b in bars if b.kind != "task"]
    ids = {b.id for b in ms}
    preds = {r["pred"] for r in relations}
    terminal = [b.id for b in ms if b.kind == "finish_ms" and b.id not in preds]
    found: dict[str, list[Promise]] = {}
    for c in _usable(conditions):
        for i in _targets(c, ids, terminal):
            found.setdefault(i, []).append(Promise(c.kind, date.fromisoformat(c.params["date"]), c.id))
    out = {}
    for b in ms:
        got = found.get(b.id)
        out[b.id] = (
            min(got, key=lambda p: (p.date, _TIE_ORDER.index(p.kind))) if got else Promise("plan", b.plan_finish, None)
        )
    return out
