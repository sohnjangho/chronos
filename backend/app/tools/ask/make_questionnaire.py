"""ask.questionnaire — 에이전트가 만든 질문을 사용자에게 띄운다.

질문이 세 개 이하면 대화 안의 작은 카드(card 사건)로, 네 개 이상이면 질문지를 만들어 창을 연다.
답하지 않은 질문은 질문마다 적은 가정(assumption)으로 넘어간다.
분야가 정해진 일정 만들기 질문에는 「꼭 들어가야 하는 작업」「꼭 지켜야 하는 날짜」「주 근무일」을 코드가 붙인다(app.agent.must_ask).
"""

from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, RootModel, StringConstraints
from pydantic.json_schema import SkipJsonSchema

from app.agent import must_ask
from app.agent.events import AgentEvent
from app.domains.loader import UnknownDomain, is_valid_domain_id, resolve_pack
from app.store import questionnaires as store
from app.store.questionnaires import Prefilled, Question
from app.tools.context import ToolContext, ToolError
from app.tools.registry import tool

CARD_LIMIT = 3  # 이 수 이하면 대화 안의 카드로 묻는다(코드가 붙이는 세 질문이 카드로 나가게)
DOMAINLESS_LIMIT = 2  # 분야가 정해지지 않은 일정 만들기 1단계 질문 수 한도(카드 한도와 따로 — 지시문의 「1~2개」)


class AskIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    purpose: Literal["generate", "delay", "report", "recovery", "clarify"] = Field(
        description="무엇을 하려고 묻는가: 일정 만들기·지연 등록·보고서·만회 계획·확인"
    )
    title: str = Field(min_length=1, max_length=60, description="질문지 제목")
    domain: str | None = Field(
        default=None,
        description="분야 id (예: construction, manufacturing, rnd, permitting, procurement, general 등). 모르면 null",
    )
    level: Literal["L1", "L2", "L3", "L4", "L5"] | None = Field(default=None, description="정밀도. 모르면 null")
    questions: list[Question] = Field(
        min_length=0, max_length=15,
        description="물을 질문 0~15개. 꼭 넣을 작업·꼭 지킬 날짜·주 근무일 세 질문은 코드가 붙이므로 넣지 않는다",
    )
    must_prefill: dict[
        Literal["must_activities", "must_dates"],
        Annotated[str, StringConstraints(strip_whitespace=True, max_length=store.MAX_FREE_TEXT)],  # 직접 적는 답과 같은 한도
    ] = Field(
        default_factory=dict,
        description="코드가 붙이는 두 질문에 미리 채울 답 — 요청에서 이미 읽은 꼭 넣을 작업(must_activities)·꼭 지킬 날짜(must_dates)",
    )
    prefilled: list[Prefilled] = Field(
        default_factory=list, max_length=30, description="이미 채운 정보와 출처(질문지 위에 보인다)"
    )
    round: Literal[1, 2] = Field(default=1, description="몇 번째 묻는가(최대 두 번)")
    # 모델에게 보이지 않는 칸: 공정표 가져오기(schedule.import)가 빈 칸을 물을 때만 false — 두 질문을 붙이지 않는다
    must: SkipJsonSchema[bool] = True


class CardOut(BaseModel):
    mode: Literal["card"] = "card"
    questions: list[Question]


class OpenedOut(BaseModel):
    mode: Literal["questionnaire"] = "questionnaire"
    id: int
    total: int


class AskOut(RootModel[CardOut | OpenedOut]):
    """card 면 {mode, questions}, 질문지면 {mode, id, total}."""


def _domain_week(domain: str) -> int | None:
    """분야의 기본 주 근무일(주 근무일 질문의 권장). 분야 꾸러미가 없으면 None."""
    try:
        return resolve_pack(domain).default_calendar.days_per_week
    except UnknownDomain:
        return None


def _problems(args: AskIn, questions: list[Question]) -> list[str]:
    problems = []
    if args.domain is not None and not is_valid_domain_id(args.domain):
        problems.append(f"올바르지 않은 분야입니다: {args.domain}")
    if args.purpose == "generate" and args.domain is None and len(questions) > DOMAINLESS_LIMIT:
        problems.append(
            "분야(주제)가 아직 확정되지 않았습니다(domain=null). 먼저 1~2개 질문(카드 모드)으로 어떤 일정인지 확인한 뒤, 다음 턴에 해당 분야에 맞춘 질문지를 여세요."
        )
    return problems + store.question_problems(questions)


@tool(
    "ask.questionnaire",
    "모자란 정보를 사용자에게 묻는다. 질문은 직접 만든다: 질문 문구, 묻는 이유, 선택지 0~4개"
    "(권하는 것 하나에 recommended), 직접 입력 허용 여부, 답하지 않으면 할 가정(assumption). "
    "같은 묶음(group)끼리 한 탭에 모인다. 질문이 세 개 이하면 대화 안의 카드로, 네 개 이상이면 질문지 창을 연다. "
    "필수 질문은 없다. 답하지 않은 질문은 적어 둔 가정대로 진행하고 결과에 '가정한 것'으로 남긴다.",
    program="questionnaire",
)
def make_questionnaire(args: AskIn, ctx: ToolContext) -> AskOut:
    if args.purpose == "generate":  # 새 일정 만들기의 질문지 — 현장 관리자는 새 일정을 만들 수 없다(F4)
        ctx.require_editor()
    # 에이전트가 두 질문의 id 로 만든 질문은 붙이든 안 붙이든 늘 버린다 — 그 id 는 코드가 붙인 것만 대화에 나간다
    questions = must_ask.without_must(args.questions)
    problems = _problems(args, questions)  # 에이전트가 낸 질문만 본다(질문 수 한도도 그 질문에만 건다)
    if problems:
        raise ToolError(" / ".join(problems))
    if (args.must and args.purpose == "generate" and args.domain is not None
            and not must_ask.asked(ctx.session, ctx.chat_session_id)):
        said = must_ask.request_week(ctx.session, ctx.chat_session_id)  # 요청 글에서 뽑은 주 근무일(있으면 권장)
        questions = must_ask.with_must(questions, args.must_prefill, said or _domain_week(args.domain), said is not None)
    if not questions:
        raise ToolError("질문이 없습니다.")
    if len(questions) <= CARD_LIMIT:
        card = {"kind": "mini_questions", "title": args.title, "questions": [q.model_dump(mode="json") for q in questions]}
        ctx.emit(AgentEvent("card", card))
        return AskOut(CardOut(questions=questions))
    qid = store.create(
        ctx.session,
        purpose=args.purpose,
        title=args.title,
        questions=questions,
        prefilled=args.prefilled,
        domain=args.domain,
        level=args.level,
        chat_session_id=ctx.chat_session_id,
        round=args.round,
    )
    ctx.emit(AgentEvent("questionnaire", {"id": qid}))
    ctx.emit(AgentEvent("open_window", {"program": "questionnaire", "params": {"id": str(qid)}}))
    return AskOut(OpenedOut(id=qid, total=len(questions)))
