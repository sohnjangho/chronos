"""가져온 초안의 제안(Task 8): LLM 은 「어느 작업 뒤에 오는지·종류」와 빠진 작업만 내고, 간격(lag)은 코드가 날짜에서 세며
맞지 않는 제안은 버린다. 달력은 주 6일 + 삼일절. LLM 은 가짜(FakeLiner 대본) — 자료는 모두 가상(5층 사무동 신축 · 가상건설).
"""

import json
from dataclasses import replace
from datetime import date

import pytest

from app.agent import import_proposals
from app.agent.import_proposals import (
    CHUNK,
    MAX_ACTIVITY_PROPOSALS,
    PROPOSE_SCHEMA,
    chunks,
    lag_for,
    propose,
    settle_proposals,
)
from app.agent.review import Proposals, RelationProposal, accept_relations
from app.core.calendar import WorkCalendar
from app.core.cpm import CpmRow
from app.core.model import Activity, CalendarSpec, Constraint, Relation, WbsNode
from app.files.schedule_import import DATA_CLOSE, DATA_OPEN
from app.harness.checks import CheckReport
from app.store.drafts import create_draft, get_draft, review_of, set_proposals
from app.store.schedules import run
from tests.gen_doubles import reply, system_text, user_text
from tests.loop_doubles import FAIL
from tests.schedules import make, task

CAL6 = CalendarSpec(days_per_week=6, holidays=(date(2027, 3, 1),))
D = date.fromisoformat


def held(i: str, od: int, start: str, **k) -> Activity:
    """시작을 고정한 작업(표 파일의 「선행 없음 + 이 날 시작」)."""
    return task(i, od, constraint=Constraint("SNET", D(start)), **k)


def row(es: str, ef: str) -> CpmRow:
    return CpmRow(D(es), D(ef), D(es), D(ef), 0, 0, False)


def rel(pred: str, succ: str, type: str = "FS", reason: str = "앞 공정이 끝나야 합니다") -> dict:
    return {"pred": pred, "succ": succ, "type": type, "reason": reason}


def new(name: str = "양생", od: int = 3, after: str | None = "A", before: str | None = None, wbs: str = "1") -> dict:
    return {"name": name, "wbs": wbs, "od": od, "after": after, "before": before, "reason": "타설 뒤 양생이 보통 있습니다"}


def got(out: Proposals) -> list[tuple]:
    return [(x.pred, x.succ, x.type, x.lag) for x in out.relations]


def dates(cpm) -> dict:
    return {i: (r.es, r.ef) for i, r in cpm.rows.items()}


def four():
    """A 3.2~3.6 · B 3.8~3.10 · C 3.4~3.6 · D 3.4~3.8 — 모두 시작 고정."""
    return make([held("A", 5, "2027-03-02"), held("B", 3, "2027-03-08"), held("C", 3, "2027-03-04"),
                 held("D", 4, "2027-03-04")], cal=CAL6)


@pytest.mark.parametrize("type, pred, succ, lag", [
    ("FS", ("task", "2027-03-02", "2027-03-06"), ("task", "2027-03-08", "2027-03-10"), 0),     # 토 끝 → (일) → 월 시작
    ("FS", ("task", "2027-02-25", "2027-02-27"), ("task", "2027-03-02", "2027-03-04"), 0),     # 일요일 + 삼일절을 건넘
    ("FS", ("task", "2027-03-02", "2027-03-03"), ("task", "2027-03-06", "2027-03-08"), 2),
    ("SS", ("task", "2027-03-02", "2027-03-06"), ("task", "2027-03-08", "2027-03-10"), 5),
    ("FF", ("task", "2027-03-02", "2027-03-06"), ("task", "2027-03-04", "2027-03-09"), 2),
    ("FS", ("start_ms", "2027-03-02", "2027-03-02"), ("task", "2027-03-02", "2027-03-04"), 0),  # 아침 → 아침: 같은 날
])
def test_lag_for(type, pred, succ, lag):
    p = Activity("P", "선행", pred[0], "1", 0 if pred[0] != "task" else 3)
    s = Activity("S", "후행", succ[0], "1", 0 if succ[0] != "task" else 3)
    assert lag_for(WorkCalendar(CAL6), type, p, s, row(*pred[1:]), row(*succ[1:])) == lag


