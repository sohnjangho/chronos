"""마일스톤 추적 시험 자료: 읽기 API·에이전트 도구·내보내기 책·화면 시험이 같이 쓴다.

주 5일 달력(공휴일 없음), 2027-03-01(월) 시작. 일정 이름은 늘 「시험 일정」(tests.schedules.store).
버전 1 = Plan. 밀린 일정은 버전 2(같은 조건, plan_change=False — Plan 은 버전 1 그대로).
"""

from dataclasses import replace
from datetime import date

from app.core.calendar import WorkCalendar
from app.core.model import Activity, CalendarSpec, Relation, Schedule, WbsNode
from app.store import delays
from app.store.schedules import get_record, run
from app.store.versions import save_new_version
from tests import schedules

START = date(2027, 3, 1)
DATA_DATE = date(2027, 3, 3)
CAL5 = CalendarSpec(days_per_week=5)
_TEXT = {"finish_by": "준공 기한", "milestone_by": "마일스톤 기한", "start_on": "시작 지정일"}  # 조건 글(용어 표 12·13)


def base() -> Schedule:
    """WBS 1 기초·2 골조·3 마감. A 기초 공사(5일) → B 골조 공사(10일) → C 마감 공사(5일).
    M1 기초 완료 ← A · M2 골조 완료 ← B · M3 준공 ← C·M1·M2(M3 만 후행 없음).
    Plan: A 3/1~3/5 · B 3/8~3/19 · C 3/22~3/26 → M1 3/5 · M2 3/19 · M3 3/26."""
    return Schedule(
        start=START,
        calendar=CAL5,
        wbs=(WbsNode("1", "기초", None), WbsNode("2", "골조", None), WbsNode("3", "마감", None)),
        activities=(
            Activity("A", "기초 공사", "task", "1", 5),
            Activity("B", "골조 공사", "task", "2", 10),
            Activity("C", "마감 공사", "task", "3", 5),
            Activity("M1", "기초 완료", "finish_ms", "1", 0),
            Activity("M2", "골조 완료", "finish_ms", "2", 0),
            Activity("M3", "준공", "finish_ms", "3", 0),
        ),
        relations=(
            Relation("A", "B"), Relation("B", "C"), Relation("A", "M1"), Relation("B", "M2"), Relation("C", "M3"),
            Relation("M1", "M3"), Relation("M2", "M3"),
        ),
    )


def slipped(s: Schedule) -> Schedule:
    """Data Date 3/3 · A 실적 시작 3/1 · 진도 0.2 · 남은 6일 → A ~3/10 · B 3/11~3/24 · C 3/25~3/31
    (M1 3/10 · M2 3/24 · M3 3/31)."""
    acts = tuple(replace(a, actual_start=START, progress=0.2, rd=6) if a.id == "A" else a for a in s.activities)
    return replace(s, data_date=DATA_DATE, activities=acts)


def cond(kind: str, day: str, activity_id: str | None = None, **over) -> dict:
    """겹 "input" 조건의 저장 모양. id = in.{kind}(.{activity_id}). over 로 칸을 바꾼다(enabled=False 등)."""
    params = {"date": day} if activity_id is None else {"activity_id": activity_id, "date": day}
    cid = f"in.{kind}" if activity_id is None else f"in.{kind}.{activity_id}"
    return {"id": cid, "layer": "input", "kind": kind, "params": params, "text": _TEXT.get(kind, kind),
            "source": "프롬프트", "enabled": True, **over}


def save_now(session, sid: int, schedule: Schedule, conditions: list[dict]) -> int:
    """지금 버전 다음 버전으로 schedule 을 저장(같은 조건, plan_change=False — Plan 을 물려받음). 새 버전 번호."""
    n = get_record(session, sid).current_version
    return save_new_version(session, sid, schedule, conditions, by_kind="user", by_name="시험", note="실적",
                            changes=[], base_version=n, plan_change=False)


def store(session, schedule: Schedule, conditions: list[dict], *, slip: bool = True) -> int:
    """버전 1 = schedule(Plan) → slip 이면 버전 2 = slipped(schedule)(같은 조건). 일정 id."""
    sid = schedules.store(session, schedule, conditions)
    if slip:
        save_now(session, sid, slipped(schedule), conditions)
    return sid


def late(session) -> int:
    """M1 Plan +3(지연 전망) · M2 마일스톤 기한 3/22 → 3/24(+2, 위반) · M3 준공 기한 4/9 → 3/31(여유 부족 · 7일)."""
    return store(session, base(), [cond("finish_by", "2027-04-09"), cond("milestone_by", "2027-03-22", "M2")])


