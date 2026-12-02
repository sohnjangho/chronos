"""주의할 일정: 일정마다 지금 버전의 계산·조건 점검·열린 지연으로 위험(danger)·주의(warning)·괜찮음(ok)을 가른다.

danger = 음수 여유 > 0 이거나 위반 > 0, warning = 늦은 task > 0 이거나 열린 지연 > 0, 그 밖 ok.
계산이 안 되는 일정은 danger, 위반 1. 차례는 danger → warning → ok, 같으면 이름(그다음 id).
날짜·여유는 app.store.view, 위반은 harness check 가 센다. 여기서는 세고 가르기만 한다.
관리 포인트 수·바뀜(계획 5)은 세기만 하고 등급에 넣지 않는다: 수 = 지금 버전의 저장한 포인트(없으면 같은 계산 값으로 센다),
바뀜 = 카드 줄(app.points.card)의 새 포인트 + 여유가 준 포인트 — 열린 지연이 있고 가정 줄이 있으면 그것, 아니면 버전 줄.
그 차이를 적은 지 RECENT(3일 — 설정 없는 상수) 안일 때만 센다(오래된 바뀜으로 늘 주의에 남지 않게).
"""

from datetime import UTC, datetime, timedelta

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.calendar import WorkCalendar
from app.core.points import compute_points
from app.errors import ApiError
from app.harness.assemble import assemble_all, prepare_stored
from app.harness.checks import check
from app.harness.conditions import read_conditions
from app.points import card
from app.programs.attention.schemas import AttentionItem, AttentionOut
from app.store import points as points_store
from app.store.delays import open_events
from app.store.schedules import NotFound, get_record, list_records, load, run
from app.store.settings import can_human_read, points_config
from app.store.tables import FieldItem, ScheduleRecord, User
from app.store.timeutil import as_utc
from app.store.view import plan_of, view_of

_ORDER = {"danger": 0, "warning": 1, "ok": 2}
RECENT = timedelta(days=3)  # 관리 포인트 바뀜을 「최근」으로 세는 기간(설정값 아님)


def _level(negative: int, violations: int, late: int, open_delays: int) -> str:
    if negative > 0 or violations > 0:
        return "danger"
    return "warning" if late > 0 or open_delays > 0 else "ok"


def _broken(record: ScheduleRecord, open_delays: int) -> AttentionItem:
    return AttentionItem(
        id=record.id, name=record.name, domain=record.domain, open_delays=open_delays, finish=None,
        plan_finish=None, finish_delta=None, late_count=0, negative_float_count=0, violations=1, level="danger",
    )


def _compute(session: Session, record: ScheduleRecord, open_delays: int) -> AttentionItem:
    schedule, stored, n = load(session, record.id)
    ready = prepare_stored(schedule, stored)
    cpm = run(ready)
    plan = plan_of(session, record.id, n, cpm)
    view = view_of(session, record.id, n, schedule, ready, cpm, plan)
    readable, _ = read_conditions(stored)
    violations = len(check(schedule, assemble_all(readable)).violations)
    late = view["summary"]["warning_count"]
    negative = view["summary"]["negative_float_count"]
    delta = WorkCalendar(ready.calendar).workdays_between(plan.finish, cpm.finish) if plan else None
    points = points_store.get(session, record.id, n)
    if points is None:
        cfg = points_config(session)
        points = compute_points(ready, cpm, tf_days=cfg.tf_days, window_weeks=cfg.window_weeks)
    return AttentionItem(
        id=record.id, name=record.name, domain=record.domain, open_delays=open_delays, finish=cpm.finish,
        plan_finish=plan.finish if plan else None, finish_delta=delta, late_count=late,
        negative_float_count=negative, violations=violations,
        level=_level(negative, violations, late, open_delays),
        points_count=len(points), points_changed=_changed(session, record.id, n, open_delays),
    )


def _changed(session: Session, schedule_id: int, n: int, open_delays: int) -> int:
    row = (card.get(session, schedule_id, n, what_if=True) if open_delays else None) or card.get(
        session, schedule_id, n, what_if=False)
    if row is None or row.changed_at is None or datetime.now(UTC) - as_utc(row.changed_at) > RECENT:
        return 0
    data = row.data_json
    return len({i["activity_id"] for i in data["new"]} | {i["activity_id"] for i in data["tightened"]}) + data["more"]


def _item(session: Session, record: ScheduleRecord) -> AttentionItem:
    """일정 하나. 어디서 실패하든(계산 불가·점검 오류) 그 일정만 danger 로 두고 전체 목록은 막지 않는다."""
    open_delays = len(open_events(session, record.id))
    try:
        return _compute(session, record, open_delays)
    except Exception:  # noqa: BLE001 - 일정 하나의 오류가 위젯 전체를 막지 않게
        return _broken(record, open_delays)


def item_of(session: Session, schedule_id: int) -> AttentionItem:
    """일정 하나의 등급과 수(위젯 목록의 그 일정 줄과 같은 값 — 보고서 ⑧ 이 쓴다). 없는 일정은 404."""
    try:
        record = get_record(session, schedule_id)
    except NotFound:
        raise ApiError(404, "not_found", "일정을 찾을 수 없습니다.") from None
    return _item(session, record)


def _human_waits(session: Session) -> dict[int, int]:
    """일정마다 사진 사람 판독 대기 수(progress.field 의 status human_wait)."""
    rows = session.execute(select(FieldItem.schedule_id, func.count()).where(
        FieldItem.kind == "photo", FieldItem.status == "human_wait").group_by(FieldItem.schedule_id))
    return {sid: n for sid, n in rows}


def attention(session: Session, user: User | None = None) -> AttentionOut:
    """user 가 사진 사람 판독을 할 수 있으면 일정마다 그 대기 수(human_read_wait)를 붙인다(등급에는 넣지 않는다)."""
    waits = _human_waits(session) if user is not None and can_human_read(session, user.role) else {}
    items = [_item(session, r).model_copy(update={"human_read_wait": waits.get(r.id, 0)}) for r in list_records(session)]
    items.sort(key=lambda i: (_ORDER[i.level], i.name, i.id))
    return AttentionOut(items=items)
