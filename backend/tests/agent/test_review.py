"""초안 검토 계산(apply_review): 작업 빼기·앞뒤 잇기·시작/종료 못 박기."""

from datetime import date
from itertools import pairwise

import pytest

from app.agent.import_proposals import settle_proposals
from app.agent.review import (
    ActivityProposal,
    Applied,
    Edits,
    Proposals,
    ReviewError,
    apply_review,
    draft_pins,
    edit_counts,
    proposal_counts,
    read_proposals,
)
from app.core.calendar import WorkCalendar
from app.core.model import Activity, Constraint, Relation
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
    assert out.notes == ["「작업 X」 작업을 빼고 앞·뒤 작업을 바로 이었습니다."]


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
    assert out.notes[-1] == "「작업 X」 작업을 가리키던 조건 1개도 뺐습니다."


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


# ── 제안(가져온 초안): 선후 관계는 켜진 채, 빠진 작업은 꺼진 채 ─────────────────────────────────────

P1 = ActivityProposal(id="P1", name="사용승인 검사", wbs="1", od=5, after="B", before="C", reason="법정 절차")


def imported():
    """표 파일에서 가져온 꼴: A(3) 3/1~3/3 · B(2) 3/8 시작 고정 → C(2) · D(2) 3/15 시작 고정. 선행 없는 B·D 가 후보."""
    acts = [task("A", 3), task("B", 2, constraint=Constraint("SNET", date(2027, 3, 8))), task("C", 2),
            task("D", 2, constraint=Constraint("SNET", date(2027, 3, 15)))]
    return make(acts, [Relation("B", "C")])


def link(pred: str, succ: str) -> dict:
    return {"pred": pred, "succ": succ, "type": "FS", "reason": "앞 작업 뒤"}


def proposals_of(s, promised: bool = False) -> Proposals:
    got = settle_proposals(s, [], ["B", "D"], promised, {"relations": [link("A", "B"), link("C", "D")], "activities": []})
    return got.model_copy(update={"activities": [P1]})


def dates(out: Applied) -> dict[str, tuple[date, date]]:
    cpm = run(out.schedule, [c.to_dict() for c in out.conditions])
    return {i: (r.es, r.ef) for i, r in cpm.rows.items()}


def constraint_of(out: Applied, aid: str):
    return next(a.constraint for a in out.schedule.activities if a.id == aid)


@pytest.fixture
def imp():
    return imported()


@pytest.fixture
def p(imp):
    got = proposals_of(imp)
    assert [(x.id, x.pred, x.succ) for x in got.relations] == [("r1", "A", "B"), ("r2", "C", "D")]
    return got


def test_relations_are_on_by_default_and_dates_stay(imp, p):
    out = apply_review(imp, [], Edits(), p)
    assert {(r.pred, r.succ) for r in out.schedule.relations} == {("B", "C"), ("A", "B"), ("C", "D")}
    assert constraint_of(out, "B") is None and constraint_of(out, "D") is None
    assert dates(out) == dates(Applied(imp, [], []))


def test_relation_turned_off_keeps_the_start_hold(imp, p):
    out = apply_review(imp, [], Edits(relations_off=["r1"]), p)
    assert ("A", "B") not in {(r.pred, r.succ) for r in out.schedule.relations}
    assert constraint_of(out, "B") == Constraint("SNET", date(2027, 3, 8)) and constraint_of(out, "D") is None
    assert dates(out) == dates(Applied(imp, [], []))


def test_promised_snet_is_not_released(imp):
    p = proposals_of(imp, promised=True)
    out = apply_review(imp, [], Edits(), p)
    assert ("A", "B") in {(r.pred, r.succ) for r in out.schedule.relations}
    assert constraint_of(out, "B") == Constraint("SNET", date(2027, 3, 8))
    assert dates(out) == dates(Applied(imp, [], []))


def test_activity_turned_on_is_inserted_between(imp, p):
    before = dates(apply_review(imp, [], Edits(), p))
    out = apply_review(imp, [], Edits(activities_on=["P1"]), p)
    p1 = next(a for a in out.schedule.activities if a.id == "P1")
    assert (p1.name, p1.kind, p1.wbs, p1.od) == ("사용승인 검사", "task", "1", 5)
    assert {("B", "P1", "FS", 0), ("P1", "C", "FS", 0)} <= set(pairs(out))
    assert out.notes == ["제안한 「사용승인 검사」 작업을 넣었습니다."]
    after = dates(out)
    cal = WorkCalendar(imp.calendar)
    assert cal.workdays_between(before["D"][1], after["D"][1]) == 5  # 완료가 od 만큼 밀린다


