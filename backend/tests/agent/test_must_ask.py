"""두 질문 항상 묻기(app.agent.must_ask): 꼭 들어가야 하는 작업·꼭 지켜야 하는 날짜를 질문에 붙이고, 나갔는지 본다."""

import pytest
from sqlalchemy import select

from app.agent.must_ask import (
    MUST_ACTIVITIES,
    MUST_DATES,
    MUST_QUESTIONS,
    asked,
    with_must,
    without_must,
)
from app.store import chats
from app.store import questionnaires as qstore
from app.store.questionnaires import Question
from app.store.tables import User
from tests.approval_doubles import make_draft


@pytest.fixture
def chat(session) -> int:
    admin = session.scalars(select(User).where(User.login_id == "admin")).one()
    return chats.create_chat(session, user_id=admin.id).id


def _q(qid: str) -> Question:
    return Question(id=qid, group="범위", question=f"{qid} 는?", assumption=f"{qid} 가정")


def _card(session, chat_id: int, questions) -> None:
    """루프가 저장하는 모양 그대로의 질문 카드(event 메시지)."""
    data = {"kind": "mini_questions", "title": "꼭 지킬 것", "questions": [q.model_dump(mode="json") for q in questions]}
    chats.add_message(session, chat_id, "event", {"type": "card", "data": data})
    session.commit()


def test_the_two_questions_are_fixed():
    activities, dates = MUST_QUESTIONS
    assert (activities.id, dates.id) == (MUST_ACTIVITIES, MUST_DATES) == ("must_activities", "must_dates")
    assert (activities.group, activities.question, activities.why, activities.assumption) == (
        "꼭 지킬 것", "꼭 들어가야 하는 작업이 있나요?", "빠지면 안 되는 작업을 초안에 반드시 넣습니다",
        "없음 — 분야 기준으로 구성합니다")
    assert (dates.group, dates.question, dates.why, dates.assumption) == (
        "꼭 지킬 것", "꼭 지켜야 하는 날짜가 있나요? (예: 심의 3월 15일 시작, 완료일 11월 30일까지)",
        "그 날짜를 못 박고 일정을 계산합니다", "없음")
    assert all(q.options == [] and q.allow_free and q.prefill is None for q in MUST_QUESTIONS)


# 까닭: 고침 D′ — 코드가 붙이는 질문 끝에 주 근무일(must_week_days)이 더해졌다
def test_with_must_appends_and_replaces_same_ids():
    """에이전트가 must_dates 를 직접 넣어도 상수 질문 하나만 — 끝에 붙는다."""
    own = Question(id="must_dates", group="날짜", question="언제까지인가요?", assumption="모름")
    out = with_must([_q("scope"), own, _q("floors")])
    assert [q.id for q in out] == ["scope", "floors", "must_activities", "must_dates", "must_week_days"]
    assert out[2:4] == list(MUST_QUESTIONS)


def test_without_must_drops_only_the_two_ids():
    own = Question(id="must_dates", group="날짜", question="언제까지인가요?", assumption="모름")
    assert [q.id for q in without_must([_q("scope"), own, MUST_QUESTIONS[0], _q("floors")])] == ["scope", "floors"]
    assert without_must([]) == []


def test_with_must_prefill():
    assert with_must([], {"must_dates": "준공 11월 30일"})[1].prefill == "준공 11월 30일"
    assert with_must([], {"must_dates": "준공 11월 30일"})[0].prefill is None
    assert MUST_QUESTIONS[1].prefill is None  # 상수는 그대로다
    assert with_must([], {"must_dates": ""})[1].prefill is None  # 빈 글은 미리 채운 것이 아니다


def test_asked_false_then_true_after_card(session, chat):
    assert asked(session, chat) is False
    _card(session, chat, [_q("topic")])  # 1단계 카드(분야만 물음)는 치지 않는다
    assert asked(session, chat) is False
    _card(session, chat, with_must([]))
    assert asked(session, chat) is True


def test_asked_needs_both_questions_in_the_same_asking(session, chat):
    _card(session, chat, [MUST_QUESTIONS[0]])
    _card(session, chat, [MUST_QUESTIONS[1]])
    assert asked(session, chat) is False


def test_asked_true_after_a_generate_questionnaire(session, chat):
    questions = with_must([_q("scope")])
    qstore.create(session, purpose="delay", title="지연", questions=questions, prefilled=[], domain=None, level=None,
                  chat_session_id=chat)
    assert asked(session, chat) is False  # 일정 만들기(generate) 질문지만 친다
    qstore.create(session, purpose="generate", title="일정", questions=questions, prefilled=[], domain="construction",
                  level="L3", chat_session_id=chat)
    assert asked(session, chat) is True


def test_asked_is_per_chat(session, chat):
    admin = session.scalars(select(User).where(User.login_id == "admin")).one()
    other = chats.create_chat(session, user_id=admin.id).id
    _card(session, other, with_must([]))
    qstore.create(session, purpose="generate", title="일정", questions=with_must([_q("scope")]), prefilled=[],
                  domain="construction", level="L3", chat_session_id=other)
    assert asked(session, chat) is False and asked(session, None) is False


def test_asked_resets_after_new_draft(session, chat):
    """초안이 생긴 뒤에는 다시 False (Review Focus 5) — 다음 일정을 만들 때 또 묻는다."""
    _card(session, chat, with_must([]))
    qstore.create(session, purpose="generate", title="일정", questions=with_must([_q("scope")]), prefilled=[],
                  domain="construction", level="L3", chat_session_id=chat)
    assert asked(session, chat) is True
    make_draft(session, chat_session_id=chat)
    assert asked(session, chat) is False
    _card(session, chat, with_must([]))
    assert asked(session, chat) is True


def test_a_draft_of_another_chat_does_not_reset(session, chat):
    _card(session, chat, with_must([]))
    make_draft(session, chat_session_id=None)
    assert asked(session, chat) is True

