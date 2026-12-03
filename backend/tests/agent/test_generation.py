import json
from dataclasses import replace
from datetime import date, timedelta

import httpx
import pytest
from sqlalchemy import func, select

from app.agent.generation import (
    REQUIRED_HEAD,
    UNMATCHED_HEAD,
    GenRound,
    NothingToFix,
    generate,
    held_pin_map,
    kept_required,
    lost_pins,
    missing_required,
    pin_conditions,
    unmatched_required,
)
from app.agent.generation_steps import (
    DATE_RULE,
    REPAIR_SCHEMA,
    SCHEDULE_SCHEMA,
    WBS_SCHEMA,
    system_prompt,
)
from app.core.cpm import compute
from app.core.model import Constraint
from app.domains.loader import levels_prompt, load
from app.harness.checks import Violation
from app.store.drafts import get_draft, review_of, set_edits
from app.store.schedules import from_json, run, to_json
from app.store.tables import LlmCall, ScheduleDraft, ScheduleVersion
from tests.gen_doubles import (
    CRANE_CAP,
    FINISH,
    FINISH_BY,
    SCHED_BAD_WBS,
    SCHED_CYCLE,
    SCHED_LATE_BY_1,
    SCHED_LATE_BY_3,
    SCHED_OK,
    SCHED_OK_WITH_FAKE_DATES,
    SCHED_PARALLEL_CRANE,
    START_FACT,
    WBS_OK,
    act,
    input_condition,
    sched,
    script,
    system_text,
    user_text,
)
from tests.llm_doubles import FakeLiner, chat_body


async def gen(ctx, llm, *, level="L3", facts=(START_FACT,), inputs=(), assumptions=(), max_rounds=5, **more):
    return await generate(
        ctx, llm, domain="construction", level=level, request="5층 사무동 신축 일정",
        facts=list(facts), inputs=list(inputs), assumptions=list(assumptions), max_rounds=max_rounds, **more,
    )


def drafts(session) -> int:
    return session.scalar(select(func.count()).select_from(ScheduleDraft))


# ── 지시서 시험(새 입력에 맞춤) ─────────────────────────────────────


async def test_happy_path_three_rounds(ctx, llm, liner):
    script(liner, WBS_OK, SCHED_LATE_BY_3, SCHED_LATE_BY_1, SCHED_OK)
    r = await gen(ctx, llm, inputs=[FINISH_BY])
    assert r.ok and [x.violations for x in r.rounds] == [1, 1, 0] and r.report.violations == []
    assert [x.n for x in r.rounds] == [1, 2, 3] and len(liner.requests) == 4  # WBS 는 한 번만
    assert compute(r.schedule).finish == date.fromisoformat(FINISH) and r.reason is None and r.conflict == []


async def test_llm_dates_are_ignored(ctx, llm, liner):
    script(liner, WBS_OK, SCHED_OK_WITH_FAKE_DATES)
    r = await gen(ctx, llm)
    assert compute(r.schedule).rows["A1010"].es == date(2027, 3, 2)  # 03.01은 공휴일 → 코드가 계산
    assert r.schedule.start == date(2027, 3, 1) and all(a.constraint is None for a in r.schedule.activities)


async def test_cyclic_draft_is_retried_not_saved(ctx, llm, liner, session):
    script(liner, WBS_OK, SCHED_CYCLE, SCHED_OK)
    r = await gen(ctx, llm)
    assert r.ok and r.rounds[0].violations == -1 and r.rounds[1].violations == 0
    assert session.query(ScheduleVersion).count() == 0 and drafts(session) == 1
    assert "고리" in user_text(liner, 2)  # 오류 내용이 LLM 에 돌아간다


async def test_not_json_is_retried(ctx, llm, liner):
    script(liner, WBS_OK, "죄송합니다", SCHED_OK)
    r = await gen(ctx, llm)
    assert r.ok and [x.violations for x in r.rounds] == [-1, 0] and r.rounds[0].activity_count == 0
    assert "JSON" in user_text(liner, 2)


async def test_unsatisfiable_stops_at_limit_and_names_conflict(ctx, llm, liner):
    # 위반이 회차마다 달라야 한도까지 돈다(같은 위반이 이어지면 A3 로 먼저 멈춘다)
    script(liner, WBS_OK, *[SCHED_LATE_BY_3, SCHED_LATE_BY_1] * 5)
    r = await gen(ctx, llm, inputs=[FINISH_BY], max_rounds=3)
    assert not r.ok and len(r.rounds) == 3 and r.conflict == ["in.finish_by"] and r.schedule is not None
    assert r.reason == "조건을 모두 맞추지 못했습니다." and r.draft_id is not None and len(liner.requests) == 4


async def test_same_violations_twice_stop_the_repair(ctx, llm, liner):
    """A3: 바로 앞 회차와 위반이 똑같으면 다음 회차를 부르지 않고 가장 나은 안과 부딪히는 조건을 돌려준다."""
    script(liner, WBS_OK, SCHED_LATE_BY_3, SCHED_LATE_BY_3, SCHED_OK)
    r = await gen(ctx, llm, inputs=[FINISH_BY])
    assert not r.ok and [x.violations for x in r.rounds] == [1, 1] and len(liner.requests) == 3
    assert r.conflict == ["in.finish_by"] and r.draft_id is not None
    assert r.reason == "같은 위반이 두 회차 이어져 고치기를 멈췄습니다. 조건을 모두 맞추지 못했습니다."


async def test_changed_violations_keep_the_repair_going(ctx, llm, liner):
    """A3: 위반이 줄면(3일 → 1일 늦음) 계속 고치고, 그 뒤 같은 위반이 이어지면 멈춘다."""
    script(liner, WBS_OK, SCHED_LATE_BY_3, SCHED_LATE_BY_1, SCHED_LATE_BY_1, SCHED_OK)
    r = await gen(ctx, llm, inputs=[FINISH_BY])
    assert not r.ok and [x.violations for x in r.rounds] == [1, 1, 1] and len(liner.requests) == 4
    assert r.report.violations[0].amount == 1


async def test_shortened_durations_are_added_to_assumptions(ctx, llm, liner, session):
    """A1: 고침 회차가 첫 초안보다 줄인 기간(같은 id)은 가정 목록에 적힌다 — 코드가 견준다. 초안에도 같이 저장."""
    script(liner, WBS_OK, SCHED_LATE_BY_3, SCHED_OK)
    r = await gen(ctx, llm, inputs=[FINISH_BY])
    assert r.ok and r.assumptions == [{
        "label": "A1020 1층 골조 기간", "value": "조건을 맞추려 23일 → 20일(근무일)로 줄였습니다 — 확인 필요",
        "source": "고침",
    }]
    assert session.get(ScheduleDraft, r.draft_id).assumptions_json == r.assumptions


async def test_lengthened_or_unchanged_durations_add_no_assumption(ctx, llm, liner):
    script(liner, WBS_OK, SCHED_OK)  # 첫 초안이 이미 맞음 — 고침 없음
    assert (await gen(ctx, llm, inputs=[FINISH_BY])).assumptions == []
    long_form = act("A1015", "기초 거푸집", "1.1.1", 30, ["A1000"])
    script(liner, WBS_OK, sched(20, frame_preds=("A1010", "A1015"), extra=[long_form]), SCHED_OK)
    r = await gen(ctx, llm, inputs=[FINISH_BY])  # A1015 를 빼고 나머지 기간은 그대로 — 줄인 것이 아니다
    assert r.ok and [x.violations for x in r.rounds] == [1, 0] and r.assumptions == []


async def test_best_draft_is_kept_at_the_limit(ctx, llm, liner):
    script(liner, WBS_OK, SCHED_LATE_BY_3, SCHED_LATE_BY_1, SCHED_CYCLE)
    r = await gen(ctx, llm, inputs=[FINISH_BY], max_rounds=3)
    assert [x.violations for x in r.rounds] == [1, 1, -1] and not r.ok
    assert compute(r.schedule).finish == date(2027, 4, 6)  # 위반 수가 같으면 나중 안(하루 늦음)
    assert r.report.violations[0].amount == 1


async def test_with_equal_violation_counts_the_smaller_total_amount_wins(ctx, llm, liner):
    """A3(리뷰): 위반 수가 같으면 어긴 양(amount) 합이 작은 안 — 나중 안이 더 많이 어겼으면 앞 안을 둔다."""
    script(liner, WBS_OK, SCHED_LATE_BY_1, SCHED_LATE_BY_3, SCHED_CYCLE)
    r = await gen(ctx, llm, inputs=[FINISH_BY], max_rounds=3)
    assert [x.violations for x in r.rounds] == [1, 1, -1] and not r.ok
    assert r.report.violations[0].amount == 1


async def test_llm_down_gives_reason_and_no_draft(ctx, llm, liner, session):
    script(liner, httpx.ReadTimeout("느림"))
    r = await gen(ctx, llm)
    assert not r.ok and r.schedule is None and "늦습니다" in r.reason and drafts(session) == 0
    assert r.draft_id is None and r.report is None


async def test_llm_failure_keeps_best_draft_so_far(ctx, llm, liner, session):
    script(liner, WBS_OK, SCHED_CYCLE, SCHED_LATE_BY_3, httpx.ConnectError("끊김"))
    r = await gen(ctx, llm, inputs=[FINISH_BY])
    assert not r.ok and r.schedule is not None and drafts(session) == 1 and r.draft_id is not None
    assert r.conflict == ["in.finish_by"] and [x.violations for x in r.rounds] == [-1, 1]
    assert r.reason.startswith("LLM 호출이 실패해 지금까지 가장 나은 초안(2회차, 위반 1)을 저장했습니다.")
    assert "연결할 수 없습니다" in r.reason  # 실패 까닭도 붙는다
    row = session.get(ScheduleDraft, r.draft_id)
    assert row.schedule_json == to_json(r.schedule) and row.report_json["violations"][0]["condition_id"] == "in.finish_by"


async def test_llm_not_ready_gives_reason_and_no_draft(ctx, llm_empty, session):
    r = await gen(ctx, llm_empty)
    assert not r.ok and r.schedule is None and "연결" in r.reason and drafts(session) == 0