def test_activity_off_again_is_the_original(imp, p):
    assert apply_review(imp, [], Edits(), p).schedule == apply_review(imp, [], Edits(activities_on=[]), p).schedule


def test_activity_next_to_a_removed_one_is_not_linked_on_that_side(imp, p):
    out = apply_review(imp, [], Edits(removed=["B"], activities_on=["P1"]), p)
    assert [(x, y) for x, y, *_ in pairs(out) if "P1" in (x, y)] == [("P1", "C")]


def test_activity_that_closes_a_cycle_is_refused(imp, p):
    back = P1.model_copy(update={"id": "P2", "name": "되돌이 작업", "after": "C", "before": "B"})
    with pytest.raises(ReviewError) as e:
        apply_review(imp, [], Edits(activities_on=["P2"]), p.model_copy(update={"activities": [P1, back]}))
    assert e.value.message == "제안한 「되돌이 작업」 작업을 넣으면 선후 관계가 고리가 되어 넣을 수 없습니다."


def test_relation_to_a_removed_activity_is_not_applied(imp, p):
    out = apply_review(imp, [], Edits(removed=["A"]), p)
    assert ("A", "B") not in {(r.pred, r.succ) for r in out.schedule.relations}
    assert constraint_of(out, "B") == Constraint("SNET", date(2027, 3, 8))
    kept = dates(Applied(imp, [], []))
    assert {i: d for i, d in dates(out).items()} == {i: d for i, d in kept.items() if i != "A"}


@pytest.mark.parametrize("edits, text", [
    (Edits(relations_off=["r9"]), "없는 제안입니다: r9"),
    (Edits(activities_on=["P9"]), "없는 제안입니다: P9"),
    (Edits(relations_off=["P1"]), "없는 제안입니다: P1"),  # 관계 칸에 작업 제안 id
])
def test_unknown_proposal_id(imp, p, edits, text):
    with pytest.raises(ReviewError) as e:
        apply_review(imp, [], edits, p)
    assert e.value.message == text


def test_proposal_ids_without_proposals_are_unknown(imp):
    with pytest.raises(ReviewError) as e:
        apply_review(imp, [], Edits(activities_on=["P1"]))
    assert e.value.message == "없는 제안입니다: P1"


def test_without_proposals_nothing_changes(s):
    cs = [pin("start_on", "B", date(2027, 3, 15))]
    assert apply_review(s, cs, Edits()) == Applied(s, list(cs), [])


def test_proposal_counts(imp, p):
    assert proposal_counts(p, Edits(relations_off=["r1"], activities_on=["P1"])) == (len(p.relations) - 1, 1)
    assert proposal_counts(p, Edits()) == (2, 0)
    assert proposal_counts(p, Edits(removed=["C"])) == (1, 0)  # 끝이 빠진 관계는 일정에 들어가지 않는다
    assert proposal_counts(None, Edits(activities_on=["P1"])) == (0, 0)


def test_stored_proposals_are_read(imp, p):
    assert read_proposals(p.model_dump(exclude={"failed", "partial"}), imp) == p


@pytest.mark.parametrize("broken", [
    None,
    "제안",
    {"relations": [{"id": "r1"}]},  # 칸이 빠졌다
    {"relations": [{"id": "r1", "pred": "A", "succ": "ZZ", "type": "FS", "lag": 0, "reason": ""}]},  # 없는 작업
    {"relations": [{"id": "r1", "pred": "A", "succ": "A", "type": "FS", "lag": 0, "reason": ""}]},
    {"relations": [{"id": "r1", "pred": "A", "succ": "B", "type": "FS", "lag": -1, "reason": ""}]},
    {"relations": [{"id": "r1", "pred": "A", "succ": "B", "type": "FS", "lag": 0, "reason": ""},
                   {"id": "r1", "pred": "C", "succ": "D", "type": "FS", "lag": 0, "reason": ""}]},  # 같은 id
    {"activities": [{**P1.model_dump(), "id": "A"}]},  # 초안 작업과 같은 id
    {"activities": [{**P1.model_dump(), "after": "ZZ"}]},
    {"activities": [{**P1.model_dump(), "after": None, "before": None}]},
    {"activities": [{**P1.model_dump(), "wbs": "9"}]},
    {"activities": [{**P1.model_dump(), "od": 0}]},
    {"relations": [{"id": "P1", "pred": "A", "succ": "B", "type": "FS", "lag": 0, "reason": ""}],
     "activities": [P1.model_dump()]},  # 관계·작업 제안의 id 가 겹친다
])
def test_malformed_stored_proposals_read_as_none(imp, broken):
    assert read_proposals(broken, imp) is None


