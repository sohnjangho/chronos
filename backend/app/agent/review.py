"""초안 검토 계산: 저장 전 초안에서 작업을 빼고 시작·종료 날짜를 못 박는다. LLM·DB 를 쓰지 않는 순수 함수다.

- 빼기: 뺀 작업의 선행 P·후행 S 를 `P → S (FS, 0)` 로 잇는다(같은 짝이 이미 있으면 더하지 않는다).
  그 작업을 가리키던 start_on·milestone_by 조건(겹과 상관없이)도 뺀다.
- 못 박기: 시작 = start_on, 종료 = milestone_by(입력 겹). edits 의 못 박기 두 칸은 고친 뒤의 전체 상태다
  (날짜 = 못 박음, None = 풂, 없음 = 초안 그대로). 초안과 달라진 작업만 조건을 바꾼다.
- 작업의 제약 칸(constraint)은 건드리지 않는다. SNET 은 조립(harness.assemble)이 넣는다. 하나뿐인 예외: 받아들인 선후 관계
  제안 가운데 release 인 것의 후행 SNET(선행이 없어 가져오기가 건 「이 날 시작」)은 푼다 — 약속으로 건 SNET 은 그대로.
- 제안(Proposals): 가져온 초안에 붙는 선후 관계·빠진 작업 제안의 모양(agent.import_proposals 가 만든다). 간격(lag)은 코드가
  센 값이다. accept_relations 는 관계 제안을 일정에 넣은 결과를 준다(받아들인 것만 넘긴다).
- 제안 넣기(apply_review 의 proposals): 차례는 ① 선후 관계 — relations_off 에 없고 양 끝을 빼지 않은 것(기본은 모두 켜짐)
  ② 빠진 작업 — activities_on 의 것(기본은 모두 꺼짐)을 after → 작업 → before (FS 0) 로 잇는다(뺀 쪽은 잇지 않는다)
  ③ 빼기 ④ 못 박기. 빠진 작업이 선후 관계를 고리로 만들면 넣지 않고 ReviewError.
- 저장된 제안(review_json.proposals)은 read_proposals 로 읽는다 — 꼴이나 짝이 맞지 않으면 제안이 없는 것으로 본다.
"""

from collections import Counter
from collections.abc import Sequence
from dataclasses import dataclass, replace
from datetime import date
from typing import Literal

from pydantic import BaseModel, ConfigDict, ValidationError

from app.core.model import Activity, Relation, Schedule
from app.files.schedule_import import note_value
from app.harness.conditions import Condition, validate_params

REVIEW_SOURCE = "초안 검토"
_PIN_KINDS = ("start_on", "milestone_by")  # (시작, 종료)
ID_CHARS = 64  # 고침 목록의 id 글자 수 한도
_LIST_LABELS = {"removed": "뺀 작업", "start_pins": "시작 못 박기", "finish_pins": "종료 못 박기",
                "relations_off": "끈 선후 관계 제안", "activities_on": "켠 빠진 작업 제안"}


class Edits(BaseModel):
    model_config = ConfigDict(extra="forbid")

    removed: list[str] = []
    start_pins: dict[str, date | None] = {}
    finish_pins: dict[str, date | None] = {}
    relations_off: list[str] = []  # 끈 선후 관계 제안 id(기본은 모두 켜짐)
    activities_on: list[str] = []  # 켠 빠진 작업 제안 id(기본은 모두 꺼짐)


class RelationProposal(BaseModel):
    """선후 관계 제안: pred 뒤에 succ. lag(근무일)는 코드가 날짜에서 센 값이다."""

    id: str
    pred: str
    succ: str
    type: Literal["FS", "SS", "FF"]
    lag: int
    reason: str
    # 받아들이면 후행의 「이 날 시작」 고정(SNET)을 푼다. 에이전트가 약속으로 건 SNET 이면 False(풀지 않는다)
    release: bool = True


class ActivityProposal(BaseModel):
    """빠진 작업 제안: id 는 새 작업의 id 로 그대로 쓴다. after·before 는 초안의 작업 id(적어도 하나)."""

    id: str
    name: str
    wbs: str
    od: int
    after: str | None
    before: str | None
    reason: str


