"""generate.extract_conditions — 요청·질문지 답·가정에서 입력 조건과 사실을 뽑는다(LLM light 한 번).

LLM 이 낸 조건은 하네스 형식 검사(validate_params)를 거친다. 틀린 것은 버리고 dropped 에 까닭을 남긴다.
LLM 이 낸 날짜(YYYY-MM-DD)는 그 연도가 원문(요청·질문지 답·가정)에 있어야 쓴다 — 지어낸 연도를 막는다.
개략 일정(L1·L2)은 자원을 다루지 않으므로 resource_cap 을 버린다.
조건 id 는 `in.<kind>` 또는 `in.<kind>.<대상>`(resource_cap 은 자원 id, blocked_period 는 꼬리표).
같은 id 가 다시 나오면 `.2`, `.3` … 을 붙인다.
시작일로부터의 기간으로 준 기한(finish_by 의 after_start, 예: 「착수 후 16주」)은 코드가 날짜로 바꾼다:
시작일(start_after 조건, 없으면 시작·착공일 사실) + 기간 − 1일, 달력 날 기준(주 = 7일, 개월 = 같은 날짜).
시작일을 모르면 조건을 만들지 않고 unknown 에 남긴다.
꼭 넣을 작업(required)은 LLM 이 읽은 이름을 다듬기만 한다(공백·빈 것·겹친 것, 최대 MAX_REQUIRED 개).
특정 작업의 날짜(pending_pins)는 액티비티가 아직 없어 조건으로 만들지 않고 {text, side, date} 로 낸다 — 생성 루프가 작업에 묶는다.
날짜는 위와 같이 그 연도가 원문에 있어야 쓴다. 없으면 버리고 unknown 에 남긴다(에이전트가 묻거나 가정한다).
"""

import calendar
import re
from datetime import date, timedelta
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, ValidationError

import app.tools.generate as package
from app.agent.generation_build import (
    ISO_DAY,
    ROUGH_RESOURCE_MESSAGE,
    start_date,
    uses_resources,
)
from app.agent.generation_steps import compact, level_line, strict_object, system_prompt
from app.domains.loader import DomainPack, UnknownDomain, resolve_pack
from app.harness.conditions import Condition, validate_params
from app.llm.client import LlmFailed, LlmNotReady
from app.tools.context import ToolContext, ToolError
from app.tools.registry import tool

ALLOWED_KINDS = ("start_after", "finish_by", "calendar", "blocked_period", "resource_cap", "max_duration", "text_only")
SOURCES = ("프롬프트", "질문지", "가정")
UNREADABLE_MESSAGE = "조건을 읽지 못했습니다. 다시 시도해 주세요."
CUT_MESSAGE = "답이 길이 제한에 걸려 잘렸습니다. 요청을 나누어 다시 시도해 주세요."
YEARLESS_MESSAGE = "원문에 연도가 없는 날짜는 쓰지 않습니다."
AFTER_START_MESSAGE = "시작일로부터의 기간이 올바르지 않습니다."
UNITS = ("일", "주", "개월")
MAX_REQUIRED = 30  # generate.run 이 받는 한도(RunIn.required)와 같다
MAX_PINS = 30  # generate.run 이 받는 한도(RunIn.pins)와 같다
# 종류마다 params 로 옮길 칸(LLM 답의 칸 이름 그대로)
_PARAM_FIELDS = {
    "start_after": ("date",),
    "finish_by": ("date",),
    "calendar": ("days_per_week", "holidays"),
    "blocked_period": ("start_md", "end_md", "tag"),
    "resource_cap": ("resource_id", "capacity"),
    "max_duration": ("days",),
    "text_only": (),
}
_TARGET = {"resource_cap": "resource_id", "blocked_period": "tag"}

