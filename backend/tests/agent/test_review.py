"""초안 검토 계산(apply_review): 작업 빼기·앞뒤 잇기·시작/종료 못 박기."""

from datetime import date
from itertools import pairwise

import pytest

from app.agent.review import (
    Applied,
    Edits,
    ReviewError,
    apply_review,
    draft_pins,
    edit_counts,
)
from app.core.model import Activity, Relation
from app.harness.conditions import DATE_RANGE_MESSAGE, Condition
from app.store.schedules import run
from tests.schedules import make, task


def ms(i: str, kind: str) -> Activity:
    return Activity(id=i, name=f"마일스톤 {i}", kind=kind, wbs="1", od=0)


def chain(*ids: str) -> list[Relation]:
    return [Relation(p, s) for p, s in pairwise(ids)]


def pin(kind: str, aid: str, day: date, source: str = "생성 질문", layer: str = "input") -> Condition:
    params = {"activity_id": aid, "date": day.isoformat()}
    return Condition(f"in.{kind}.{aid}", layer, kind, params, f"{aid} 못 박기", source)


def pairs(out: Applied) -> list[tuple[str, str, str, int]]:
    return [(r.pred, r.succ, r.type, r.lag) for r in out.schedule.relations]


@pytest.fixture
def s():
    """START → A → B → C → FINISH."""
    acts = [ms("START", "start_ms"), task("A", 3), task("B", 2), task("C", 2), ms("FINISH", "finish_ms")]
    return make(acts, chain("START", "A", "B", "C", "FINISH"))


def test_remove_bridges_preds_to_succs():
    s = make([task("A", 3), task("X", 2), task("B", 2)], chain("A", "X", "B"))
    out = apply_review(s, [], Edits(removed=["X"]))
    assert pairs(out) == [("A", "B", "FS", 0)]
    assert [a.id for a in out.schedule.activities] == ["A", "B"]
    assert out.notes == ["「작업 X」을 빼고 앞·뒤 작업을 바로 이었습니다."]


def test_remove_two_adjacent():
    s = make([task("A", 3), task("X", 2), task("Y", 2), task("B", 2)], chain("A", "X", "Y", "B"))
    out = apply_review(s, [], Edits(removed=["X", "Y"]))
    assert pairs(out) == [("A", "B", "FS", 0)]
    assert len(out.notes) == 2


def test_remove_keeps_existing_relation():
    rels = [*chain("A", "X", "B"), Relation("A", "B", "SS", 1)]
    s = make([task("A", 3), task("X", 2), task("B", 2)], rels)
    out = apply_review(s, [], Edits(removed=["X"]))
    assert pairs(out) == [("A", "B", "SS", 1)]


def test_remove_drops_conditions_pointing_to_it():
    s = make([task("A", 3), task("X", 2), task("B", 2)], chain("A", "X", "B"))
    keep = pin("milestone_by", "B", date(2027, 3, 31))
    cs = [pin("milestone_by", "X", date(2027, 3, 20), layer="mine"), keep]
    out = apply_review(s, cs, Edits(removed=["X"]))
    assert out.conditions == [keep]
    assert out.notes[-1] == "「작업 X」을 가리키던 조건 1개도 뺐습니다."


def test_start_pin_adds_condition(s):
    out = apply_review(s, [], Edits(start_pins={"B": date(2027, 3, 15)}))
    c = out.conditions[-1]
    assert (c.id, c.kind, c.layer, c.source) == ("in.start_on.B", "start_on", "input", "초안 검토")
    assert c.params == {"activity_id": "B", "date": "2027-03-15"}
    assert c.text == "작업 B 2027-03-15 시작"
    assert out.schedule == s  # 제약 칸은 건드리지 않는다


def test_finish_pin_uses_milestone_by(s):
    out = apply_review(s, [], Edits(finish_pins={"B": date(2027, 3, 20)}))
    c = out.conditions[-1]
    assert (c.id, c.kind, c.layer, c.source) == ("in.milestone_by.B", "milestone_by", "input", "초안 검토")
    assert c.params == {"activity_id": "B", "date": "2027-03-20"}
    assert c.text == "작업 B 2027-03-20까지 끝"


def test_none_releases_generation_pin(s):
    cs = [pin("start_on", "B", date(2027, 3, 15))]
    assert apply_review(s, cs, Edits(start_pins={"B": None})).conditions == []