async def test_key_resources_attached_by_tag(ctx, llm, liner):
    script(liner, WBS_OK, SCHED_OK)
    r = await gen(ctx, llm)
    frame = next(a for a in r.schedule.activities if "골조" in a.name)
    assert "tower_crane" in frame.resources and frame.tags == ("골조",)
    rebar = next(a for a in r.schedule.activities if a.id == "A1010")
    assert set(rebar.resources) == {"rebar_crew", "tower_crane"} and rebar.tags == ("철근",)
    assert {x.id: x.capacity for x in r.schedule.resources} == {
        "tower_crane": 1, "rebar_crew": 1, "form_crew": 1, "pour_crew": 1
    }


async def test_generation_cards_are_emitted(ctx, llm, liner, events):
    script(liner, WBS_OK, SCHED_OK)
    await gen(ctx, llm)
    cards = [e.data for e in events if e.type == "card"]
    assert [c["stage"] for c in cards] == ["wbs", "schedule", "compute", "critical", "check"]
    assert all(c["kind"] == "generation" for c in cards)
    assert cards[0]["rounds"] == [] and cards[-1]["rounds"] == [{"n": 1, "activity_count": 4, "violations": 0}]


# ── 판단(R11)으로 더한 시험 ─────────────────────────────────────────


async def test_missing_wbs_reference_is_broken_and_explained(ctx, llm, liner):
    script(liner, WBS_OK, SCHED_BAD_WBS, SCHED_OK)
    r = await gen(ctx, llm)
    assert r.ok and r.rounds == [GenRound(1, 5, -1), GenRound(2, 4, 0)]
    assert "9.9" in user_text(liner, 2)


async def test_broken_wbs_reply_is_retried(ctx, llm, liner):
    script(liner, "WBS 를 만들 수 없습니다", WBS_OK, SCHED_OK)
    r = await gen(ctx, llm)
    assert r.ok and [x.violations for x in r.rounds] == [-1, 0] and "JSON" in user_text(liner, 1)


async def test_all_broken_gives_no_schedule(ctx, llm, liner, session):
    script(liner, WBS_OK, "아니요", SCHED_CYCLE)
    r = await gen(ctx, llm, max_rounds=2)
    assert not r.ok and r.schedule is None and r.report is None and drafts(session) == 0
    assert r.reason and r.conflict == [] and len(r.rounds) == 2


async def test_start_date_assumed_when_unknown(ctx, llm, liner):
    script(liner, WBS_OK, SCHED_OK)
    r = await gen(ctx, llm, facts=[], assumptions=[{"label": "층수", "value": "5층", "source": "가정"}])
    today = date.today()
    monday = today + timedelta(days=7 - today.weekday())
    assert r.schedule.start == monday
    assert r.assumptions == [
        {"label": "층수", "value": "5층", "source": "가정"},
        {"label": "시작일", "value": f"시작일을 알 수 없어 {monday.isoformat()}로 가정했습니다.", "source": "가정"},
    ]


async def test_start_after_condition_wins_over_facts(ctx, llm, liner):
    script(liner, WBS_OK, SCHED_OK)
    start = input_condition("in.start_after", "start_after", {"date": "2027-03-08"}, "3월 8일 착공")
    r = await gen(ctx, llm, inputs=[start])
    assert r.schedule.start == date(2027, 3, 8) and r.assumptions == []


async def test_level_fit_warning_reaches_repair_prompt_once(ctx, llm, liner):
    script(liner, WBS_OK, SCHED_LATE_BY_3, SCHED_LATE_BY_1, SCHED_OK)
    r = await gen(ctx, llm, inputs=[FINISH_BY])
    warning = "액티비티가 4개입니다. L3는 50~100개입니다."
    assert r.ok and r.warnings == [warning]
    assert warning in user_text(liner, 2) and warning not in user_text(liner, 3)
    assert "완료일이 기한보다 3일 늦습니다." in user_text(liner, 2)


async def test_level_fit_alone_does_not_trigger_repair(ctx, llm, liner):
    script(liner, WBS_OK, SCHED_OK)
    r = await gen(ctx, llm, level="L1")
    assert r.ok and len(r.rounds) == 1 and len(liner.requests) == 2
    assert r.warnings == ["WBS 깊이가 3단계입니다. L1는 1~2단계입니다.", "액티비티가 4개입니다. L1는 10~20개입니다."]


async def test_resource_cap_is_removed_at_rough_levels(ctx, llm, liner):
    script(liner, WBS_OK, SCHED_OK)
    r = await gen(ctx, llm, level="L2", inputs=[CRANE_CAP, FINISH_BY])
    assert r.ok and len(r.rounds) == 1
    assert "개략 일정(L1·L2)에서는 자원을 다루지 않습니다." in r.warnings
    assert "in.resource_cap.tower_crane" not in [c.id for c in r.conditions]
    assert "tower_crane" not in user_text(liner, 1).split("지킬 조건:")[1]


async def test_start_fact_needs_an_exact_start_label(ctx, llm, liner):
    script(liner, WBS_OK, SCHED_OK)
    other = {"label": "외부 마감 시작", "value": "2027-09-01", "source": "프롬프트"}
    r = await gen(ctx, llm, facts=[other])
    today = date.today()
    assert r.schedule.start == today + timedelta(days=7 - today.weekday())
    assert r.assumptions[-1]["label"] == "시작일"


async def test_exact_start_labels_are_accepted(ctx, llm, liner):
    script(liner, WBS_OK, SCHED_OK)
    r = await gen(ctx, llm, facts=[{"label": "착수일", "value": "2027-05-03(월)", "source": "질문지"}])
    assert r.schedule.start == date(2027, 5, 3) and r.assumptions == []


async def test_uncheckable_and_invalid_conditions_are_reported(ctx, llm, liner):
    script(liner, WBS_OK, SCHED_OK)
    first = input_condition("in.text_only", "text_only", {}, "민원 많은 지역")
    again = input_condition("in.text_only", "text_only", {}, "야간 작업 없음")
    r = await gen(ctx, llm, inputs=[first, again])
    curing = next(c for c in r.conditions if c.id == "construction.curing")
    assert r.ok and {"id": "construction.curing", "name": curing.text} in r.uncheckable
    assert {"id": "in.text_only", "name": "야간 작업 없음"} in r.uncheckable
    assert r.invalid == [{"id": "in.text_only", "reason": "같은 id 의 조건이 뒤에 다시 있습니다."}]


async def test_broken_round_keeps_the_previous_violations_in_feedback(ctx, llm, liner):
    script(liner, WBS_OK, SCHED_LATE_BY_3, SCHED_CYCLE, SCHED_OK)
    r = await gen(ctx, llm, inputs=[FINISH_BY])
    assert r.ok and [x.violations for x in r.rounds] == [1, -1, 0]
    text = user_text(liner, 3)
    assert "고리" in text and "완료일이 기한보다 3일 늦습니다." in text


CUT = "답이 길이 제한에 걸려 잘렸습니다. 액티비티를 묶어 더 짧게 다시 내 주세요."


def cut(item: dict) -> dict:
    """max_tokens 에 걸려 잘린 답(finish_reason "length"). 모양이 맞는 JSON 이어도 초안으로 읽지 않아야 한다."""
    return chat_body(json.dumps(item, ensure_ascii=False), finish_reason="length")


async def test_draft_cut_by_length_is_broken_and_fed_back(ctx, llm, liner, session):
    script(liner, WBS_OK)
    liner.push(cut(SCHED_OK))
    script(liner, SCHED_OK)
    r = await gen(ctx, llm)
    assert r.ok and r.rounds == [GenRound(1, 0, -1), GenRound(2, 4, 0)]
    assert f"앞 답이 깨졌습니다: {CUT}" in user_text(liner, 2)
    assert [c.finish_reason for c in session.query(LlmCall).order_by(LlmCall.id)] == [None, "length", None]


async def test_wbs_cut_by_length_is_asked_again(ctx, llm, liner):
    liner.push(cut(WBS_OK))
    script(liner, WBS_OK, SCHED_OK)
    r = await gen(ctx, llm)
    assert r.ok and [x.violations for x in r.rounds] == [-1, 0] and CUT in user_text(liner, 1)


async def test_huge_duration_is_broken_and_loop_continues(ctx, llm, liner):
    script(liner, WBS_OK, sched(10**9), sched(3651), SCHED_OK)
    r = await gen(ctx, llm)
    assert r.ok and [x.violations for x in r.rounds] == [-1, -1, 0]
    assert "od" in user_text(liner, 2)


async def test_long_lag_is_broken(ctx, llm, liner):
    late = sched(20)
    late["activities"][2]["predecessors"][0]["lag"] = 366
    script(liner, WBS_OK, late, SCHED_OK)
    r = await gen(ctx, llm)
    assert r.ok and [x.violations for x in r.rounds] == [-1, 0]


async def test_overflow_while_computing_is_a_broken_draft(ctx, llm, liner, monkeypatch):
    from app.agent import generation

    real, calls = generation.check_schedule, []

    def flaky(schedule, conditions):
        calls.append(1)
        if len(calls) == 1:
            raise OverflowError("date value out of range")
        return real(schedule, conditions)

    monkeypatch.setattr(generation, "check_schedule", flaky)
    script(liner, WBS_OK, SCHED_OK, SCHED_OK)
    r = await gen(ctx, llm)
    assert r.ok and [x.violations for x in r.rounds] == [-1, 0]
    assert "날짜 계산이 범위를 넘었습니다" in user_text(liner, 2)


async def test_level_without_resources_attaches_none(ctx, llm, liner):
    script(liner, WBS_OK, SCHED_OK)
    r = await gen(ctx, llm, level="L1")
    assert r.schedule.resources == () and all(a.resources == () for a in r.schedule.activities)
    assert next(a for a in r.schedule.activities if a.id == "A1020").tags == ("골조",)


async def test_unknown_llm_tags_are_dropped_known_and_condition_tags_kept(ctx, llm, liner):
    slab = act("A1015", "1층 슬래브", "1.2.1", 3, ["A1010"], tags=["타설", "아무거나", "야간"])
    script(liner, WBS_OK, sched(20, extra=[slab]))
    night = input_condition("in.blocked_period.야간", "blocked_period", {"start_md": [7, 1], "end_md": [7, 31], "tag": "야간"}, "7월 야간 금지")
    r = await gen(ctx, llm, inputs=[night])
    a = next(x for x in r.schedule.activities if x.id == "A1015")
    assert a.tags == ("타설", "야간") and a.resources == ("pour_crew",)
    assert "야간" in user_text(liner, 1)  # 쓸 수 있는 꼬리표로 알려 준다


