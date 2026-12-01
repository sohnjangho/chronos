"""초안 검토: 초안에 둔 고침(review_json.edits)을 넣어 날짜·위반을 코드로 다시 계산한다. LLM 을 부르지 않는다.

날짜는 store.schedules.run(화면 날짜), 위반 글·늦은 근무일은 harness.checks.check 의 것을 쓴다
(위반 글 맨 앞의 작업 id 만 「이름」(id) 로 바꾼다).
조건이 아니라서 점검에 없는 것 둘도 알린다: 생성이 끝내 넣지 못한 요청 작업(위반 띠), 작업에 묶지 못한 못 박을 날짜(알림 띠).
가져온 초안은 제안(review_json.proposals)도 넣는다: 선후 관계 제안은 끄지 않은 것, 빠진 작업 제안은 켠 것(agent.review).
「고치기 전」(base)은 저장된 초안 그대로의 계산이다 — 제안 관계는 넣어도 날짜가 같다(표 파일도 판독한 초안도 시작을
고정했고 간격은 그 날짜에서 셌다). 고친 결과를 계산할 수 없으면(고리 등) ReviewError 라 저장하지 않는다. 제안의 글(까닭·새
작업 이름)은 LLM 이 쓴 것이라 자료로만 내보낸다.
"""

from collections.abc import Callable, Sequence
from datetime import UTC, date
from typing import NamedTuple
from zoneinfo import ZoneInfo

from sqlalchemy.orm import Session

from app.agent import turns
from app.agent.generation import (
    MISSING_REQUIRED,
    PIN_SOURCE,
    UNBOUND_PIN,
    unmatched_required,
)
from app.agent.review import (
    ActivityProposal,
    Applied,
    Edits,
    Proposals,
    ReviewError,
    accepted,
    apply_review,
    draft_pins,
    known_picks,
    read_proposals,
    turned_on,
)
from app.core.calendar import WorkCalendar
from app.core.cpm import CpmResult, ScheduleError
from app.core.model import Activity, Schedule
from app.errors import ApiError
from app.harness.assemble import prepare, prepare_stored
from app.harness.checks import CheckReport, check
from app.harness.conditions import Condition, read_conditions
from app.programs.drafts.schemas import (
    ActivityOut,
    DraftStatus,
    LinkOut,
    ProposalsOut,
    ReadOut,
    RelationOut,
    ReviewOut,
    RowOut,
    SummaryOut,
)
from app.programs.schedule.schemas import ScheduleView
from app.store import approvals, chats, drafts
from app.store.messages import schedule_error_message
from app.store.schedules import NotFound, from_json, run
from app.store.tables import ScheduleDraft, ScheduleRecord, User
from app.store.view import view_from

NOT_FOUND_MESSAGE = "초안을 찾을 수 없습니다."
CLOSED_MESSAGE = "이미 저장을 요청한 초안입니다."
SAVED_MESSAGE = "이미 저장된 초안입니다 — 저장된 일정에서 내보내세요."
FNLT_NOTE = "이 작업은 파일의 종료 기한이 있어 시작 못 박기가 계산에 들어가지 않습니다"
UNBOUND_PIN_NOTE = "{}은 작업에 묶지 못했습니다 — 해당 작업에 직접 못 박아 주세요."  # {} = 가정 줄의 이름(못 박을 날짜 「…」)
BROKEN_PROPOSALS_NOTE = "저장된 제안을 읽지 못해 제안 없이 보입니다."
STALE_PICKS_NOTE = "저장된 제안 선택 가운데 지금 제안에 없는 것은 뺐습니다."
SEOUL = ZoneInfo("Asia/Seoul")


def _owner(session: Session, row: ScheduleDraft) -> int | None:
    """초안의 대화를 만든 사용자. 대화가 없으면 None."""
    if row.chat_session_id is None:
        return None
    try:
        return chats.get_chat(session, row.chat_session_id).user_id
    except chats.NotFound:
        return None