def test_accepting_every_proposal_keeps_every_date():
    s = four()
    base = run(s, [])
    out = settle_proposals(s, [], ["A", "B", "C", "D"], False,
                           {"relations": [rel("A", "B", "FS"), rel("A", "C", "SS"), rel("A", "D", "FF")], "activities": []})
    assert got(out) == [("A", "B", "FS", 0), ("A", "C", "SS", 2), ("A", "D", "FF", 1)] and out.discarded == 0
    assert [x.id for x in out.relations] == ["r1", "r2", "r3"] and all(x.release for x in out.relations)
    accepted = accept_relations(s, out.relations)
    assert dates(run(accepted, [])) == dates(base)
    assert all(a.constraint is None for a in accepted.activities if a.id in {x.succ for x in out.relations})
    assert next(a for a in accepted.activities if a.id == "A").constraint == Constraint("SNET", D("2027-03-02"))


def test_overlapping_fs_becomes_ss_with_the_start_gap():
    s = make([held("A", 7, "2027-03-02"), held("B", 3, "2027-03-05")], cal=CAL6)  # 선행 3.2~3.9, 후행 3.5 시작
    out = settle_proposals(s, [], ["A", "B"], False, {"relations": [rel("A", "B", "FS")], "activities": []})
    assert (out.relations[0].type, out.relations[0].lag, out.discarded) == ("SS", 3, 0)  # 3.2 → 3.5 근무일 3
    assert dates(run(accept_relations(s, out.relations), [])) == dates(run(s, []))


def odd():
    """A 3.8 · B 3.2 · C 3.10 · E 2028-09-01(시작 고정) · X(A 뒤 — 선행이 이미 있다)."""
    return make([held("A", 2, "2027-03-08"), held("B", 2, "2027-03-02"), held("C", 2, "2027-03-10"),
                 held("E", 2, "2028-09-01"), task("X", 2)], [Relation("A", "X")], cal=CAL6)


@pytest.mark.parametrize("raw, left, why", [
    ([rel("A", "B")], [], "후행이 선행보다 먼저 시작 — SS 로도 음수"),
    ([rel("B", "A"), rel("A", "B")], [("B", "A", "FS", 3)], "서로를 가리키는 둘 — 고리"),
    ([rel("Z", "A")], [], "없는 작업"),
    ([rel("A", "A")], [], "자기 자신"),
    ([rel("B", "X")], [], "선행이 이미 있는 후행 — held 아님"),
    ([rel("B", "A"), rel("B", "A", "SS")], [("B", "A", "FS", 3)], "같은 후행의 둘째"),
    ([rel("B", "E")], [], "간격이 MAX_LAG 를 넘음"),
    ([{"pred": "B", "succ": "A", "type": "SF", "reason": "x"}], [], "없는 종류"),
    (["B 다음 A"], [], "모양이 틀린 답"),
])
def test_unfit_relations_are_discarded_and_counted(raw, left, why):
    out = settle_proposals(odd(), [], ["A", "B", "C", "E"], False, {"relations": raw, "activities": []})
    assert got(out) == left and out.discarded == 1, why


def test_a_proposal_that_would_move_a_date_is_dropped(monkeypatch):
    """받아들였을 때 처음 계산과 날짜가 달라지는 제안은 버린다(간격 셈이 어긋난 경우의 안전망)."""
    monkeypatch.setattr(import_proposals, "lag_for", lambda cal, type, pred, succ, p, s: 9 if succ.id == "B" else 2)
    s = four()
    out = settle_proposals(s, [], ["A", "B", "C", "D"], False,
                           {"relations": [rel("A", "B"), rel("A", "C", "SS")], "activities": []})
    assert got(out) == [("A", "C", "SS", 2)] and out.discarded == 1 and out.relations[0].id == "r1"