class Proposals(BaseModel):
    relations: list[RelationProposal] = []
    activities: list[ActivityProposal] = []
    discarded: int = 0  # 맞지 않아 버린 제안 수
    # 아래 둘은 초안에 저장하지 않는다 — 결과 알림에만 쓴다
    failed: bool = False  # LLM 답을 하나도 받지 못했다(물어본 묶음이 모두 실패)
    partial: bool = False  # 살펴보지 못한 묶음이 일부 있다(답을 받지 못했거나 멈춤으로 건너뜀)


class ReviewError(Exception):
    """검토 고침을 넣을 수 없다. message 는 사용자에게 그대로 보일 한국어 글."""

    def __init__(self, message: str) -> None:
        super().__init__(message)
        self.message = message


@dataclass(frozen=True)
class Applied:
    schedule: Schedule
    conditions: list[Condition]
    notes: list[str]


def draft_pins(conditions: Sequence[Condition]) -> tuple[dict[str, date], dict[str, date]]:
    """입력 겹의 켜진 start_on / milestone_by 를 {작업 id: 날짜} 로. (시작, 종료)."""
    start: dict[str, date] = {}
    finish: dict[str, date] = {}
    for c in conditions:
        if c.layer == "input" and c.enabled and c.kind in _PIN_KINDS:
            side = start if c.kind == "start_on" else finish
            side[c.params["activity_id"]] = date.fromisoformat(c.params["date"])
    return start, finish


def _changed_pins(conditions: Sequence[Condition], edits: Edits) -> list[tuple[str, str, date | None]]:
    """초안 못 박기(draft_pins)와 값이 달라진 칸만 (종류, 작업 id, 날짜). 뺀 작업에 붙은 칸은 버린다."""
    removed = set(edits.removed)
    return [(kind, aid, day)
            for kind, draft, pins in zip(_PIN_KINDS, draft_pins(conditions), (edits.start_pins, edits.finish_pins),
                                         strict=True)
            for aid, day in pins.items() if aid not in removed and draft.get(aid) != day]


def edit_counts(conditions: Sequence[Condition], edits: Edits) -> tuple[int, int]:
    """(뺀 작업 수, 초안과 달라진 못 박기 칸 수). 승인 요약 줄에 쓴다."""
    return len(set(edits.removed)), len(_changed_pins(conditions, edits))


def _check_lists(schedule: Schedule, edits: Edits, proposals: Proposals | None) -> None:
    """다섯 고침 목록: id 는 ID_CHARS 자까지 · 목록 길이는 초안의 작업·제안 수까지 · 같은 id 는 한 번. 제안이 없는 초안의
    제안 목록은 첫 id 를 없는 제안으로 알린다."""
    relations, activities = (proposals.relations, proposals.activities) if proposals is not None else ((), ())
    for key, known in (("removed", schedule.activities), ("start_pins", schedule.activities),
                       ("finish_pins", schedule.activities), ("relations_off", relations), ("activities_on", activities)):
        ids, label = list(getattr(edits, key)), _LIST_LABELS[key]
        if any(len(i) > ID_CHARS for i in ids):
            raise ReviewError(f"id 는 {ID_CHARS}자까지입니다 — {label}")
        if len(ids) > len(known):
            raise ReviewError(f"고침이 너무 많습니다 — {label} {len(ids)}개(초안에 {len(known)}개)" if known
                              else f"없는 제안입니다: {ids[0]}")
        if twice := next((i for i, k in Counter(ids).items() if k > 1), None):
            raise ReviewError(f"고침에 같은 id 가 두 번 있습니다 — {label}: {twice}")


def _check(schedule: Schedule, edits: Edits, proposals: Proposals | None) -> None:
    _check_lists(schedule, edits, proposals)
    kinds = {a.id: a.kind for a in schedule.activities}
    for ids, known in ((edits.relations_off, proposals.relations if proposals is not None else ()),
                       (edits.activities_on, proposals.activities if proposals is not None else ())):
        have = {x.id for x in known}
        for pid in ids:
            if pid not in have:
                raise ReviewError(f"없는 제안입니다: {pid}")
    added = {x.id for x in turned_on(proposals, edits)}
    for aid in [*edits.removed, *edits.start_pins, *edits.finish_pins]:
        if aid in added:
            raise ReviewError(f"제안으로 넣은 작업은 위 제안 목록에서 끕니다: {aid}")
        if aid not in kinds:
            raise ReviewError(f"없는 작업입니다: {aid}")
    if any(kinds[aid] != "task" for aid in edits.removed):
        raise ReviewError("시작·종료 마일스톤은 뺄 수 없습니다.")
    if not any(k == "task" and aid not in edits.removed for aid, k in kinds.items()):
        raise ReviewError("작업을 모두 뺄 수는 없습니다.")
    for kind, pins in zip(_PIN_KINDS, (edits.start_pins, edits.finish_pins), strict=True):
        for aid, day in pins.items():
            problem = day and validate_params(kind, {"activity_id": aid, "date": day.isoformat()})
            if problem:
                raise ReviewError(problem)  # 1900~2199 밖이면 DATE_RANGE_MESSAGE


