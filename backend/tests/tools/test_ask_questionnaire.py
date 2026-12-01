"""ask.questionnaire — 에이전트가 만든 질문을 대화 카드나 질문지 창으로 띄운다."""

from dataclasses import dataclass

import pytest
from sqlalchemy import func, select

from app.agent.events import AgentEvent
from app.agent.must_ask import MUST_QUESTIONS, week_question
from app.store import chats
from app.store.tables import QuestionnaireRecord
from app.tools.context import ToolContext
from app.tools.registry import as_llm_tools, call, list_tools
from tests.approval_doubles import make_draft


def q(qid: str, group: str = "범위", **extra) -> dict:
    """질문 하나. 선택지 두 개(첫째 추천), 직접 입력 허용."""
    return {
        "id": qid,
        "group": group,
        "question": f"{qid} 는 어떻게 할까요?",
        "why": "기간을 정하는 데 필요합니다.",
        "options": [
            {"value": "a", "label": "가", "hint": "흔한 경우", "recommended": True},
            {"value": "b", "label": "나", "hint": None, "recommended": False},
        ],
        "allow_free": True,
        "assumption": f"{qid} 는 가로 가정합니다.",
        "prefill": None,
        **extra,
    }


def ask(questions: list[dict], **extra) -> dict:
    return {
        "purpose": "generate",
        "title": "일정 만들기 질문",
        "domain": "construction",
        "level": "L3",
        "questions": questions,
        **extra,
    }


# 까닭: 고침 D′ — 코드가 붙이는 질문에 주 근무일이 더해졌고(셋) 카드 한도가 3 이 되었다
MUST = [x.model_dump(mode="json") for x in (*MUST_QUESTIONS, week_question(6))]  # 일정 만들기 질문 끝에 코드가 붙이는 세 질문(건설 — 주 6일 권장)


def _rows(session) -> int:
    return session.scalar(select(func.count()).select_from(QuestionnaireRecord))


# ── 작업 지시서의 시험 ──────────────────────────────────────────────


async def test_tool_card_for_two_or_fewer(ctx, events):
    r = await call("ask.questionnaire", ask([q("scope"), q("start_date", group="날짜")], purpose="clarify"), ctx)
    assert r.ok, r.error
    assert r.output == {"mode": "card", "questions": [q("scope"), q("start_date", group="날짜")]}
    assert events == [
        AgentEvent(
            "card",
            {"kind": "mini_questions", "title": "일정 만들기 질문", "questions": r.output["questions"]},
        )
    ]
    assert _rows(ctx.session) == 0


# 까닭: 고침 D′ — 코드가 붙이는 질문에 주 근무일이 더해졌고(셋) 카드 한도가 3 이 되었다
async def test_tool_creates_questionnaire_and_opens_window(ctx, events, session):
    questions = [q("scope"), q("structure"), q("finish_date", group="날짜")]
    r = await call("ask.questionnaire", ask(questions, prefilled=[{"label": "분야", "value": "건설", "source": "프롬프트"}]), ctx)
    assert r.ok, r.error
    qid = r.output["id"]
    assert r.output == {"mode": "questionnaire", "id": qid, "total": 6}  # 낸 질문 3 + 코드가 붙인 세 질문
    assert events == [
        AgentEvent("questionnaire", {"id": qid}),
        AgentEvent("open_window", {"program": "questionnaire", "params": {"id": str(qid)}}),
    ]
    session.expire_all()
    row = session.get(QuestionnaireRecord, qid)
    assert (row.purpose, row.title, row.domain, row.level, row.round, row.status) == (
        "generate", "일정 만들기 질문", "construction", "L3", 1, "open"
    )
    assert row.chat_session_id is None and row.submitted_at is None and row.answers_json == {}
    assert row.questions_json == questions + MUST
    assert row.prefilled_json == [{"label": "분야", "value": "건설", "source": "프롬프트"}]