def find(session: Session, draft_id: int, user: User) -> ScheduleDraft:
    """그 대화를 만든 사용자나 관리자의 초안. 아니면(없는 초안 포함) 404."""
    try:
        row = drafts.get_draft(session, draft_id)
    except NotFound:
        row = None
    if row is None or (user.role != "admin" and _owner(session, row) != user.id):
        raise ApiError(404, "not_found", NOT_FOUND_MESSAGE)
    return row


def status_of(session: Session, row: ScheduleDraft) -> DraftStatus:
    if row.used_at is not None:
        return "saved"
    return "waiting" if approvals.pending_for_draft(session, row.id) else "open"


def _title(session: Session, row: ScheduleDraft) -> str:
    """저장됐으면 그 일정 이름, 아니면 「초안 #id」(대화 제목은 요청 글 전체라 창 제목으로 쓰지 않는다)."""
    saved = session.get(ScheduleRecord, row.schedule_id) if row.schedule_id is not None else None
    return saved.name if saved is not None else f"초안 #{row.id}"


def _late(conditions: list[Condition], report: CheckReport) -> dict[tuple[str, str], int]:
    """못 박기 위반의 늦은 근무일: {(start_on|milestone_by, 작업 id): 일}."""
    kinds = {c.id: c for c in conditions if c.kind in ("start_on", "milestone_by")}
    return {(kinds[v.condition_id].kind, kinds[v.condition_id].params["activity_id"]): v.amount
            for v in report.violations if v.condition_id in kinds and v.amount is not None}


def _named(message: str, ids: Sequence[str], names: dict[str, str]) -> str:
    """위반 글의 맨 앞 낱말이 작업 id 면(점검 글의 꼴 「{id} 종료가 …」·「{id} 시작이 …」) 그것만 「이름」(id) 로 바꾼다.
    글 속의 다른 자리(늦은 일수 같은 숫자)는 건드리지 않는다. 이름을 모르는 id·그 밖의 글은 그대로."""
    head, space, rest = message.partition(" ")
    if not space or head not in ids or head not in names:
        return message
    return f"「{names[head]}」({head}) {rest}"


def _missing_required(required: Sequence[dict], removed: Sequence[str], ids: set[str]) -> list[str]:
    """생성이 끝내 넣지 못한 요청 작업마다 위반 글 한 줄(생성 루프의 in.required.n 과 같은 글). 사용자가 이 검토에서 뺀 것은 아니다."""
    return [MISSING_REQUIRED.format(required[n - 1]["item"]) for n in unmatched_required(required, set(removed), ids)]


def _unbound_pins(assumptions: Sequence[dict]) -> list[str]:
    """생성이 작업에 묶지 못한 못 박을 날짜(가정 줄 「묶지 못함」)마다 여기서 직접 못 박으라는 알림 한 줄."""
    return [UNBOUND_PIN_NOTE.format(a.get("label", "")) for a in assumptions
            if a.get("source") == PIN_SOURCE and a.get("value") == UNBOUND_PIN]


def _start_note(cal: WorkCalendar, a: Activity, pin: date | None, start: date | None) -> str | None:
    if pin is None:
        return None
    if a.constraint is not None and a.constraint.type == "FNLT":
        return FNLT_NOTE
    if start is not None and not cal.is_workday(pin) and start == cal.next_workday(pin):
        return f"쉬는 날이라 {start.month}.{start.day} 시작"
    return None


def _reads(source: dict | None) -> dict[str, ReadOut]:
    """판독한 초안의 작업별 판독 값(검토 칸 import.cells — LLM 이 해석한 칸이면 import.interpreted_text 의 원본 칸 글도).
    저장된 값이라 읽지 못하는 칸은 뺀다."""
    cells = source.get("cells") if isinstance(source, dict) else None
    texts = source.get("interpreted_text") if isinstance(source, dict) else None
    texts = texts if isinstance(texts, dict) else {}
    out = {}
    for aid, cell in (cells.items() if isinstance(cells, dict) else ()):
        try:
            out[aid] = ReadOut.model_validate({**cell, "interpreted": texts.get(aid)})
        except (ValueError, TypeError):
            continue
    return out