_STR = {"type": "string"}
_NULL_STR = {"type": ["string", "null"]}
_NULL_INT = {"type": ["integer", "null"]}
_NULL_PAIR = {"type": ["array", "null"], "items": {"type": "integer"}}
_AFTER_START = strict_object({"amount": {"type": "integer"}, "unit": {"type": "string", "enum": list(UNITS)}})
_CONDITION = strict_object({
    "kind": {"type": "string", "enum": list(ALLOWED_KINDS)},
    "text": _STR,
    "source": {"type": "string", "enum": list(SOURCES)},
    "date": _NULL_STR,
    "resource_id": _NULL_STR,
    "capacity": _NULL_INT,
    "days_per_week": _NULL_INT,
    "holidays": {"type": ["array", "null"], "items": _STR},
    "start_md": _NULL_PAIR,
    "end_md": _NULL_PAIR,
    "tag": _NULL_STR,
    "days": _NULL_INT,
    "after_start": {"anyOf": [_AFTER_START, {"type": "null"}]},
})
_PIN = strict_object({"text": _STR, "side": {"type": "string", "enum": ["start", "finish"]}, "date": _STR})
EXTRACT_SCHEMA = strict_object({
    "conditions": {"type": "array", "items": _CONDITION},
    "facts": {"type": "array", "items": strict_object(
        {"label": _STR, "value": _STR, "source": {"type": "string", "enum": ["프롬프트", "질문지"]}}
    )},
    "assumptions": {"type": "array", "items": strict_object({"label": _STR, "value": _STR})},
    "unknown": {"type": "array", "items": _STR},
    "required": {"type": "array", "items": _STR},
    "pending_pins": {"type": "array", "items": _PIN},
})


class AnswerIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    question: str
    answer: str


class AssumedIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    question: str
    assumption: str


class ExtractIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    text: str = Field(min_length=1, description="사용자의 요청(프롬프트)")
    domain: str = Field(
        description="분야 id (예: construction, manufacturing, rnd, permitting, procurement, software, general 등)"
    )
    level: Literal["L1", "L2", "L3", "L4", "L5"] = Field(description="정밀도")
    answers: list[AnswerIn] = Field(default_factory=list, description="질문지·카드에서 받은 답")
    assumed: list[AssumedIn] = Field(default_factory=list, description="답하지 않아 가정으로 넘긴 질문")


class FactOut(BaseModel):
    label: str
    value: str
    source: str


class DroppedOut(BaseModel):
    kind: str
    reason: str


class PinOut(BaseModel):
    """특정 작업에 못 박을 날짜(어느 액티비티인지는 아직 모른다). side: 그 날 시작 | 그 날까지 끝."""

    text: str  # 사용자가 쓴 말
    side: Literal["start", "finish"]
    date: date


class ExtractOut(BaseModel):
    conditions: list[dict]  # Condition.to_dict() 모양, 겹 input
    facts: list[FactOut]
    assumptions: list[FactOut]  # source 는 "가정"
    unknown: list[str]
    dropped: list[DroppedOut]
    required: list[str]  # 꼭 넣을 작업 이름(사용자가 쓴 말) — generate.run 의 required 로 넘긴다
    pending_pins: list[PinOut]  # 특정 작업에 못 박을 날짜 — generate.run 의 pins 로 넘긴다


class _AfterStart(BaseModel):
    amount: int
    unit: Literal["일", "주", "개월"]


class _Proposed(BaseModel):
    """LLM 이 낸 조건 한 줄(모르는 종류도 받아서 dropped 로 알린다)."""

    kind: str
    text: str = ""
    source: Literal["프롬프트", "질문지", "가정"] = "프롬프트"
    date: str | None = None
    resource_id: str | None = None
    capacity: int | None = None
    days_per_week: int | None = None
    holidays: list[str] | None = None
    start_md: list[int] | None = None
    end_md: list[int] | None = None
    tag: str | None = None
    days: int | None = None
    after_start: _AfterStart | None = None  # finish_by 만: 시작일로부터의 기간(날짜는 코드가 셈한다)


class _Labeled(BaseModel):
    label: str
    value: str


