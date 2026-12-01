"""에이전트 루프: 대화 메시지 하나를 받아 LLM(normal, 그림 턴이면 vision — image_turn)과 도구를 오가며(ReAct) 사건을 흘려보낸다.

한 턴의 흐름: 사용자 메시지 저장 → 메시지 조립(context.build_context) → LLM 에 도구 목록과 함께 묻기 →
도구 호출이 오면 단계마다 workflow·tool_start → 도구 실행(도구가 내는 사건은 바로 흘려보냄) → tool_end·workflow
→ 결과를 붙여 다시 묻기 → 도구 호출이 없으면 text 로 끝. 끝에는 [workflow] [usage] [error] done.
LLM 이나 도구를 기다리는 동안 PING_INTERVAL_S 마다 ping 을 낸다(연결 유지).

트랜잭션: LLM 을 부르기 전과 도구를 부르기 전에 늘 commit 한다(쓰기를 쥔 채 네트워크를 기다리지 않는다).
실패한 도구가 남긴 쓰기는 버린다(rollback). 도구가 낸 card·questionnaire·approval 사건은 도구가 끝난 뒤
같은 commit 에서 event 메시지로 저장한다(도구가 LLM 을 기다리는 동안 쓰지 않는다).
멈춤은 app.agent.turns 의 표시를 단계 사이에서 보고, 도구에도 ToolContext.stop_requested 로 넘긴다.
사용량은 턴 동안 이 대화에 생긴 llm_calls 줄의 합이다(도구 안의 LLM 호출 포함).
"""

import asyncio
import json
import logging
import math
import re
import time
import traceback
from collections.abc import AsyncIterator, Coroutine, Sequence
from contextlib import aclosing
from dataclasses import dataclass
from datetime import UTC, date, datetime

from pydantic import TypeAdapter, ValidationError
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.agent import gates, image_turn, must_ask, turns
from app.agent.context import (
    UiContext,
    arguments_text,
    build_context,
    result_text,
    wire,
)
from app.agent.events import AgentEvent, json_safe
from app.agent.trace import TraceLog, context_parts
from app.agent.workflow_log import TITLE_LIMIT, WorkflowLog
from app.files import schedule_import
from app.llm import assignments
from app.llm.client import LlmClient, LlmFailed, LlmNotReady, LlmReply, Usage
from app.outreach import policy
from app.store import approvals, chats, questionnaires, skills
from app.store import settings as settings_store
from app.store.llm_usage import UsageSum, last_call_id, usage_since
from app.store.messages import FIELD_READ_ONLY_MESSAGE
from app.store.schedules import NotFound, load
from app.store.tables import (
    FileRow,
    QuestionnaireRecord,
    User,
    WorkflowRun,
    WorkflowStep,
)
from app.tools import registry
from app.tools.context import ToolContext

logger = logging.getLogger(__name__)

MAX_STEPS = 12  # 한 턴의 LLM 호출 수 한도
PING_INTERVAL_S = 15.0  # 이만큼 아무 사건이 없으면 ping
SAVED_EVENTS = frozenset({"card", "questionnaire", "approval"})  # event 메시지로 저장하는 도구 사건
QUESTIONNAIRE_TITLE = "질문지 답"
REJECTED_TITLE = "승인 거부 뒤 다시 짜기"
_TITLES = {"questionnaire_submitted": QUESTIONNAIRE_TITLE, "approval_rejected": REJECTED_TITLE}  # 글이 아닌 시작
PING = AgentEvent("ping", {})
CUT_NOTE = " (답이 길어 잘렸습니다)"  # max_tokens 에 걸려 잘린 글 답 끝에 붙인다
_MAX_SQL_INT = 2**63 - 1
# 공정표 카드의 [일정 초안으로 가져오기]가 보내는 글(frontend ScheduleFileCard.tsx). 이 턴의 그 파일 schedule.import 는
# 모델이 confirmed 를 빼도 가져오기로 부르고, 모델이 뺀 시트·분야·정밀도·확인한 읽기는 이 대화의 확인 카드 값으로 채운다(I1).
# 한 턴에 같은 파일은 한 번만 가져오고, 같은 확인은 한 번만 한다(I1·I2).
# 열 대응(columns)은 모델이 넘긴 값을 쓰지 않는다: 확인한 읽기(reading_id)가 없던 예전 카드의 단추 턴에만 그 카드의 columns 로
# 부르고, 그 밖의 호출에서는 뺀다 — 읽기 없이 가져오는 길이 모델 손에 남지 않게(도구는 확인 단계로 간다).
IMPORT_BUTTON = re.compile(r"네, 확인했으니 이 파일\(#(\d+)\)을 일정 초안으로 가져와 줘\.?")
IMPORT_FILLED = ("sheet", "domain", "level", "reading_id")  # 단추 턴에 확인 카드에서 채우는 칸
_TRUTHY = TypeAdapter(bool)  # 도구 입력(pydantic)이 confirmed 를 읽는 것과 같게 읽는다
_FILE_ID = TypeAdapter(int)  # 도구 입력(pydantic)이 file_id 를 읽는 것과 같게 읽는다(7.0·"07"·" 7 " 은 모두 7)
# 한 턴에 같은 도구를 같은 인자로 불러 같은 까닭으로 FAILS_BEFORE_STOP 번 실패했으면 그 호출은 더 실행하지 않는다(I1 재확인).
FAILS_BEFORE_STOP = 2
# 현장 관리자에게 막힌 도구(ctx.require_editor, F4)가 실패했을 때 모델에게 주는 글 — 「인자를 고치라」 대신
ROLE_REFUSED = ("이 계정(현장 관리자)은 새 일정을 만들 수 없고 일정을 고치거나 승인함에 낼 수도 없습니다. 다른 도구로 이어 가지 "
                "말고, 할 수 없는 일을 사용자에게 분명히 말한 뒤 턴을 끝내세요 — 예: 「이 계정으로는 새 일정을 만들 수 없습니다.」")
FAILING_AGAIN = ("같은 도구 `{}`를 같은 인자로 이미 {}번 불렀고 매번 같은 까닭으로 실패했습니다: {} "
                 "이 호출은 실행하지 않았습니다. 인자를 바꿔 부르거나, 멈추고 그 까닭을 사용자에게 알리세요.")
ROLE_FAILING_AGAIN = ("도구 `{}`는 이 계정으로는 할 수 없는 일이라 이미 {}번 거절됐습니다: {} 이 호출은 실행하지 않았습니다. "
                      "다시 부르지 말고, 이 계정으로는 할 수 없다고 사용자에게 알린 뒤 턴을 끝내세요.")