async def test_notices_do_not_trigger_repair(ctx, llm, liner):
    script(liner, WBS_OK, SCHED_PARALLEL_CRANE)
    r = await gen(ctx, llm, inputs=[CRANE_CAP])
    assert r.ok and len(r.rounds) == 1 and len(liner.requests) == 2
    assert [n.condition_id for n in r.report.notices] == ["in.resource_cap.tower_crane"]


async def test_draft_stored_without_pinned_start(ctx, llm, liner, session):
    script(liner, WBS_OK, SCHED_PARALLEL_CRANE)
    r = await gen(ctx, llm, inputs=[CRANE_CAP])
    row = session.get(ScheduleDraft, r.draft_id)
    assert all("pinned_start" not in a for a in row.schedule_json["activities"])
    assert all(a.pinned_start is None for a in r.schedule.activities)
    assert row.schedule_json == to_json(r.schedule)


async def test_draft_row_keeps_conditions_report_and_assumptions(ctx, llm, liner, session):
    script(liner, WBS_OK, SCHED_OK)
    r = await gen(ctx, llm, facts=[], inputs=[FINISH_BY])
    row = session.get(ScheduleDraft, r.draft_id)
    ids = [c["id"] for c in row.conditions_json]
    assert ids[:4] == ["base.no_cycle", "base.no_dangling", "base.calendar", "base.valid"]
    assert "construction.curing" in ids and ids[-1] == "in.finish_by"
    assert [c.id for c in r.conditions] == ids
    assert (row.domain, row.level, row.chat_session_id) == ("construction", "L3", None)
    assert row.report_json["violations"] == [] and "in.finish_by" in row.report_json["passed"]
    assert "construction.curing" in row.report_json["uncheckable"]
    assert row.assumptions_json == r.assumptions and row.assumptions_json[0]["label"] == "시작일"


# ── 꼭 넣을 작업(required → required_map) ─────────────────────────────

FIRE = "소방 완공검사"
MISSING_FIRE = "요청한 작업 「소방 완공검사」이 초안에 없습니다."


def with_fire(required_map: object, name: str = FIRE) -> dict:
    """소방 완공검사(A9)가 든 초안에 LLM 이 낸 required_map 을 붙인 답."""
    draft = sched(frame_preds=("A1010", "A9"), extra=[act("A9", name, "1.1.1", 2, ["A1000"])])
    return draft | {"required_map": required_map}


def fire_map(*ids: str, n: int = 1) -> list[dict]:
    """LLM 이 내는 짝: 항목 번호 n(1부터)과 그 작업의 액티비티 id."""
    return [{"n": n, "activity_ids": list(ids)}]


def kept(*ids: str) -> list[dict]:
    """초안의 검토 칸에 남는 꼴(항목 글 + 초안에 있는 id)."""
    return [{"item": FIRE, "activity_ids": list(ids)}]


async def test_missing_required_goes_to_repair_round(ctx, llm, liner, session):
    script(liner, WBS_OK, sched() | {"required_map": []}, with_fire(fire_map("A9")))
    r = await gen(ctx, llm, required=[FIRE])
    assert [x.violations for x in r.rounds] == [1, 0] and r.ok and r.conflict == [] and r.report.violations == []
    assert f"- [in.required.1] {MISSING_FIRE}" in user_text(liner, 2)  # 고침 글에 실림(항목 글 그대로)
    assert review_of(get_draft(session, r.draft_id))["required"] == kept("A9")


async def test_required_in_brief(ctx, llm, liner):
    script(liner, WBS_OK, with_fire([*fire_map("A9"), *fire_map("A1020", n=2)]))
    await gen(ctx, llm, required=[FIRE, "사용승인"])
    for n in (0, 1):  # WBS·스케줄 초안 요청 모두 — 번호를 붙여 적는다(LLM 이 그 번호로 짝짓는다)
        assert "반드시 포함할 작업:\n1. 소방 완공검사\n2. 사용승인" in user_text(liner, n)


async def test_brief_says_none_without_required(ctx, llm, liner):
    script(liner, WBS_OK, SCHED_OK)
    await gen(ctx, llm)
    assert "반드시 포함할 작업:\n(없음)" in user_text(liner, 1)


async def test_required_is_matched_by_number_not_by_text(ctx, llm, liner, session):
    """LLM 이 작업 이름을 다르게 풀어 써도(답에 item 글을 달아도) 번호만 맞으면 들어간 것이다."""
    reworded = with_fire([{"n": 1, "item": "소방시설 준공 검사", "activity_ids": ["A9"]}], name="소방시설 준공 검사 수검")
    script(liner, WBS_OK, reworded)
    r = await gen(ctx, llm, required=[FIRE])
    assert r.ok and [x.violations for x in r.rounds] == [0]
    assert review_of(get_draft(session, r.draft_id))["required"] == kept("A9")  # 남기는 글은 요청한 글


async def test_unknown_ids_in_map_count_as_missing(ctx, llm, liner, session):
    """초안에 없는 id(Z1)를 담은 항목은 빠진 것이다. 저장하는 짝에는 초안에 있는 id 만 남긴다."""
    script(liner, WBS_OK, with_fire(fire_map("A9", "Z1")), with_fire(fire_map("A9", "Z1")), SCHED_OK)
    r = await gen(ctx, llm, required=[FIRE])
    assert not r.ok and [x.violations for x in r.rounds] == [1, 1] and len(liner.requests) == 3  # 같은 위반 두 번 → 멈춤
    assert r.conflict == ["in.required.1"] and r.report.violations == [Violation("in.required.1", MISSING_FIRE, (), None)]
    row = get_draft(session, r.draft_id)
    assert [v["condition_id"] for v in row.report_json["violations"]] == ["in.required.1"]  # 초안의 위반으로 그대로 센다
    assert review_of(row)["required"] == kept("A9")


async def test_missing_or_malformed_map_is_read_as_empty(ctx, llm, liner):
    """required_map 칸이 없거나 모양이 틀리면 깨진 초안(-1)이 아니라 없는 것으로 읽는다 — 요청한 작업이 빠진 위반이 된다.
    번호(n) 없이 글(item)만 있는 옛 꼴 줄도 읽지 않는다."""
    no_key = sched(frame_preds=("A1010", "A9"), extra=[act("A9", FIRE, "1.1.1", 2, ["A1000"])])
    old_shape = with_fire([{"item": FIRE, "activity_ids": ["A9"]}])
    for bad in (no_key, with_fire(None), with_fire("A9"), with_fire([{"n": 1, "activity_ids": "A9"}]), old_shape):
        script(liner, WBS_OK, bad, with_fire(fire_map("A9")))
        r = await gen(ctx, llm, required=[FIRE])
        assert [x.violations for x in r.rounds] == [1, 0] and r.ok


async def test_unreadable_rows_do_not_hide_the_readable_ones(ctx, llm, liner):
    script(liner, WBS_OK, with_fire([{"item": FIRE, "activity_ids": ["Z1"]}, "글", *fire_map("A9")]))
    r = await gen(ctx, llm, required=[FIRE])
    assert r.ok and [x.violations for x in r.rounds] == [0]


async def test_no_required_no_violation(ctx, llm, liner, session):
    """요청한 작업이 없으면 위반도 없고, LLM 이 짝을 지어내도 저장하지 않는다."""
    script(liner, WBS_OK, sched() | {"required_map": []}, WBS_OK, with_fire(fire_map("A9")))
    for _ in range(2):
        r = await gen(ctx, llm)
        assert r.ok and [x.violations for x in r.rounds] == [0]
        assert review_of(get_draft(session, r.draft_id))["required"] == []


async def test_draft_that_lost_a_required_item_ranks_below_a_late_one(ctx, llm, liner, session):
    """요청한 작업을 넣고 3일 늦은 초안이, 그 작업을 빼서 기한을 맞춘 초안보다 낫다(위반 수는 같고 어긴 양은 뒤가 작아도)."""
    late_with_fire = sched(23, frame_preds=("A1010", "A9"), extra=[act("A9", FIRE, "1.1.1", 2, ["A1000"])])
    script(liner, WBS_OK, late_with_fire | {"required_map": fire_map("A9")}, SCHED_OK)
    r = await gen(ctx, llm, inputs=[FINISH_BY], required=[FIRE], max_rounds=2)
    assert not r.ok and [x.violations for x in r.rounds] == [1, 1] and r.conflict == ["in.finish_by"]
    assert "A9" in {a.id for a in r.schedule.activities}
    assert review_of(get_draft(session, r.draft_id))["required"] == kept("A9")


def test_missing_required_numbering():
    """항목 번호는 요청한 차례(1부터)다 — 둘째 항목만 빠지면 in.required.2."""
    ids = {"A1", "A2"}
    second = Violation("in.required.2", "요청한 작업 「사용승인」이 초안에 없습니다.", (), None)
    assert missing_required([FIRE, "사용승인"], fire_map("A1"), ids) == [second]
    empty = [*fire_map("A1"), *fire_map(n=2)]
    assert missing_required([FIRE, "사용승인"], empty, ids) == [second]  # 짝이 비어 있어도 빠진 것
    both = [*fire_map("A1"), *fire_map("A2", n=2)]
    assert missing_required([FIRE, "사용승인"], both, ids) == [] and missing_required([], both, ids) == []


