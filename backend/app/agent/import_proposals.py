"""가져온 초안의 제안: 선후 관계(어느 작업 뒤에 오는지·종류)와 빠진 작업을 LLM 이 내고, 코드가 간격을 세고 하나하나 검사한다.

- 판단은 LLM, 숫자는 코드: LLM 답에는 간격·날짜 칸이 없다(PROPOSE_SCHEMA). 간격(lag)은 lag_for 가 계산한 날짜에서 센다 —
  받아들여도 후행의 날짜가 그대로이게.
- 후보(후행이 될 수 있는 작업)는 「원본 시작일이 있고 선행이 없는 작업」이다. 표 파일은 그 작업의 시작을 고정했으므로(held)
  초안을 계산한 날짜가 곧 원본 날짜다. 사진·PDF 를 판독한 초안은 고정하지 않았으므로(unpinned: id → 원본 시작일) 그 작업들을
  원본 시작일에 놓고 계산한 날짜로 간격을 센다 — 받아들이면 작업이 원본 날짜로 간다.
- 검사(settle_proposals): 없는 작업·후보가 아닌 후행·같은 후행의 둘째·고리·범위 밖 간격은 버리고 센다(discarded). FS 로 이으면
  간격이 음수인 것은 SS(시작 차이)로 바꾼다. 남은 것을 모두 받아들여 다시 계산해, 표 파일은 날짜가 하나라도 달라지면, 판독한
  초안은 후행이 원본 시작일(근무일로 맞춘)에 놓이지 않으면 그 제안을 버린다.
- 파일에서 온 글(작업·WBS 이름)은 자료 블록(data_block)으로 감싸 보내고, LLM 이 쓴 글(까닭·새 작업 이름)은 한 줄 TEXT_CHARS
  자로 줄인다. 제안은 초안에 붙는 제안일 뿐이다 — 여기서 일정에 넣거나 저장하지 않는다.
- LLM 은 묶음(chunks)마다 한 번(PROPOSE_TIMEOUT_S 까지만 기다린다), 다시 부르지 않는다. 실패·읽지 못한 답이면 그 묶음은
  빈 답이다(모두 그러면 failed, 일부면 partial) — 가져오기는 그대로다. 묶음 사이에서 멈춤 요청을 보고, 멈춤이면 남은 묶음은
  부르지 않는다(이미 받은 답은 쓴다 — 살펴보지 않은 구간이 있으니 partial).
"""

from collections.abc import Collection, Mapping, Sequence
from dataclasses import replace
from datetime import date

from app.agent.generation_build import MAX_LAG, MAX_OD
from app.agent.generation_steps import PROMPTS, strict_object
from app.agent.review import (
    ActivityProposal,
    Proposals,
    RelationProposal,
    accept_relations,
)
from app.core.calendar import WorkCalendar
from app.core.cpm import _AM, _PM, CpmResult, CpmRow, ScheduleError, _sides
from app.core.model import Activity, Constraint, Schedule
from app.domains.loader import UnknownDomain, resolve_pack
from app.files.schedule_import import _ANGLES, data_block, note_value
from app.harness.assemble import prepare_stored
from app.llm.client import LlmClient, LlmFailed, LlmNotReady
from app.store.drafts import review_of
from app.store.schedules import from_json, run
from app.store.tables import ScheduleDraft
from app.tools.context import ToolContext

CHUNK, MAX_ACTIVITY_PROPOSALS = 300, 10  # LLM 한 번에 보일 작업 수 · 빠진 작업 제안 수
TEXT_CHARS = 60  # LLM 이 쓴 글(까닭·새 작업 이름)의 글자 수(한 줄로 접은 뒤)
PROPOSE_TIMEOUT_S = 90  # 묶음 하나의 답을 기다리는 시간 — 넘으면 그 묶음은 빈 답(제안은 덤이다, 가져오기를 붙잡지 않는다)
TYPES = ("FS", "SS", "FF")
_STR = {"type": "string"}
_NULLABLE = {"type": ["string", "null"]}
PROPOSE_SCHEMA = strict_object({  # 간격·날짜 칸이 없다 — 코드가 센다
    "relations": {"type": "array", "items": strict_object({
        "pred": _STR, "succ": _STR, "type": {"type": "string", "enum": list(TYPES)}, "reason": _STR})},
    "activities": {"type": "array", "items": strict_object({
        "name": _STR, "wbs": _STR, "od": {"type": "integer"}, "after": _NULLABLE, "before": _NULLABLE, "reason": _STR})},
})