async def test_tool_rejects_duplicate_question_ids(ctx, events):
    r = await call("ask.questionnaire", ask([q("scope"), q("structure"), q("scope")]), ctx)
    assert r.ok is False and "scope" in r.error and "structure" not in r.error
    assert events == [] and _rows(ctx.session) == 0


# ── 덧붙인 시험 ─────────────────────────────────────────────────────


def test_spec():
    spec = next(t for t in list_tools() if t.name == "ask.questionnaire")
    assert (spec.program, spec.mutates) == ("questionnaire", False) and spec.description


@pytest.mark.parametrize(
    ("bad", "words"),
    [
        pytest.param(
            {"options": [{"value": "a", "label": "가", "recommended": True}, {"value": "b", "label": "나", "recommended": True}]},
            ["추천"],
            id="two_recommended",
        ),
        pytest.param(
            {"options": [{"value": "a", "label": "가"}, {"value": "a", "label": "나"}]},
            ["선택지 값", "a"],
            id="duplicate_option_values",
        ),
        pytest.param({"options": [], "allow_free": False}, ["답할 방법"], id="no_way_to_answer"),
    ],
)
async def test_tool_rejects_a_bad_option_set(ctx, events, bad, words):
    r = await call("ask.questionnaire", ask([q("scope"), q("structure", **bad), q("floors")]), ctx)
    assert r.ok is False and "structure" in r.error and all(w in r.error for w in words), r.error
    assert events == [] and _rows(ctx.session) == 0


async def test_tool_rejects_a_bad_option_set_in_card_mode_too(ctx, events):
    r = await call("ask.questionnaire", ask([q("scope", options=[], allow_free=False)]), ctx)
    assert r.ok is False and "scope" in r.error and events == []


async def test_tool_reports_every_problem_at_once(ctx):
    bad = {"options": [{"value": "a", "label": "가", "recommended": True}, {"value": "b", "label": "나", "recommended": True}]}
    r = await call("ask.questionnaire", ask([q("scope"), q("scope"), q("floors", **bad)]), ctx)
    assert r.ok is False and "scope" in r.error and "floors" in r.error


async def test_tool_rejects_invalid_domain_and_accepts_custom_domains(ctx, events, session):
    bad = await call("ask.questionnaire", ask([q("scope")], domain="../farm"), ctx)
    assert (bad.ok, bad.error) == (False, "올바르지 않은 분야입니다: ../farm") and events == []

    for dom in ("rnd", "permitting", "procurement"):
        r = await call("ask.questionnaire", ask([q("scope")], domain=dom), ctx)
        assert r.ok, r.error


async def test_two_phase_guardrail_blocks_multi_question_sheet_when_domain_is_unknown(ctx, events):
    """분야 없는 1단계는 1~2개뿐 — 카드 한도(3)와 따로 둔 가드(고침 D′ 검토 Minor)."""
    questions = [q("scope"), q("structure"), q("finish_date", group="날짜")]
    blocked = await call("ask.questionnaire", ask(questions, domain=None), ctx)
    assert blocked.ok is False and "분야(주제)가 아직 확정되지 않았습니다" in blocked.error
    assert events == [] and _rows(ctx.session) == 0

    card = await call("ask.questionnaire", ask([q("topic"), q("detail")], domain=None), ctx)
    assert card.ok and card.output["mode"] == "card"


# 까닭: 고침 D′ — 코드가 붙이는 질문에 주 근무일이 더해졌고(셋) 카드 한도가 3 이 되었다
async def test_domain_and_level_may_be_left_out(ctx, session):
    body = ask([q("scope"), q("structure"), q("floors"), q("finish_date")])
    del body["domain"], body["level"]
    r = await call("ask.questionnaire", {**body, "purpose": "clarify", "round": 2}, ctx)
    assert r.ok, r.error
    row = session.get(QuestionnaireRecord, r.output["id"])
    assert (row.domain, row.level, row.purpose, row.round) == (None, None, "clarify", 2)