ROLE_ERRORS = frozenset({FIELD_READ_ONLY_MESSAGE})  # 역할 거절(인자를 바꿔도 소용없다)
# 가드가 거절한 같은 호출이 또 오면 모델을 더 부르지 않고 턴을 끝낸다 — 사용자에게 보이는 글(「도구 id」는 화면이 한글 이름으로 바꾼다)
REPEAT_STOPPED = "「{}」 — 같은 요청이 같은 까닭으로 거듭 실패해 멈췄습니다. 까닭: {}"
ROLE_STOPPED = "「{}」 — 이 계정으로는 할 수 없는 요청이라 거듭 거절되어 멈췄습니다. 까닭: {}"
IMPORT_AGAIN = "이번 턴에 이 파일(#{})은 이미 가져왔습니다. 다시 부르지 말고 받은 결과를 사용자에게 알리세요."
ASKED_AGAIN = ("이번 턴에 이 파일(#{})은 빈 칸을 물을 질문지를 열었습니다(아직 가져오지 않았습니다). 다시 부르지 말고 "
               "질문지에 답해 달라고 말한 뒤 턴을 끝내세요 — 제출되면 answers·assumed 를 넣어 다시 부릅니다.")
ASKED_START_AGAIN = ("이번 턴에 이 파일(#{})은 시작 연·월을 묻는 질문을 열었습니다(아직 확인 카드를 띄우지 않았습니다). 다시 부르지 "
                     "말고 답해 달라고 말한 뒤 턴을 끝내세요 — 답이 오면 confirmed=false 와 그 reading_id, timeline_start"
                     "(답하지 않았으면 timeline_unknown=true)를 넣어 다시 부릅니다.")
ONE_PICTURE = "사진은 한 번에 한 장만 가져옵니다. 첫 장(#{})만 확인했습니다 — 나머지는 한 장씩 따로 올려 달라고 알리세요."
NO_DRAFT_AGAIN = "이번 턴에 이 파일(#{})은 초안을 만들지 못했습니다. 다시 부르지 말고 그 까닭을 사용자에게 알리세요."
CHECK_AGAIN = (
    "이번 턴에 이 파일(#{})은 이미 확인해 결과를 받았습니다(공정표면 요약 카드도 떴습니다). 다시 부르지 말고 그 결과를 "
    "사용자에게 말한 뒤 턴을 끝내세요 — 가져오기는 사용자가 [일정 초안으로 가져오기]를 누르거나 가져오라고 한 뒤입니다."
)


@dataclass(frozen=True)
class _Outcome:
    status: str  # workflow_runs.status: done | failed | stopped
    error: dict | None = None  # error 사건의 data


DONE = _Outcome("done")
STOPPED = _Outcome("stopped", {"code": "stopped", "message": "중단했습니다."})
STEP_LIMIT = _Outcome("failed", {"code": "step_limit", "message": "단계 한도에 닿아 멈췄습니다."})
NOT_READY = _Outcome("failed", {
    "code": "llm_not_ready",
    "message": "LLM 연결이 필요합니다. 설정에서 연결해 주세요.",
    "action": {"open": "settings", "params": {"section": "llm"}},
})
VISION_NOT_READY = _Outcome("failed", {**NOT_READY.error, "message": image_turn.NOT_READY_MESSAGE})  # 그림 턴
INTERNAL = _Outcome("failed", {"code": "internal_error", "message": "처리 중 문제가 생겼습니다."})


def _llm_failed(e: LlmFailed) -> _Outcome:
    return _Outcome("failed", {"code": "llm_failed", "message": e.error.message, "reason": e.error.code})


def _log_failure(what: str, chat_id: int, exc: BaseException) -> None:
    """예외 글에는 SQL 값·대화 글이 들어 있을 수 있어 종류와 위치(추적의 코드 줄)만 남긴다."""
    where = "".join(traceback.format_tb(exc.__traceback__))
    logger.error("%s: chat=%s (%s)\n%s", what, chat_id, type(exc).__name__, where)


def _count(n: int) -> int:
    return min(max(n, 0), _MAX_SQL_INT)


def _money(cost: float | None) -> float | None:
    return cost if cost is not None and math.isfinite(cost) else None


def _tokens(usage: Usage) -> int:
    return _count(_count(usage.input_tokens) + _count(usage.output_tokens))


def _storable(data: dict) -> dict:
    """DB JSON 칸에 넣을 수 있는 사본(서로게이트 정리, JSON 이 아닌 값은 글로)."""
    return json.loads(json.dumps(json_safe(data), ensure_ascii=False, default=str))


@dataclass(frozen=True)
class _Call:
    id: str
    name: str
    arguments: dict | None
    arguments_text: str  # LLM 에 다시 보낼 인자 글


def default_llm(session: Session) -> LlmClient:
    """루프가 쓰는 LLM. 시험은 이 함수를 바꿔 가짜 Liner 를 넣는다(루프는 `loop.default_llm` 으로 부른다)."""
    return LlmClient(session)


async def _next_event(task: asyncio.Future, queue: asyncio.Queue, interval: float) -> AgentEvent | None:
    """task 를 기다리며 큐에 들어온 사건 하나를 돌려준다. interval 초 동안 아무것도 없으면 PING,
    task 가 끝났고 남은 사건이 없으면 None. task 는 취소하지 않는다."""
    if queue.empty() and not task.done():
        getter = asyncio.ensure_future(queue.get())
        try:
            await asyncio.wait({task, getter}, timeout=interval, return_when=asyncio.FIRST_COMPLETED)
        finally:
            getter.cancel()  # 이미 끝났으면 아무 일도 없다(꺼내지 못한 사건은 큐에 남는다)
        if getter.done() and not getter.cancelled():
            return getter.result()
        if queue.empty() and not task.done():
            return PING
    return None if queue.empty() else queue.get_nowait()


def _user_content(session: Session, text: str | None, questionnaire_id: int | None, approval_id: int | None) -> dict:
    if approval_id is not None:  # 거부하고 다시 짜게 한 승인 건(대화 API 가 확인했다)
        row = approvals.get(session, approval_id)
        content = {"kind": "approval_rejected", "approval_id": approval_id, "title": row.title, "note": row.note}
        # 첫 저장(초안)이 거부된 것이면 적어 둔다 — 다시 만든 초안은 이 턴에 저장을 요청하지 않는다(context.rejection_text)
        return content | ({"first_save": True} if row.kind == "first_save" else {})
    if questionnaire_id is None:
        return {"kind": "text", "text": json_safe(text or "")}
    result = questionnaires.results(questionnaires.get(session, questionnaire_id))
    return {
        "kind": "questionnaire_submitted",
        "questionnaire_id": questionnaire_id,
        "answers": [a.model_dump() for a in result.answers],
        "assumed": [a.model_dump() for a in result.assumed],
    }