def lag_for(cal: WorkCalendar, type: str, pred: Activity, succ: Activity, p: CpmRow, s: CpmRow) -> int:
    """pred → succ 를 type 으로 이어도 후행의 날짜가 그대로이게 하는 간격(근무일). p·s 는 두 작업의 계산한 날짜."""
    src = p.es if type[0] == "S" else p.ef  # 선행 쪽 날짜
    dst = s.es if type[1] == "S" else s.ef  # 후행 쪽 날짜
    evening_to_morning = _sides(pred)[type[0] == "F"] == _PM and _sides(succ)[type[1] == "F"] == _AM
    return cal.workdays_between(src, dst) - (1 if evening_to_morning else 0)


def chunks(schedule: Schedule) -> list[list[Activity]]:
    """LLM 한 번에 보일 작업 묶음들(파일 차례). CHUNK 이하면 하나. 넘으면 맨 위 WBS(코드의 첫 마디) 묶음을 CHUNK 까지
    채워 나누고, 한 묶음이 CHUNK 를 넘으면 CHUNK 개씩 자른다."""
    acts = list(schedule.activities)
    if len(acts) <= CHUNK:
        return [acts]
    groups: dict[str, list[Activity]] = {}
    for a in acts:
        groups.setdefault(a.wbs.split(".")[0], []).append(a)
    out: list[list[Activity]] = [[]]
    for group in groups.values():
        if len(out[-1]) + len(group) <= CHUNK:
            out[-1].extend(group)
        else:
            out.extend(group[i:i + CHUNK] for i in range(0, len(group), CHUNK))
    return [c for c in out if c]


def _starts(unpinned: Mapping | None) -> dict[str, date]:
    """고정하지 않은 작업의 원본 시작일(검토 칸의 import.unpinned). 읽지 못하는 값은 뺀다."""
    out = {}
    for i, day in (unpinned.items() if isinstance(unpinned, Mapping) else ()):
        try:
            out[str(i)] = date.fromisoformat(day)
        except (TypeError, ValueError):
            continue
    return out


def _base(schedule: Schedule, conditions: Sequence[dict], starts: Mapping[str, date]) -> CpmResult:
    """간격을 셀 날짜: 고정하지 않은 작업을 원본 시작일에 놓고(표 파일이 하듯 SNET) 계산한 것. 고정하지 않은 작업이 없으면
    초안의 계산 그대로다. 계산하지 못하면 ScheduleError."""
    pinned = tuple(replace(a, constraint=Constraint("SNET", starts[a.id])) if a.id in starts else a
                   for a in schedule.activities)
    return run(replace(schedule, activities=pinned), list(conditions))


def _cycle(pairs: list[tuple[str, str]], pred: str, succ: str) -> bool:
    """pred → succ 를 더하면 고리가 되나(succ 에서 pred 로 가는 길이 이미 있나)."""
    nexts: dict[str, list[str]] = {}
    for p, s in pairs:
        nexts.setdefault(p, []).append(s)
    seen, stack = set(), [succ]
    while stack:
        i = stack.pop()
        if i == pred:
            return True
        if i not in seen:
            seen.add(i)
            stack.extend(nexts.get(i, ()))
    return False


def _items(raw: Mapping, key: str) -> list:
    got = raw.get(key) if isinstance(raw, Mapping) else None
    return got if isinstance(got, list) else []


def _text(value: object) -> str:
    return note_value(value, TEXT_CHARS) if isinstance(value, str) else ""


def _relations(schedule: Schedule, cal: WorkCalendar, base: CpmResult, candidates: Collection[str], promised: bool,
               items: list) -> list[RelationProposal]:
    """LLM 답의 관계를 차례대로 검사해 남은 제안(id 는 아직 없다). 간격은 base 의 날짜에서 센다."""
    acts = {a.id: a for a in schedule.activities}
    back = {i.translate(_ANGLES): i for i in acts}  # 자료 블록에서 꺾쇠를 바꾼 id 로 답한 것을 되돌린다
    pairs = [(r.pred, r.succ) for r in schedule.relations]
    kept: list[RelationProposal] = []
    for item in items:
        if not isinstance(item, dict) or item.get("type") not in TYPES:
            continue
        pred, succ = (back.get(item.get(k), item.get(k)) if isinstance(item.get(k), str) else None for k in ("pred", "succ"))
        if pred not in acts or succ not in acts or pred == succ or succ not in candidates:
            continue
        if succ not in base.rows or pred not in base.rows or any(x.succ == succ for x in kept) or _cycle(pairs, pred, succ):
            continue
        kind = item["type"]
        lag = lag_for(cal, kind, acts[pred], acts[succ], base.rows[pred], base.rows[succ])
        if kind == "FS" and lag < 0:  # 겹쳐 진행하는 작업: 시작 차이로 잇는다(날짜는 그대로)
            kind = "SS"
            lag = lag_for(cal, kind, acts[pred], acts[succ], base.rows[pred], base.rows[succ])
        if not 0 <= lag <= MAX_LAG:
            continue
        kept.append(RelationProposal(id="", pred=pred, succ=succ, type=kind, lag=lag, reason=_text(item.get("reason")),
                                     release=not promised))
        pairs.append((pred, succ))
    return kept


