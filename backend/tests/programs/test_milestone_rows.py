"""마일스톤 추적의 줄 셈: 기한 정하기(promises) · 기한 대비·상태·글·잔여일·차례(rows).

주 5일 달력(공휴일 없음), 기준일 2027-03-03(수). 막대는 손으로 만든다.
"""

from dataclasses import replace
from datetime import date

import pytest

from app.core.calendar import WorkCalendar
from app.core.model import CalendarSpec
from app.core.progress import Bar
from app.harness.assemble import assemble_all
from app.harness.conditions import Condition
from app.programs.milestones.promises import Promise, kind_label, promises
from app.programs.milestones.rows import (
    deadline_delta_text,
    line,
    ordered,
    plan_delta_text,
    status_text,
)

CAL = WorkCalendar(CalendarSpec(days_per_week=5))
DATA_DATE = date(2027, 3, 3)


def D(month: int, day: int) -> date:
    return date(2027, month, day)


def ms(i: str, plan: date | None, now: date, *, kind: str = "finish_ms", done: date | None = None) -> Bar:
    """기간 0 막대(task 도 같은 꼴로 만든다). plan = Plan 날짜(없으면 None), now = 지금 날짜, done = 실적 종료."""
    return Bar(id=i, kind=kind, wbs="1", weight=0.0, plan_start=plan, plan_finish=plan, start=now, finish=now,
               actual_start=done, actual_finish=done, progress=1.0 if done else 0.0, tags=())


def rel(pred: str, succ: str) -> dict:
    return {"pred": pred, "succ": succ, "type": "FS", "lag": 0}


BARS = [
    ms("M1", D(3, 5), D(3, 10)),   # 기초 완료
    ms("M2", D(3, 19), D(3, 24)),  # 골조 완료
    ms("M3", D(3, 26), D(3, 31)),  # 준공
    ms("B", D(3, 19), D(3, 24), kind="task"),
]
RELS = [rel("M1", "M3"), rel("M2", "M3")]

FB = Condition("in.finish_by", "input", "finish_by", {"date": "2027-04-09"}, "준공 기한", "프롬프트")
MB = Condition("in.ms.M2", "input", "milestone_by", {"activity_id": "M2", "date": "2027-03-22"}, "골조 기한", "프롬프트")


def test_only_conditioned_milestones_are_promises():
    p = promises(BARS, RELS, assemble_all([FB, MB]))
    assert (p["M1"].kind, p["M1"].date) == ("plan", date(2027, 3, 5))
    assert (p["M2"].kind, p["M2"].date, p["M2"].condition_id) == ("milestone_by", date(2027, 3, 22), "in.ms.M2")
    assert (p["M3"].kind, p["M3"].date) == ("finish_by", date(2027, 4, 9))
    assert p["M1"].condition_id is None and p["M3"].condition_id == "in.finish_by"
    assert set(p) == {"M1", "M2", "M3"}  # 마일스톤만 열쇠


def test_finish_by_needs_a_terminal_finish_milestone():
    p = promises(BARS, [*RELS, rel("M3", "M1")], assemble_all([FB]))
    assert [x.kind for x in p.values()] == ["plan", "plan", "plan"]


def test_finish_by_skips_a_terminal_start_milestone_and_a_predecessor():
    """후행 없는 start_ms · 어느 관계의 pred 인 finish_ms(M1·M2)는 준공 기한을 받지 않는다."""
    s = ms("S", D(3, 1), D(3, 1), kind="start_ms")
    p = promises([s, *BARS], RELS, assemble_all([FB]))
    assert {i: x.kind for i, x in p.items()} == {"S": "plan", "M1": "plan", "M2": "plan", "M3": "finish_by"}


def test_earliest_condition_wins_and_ties_go_to_finish_by():
    early = Condition("in.ms.M3", "input", "milestone_by", {"activity_id": "M3", "date": "2027-04-02"}, "준공 앞당김", "프롬프트")
    p = promises(BARS, RELS, assemble_all([FB, early]))
    assert (p["M3"].kind, p["M3"].date, p["M3"].condition_id) == ("milestone_by", date(2027, 4, 2), "in.ms.M3")
    same = replace(early, params={"activity_id": "M3", "date": "2027-04-09"})
    p = promises(BARS, RELS, assemble_all([same, FB]))
    assert (p["M3"].kind, p["M3"].date) == ("finish_by", date(2027, 4, 9))