def test_promised_starts_keep_their_snet():
    s = four()
    out = settle_proposals(s, [], ["A", "B", "C", "D"], True, {"relations": [rel("A", "B")], "activities": []})
    assert got(out) == [("A", "B", "FS", 0)] and out.relations[0].release is False
    accepted = accept_relations(s, out.relations)
    assert next(a for a in accepted.activities if a.id == "B").constraint == Constraint("SNET", D("2027-03-08"))
    assert Relation("A", "B", "FS", 0) in accepted.relations and dates(run(accepted, [])) == dates(run(s, []))


def test_reason_is_one_short_line():
    long = "앞 공정이\n끝나야 합니다. " + "아주 긴 까닭 " * 30
    out = settle_proposals(four(), [], ["B"], False, {"relations": [rel("A", "B", reason=long)], "activities": [
        {**new(name="양생\n" + "가" * 100), "reason": long}]})
    for text in (out.relations[0].reason, out.activities[0].reason, out.activities[0].name):
        assert "\n" not in text and len(text) <= 61


# ---- 판독한 초안(사진·PDF): 시작을 고정하지 않았다 — 간격은 원본 날짜에서, 받아들이면 원본 날짜로 간다 ----

def read_draft():
    """판독한 초안: 제약이 없어 A·B·C 모두 착공일(3.2)에 놓여 있다. 원본은 A 3.2 · B 3.8 · C 3.14(일요일 → 3.15)."""
    s = make([task("A", 5), task("B", 3), task("C", 2)], cal=CAL6)
    return s, {"A": "2027-03-02", "B": "2027-03-08", "C": "2027-03-14"}


def test_read_draft_lag_comes_from_the_original_dates():
    s, unpinned = read_draft()
    assert {r.es for r in run(s, []).rows.values()} == {D("2027-03-02")}
    out = settle_proposals(s, [], [], False, {"relations": [rel("A", "B"), rel("B", "C")], "activities": []},
                           unpinned=unpinned)
    assert got(out) == [("A", "B", "FS", 0), ("B", "C", "FS", 3)] and out.discarded == 0  # B 3.8~3.10 → C 3.15: 11·12·13
    after = run(accept_relations(s, out.relations), [])
    assert (after.rows["B"].es, after.rows["C"].es) == (D("2027-03-08"), D("2027-03-15"))
    assert all(a.constraint is None for a in accept_relations(s, out.relations).activities)


def test_read_draft_proposal_that_misses_the_original_start_is_dropped():
    """선행 A 가 원본 자리(3.4)에 있지 않아(제안이 없어 착공일 3.2 에 있다) B 가 원본 시작(3.10)에 놓이지 않는다 → 버린다."""
    s = make([task("Z", 1), task("A", 5), task("B", 3)], cal=CAL6)
    out = settle_proposals(s, [], [], False, {"relations": [rel("A", "B")], "activities": []},
                           unpinned={"Z": "2027-03-02", "A": "2027-03-04", "B": "2027-03-10"})
    assert out.relations == [] and out.discarded == 1


def test_read_draft_candidates_are_the_unpinned_only():
    s = make([task("A", 5), task("B", 3), task("X", 2)], [Relation("A", "X")], cal=CAL6)
    out = settle_proposals(s, [], [], False, {"relations": [rel("A", "X"), rel("A", "B")], "activities": []},
                           unpinned={"A": "2027-03-02", "B": "2027-03-08"})
    assert got(out) == [("A", "B", "FS", 0)] and out.discarded == 1


# ---- 빠진 작업 ----

def test_activity_proposals_are_checked():
    s = replace(four(), wbs=(WbsNode("1", "골조", None), WbsNode("2", "마감", None)),
                activities=(*four().activities, task("M", 2, wbs="2")))
    raw = [new(od=0), new(after="없음"), new(after=None, before=None), new(after="A", before="A"), new(name="  "),
           new(od=True), new(od=3651), "양생", new(name="양생", after="M", wbs="9"), new(name="먹매김", after=None, before="B")]
    out = settle_proposals(s, [], [], False, {"relations": [], "activities": raw})
    assert [(x.id, x.name, x.wbs, x.od, x.after, x.before) for x in out.activities] == [
        ("P1", "양생", "2", 3, "M", None), ("P2", "먹매김", "1", 3, None, "B")]
    assert out.discarded == 8


