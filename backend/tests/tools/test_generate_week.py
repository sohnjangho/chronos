"""일정 생성의 주 근무일 질문(고침 D′): 코드가 붙이는 질문이 셋(꼭 넣을 작업 · 꼭 지킬 날짜 · 주 근무일)이고 대화 안 카드로
나온다. 답은 코드가 대화에서 읽어 입력 조건 calendar(출처 「생성 질문」)로 넣는다 — 차례는 답 → 요청 글에서 뽑은 calendar
조건 → 분야 기본값. 공휴일은 건드리지 않는다. 자료는 모두 가상."""

import json
from dataclasses import replace

import pytest

import app.tools.generate as generate_tools
from app.agent import must_ask
from app.llm.client import LlmClient
from app.store import chats
from app.store.drafts import get_draft
from app.store.tables import WorkflowRun, WorkflowStep
from app.tools.registry import call
from tests.agent.test_universal_scheduling import _profile_reply
from tests.approval_doubles import make_draft
from tests.gen_doubles import SCHED_OK, START_FACT, WBS_OK, act, script
from tests.llm_doubles import FakeLiner, add_connection

WEEK = "이 일정은 한 주에 며칠 일하나요?"


@pytest.fixture
def liner() -> FakeLiner:
    return FakeLiner()


@pytest.fixture(autouse=True)
def fake_llm(session, liner, monkeypatch):
    add_connection(session)
    monkeypatch.setattr(generate_tools, "client_for", lambda ctx: LlmClient(ctx.session, transport=liner.transport))


@pytest.fixture
def cx(ctx, session):
    chat = chats.create_chat(session, user_id=ctx.user.id)
    session.commit()
    return replace(ctx, chat_session_id=chat.id)


def ask(**over) -> dict:
    return {"purpose": "generate", "title": "일정 만들기 전 확인", "domain": "construction", "level": "L3",
            "questions": [], **over}


def said(session, cx, answer: str) -> None:
    text = ("카드 질문에 답합니다.\n- 꼭 들어가야 하는 작업이 있나요?: 없음\n"
            f"- 꼭 지켜야 하는 날짜가 있나요? (예: 심의 3월 15일 시작, 준공 11월 30일까지): 없음\n- {WEEK}: {answer}")
    chats.add_message(session, cx.chat_session_id, "user", {"kind": "text", "text": text})
    session.commit()


def calendar(days: int, source: str = "프롬프트") -> dict:
    return {"id": "in.calendar", "layer": "input", "kind": "calendar", "params": {"days_per_week": days, "holidays": "KR"},
            "text": f"주 {days}일 근무", "source": source}


async def generated(cx, liner, session, conditions=()) -> tuple[list[dict], dict]:
    script(liner, WBS_OK, SCHED_OK)
    r = await call("generate.run", {"domain": "construction", "level": "L3", "request": "5층 사무동", "facts": [START_FACT],
                                    "conditions": list(conditions), "assumptions": []}, cx)
    assert r.ok, r.error
    draft = get_draft(session, r.output["draft_id"])
    return [c for c in draft.conditions_json if c["kind"] == "calendar" and c["layer"] == "input"], draft.schedule_json


async def test_the_three_code_questions_come_as_a_card_with_the_domain_week_recommended(cx, events):
    r = await call("ask.questionnaire", ask(), cx)
    assert r.ok, r.error
    assert r.output["mode"] == "card"
    [card] = [e.data for e in events if e.type == "card"]
    assert [q["id"] for q in card["questions"]] == ["must_activities", "must_dates", "must_week_days"]
    week = card["questions"][2]
    assert (week["question"], week["allow_free"], week["prefill"]) == (WEEK, False, None)  # 고르기만(검토 I1)
    assert [(o["label"], o["recommended"]) for o in week["options"]] == [("주 5일", False), ("주 6일", True), ("주 7일", False)]


async def test_four_questions_still_open_the_questionnaire(cx):
    one = {"id": "floors", "group": "범위", "question": "몇 층인가요?", "why": "규모", "options": [], "allow_free": True,
           "assumption": "5층"}
    r = await call("ask.questionnaire", ask(questions=[one]), cx)
    assert r.ok, r.error
    assert (r.output["mode"], r.output["total"]) == ("questionnaire", 4)


async def test_the_week_answer_becomes_a_calendar_condition(cx, liner, session):
    said(session, cx, "주 5일")
    got, _ = await generated(cx, liner, session)
    assert [(c["params"], c["source"]) for c in got] == [({"days_per_week": 5, "holidays": "KR"}, "생성 질문")]