def test_start_on_counts_only_on_a_milestone():
    s = ms("S", D(3, 1), D(3, 1), kind="start_ms")
    on_s = Condition("in.on.S", "input", "start_on", {"activity_id": "S", "date": "2027-03-01"}, "착공일", "프롬프트")
    on_b = Condition("in.on.B", "input", "start_on", {"activity_id": "B", "date": "2027-03-08"}, "B 시작", "프롬프트")
    p = promises([s, *BARS], RELS, assemble_all([on_s, on_b]))
    assert (p["S"].kind, p["S"].date, p["S"].condition_id) == ("start_on", date(2027, 3, 1), "in.on.S")
    assert "B" not in p


@pytest.mark.parametrize("bad", [replace(MB, enabled=False), replace(MB, params={"activity_id": "ZZ", "date": "2027-03-22"}),
                                 replace(MB, params={"activity_id": "B", "date": "2027-03-22"}), replace(MB, params={"activity_id": "M2"})])
def test_unusable_conditions_fall_back_to_the_plan(bad):
    assert promises(BARS, RELS, assemble_all([bad]))["M2"].kind == "plan"


def test_duplicated_condition_counts_only_the_last():
    """같은 id 가 뒤에 다시 있으면 앞의 것은 켜진 채로 남지만(assemble) 세지 않는다."""
    first = replace(MB, params={"activity_id": "M2", "date": "2027-03-15"})
    p = promises(BARS, RELS, assemble_all([first, MB]))
    assert (p["M2"].kind, p["M2"].date) == ("milestone_by", date(2027, 3, 22))


def test_overridden_condition_is_not_counted():
    domain = Condition("d.ms.M2", "domain", "milestone_by", {"activity_id": "M2", "date": "2027-03-15"}, "분야 골조", "분야")
    p = promises(BARS, RELS, assemble_all([domain, MB]))
    assert (p["M2"].date, p["M2"].condition_id) == (date(2027, 3, 22), "in.ms.M2")


def _line(kind, promise, now, done):
    p = Promise(kind, promise, None if kind == "plan" else "c1")
    return line(ms("X", promise if kind == "plan" else D(3, 1), now, done=done), p, CAL, DATA_DATE)


# R1: 「여유 부족」은 기한(날짜 조건)에만. Plan 줄은 ≤ 0 이면 「계획 내」.
# 마일스톤 위젯 Task 2: 상태 글을 실무 용어로(용어 표 23~27) — 기대 글만 바뀌고 상태·일수는 그대로
@pytest.mark.parametrize(("kind", "promise", "now", "done", "delta", "status", "text"), [
    ("milestone_by", D(3, 22), D(3, 24), None, 2, "late", "지연 전망 · 2일"),
    ("milestone_by", D(4, 9), D(3, 31), None, -7, "tight", "여유 부족 · 7일"),
    ("milestone_by", D(4, 12), D(3, 31), None, -8, "ok", "기한 내"),
    ("milestone_by", D(3, 31), D(3, 31), None, 0, "tight", "여유 부족 · 0일"),
    ("milestone_by", D(3, 5), D(3, 5), D(3, 5), 0, "done", "완료 · 기한 당일"),
    ("milestone_by", D(3, 5), D(3, 10), D(3, 10), 3, "done", "완료 · 3일 지연"),
    ("milestone_by", D(3, 5), D(3, 3), D(3, 3), -2, "done", "완료 · 2일 앞섬"),
    ("plan", None, D(3, 10), None, None, "planned", "Plan 없음"),
    ("plan", None, D(3, 3), D(3, 3), None, "done", "완료"),
    ("milestone_by", D(3, 5), D(3, 6), D(3, 6), 0, "done", "완료 · 기한 당일"),  # 금요일 기한 · 토요일 실적
    ("plan", D(3, 31), D(3, 31), None, 0, "ok", "계획 내"),
    ("plan", D(4, 9), D(3, 31), None, -7, "ok", "계획 내"),
    ("plan", D(3, 5), D(3, 10), None, 3, "late", "지연 전망 · 3일"),
    # R3: 「기한 당일」은 기한 줄에만. 끝난 Plan 줄은 「Plan 대로」(지연·앞섬 글은 같다)
    ("plan", D(3, 5), D(3, 5), D(3, 5), 0, "done", "완료 · Plan 대로"),
    ("plan", D(3, 5), D(3, 10), D(3, 10), 3, "done", "완료 · 3일 지연"),
    ("plan", D(3, 5), D(3, 3), D(3, 3), -2, "done", "완료 · 2일 앞섬"),
])
def test_delta_status_and_text(kind, promise, now, done, delta, status, text):
    m = _line(kind, promise, now, done)
    assert (m.delta, m.status, status_text(m)) == (delta, status, text)
    assert m.done == (done is not None)


