"""generate.run — 생성 루프(app.agent.generation.generate)를 돌려 일정 초안을 만든다.

초안은 schedule_drafts 에만 넣는다(그래서 mutates). 일정 저장(첫 버전)은 승인 뒤에 한다.
끝나면 결과 카드 `AgentEvent("card", {"kind": "generation_result", …})` 를 한 번 낸다.
초안을 하나도 못 만들었으면(멈춤은 빼고) 카드를 낸 뒤 ToolError 로 끝난다 — 워크플로우 단계가 실패로 남는다.
base_draft_id(초안 검토의 「에이전트에게 맞춰 달라고 하기」)를 주면 이 대화의 그 초안(아직 저장을 요청하지 않은 것)에 검토 수정을 넣은
일정에서 고침 회차만 돌아 새 초안을 만든다 — 분야·정밀도·조건·가정은 그 초안의 것이고 모델이 넘긴 것은 쓰지 않는다.
파일에서 가져온 초안(검토 칸에 import)은 바탕으로 쓰지 않는다 — 파일의 기간을 LLM 이 바꾸지 않는다.
"""

from collections.abc import Sequence
from datetime import date
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

import app.tools.generate as package
from app.agent import must_ask
from app.agent.events import AgentEvent
from app.agent.generation import PIN_SOURCE, GenResult, NothingToFix, generate
from app.agent.review import ReviewError
from app.core.cpm import ScheduleError
from app.domains.loader import UnknownDomain, is_specialty_domain, resolve_pack
from app.harness.conditions import Condition, ConditionFormatError, validate_params
from app.store import settings as settings_store
from app.store.drafts import review_of, violation_json
from app.store.schedules import run as run_schedule
from app.tools.context import ToolContext, ToolError
from app.tools.out.submit_change import open_draft
from app.tools.registry import tool

NOTHING_TO_FIX = "맞출 것이 없습니다 — 지킬 수 없는 날짜나 남은 위반이 없습니다."
IMPORTED_NOT_FIT = ("파일에서 가져온 초안은 맞춰 달라고 할 수 없습니다 — 파일의 기간을 바꾸지 않습니다. "
                    "초안 검토에서 직접 고쳐 주세요.")


class FactIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    label: str
    value: str
    source: str
    evidence_ids: list[int] = Field(default_factory=list, description="받친 근거(evidence__search 의 evidence_id)")


class PinIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    text: str
    side: Literal["start", "finish"]
    date: date


class RunIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    domain: str = Field(
        description="분야 id (예: construction, manufacturing, rnd, permitting, procurement, software, general 등)"
    )
    level: Literal["L1", "L2", "L3", "L4", "L5"] = Field(description="정밀도")
    request: str = Field(min_length=1, description="사용자의 요청(프롬프트)")
    facts: list[FactIn] = Field(default_factory=list, description="generate.extract_conditions 의 facts")
    conditions: list[dict] = Field(default_factory=list, description="generate.extract_conditions 의 conditions")
    assumptions: list[FactIn] = Field(default_factory=list, description="가정한 것 {label, value, source}")
    required: list[str] = Field(
        default_factory=list, max_length=30,
        description="generate.extract_conditions 의 required(꼭 넣을 작업 이름) — 초안에 없으면 위반으로 세고 고친다",
    )
    pins: list[PinIn] = Field(
        default_factory=list, max_length=30,
        description="generate.extract_conditions 의 pending_pins(특정 작업에 못 박을 날짜 {text, side, date}) — "
                    "초안의 해당 작업에 묶어 그 날짜로 계산·점검한다",
    )
    base_draft_id: int | None = Field(
        default=None,
        description="바탕 초안(이 대화의 저장 전 초안). 주면 그 초안에 검토 수정(뺀 작업·못 박은 날짜)을 넣은 일정에서 "
                    "지킬 수 없는 날짜·남은 위반만 고쳐 새 초안을 만든다 — 분야·정밀도·조건은 그 초안의 것을 쓴다",
    )