def test_same_number_rows_are_merged_and_out_of_range_numbers_ignored():
    ids = {"A1", "A2"}
    first = Violation("in.required.1", MISSING_FIRE, (), None)
    twice = [*fire_map("A1"), *fire_map("A2", "A1")]
    assert missing_required([FIRE], twice, ids) == []
    assert kept_required([FIRE], twice, ids) == kept("A1", "A2")  # 같은 번호의 id 를 합친다(겹침 없이)
    assert missing_required([FIRE], [*fire_map("A1"), *fire_map("Z9")], ids) == [first]  # 합친 것에 없는 id 가 있으면 빠짐
    assert kept_required([FIRE], [*fire_map("A1"), *fire_map("Z9")], ids) == kept("A1")
    outside = [*fire_map("A1", n=0), *fire_map("A1", n=2), *fire_map("A1", n=-1)]
    assert missing_required([FIRE], outside, ids) == [first] and kept_required([FIRE], outside, ids) == kept()
    assert missing_required([FIRE], [*fire_map("A1"), *fire_map("Z9", n=7)], ids) == []  # 범위 밖 번호는 보지 않는다


def test_schemas_always_ask_for_required_map():
    for schema in (SCHEDULE_SCHEMA, REPAIR_SCHEMA):
        assert "required_map" in schema["required"]
        row = schema["properties"]["required_map"]["items"]
        assert row["required"] == ["n", "activity_ids"] and row["properties"]["n"] == {"type": "integer"}  # 글(item)은 받지 않는다


def test_draft_prompts_explain_required_map():
    pack = load("construction")
    for name in ("schedule", "repair"):
        line = next(x for x in system_prompt(name, pack).splitlines() if "required_map" in x)
        assert "번호" in line and "`{n" in line and "item" not in line


# ── 꼭 지킬 날짜(pins → pin_map → 못 박기 조건) ───────────────────────

REVIEW = {"text": "심의 3월 15일 시작", "side": "start", "date": date(2027, 3, 15)}
FRAME_BY = {"text": "골조 4월 5일까지", "side": "finish", "date": date(2027, 4, 5)}
UNBOUND = "묶지 못함 — 초안 검토에서 직접 못 박아 주세요"


def pinned(*ids: str, frame_od: int = 20) -> dict:
    """LLM 이 낸 pin_map 을 붙인 초안: 차례대로 1번·2번… 날짜를 그 액티비티에 짚는다."""
    return sched(frame_od) | {"pin_map": [{"n": n, "activity_id": i} for n, i in enumerate(ids, start=1)]}


def pin_lines(assumptions: list[dict]) -> list[dict]:
    return [a for a in assumptions if a["label"].startswith("못 박을 날짜")]


def unbound(pin: dict) -> dict:
    return {"label": f"못 박을 날짜 「{pin['text']}」", "value": UNBOUND, "source": "생성 질문"}


async def test_pin_becomes_condition_and_moves_dates(ctx, llm, liner):
    script(liner, WBS_OK, pinned("A1020"))
    r = await gen(ctx, llm, pins=[REVIEW])
    c = next(c for c in r.conditions if c.id == "in.start_on.A1020")
    assert (c.layer, c.kind, c.source, c.text) == ("input", "start_on", "생성 질문", "심의 3월 15일 시작")
    assert c.params == {"activity_id": "A1020", "date": "2027-03-15"}
    assert compute(r.schedule).rows["A1020"].es == date(2027, 3, 13)  # 못 박기 전: 앞 작업이 끝난 다음 근무일(토요일)
    assert run(r.schedule, [x.to_dict() for x in r.conditions]).rows["A1020"].es == date(2027, 3, 15)
    assert r.ok and "in.start_on.A1020" in r.report.passed and pin_lines(r.assumptions) == []
    assert all(a.constraint is None for a in r.schedule.activities)  # SNET 은 조립이 넣는다 — 초안 일정에는 없다


async def test_finish_pin_violation_goes_to_repair(ctx, llm, liner):
    script(liner, WBS_OK, pinned("A1020", frame_od=23), pinned("A1020"))
    r = await gen(ctx, llm, pins=[FRAME_BY])
    assert [x.violations for x in r.rounds] == [1, 0] and r.ok and r.conflict == []
    assert "- [in.milestone_by.A1020] A1020 종료가 기한보다 3일 늦습니다. (A1020)" in user_text(liner, 2)
    c = next(c for c in r.conditions if c.id == "in.milestone_by.A1020")
    assert c.params == {"activity_id": "A1020", "date": "2027-04-05"} and c.source == "생성 질문"


async def test_pin_violation_left_at_the_end_is_reported(ctx, llm, liner, session):
    script(liner, WBS_OK, pinned("A1020", frame_od=23), pinned("A1020", frame_od=23))
    r = await gen(ctx, llm, pins=[FRAME_BY])
    assert not r.ok and r.conflict == ["in.milestone_by.A1020"] and [x.violations for x in r.rounds] == [1, 1]
    row = get_draft(session, r.draft_id)
    assert [v["condition_id"] for v in row.report_json["violations"]] == ["in.milestone_by.A1020"]


async def test_unbound_pin_is_reported_as_assumption(ctx, llm, liner, session):
    """LLM 이 짚지 않은 날짜는 조건이 되지 않고 가정 줄로 남는다(위반도 아니다 — 고침 회차로 가지 않는다)."""
    script(liner, WBS_OK, pinned())
    r = await gen(ctx, llm, pins=[REVIEW])
    assert r.ok and [x.violations for x in r.rounds] == [0] and len(liner.requests) == 2
    assert pin_lines(r.assumptions) == [unbound(REVIEW)]
    assert not [c for c in r.conditions if c.kind in ("start_on", "milestone_by")]
    assert pin_lines(get_draft(session, r.draft_id).assumptions_json) == [unbound(REVIEW)]


async def test_missing_or_malformed_pin_map_is_read_as_empty(ctx, llm, liner):
    """pin_map 칸이 없거나 모양이 틀리면 깨진 초안(-1)이 아니라 짚지 않은 것으로 읽는다. 번호 없이 글만 있는 줄도 읽지 않는다."""
    bad_maps = (None, "A1020", [{"text": REVIEW["text"], "activity_id": "A1020"}], [{"n": 1, "activity_id": ["A1020"]}],
                [{"n": 1, "activity_id": "Z9"}], [{"n": 2, "activity_id": "A1020"}], [{"n": 0, "activity_id": "A1020"}])
    for bad in (SCHED_OK, *(sched() | {"pin_map": m} for m in bad_maps)):
        script(liner, WBS_OK, bad)
        r = await gen(ctx, llm, pins=[REVIEW])
        assert r.ok and [x.violations for x in r.rounds] == [0] and pin_lines(r.assumptions) == [unbound(REVIEW)]


async def test_pin_is_matched_by_number_and_the_first_valid_row_wins(ctx, llm, liner):
    rows = ["글", {"n": 1, "activity_id": "Z9"}, {"n": 1, "text": "건축 심의 착수", "activity_id": "A1020"},
            {"n": 1, "activity_id": "A1010"}]
    script(liner, WBS_OK, sched() | {"pin_map": rows})
    r = await gen(ctx, llm, pins=[REVIEW])
    pins = [c for c in r.conditions if c.kind == "start_on"]
    assert [c.id for c in pins] == ["in.start_on.A1020"] and pins[0].text == REVIEW["text"]  # 조건 글은 사용자가 쓴 말


async def test_draft_stores_pin_conditions(ctx, llm, liner, session):
    script(liner, WBS_OK, pinned("A1020", "A1010"))
    by_april = input_condition("in.finish_by", "finish_by", {"date": "2027-04-30"}, "준공 2027-04-30까지")
    r = await gen(ctx, llm, inputs=[by_april], pins=[REVIEW, FRAME_BY])
    stored = get_draft(session, r.draft_id).conditions_json
    assert r.ok and [c["id"] for c in stored] == [c.id for c in r.conditions]
    assert [c["id"] for c in stored][-3:] == ["in.finish_by", "in.start_on.A1020", "in.milestone_by.A1010"]
    start = next(c for c in stored if c["id"] == "in.start_on.A1020")
    assert (start["layer"], start["source"], start["enabled"]) == ("input", "생성 질문", True)
    assert start["params"] == {"activity_id": "A1020", "date": "2027-03-15"}


# 묶음은 한 번 지어지면 고정이다 — 고침 회차가 풀거나 옮겨 위반을 없앨 수 없다

LATE_FRAME = "- [in.milestone_by.A1020] A1020 종료가 기한보다 3일 늦습니다. (A1020)"
HELD_FRAME = "못 박을 날짜가 묶인 액티비티(바꾸거나 없앨 수 없다):\n- 1번 → A1020"
LOST_FRAME = "못 박을 날짜 「골조 4월 5일까지」을 묶었던 작업이 초안에서 없어졌습니다."


def renamed(*pin_ids: str, frame_od: int = 20) -> dict:
    """골조 액티비티의 id 가 A2020 으로 바뀐 초안(묶였던 A1020 이 없다). pin_ids 는 pinned 와 같이 번호 차례의 짚기."""
    acts = [act("A1000", "착공", "1.1.1", 0, kind="start_ms"), act("A1010", "기초 철근 배근", "1.1.1", 10, ["A1000"]),
            act("A2020", "1층 골조", "1.2.1", frame_od, ["A1010"]), act("A1030", "준공", "1.2.1", 0, ["A2020"], kind="finish_ms")]
    return {"activities": acts, "pin_map": [{"n": n, "activity_id": i} for n, i in enumerate(pin_ids, start=1)]}


async def test_dropping_the_pin_in_repair_does_not_clear_its_violation(ctx, llm, liner, session):
    """2회차 답이 pin_map 을 비워도 1회차에 묶인 작업(A1020)에 그대로 묶인다 — 위반 0·ok 가 되지 않는다."""
    script(liner, WBS_OK, pinned("A1020", frame_od=23), pinned(frame_od=23))
    r = await gen(ctx, llm, pins=[FRAME_BY])
    assert not r.ok and [x.violations for x in r.rounds] == [1, 1] and r.conflict == ["in.milestone_by.A1020"]
    assert LATE_FRAME in user_text(liner, 2) and pin_lines(r.assumptions) == []  # 풀리지 않았으니 「묶지 못함」도 아니다
    assert user_text(liner, 2).endswith(HELD_FRAME) and HELD_FRAME not in user_text(liner, 1)  # 고침 글 끝에 지금 묶음을 알린다
    assert "in.milestone_by.A1020" in [c["id"] for c in get_draft(session, r.draft_id).conditions_json]