async def test_without_an_answer_the_requests_calendar_condition_stays(cx, liner, session):
    said(session, cx, "답하지 않음 (가정: 분야 기본 주 6일)")
    got, _ = await generated(cx, liner, session, [calendar(5)])
    assert [(c["params"]["days_per_week"], c["source"]) for c in got] == [(5, "프롬프트")]


async def test_without_either_the_domain_calendar_is_used(cx, liner, session):
    got, schedule = await generated(cx, liner, session)
    assert got == [] and schedule["calendar"]["days_per_week"] == 6


async def test_the_answer_wins_over_the_request(cx, liner, session):
    said(session, cx, "주 7일")
    got, _ = await generated(cx, liner, session, [calendar(5)])
    assert [(c["params"]["days_per_week"], c["source"]) for c in got] == [(7, "생성 질문")]


# 까닭: 검토 I4 — 이름대로 초안을 만든 뒤를 본다
async def test_week_answers_after_the_last_draft_only_are_read(cx, liner, session):
    assert must_ask.generation_week(session, cx.chat_session_id).days is None
    said(session, cx, "주 6일")
    assert must_ask.generation_week(session, cx.chat_session_id).days == 6
    got, _ = await generated(cx, liner, session)  # 그 답으로 초안을 만든다
    assert got[0]["params"]["days_per_week"] == 6
    assert must_ask.generation_week(session, cx.chat_session_id).days is None  # 다음 일정에는 앞 답을 쓰지 않는다


@pytest.mark.parametrize(("text", "days"), [
    ("주 5일", 5), ("주 7일", 7), ("6", 6), (" 주 6일 ", 6),
    ("주 5일이 아니라 6일", None), ("6일", None), ("주5일", None), ("격주 토요일", None), ("주 4일", None),
    ("답하지 않음 (가정: 분야 기본 주 6일)", None),
])
def test_only_the_exact_option_label_or_value_is_read(text, days):
    """검토 I1: 첫 숫자만 집지 않는다 — 선택지 이름표·값과 정확히 같은 글만."""
    assert must_ask.week_of(text) == days


async def test_an_unreadable_answer_is_told_not_dropped(cx, liner, session):
    """옛 카드·손으로 친 글처럼 읽지 못한 답: 조건은 그대로(요청 → 분야 기본) 두고 가정 줄로 알린다."""
    said(session, cx, "주 5일이 아니라 6일")
    script(liner, WBS_OK, SCHED_OK)
    r = await call("generate.run", {"domain": "construction", "level": "L3", "request": "5층 사무동", "facts": [START_FACT],
                                    "conditions": [], "assumptions": []}, cx)
    assert r.ok, r.error
    assert {"label": "주 근무일", "value": "주 근무일 답을 읽지 못해 주 6일(분야 기본)로 했습니다 — 바꾸려면 말씀해 주세요",
            "source": "생성 질문", "evidence_ids": []} in r.output["assumptions"]
    draft = get_draft(session, r.output["draft_id"])
    assert [c for c in draft.conditions_json if c["kind"] == "calendar" and c["layer"] == "input"] == []


def extracted(session, cx, *conditions: dict) -> None:
    """이 대화에서 generate.extract_conditions 가 요청 글에서 조건을 뽑은 기록(루프의 실행 기록 꼴)."""
    run = WorkflowRun(chat_session_id=cx.chat_session_id, title="일정 만들기", request="5층 사무동 주 5일로", status="done")
    session.add(run)
    session.flush()
    session.add(WorkflowStep(run_id=run.id, n=1, tool="generate.extract_conditions", status="done",
                             output_json=json.dumps({"conditions": list(conditions)}, ensure_ascii=False)))
    session.commit()


async def test_the_card_recommends_the_week_read_from_the_request(cx, events, session):
    """검토 I2: 요청 글에서 뽑은 calendar 조건(코드가 실행 기록에서 읽는다)이 권장이고 「답하지 않으면」 글도 같은 값."""
    extracted(session, cx, calendar(5))
    r = await call("ask.questionnaire", ask(), cx)
    assert r.ok, r.error
    week = r.output["questions"][2]
    assert [(o["label"], o["recommended"]) for o in week["options"]] == [("주 5일", True), ("주 6일", False), ("주 7일", False)]
    assert week["assumption"] == "요청에서 주 5일이라고 하셨습니다 — 주 5일로 만듭니다"