def _points_to(c: Condition, aid: str) -> bool:
    return c.kind in _PIN_KINDS and c.params.get("activity_id") == aid


def _bridged(relations: tuple[Relation, ...], aid: str) -> tuple[Relation, ...]:
    """aid 에 닿는 관계를 빼고 그 선행마다·후행마다 FS 0 으로 잇는다."""
    preds = list(dict.fromkeys(r.pred for r in relations if r.succ == aid))
    succs = list(dict.fromkeys(r.succ for r in relations if r.pred == aid))
    kept = [r for r in relations if aid not in (r.pred, r.succ)]
    have = {(r.pred, r.succ) for r in kept}
    for p in preds:
        for s in succs:
            if (p, s) not in have:
                kept.append(Relation(p, s, "FS", 0))
                have.add((p, s))
    return tuple(kept)


def _remove(schedule: Schedule, conditions: list[Condition], aid: str,
            notes: list[str]) -> tuple[Schedule, list[Condition]]:
    name = next(a.name for a in schedule.activities if a.id == aid)
    schedule = replace(schedule, activities=tuple(a for a in schedule.activities if a.id != aid),
                       relations=_bridged(schedule.relations, aid))
    notes.append(f"「{name}」 작업을 빼고 앞·뒤 작업을 바로 이었습니다.")
    dropped = sum(_points_to(c, aid) for c in conditions)
    if dropped:
        notes.append(f"「{name}」 작업을 가리키던 조건 {dropped}개도 뺐습니다.")
    return schedule, [c for c in conditions if not _points_to(c, aid)]


def _pin(conditions: list[Condition], kind: str, aid: str, name: str, day: date | None) -> list[Condition]:
    """aid 의 입력 겹 kind 조건을 지우고, 날짜가 있으면 검토 조건 하나를 넣는다."""
    out = [c for c in conditions if not (c.layer == "input" and c.kind == kind and _points_to(c, aid))]
    if day is not None:
        iso = day.isoformat()
        text = f"{name} {iso} 시작" if kind == "start_on" else f"{name} {iso}까지 끝"
        out.append(Condition(f"in.{kind}.{aid}", "input", kind, {"activity_id": aid, "date": iso}, text,
                             REVIEW_SOURCE))
    return out


def accepted(proposals: Proposals | None, edits: Edits) -> list[RelationProposal]:
    """일정에 들어가는 선후 관계 제안: 끄지 않았고 양 끝 작업을 빼지 않은 것."""
    removed, off = set(edits.removed), set(edits.relations_off)
    return [x for x in (proposals.relations if proposals is not None else ()) if x.id not in off and not {x.pred, x.succ} & removed]


def turned_on(proposals: Proposals | None, edits: Edits) -> list[ActivityProposal]:
    """켠 빠진 작업 제안(제안의 차례)."""
    on = set(edits.activities_on)
    return [x for x in (proposals.activities if proposals is not None else ()) if x.id in on]


def known_picks(edits: Edits, proposals: Proposals | None) -> tuple[Edits, bool]:
    """저장된 고침의 제안 칸에서 지금 제안에 없는 id 를 뺀 것과, 뺀 것이 있었나(검토 GET 과 저장 요청이 같이 쓴다)."""
    relations = {x.id for x in proposals.relations} if proposals is not None else set()
    activities = {x.id for x in proposals.activities} if proposals is not None else set()
    off = [i for i in edits.relations_off if i in relations]
    on = [i for i in edits.activities_on if i in activities]
    stale = (len(off), len(on)) != (len(edits.relations_off), len(edits.activities_on))
    return edits.model_copy(update={"relations_off": off, "activities_on": on}), stale


def proposal_counts(proposals: Proposals | None, edits: Edits) -> tuple[int, int]:
    """(일정에 들어간 제안 관계 수, 넣은 제안 작업 수). 승인 요약 줄에 쓴다."""
    return len(accepted(proposals, edits)), len(turned_on(proposals, edits))