async def test_moving_the_pin_in_repair_is_ignored(ctx, llm, liner, session):
    """2회차 답이 날짜를 기한을 이미 맞춘 다른 작업(A1010)으로 옮겨 짚어도 처음 짚은 A1020 그대로다."""
    script(liner, WBS_OK, pinned("A1020", frame_od=23), pinned("A1010", frame_od=23))
    r = await gen(ctx, llm, pins=[FRAME_BY])
    assert not r.ok and [x.violations for x in r.rounds] == [1, 1] and r.conflict == ["in.milestone_by.A1020"]
    ids = [c["id"] for c in get_draft(session, r.draft_id).conditions_json]
    assert "in.milestone_by.A1020" in ids and "in.milestone_by.A1010" not in ids


async def test_removing_the_pinned_activity_is_a_violation(ctx, llm, liner, session):
    """묶였던 작업이 초안에서 없어지고 새로 짚은 것도 없으면 위반(in.pin.n)으로 고침 회차에 간다. 끝까지 그대로면 묶음을
    지킨 앞 초안(3일 늦음)이 가장 나은 초안이다 — 못 박기를 잃은 초안(어긴 양 0)이 그것을 제치지 못한다."""
    script(liner, WBS_OK, pinned("A1020", frame_od=23), renamed(), renamed())
    r = await gen(ctx, llm, pins=[FRAME_BY])
    assert not r.ok and [x.violations for x in r.rounds] == [1, 1, 1] and f"- [in.pin.1] {LOST_FRAME}" in user_text(liner, 3)
    assert HELD_FRAME in user_text(liner, 3)  # 없어진 작업도 여전히 그 날짜의 고정 대상이라고 알린다
    assert r.conflict == ["in.milestone_by.A1020"] and [v.amount for v in r.report.violations] == [3]
    row = get_draft(session, r.draft_id)
    assert "in.milestone_by.A1020" in [c["id"] for c in row.conditions_json] and "A1020" in {a.id for a in r.schedule.activities}
    assert [v["condition_id"] for v in row.report_json["violations"]] == ["in.milestone_by.A1020"]
    assert pin_lines(r.assumptions) == []


async def test_lost_pin_is_reported_when_no_draft_kept_it(ctx, llm, liner, session):
    """묶음을 지킨 초안이 하나도 점검되지 않았으면(묶은 회차가 깨졌다) 잃은 초안이 남고, 그 위반이 결과에 그대로 실린다."""
    script(liner, WBS_OK, SCHED_CYCLE | {"pin_map": [{"n": 1, "activity_id": "A1020"}]}, renamed(), renamed())
    r = await gen(ctx, llm, pins=[FRAME_BY])
    assert not r.ok and [x.violations for x in r.rounds] == [-1, 1, 1] and r.conflict == ["in.pin.1"]
    assert r.report.violations == [Violation("in.pin.1", LOST_FRAME, (), None)]
    row = get_draft(session, r.draft_id)
    assert [v["condition_id"] for v in row.report_json["violations"]] == ["in.pin.1"]
    assert not [c for c in r.conditions if c.kind == "milestone_by"] and pin_lines(r.assumptions) == [unbound(FRAME_BY)]


async def test_binding_made_in_a_broken_round_is_held(ctx, llm, liner):
    """고리로 깨진 회차(-1)에서 지은 묶음도 고정이다 — 다음 회차가 다른 작업(A1010)을 짚어도 A1020 그대로."""
    script(liner, WBS_OK, SCHED_CYCLE | {"pin_map": [{"n": 1, "activity_id": "A1020"}]},
           pinned("A1010", frame_od=23), pinned("A1010", frame_od=23))
    r = await gen(ctx, llm, pins=[FRAME_BY])
    assert not r.ok and [x.violations for x in r.rounds] == [-1, 1, 1] and r.conflict == ["in.milestone_by.A1020"]
    assert "고리" in user_text(liner, 2) and HELD_FRAME in user_text(liner, 2)  # 깨진 회차 뒤의 고침 글에도 묶음을 알린다


async def test_pin_returns_to_its_activity_when_it_comes_back(ctx, llm, liner):
    """묶였던 작업이 없어졌다가(그 사이 새로 묶이지 않고) 돌아오면 다시 그 작업에 묶인다 — 그 회차가 다른 작업을 짚어도."""
    script(liner, WBS_OK, pinned("A1020", frame_od=23), renamed(), pinned("A1010", frame_od=22))
    r = await gen(ctx, llm, pins=[FRAME_BY], max_rounds=3)
    assert not r.ok and [x.violations for x in r.rounds] == [1, 1, 1] and r.conflict == ["in.milestone_by.A1020"]
    assert [v.amount for v in r.report.violations] == [2]  # 돌아온 3회차 초안(2일 늦음)이 가장 낫다


async def test_repair_text_has_no_held_paragraph_without_bindings(ctx, llm, liner):
    script(liner, WBS_OK, SCHED_LATE_BY_3, SCHED_OK)
    r = await gen(ctx, llm, inputs=[FINISH_BY], pins=[REVIEW])  # 짚지 않았다 — 묶인 것이 없다
    assert r.ok and "못 박을 날짜가 묶인 액티비티" not in user_text(liner, 2)


async def test_pin_is_bound_anew_when_its_activity_is_gone(ctx, llm, liner, session):
    """묶였던 작업이 없어졌고 그 회차 pin_map 이 초안에 있는 작업을 짚으면 그 작업으로 새로 묶는다(저장은 가장 나은 초안의 것)."""
    script(liner, WBS_OK, pinned("A1020", frame_od=23), renamed("A2020"))
    r = await gen(ctx, llm, pins=[FRAME_BY])
    assert r.ok and [x.violations for x in r.rounds] == [1, 0] and pin_lines(r.assumptions) == []
    ids = [c["id"] for c in get_draft(session, r.draft_id).conditions_json]
    assert "in.milestone_by.A2020" in ids and "in.milestone_by.A1020" not in ids


async def test_new_binding_is_held_from_then_on(ctx, llm, liner):
    """새로 묶인 뒤에는 그 작업(A2020)이 고정이다 — 다음 회차가 다시 옮겨도(A1010) 무시한다."""
    script(liner, WBS_OK, pinned("A1020", frame_od=23), renamed("A2020", frame_od=22), renamed("A1010", frame_od=21))
    r = await gen(ctx, llm, pins=[FRAME_BY], max_rounds=3)
    assert not r.ok and [x.violations for x in r.rounds] == [1, 1, 1] and r.conflict == ["in.milestone_by.A2020"]


def test_held_bindings_go_first_in_the_pin_map():
    """고정된 묶음을 pin_map 앞에 둔다 — 첫 유효 줄이 이기므로, 묶였던 작업이 초안에 있으면 그 묶음이, 없으면 이 회차 줄이 쓰인다."""
    names = {"A1": "건축 심의", "A2": "골조"}
    merged = held_pin_map([{"n": 1, "activity_id": "A2"}], {1: "A1"})
    assert merged == [{"n": 1, "activity_id": "A1"}, {"n": 1, "activity_id": "A2"}]
    assert [c.id for c in pin_conditions([REVIEW], merged, {"A1", "A2"}, names)[0]] == ["in.start_on.A1"]
    assert [c.id for c in pin_conditions([REVIEW], merged, {"A2"}, names)[0]] == ["in.start_on.A2"]  # A1 이 없어졌다
    assert held_pin_map([], {}) == []


def test_lost_pins_are_only_the_ones_bound_before():
    pins, ids = [REVIEW, FRAME_BY], {"A2"}
    lost = Violation("in.pin.1", "못 박을 날짜 「심의 3월 15일 시작」을 묶었던 작업이 초안에서 없어졌습니다.", (), None)
    assert lost_pins(pins, {1: "A1"}, held_pin_map([], {1: "A1"}), ids) == [lost]  # 2번은 묶인 적이 없다 — 위반이 아니다
    assert lost_pins(pins, {1: "A1"}, held_pin_map([{"n": 1, "activity_id": "A2"}], {1: "A1"}), ids) == []  # 새로 짚었다
    assert lost_pins(pins, {1: "A2"}, held_pin_map([], {1: "A2"}), ids) == [] and lost_pins(pins, {}, [], ids) == []


async def test_pins_in_brief(ctx, llm, liner):
    script(liner, WBS_OK, pinned("A1020", "A1010"), WBS_OK, SCHED_OK)
    await gen(ctx, llm, pins=[REVIEW, FRAME_BY])
    listed = ("못 박을 날짜(해당 작업을 pin_map 에 번호로 짚는다):\n1. 심의 3월 15일 시작 — 시작 2027-03-15\n"
              "2. 골조 4월 5일까지 — 종료 2027-04-05")
    assert all(listed in user_text(liner, n) for n in (0, 1))  # WBS·스케줄 초안 요청 모두
    await gen(ctx, llm)
    assert "못 박을 날짜(해당 작업을 pin_map 에 번호로 짚는다):\n(없음)" in user_text(liner, 3)


def test_pin_conditions_bind_by_number():
    ids, names = {"A1", "A2"}, {"A1": "건축 심의", "A2": "골조"}
    rows = [{"n": 2, "activity_id": "A2"}, {"n": 1, "activity_id": "A1"}, {"n": 3, "activity_id": "A1"}]
    conditions, notes = pin_conditions([REVIEW, FRAME_BY], rows, ids, names)
    assert [(c.id, c.kind, c.params["date"], c.text) for c in conditions] == [
        ("in.start_on.A1", "start_on", "2027-03-15", "심의 3월 15일 시작"),
        ("in.milestone_by.A2", "milestone_by", "2027-04-05", "골조 4월 5일까지"),
    ]
    assert notes == [] and all((c.layer, c.source, c.enabled) == ("input", "생성 질문", True) for c in conditions)
    assert pin_conditions([], rows, ids, names) == ([], [])
    assert pin_conditions([REVIEW, FRAME_BY], [], ids, names) == ([], [unbound(REVIEW), unbound(FRAME_BY)])