class _ProposedPin(BaseModel):
    text: str
    side: Literal["start", "finish"]
    date: str


class _Reply(BaseModel):
    conditions: list[_Proposed] = []
    facts: list[FactOut] = []
    assumptions: list[_Labeled] = []
    unknown: list[str] = []
    required: list[str] = []
    pending_pins: list[_ProposedPin] = []


def _params(p: _Proposed, pack: DomainPack) -> dict:
    """그 종류의 칸만 옮긴다. null 칸은 빼고(검사가 '칸이 없습니다' 로 알린다), 달력 공휴일은 분야 기본값."""
    params = {f: getattr(p, f) for f in _PARAM_FIELDS[p.kind] if getattr(p, f) is not None}
    if p.kind == "calendar":
        holidays = p.holidays if p.holidays is not None else pack.default_calendar.holidays
        params["holidays"] = "KR" if holidays == ["KR"] else holidays
    return params


_RES_ID_RE = re.compile(r"^[a-z][a-z0-9_]{0,39}$")


def _problem(p: _Proposed, pack: DomainPack, level: str) -> str | None:
    if p.kind not in ALLOWED_KINDS:
        return f"쓸 수 없는 조건 종류입니다: {p.kind}"
    if p.kind == "resource_cap" and not uses_resources(level):
        return ROUGH_RESOURCE_MESSAGE
    if p.kind == "resource_cap":
        if pack.key_resources and p.resource_id not in {k.id for k in pack.key_resources}:
            return f"없는 자원입니다: {p.resource_id}"
        if not pack.key_resources and not (p.resource_id and _RES_ID_RE.fullmatch(p.resource_id)):
            return f"자원 id 형식이 올바르지 않습니다: {p.resource_id}"
    return None


def _condition_id(kind: str, params: dict, used: set[str]) -> str:
    base = f"in.{kind}" + (f".{params[_TARGET[kind]]}" if kind in _TARGET else "")
    cid, n = base, 1
    while cid in used:
        n += 1
        cid = f"{base}.{n}"
    used.add(cid)
    return cid


def _sources(args: ExtractIn) -> str:
    """날짜의 연도를 찾아볼 원문: 요청 + 질문지 답 + 가정."""
    return "\n".join([args.text, *(a.answer for a in args.answers), *(a.assumption for a in args.assumed)])


def _year_problem(days: list[str], sources: str) -> str | None:
    """날짜(YYYY-MM-DD) 가운데 연도 네 자리가 원문에 없는 것이 있으면 YEARLESS_MESSAGE."""
    return YEARLESS_MESSAGE if any(d[:4] not in sources for d in days) else None


def _dates(kind: str, params: dict) -> list[str]:
    if kind in ("start_after", "finish_by"):
        return [params["date"]]
    if kind == "calendar" and isinstance(params["holidays"], list):
        return list(params["holidays"])
    return []


def facts_from(facts: list[FactOut], sources: str) -> tuple[list[FactOut], list[DroppedOut]]:
    """값에 든 날짜의 연도가 원문에 없는 사실은 버린다(kind "fact")."""
    kept, dropped = [], []
    for f in facts:
        if problem := _year_problem(ISO_DAY.findall(f.value), sources):
            dropped.append(DroppedOut(kind="fact", reason=problem))
        else:
            kept.append(f)
    return kept, dropped


def _relative(p: _Proposed) -> bool:
    return p.kind == "finish_by" and p.after_start is not None


def _after(start: date, amount: int, unit: str) -> date:
    """시작일 + 기간 − 1일(달력 날). 개월은 같은 날짜로 세고 그 달에 없으면 그달 끝."""
    if unit == "개월":
        months = start.month - 1 + amount
        year, month = start.year + months // 12, months % 12 + 1
        end = date(year, month, min(start.day, calendar.monthrange(year, month)[1]))
    else:
        end = start + timedelta(days=amount * (7 if unit == "주" else 1))
    return end - timedelta(days=1)