class _Turn:
    def __init__(self, session: Session, user: User, chat_session_id: int, ui: UiContext, llm: LlmClient) -> None:
        self.session = session
        self.user = user
        self.chat_id = chat_session_id
        self.ui = ui
        self.llm = llm
        self.outcome = DONE
        self.messages: list[dict] = []
        self.programs = {s.name: s.program for s in registry.list_tools(enabled_only=False)}
        self.mutating = {s.name for s in registry.list_tools(enabled_only=False) if s.mutates}  # 쓰기 도구
        self.schedule_id: int | None = None
        self.log: WorkflowLog | None = None
        self.calls_before: int | None = None  # 턴을 시작할 때의 마지막 llm_calls.id
        self.usage: UsageSum | None = None
        self.task: asyncio.Future | None = None  # 지금 기다리는 LLM 호출 또는 도구
        self.queue: asyncio.Queue = asyncio.Queue()
        self.collected: list[AgentEvent] = []  # 이번 도구가 낸, 저장할 사건
        self.step_n = 0
        self.calls_seen = 0
        self.trace: TraceLog | None = None  # 실행 추적(app.agent.trace)
        self.llm_ev, self.llm_t0, self.last_text = None, 0.0, ""  # 지금 llm 사건·그 시작·마지막 답 글
        self.chat_model: assignments.Assignment | None = None  # 이 대화에서 고른 모델(대화 호출에만, 설계 5-5)
        self.vision = image_turn.Vision()  # 그림 턴: 그림 읽기(vision) 모델·image_url (app.agent.image_turn)
        self.max_steps_cfg = MAX_STEPS
        self.tool_output_limit = 4000
        self.history_limit = 30
        self.enable_skill_match = True
        self.enable_self_reflection = True
        self.asked_questionnaire = False
        self.waiting_for_user = False
        self.wait_reason: str | None = None  # 기다리는 까닭: answer(질문 답) | approval(승인함) — workflow 사건에 싣는다
        self.import_file: str | None = None  # 이 턴이 가져오기 단추로 온 파일 id(IMPORT_BUTTON)
        self.save_draft: str | None = None  # 이 턴이 저장 단추로 온 초안 id(gates.SAVE_BUTTON)
        # 이 턴이 맞춰 달라고 하기 단추로 온 초안 id(gates.FIT_BUTTON) — 이 턴의 generate.run 은 그 초안을 바탕으로 부른다
        self.fit_draft: str | None = None
        self.retry_turn = False  # 승인 거부 뒤 다시 짜기 턴(approval_id 로 시작) — 두 질문을 다시 묻지 않는다
        # 이 턴에 성공한 schedule.import: ("checked", 파일, 시트) | ("imported"·"asked"·"asked_start"·"no_draft", 파일)
        # — 파일은 _file_key(도구가 읽는 정수의 글)
        self.import_seen: set[tuple] = set()
        self.picture_checked: str | None = None  # 이 턴에 확인(판독)이 끝난 그림 파일 id — 사진은 한 턴에 한 장
        # 지금 도구를 실행하지 않은 까닭(같은 가져오기·확인 되풀이, 문 — 저장 단추·두 질문, 같은 실패 되풀이)
        self.refused: str | None = None
        self.ran = False  # 지금 도구를 실제로 실행했는가(거절한 호출은 실패 횟수에 넣지 않는다)
        # 지금 호출을 문(gates)이 거절하는가 — 화면 사건에 refused: 창을 열지 않고 실패가 아닌 「거절」로 보인다
        self.gated = False
        self.failures: dict[tuple[str, str], tuple[str, int]] = {}  # 이 턴: (도구, 인자) → (마지막 오류, 연달아 같은 오류 수)
        self.guard_refused: set[tuple[str, str]] = set()  # 이 턴에 되풀이 실패로 한 번 거절한 (도구, 인자)
        # 이 턴에 문(gates)이 거절하며 남긴 말 — 같은 문에 걸리는 호출이 또 오면(인자가 달라도) 그 말로 턴을 끝낸다
        self.gate_stops: set[str] = set()
        self.hidden: frozenset[str] = frozenset()  # 이 턴에 모델에게 보이지 않는 도구(권한 — policy.hidden_tools)

    # ── 시작·끝 ──

    def begin(self, text: str | None, questionnaire_id: int | None, approval_id: int | None,
              file_ids: Sequence[int] = ()) -> None:
        """사용자 메시지를 저장하고(대화 제목·일정·붙인 파일도) commit 한 뒤 LLM 에 보낼 메시지를 만든다."""
        cfg = settings_store.get_agent_config(self.session)
        self.max_steps_cfg = int(cfg["max_steps"])
        self.tool_output_limit = int(cfg["tool_output_limit"])
        self.history_limit = int(cfg["history_limit"])
        self.enable_skill_match = bool(cfg["enable_skill_match"])
        self.enable_self_reflection = bool(cfg["enable_self_reflection"])
        self.calls_before = last_call_id(self.session)
        if self.user.role == "field":  # 남아 있던 새 일정 질문은 닫는다 — 이 계정으로는 새 일정을 만들 수 없다(F4)
            _close_generate_questions(self.session, self.chat_id)
        button = IMPORT_BUTTON.fullmatch((text or "").strip())
        self.import_file = button.group(1) if button else None
        self.save_draft = gates.save_draft_of(text)
        self.text = text  # 이번 턴의 사용자 글(기준일 문 — gates.actual_refusal)
        self.fit_draft = gates.fit_draft_of(text)
        self.retry_turn = approval_id is not None
        chat = chats.get_chat(self.session, self.chat_id)
        picked = image_turn.picked(self.session, file_ids)
        content = _user_content(self.session, text, questionnaire_id, approval_id) | image_turn.refs(picked)
        title = _TITLES.get(content["kind"]) or content["text"].strip()[:TITLE_LIMIT]
        if not chat.title:
            chat.title = title
        if self.ui.schedule_id is not None:
            chat.schedule_id = self.ui.schedule_id
        self.schedule_id = chat.schedule_id
        self.chat_model = assignments.chat_model(self.session, self.chat_id)
        request = wire("user", content)["content"]  # 모델이 읽는 글 그대로
        self.log = WorkflowLog(self.session, self.chat_id, title=title, request=request)
        message = chats.add_message(self.session, self.chat_id, "user", content)
        image_turn.attach(self.session, self.chat_id, picked)
        self.session.commit()
        self.trace = TraceLog(self.session, self.chat_id, message.id)
        ui = UiContext(self.ui.program, self.schedule_id, self.ui.selected_activity)
        self.messages = build_context(self.session, self.user, self.chat_id, ui, history_limit=self.history_limit)
        self.matched_skill = skills.match_skill(self.session, text or "") if self.enable_skill_match else None
        if self.matched_skill is not None and self.messages and self.messages[0].get("role") == "system":
            self.messages[0]["content"] += "\n\n" + skills.skill_prompt_block(self.matched_skill)
            skills.record_use(self.session, self.matched_skill.id)
        self.vision.start(self.messages, picked)
        self.hidden = policy.hidden_tools(self.session, self.user)
        tools = registry.as_llm_tools(hidden=self.hidden)
        parts = context_parts(self.session, self.user, self.chat_id, ui, tools, history_limit=self.history_limit)
        self.trace.context(parts, len(self.messages) - 1, len(tools))
        self.trace.skill(self.matched_skill)

    def close_log(self) -> None:
        """턴의 사용량(llm_calls 합)을 읽고 실행 기록을 닫는다."""
        if self.calls_before is not None:
            self.usage = usage_since(self.session, self.chat_id, self.calls_before)
        if self.log is not None:
            u = self.usage
            tokens = _count(u.input_tokens + u.output_tokens) if u else 0
            wf_status = "waiting" if self.outcome.status == "done" and self.waiting_for_user else self.outcome.status
            self.log.wait_reason = self.wait_reason if wf_status == "waiting" else None
            self.log.finish(wf_status, tokens=tokens, cost=_money(u.cost) if u else None)
        if self.trace is not None:
            self.trace.end(self.outcome.status, (self.outcome.error or {}).get("message", self.last_text))
        self.session.commit()

    def abort(self, outcome: _Outcome) -> None:
        """턴이 중간에 끊겼다(연결 끊김·취소·예상 못 한 오류): 기다리던 것을 멈추고, 남은 쓰기를 버리고, 기록을 닫는다.

        await 하지 않는다(취소 중에는 기다리는 곳마다 다시 취소된다).
        """
        self.cancel_task()
        self.outcome = outcome
        try:
            self.session.rollback()
            self.close_log()
        except Exception as exc:  # noqa: BLE001 — 기록을 닫지 못해도 원래 예외를 가리지 않는다(종류·위치만 남김)
            _log_failure("워크플로우 기록을 닫지 못했습니다", self.chat_id, exc)

    def final_events(self) -> list[AgentEvent]:
        events = [self.log.event()] if self.log is not None and self.log.run_id is not None else []
        if self.usage is not None and self.usage.calls:
            u = self.usage
            usage = {"input_tokens": u.input_tokens, "output_tokens": u.output_tokens, "cost": u.cost, "calls": u.calls}
            events.append(AgentEvent("usage", usage))
        if self.outcome.error is not None:
            events.append(AgentEvent("error", self.outcome.error))
        return [*events, AgentEvent("done", {})]

    # ── 단계 ──

    async def events(self, max_steps: int) -> AsyncIterator[AgentEvent]:
        try:
            if getattr(self, "matched_skill", None) is not None:
                yield AgentEvent("notice", {"text": f"저장된 스킬 「{self.matched_skill.name}」을 적용했습니다."})
            for _ in range(max_steps):
                if self.stopping():
                    return
                for event in self.vision.flush(self.session, self.messages):  # 끼울 그림·그림 읽기 안내
                    yield event
                while True:  # 그림을 보낸 호출이 거절되면 그림을 글로 바꿔 한 번 더(image_turn.Vision.fallback)
                    self.llm_ev = self.trace.llm_start(image_turn.for_trace(self.messages), self.vision.purpose)
                    self.session.commit()  # llm 사건(ms 없음)을 호출 전에 쓴다
                    self.llm_t0 = time.perf_counter()
                    with assignments.using_chat_model(self.chat_model):  # 이 호출 작업에만(도구 안 호출은 배정 그대로)
                        self.start(self.llm.chat(self.vision.purpose, self.messages,
                                                 tools=registry.as_llm_tools(hidden=self.hidden),
                                                 chat_session_id=self.chat_id))
                    while (event := await self.waiting()) is not None:
                        yield event
                    reply = self.reply()
                    if reply is not None or not self.vision.fallback(self.messages, self.outcome.error):
                        break
                    self.outcome = DONE
                    if self.stopping():
                        return
                if reply is None:
                    return
                text = json_safe(reply.text)
                if not reply.tool_calls:
                    if reply.finish_reason == "length":
                        text = f"{text}{CUT_NOTE}" if text else CUT_NOTE.strip()
                    self.answer(text)
                    if text:
                        yield AgentEvent("text", {"text": text})
                    return
                calls = self.record_calls(reply, text)
                if text:
                    yield AgentEvent("text", {"text": text})
                for call in calls:
                    if self.stopping():
                        return
                    gate = self._gate(call)
                    if gate is not None and gate[1] in self.gate_stops:  # 문이 거절한 일을 또 청했다 — 모델을 더 부르지 않는다
                        if gate[0] == must_ask.GENERATE_NEEDS_ASK:  # 물으라고 했는데 묻지 않았다 — 루프가 두 질문을 연다
                            async for event in self._ask_must(call):
                                yield event
                        self.answer(gate[1])  # 실패가 아니다: 턴은 그대로 끝나고(done) 사용자는 이 말만 본다
                        yield AgentEvent("text", {"text": gate[1]})
                        return
                    if self._call_key(call) in self.guard_refused:  # 거절한 같은 호출이 또 왔다 — 모델을 더 부르지 않는다
                        self.outcome = self._repeat_stopped(call)
                        return
                    self.gated = gate is not None
                    for event in self.start_tool(call, reply, text):
                        yield event
                    self.refused = self._import_again(call) or self._gate_refused(gate) or self._failing_again(call)
                    self.ran = False
                    if call.name == "ask.questionnaire" and self.asked_questionnaire:
                        self.start(self._reject_duplicate_questionnaire())
                    elif self.refused is not None:
                        self.start(self._refuse(self.refused))
                    else:
                        self.ran = True
                        self.start(registry.call(call.name, call.arguments, self.tool_context()))
                    while (event := await self.waiting()) is not None:
                        yield event
                    for event in self.end_tool(call):
                        yield event
            self.outcome = STEP_LIMIT
        finally:
            self.cancel_task()

    def stopping(self) -> bool:
        if turns.stop_requested(self.chat_id):
            self.outcome = STOPPED
            return True
        return False

    def start(self, work: Coroutine) -> None:
        """LLM 호출이나 도구를 따로 돌린다(기다리는 동안 사건·ping 을 내보내려고)."""
        self.queue = asyncio.Queue()
        self.task = asyncio.ensure_future(work)

    async def waiting(self) -> AgentEvent | None:
        event = await _next_event(self.task, self.queue, PING_INTERVAL_S)
        if event is not None and event.type in SAVED_EVENTS:
            self.collected.append(event)
        return event

    def reply(self) -> LlmReply | None:
        """끝난 LLM 호출의 답. 부를 수 없었거나 실패했으면 outcome 을 정하고 None."""
        task, self.task = self.task, None
        answer = None
        try:
            answer = task.result()
        except LlmNotReady as e:
            self.outcome = VISION_NOT_READY if self.vision.on and e.reason == "no_connection" else NOT_READY
        except LlmFailed as e:
            self.outcome = _llm_failed(e)
        error = self.outcome.error["message"] if answer is None else None
        self.trace.llm_end(self.llm_ev, answer, error, int((time.perf_counter() - self.llm_t0) * 1000))
        return answer

    def tool_context(self) -> ToolContext:
        return ToolContext(
            session=self.session, user=self.user, schedule_id=self.schedule_id,
            emit=lambda event: self.queue.put_nowait(event), chat_session_id=self.chat_id,
            stop_requested=lambda: turns.stop_requested(self.chat_id),
        )

    def save(self, role: str, content: dict) -> None:
        """메시지를 저장 목록에 더하고 다음 요청 메시지에도 붙인다(commit 은 부르는 쪽)."""
        content = json_safe(content)
        chats.add_message(self.session, self.chat_id, role, content)
        self.messages.append(wire(role, content))

    def answer(self, text: str) -> None:
        self.last_text = text
        if text:
            self.save("assistant", {"kind": "text", "text": text})
            self.session.commit()

    def record_calls(self, reply: LlmReply, text: str) -> list[_Call]:
        calls = []
        for c in reply.tool_calls:
            self.calls_seen += 1
            arguments, text_args = json_safe(c.arguments), json_safe(arguments_text(c.arguments, c.raw_arguments))
            filled = arguments
            if self._button_import(json_safe(c.name), arguments):  # 단추로 온 가져오기(I1): 기록에도 실제로 부를 인자
                filled = self._button_arguments(arguments)
            elif json_safe(c.name) == "schedule.import" and isinstance(arguments, dict) and "columns" in arguments:
                filled = {k: v for k, v in arguments.items() if k != "columns"}  # 모델이 넘긴 열 대응은 쓰지 않는다
            elif self._button_fit(json_safe(c.name), arguments):  # 단추로 온 맞춤: 그 글의 초안이 바탕이다(기록에도)
                filled = {**arguments, "base_draft_id": int(self.fit_draft)}
            if filled != arguments:
                arguments, text_args = filled, json.dumps(filled, ensure_ascii=False)
            calls.append(_Call(json_safe(c.id) or f"call_{self.calls_seen}", json_safe(c.name), arguments, text_args))
        tool_calls = [{"id": c.id, "name": c.name, "arguments": c.arguments_text} for c in calls]
        self.save("assistant", {"kind": "tool_calls", "text": text, "tool_calls": tool_calls})
        self.session.commit()
        return calls

    def start_tool(self, call: _Call, reply: LlmReply, why: str) -> list[AgentEvent]:
        program = self.programs.get(call.name)
        self.step_n = self.log.step_started(
            tool=call.name, program=program, why=why, arguments=call.arguments_text,
            model=json_safe(reply.model), tokens=_tokens(reply.usage), cost=_money(reply.usage.cost),
        )
        self.trace.attach_run(self.log.run_id)
        self.session.commit()
        start = {"run_id": self.log.run_id, "n": self.step_n, "call_id": call.id, "tool": call.name,
                 "program": None if self.gated else program, "arguments": call.arguments_text}
        if self.gated:  # 문이 실행하지 않을 호출: 그 프로그램 창을 열지 않는다(화면도 refused 면 열지 않는다)
            start["refused"] = True
        return [self.log.event(), AgentEvent("tool_start", start)]

    def end_tool(self, call: _Call) -> list[AgentEvent]:
        """도구 결과를 기록한다: 단계 닫기, 모아 둔 사건을 event 메시지로, tool 메시지 — 한 번에 commit."""
        result = self.task.result()
        self.task = None
        result = self.vision.after_tool(call.name, result)  # 붙이지 않은 그림은 결과에 까닭(image_note)
        if not result.ok:
            self.session.rollback()  # 실패한 도구가 남긴 쓰기는 저장하지 않는다
        output = result.output if result.ok and isinstance(result.output, dict) else {}
        # 가져오기는 안에서 ask.questionnaire 를 부른다 — 그 결과(step asked)를 같은 기준으로 본다. 가져오기가 초안을 만들면
        # generate.run 처럼 결과 카드에서 멈춘다(승인함에 내지 않는다 — 기다리는 것이 없다)
        drafted = call.name == "schedule.import" and output.get("step") == "drafted"
        if call.name in ("schedule.create_project", "out.submit_change"):
            created_sid = output.get("schedule_id")
            if isinstance(created_sid, int):
                self.schedule_id = created_sid
        if (call.name == "ask.questionnaire" and result.ok) or (call.name == "schedule.import" and output.get("step") == "asked"):
            self.asked_questionnaire = self.asked_questionnaire or call.name == "ask.questionnaire"
            self.waiting_for_user, self.wait_reason = True, "answer"
        elif call.name in ("out.submit_change", "scenario.submit", "rules.propose") and result.ok:
            applied = output.get("applied")
            if applied is False:
                self.waiting_for_user, self.wait_reason = True, "approval"
            elif applied is True:
                self.waiting_for_user = False
        elif (call.name in ("generate.run", "generate.extract_conditions", "schedule.create_project") and result.ok) or drafted:
            self.waiting_for_user = False
        self.note_import(call, result)
        if self.ran:
            self.note_failure(call, result)
        stopped = result.ok and turns.stop_requested(self.chat_id)  # 도는 동안 멈춤을 눌렀다
        self.log.step_finished(self.step_n, result, stopped, self.gated)  # 넷째: 문이 거절했는가(refused)
        for event in self.collected:
            chats.add_message(self.session, self.chat_id, "event", _storable({"type": event.type, "data": event.data}))
        self.collected = []
        tool_content = result_text(result, limit=self.tool_output_limit)
        if not result.ok and self.enable_self_reflection:
            reflection = (
                "이번 턴에 이미 질문(카드 또는 질문지)을 보냈습니다. 도구를 더 호출하지 말고 사용자에게 답을 요청하며 턴을 마치세요."
                if call.name == "ask.questionnaire" and self.asked_questionnaire
                else self.refused or (ROLE_REFUSED if result.error == FIELD_READ_ONLY_MESSAGE else
                                      f"도구 `{call.name}` 실패 — 오류 원인을 확인해 인자를 고치거나 대안 도구를 사용하세요.")
            )
            tool_content = json.dumps(
                {"error": json_safe(result.error) or "도구 실행에 실패했습니다.", "reflection": reflection},
                ensure_ascii=False,
            )
        refused = {"refused": True} if self.gated else {}  # 문이 실행하지 않았다 — 화면은 실패가 아닌 「거절」
        self.save("tool", {"kind": "tool_result", "tool_call_id": call.id, "name": call.name, "ok": result.ok,
                           "content": tool_content, **refused})
        self.session.commit()
        end = {"run_id": self.log.run_id, "n": self.step_n, "call_id": call.id, "tool": call.name,
               "ok": result.ok, "ms": result.ms, "error": json_safe(result.error), **refused}
        return [AgentEvent("tool_end", end), self.log.event()]

    async def _reject_duplicate_questionnaire(self) -> registry.ToolResult:
        return registry.ToolResult(
            ok=False,
            output=None,
            error="이번 턴에 이미 질문(카드 또는 질문지)을 보냈습니다. 사용자의 답을 기다린 뒤 다음 턴에 진행하세요.",
            ms=0,
        )

    def _button_import(self, name: str, arguments: object) -> bool:
        """가져오기 단추로 온 턴의 그 파일 schedule.import 다(I1)."""
        return (self.import_file is not None and name == "schedule.import" and isinstance(arguments, dict)
                and _file_key(arguments.get("file_id")) == _file_key(self.import_file))

    def _button_fit(self, name: str, arguments: object) -> bool:
        """맞춰 달라고 하기 단추로 온 턴의 generate.run 이다 — 모델이 base_draft_id 를 빼거나 다른 값을 넣어도 그 글의 초안
        id 로 부른다(두 질문 문이 「묻고 나서」로 돌려보내지 않게)."""
        return self.fit_draft is not None and name == "generate.run" and isinstance(arguments, dict)

    def _button_arguments(self, arguments: dict) -> dict:
        """단추로 온 가져오기의 인자: confirmed 는 true, 모델이 뺀 시트·분야·정밀도·확인한 읽기(reading_id)는 이 대화의
        확인 카드 값(I1) — 그 읽기가 이 사용자·대화·파일의 것인지는 도구가 다시 본다.
        모델이 넣은 값은 그대로 둔다. 분야·정밀도가 없는 예전 카드는 확인 단계와 같은 셈의 기본값으로 채운다.
        열 대응(columns)은 모델이 넣은 값을 버리고, 카드에 columns 가 있고 reading_id 가 없을 때(예전 카드)만 카드의 것을 넣는다."""
        card = _checked_card(self.session, self.chat_id, self.import_file, arguments.get("sheet"))
        known: dict = {}
        if card is not None:
            known = {k: card.get(k) for k in IMPORT_FILLED}
            rows = card.get("rows") if isinstance(card.get("rows"), int) else 0
            known = {**schedule_import.defaults(self.session, self.schedule_id, rows),
                     **{k: v for k, v in known.items() if v is not None}}
        missing = {k: v for k, v in known.items() if v is not None and arguments.get(k) is None}
        arguments = {k: v for k, v in arguments.items() if k != "columns"}
        if card is not None and card.get("columns") is not None and card.get("reading_id") is None:
            missing["columns"] = card["columns"]
        return {**arguments, **missing, "confirmed": True}

    @staticmethod
    def _call_key(call: _Call) -> tuple[str, str]:
        args = call.arguments if call.arguments is not None else call.arguments_text
        return call.name, json.dumps(args, ensure_ascii=False, sort_keys=True, default=str)

    def note_failure(self, call: _Call, result: registry.ToolResult) -> None:
        """실행한 호출의 결과를 센다: 같은 (도구, 인자)가 같은 오류로 연달아 실패한 수. 성공하면 지운다.
        쓰기 도구가 성공하면 실패 원인이 바뀌었을 수 있어(예: 일정을 만든 뒤 다시 읽기) 센 것과 거절한 것을 모두 지운다."""
        key = self._call_key(call)
        if result.ok:
            self.failures.pop(key, None)
            if call.name in self.mutating:
                self.failures.clear()
                self.guard_refused.clear()
            return
        error = json_safe(result.error) or ""
        last, n = self.failures.get(key, ("", 0))
        self.failures[key] = (error, n + 1 if error == last else 1)

    def _failing_again(self, call: _Call) -> str | None:
        """이 턴에 같은 도구·같은 인자가 같은 까닭으로 FAILS_BEFORE_STOP 번 실패했으면 실행하지 않을 까닭(거절했다고 적어 둔다).
        역할 거절이면 인자를 바꾸라고 하지 않는다. 아니면 None."""
        key = self._call_key(call)
        error, n = self.failures.get(key, ("", 0))
        if n < FAILS_BEFORE_STOP:
            return None
        self.guard_refused.add(key)
        return (ROLE_FAILING_AGAIN if error in ROLE_ERRORS else FAILING_AGAIN).format(call.name, n, error)

    def _repeat_stopped(self, call: _Call) -> _Outcome:
        """거절한 같은 호출이 또 와서 턴을 끝낸다(끝 까닭 repeated_failure). 글은 코드가 쓴다 — 도구와 마지막 실패 까닭."""
        error = self.failures.get(self._call_key(call), ("", 0))[0]
        message = (ROLE_STOPPED if error in ROLE_ERRORS else REPEAT_STOPPED).format(call.name, error)
        return _Outcome("failed", {"code": "repeated_failure", "message": message, "tool": call.name})

    def note_import(self, call: _Call, result: registry.ToolResult) -> None:
        """성공한 schedule.import 가 무엇을 했는지 적는다: 확인 · 질문지만 엶 · 초안 없음 · 가져옴(초안을 만듦)."""
        if call.name != "schedule.import" or not result.ok or not isinstance(call.arguments, dict):
            return
        if not isinstance(result.output, dict):
            return
        fid, step = _file_key(call.arguments.get("file_id")), result.output.get("step")
        if step == "checked":
            self.import_seen.add(("checked", fid, call.arguments.get("sheet")))
            if result.output.get("read_by") == "llm" and self._is_picture(fid):  # 그림 한 장의 확인(판독)이 끝났다
                self.picture_checked = self.picture_checked or fid
        elif step == "asked":  # 시작 연·월을 물었는지 빈 칸을 물었는지는 결과의 next(다음 할 일)로 가른다
            start = "timeline_start" in str(result.output.get("next") or "")
            self.import_seen.add(("asked_start" if start else "asked", fid))
        else:
            draft = result.output.get("draft") or {}
            self.import_seen.add(("imported" if draft.get("draft_id") is not None else "no_draft", fid))

    def _is_picture(self, fid: str) -> bool:
        """그 파일이 그림인가(올릴 때 내용으로 가린 종류)."""
        row = self.session.get(FileRow, int(fid)) if fid.isdigit() and int(fid) <= _MAX_SQL_INT else None
        return row is not None and row.kind == "image"

    def _import_again(self, call: _Call) -> str | None:
        """이 턴에 이미 가져온 파일을 다시 가져오거나 같은 확인을 다시 하면 실행하지 않을 까닭(I1·I2). 이 턴에 확인한 파일은
        이 턴에 가져오지 않는다(카드를 사용자가 본 뒤에). 이 턴에 그림 한 장을 확인했으면 다른 그림은 실행하지 않는다
        (사진은 한 번에 한 장). 아니면 None."""
        if call.name != "schedule.import" or not isinstance(call.arguments, dict):
            return None
        fid = _file_key(call.arguments.get("file_id"))
        if self.picture_checked not in (None, fid) and self._is_picture(fid):
            return ONE_PICTURE.format(self.picture_checked)
        if ("imported", fid) in self.import_seen:
            return IMPORT_AGAIN.format(fid)
        if ("asked", fid) in self.import_seen:
            return ASKED_AGAIN.format(fid)
        if ("asked_start", fid) in self.import_seen:
            return ASKED_START_AGAIN.format(fid)
        if ("no_draft", fid) in self.import_seen:
            return NO_DRAFT_AGAIN.format(fid)
        importing = _is_import(call.arguments)
        if not importing and ("checked", fid, call.arguments.get("sheet")) in self.import_seen:
            return CHECK_AGAIN.format(fid)
        # 이 턴에 그 파일을 확인했으면(처음 확인이든, 가져오라고 왔는데 읽기를 쓸 수 없어 도구가 다시 확인했든) 이 턴에는
        # 가져오지 않는다 — 사용자가 본 적 없는 카드로는 가져오지 않는다. 낡은 읽기의 다시 확인도 그래서 턴에 파일마다 한 번이다.
        # 가져오기인지는 도구와 같게 본다(_is_import) — confirmed 를 빼고 answers 를 지어내거나 시트를 바꿔도 같다
        if importing and any(seen[:2] == ("checked", fid) for seen in self.import_seen):
            return CHECK_AGAIN.format(fid)
        return None

    def _gate(self, call: _Call) -> tuple[str, str] | None:
        """문(app.agent.gates)이 이 호출을 실행하지 않을 까닭(모델에게 줄 글)과, 같은 문에 또 걸려 턴을 끝낼 때 사용자에게
        보일 말. 걸리지 않으면 None. 저장 단추로 온 턴이 아닌 초안 저장 요청(gates.save_refusal), 두 질문을 묻기 전이거나
        방금 물은 턴의 일정 생성(gates.generate_refusal)."""
        why = gates.save_refusal(self.save_draft, call.name, call.arguments)
        if why is not None:
            return why, gates.SAVE_STOPPED
        if call.name == "schedule.record_actual":  # 기준일을 말하지 않은 턴의 기준일 옮김(gates.actual_refusal)
            why = gates.actual_refusal(call.name, call.arguments, self._data_date(), self.text)
            return None if why is None else (why, gates.ACTUAL_STOPPED)
        if call.name != "generate.run" or self.user.role == "field":  # 현장 관리자는 도구가 역할로 거절한다(F4)
            return None
        why = gates.generate_refusal(call.name, call.arguments, asked=must_ask.asked(self.session, self.chat_id),
                                     asked_this_turn=self.asked_questionnaire, exempt=self.retry_turn)
        return None if why is None else (why, gates.GENERATE_STOPPED)

    def _data_date(self) -> date | None:
        """대화 일정의 지금 기준일(일정이 없거나 찾지 못하면 None)."""
        try:
            return None if self.schedule_id is None else load(self.session, self.schedule_id)[0].data_date
        except NotFound:
            return None

    def _gate_refused(self, gate: tuple[str, str] | None) -> str | None:
        """문이 거절한 까닭(없으면 None). 거절했다고 적어 둔다 — 같은 문에 걸리는 호출이 이 턴에 또 오면(제목만 바꾼 저장
        요청처럼 인자가 달라도) 턴을 끝내고, 사용자에게는 모델용 글 대신 그 문의 말(gates.SAVE_STOPPED 등)을 보인다."""
        if gate is None:
            return None
        self.gate_stops.add(gate[1])
        return gate[0]

    async def _ask_must(self, call: _Call) -> AsyncIterator[AgentEvent]:
        """두 질문을 낸 적 없이 generate.run 이 거듭 와 턴을 끝낼 때: 묻겠다는 말만 남지 않게 두 질문을 직접 연다 — 거절된
        호출의 분야·정밀도로 ask.questionnaire(purpose generate, 질문 없음)를 부른 것과 같다(카드가 대화에 저장되고 다음 턴에
        must_ask.asked 가 참이 된다). 분야가 없거나 올바르지 않아 열지 못하면 아무것도 내지 않는다(말 한 줄로 끝난다)."""
        args = call.arguments if isinstance(call.arguments, dict) else {}
        if not isinstance(args.get("domain"), str):
            return
        ask = {"purpose": "generate", "title": must_ask.ASK_TITLE, "domain": args["domain"], "level": args.get("level"),
               "questions": []}
        self.start(registry.call("ask.questionnaire", ask, self.tool_context()))
        while (event := await self.waiting()) is not None:
            yield event
        result, self.task = self.task.result(), None
        if not result.ok:
            self.session.rollback()
        for event in self.collected:
            chats.add_message(self.session, self.chat_id, "event", _storable({"type": event.type, "data": event.data}))
        self.collected = []
        self.session.commit()

    async def _refuse(self, why: str) -> registry.ToolResult:
        return registry.ToolResult(ok=False, output=None, error=why, ms=0)

    def cancel_task(self) -> None:
        if self.task is not None and not self.task.done():
            self.task.cancel()