def _rows(schedule: Schedule, edits: Edits, required: set[str], base: CpmResult, after: CpmResult,
          pins: tuple[dict[str, date], dict[str, date]], late: dict[tuple[str, str], int], *, cal: WorkCalendar,
          proposed: Sequence[Activity] = (), reads: dict[str, ReadOut] | None = None) -> list[RowOut]:
    """초안의 작업 + 켠 제안 작업(proposed — 그 WBS 의 끝, 고치기 전 날짜 = 계산한 날짜). cal 은 조건을 넣은 달력."""
    removed, added, reads = set(edits.removed), {a.id for a in proposed}, reads or {}
    left = sum(a.kind == "task" and a.id not in removed for a in schedule.activities)
    order = {w.code: i for i, w in enumerate(schedule.wbs)}
    out = []
    for a in sorted([*schedule.activities, *proposed], key=lambda a: order.get(a.wbs, len(order))):  # 같은 WBS 안은 초안 순서
        new, r = a.id in added, after.rows.get(a.id)
        b = r if new else base.rows[a.id]
        start_pin, finish_pin = pins[0].get(a.id), pins[1].get(a.id)
        out.append(RowOut(
            id=a.id, name=a.name, wbs=a.wbs, kind=a.kind, removed=r is None,
            removable=not new and a.kind == "task" and (a.id in removed or left > 1), required=a.id in required,
            critical=r is not None and r.critical, base_start=b.es, base_finish=b.ef,
            start=r and r.es, finish=r and r.ef, shift=0 if r is None else cal.workdays_between(b.ef, r.ef),
            start_pin=start_pin, finish_pin=finish_pin,
            start_late=late.get(("start_on", a.id)), finish_late=late.get(("milestone_by", a.id)),
            start_note=_start_note(cal, a, start_pin, r and r.es), read=reads.get(a.id), proposed=new,
        ))
    return out


def _proposals_of(review: dict, schedule: Schedule) -> tuple[Proposals | None, bool]:
    """(가져온 초안의 제안 — 생성 초안은 None, 저장된 제안을 읽지 못했나). 읽지 못하면 제안이 없는 것으로 본다."""
    if not review["import"]:
        return None, False
    got = read_proposals(review["proposals"], schedule)
    return got or Proposals(), got is None


def _proposals_out(schedule: Schedule, edits: Edits, proposals: Proposals,
                   effect: Callable[[ActivityProposal], int | None]) -> ProposalsOut:
    names = {a.id: a.name for a in schedule.activities}
    removed, off, on = set(edits.removed), set(edits.relations_off), set(edits.activities_on)
    relations = [RelationOut(id=x.id, pred=x.pred, succ=x.succ, pred_name=names[x.pred], succ_name=names[x.succ],
                             type=x.type, lag=x.lag, reason=x.reason, on=x.id not in off,
                             usable=not {x.pred, x.succ} & removed) for x in proposals.relations]
    activities = [ActivityOut(id=x.id, name=x.name, wbs=x.wbs, od=x.od, anchor="after" if x.after is not None else "before",
                              anchor_id=x.after if x.after is not None else x.before,
                              where=f"{names[x.after]} 뒤" if x.after is not None else f"{names[x.before]} 앞", reason=x.reason,
                              on=x.id in on, effect=None if x.id in on else effect(x)) for x in proposals.activities]
    return ProposalsOut(relations=relations, activities=activities, discarded=proposals.discarded)