def _moved(schedule: Schedule, conditions: Sequence[dict], kept: list[RelationProposal], base: CpmResult,
           targets: Mapping[str, date]) -> set[str]:
    """kept 를 모두 받아들여 다시 계산했을 때 날짜가 맞지 않는 작업. 표 파일(targets 없음): 처음 계산과 시작·종료가 달라진
    작업 모두. 판독한 초안: 제안의 후행 가운데 원본 시작일(targets — 근무일로 맞춘)에 놓이지 않은 것. 계산하지 못하면 후행 모두."""
    if not kept:
        return set()
    try:
        after = run(accept_relations(schedule, kept), list(conditions))
    except ScheduleError:
        return {x.succ for x in kept}
    if targets:
        return {x.succ for x in kept if after.rows[x.succ].es != targets.get(x.succ, base.rows[x.succ].es)}
    return {i for i, r in after.rows.items() if (r.es, r.ef) != (base.rows[i].es, base.rows[i].ef)}


def _activities(schedule: Schedule, items: list) -> tuple[list[ActivityProposal], int]:
    """LLM 답의 빠진 작업을 검사해 (남은 제안, 버린 수). id 는 초안의 id 와 겹치지 않는 P1, P2, …."""
    acts = {a.id: a for a in schedule.activities}
    back = {i.translate(_ANGLES): i for i in acts}
    codes = {n.code for n in schedule.wbs}
    kept: list[ActivityProposal] = []
    n = 0
    for item in items:
        if not isinstance(item, dict) or len(kept) >= MAX_ACTIVITY_PROPOSALS:
            continue
        name, od = _text(item.get("name")), item.get("od")
        after, before = (back.get(x, x) if isinstance(x, str) else x for x in (item.get("after"), item.get("before")))
        if not name or not isinstance(od, int) or isinstance(od, bool) or not 1 <= od <= MAX_OD:
            continue
        if (after is None and before is None) or after == before:
            continue
        if any(x is not None and not (isinstance(x, str) and x in acts) for x in (after, before)):
            continue
        n = next(k for k in range(n + 1, n + len(acts) + 2) if f"P{k}" not in acts)
        wbs = item.get("wbs")
        if not (isinstance(wbs, str) and wbs in codes):
            wbs = acts[after if after is not None else before].wbs
        kept.append(ActivityProposal(id=f"P{n}", name=name, wbs=wbs, od=od, after=after, before=before,
                                     reason=_text(item.get("reason"))))
    return kept, len(items) - len(kept)


def settle_proposals(schedule: Schedule, conditions: Sequence[dict], held: Collection[str], promised: bool, raw: Mapping,
                     *, unpinned: Mapping | None = None) -> Proposals:
    """LLM 답(raw)을 검사한 제안. held 는 시작을 고정한 작업, unpinned 는 고정하지 않은 작업의 원본 시작일(판독한 초안) —
    둘이 후보다. promised(에이전트가 시작일을 약속으로 판단)면 모든 관계 제안이 release=False 다. 버린 것은 discarded 에 센다."""
    starts = _starts(unpinned)
    activities, dropped = _activities(schedule, _items(raw, "activities"))
    items = _items(raw, "relations")
    try:
        base = _base(schedule, conditions, starts)
    except ScheduleError:  # 날짜를 계산하지 못하면 간격을 셀 수 없다
        return Proposals(activities=activities, discarded=dropped + len(items))
    cal = WorkCalendar(prepare_stored(schedule, list(conditions)).calendar)
    kept = _relations(schedule, cal, base, {*held, *starts}, promised, items)
    targets = {i: cal.next_workday(day) for i, day in starts.items()}
    moved = _moved(schedule, conditions, kept, base, targets)
    if moved:  # 날짜가 맞지 않는 작업을 후행으로 둔 제안을 버리고 한 번 더 확인한다 — 그래도 맞지 않으면 모두 버린다
        kept = [x for x in kept if x.succ not in moved]
        if _moved(schedule, conditions, kept, base, targets):
            kept = []
    relations = [x.model_copy(update={"id": f"r{k}"}) for k, x in enumerate(kept, start=1)]
    return Proposals(relations=relations, activities=activities, discarded=dropped + len(items) - len(relations))