@pytest.mark.parametrize(
    "change",
    [
        pytest.param({"questions": [q(f"q{i}") for i in range(16)]}, id="sixteen_questions"),
        pytest.param({"questions": [q("Scope")]}, id="bad_question_id"),
        pytest.param({"questions": [q("scope", options=[{"value": str(i), "label": str(i)} for i in range(5)])]}, id="five_options"),
        pytest.param({"questions": [q("scope", assumption="")]}, id="empty_assumption"),
        pytest.param({"questions": [q("scope", note="x")]}, id="unknown_question_field"),
        pytest.param({"level": "L6"}, id="bad_level"),
        pytest.param({"purpose": "chat"}, id="bad_purpose"),
        pytest.param({"round": 3}, id="third_round"),
        pytest.param({"title": ""}, id="empty_title"),
        pytest.param({"items": ["scope"]}, id="unknown_field"),
    ],
)
async def test_tool_input_is_checked(ctx, events, change):
    r = await call("ask.questionnaire", {**ask([q("scope"), q("structure"), q("floors")]), **change}, ctx)
    assert r.ok is False and r.error.startswith("입력 형식 오류"), r.error
    assert events == [] and _rows(ctx.session) == 0


@dataclass(frozen=True)
class ChatContext(ToolContext):
    """대화 id 를 가진 문맥(에이전트 루프가 나중에 줄 수 있는 모양)."""

    chat_session_id: int | None = None


async def test_chat_session_id_comes_from_the_context_when_it_has_one(ctx, session):
    chat_ctx = ChatContext(ctx.session, ctx.user, ctx.schedule_id, ctx.emit, chat_session_id=42)
    r = await call("ask.questionnaire", ask([q("scope"), q("structure"), q("floors")]), chat_ctx)
    assert session.get(QuestionnaireRecord, r.output["id"]).chat_session_id == 42


# 까닭: 고침 D′ — 코드가 붙이는 질문에 주 근무일이 더해졌고(셋) 카드 한도가 3 이 되었다
async def test_created_questionnaire_is_readable_through_the_api(ctx, client, admin):
    r = await call("ask.questionnaire", ask([q("scope"), q("structure"), q("finish_date", group="날짜")]), ctx)
    body = client.get(f"/api/questionnaires/{r.output['id']}", headers=admin).json()
    assert body["progress"] == {"answered": 0, "total": 6}
    assert [g["name"] for g in body["groups"]] == ["범위", "날짜", "꼭 지킬 것"]


@pytest.mark.parametrize(
    "bad",
    [
        pytest.param({"question": "   "}, id="question"),
        pytest.param({"assumption": " \n "}, id="assumption"),
        pytest.param({"group": "  "}, id="group"),
        pytest.param({"options": [{"value": "  ", "label": "가"}]}, id="option_value"),
        pytest.param({"options": [{"value": "a", "label": "\t"}]}, id="option_label"),
    ],
)
async def test_whitespace_only_text_is_rejected(ctx, events, bad):
    r = await call("ask.questionnaire", ask([q("scope"), q("structure", **bad), q("floors")]), ctx)
    assert r.ok is False and r.error.startswith("입력 형식 오류"), r.error
    assert events == [] and _rows(ctx.session) == 0


async def test_question_text_is_trimmed(ctx, session):
    padded = q(
        "structure",
        group=" 범위 ",
        question="  구조 형식은?  ",
        why=" 기간이 달라집니다. ",
        options=[{"value": " rc ", "label": " 철근콘크리트 ", "hint": " 흔함 ", "recommended": True}],
        assumption=" 철근콘크리트로 가정합니다. ",
    )
    r = await call("ask.questionnaire", ask([q("scope"), padded, q("floors")]), ctx)
    stored = session.get(QuestionnaireRecord, r.output["id"]).questions_json[1]
    assert (stored["group"], stored["question"], stored["why"], stored["assumption"]) == (
        "범위", "구조 형식은?", "기간이 달라집니다.", "철근콘크리트로 가정합니다."
    )
    assert stored["options"] == [{"value": "rc", "label": "철근콘크리트", "hint": "흔함", "recommended": True}]