class RoundOut(BaseModel):
    n: int
    activity_count: int
    violations: int  # -1 = 깨진 초안


class ViolationOut(BaseModel):
    condition_id: str
    message: str
    activity_ids: list[str]
    amount: int | None


class UncheckedOut(BaseModel):
    id: str
    name: str  # 조건 글


class InvalidOut(BaseModel):
    id: str
    reason: str


class RunOut(BaseModel):
    ok: bool
    draft_id: int | None
    finish: date | None  # 화면과 같은 계산(조건·자원 맞춤 포함)의 준공일
    activity_count: int
    critical_count: int
    rounds: list[RoundOut]
    violations: list[ViolationOut]
    notices: list[ViolationOut]
    assumptions: list[FactIn]
    warnings: list[str]  # 정밀도 맞춤·뺀 조건 알림(위반 아님)
    conflict: list[str]
    reason: str | None
    uncheckable: list[UncheckedOut]  # 자동 점검하지 않은 조건 — 통과가 아니다
    invalid: list[InvalidOut]  # 형식이 틀려 읽지 않은 조건


def _inputs(stored: list[dict]) -> list[Condition]:
    try:
        return [Condition.from_dict(d) for d in stored]
    except ConditionFormatError as e:
        raise ToolError(f"조건을 읽을 수 없습니다: {e.condition_id}: {e.message}") from None


def _week_days(conditions: list[dict]) -> int | None:
    """넘어온 입력 calendar 조건(요청 글에서 뽑은 것)의 주 근무일."""
    olds = [d for d in conditions if isinstance(d, dict) and d.get("layer") == "input" and d.get("kind") == "calendar"]
    days = olds[-1].get("params", {}).get("days_per_week") if olds and isinstance(olds[-1].get("params"), dict) else None
    return days if days in must_ask.WEEK_DAYS else None


def _with_week(ctx: ToolContext, args: RunIn) -> tuple[list[dict], list[dict]]:
    """(입력 조건, 더할 가정 줄). 주 근무일 질문의 답(코드가 대화에서 읽는다 — must_ask.generation_week)을 calendar 조건(출처
    「생성 질문」)으로 넣는다 — 요청 글에서 뽑은 calendar 조건보다 앞선다(그 조건을 바꾼다). 답이 없으면 넘긴 조건 그대로(요청의
    calendar 조건 → 없으면 분야 기본 달력). 읽지 못한 답이면 그대로 두되 가정 줄로 알린다(WEEK_UNREAD). 공휴일은 건드리지
    않는다: 요청의 calendar 조건 것, 없으면 분야 기본. 답 줄도, 가장 최근 초안 뒤의 주 근무일 질문도, 넘어온 입력 calendar
    조건도 없으면(승인 거부 뒤 다시 만들기 — 문이 다시 묻지 않는다) 그 초안의 주 근무일 조건을 잇는다."""
    reply = must_ask.generation_week(ctx.session, ctx.chat_session_id)
    if reply.days is None:
        kept = _last_week(ctx, args) if reply.text is None else None
        return ([*args.conditions, kept], []) if kept is not None else _unanswered(ctx, args, reply.unread)
    week = reply.days
    olds = [d for d in args.conditions if isinstance(d, dict) and d.get("layer") == "input" and d.get("kind") == "calendar"]
    try:
        holidays = olds[-1]["params"]["holidays"] if olds else _holidays(args.domain)
    except (KeyError, TypeError):
        holidays = "KR"
    kept = [d for d in args.conditions if not any(d is old for old in olds)]
    params = {"days_per_week": week, "holidays": holidays}
    return [*kept, Condition("in.calendar", "input", "calendar", params, f"주 {week}일 근무", PIN_SOURCE).to_dict()], []


def _last_week(ctx: ToolContext, args: RunIn) -> dict | None:
    """넘어온 입력 calendar 조건이 없을 때, 이 대화 가장 최근 초안의 in.calendar(출처 「생성 질문」·「가정」 — 그 뒤에 주
    근무일을 다시 묻지 않았을 때만)."""
    if any(isinstance(d, dict) and d.get("layer") == "input" and d.get("kind") == "calendar" for d in args.conditions):
        return None
    return must_ask.drafted_week(ctx.session, ctx.chat_session_id, (PIN_SOURCE, "가정"))