def _user(domain: str, schedule: Schedule, chunk: list[Activity], base: CpmResult, candidates: Collection[str]) -> str:
    """묶음 하나의 사용자 글: 분야 이름(블록 밖)과, 자료 블록 안에 후보 id 들 + 작업 줄(파일에서 온 글)."""
    names = {n.code: n.name for n in schedule.wbs}
    preds: dict[str, list[str]] = {}
    for r in schedule.relations:
        preds.setdefault(r.succ, []).append(r.pred)

    def line(a: Activity) -> str:
        row = base.rows.get(a.id)
        days = f"{row.es.isoformat()} | {row.ef.isoformat()}" if row else "- | -"
        return f"{a.id} | {a.name} | {names.get(a.wbs, a.wbs)} | {days} | {', '.join(preds.get(a.id, [])) or '-'}"
    open_ids = ", ".join(a.id for a in chunk if a.id in candidates) or "없음"
    table = [f"선행이 없어 제안할 작업: {open_ids}", "id | 이름 | WBS 이름 | 시작 | 종료 | 선행 id 들", *map(line, chunk)]
    return f"분야: {domain}\n" + data_block("\n".join(table))


async def _asked(ctx: ToolContext, llm: LlmClient, user: str) -> dict | None:
    """묶음 하나를 LLM 에 한 번 묻는다(hard, strict JSON). 실패·읽지 못한 답·잘린 답이면 None."""
    system = (PROMPTS / "import_propose.md").read_text(encoding="utf-8")
    messages = [{"role": "system", "content": system}, {"role": "user", "content": user}]
    try:
        reply = await llm.chat("hard", messages, json_schema=PROPOSE_SCHEMA, chat_session_id=ctx.chat_session_id,
                               timeout_s=PROPOSE_TIMEOUT_S)
    except (LlmNotReady, LlmFailed):
        return None
    parsed = reply.parsed
    if not isinstance(parsed, dict) or reply.finish_reason == "length":
        return None
    if not all(isinstance(parsed.get(k), list) for k in ("relations", "activities")):
        return None
    return parsed


def _domain_name(domain: str) -> str:
    try:
        return resolve_pack(domain).name
    except UnknownDomain:
        return domain


async def propose(ctx: ToolContext, llm: LlmClient, draft: ScheduleDraft) -> Proposals:
    """가져온 초안의 제안을 만든다: 묶음마다 LLM 한 번, 답을 이어 settle_proposals 로 검사한다. 초안은 바꾸지 않는다(저장은
    부르는 쪽 — store.drafts.set_proposals). LLM 답을 받지 못한 묶음이 있으면 failed(모두)·partial(일부) — LLM 실패로
    예외를 내지 않는다. 둘째 묶음부터는 부르기 전에 멈춤 요청을 보고, 멈춤이면 남은 묶음을 건너뛴다(partial)."""
    schedule, conditions = from_json(draft.schedule_json), list(draft.conditions_json or [])
    source = review_of(draft)["import"] or {}
    held, unpinned = source.get("held") or [], source.get("unpinned") or {}
    try:
        base = _base(schedule, conditions, _starts(unpinned))
    except ScheduleError:
        return Proposals(failed=True)
    candidates = {*held, *unpinned}
    domain, raw, asked, lost, skipped = _domain_name(draft.domain), {"relations": [], "activities": []}, 0, 0, False
    for chunk in chunks(schedule):
        if asked and ctx.stop_requested():
            skipped = True  # 살펴보지 않은 구간이 남는다
            break
        got = await _asked(ctx, llm, _user(domain, schedule, chunk, base, candidates))
        asked, lost = asked + 1, lost + (got is None)
        for key in raw:
            raw[key] += (got or {}).get(key, [])
    out = settle_proposals(schedule, conditions, held, bool(source.get("promised")), raw, unpinned=unpinned)
    return out.model_copy(update={"failed": lost == asked, "partial": lost < asked and (lost > 0 or skipped)})