# ── 두 질문 항상 묻기: 꼭 들어가야 하는 작업·꼭 지켜야 하는 날짜(app.agent.must_ask) ──

@pytest.fixture
def chat_ctx(ctx, session) -> ToolContext:
    """대화 안에서 부른 문맥(루프가 주는 모양)."""
    chat = chats.create_chat(session, user_id=ctx.user.id)
    return ToolContext(session=ctx.session, user=ctx.user, schedule_id=None, emit=ctx.emit, chat_session_id=chat.id)


# 까닭: 고침 D′ — 코드가 붙이는 질문에 주 근무일이 더해졌고(셋) 카드 한도가 3 이 되었다
async def test_questionnaire_appends_when_domain_set(ctx, events, session):
    """질문 1개 + 세 질문 → 질문지(4개). 끝 셋이 must_* 이고 글은 코드의 상수 그대로다."""
    r = await call("ask.questionnaire", ask([q("scope")]), ctx)
    assert r.ok, r.error
    assert r.output == {"mode": "questionnaire", "id": r.output["id"], "total": 4}
    stored = session.get(QuestionnaireRecord, r.output["id"]).questions_json
    assert [x["id"] for x in stored] == ["scope", "must_activities", "must_dates", "must_week_days"] and stored[1:] == MUST
    assert [e.type for e in events] == ["questionnaire", "open_window"]


async def test_no_append_when_domain_null(ctx, events):
    """1단계 카드(분야를 묻는 질문)는 그대로다."""
    r = await call("ask.questionnaire", ask([q("topic")], domain=None), ctx)
    assert r.ok and r.output == {"mode": "card", "questions": [q("topic")]}
    assert events[0].data["questions"] == [q("topic")]


@pytest.mark.parametrize("extra", [
    pytest.param({"domain": None}, id="no_domain"),
    pytest.param({"purpose": "clarify"}, id="other_purpose"),
    pytest.param({"must": False}, id="import_flag"),
])
# 까닭: 고침 D′ — 코드가 붙이는 질문에 주 근무일이 더해졌고(셋) 카드 한도가 3 이 되었다
async def test_the_agents_own_must_questions_never_go_out(ctx, events, session, extra):
    """두 id 가 대화에 나가는 길은 코드가 붙이는 것(with_must)뿐이다 — 붙이지 않는 경우에도 에이전트가 낸 must_* 질문은 버린다."""
    r = await call("ask.questionnaire", ask([q("must_activities"), q("topic"), q("must_dates")], **extra), ctx)
    assert r.ok and r.output == {"mode": "card", "questions": [q("topic")]}
    assert events == [AgentEvent("card", {"kind": "mini_questions", "title": "일정 만들기 질문", "questions": [q("topic")]})]
    sheet_extra = {"purpose": "clarify"} if "domain" in extra else extra  # 분야 없는 일정 만들기는 3개 이상을 받지 않는다
    sheet = await call("ask.questionnaire", ask([q("a"), q("must_dates"), q("b"), q("c"), q("must_week_days"), q("d")],
                                                **sheet_extra), ctx)
    assert sheet.ok and sheet.output["total"] == 4
    assert [x["id"] for x in session.get(QuestionnaireRecord, sheet.output["id"]).questions_json] == ["a", "b", "c", "d"]
    only = await call("ask.questionnaire", ask([q("must_activities"), q("must_dates")], **extra), ctx)
    assert (only.ok, only.error) == (False, "질문이 없습니다.")


async def test_no_append_for_other_purposes(ctx):
    r = await call("ask.questionnaire", ask([q("cause")], purpose="delay"), ctx)
    assert r.ok and r.output == {"mode": "card", "questions": [q("cause")]}