def test_later_pin_on_the_same_activity_and_side_wins():
    """두 날짜가 같은 작업의 같은 쪽에 묶이면 뒤에 적힌 것만 조건이 되고, 앞의 것은 가정 줄로 알린다(같은 id 조건은 하나)."""
    late = {"text": "심의 3월 22일 시작", "side": "start", "date": date(2027, 3, 22)}
    rows = [{"n": 1, "activity_id": "A1"}, {"n": 2, "activity_id": "A1"}, {"n": 3, "activity_id": "A1"}]
    conditions, notes = pin_conditions([REVIEW, late, FRAME_BY], rows, {"A1"}, {"A1": "건축 심의"})
    assert [(c.id, c.params["date"], c.text) for c in conditions] == [
        ("in.start_on.A1", "2027-03-22", "심의 3월 22일 시작"), ("in.milestone_by.A1", "2027-04-05", "골조 4월 5일까지"),
    ]
    assert notes == [{"label": "못 박을 날짜 「심의 3월 15일 시작」", "source": "생성 질문",
                      "value": "같은 작업(A1 건축 심의)의 시작에 「심의 3월 22일 시작」도 묶여 뒤의 것만 못 박았습니다"}]


def test_schemas_always_ask_for_pin_map():
    for schema in (SCHEDULE_SCHEMA, REPAIR_SCHEMA):
        assert "pin_map" in schema["required"]
        row = schema["properties"]["pin_map"]["items"]
        assert row["properties"] == {"n": {"type": "integer"}, "activity_id": {"type": "string"}}  # 글(text)·날짜는 받지 않는다


def test_draft_prompts_explain_pin_map():
    pack = load("construction")
    for name in ("schedule", "repair"):
        line = next(x for x in system_prompt(name, pack).splitlines() if "pin_map" in x)
        assert "'못 박을 날짜'" in line and "번호" in line and "`{n" in line and "text" not in line


async def test_condition_pinned_to_a_missing_activity_ranks_as_a_lost_request(ctx, llm, liner):
    """보통 생성에서도: 못 박기 조건(milestone_by)이 가리키는 작업을 없앤 초안(「없는 액티비티를 가리킵니다」 — 어긴 양 0)이
    그 작업을 두고 3일 늦은 초안을 제치지 못한다."""
    by = input_condition("in.milestone_by.A1020", "milestone_by", {"activity_id": "A1020", "date": "2027-04-05"}, "골조 4월 5일까지")
    script(liner, WBS_OK, sched(23), renamed())
    r = await gen(ctx, llm, inputs=[by], max_rounds=2)
    assert not r.ok and [x.violations for x in r.rounds] == [1, 1] and r.conflict == ["in.milestone_by.A1020"]
    assert "A1020" in {a.id for a in r.schedule.activities} and [v.amount for v in r.report.violations] == [3]


# ── 초안을 바탕으로 고침 회차만(base) — 검토 창의 [에이전트에게 맞춰 달라고 하기] ────────────────

FRAME_PIN = {"removed": [], "start_pins": {}, "finish_pins": {"A1020": "2027-04-02"}}  # 골조(04-05 종료)를 04-02 까지로
LATE_PIN = "- [in.milestone_by.A1020] A1020 종료가 기한보다 2일 늦습니다. (A1020)"
FORM = act("A1015", "기초 거푸집", "1.1.1", 10, ["A1000"])
FIRE_ACT = act("A9", FIRE, "1.1.1", 2, ["A1000"])
REMOVED_FORM = "검토에서 뺀 작업(다시 넣지 않는다):\n- A1015 기초 거푸집"
READDED_FORM = "앞 답이 깨졌습니다: 검토에서 뺀 작업을 다시 넣었습니다: A1015"
DROPPED_FIRE = "요청한 작업 「소방 완공검사」이 초안에서 없어졌습니다."
KEEP_FIRE = "요청한 작업(없애지 않는다):\n- A9 소방 완공검사"


def with_form(frame_od: int = 20) -> dict:
    """기초 거푸집(A1015)이 철근 배근과 나란히 든 초안."""
    return sched(frame_od, frame_preds=("A1010", "A1015"), extra=[FORM])


def fire_draft(frame_od: int = 20) -> dict:
    """소방 완공검사(A9)가 든 초안(짝은 required_map 1번)."""
    return sched(frame_od, frame_preds=("A1010", "A9"), extra=[FIRE_ACT]) | {"required_map": fire_map("A9")}


async def reviewed(ctx, llm, liner, session, first: dict = SCHED_OK, edits: dict = FRAME_PIN, **more) -> ScheduleDraft:
    """바탕 초안: 보통 생성으로 만든 초안(LLM 요청 2번)에 검토 창이 저장하는 꼴로 고침(edits)을 둔다."""
    script(liner, WBS_OK, first)
    row = get_draft(session, (await gen(ctx, llm, **more)).draft_id)
    set_edits(session, row, edits)
    return row


async def fit(ctx, llm, row: ScheduleDraft, max_rounds: int = 5):
    return await generate(ctx, llm, domain=row.domain, level=row.level, request="맞춰 줘", max_rounds=max_rounds, base=row)


async def test_base_draft_runs_repair_only(ctx, llm, liner, session):
    """검토 수정(골조 종료를 04-02 로 못 박음 — 2일 늦음)을 넣은 일정에서 고침만 돈다: WBS·처음 초안 요청이 없다."""
    row = await reviewed(ctx, llm, liner, session)
    script(liner, sched(18))
    r = await fit(ctx, llm, row)
    assert len(liner.requests) == 3 and system_text(liner, 2) == system_prompt("repair", load("construction"))
    assert liner.bodies[2]["response_format"]["json_schema"]["schema"] == REPAIR_SCHEMA
    text = user_text(liner, 2)
    assert LATE_PIN in text and "요청: 맞춰 줘" in text and "[in.milestone_by.A1020 · milestone_by" in text  # 못 박기는 조건이다
    assert '{"id":"A1020","name":"1층 골조","kind":"task","wbs":"1.2.1","od":20' in text.split("지금 초안: ")[1]
    assert "못 박을 날짜가 묶인 액티비티" not in text and "검토에서 뺀 작업" not in text
    assert r.ok and r.rounds == [GenRound(1, 4, 0)] and r.draft_id != row.id and drafts(session) == 2
    assert run(r.schedule, [c.to_dict() for c in r.conditions]).rows["A1020"].ef == date(2027, 4, 2)


async def test_base_draft_of_a_general_domain_makes_no_profile_call(ctx, llm, liner, session):
    """전문 팩이 없는 분야의 초안도 고침 요청만 보낸다 — 분야 프로필을 다시 합성하지 않는다. 새 초안은 그 분야 그대로."""
    row = await reviewed(ctx, llm, liner, session)
    row.domain = "rnd"
    session.commit()
    script(liner, sched(18))
    r = await fit(ctx, llm, row)
    assert r.ok and len(liner.requests) == 3 and get_draft(session, r.draft_id).domain == "rnd"
    assert liner.bodies[2]["response_format"]["json_schema"]["schema"] == REPAIR_SCHEMA


async def test_fitted_draft_is_a_new_row_with_the_edits_baked_in(ctx, llm, liner, session):
    """새 초안: 같은 분야·정밀도·대화, 검토 수정은 일정·조건에 녹아 있고 edits 는 빈다. 바탕 초안은 그대로다."""
    row = await reviewed(ctx, llm, liner, session, assumptions=[{"label": "층수", "value": "5층", "source": "가정"}])
    before = (dict(row.schedule_json), list(row.conditions_json), list(row.assumptions_json))
    script(liner, sched(18))
    new = get_draft(session, (await fit(ctx, llm, row)).draft_id)
    assert (new.domain, new.level, new.chat_session_id) == (row.domain, row.level, row.chat_session_id)
    assert review_of(new) == {"required": [], "edits": {}, "import": None,
                              "proposals": {"relations": [], "activities": [], "discarded": 0}}
    assert new.report_json["violations"] == []
    pin = next(c for c in new.conditions_json if c["id"] == "in.milestone_by.A1020")
    assert pin["params"] == {"activity_id": "A1020", "date": "2027-04-02"} and pin["source"] == "초안 검토"
    assert [c["id"] for c in new.conditions_json][:-1] == [c["id"] for c in row.conditions_json]
    assert new.assumptions_json == [*row.assumptions_json, {
        "label": "A1020 1층 골조 기간", "value": "조건을 맞추려 20일 → 18일(근무일)로 줄였습니다 — 확인 필요", "source": "고침"}]
    session.refresh(row)
    assert (row.schedule_json, row.conditions_json, row.assumptions_json) == before
    assert review_of(row)["edits"] == FRAME_PIN and row.used_at is None


async def test_base_draft_keeps_review_removals(ctx, llm, liner, session):
    """검토에서 뺀 작업은 고칠 바탕에 없고, 고침 글에 「다시 넣지 않는다」 목록으로 간다. 새 초안에도 없다."""
    row = await reviewed(ctx, llm, liner, session, first=with_form(), edits=FRAME_PIN | {"removed": ["A1015"]})
    script(liner, sched(18))
    r = await fit(ctx, llm, row)
    text = user_text(liner, 2)
    assert text.endswith(REMOVED_FORM) and "A1015" not in text.split("지금 초안: ")[1].split("\n")[0]
    assert r.ok and "A1015" not in {a.id for a in r.schedule.activities}
    assert "A1015" not in {a["id"] for a in get_draft(session, r.draft_id).schedule_json["activities"]}


async def test_readding_a_removed_activity_is_a_broken_round(ctx, llm, liner, session):
    """고침 답이 뺀 작업의 id 를 다시 내면 그 회차는 깨진 초안(-1)이고, 까닭이 다음 고침으로 간다."""
    row = await reviewed(ctx, llm, liner, session, first=with_form(), edits=FRAME_PIN | {"removed": ["A1015"]})
    script(liner, with_form(18), sched(18))
    r = await fit(ctx, llm, row)
    assert [x.violations for x in r.rounds] == [-1, 0] and r.ok and len(liner.requests) == 4
    assert READDED_FORM in user_text(liner, 3) and user_text(liner, 3).endswith(REMOVED_FORM)
    assert "A1015" not in {a.id for a in r.schedule.activities}


async def test_readded_activity_alone_leaves_no_draft(ctx, llm, liner, session):
    row = await reviewed(ctx, llm, liner, session, first=with_form(), edits=FRAME_PIN | {"removed": ["A1015"]})
    script(liner, with_form(18), with_form(18))
    r = await fit(ctx, llm, row, max_rounds=2)
    assert not r.ok and r.draft_id is None and [x.violations for x in r.rounds] == [-1, -1] and drafts(session) == 1