def _reaches(relations: Sequence[Relation], start: str, goal: str) -> bool:
    """start 에서 관계를 따라 goal 에 닿는가."""
    nexts: dict[str, list[str]] = {}
    for r in relations:
        nexts.setdefault(r.pred, []).append(r.succ)
    seen, stack = set(), [start]
    while stack:
        i = stack.pop()
        if i == goal:
            return True
        if i not in seen:
            seen.add(i)
            stack.extend(nexts.get(i, ()))
    return False


def _insert(schedule: Schedule, x: ActivityProposal, removed: set[str], notes: list[str]) -> Schedule:
    """빠진 작업 제안 하나를 넣고 after → 작업 → before 를 FS 0 으로 잇는다(뺀 쪽·없는 쪽은 잇지 않는다)."""
    after, before = (i if i is not None and i not in removed else None for i in (x.after, x.before))
    if after is not None and before is not None and _reaches(schedule.relations, before, after):
        raise ReviewError(f"제안한 「{note_value(x.name)}」 작업을 넣으면 선후 관계가 고리가 되어 넣을 수 없습니다.")  # LLM 이 쓴 이름
    links = [*([Relation(after, x.id, "FS", 0)] if after is not None else []),
             *([Relation(x.id, before, "FS", 0)] if before is not None else [])]
    notes.append(f"제안한 「{x.name}」 작업을 넣었습니다.")
    return replace(schedule, activities=(*schedule.activities, Activity(x.id, x.name, "task", x.wbs, x.od)),
                   relations=(*schedule.relations, *links))


def apply_review(schedule: Schedule, conditions: Sequence[Condition], edits: Edits,
                 proposals: Proposals | None = None) -> Applied:
    """초안 일정·조건에 검토 고침(과 가져온 초안의 제안)을 넣은 결과. 넣을 수 없으면 ReviewError."""
    _check(schedule, edits, proposals)
    out, notes = list(conditions), []
    changed = _changed_pins(conditions, edits)
    if relations := accepted(proposals, edits):
        schedule = accept_relations(schedule, relations)
    for x in turned_on(proposals, edits):
        schedule = _insert(schedule, x, set(edits.removed), notes)
    for aid in dict.fromkeys(edits.removed):
        schedule, out = _remove(schedule, out, aid, notes)
    names = {a.id: a.name for a in schedule.activities}
    for kind, aid, day in changed:
        out = _pin(out, kind, aid, names[aid], day)
    return Applied(schedule, out, notes)


def accept_relations(schedule: Schedule, relations: Sequence[RelationProposal]) -> Schedule:
    """관계 제안을 일정에 넣는다. release 인 제안의 후행 작업 제약이 SNET 이면 푼다(관계가 날짜를 정한다) — release 가
    False 면 제약은 그대로 둔다."""
    freed = {x.succ for x in relations if x.release}
    activities = tuple(replace(a, constraint=None) if a.id in freed and a.constraint and a.constraint.type == "SNET" else a
                       for a in schedule.activities)
    added = tuple(Relation(x.pred, x.succ, x.type, x.lag) for x in relations)
    return replace(schedule, activities=activities, relations=(*schedule.relations, *added))


def _fits(p: Proposals, schedule: Schedule) -> bool:
    """저장된 제안이 이 초안과 맞는가: id 가 겹치지 않고, 관계의 양 끝·작업의 앞뒤가 초안의 작업이고, WBS·기간·간격이 쓸 수 있는 값."""
    acts, codes = {a.id for a in schedule.activities}, {n.code for n in schedule.wbs}
    ids = [x.id for x in (*p.relations, *p.activities)]
    if len(set(ids)) != len(ids) or acts & {x.id for x in p.activities}:
        return False
    if any(x.pred not in acts or x.succ not in acts or x.pred == x.succ or x.lag < 0 for x in p.relations):
        return False
    return all(x.wbs in codes and x.od >= 1 and (x.after, x.before) != (None, None) and x.after != x.before
               and all(i is None or i in acts for i in (x.after, x.before)) for x in p.activities)


def read_proposals(raw: object, schedule: Schedule) -> Proposals | None:
    """초안에 저장된 제안(review_json.proposals)을 읽는다. 저장된 값이라 꼴과 짝을 다시 본다 — 맞지 않으면 None(제안 없음)."""
    try:
        p = Proposals.model_validate(raw)
    except ValidationError:
        return None
    return p if _fits(p, schedule) else None