# 까닭: 고침 D′ — 코드가 붙이는 질문에 주 근무일이 더해졌고(셋) 카드 한도가 3 이 되었다
async def test_no_append_second_time_before_draft(chat_ctx, session):
    first = await call("ask.questionnaire", ask([q("scope")]), chat_ctx)
    assert first.ok and first.output["total"] == 4
    session.commit()
    again = await call("ask.questionnaire", ask([q("floors")], round=2), chat_ctx)
    assert again.ok and again.output == {"mode": "card", "questions": [q("floors")]}
    make_draft(session, chat_session_id=chat_ctx.chat_session_id)  # 초안이 생긴 뒤 다음 일정에는 다시 붙인다
    after = await call("ask.questionnaire", ask([q("floors")]), chat_ctx)
    assert after.ok and after.output["total"] == 4


# 까닭: 고침 D′ — 코드가 붙이는 질문에 주 근무일이 더해졌고(셋) 카드 한도가 3 이 되었다
async def test_empty_questions_become_two_card_questions(ctx, events):
    r = await call("ask.questionnaire", ask([]), ctx)
    assert r.ok and r.output == {"mode": "card", "questions": MUST}
    assert events == [AgentEvent("card", {"kind": "mini_questions", "title": "일정 만들기 질문", "questions": MUST})]
    assert _rows(ctx.session) == 0


async def test_empty_questions_without_domain_is_error(ctx, events):
    r = await call("ask.questionnaire", ask([], domain=None), ctx)
    assert (r.ok, r.error) == (False, "질문이 없습니다.") and events == []
    other = await call("ask.questionnaire", ask([], purpose="clarify"), ctx)
    assert (other.ok, other.error) == (False, "질문이 없습니다.")


# 까닭: 고침 D′ — 코드가 붙이는 질문에 주 근무일이 더해졌고(셋) 카드 한도가 3 이 되었다
async def test_must_prefill_goes_into_the_fixed_questions(ctx):
    r = await call("ask.questionnaire", ask([], must_prefill={"must_dates": "준공 11월 30일까지"}), ctx)
    assert r.ok, r.error
    activities, dates, week = r.output["questions"]
    assert (activities["prefill"], dates["prefill"], week["prefill"]) == (None, "준공 11월 30일까지", None)
    assert {**dates, "prefill": None} == MUST[1]


# 까닭: 고침 D′ — 코드가 붙이는 질문에 주 근무일이 더해졌고(셋) 카드 한도가 3 이 되었다
async def test_must_prefill_is_trimmed_and_capped_like_a_typed_answer(ctx, events):
    r = await call("ask.questionnaire", ask([], must_prefill={"must_activities": "  문화재 조사 ", "must_dates": "   "}), ctx)
    assert r.ok and [x["prefill"] for x in r.output["questions"]] == ["문화재 조사", None, None]  # 빈 글은 미리 채운 것이 아니다
    events.clear()
    long = await call("ask.questionnaire", ask([], must_prefill={"must_dates": "가" * 501}), ctx)
    assert long.ok is False and long.error.startswith("입력 형식 오류") and events == []


async def test_must_prefill_takes_only_the_two_ids(ctx, events):
    r = await call("ask.questionnaire", ask([q("scope")], must_prefill={"scope": "5층"}), ctx)
    assert r.ok is False and r.error.startswith("입력 형식 오류") and events == []


# 까닭: 고침 D′ — 코드가 붙이는 질문에 주 근무일이 더해졌고(셋) 카드 한도가 3 이 되었다
async def test_the_agents_own_must_question_is_replaced_by_the_fixed_one(ctx, session):
    """에이전트가 must_dates 를 직접 만들어 넣어도 그 글은 버리고 상수 질문 하나만 남는다."""
    r = await call("ask.questionnaire", ask([q("must_dates"), q("scope")]), ctx)
    assert r.ok, r.error
    assert session.get(QuestionnaireRecord, r.output["id"]).questions_json == [q("scope"), *MUST]