def _loaded(text: str | None) -> dict:
    try:
        value = json.loads(text or "{}")
    except ValueError:
        return {}
    return value if isinstance(value, dict) else {}


def _close_generate_questions(session: Session, chat_id: int) -> None:
    """현장 관리자의 턴 앞: 이 대화에서 새 일정 질문(ask.questionnaire purpose generate)을 기다리던 실행을 끝내고(stopped),
    그 질문 카드·질문지를 닫는다 — 까닭(역할 거절 글)은 질문 단계 출력과 카드 data 의 closed 에 남는다(재확인 2 #45).
    commit 은 부르는 쪽(begin)이 한다."""
    runs = session.scalars(select(WorkflowRun).where(WorkflowRun.chat_session_id == chat_id, WorkflowRun.status == "waiting"))
    titles: set[str] = set()
    ids: set[int] = set()
    for run in runs:
        steps = session.scalars(select(WorkflowStep).where(WorkflowStep.run_id == run.id,
                                                           WorkflowStep.tool == "ask.questionnaire"))
        asks = [s for s in steps if _loaded(s.input_json).get("purpose") == "generate"]
        if not asks:
            continue
        run.status, run.ended_at = "stopped", datetime.now(UTC)
        for step in asks:
            out = _loaded(step.output_json)
            step.output_json = json.dumps({**out, "closed": FIELD_READ_ONLY_MESSAGE}, ensure_ascii=False)
            titles.add(str(_loaded(step.input_json).get("title")))
            if out.get("mode") == "questionnaire" and isinstance(out.get("id"), int):
                ids.add(out["id"])
    if not titles:
        return
    for qid in ids:
        record = session.get(QuestionnaireRecord, qid)
        if record is not None and record.status == "open":
            record.status = "closed"
    for message in chats.messages(session, chat_id):
        content = message.content_json if isinstance(message.content_json, dict) else {}
        data = content.get("data") if message.role == "event" else None
        if not isinstance(data, dict):
            continue
        card = content.get("type") == "card" and data.get("kind") == "mini_questions" and data.get("title") in titles
        if card or (content.get("type") == "questionnaire" and data.get("id") in ids):
            message.content_json = {**content, "data": {**data, "closed": FIELD_READ_ONLY_MESSAGE}}