def test_days_left_counts_calendar_days_from_the_data_date():
    assert _line("milestone_by", D(3, 22), D(3, 24), None).days_left == 19
    assert _line("milestone_by", D(3, 5), D(3, 3), D(3, 3)).days_left is None
    assert _line("plan", None, D(3, 10), None).days_left is None


@pytest.mark.parametrize(("promise", "now", "done", "kind", "text"), [
    (D(3, 22), D(3, 24), None, "milestone_by", "지연 전망 · 2일"), (D(4, 9), D(3, 31), None, "finish_by", "여유 부족 · 7일"),
    (D(4, 12), D(3, 31), None, "finish_by", "기한 내"), (D(3, 31), D(3, 31), None, "plan", "계획 내"),
    (D(3, 5), D(3, 5), D(3, 5), "milestone_by", "완료 · 기한 당일"), (D(3, 5), D(3, 5), D(3, 5), "plan", "완료 · Plan 대로"),
    (D(3, 5), D(3, 10), D(3, 10), "plan", "완료 · 3일 지연"), (D(3, 10), D(3, 5), D(3, 5), "milestone_by", "완료 · 3일 앞섬"),
    (None, D(3, 5), D(3, 5), "plan", "완료"), (None, D(3, 5), None, "plan", "Plan 없음")])
def test_status_text(promise, now, done, kind, text):
    assert status_text(_line(kind, promise, now, done)) == text


def test_days_left_is_none_without_a_deadline():
    """잔여일은 기한까지 남은 달력일 — 기한 없는 줄은 Plan 까지의 날수를 주지 않는다(설계 4절)."""
    assert _line("plan", D(3, 31), D(3, 31), None).days_left is None
    assert _line("plan", D(3, 5), D(3, 10), None).days_left is None
    assert _line("finish_by", D(4, 9), D(3, 31), None).days_left == 37
    assert _line("milestone_by", D(3, 22), D(3, 24), None).days_left == 19


@pytest.mark.parametrize(("label", "want"), [("준공 기한", "준공 기한"), ("납기", "납기"), ("", "완료 기한")])
def test_kind_label_follows_the_domain(label, want):  # Review Focus 3
    assert kind_label("finish_by", label) == want
    assert [kind_label(k, label) for k in ("milestone_by", "start_on", "plan")] == ["마일스톤 기한", "시작 지정일", "Plan"]


def test_order_puts_the_latest_first():
    def made(i, kind, promise, now, done=None):
        p = Promise(kind, promise, None if kind == "plan" else f"c.{i}")
        return line(ms(i, promise if kind == "plan" else D(3, 1), now, done=done), p, CAL, DATA_DATE)

    lines = [
        made("done", "milestone_by", D(3, 5), D(3, 3), D(3, 3)),
        made("ok412", "milestone_by", D(4, 12), D(3, 31)),
        made("planned", "plan", None, D(3, 15)),
        made("tight7", "milestone_by", D(4, 9), D(3, 31)),
        made("late2", "milestone_by", D(3, 22), D(3, 24)),
        made("ok_plan0", "plan", D(3, 31), D(3, 31)),  # R1: Plan delta 0 → 계획 내(기한 순)
        made("tight0", "finish_by", D(3, 31), D(3, 31)),
        made("late3", "milestone_by", D(3, 5), D(3, 10)),
    ]
    assert [m.status for m in lines] == ["done", "ok", "planned", "tight", "late", "ok", "tight", "late"]
    assert [m.bar.id for m in ordered(lines)] == [
        "late3", "late2", "tight0", "tight7", "ok_plan0", "ok412", "planned", "done"
    ]


# 차이 글(설계 4절): 기한 대비는 초과/여유, Plan 대비는 지연/앞섬 — 값이 없으면 None(화면이 「—」로 그린다)
@pytest.mark.parametrize(("d", "text"), [(3, "+3일 초과"), (-7, "여유 7일"), (0, "당일"), (None, None)])
def test_deadline_delta_text(d, text):
    assert deadline_delta_text(d) == text


@pytest.mark.parametrize(("d", "text"), [(3, "+3일 지연"), (-2, "2일 앞섬"), (0, "0일"), (None, None)])
def test_plan_delta_text(d, text):
    assert plan_delta_text(d) == text


def test_line_carries_the_plan_delta():
    """Plan 대비는 막대의 Plan 종료와 견준다 — 기한 줄이어도 기한이 아니라 Plan 과."""
    m = line(ms("X", D(3, 19), D(3, 24)), Promise("milestone_by", D(3, 22), "c1"), CAL, DATA_DATE)
    assert (m.delta, m.plan_delta) == (2, 3)
    assert line(ms("Y", None, D(3, 24)), Promise("plan", None, None), CAL, DATA_DATE).plan_delta is None
