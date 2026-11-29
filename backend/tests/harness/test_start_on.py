"""조건 start_on(시작 못 박기): 형식, 조립(SNET), 점검(늦으면 위반), 겨루기, 승인 요약의 값."""

from datetime import date

import pytest

from app.agent import approval
from app.core.cpm import CpmResult, compute
from app.core.model import Constraint, Relation, Schedule
from app.domains.loader import PARAM_KEYS
from app.harness.assemble import apply_to_schedule, assemble, prepare_stored
from app.harness.checks import Violation, check
from app.harness.conditions import DATE_RANGE_MESSAGE, Condition, validate_params
from tests.schedules import make, task

RELS = [Relation("A", "B"), Relation("B", "C")]


def start_on(aid: str, day: date, cid: str | None = None) -> Condition:
    params = {"activity_id": aid, "date": day.isoformat()}
    return Condition(cid or f"in.start_on.{aid}", "input", "start_on", params, f"{aid} 시작 못 박기", "초안 검토")


def run(s: Schedule, stored: list[dict]) -> CpmResult:
    """화면과 같은 길: 저장된 조건을 넣고 계산한다."""
    return compute(prepare_stored(s, stored))


def constraint_of(s: Schedule, aid: str) -> Constraint | None:
    return next(a.constraint for a in s.activities if a.id == aid)


@pytest.fixture
def s():
    """A(3일) → B(2일) → C(2일). A 03.01~03.03(수), B 03.04~03.05(금), C 03.08~03.09."""
    return make([task("A", 3), task("B", 2), task("C", 2)], RELS)


def test_waits_until_pinned_day_and_pushes_successors(s):
    day = date(2027, 3, 10)  # A 종료(03.03)보다 5 근무일 뒤
    base = run(s, [])
    cpm = run(s, [start_on("B", day).to_dict()])
    assert cpm.rows["B"].es == day and cpm.rows["C"].es > base.rows["C"].es
    assert check(s, [start_on("B", day)]).violations == []


def test_violation_when_predecessor_ends_later(s):
    early = date(2027, 3, 1)  # B 는 A 가 끝난 뒤 03.04 에야 시작한다
    v = check(s, [start_on("B", early)]).violations
    assert [x.condition_id for x in v] == ["in.start_on.B"] and v[0].amount == 3 and "3일 늦습니다" in v[0].message
    assert v == [Violation("in.start_on.B", "B 시작이 못 박은 날보다 3일 늦습니다.", ("B",), 3)]


def test_holiday_pin_moves_to_next_workday_without_violation(s):
    saturday = date(2027, 3, 6)
    assert run(s, [start_on("B", saturday).to_dict()]).rows["B"].es == date(2027, 3, 8)
    report = check(s, [start_on("B", saturday)])
    assert report.violations == [] and report.passed == ["in.start_on.B"]


def test_late_days_after_a_holiday_pin_count_from_the_next_workday():
    """토요일(03.06)에 못 박았는데 앞 작업 때문에 화요일(03.09)에 시작 → 월요일부터 세어 1일."""
    s = make([task("A", 6), task("B", 2)], [Relation("A", "B")])
    v = check(s, [start_on("B", date(2027, 3, 6))]).violations
    assert [(x.amount, x.message) for x in v] == [(1, "B 시작이 못 박은 날보다 1일 늦습니다.")]


def test_later_of_existing_snet_and_pin():
    later, sooner = Constraint("SNET", date(2027, 3, 15)), Constraint("SNET", date(2027, 3, 8))
    pin = start_on("B", date(2027, 3, 10))
    kept = make([task("A", 3), task("B", 2, constraint=later), task("C", 2)], RELS)
    assert constraint_of(apply_to_schedule(kept, [pin]), "B") == later
    assert run(kept, [pin.to_dict()]).rows["B"].es == date(2027, 3, 15)
    moved = apply_to_schedule(make([task("A", 3), task("B", 2, constraint=sooner), task("C", 2)], RELS), [pin])
    assert constraint_of(moved, "B") == Constraint("SNET", date(2027, 3, 10))
    assert [constraint_of(moved, i) for i in ("A", "C")] == [None, None]


def test_fnlt_activity_is_checked_but_not_constrained():
    fnlt = Constraint("FNLT", date(2027, 3, 31))
    s = make([task("A", 3), task("B", 2, constraint=fnlt), task("C", 2)], RELS)
    pin = start_on("B", date(2027, 3, 10))
    assert constraint_of(apply_to_schedule(s, [pin]), "B") == fnlt
    assert run(s, [pin.to_dict()]).rows["B"].es == date(2027, 3, 4)  # 계산에 들어가지 않는다
    v = check(s, [start_on("B", date(2027, 3, 1))]).violations
    assert [(x.condition_id, x.amount) for x in v] == [("in.start_on.B", 3)]


def test_applying_twice_changes_nothing_more(s):
    once = apply_to_schedule(s, [start_on("B", date(2027, 3, 10))])
    assert apply_to_schedule(once, [start_on("B", date(2027, 3, 10))]) == once


def test_format():
    assert validate_params("start_on", {"activity_id": "B"}) == "'date' 칸이 없습니다."
    assert validate_params("start_on", {"date": "2027-03-10"}) == "'activity_id' 칸이 없습니다."
    assert validate_params("start_on", {"activity_id": "B", "date": "2500-01-01"}) == DATE_RANGE_MESSAGE
    assert validate_params("start_on", {"activity_id": "B", "date": "2027-03-10"}) is None
    assert start_on("B", date(2027, 3, 10)).checkable


def test_unknown_activity(s):
    pin = start_on("X", date(2027, 3, 10))
    assert apply_to_schedule(s, [pin]) == s
    assert check(s, [pin]).violations == [Violation("in.start_on.X", "없는 액티비티를 가리킵니다.", (), None)]


def test_domain_pack_keys_match():
    assert PARAM_KEYS["start_on"] == frozenset({"activity_id", "date"})


def test_pins_of_the_same_activity_compete_and_others_do_not():
    first, second = start_on("B", date(2027, 3, 10), "p1"), start_on("B", date(2027, 3, 12), "p2")
    other = start_on("C", date(2027, 3, 20), "p3")
    finish = Condition("m", "input", "milestone_by", {"activity_id": "B", "date": "2027-03-31"}, "", "초안 검토")
    out = {c.id: (c.enabled, c.overridden_by) for c in assemble([], [], [first, second, other, finish])}
    assert out["p1"] == (False, "p2")
    assert out["p2"] == out["p3"] == out["m"] == (True, None)


def test_value_in_the_approval_summary(s):
    assert approval._value(start_on("B", date(2027, 3, 10)), s) == "B 2027-03-10 시작"