def _known_start(kept: list[dict], facts: list[FactOut]) -> date | None:
    """뽑은 start_after 조건, 없으면 시작·착공일 사실의 날짜(생성과 같은 규칙). 모르면 None."""
    day, assumed = start_date([Condition.from_dict(c) for c in kept], [f.model_dump() for f in facts], date.today())
    return None if assumed else day


def _deadline(p: _Proposed, start: date) -> tuple[dict, str] | str:
    """after_start 기한 → (params, 조건 글) 또는 문제 글."""
    a = p.after_start
    try:
        day = _after(start, a.amount, a.unit).isoformat() if a.amount >= 1 else None
    except (OverflowError, ValueError):
        day = None
    if day is None:
        return AFTER_START_MESSAGE
    params = {"date": day}
    if problem := validate_params("finish_by", params):
        return problem
    return params, f"{p.text.strip()} (시작일 {start.isoformat()} + {a.amount}{a.unit})"


def conditions_from(
    proposed: list[_Proposed], pack: DomainPack, args: ExtractIn, facts: list[FactOut]
) -> tuple[list[dict], list[DroppedOut], list[str]]:
    """(조건, 버린 것, 더 모르는 것). after_start 기한은 다른 조건을 다 본 뒤 시작일로 날짜를 셈한다."""
    kept: list[dict] = []
    dropped: list[DroppedOut] = []
    used: set[str] = set()
    sources = _sources(args)
    relative = [p for p in proposed if _relative(p)]
    for p in proposed:
        if _relative(p):
            continue
        problem = _problem(p, pack, args.level)
        params = _params(p, pack) if problem is None else {}
        problem = problem or validate_params(p.kind, params) or _year_problem(_dates(p.kind, params), sources)
        if problem is not None:
            dropped.append(DroppedOut(kind=p.kind, reason=problem))
            continue
        cid = _condition_id(p.kind, params, used)
        kept.append(Condition(cid, "input", p.kind, params, p.text.strip(), p.source).to_dict())
    start = _known_start(kept, facts) if relative else None
    unknown: list[str] = []
    for p in relative:
        if start is None:
            unknown.append(f"시작일(완료 기한 「{p.text.strip()}」의 날짜 계산에 필요)")
            continue
        made = _deadline(p, start)
        if isinstance(made, str):
            dropped.append(DroppedOut(kind=p.kind, reason=made))
            continue
        params, text = made
        kept.append(Condition(_condition_id(p.kind, params, used), "input", p.kind, params, text, p.source).to_dict())
    return kept, dropped, unknown


def required_from(items: list[str]) -> list[str]:
    """꼭 넣을 작업 이름: 앞뒤 공백을 떼고 빈 것·겹친 것을 버린다(먼저 나온 차례, 최대 MAX_REQUIRED 개)."""
    names = dict.fromkeys(item.strip() for item in items)
    return [name for name in names if name][:MAX_REQUIRED]


def pins_from(proposed: list[_ProposedPin], sources: str) -> tuple[list[PinOut], list[DroppedOut], list[str]]:
    """(못 박을 날짜, 버린 것, 더 모르는 것). 글의 앞뒤 공백을 떼고 빈 글·겹친 것을 버린다(먼저 나온 차례, 최대 MAX_PINS 개).
    날짜 꼴·범위가 틀리면 버리고(kind "pin"), 연도가 원문에 없으면 쓰지 않고 unknown 에 남긴다."""
    kept: dict[tuple[str, str, str], PinOut] = {}
    dropped: list[DroppedOut] = []
    unknown: list[str] = []
    for p in proposed:
        text = p.text.strip()
        if not text:
            continue
        if problem := validate_params("finish_by", {"date": p.date}):  # 날짜 칸 하나만 보는 하네스 검사를 빌린다
            dropped.append(DroppedOut(kind="pin", reason=problem))
        elif _year_problem([p.date], sources):
            unknown.append(f"못 박을 날짜의 연도: 「{text}」")
        else:
            kept.setdefault((text, p.side, p.date), PinOut(text=text, side=p.side, date=p.date))
    return list(kept.values())[:MAX_PINS], dropped, unknown