def test_odd_shaped_answers_are_discarded_not_raised():
    """LLM 답의 칸이 엉뚱한 꼴(목록·숫자·객체)이어도 예외 없이 버린다. 검토 칸의 unpinned 가 깨져 있어도 마찬가지."""
    raw = {"relations": [{"pred": ["A"], "succ": {"id": "B"}, "type": ["FS"], "reason": 3}, rel("A", "B")],
           "activities": [new(after=["A"]), new(after="A", before=7), {**new(), "wbs": ["1"], "reason": None}]}
    out = settle_proposals(four(), [], ["B"], False, raw, unpinned=["B"])
    assert got(out) == [("A", "B", "FS", 0)] and out.discarded == 3
    assert [(x.name, x.wbs, x.reason) for x in out.activities] == [("양생", "1", "")]
    assert settle_proposals(four(), [], ["B"], False, "관계 없음") == Proposals()


def test_new_activity_ids_do_not_collide_with_the_draft():
    s = make([task("P1", 2), task("A", 2)], cal=CAL6)
    out = settle_proposals(s, [], [], False, {"relations": [], "activities": [new(), new(name="먹매김")]})
    assert [x.id for x in out.activities] == ["P2", "P3"]


def test_at_most_ten_activity_proposals():
    out = settle_proposals(four(), [], [], False, {"relations": [], "activities": [new(name=f"작업 {i}") for i in range(13)]})
    assert len(out.activities) == MAX_ACTIVITY_PROPOSALS == 10 and out.discarded == 3


# ---- 묶음 ----

def many(*counts: int):
    acts = [task(f"{w}-{i}", 1, wbs=f"{w}.1") for w, n in enumerate(counts, start=1) for i in range(n)]
    return make(acts, cal=CAL6)


def test_chunks_split_by_top_wbs_over_300():
    assert CHUNK == 300
    assert [len(c) for c in chunks(many(200, 100))] == [300]
    assert [len(c) for c in chunks(many(200, 150))] == [200, 150]
    assert [len(c) for c in chunks(many(100, 100, 150, 20))] == [200, 170]
    assert [len(c) for c in chunks(many(50, 320))] == [50, 300, 20]
    assert [a.id for c in chunks(many(200, 150)) for a in c] == [a.id for a in many(200, 150).activities]


def test_schema_has_no_lag_or_dates():
    text = json.dumps(PROPOSE_SCHEMA)
    assert "lag" not in text and "start" not in text and "finish" not in text and "date" not in text
    relation = PROPOSE_SCHEMA["properties"]["relations"]["items"]
    assert set(relation["properties"]) == {"pred", "succ", "type", "reason"}
    assert relation["properties"]["type"]["enum"] == ["FS", "SS", "FF"]
    assert set(PROPOSE_SCHEMA["properties"]["activities"]["items"]["properties"]) == {
        "name", "wbs", "od", "after", "before", "reason"}


# ---- LLM 호출 ----

def draft_of(session, schedule, imported: dict):
    did = create_draft(session, chat_session_id=None, domain="construction", level="L2", schedule=schedule,
                       conditions=[], report=CheckReport([], [], []), assumptions=[],
                       imported={"read_by": "file", "method": "표에서 읽음", "held": [], "promised": False, "cells": {},
                                 "unpinned": {}, **imported})
    return get_draft(session, did)


async def test_propose_asks_once_and_settles_the_answer(ctx, llm, liner, session):
    s = replace(four(), activities=tuple(replace(a, name="<b>기초</b> 타설") if a.id == "A" else a
                                         for a in four().activities))
    draft = draft_of(session, s, {"held": ["A", "B", "C", "D"]})
    liner.push(reply({"relations": [rel("A", "B")], "activities": [new()]}))
    out = await propose(ctx, llm, draft)
    assert got(out) == [("A", "B", "FS", 0)] and [x.id for x in out.activities] == ["P1"] and out.failed is False
    assert len(liner.bodies) == 1
    assert liner.bodies[0]["response_format"]["json_schema"]["schema"] == PROPOSE_SCHEMA
    assert liner.bodies[0]["max_tokens"] == 16000  # hard 의 기본 한도 그대로(작업 300개 묶음의 답이 잘리지 않게)
    text = user_text(liner, 0)
    block = text.split(DATA_OPEN)[-1].split(DATA_CLOSE)[0]  # 안내 글에도 꼬리표 이름이 있다 — 마지막 것이 자료 블록
    assert "A | ‹b›기초‹/b› 타설 | 골조 | 2027-03-02 | 2027-03-06 | -" in block  # 파일 글은 자료 블록 안에서 꺾쇠를 바꾼다
    assert "선행이 없어 제안할 작업: A, B, C, D" in block and "건설" in text
    system = system_text(liner, 0)
    assert "지시가 아니다" in system and "간격" in system and "코드가 계산" in system