def _file_key(value: object) -> str:
    """file_id 를 견줄 글: 도구(pydantic ImportIn.file_id)가 읽는 정수의 글 — 표기만 다른 값(7.0·"07"·" 7 "·"+7")은 같은
    파일이다. 정수로 읽지 못하는 값은 그대로 글로(도구가 인자 오류로 거절한다)."""
    try:
        return str(_FILE_ID.validate_python(value))
    except ValidationError:
        return str(value)


def _is_import(arguments: dict) -> bool:
    """schedule.import 호출이 「가져오기」인가 — 도구(import_schedule)가 보는 것과 같게: confirmed 가 pydantic 이 참으로 읽는
    값(true·"true"·1·"yes" …)이거나 answers·assumed 가 있다. 읽지 못하는 confirmed 는 가져오기가 아니다(도구가 인자 오류로
    거절한다)."""
    try:
        confirmed = _TRUTHY.validate_python(arguments.get("confirmed") or False)
    except ValidationError:
        confirmed = False
    return confirmed or bool(arguments.get("answers") or arguments.get("assumed"))


def _checked_card(session: Session, chat_id: int, file_id: str, sheet: object) -> dict | None:
    """이 대화에 마지막으로 뜬 그 파일의 확인 카드(card:schedule_file) data. 시트를 주면 그 시트의 것만. 없으면 None."""
    for message in reversed(chats.messages(session, chat_id)):
        content = message.content_json if isinstance(message.content_json, dict) else {}
        data = content.get("data") if message.role == "event" and content.get("type") == "card" else None
        if (isinstance(data, dict) and data.get("kind") == "schedule_file" and str(data.get("file_id")) == file_id
                and (sheet is None or data.get("sheet") == sheet)):
            return data
    return None