# ── 고침 목록: 겹침·한도·id 길이 · 제안으로 넣은 작업 · 고리 글의 이름 ─────────────────────────────────

@pytest.mark.parametrize("edits, text", [
    (Edits(removed=["A", "A"]), "고침에 같은 id 가 두 번 있습니다 — 뺀 작업: A"),
    (Edits(removed=[f"X{i}" for i in range(6)]), "고침이 너무 많습니다 — 뺀 작업 6개(초안에 5개)"),
    (Edits(start_pins={f"X{i}": None for i in range(6)}), "고침이 너무 많습니다 — 시작 못 박기 6개(초안에 5개)"),
    (Edits(finish_pins={f"X{i}": None for i in range(6)}), "고침이 너무 많습니다 — 종료 못 박기 6개(초안에 5개)"),
    (Edits(removed=["A" * 65]), "id 는 64자까지입니다 — 뺀 작업"),
    (Edits(finish_pins={"B" * 65: None}), "id 는 64자까지입니다 — 종료 못 박기"),
])
def test_edit_lists_are_unique_and_bounded(s, edits, text):
    with pytest.raises(ReviewError) as e:
        apply_review(s, [], edits)
    assert e.value.message == text


@pytest.mark.parametrize("edits, text", [
    (Edits(relations_off=["r1", "r1"]), "고침에 같은 id 가 두 번 있습니다 — 끈 선후 관계 제안: r1"),
    (Edits(relations_off=["r1", "r2", "r3"]), "고침이 너무 많습니다 — 끈 선후 관계 제안 3개(초안에 2개)"),
    (Edits(activities_on=["P1", "P1"]), "고침이 너무 많습니다 — 켠 빠진 작업 제안 2개(초안에 1개)"),
    (Edits(activities_on=["P" * 65]), "id 는 64자까지입니다 — 켠 빠진 작업 제안"),
])
def test_proposal_lists_are_unique_and_bounded(imp, p, edits, text):
    with pytest.raises(ReviewError) as e:
        apply_review(imp, [], edits, p)
    assert e.value.message == text


def test_duplicate_activity_proposal_is_refused(imp, p):
    two = p.model_copy(update={"activities": [P1, P1.model_copy(update={"id": "P2"})]})
    with pytest.raises(ReviewError) as e:
        apply_review(imp, [], Edits(activities_on=["P2", "P2"]), two)
    assert e.value.message == "고침에 같은 id 가 두 번 있습니다 — 켠 빠진 작업 제안: P2"


@pytest.mark.parametrize("edits", [
    Edits(activities_on=["P1"], removed=["P1"]),
    Edits(activities_on=["P1"], start_pins={"P1": date(2027, 3, 15)}),
    Edits(activities_on=["P1"], finish_pins={"P1": None}),
])
def test_switched_on_proposed_activity_is_turned_off_in_the_band(imp, p, edits):
    with pytest.raises(ReviewError) as e:
        apply_review(imp, [], edits, p)
    assert e.value.message == "제안으로 넣은 작업은 위 제안 목록에서 끕니다: P1"


def test_proposed_activity_that_is_off_is_not_an_activity(imp, p):
    with pytest.raises(ReviewError) as e:
        apply_review(imp, [], Edits(removed=["P1"]), p)
    assert e.value.message == "없는 작업입니다: P1"


def test_cycle_message_folds_the_llm_name_to_one_short_line(imp, p):
    name = "되돌이\n작업  " + "가" * 40  # LLM 이 쓴 이름: 줄바꿈·겹친 빈칸·긴 글
    back = P1.model_copy(update={"id": "P2", "name": name, "after": "C", "before": "B"})
    with pytest.raises(ReviewError) as e:
        apply_review(imp, [], Edits(activities_on=["P2"]), p.model_copy(update={"activities": [P1, back]}))
    shown = ("되돌이 작업 " + "가" * 40)[:29] + "…"
    assert e.value.message == f"제안한 「{shown}」 작업을 넣으면 선후 관계가 고리가 되어 넣을 수 없습니다."