def _after(applied_schedule: Schedule, conditions: Sequence[Condition]) -> CpmResult:
    """고친 뒤의 계산. 계산할 수 없으면(제안과 파일 관계가 고리를 이루는 등) ReviewError."""
    try:
        return run(applied_schedule, [c.to_dict() for c in conditions])
    except ScheduleError as e:
        raise ReviewError(schedule_error_message(e)) from None


def _effect(schedule: Schedule, conditions: Sequence[Condition], edits: Edits, proposals: Proposals,
            finish: date) -> Callable[[ActivityProposal], int | None]:
    """꺼진 빠진 작업 제안 하나를 지금 고침 위에 켰을 때 완료가 밀리는 근무일(조건을 넣은 달력으로). 켤 수 없으면 None."""
    cal = WorkCalendar(prepare(schedule, conditions).calendar)

    def one(x: ActivityProposal) -> int | None:
        trial = edits.model_copy(update={"activities_on": [*edits.activities_on, x.id]})
        try:
            applied = apply_review(schedule, conditions, trial, proposals)
            return cal.workdays_between(finish, _after(applied.schedule, applied.conditions).finish)
        except ReviewError:
            return None
    return one


class _Reviewed(NamedTuple):
    """초안 + 고침의 계산(검토 창과 내보내기가 같이 쓴다). schedule·conditions 는 초안 그대로, edits 는 실제로 넣은 고침."""

    schedule: Schedule
    conditions: list[Condition]
    review: dict
    proposals: Proposals | None
    broken: bool
    stale: bool
    edits: Edits
    applied: Applied
    base: CpmResult
    after: CpmResult


def _reviewed(row: ScheduleDraft, edits: Edits, *, stored: bool) -> _Reviewed:
    """고침을 넣을 수 없으면 ReviewError. stored 는 초안에 저장된 고침 — 그 고침의 제안 칸에서 지금 제안에 없는 id(저장된
    제안을 읽지 못했으면 모두)는 버리고 계산한다."""
    schedule = from_json(row.schedule_json)
    conditions = read_conditions(row.conditions_json)[0]
    review = drafts.review_of(row)
    proposals, broken = _proposals_of(review, schedule)
    stale = False
    if stored:
        edits, stale = known_picks(edits, proposals)
        stale = stale and not broken  # 읽지 못한 제안은 BROKEN_PROPOSALS_NOTE 가 알린다
    applied = apply_review(schedule, conditions, edits, proposals)
    base = run(schedule, list(row.conditions_json))
    after = _after(applied.schedule, applied.conditions)
    return _Reviewed(schedule, conditions, review, proposals, broken, stale, edits, applied, base, after)