async def test_a_domain_without_a_pack_keeps_the_week_the_card_showed(cx, events, liner, session):
    """검토 I2: 전문 팩이 없는 분야(rnd — 카드는 범용 기본 주 5일)에서 답하지 않으면, LLM 이 만든 분야 프로필이 주 7일을
    골라도 카드가 말한 주 5일이 쓰인다(calendar 입력 조건, 출처 「가정」)."""
    asked = await call("ask.questionnaire", ask(domain="rnd"), cx)
    assert asked.ok, asked.error
    shown = asked.output["questions"][2]
    assert (shown["assumption"], [o["value"] for o in shown["options"] if o["recommended"]]) == ("분야 기본 주 5일", ["5"])
    for e in events:  # 루프가 하듯 카드 사건을 대화에 남긴다
        chats.add_message(session, cx.chat_session_id, "event", {"type": e.type, "data": e.data})
    session.commit()
    draft = {"activities": [act("A1000", "착수", "1.1", 0, kind="start_ms"), act("A1010", "시험", "1.1", 10, ["A1000"]),
                            act("A1020", "완료", "2.1", 0, ["A1010"], kind="finish_ms")]}
    wbs = {"wbs": [{"code": "1", "name": "기획", "parent": None}, {"code": "1.1", "name": "조사", "parent": "1"},
                   {"code": "2", "name": "검증", "parent": None}, {"code": "2.1", "name": "시험", "parent": "2"}]}
    script(liner, {**_profile_reply("R&D", "researcher", "연구원"), "days_per_week": 7}, wbs, draft)
    r = await call("generate.run", {"domain": "rnd", "level": "L3", "request": "배터리 R&D", "facts": [START_FACT],
                                    "conditions": [], "assumptions": []}, cx)
    assert r.ok, r.error
    got = [c for c in get_draft(session, r.output["draft_id"]).conditions_json if c["kind"] == "calendar" and c["layer"] == "input"]
    assert [(c["params"]["days_per_week"], c["source"]) for c in got] == [(5, "가정")]


# ── 묶음 2 최종 검토(batch2-fix-rulings) ──────────────────────────────


def card(session, cx, days: int = 6) -> None:
    """루프가 저장하는 꼴의 생성 주 근무일 질문 카드(event 메시지)."""
    data = {"kind": "mini_questions", "title": "일정 만들기 전 확인",
            "questions": [must_ask.week_question(days).model_dump(mode="json")]}
    chats.add_message(session, cx.chat_session_id, "event", {"type": "card", "data": data})
    session.commit()


async def test_a_remake_without_a_new_card_keeps_the_last_drafts_week(cx, liner, session):
    """검토 A: 승인 거부 뒤 다시 만들기(문이 다시 묻지 않음 — 카드도 답도 없고, 모델이 calendar 조건을 넘기지 않음)는 이 대화
    가장 최근 초안의 주 근무일(주 5일, 건설 기본은 6)을 이어 쓴다."""
    said(session, cx, "주 5일")
    first, _ = await generated(cx, liner, session)
    assert [(c["params"]["days_per_week"], c["source"]) for c in first] == [(5, "생성 질문")]
    again, _ = await generated(cx, liner, session)
    assert [(c["params"], c["source"]) for c in again] == [({"days_per_week": 5, "holidays": "KR"}, "생성 질문")]


async def test_a_new_week_card_after_the_draft_stops_the_carry_over(cx, liner, session):
    """검토 A: 가장 최근 초안 뒤에 주 근무일을 다시 물었으면(새 생성) 앞 초안의 값을 잇지 않는다 — 답하지 않으면 분야 기본."""
    said(session, cx, "주 5일")
    await generated(cx, liner, session)
    card(session, cx, 6)
    got, schedule = await generated(cx, liner, session)
    assert got == [] and schedule["calendar"]["days_per_week"] == 6


async def test_a_specialty_domain_keeps_the_request_week_the_card_showed(cx, events, liner, session):
    """검토 B: 건설(전문 팩)에서 카드가 「요청에서 주 5일 — 주 5일로 만듭니다」라고 보였고 답하지 않았는데 모델이 calendar 조건을
    빠뜨려도, 카드에 보인 주 5일(분야 기본 6 과 다름)이 calendar 입력 조건(출처 「가정」)으로 들어간다."""
    extracted(session, cx, calendar(5))
    asked = await call("ask.questionnaire", ask(), cx)
    assert asked.ok, asked.error
    for e in events:  # 루프가 하듯 카드 사건을 대화에 남긴다
        chats.add_message(session, cx.chat_session_id, "event", {"type": e.type, "data": e.data})
    session.commit()
    said(session, cx, "답하지 않음 (가정: 요청에서 주 5일이라고 하셨습니다 — 주 5일로 만듭니다)")
    got, _ = await generated(cx, liner, session)
    assert [(c["params"], c["source"]) for c in got] == [({"days_per_week": 5, "holidays": "KR"}, "가정")]