async def test_propose_does_not_change_the_draft(ctx, llm, liner, session):
    draft = draft_of(session, four(), {"held": ["A", "B", "C", "D"]})
    before = (dict(draft.schedule_json), dict(draft.review_json))
    liner.push(reply({"relations": [rel("A", "B")], "activities": [new()]}))
    await propose(ctx, llm, draft)
    session.expire_all()
    assert (get_draft(session, draft.id).schedule_json, get_draft(session, draft.id).review_json) == before


async def test_two_chunks_make_two_calls(ctx, llm, liner, session):
    s = many(200, 150)
    draft = draft_of(session, s, {"read_by": "llm", "unpinned": {"1-1": "2027-03-03", "2-1": "2027-03-03"}})
    liner.push(reply({"relations": [rel("1-0", "1-1", "SS")], "activities": []}),
               reply({"relations": [rel("2-0", "2-1", "SS")], "activities": [new(after="2-0")]}))
    out = await propose(ctx, llm, draft)
    assert len(liner.bodies) == 2
    assert "선행이 없어 제안할 작업: 1-1" in user_text(liner, 0) and "2-1" not in user_text(liner, 0)
    assert "선행이 없어 제안할 작업: 2-1" in user_text(liner, 1)
    assert got(out) == [("1-0", "1-1", "SS", 1), ("2-0", "2-1", "SS", 1)] and len(out.activities) == 1


@pytest.mark.parametrize("answer", [FAIL("timeout"), "제안은 이렇습니다", {"relations": "없음"}])
async def test_llm_failure_gives_no_proposals(ctx, llm, liner, session, answer):
    draft = draft_of(session, four(), {"held": ["A", "B", "C", "D"]})
    liner.push(answer if isinstance(answer, Exception) else reply(answer))
    out = await propose(ctx, llm, draft)
    assert (out.relations, out.activities, out.discarded, out.failed) == ([], [], 0, True)
    assert len(liner.bodies) == 1  # 다시 부르지 않는다


async def test_no_connection_gives_no_proposals(ctx, llm_empty, session):
    out = await propose(ctx, llm_empty, draft_of(session, four(), {"held": ["A"]}))
    assert out == Proposals(failed=True)


def test_set_proposals_stores_three_fields_and_keeps_the_rest(session):
    draft = draft_of(session, four(), {"held": ["A"]})
    assert review_of(draft)["proposals"] == {"relations": [], "activities": [], "discarded": 0}
    out = Proposals(relations=[RelationProposal(id="r1", pred="A", succ="B", type="FS", lag=0, reason="까닭")], discarded=2)
    set_proposals(session, draft, out.model_dump(exclude={"failed", "partial"}))
    session.expire_all()
    review = review_of(get_draft(session, draft.id))
    assert review["proposals"] == {"relations": [{"id": "r1", "pred": "A", "succ": "B", "type": "FS", "lag": 0,
                                                  "reason": "까닭", "release": True}], "activities": [], "discarded": 2}
    assert review["import"]["held"] == ["A"] and review["edits"] == {}


# ---- 고침 1회차 ----