def _unanswered(ctx: ToolContext, args: RunIn, unread: bool) -> tuple[list[dict], list[dict]]:
    """주 근무일 답이 없을 때: 요청의 calendar 조건 → 없으면 분야 기본. 다만 전문 팩이 없는 분야는 LLM 이 분야 프로필(주
    근무일 포함)을 새로 만들므로, 카드가 「답하지 않으면 주 n일」이라고 보인 n 을 calendar 조건(출처 「가정」)으로 넣어 그
    값이 쓰이게 한다. 전문 팩 분야도 보인 n 이 분야 기본과 다르면(요청에서 읽은 값) 넣는다. 읽지 못한 답이면 가정 줄로
    알린다(WEEK_UNREAD)."""
    said, shown = _week_days(args.conditions), must_ask.shown_week(ctx.session, ctx.chat_session_id)
    conditions = args.conditions
    if said is None and shown is not None and (not is_specialty_domain(args.domain) or shown != _domain_week(args.domain)):
        holidays = _holidays(args.domain)
        conditions = [*conditions, Condition("in.calendar", "input", "calendar", {"days_per_week": shown, "holidays": holidays},
                                             f"주 {shown}일 근무", "가정").to_dict()]
    n = said or shown or _domain_week(args.domain)
    word = "요청에서 읽은 값" if said or (shown is not None and shown != _domain_week(args.domain)) else "분야 기본"
    notes = [{"label": "주 근무일", "value": must_ask.WEEK_UNREAD.format(n, word), "source": PIN_SOURCE}] if unread else []
    return conditions, notes


def _holidays(domain: str) -> object:
    try:
        return resolve_pack(domain).default_calendar.holidays
    except UnknownDomain:
        return "KR"


def _domain_week(domain: str) -> int | None:
    try:
        return resolve_pack(domain).default_calendar.days_per_week
    except UnknownDomain:
        return None


def _pins(pins: list[PinIn]) -> list[dict]:
    """못 박을 날짜를 생성 루프가 받는 꼴로. 날짜가 조건이 받는 범위 밖이면 ToolError(틀린 조건으로 저장되지 않게)."""
    for p in pins:
        if problem := validate_params("finish_by", {"date": p.date.isoformat()}):  # 날짜 칸 하나만 보는 하네스 검사
            raise ToolError(problem)  # conditions.DATE_RANGE_MESSAGE
    return [p.model_dump() for p in pins]


def _out(r: GenResult) -> RunOut:
    finish, critical = None, 0
    if r.schedule is not None:
        try:
            cpm = run_schedule(r.schedule, [c.to_dict() for c in r.conditions])
            finish, critical = cpm.finish, len(cpm.critical_path)
        except ScheduleError:  # 달력 조건이 일할 날을 없앤 경우(보고서의 base.calendar 위반)
            pass
    report = r.report
    return RunOut(
        ok=r.ok,
        draft_id=r.draft_id,
        finish=finish,
        activity_count=len(r.schedule.activities) if r.schedule else 0,
        critical_count=critical,
        rounds=[RoundOut(n=x.n, activity_count=x.activity_count, violations=x.violations) for x in r.rounds],
        violations=[ViolationOut(**violation_json(v)) for v in report.violations] if report else [],
        notices=[ViolationOut(**violation_json(v)) for v in report.notices] if report else [],
        assumptions=[FactIn(**a) for a in r.assumptions],
        warnings=r.warnings,
        conflict=r.conflict,
        reason=r.reason,
        uncheckable=[UncheckedOut(**u) for u in r.uncheckable],
        invalid=[InvalidOut(**i) for i in r.invalid],
    )