def _computed(session: Session, row: ScheduleDraft, edits: Edits, *, stored: bool = False) -> ReviewOut:
    """초안 + edits 의 화면 모양(_reviewed 의 계산). 고침을 넣을 수 없으면 ReviewError. stored 는 초안에 저장된 고침(view)
    — 검토 창은 늘 열린다."""
    schedule, conditions, review, proposals, broken, stale, edits, applied, base, after = _reviewed(row, edits, stored=stored)
    report = check(applied.schedule, applied.conditions)
    pins = draft_pins(applied.conditions)
    required = {aid for item in review["required"] for aid in item.get("activity_ids", ())}
    added = {x.id for x in turned_on(proposals, edits)}
    links = accepted(proposals, edits)
    cal = WorkCalendar(prepare_stored(schedule, list(row.conditions_json)).calendar)  # 일정 칸이 아니라 조건을 넣은 달력
    rows = _rows(schedule, edits, required, base, after, pins, _late(applied.conditions, report), cal=cal,
                 proposed=[a for a in applied.schedule.activities if a.id in added], reads=_reads(review["import"]))
    names = {a.id: a.name for a in applied.schedule.activities}  # 위반 글에는 고친 뒤 일정의 작업 이름
    violations = [_named(v.message, v.activity_ids, names) for v in report.violations]
    chat_id = row.chat_session_id
    summary = SummaryOut(
        base_finish=base.finish, finish=after.finish,
        finish_shift=cal.workdays_between(base.finish, after.finish),
        base_count=sum(not r.proposed for r in rows), count=sum(not r.removed for r in rows),
        pinned=len(pins[0]) + len(pins[1]),
        unmet=sum((r.start_late is not None) + (r.finish_late is not None) for r in rows),
        critical=sum(r.critical for r in rows),
    )
    return ReviewOut(
        draft_id=row.id, status=status_of(session, row), schedule_id=row.schedule_id,
        chat_session_id=row.chat_session_id, domain=row.domain, level=row.level, title=_title(session, row),
        wbs=list(row.schedule_json["wbs"]), rows=rows, summary=summary,
        violations=[*violations, *_missing_required(review["required"], edits.removed, set(names))],
        notes=[*_unbound_pins(row.assumptions_json or ()), *([BROKEN_PROPOSALS_NOTE] if broken else []),
               *([STALE_PICKS_NOTE] if stale else []),
               *applied.notes],
        edits=edits,
        newer_draft_id=drafts.newer_draft_id(session, row),
        chat_running=chat_id is not None and turns.is_running(chat_id),
        imported=bool(review["import"]),
        proposals=None if proposals is None else _proposals_out(
            schedule, edits, proposals, _effect(schedule, conditions, edits, proposals, after.finish)),
        links=[LinkOut(id=x.id, pred=x.pred, succ=x.succ, type=x.type, lag=x.lag) for x in links],
    )


def draft_view(session: Session, row: ScheduleDraft) -> ScheduleView:
    """저장 전 초안의 일정 보기 자료(내보내기). 저장된 고침·제안을 검토 창(view)과 같은 _reviewed 로 계산한 것 —
    검토 창·결과 카드와 같은 날짜·작업 수. id 0 · 버전 0 · 이름 _title · 가중치 기간 비례 · Plan 없음.
    저장된 초안이면 409(저장된 일정에서 내보낸다), 고침을 넣을 수 없으면 422."""
    if status_of(session, row) == "saved":
        raise ApiError(409, "draft_saved", SAVED_MESSAGE)
    try:
        got = _reviewed(row, Edits.model_validate(drafts.review_of(row)["edits"]), stored=True)  # view() 와 같은 계산
    except ReviewError as e:
        raise ApiError(422, "invalid_review", e.message) from None
    applied = got.applied
    ready = prepare_stored(applied.schedule, [c.to_dict() for c in applied.conditions])  # _after 의 run 과 같은 준비
    head = {"id": 0, "name": _title(session, row), "domain": row.domain, "level": row.level, "weight_mode": "duration"}
    return ScheduleView.model_validate(view_from(head, 0, applied.schedule, ready, got.after, None))


def draft_stamp(row: ScheduleDraft) -> str:
    """「초안 · 저장 전 · 2026-11-30 14:20」(만든 때, 서울 시각). 시간대 없는 값은 UTC 로 본다(SQLite)."""
    made = row.created_at if row.created_at.tzinfo else row.created_at.replace(tzinfo=UTC)
    return f"초안 · 저장 전 · {made.astimezone(SEOUL):%Y-%m-%d %H:%M}"


def view(session: Session, row: ScheduleDraft) -> ReviewOut:
    return _computed(session, row, Edits.model_validate(drafts.review_of(row)["edits"]), stored=True)


def save(session: Session, row: ScheduleDraft, edits: Edits) -> ReviewOut:
    """open 초안에만 고침을 저장한다(아니면 409). 넣을 수 없는 고침은 저장하지 않고 422."""
    if status_of(session, row) != "open":
        raise ApiError(409, "draft_closed", CLOSED_MESSAGE)
    try:
        out = _computed(session, row, edits)
    except ReviewError as e:
        raise ApiError(422, "invalid_review", e.message) from None
    drafts.set_edits(session, row, edits.model_dump(mode="json"))
    return out