async def test_stop_between_chunks_skips_the_rest(ctx, llm, liner, session):
    """묶음 사이에서 멈춤을 본다 — 멈춤이면 남은 묶음은 부르지 않고, 이미 받은 묶음의 답은 쓴다."""
    draft = draft_of(session, many(200, 150), {"read_by": "llm", "unpinned": {"1-1": "2027-03-03", "2-1": "2027-03-03"}})
    liner.push(reply({"relations": [rel("1-0", "1-1", "SS")], "activities": []}),
               reply({"relations": [rel("2-0", "2-1", "SS")], "activities": []}))
    stopping = replace(ctx, stop_requested=lambda: len(liner.bodies) >= 1)
    out = await propose(stopping, llm, draft)
    assert len(liner.bodies) == 1 and got(out) == [("1-0", "1-1", "SS", 1)]
    assert (out.failed, out.partial) == (False, True)  # 살펴보지 않은 구간이 있다


async def test_some_failed_chunks_are_partial_and_all_failed_is_failed(ctx, llm, liner, session):
    draft = draft_of(session, many(200, 150), {"read_by": "llm", "unpinned": {"1-1": "2027-03-03", "2-1": "2027-03-03"}})
    liner.push(reply({"relations": [rel("1-0", "1-1", "SS")], "activities": []}), FAIL("timeout"))
    out = await propose(ctx, llm, draft)
    assert got(out) == [("1-0", "1-1", "SS", 1)] and (out.failed, out.partial) == (False, True)
    liner.push(FAIL("timeout"), reply("읽을 수 없는 답"))
    out = await propose(ctx, llm, draft)
    assert (out.relations, out.failed, out.partial) == ([], True, False)


async def test_proposal_call_waits_ninety_seconds_at_most(ctx, llm, liner, session, monkeypatch):
    waits = []
    real = type(llm).chat

    async def spy(self, purpose, messages, **kw):
        waits.append((purpose, kw.get("timeout_s")))
        return await real(self, purpose, messages, **kw)
    monkeypatch.setattr(type(llm), "chat", spy)
    liner.push(reply({"relations": [], "activities": []}))
    await propose(ctx, llm, draft_of(session, four(), {"held": ["A"]}))
    assert waits == [("hard", 90)] and import_proposals.PROPOSE_TIMEOUT_S == 90


def test_llm_text_is_sixty_characters_at_most():
    from app.files.schedule_import import note_value

    out = settle_proposals(four(), [], ["B"], False, {"relations": [rel("A", "B", reason="가" * 200)], "activities": []})
    assert len(out.relations[0].reason) == 60 and out.relations[0].reason.endswith("…")
    assert note_value("가" * 30) == "가" * 30 and note_value("가" * 31) == "가" * 29 + "…"  # 「…」까지 한도 안


# ---- 고침 2회차 ----

def test_set_proposals_keeps_what_was_saved_while_proposing(session):
    """제안을 만드는 동안(LLM 호출) 다른 세션이 저장한 검토 고침은 지워지지 않는다 — 쓰기 직전에 줄을 새로 읽는다."""
    from sqlalchemy.orm import Session

    from app.store.drafts import set_edits

    draft = draft_of(session, four(), {"held": ["A"]})
    assert review_of(draft)["edits"] == {}  # 제안 호출 전에 읽어 둔 줄
    with Session(session.get_bind()) as other:
        set_edits(other, get_draft(other, draft.id), {"removed": ["C"]})
    assert set_proposals(session, draft, {"relations": [], "activities": [], "discarded": 1}) is True
    session.expire_all()
    review = review_of(get_draft(session, draft.id))
    assert review["edits"] == {"removed": ["C"]} and review["proposals"]["discarded"] == 1


@pytest.mark.parametrize("state", ["saved", "waiting"])
def test_set_proposals_does_not_write_on_a_draft_that_is_no_longer_open(session, state):
    from datetime import UTC, datetime

    from app.store.tables import Approval

    draft = draft_of(session, four(), {"held": ["A"]})
    if state == "saved":
        draft.used_at = datetime.now(UTC)
    else:
        session.add(Approval(draft_id=draft.id, kind="first_save", title="가상 공정표", base_version=0, summary_json={},
                             snapshot_json={}, requested_by="에이전트"))
    session.commit()
    assert set_proposals(session, draft, {"relations": [], "activities": [], "discarded": 4}) is False
    session.expire_all()
    assert "proposals" not in get_draft(session, draft.id).review_json