def result_card(out: RunOut, *, reviewable: bool = False, notes: Sequence[str] = ()) -> AgentEvent:
    """대화에 보일 결과 카드: 준공·액티비티 수·크리티컬 수·가정·위반과 점검하지 않은 조건 수.
    reviewable(generate.run·schedule.import 가 초안을 만들었을 때만): 카드가 [초안 검토]·[이대로 저장 요청] 단추를 띄운다.
    notes: 카드에 보일 알림 줄(가져오기의 원본 대조·읽으며 비운 칸) — 비면 칸이 없다."""
    data = out.model_dump(mode="json")
    keys = ("ok", "draft_id", "finish", "activity_count", "critical_count", "assumptions", "violations")
    card = {"kind": "generation_result", **{k: data[k] for k in keys}}
    card |= {"uncheckable_count": len(out.uncheckable), "invalid_count": len(out.invalid)}
    card |= {"conflict": data["conflict"], "reason": data["reason"]}
    card |= {"notes": list(notes)} if notes else {}
    return AgentEvent("card", card | ({"reviewable": True} if reviewable else {}))


@tool(
    "generate.run",
    "일정 초안을 만든다: WBS → 액티비티(기간·선후 관계) → 코드가 날짜·크리티컬 패스 계산 → 조건 점검 → "
    "위반이면 고쳐 다시(최대 5회, 같은 위반이 두 회차 이어지면 멈춘다). 입력은 generate.extract_conditions 의 결과(facts·conditions·assumptions·required, pending_pins 는 pins 로). "
    "단계마다 생성 카드가 대화에 보인다. 초안은 저장 전 상태(draft_id)이고, 일정 저장은 승인 뒤에 한다. "
    "한도까지 못 맞추거나 LLM 호출이 중간에 실패하면 ok=false 와 그때까지 가장 나은 안, 부딪히는 조건(conflict)을 준다. "
    "ok 는 자동 점검한 조건만의 결과입니다. uncheckable 의 조건은 점검하지 않았으니 통과로 말하지 마세요. "
    "base_draft_id 를 주면 새로 만들지 않고 그 초안(검토 수정 포함)을 바탕으로 고치기만 해 새 초안을 낸다.",
    mutates=True,
)
async def run(args: RunIn, ctx: ToolContext) -> RunOut:
    ctx.require_editor()  # 현장 관리자는 새 일정을 만들 수 없다(F4) — LLM 을 부르기 전에
    base = open_draft(ctx, args.base_draft_id) if args.base_draft_id is not None else None
    if base is not None and review_of(base)["import"]:  # 가져온 초안: 파일의 기간을 LLM 이 고치지 않는다
        raise ToolError(IMPORTED_NOT_FIT)
    # 바탕 초안이 있으면 조건·못 박을 날짜는 그 초안의 것 — 모델이 넘긴 것은 읽지 않는다
    given, week_notes = ([], []) if base is not None else _with_week(ctx, args)
    inputs, pins = ([], []) if base is not None else (_inputs(given), _pins(args.pins))
    max_rounds = int(settings_store.get_agent_config(ctx.session)["max_check_retries"]) if ctx.session is not None else 5
    try:
        result = await generate(
            ctx,
            package.client_for(ctx),
            domain=args.domain,
            level=args.level,
            request=args.request,
            facts=[f.model_dump() for f in args.facts],
            inputs=inputs,
            assumptions=[*(a.model_dump() for a in args.assumptions), *week_notes],
            max_rounds=max_rounds,
            required=args.required,
            pins=pins,
            base=base,
        )
    except UnknownDomain:
        raise ToolError(f"올바르지 않은 분야입니다: {args.domain}") from None
    except NothingToFix:
        raise ToolError(NOTHING_TO_FIX) from None
    except ReviewError as e:
        raise ToolError(e.message) from None
    out = _out(result)
    ctx.emit(result_card(out, reviewable=out.draft_id is not None))  # 초안이 있을 때만 검토 단추
    if result.draft_id is None and not ctx.stop_requested():  # 초안이 하나도 없다 — 워크플로우에 실패로 남긴다
        raise ToolError(result.reason or "일정 초안을 만들지 못했습니다.")
    return out