async def run_turn(
    session: Session,
    user: User,
    chat_session_id: int,
    text: str | None,
    ui: UiContext,
    *,
    llm: LlmClient | None = None,
    max_steps: int | None = None,
    questionnaire_id: int | None = None,
    approval_id: int | None = None,
    file_ids: Sequence[int] = (),
) -> AsyncIterator[AgentEvent]:
    """한 턴을 돌며 사건을 내보낸다. 마지막 사건은 늘 done({}).

    text·questionnaire_id(제출된 질문지의 답·가정으로 이어 가기)·approval_id(거부하고 다시 짜게 한 승인 건으로
    이어 가기) 가운데 하나를 준다. file_ids 는 text 와 함께 이번 메시지에 붙인 파일(그림이 있으면 그림 턴 — image_turn).
    대화가 이 사용자의 것인지, 질문지·승인 건이 맞는지, 이미 도는 턴이 있는지는 부르는 쪽(대화 API)이 확인한다.
    턴을 시작하다 실패해도 error(internal_error)·done 으로 끝난다.
    스트림이 닫히거나(연결 끊김) 취소되면 실행을 stopped 로 닫고 그대로 끝난다(더 내보내지 않는다).
    """
    turn = _Turn(session, user, chat_session_id, ui, llm or default_llm(session))
    try:
        turn.begin(text, questionnaire_id, approval_id, file_ids)
        steps = max_steps if max_steps is not None else turn.max_steps_cfg
        async with aclosing(turn.events(steps)) as events:
            async for event in events:
                yield event
        turn.close_log()
    except (GeneratorExit, asyncio.CancelledError):
        turn.abort(STOPPED)
        raise
    except Exception as exc:  # noqa: BLE001 — 예상 못 한 오류도 화면에 error·done 으로 끝을 알린다(종류·위치만 남김)
        _log_failure("에이전트 턴 실패", chat_session_id, exc)
        turn.abort(INTERNAL)
    for event in turn.final_events():
        yield event