# 까닭: 고침 D′ — 코드가 붙이는 질문에 주 근무일이 더해졌고(셋) 카드 한도가 3 이 되었다
async def test_the_question_limit_counts_only_the_agents_questions(ctx):
    r = await call("ask.questionnaire", ask([q(f"q{i}") for i in range(15)]), ctx)
    assert r.ok and r.output["total"] == 18


async def test_a_prefill_is_the_first_answer_of_the_questionnaire(ctx, session):
    """질문지 창에서는 미리 채운 답이 처음 답이다 — 그대로 두고 제출하면 답으로 간다(고치거나 지울 수 있다)."""
    r = await call("ask.questionnaire", ask([q("scope")], must_prefill={"must_activities": "문화재 조사"}), ctx)
    row = session.get(QuestionnaireRecord, r.output["id"])
    assert row.answers_json == {"must_activities": "문화재 조사"}
    assert row.questions_json[1]["prefill"] == "문화재 조사" and row.questions_json[2]["prefill"] is None


async def test_the_import_tool_can_ask_without_the_two_questions(ctx, events):
    """공정표 가져오기(schedule.import)의 빈 칸 질문에는 붙이지 않는다(must=false) — 그 칸은 모델에게 보이지 않는다."""
    r = await call("ask.questionnaire", ask([q("dur")], must=False), ctx)
    assert r.ok and r.output == {"mode": "card", "questions": [q("dur")]}
    schema = next(t for t in as_llm_tools() if t["function"]["name"] == "ask__questionnaire")["function"]["parameters"]
    assert "must" not in schema["properties"] and "must_prefill" in schema["properties"]


@pytest.mark.parametrize("own", [
    pytest.param(q("work_days", question="이 일정은 한 주에 며칠 일하나요?"), id="same_text"),
    pytest.param(q("work_week", group="달력", question="주 며칠 일하나요?",
                   options=[{"value": "6", "label": "주 6일", "recommended": True}, {"value": "5", "label": "주 5일"}]),
                 id="same_options"),
])
async def test_the_agents_own_week_question_is_dropped_for_the_code_one(ctx, session, own):
    """고침 D′ 검토 Minor: 에이전트가 주 근무일 질문을 또 만들면(같은 글이거나 선택지가 주 n일 묶음) 코드가 붙이는 것 하나만."""
    r = await call("ask.questionnaire", ask([q("scope"), own]), ctx)
    assert r.ok, r.error
    assert (r.output["mode"], r.output["total"]) == ("questionnaire", 4)
    stored = session.get(QuestionnaireRecord, r.output["id"]).questions_json
    assert [x["id"] for x in stored] == ["scope", "must_activities", "must_dates", "must_week_days"]


@pytest.mark.parametrize("extra", [
    pytest.param({"purpose": "recovery"}, id="other_purpose"),
    pytest.param({"must": False}, id="import_flag"),
    pytest.param({"domain": None}, id="no_domain"),
])
async def test_a_week_like_question_stays_where_the_code_adds_none(ctx, events, extra):
    """검토 Minor 1: 주 근무일과 같은 뜻의 질문(_is_week)은 코드가 세 질문을 붙일 때만 버린다 — 만회·확인·가져오기 빈 칸
    질문의 「주 6일/주 7일」 선택지는 그대로 나가고, 그 질문 하나뿐이어도 「질문이 없습니다」가 아니다."""
    own = q("weekend", question="주말에도 작업할까요?",
            options=[{"value": "6", "label": "주 6일", "hint": None, "recommended": True},
                     {"value": "7", "label": "주 7일", "hint": None, "recommended": False}])
    r = await call("ask.questionnaire", ask([own], **extra), ctx)
    assert r.ok, r.error
    assert r.output == {"mode": "card", "questions": [own]}
