"""개발 콘솔 하네스 H-MS-01: 마일스톤 읽기(milestones.service.read)가 날짜 조건 건 줄만 기한 마일스톤으로 세는지 임시 DB 에서 시험한다."""

from dataclasses import replace
from datetime import date
from typing import Any

from app.core.calendar import WorkCalendar
from app.core.model import Activity, CalendarSpec, Relation, Schedule, WbsNode
from app.programs.devconsole.harness_db import temp_session
from app.programs.devconsole.harness_live import Run
from app.programs.milestones import service
from app.store.schedules import create_schedule, get_record
from app.store.schedules import run as cpm_run
from app.store.versions import save_new_version

RULE: dict[str, Any] = {
    "id": "H-MS-01", "group": "마일스톤", "area": "계산",
    "title": "기한이 없는 날짜는 기한 마일스톤으로 세지 않고, 사유는 자료의 사실만",
    "description": "진도율 창의 마일스톤 추적·PDF·엑셀·에이전트 도구는 한 함수(milestones.service.read)의 결과만 쓴다. "
                   "날짜 조건(완료 기한·마일스톤 기한·시작 지정일)이 걸린 마일스톤만 기한 마일스톤으로 세고, 나머지는 「Plan」과 비교한다. "
                   "사유는 반영된 지연 사건과 Plan 대비 일수뿐 — LLM 을 부르지 않는다.",
    "code": "app/programs/milestones/service.py · promises.py · why.py",
    "mode": "코드가 계산 — LLM 없음",
    "feedback_sample": '{"promises": 1, "plan_rows": 2, "headline": "남은 기한 마일스톤 1개 중 0개 기한 내 전망", "reason": "골조 공사 종료가 Plan 보다 3일 늦음"}',
}

START = date(2027, 3, 1)
CAL = CalendarSpec(days_per_week=5)


def _plan() -> Schedule:
    """A 기초 → B 골조 → C 마감, 종료 마일스톤 M1(A)·M2(B)·M3(C·M1·M2) — M3 만 후행 없음."""
    return Schedule(
        start=START, calendar=CAL,
        wbs=(WbsNode("1", "기초", None), WbsNode("2", "골조", None), WbsNode("3", "마감", None)),
        activities=(
            Activity("A", "기초 공사", "task", "1", 5), Activity("B", "골조 공사", "task", "2", 10),
            Activity("C", "마감 공사", "task", "3", 5), Activity("M1", "기초 완료", "finish_ms", "1", 0),
            Activity("M2", "골조 완료", "finish_ms", "2", 0), Activity("M3", "준공", "finish_ms", "3", 0),
        ),
        relations=(Relation("A", "B"), Relation("B", "C"), Relation("A", "M1"), Relation("B", "M2"),
                   Relation("C", "M3"), Relation("M1", "M3"), Relation("M2", "M3")),
    )


def _slipped(plan: Schedule) -> Schedule:
    """Data Date 3/3 · A 실적 시작 3/1 · 진도 0.2 · 남은 6일 → 끝이 Plan 보다 3일 늦다."""
    acts = tuple(replace(a, actual_start=START, progress=0.2, rd=6) if a.id == "A" else a for a in plan.activities)
    return replace(plan, data_date=date(2027, 3, 3), activities=acts)


def run(cfg: dict) -> Run:
    plan = _plan()
    due = WorkCalendar(CAL).shift(cpm_run(plan).rows["M2"].ef, 1).isoformat()  # M2 의 Plan 날짜 + 1근무일
    conditions = [{"id": "in.milestone_by.M2", "layer": "input", "kind": "milestone_by",
                   "params": {"activity_id": "M2", "date": due}, "text": "마일스톤 기한", "source": "프롬프트", "enabled": True}]
    with temp_session(cfg) as (s, _admin):
        sid = create_schedule(s, name="하네스 마일스톤", domain="construction", level="L3", schedule=plan,
                              conditions=conditions, by_kind="agent", by_name="하네스", note="하네스 시험")
        save_new_version(s, sid, _slipped(plan), conditions, by_kind="user", by_name="하네스", note="실적",
                         changes=[], base_version=get_record(s, sid).current_version, plan_change=False)
        out = service.read(s, sid)
    reason = next(r.reason for r in out.rows if r.id == "M2")
    fb = {"rule_id": RULE["id"], "promises": out.summary.total, "plan_rows": sum(r.kind == "plan" for r in out.rows),
          "headline": out.summary.headline, "reason": reason, "llm_requests": 0}
    held = fb["promises"] == 1 and fb["plan_rows"] == 2 and reason.endswith("늦음")
    return (f"임시 DB 에 작업 A→B→C·종료 마일스톤 M1~M3 일정을 Plan → 실적(3일 밀림) 두 버전으로 저장하고 M2 에만 마일스톤 기한"
            f"({due}) → milestones.service.read 실실행(LLM 없음)"), fb, held