async def test_required_activity_dropped_by_the_repair_is_a_violation(ctx, llm, liner, session):
    """요청한 작업(짝지은 id)이 고친 초안에서 없어지면 위반(in.required.n)으로 고침 회차에 간다 — LLM 의 required_map 은 읽지 않는다."""
    row = await reviewed(ctx, llm, liner, session, first=fire_draft(), required=[FIRE])
    script(liner, sched(18) | {"required_map": fire_map("A1010")}, fire_draft(18) | {"required_map": []})
    r = await fit(ctx, llm, row)
    assert [x.violations for x in r.rounds] == [1, 0] and r.ok
    assert f"- [in.required.1] {DROPPED_FIRE}" in user_text(liner, 3)
    assert user_text(liner, 2).endswith(KEEP_FIRE) and user_text(liner, 3).endswith(KEEP_FIRE)
    assert review_of(get_draft(session, r.draft_id))["required"] == kept("A9")


async def test_repair_text_names_the_required_activities_up_front(ctx, llm, liner, session):
    """고침 글에 요청한 작업(초안에 살아 있는 짝 — 초안 순서, 겹침 없이)을 미리 알린다. 뺀 작업 단락과 같은 자리다."""
    both = sched(frame_preds=("A1010", "A1015", "A9"), extra=[FORM, FIRE_ACT])
    maps = {"required_map": [{"n": 1, "activity_ids": ["A1020", "A9"]}, {"n": 2, "activity_ids": ["A9", "A1015"]}]}
    row = await reviewed(ctx, llm, liner, session, first=both | maps, edits=FRAME_PIN | {"removed": ["A1015"]},
                         required=[FIRE, "거푸집"])
    script(liner, sched(18, frame_preds=("A1010", "A9"), extra=[FIRE_ACT]))
    r = await fit(ctx, llm, row)
    assert r.ok and user_text(liner, 2).endswith(f"{REMOVED_FORM}\n요청한 작업(없애지 않는다):\n- A9 소방 완공검사\n- A1020 1층 골조")


async def test_repair_text_has_no_required_paragraph_without_living_required_activities(ctx, llm, liner, session):
    """요청한 작업이 없거나(1) 사용자가 검토에서 모두 뺐으면(2) 단락을 붙이지 않는다."""
    row = await reviewed(ctx, llm, liner, session)
    script(liner, sched(18))
    await fit(ctx, llm, row)
    assert "요청한 작업(없애지 않는다)" not in user_text(liner, 2)
    row = await reviewed(ctx, llm, liner, session, first=fire_draft(), edits=FRAME_PIN | {"removed": ["A9"]}, required=[FIRE])
    script(liner, sched(18))
    await fit(ctx, llm, row)
    assert "요청한 작업(없애지 않는다)" not in user_text(liner, 5) and "검토에서 뺀 작업" in user_text(liner, 5)


async def test_fit_that_lost_a_required_activity_ranks_below_a_late_one(ctx, llm, liner, session):
    """요청한 작업을 두고 1일 늦은 초안이, 그 작업을 없애 날짜를 맞춘 초안보다 낫다."""
    row = await reviewed(ctx, llm, liner, session, first=fire_draft(), required=[FIRE])
    script(liner, fire_draft(19), sched(18))
    r = await fit(ctx, llm, row, max_rounds=2)
    assert not r.ok and [x.violations for x in r.rounds] == [1, 1] and r.conflict == ["in.milestone_by.A1020"]
    assert "A9" in {a.id for a in r.schedule.activities} and r.report.violations[0].amount == 1


async def test_fitted_draft_stores_only_the_required_ids_it_has(ctx, llm, liner, session):
    """새 초안의 짝에는 그 초안에 있는 id 만 남는다(보통 생성과 같은 계약) — 잃은 항목은 짝이 비고 위반은 보고서에 남는다."""
    row = await reviewed(ctx, llm, liner, session, first=fire_draft(), required=[FIRE])
    script(liner, sched(18))
    r = await fit(ctx, llm, row, max_rounds=1)
    assert not r.ok and r.conflict == ["in.required.1"]
    new = get_draft(session, r.draft_id)
    assert review_of(new)["required"] == kept() and review_of(row)["required"] == kept("A9")
    assert [v["condition_id"] for v in new.report_json["violations"]] == ["in.required.1"]


async def test_base_schedule_constraints_stay_on_the_same_activities(ctx, llm, liner, session):
    """바탕 일정의 작업 제약(가져온 파일의 SNET·FNLT)은 LLM 이 내지 않는 칸이다 — 고친 초안의 같은 id 작업이 그대로 지닌다."""
    row = await reviewed(ctx, llm, liner, session)
    snet = Constraint("SNET", date(2027, 3, 8))
    drafted = from_json(row.schedule_json)
    acts = tuple(replace(a, constraint=snet) if a.id == "A1010" else a for a in drafted.activities)
    row.schedule_json = to_json(replace(drafted, activities=acts))
    session.commit()
    script(liner, sched(13))
    r = await fit(ctx, llm, row)
    assert "A1020 종료가 기한보다 7일 늦습니다." in user_text(liner, 2)  # 바탕 일정은 제약을 넣어 점검했다(03-08 시작)
    assert {a.id: a.constraint for a in r.schedule.activities} == {"A1000": None, "A1010": snet, "A1020": None, "A1030": None}
    assert r.ok and run(r.schedule, [c.to_dict() for c in r.conditions]).rows["A1010"].es == date(2027, 3, 8)
    stored = from_json(get_draft(session, r.draft_id).schedule_json)
    assert next(a for a in stored.activities if a.id == "A1010").constraint == snet


async def test_required_activity_removed_in_review_is_not_asked_back(ctx, llm, liner, session):
    """사용자가 검토에서 뺀 요청 작업은 지키라고 하지 않는다 — 고침 글에 「초안에 없습니다」도 번호 단락도 없고, 새 초안의
    요청 목록에도 남기지 않는다(새 초안의 검토·맞춤이 사용자가 뺀 것을 빠진 요청으로 되묻지 않게)."""
    row = await reviewed(ctx, llm, liner, session, first=fire_draft(), edits=FRAME_PIN | {"removed": ["A9"]}, required=[FIRE])
    script(liner, sched(18))
    r = await fit(ctx, llm, row)
    assert r.ok and [x.violations for x in r.rounds] == [0]
    assert MISSING_FIRE not in user_text(liner, 2) and UNMATCHED_HEAD not in user_text(liner, 2)
    assert review_of(get_draft(session, r.draft_id))["required"] == []


async def test_only_a_required_item_removed_in_review_is_nothing_to_fix(ctx, llm, liner, session):
    """다른 위반 없이 사용자가 요청 작업만 뺀 초안은 맞출 것이 없다 — LLM 을 부르지 않는다."""
    row = await reviewed(ctx, llm, liner, session, first=fire_draft(), edits={"removed": ["A9"]}, required=[FIRE])
    with pytest.raises(NothingToFix):
        await fit(ctx, llm, row)
    assert len(liner.requests) == 2


# 바탕 방식에서도 처음부터 짝이 없던 요청 작업(생성이 끝내 넣지 못한 것)은 보통 생성처럼 다룬다: 고침 글에 번호로 싣고,
# 답의 required_map 그 번호 줄을 읽어 그 id 가 초안에 있는지 코드가 본다.

ASK_FIRE = f"{UNMATCHED_HEAD}\n- 1번 소방 완공검사"


async def never_matched(ctx, llm, liner, session, edits: dict | None = None, first: dict | None = None,
                        required: tuple[str, ...] = (FIRE,)) -> ScheduleDraft:
    """요청한 작업(소방 완공검사)을 끝내 넣지 못한 초안 — 그 항목의 짝이 비어 있다(LLM 요청 2번)."""
    row = await reviewed(ctx, llm, liner, session, first=first or sched() | {"required_map": []}, edits=edits or {},
                         max_rounds=1, required=list(required))
    assert [v["message"] for v in row.report_json["violations"]] == [MISSING_FIRE]
    return row


async def test_never_matched_required_item_is_asked_for_in_the_first_repair(ctx, llm, liner, session):
    """다른 위반이 없어도 맞출 것이 있다(NothingToFix 가 아니다): 첫 고침 글이 그 작업을 위반 줄과 번호 단락으로 알리고,
    넣고 그 번호로 짝지은 답이면 위반이 풀려 그 id 가 새 초안에 남는다."""
    row = await never_matched(ctx, llm, liner, session)
    assert review_of(row)["required"] == kept()
    script(liner, with_fire(fire_map("A9")))
    r = await fit(ctx, llm, row)
    text = user_text(liner, 2)
    assert f"- [in.required.1] {MISSING_FIRE}" in text and text.endswith(ASK_FIRE)
    assert "반드시 포함할 작업:\n(없음)" in text  # 일감 글의 목록이 아니라 고침 글의 번호 단락으로 알린다
    assert r.ok and r.rounds == [GenRound(1, 5, 0)] and r.conflict == [] and len(liner.requests) == 3
    new = get_draft(session, r.draft_id)
    assert review_of(new)["required"] == kept("A9") and new.report_json["violations"] == []


async def test_never_matched_required_item_left_out_again_stays_a_violation(ctx, llm, liner, session):
    """넣지 않은 답·없는 id 를 짝지은 답은 위반(in.required.n, 「초안에 없습니다」)으로 남는다 — 새 초안은 ok 가 아니다."""
    row = await never_matched(ctx, llm, liner, session)
    script(liner, sched(), sched() | {"required_map": fire_map("Z1")}, sched())
    r = await fit(ctx, llm, row)
    assert not r.ok and [x.violations for x in r.rounds] == [1, 1] and len(liner.requests) == 4  # 같은 위반 두 번 → 멈춤
    assert r.conflict == ["in.required.1"] and r.report.violations == [Violation("in.required.1", MISSING_FIRE, (), None)]
    assert f"- [in.required.1] {MISSING_FIRE}" in user_text(liner, 3) and user_text(liner, 3).endswith(ASK_FIRE)
    new = get_draft(session, r.draft_id)
    assert review_of(new)["required"] == kept()  # 짝은 여전히 비어 있다 — 다음 검토·맞춤이 다시 알린다
    assert [v["condition_id"] for v in new.report_json["violations"]] == ["in.required.1"]