def _user_text(args: ExtractIn, pack: DomainPack) -> str:
    lines = [level_line(args.level), f"요청(프롬프트): {args.text}", "질문지 답:"]
    lines += [f"- {a.question} → {a.answer}" for a in args.answers] or ["(없음)"]
    lines.append("답하지 않아 가정으로 넘긴 질문:")
    lines += [f"- {a.question} → 가정: {a.assumption}" for a in args.assumed] or ["(없음)"]
    if pack.key_resources:
        lines.append("분야 주요 자원 id: " + compact([k.id for k in pack.key_resources]))
    else:
        lines.append("분야 주요 자원 id: 자유 지정 (사용자가 말한 자원 제한은 영문 snake_case resource_id 로 추출)")
    return "\n".join(lines)


async def _ask(args: ExtractIn, pack: DomainPack, ctx: ToolContext) -> _Reply:
    messages = [
        {"role": "system", "content": system_prompt("extract", pack)},
        {"role": "user", "content": _user_text(args, pack)},
    ]
    llm = package.client_for(ctx)
    chat_session_id = getattr(ctx, "chat_session_id", None)  # 문맥이 대화 id 를 가질 때만
    try:
        reply = await llm.chat(
            "light", messages, json_schema=EXTRACT_SCHEMA, chat_session_id=chat_session_id, max_tokens=12000
        )
    except LlmNotReady as e:
        raise ToolError(e.message) from None
    except LlmFailed as e:
        raise ToolError(e.error.message) from None
    if reply.finish_reason == "length":  # max_tokens 에 걸려 잘린 답은 모양이 맞아도 쓰지 않는다
        raise ToolError(CUT_MESSAGE)
    try:
        return _Reply.model_validate(reply.parsed)
    except ValidationError:
        raise ToolError(UNREADABLE_MESSAGE) from None


@tool(
    "generate.extract_conditions",
    "일정 요청·질문지 답·가정으로 넘긴 질문에서 입력 조건(준공 기한·착공·달력·금지 기간·자원 대수·최대 기간·글 조건)과 "
    "사실(facts)·가정(assumptions)·꼭 넣을 작업(required)·특정 작업에 못 박을 날짜(pending_pins)를 뽑는다. "
    "형식이 틀린 조건, 원문에 연도가 없는 날짜, 개략 일정(L1·L2)의 자원 조건은 버리고 dropped 에 까닭을 남긴다"
    "(연도가 없는 못 박을 날짜는 unknown 에 남긴다). "
    "unknown 은 고른 정밀도에 꼭 있어야 하는데 아직 모르는 것 — 물을지(두 번째 질문) 가정할지 정할 때 쓴다. "
    "결과를 그대로 generate.run 에 넘긴다.",
)
async def extract_conditions(args: ExtractIn, ctx: ToolContext) -> ExtractOut:
    ctx.require_editor()  # 새 일정 만들기의 첫 단계 — 현장 관리자는 새 일정을 만들 수 없다(F4)
    try:
        pack = resolve_pack(args.domain)
    except UnknownDomain:
        raise ToolError(f"올바르지 않은 분야입니다: {args.domain}") from None
    reply = await _ask(args, pack, ctx)
    facts, dropped_facts = facts_from(reply.facts, _sources(args))
    conditions, dropped, unknown = conditions_from(reply.conditions, pack, args, facts)
    pins, dropped_pins, unknown_pins = pins_from(reply.pending_pins, _sources(args))
    return ExtractOut(
        conditions=conditions,
        facts=facts,
        assumptions=[FactOut(label=a.label, value=a.value, source="가정") for a in reply.assumptions],
        unknown=[*reply.unknown, *unknown, *unknown_pins],
        dropped=dropped + dropped_facts + dropped_pins,
        required=required_from(reply.required),
        pending_pins=pins,
    )