def quiet(session) -> int:
    """모두 기한 내(▲·◐ 없음): M1 기한 3/22(3/10, −8) · M2 기한 4/5(3/24, −8) · M3 준공 기한 4/12(3/31, −8).
    M1 에도 기한을 둔다 — Plan 줄이면 밀린 +3 이 「지연 전망」이 된다(preflight 판정 P3)."""
    return store(session, base(), [cond("finish_by", "2027-04-12"), cond("milestone_by", "2027-04-05", "M2"),
                                   cond("milestone_by", "2027-03-22", "M1")])


MANY_GROUPS = (("1", "토공", 4), ("2", "기초", 4), ("3", "지하", 4), ("4", "골조", 4), ("5", "외장", 3))
MANY_SLIP_AT, MANY_SLIP_DAYS = "T13", 3  # 골조의 첫 작업


def many_base() -> Schedule:
    """묶음 5개(토공·기초·지하·골조·외장 = 4·4·4·4·3). 작업 T01~T19 한 줄(각 5일, 앞 → 뒤).
    작업마다 종료 마일스톤 K01~K19(Ki ← Ti). K01~K18 → K19(준공) — K19 만 후행 없음."""
    acts, rels, i = [], [], 0
    for code, name, size in MANY_GROUPS:
        for k in range(1, size + 1):
            i += 1
            t, m = f"T{i:02d}", f"K{i:02d}"
            acts += [Activity(t, f"{name} 공사 {k}", "task", code, 5),
                     Activity(m, "준공" if i == 19 else f"{name} 공사 {k} 완료", "finish_ms", code, 0)]
            rels.append(Relation(t, m))
            if i > 1:
                rels.append(Relation(f"T{i - 1:02d}", t))
    rels += [Relation(f"K{j:02d}", "K19") for j in range(1, 19)]
    return Schedule(start=START, calendar=CAL5, wbs=tuple(WbsNode(c, n, None) for c, n, _ in MANY_GROUPS),
                    activities=tuple(acts), relations=tuple(rels))


def many_slipped(s: Schedule) -> Schedule:
    """Data Date 3/1(아무것도 시작 안 함). 골조의 첫 작업 T13 에 기록한 지연의 시작 하한(start_floor)을
    Plan 시작 + 근무일 3 으로 → T13~T19·K13~K19 만 3근무일 밀린다. 토공·기초·지하는 Plan 그대로(preflight P4)."""
    cal = WorkCalendar(s.calendar)
    floor = cal.shift(run(s).rows[MANY_SLIP_AT].es, MANY_SLIP_DAYS)
    acts = tuple(replace(a, start_floor=floor) if a.id == MANY_SLIP_AT else a for a in s.activities)
    return replace(s, data_date=START, activities=acts)


def many(session) -> int:
    """마일스톤 19개(MANY 이상). 기한 마일스톤 여섯 = 마일스톤 기한 다섯 + 준공 기한:
    K13·K14 = Plan 날짜(지연 전망 +3) · K15 = 예측 + 근무일 5(여유 부족) · K02·K07 = 예측 + 근무일 20
    (기한 내) · 준공 기한 = K19 예측 + 근무일 30. 위험한 묶음은 골조·외장 둘뿐, 토공·기초·지하는 위험 없음."""
    plan = many_base()
    now = many_slipped(plan)
    cal = WorkCalendar(plan.calendar)
    planned, current = run(plan).rows, run(now).rows

    def after(i: str, n: int) -> str:
        return cal.shift(current[i].ef, n).isoformat()

    conditions = [
        cond("milestone_by", planned["K13"].ef.isoformat(), "K13"),
        cond("milestone_by", planned["K14"].ef.isoformat(), "K14"),
        cond("milestone_by", after("K15", 5), "K15"),
        cond("milestone_by", after("K02", 20), "K02"),
        cond("milestone_by", after("K07", 20), "K07"),
        cond("finish_by", after("K19", 30)),
    ]
    sid = store(session, plan, conditions, slip=False)
    save_now(session, sid, now, conditions)
    return sid


def delay(session, sid: int, activity_id: str, days: int, cause: str, day: date, status: str = "reflected") -> None:
    """지연 기록 한 줄(store.delays.create)을 넣고 commit 한다(API 는 다른 세션으로 읽는다)."""
    delays.create(session, schedule_id=sid, activity_id=activity_id, start_date=day, days=days, cause=cause,
                  responsibility="undecided", daily_cost=None, evidence="", source="user", created_by="시험",
                  status=status)
    session.commit()