async def test_the_request_week_is_read_after_the_drafting_step_of_a_waiting_run(cx, session):
    """검토 Minor 2: 승인 대기 실행(초안 전에 시작)이 다음 턴에 이어 쓰여도, 초안을 낸 단계 뒤의 요청 뽑기는 읽는다(그 앞은 읽지 않는다)."""
    run = WorkflowRun(chat_session_id=cx.chat_session_id, title="일정 만들기", request="5층 사무동", status="waiting")
    session.add(run)
    session.commit()
    did = make_draft(session, chat_session_id=cx.chat_session_id)
    session.add(WorkflowStep(run_id=run.id, n=1, tool="generate.extract_conditions", status="done",
                             output_json=json.dumps({"conditions": [calendar(7)]})))
    session.add(WorkflowStep(run_id=run.id, n=2, tool="generate.run", status="done", output_json=json.dumps({"draft_id": did})))
    session.commit()
    assert must_ask.request_week(session, cx.chat_session_id) is None  # 초안을 낸 단계 앞의 뽑기는 앞 일정의 것
    session.add(WorkflowStep(run_id=run.id, n=3, tool="generate.extract_conditions", status="done",
                             output_json=json.dumps({"conditions": [calendar(5)]})))
    session.commit()
    assert must_ask.request_week(session, cx.chat_session_id) == 5


async def test_only_answers_after_the_latest_week_card_are_read(cx, session):
    """검토 Minor 3: 가장 나중에 낸 주 근무일 카드 뒤의 답만 읽는다 — 그 앞에 (옛 카드로) 보낸 답은 다음 생성에 쓰지 않는다."""
    card(session, cx)
    said(session, cx, "주 7일")
    assert must_ask.generation_week(session, cx.chat_session_id).days == 7
    card(session, cx)
    assert must_ask.generation_week(session, cx.chat_session_id) == must_ask.WeekReply()
    said(session, cx, "주 5일")
    assert must_ask.generation_week(session, cx.chat_session_id).days == 5


async def test_an_unreadable_answer_names_the_request_value(cx, liner, session):
    """검토 Minor 4: 읽지 못한 답에 요청 값으로 갔으면 알림의 괄호가 「요청에서 읽은 값」이다(「추천값」이 아니다)."""
    said(session, cx, "주 5일이 아니라 6일")
    script(liner, WBS_OK, SCHED_OK)
    r = await call("generate.run", {"domain": "construction", "level": "L3", "request": "5층 사무동 주 5일", "facts": [START_FACT],
                                    "conditions": [calendar(5)], "assumptions": []}, cx)
    assert r.ok, r.error
    notes = [a["value"] for a in r.output["assumptions"] if a["label"] == "주 근무일"]
    assert notes == ["주 근무일 답을 읽지 못해 주 5일(요청에서 읽은 값)로 했습니다 — 바꾸려면 말씀해 주세요"]


async def test_an_unreadable_answer_names_the_request_value_the_card_showed(cx, events, liner, session):
    """검토 Minor 4: 모델이 calendar 조건을 빠뜨려도 카드가 요청에서 읽어 보인 값(주 5일 — 건설 기본 6 과 다름)으로 갔으면 같은 괄호."""
    extracted(session, cx, calendar(5))
    asked = await call("ask.questionnaire", ask(), cx)
    assert asked.ok, asked.error
    for e in events:
        chats.add_message(session, cx.chat_session_id, "event", {"type": e.type, "data": e.data})
    session.commit()
    said(session, cx, "주 5일이 아니라 6일")
    script(liner, WBS_OK, SCHED_OK)
    r = await call("generate.run", {"domain": "construction", "level": "L3", "request": "5층 사무동 주 5일", "facts": [START_FACT],
                                    "conditions": [], "assumptions": []}, cx)
    assert r.ok, r.error
    notes = [a["value"] for a in r.output["assumptions"] if a["label"] == "주 근무일"]
    assert notes == ["주 근무일 답을 읽지 못해 주 5일(요청에서 읽은 값)로 했습니다 — 바꾸려면 말씀해 주세요"]