async def test_never_matched_item_keeps_its_stored_number_and_matched_items_stay_code_only(ctx, llm, liner, session):
    """번호는 저장된 차례 그대로(둘째 항목은 2번). 짝이 있던 항목(1번)은 여전히 코드만 본다 — 답의 required_map 1번 줄은 읽지 않는다."""
    first = sched() | {"required_map": fire_map("A1020")}  # 1번 「골조」는 A1020, 2번 「소방 완공검사」는 짝 없음
    row = await never_matched(ctx, llm, liner, session, first=first, required=("골조", FIRE))
    assert [v["condition_id"] for v in row.report_json["violations"]] == ["in.required.2"]
    script(liner, with_fire([*fire_map("Z1"), *fire_map("A9", n=2)]))
    r = await fit(ctx, llm, row)
    text = user_text(liner, 2)
    assert f"- [in.required.2] {MISSING_FIRE}" in text and "in.required.1" not in text
    assert text.endswith(f"{REQUIRED_HEAD}\n- A1020 1층 골조\n{UNMATCHED_HEAD}\n- 2번 소방 완공검사")
    assert r.ok and review_of(get_draft(session, r.draft_id))["required"] == [
        {"item": "골조", "activity_ids": ["A1020"]}, {"item": FIRE, "activity_ids": ["A9"]}]


async def test_fit_that_left_out_a_never_matched_item_ranks_below_a_late_one(ctx, llm, liner, session):
    """요청한 작업을 넣고 1일 늦은 초안이, 그 작업 없이 날짜만 맞춘 초안보다 낫다(잃은 요청으로 센다)."""
    row = await never_matched(ctx, llm, liner, session, edits=FRAME_PIN)
    script(liner, fire_draft(19), sched(18))
    r = await fit(ctx, llm, row, max_rounds=2)
    assert f"- [in.required.1] {MISSING_FIRE}" in user_text(liner, 2) and LATE_PIN in user_text(liner, 2)
    assert not r.ok and [x.violations for x in r.rounds] == [1, 1] and r.conflict == ["in.milestone_by.A1020"]
    assert review_of(get_draft(session, r.draft_id))["required"] == kept("A9")


def test_repair_prompt_explains_the_unmatched_paragraph():
    """고침 글 끝 단락(처음부터 짝이 없던 요청 작업)의 번호가 required_map 에 적을 번호라는 것을 고침 지시문이 알린다."""
    head = UNMATCHED_HEAD.split("(")[0]
    line = next((x for x in system_prompt("repair", load("construction")).splitlines() if head in x), "")
    assert "required_map" in line and "번호" in line


def test_unmatched_required_numbers():
    """짝이 일정에 하나도 없고 검토에서 뺀 것도 아닌 항목의 번호(저장된 차례, 1부터)."""
    required = [{"item": "가", "activity_ids": ["A"]}, {"item": "나", "activity_ids": []}, {"item": "다", "activity_ids": ["X"]},
                {"item": "라", "activity_ids": ["Z"]}, {"item": "마"}, {"item": "바", "activity_ids": ["X", "A"]}]
    assert unmatched_required(required, removed={"X"}, ids={"A", "B"}) == [2, 4, 5]
    assert unmatched_required([], removed=set(), ids={"A"}) == []


async def test_fit_that_deleted_a_pinned_activity_ranks_below_a_late_one(ctx, llm, liner, session):
    """못 박은 작업을 없앤 초안(「없는 액티비티를 가리킵니다」 — 어긴 양 0)이 그 작업을 두고 1일 늦은 초안을 제치지 못한다."""
    row = await reviewed(ctx, llm, liner, session)
    script(liner, sched(19), renamed())
    r = await fit(ctx, llm, row, max_rounds=2)
    assert not r.ok and [x.violations for x in r.rounds] == [1, 1] and r.conflict == ["in.milestone_by.A1020"]
    assert "A1020" in {a.id for a in r.schedule.activities} and [v.amount for v in r.report.violations] == [1]


async def test_nothing_to_fix_calls_no_llm(ctx, llm, liner, session):
    """바탕 초안(검토 수정 포함)에 위반이 없으면 LLM 을 부르지 않고 초안도 만들지 않는다."""
    on_time = {"removed": [], "start_pins": {}, "finish_pins": {"A1020": "2027-04-05"}}
    for edits in ({}, on_time):
        row = await reviewed(ctx, llm, liner, session, edits=edits)
        asked, made = len(liner.requests), drafts(session)
        with pytest.raises(NothingToFix):
            await fit(ctx, llm, row)
        assert len(liner.requests) == asked and drafts(session) == made


async def test_base_draft_that_cannot_be_computed_is_still_repaired(ctx, llm, liner, session):
    """바탕 일정이 계산되지 않아도(한 해 내내 타설 금지 — 일할 날이 없다) 점검한 위반을 첫 고침 글로 주고 고친다."""
    never = input_condition("in.blocked_period.타설", "blocked_period",
                            {"start_md": [1, 1], "end_md": [12, 31], "tag": "타설"}, "한 해 내내 타설 금지")
    pour = sched(extra=[act("A1015", "기초 타설", "1.1.1", 3, ["A1000"], tags=["타설"])], frame_preds=("A1010", "A1015"))
    row = await reviewed(ctx, llm, liner, session, first=pour, edits={}, inputs=[never], max_rounds=1)
    assert [v["condition_id"] for v in row.report_json["violations"]] == ["base.calendar"]
    script(liner, SCHED_OK)
    r = await fit(ctx, llm, row)
    text = user_text(liner, 2)
    assert "- [base.calendar] " in text and "코드가 계산한 결과" not in text
    assert r.ok and r.rounds == [GenRound(1, 4, 0)]


async def test_fit_no_better_than_the_base_still_makes_a_draft_and_says_so(ctx, llm, liner, session):
    """고친 초안이 바탕보다 낫지 않아도(같은 2일 늦음이 두 회차) 가장 나은 고친 초안을 새 줄로 만들고 까닭을 알린다.
    바탕 초안의 위반은 회차로 세지 않는다 — 첫 고침 답이 바탕과 같아도 한 번 더 고친다."""
    row = await reviewed(ctx, llm, liner, session)
    script(liner, sched(20), sched(20), sched(18))
    r = await fit(ctx, llm, row)
    assert not r.ok and [x.violations for x in r.rounds] == [1, 1] and len(liner.requests) == 4
    assert r.draft_id not in (None, row.id) and r.conflict == ["in.milestone_by.A1020"]
    assert r.reason == "같은 위반이 두 회차 이어져 고치기를 멈췄습니다. 조건을 모두 맞추지 못했습니다."


class WatchingLiner(FakeLiner):
    """답하기 전에 부른 쪽 세션에 쓰기(쌓인 변경·열린 쓰기 트랜잭션)가 있는지 적는다."""

    def __init__(self, session) -> None:
        super().__init__()
        self.session = session
        self.pending: list[bool] = []

    async def _handle(self, request: httpx.Request) -> httpx.Response:
        s = self.session
        open_write = s.connection().connection.dbapi_connection.in_transaction
        self.pending.append(bool(s.new or s.dirty or s.deleted) or open_write)
        return await super()._handle(request)


async def test_no_pending_writes_while_llm_call_is_in_flight(ctx, session):
    from app.llm.client import LlmClient
    from tests.llm_doubles import add_connection

    add_connection(session)
    watch = WatchingLiner(session)
    script(watch, WBS_OK, SCHED_CYCLE, SCHED_LATE_BY_3, SCHED_OK)
    r = await gen(ctx, LlmClient(session, transport=watch.transport), inputs=[FINISH_BY])
    assert r.ok and watch.pending == [False] * 4
    assert session.scalar(select(func.count()).select_from(LlmCall)) == 4  # 기록이 막히지 않았다


async def test_calls_use_hard_purpose_and_strict_schemas(ctx, llm, liner):
    script(liner, WBS_OK, SCHED_LATE_BY_3, SCHED_OK)
    await gen(ctx, llm, inputs=[FINISH_BY])
    formats = [b["response_format"]["json_schema"] for b in liner.bodies]
    assert [f["schema"] for f in formats] == [WBS_SCHEMA, SCHEDULE_SCHEMA, REPAIR_SCHEMA]
    assert all(f["strict"] is True for f in formats)
    assert all(b["routing_strategy"] == "quality" for b in liner.bodies)  # hard


def _strict(schema: dict) -> bool:
    """strict 모드 규칙: 객체마다 모든 속성이 required, additionalProperties false."""
    if "anyOf" in schema:
        return all(_strict(s) for s in schema["anyOf"])
    if schema.get("type") == "object":
        props = schema["properties"]
        own = set(schema["required"]) == set(props) and schema["additionalProperties"] is False
        return own and all(_strict(p) for p in props.values())
    if schema.get("type") == "array":
        return _strict(schema["items"])
    return True


def test_schemas_follow_strict_rules():
    assert all(_strict(s) for s in (WBS_SCHEMA, SCHEDULE_SCHEMA, REPAIR_SCHEMA))
    assert "date" not in str(SCHEDULE_SCHEMA) and "es" not in SCHEDULE_SCHEMA["properties"]


def test_prompts_include_levels_domain_and_date_rule():
    pack = load("construction")
    for name in ("extract", "wbs", "schedule", "repair"):
        text = system_prompt(name, pack)
        assert levels_prompt() in text and pack.prompt() in text and DATE_RULE in text
    assert DATE_RULE == "날짜는 계산하지 않는다 — 기간(근무일)과 선후 관계만 낸다"


async def test_system_prompts_are_sent(ctx, llm, liner):
    script(liner, WBS_OK, SCHED_LATE_BY_3, SCHED_OK)
    await gen(ctx, llm, inputs=[FINISH_BY])
    pack = load("construction")
    assert [system_text(liner, n) for n in range(3)] == [
        system_prompt("wbs", pack), system_prompt("schedule", pack), system_prompt("repair", pack)
    ]