def test_changed_pin_replaces_draft_pin_and_same_pin_keeps_it(s):
    old = pin("start_on", "B", date(2027, 3, 15))
    out = apply_review(s, [old], Edits(start_pins={"B": date(2027, 3, 22)}))
    assert [(c.id, c.params["date"], c.source) for c in out.conditions] == [("in.start_on.B", "2027-03-22", "초안 검토")]
    assert apply_review(s, [old], Edits(start_pins={"B": date(2027, 3, 15)})).conditions == [old]


def test_draft_pins_reads_enabled_input_pins():
    cs = [
        pin("start_on", "A", date(2027, 3, 2)),
        pin("milestone_by", "B", date(2027, 3, 9)),
        pin("start_on", "C", date(2027, 3, 3), layer="mine"),
        Condition("in.start_on.D", "input", "start_on", {"activity_id": "D", "date": "2027-03-04"}, "", "x",
                  enabled=False),
    ]
    assert draft_pins(cs) == ({"A": date(2027, 3, 2)}, {"B": date(2027, 3, 9)})


def test_empty_edits_is_identity(s):
    cs = [pin("start_on", "B", date(2027, 3, 15)), pin("milestone_by", "C", date(2027, 3, 31))]
    assert apply_review(s, cs, Edits()) == Applied(s, list(cs), [])


def test_pin_on_removed_is_ignored(s):
    out = apply_review(s, [], Edits(removed=["B"], start_pins={"B": date(2027, 3, 15)},
                                    finish_pins={"B": date(2027, 3, 20)}))
    assert out.conditions == []


def test_milestones_take_both_pins(s):
    out = apply_review(s, [], Edits(start_pins={"FINISH": date(2027, 4, 1)}, finish_pins={"FINISH": date(2027, 4, 1)}))
    assert [c.id for c in out.conditions] == ["in.start_on.FINISH", "in.milestone_by.FINISH"]


@pytest.mark.parametrize("edits, text", [
    (Edits(removed=["ZZ"]), "없는 작업입니다: ZZ"),
    (Edits(start_pins={"ZZ": date(2027, 3, 15)}), "없는 작업입니다: ZZ"),
    (Edits(finish_pins={"ZZ": None}), "없는 작업입니다: ZZ"),
    (Edits(removed=["START"]), "시작·종료 마일스톤은 뺄 수 없습니다."),
    (Edits(removed=["A", "B", "C"]), "작업을 모두 뺄 수는 없습니다."),
    (Edits(start_pins={"B": date(1800, 1, 1)}), DATE_RANGE_MESSAGE),
    (Edits(finish_pins={"B": date(2200, 1, 1)}), DATE_RANGE_MESSAGE),
])
def test_refusals(s, edits, text):
    with pytest.raises(ReviewError) as e:
        apply_review(s, [], edits)
    assert e.value.message == text


def test_edits_refuse_unknown_fields():
    with pytest.raises(ValueError):
        Edits(removed=[], extra=1)


def test_result_computes(s):
    cs = [pin("milestone_by", "C", date(2027, 3, 31))]
    out = apply_review(s, cs, Edits(removed=["B"], start_pins={"C": date(2027, 3, 15)}))
    cpm = run(out.schedule, [c.to_dict() for c in out.conditions])
    assert cpm.rows["C"].es == date(2027, 3, 15)


def test_edit_counts():
    d = date(2027, 3, 15)
    assert edit_counts([], Edits(removed=["X", "X"], start_pins={"B": d}, finish_pins={"C": date(2027, 3, 31)})) == (1, 2)


@pytest.mark.parametrize("day, changed", [(date(2027, 3, 15), 0), (date(2027, 3, 22), 1), (None, 1)])
def test_edit_counts_compares_with_draft_pin(day, changed):
    cs = [pin("start_on", "B", date(2027, 3, 15))]
    assert edit_counts(cs, Edits(start_pins={"B": day})) == (0, changed)


def test_edit_counts_skips_none_on_unpinned_and_pins_on_removed():
    assert edit_counts([], Edits(finish_pins={"C": None})) == (0, 0)
    assert edit_counts([], Edits(removed=["X"], start_pins={"X": date(2027, 3, 15)})) == (1, 0)
