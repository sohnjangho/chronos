"""초안 검토: 초안에 둔 고침(review_json.edits)을 넣어 날짜·위반을 코드로 다시 계산한다. LLM 을 부르지 않는다.

날짜는 store.schedules.run(화면 날짜), 위반 글·늦은 근무일은 harness.checks.check 의 것을 쓴다
(위반 글 맨 앞의 작업 id 만 「이름」(id) 로 바꾼다).
조건이 아니라서 점검에 없는 것 둘도 알린다: 생성이 끝내 넣지 못한 요청 작업(위반 띠), 작업에 묶지 못한 못 박을 날짜(알림 띠).
"""

from collections.abc import Sequence
from datetime import date

from sqlalchemy.orm import Session

from app.agent import turns
from app.agent.generation import (
    MISSING_REQUIRED,
    PIN_SOURCE,
    UNBOUND_PIN,
    unmatched_required,
)
from app.agent.review import Edits, ReviewError, apply_review, draft_pins
from app.core.calendar import WorkCalendar
from app.core.cpm import CpmResult
from app.core.model import Activity, Schedule
from app.errors import ApiError
from app.harness.checks import CheckReport, check
from app.harness.conditions import Condition, read_conditions
from app.programs.drafts.schemas import DraftStatus, ReviewOut, RowOut, SummaryOut
from app.store import approvals, chats, drafts
from app.store.schedules import NotFound, from_json, run
from app.store.tables import ScheduleDraft, ScheduleRecord, User

NOT_FOUND_MESSAGE = "초안을 찾을 수 없습니다."
CLOSED_MESSAGE = "이미 저장을 요청한 초안입니다."
FNLT_NOTE = "이 작업은 파일의 종료 기한이 있어 시작 못 박기가 계산에 들어가지 않습니다"
UNBOUND_PIN_NOTE = "{}은 작업에 묶지 못했습니다 — 해당 작업에 직접 못 박아 주세요."  # {} = 가정 줄의 이름(못 박을 날짜 「…」)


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
    """저장됐으면 그 일정 이름, 아니면 대화 제목(없으면 빈 글)."""
    saved = session.get(ScheduleRecord, row.schedule_id) if row.schedule_id is not None else None
    if saved is not None:
        return saved.name
    try:
        return chats.get_chat(session, row.chat_session_id).title if row.chat_session_id is not None else ""
    except chats.NotFound:
        return ""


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


def _rows(schedule: Schedule, edits: Edits, required: set[str], base: CpmResult, after: CpmResult,
          pins: tuple[dict[str, date], dict[str, date]], late: dict[tuple[str, str], int]) -> list[RowOut]:
    cal = WorkCalendar(schedule.calendar)
    removed = set(edits.removed)
    left = sum(a.kind == "task" and a.id not in removed for a in schedule.activities)
    order = {w.code: i for i, w in enumerate(schedule.wbs)}
    out = []
    for a in sorted(schedule.activities, key=lambda a: order.get(a.wbs, len(order))):  # 같은 WBS 안은 초안 순서
        b, r = base.rows[a.id], after.rows.get(a.id)
        start_pin, finish_pin = pins[0].get(a.id), pins[1].get(a.id)
        out.append(RowOut(
            id=a.id, name=a.name, wbs=a.wbs, kind=a.kind, removed=r is None,
            removable=a.kind == "task" and (a.id in removed or left > 1), required=a.id in required,
            critical=r is not None and r.critical, base_start=b.es, base_finish=b.ef,
            start=r and r.es, finish=r and r.ef, shift=0 if r is None else cal.workdays_between(b.ef, r.ef),
            start_pin=start_pin, finish_pin=finish_pin,
            start_late=late.get(("start_on", a.id)), finish_late=late.get(("milestone_by", a.id)),
            start_note=_start_note(cal, a, start_pin, r and r.es),
        ))
    return out


def _computed(session: Session, row: ScheduleDraft, edits: Edits) -> ReviewOut:
    """초안 + edits 의 화면 모양. 고침을 넣을 수 없으면 ReviewError."""
    schedule = from_json(row.schedule_json)
    conditions = read_conditions(row.conditions_json)[0]
    applied = apply_review(schedule, conditions, edits)
    base = run(schedule, list(row.conditions_json))
    after = run(applied.schedule, [c.to_dict() for c in applied.conditions])
    report = check(applied.schedule, applied.conditions)
    pins = draft_pins(applied.conditions)
    review = drafts.review_of(row)
    required = {aid for item in review["required"] for aid in item.get("activity_ids", ())}
    rows = _rows(schedule, edits, required, base, after, pins, _late(applied.conditions, report))
    names = {a.id: a.name for a in applied.schedule.activities}  # 위반 글에는 고친 뒤 일정의 작업 이름
    violations = [_named(v.message, v.activity_ids, names) for v in report.violations]
    chat_id = row.chat_session_id
    summary = SummaryOut(
        base_finish=base.finish, finish=after.finish,
        finish_shift=WorkCalendar(schedule.calendar).workdays_between(base.finish, after.finish),
        base_count=len(rows), count=sum(not r.removed for r in rows), pinned=len(pins[0]) + len(pins[1]),
        unmet=sum((r.start_late is not None) + (r.finish_late is not None) for r in rows),
        critical=sum(r.critical for r in rows),
    )
    return ReviewOut(
        draft_id=row.id, status=status_of(session, row), schedule_id=row.schedule_id,
        chat_session_id=row.chat_session_id, domain=row.domain, level=row.level, title=_title(session, row),
        wbs=list(row.schedule_json["wbs"]), rows=rows, summary=summary,
        violations=[*violations, *_missing_required(review["required"], edits.removed, set(names))],
        notes=[*_unbound_pins(row.assumptions_json or ()), *applied.notes],
        edits=edits,
        newer_draft_id=drafts.newer_draft_id(session, row),
        chat_running=chat_id is not None and turns.is_running(chat_id),
    )


def view(session: Session, row: ScheduleDraft) -> ReviewOut:
    return _computed(session, row, Edits.model_validate(drafts.review_of(row)["edits"]))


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
