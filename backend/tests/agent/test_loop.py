"""에이전트 루프: 도구 호출 왕복·사건 차례·워크플로우 기록·멈춤·대화 기록 창·사용량."""

import asyncio
import hashlib
import json
import re
import sqlite3
from datetime import UTC, date, datetime
from pathlib import Path

import pytest
from pydantic import BaseModel
from sqlalchemy import select

import app.tools.generate as generate_tools
from app.agent import context, gates, loop, turns
from app.agent.context import UiContext, build_context
from app.agent.events import AgentEvent, json_safe, to_sse
from app.agent.generation import generate
from app.agent.loop import run_turn
from app.agent.must_ask import GENERATE_NEEDS_ASK, GENERATE_SAME_TURN
from app.agent.workflow_log import WorkflowLog
from app.llm.client import LlmClient
from app.store import approvals as approvals_store
from app.store import chats
from app.store import drafts as drafts_store
from app.store import questionnaires as qstore
from app.store.files import raw_path
from app.store.messages import FIELD_READ_ONLY_MESSAGE
from app.store.questionnaires import Question
from app.store.tables import (
    Approval,
    ChatMessage,
    FileRow,
    ImportReading,
    LlmCall,
    QuestionnaireRecord,
    ScheduleDraft,
    SkillRow,
    TraceEvent,
    User,
    WorkflowRun,
    WorkflowStep,
)
from app.tools import registry
from app.tools.context import ToolContext, ToolError
from app.tools.generate import import_schedule as import_tool
from tests import import_files
from tests.approval_doubles import make_draft
from tests.gen_doubles import (
    FINISH_BY,
    SCHED_LATE_BY_3,
    SCHED_OK,
    START_FACT,
    WBS_OK,
    sched,
    script,
)
from tests.llm_doubles import FakeLiner, add_connection, chat_body
from tests.loop_doubles import FAIL, ScriptedLlm, asked_must, calls, raw_call, reply
from tests.tool_doubles import Empty, SpyIn, registered

NO_UI = UiContext(None, None, None)


@pytest.fixture(autouse=True)
def all_tools():
    registry.load_all()


@pytest.fixture
def admin_user(session) -> User:
    return session.scalars(select(User).where(User.login_id == "admin")).one()


@pytest.fixture
def chat_id(session, admin_user) -> int:
    return chats.create_chat(session, user_id=admin_user.id).id


@pytest.fixture
def run(session, admin_user, chat_id):
    """run(대본 LLM, 글, ui=…, max_steps=…) → 턴의 사건 목록. 기본 연결이 있다."""
    add_connection(session)

    async def go(llm: ScriptedLlm, text, *, ui=NO_UI, max_steps=12, **kw):
        client = LlmClient(session, transport=llm.transport)
        turn = run_turn(session, admin_user, chat_id, text, ui, llm=client, max_steps=max_steps, **kw)
        return [e async for e in turn]

    return go


@pytest.fixture
def run_no_llm(session, admin_user, chat_id):
    """LLM 연결이 하나도 없는 턴."""

    async def go(text):
        client = LlmClient(session, transport=ScriptedLlm().transport)
        return [e async for e in run_turn(session, admin_user, chat_id, text, NO_UI, llm=client)]

    return go


@pytest.fixture
def spy_llm() -> ScriptedLlm:
    return ScriptedLlm([reply("네")])


def types(events: list[AgentEvent]) -> list[str]:
    return [e.type for e in events]


def stored(session, chat_id) -> list[tuple[str, dict]]:
    session.expire_all()
    rows = session.scalars(select(ChatMessage).where(ChatMessage.session_id == chat_id).order_by(ChatMessage.id))
    return [(m.role, m.content_json) for m in rows]


# ── 지시서 시험 ─────────────────────────────────────────────────────


async def test_plain_answer(run):
    ev = await run(ScriptedLlm([reply("안녕하세요")]), "안녕")
    assert [e.type for e in ev] == ["text", "usage", "done"]


async def test_tool_call_roundtrip_is_logged(run, session):
    ev = await run(ScriptedLlm([calls("schedule.read", {}), reply("62개입니다")]), "액티비티 몇 개야?")
    assert [e.type for e in ev if e.type.startswith("tool")] == ["tool_start", "tool_end"]
    assert session.query(WorkflowStep).one().tool == "schedule.read"


async def test_step_limit_stops(run, session):
    llm = ScriptedLlm([calls("schedule.read", {})] * 20)
    ev = await run(llm, "x", max_steps=3)
    assert ev[-2].data["code"] == "step_limit" and ev[-1].type == "done"
    assert ev[-2].data["message"] == "단계 한도에 닿아 멈췄습니다."
    assert len(llm.requests) == 3 and session.query(WorkflowStep).count() == 3
    assert session.query(WorkflowRun).one().status == "failed"


async def test_llm_not_ready_points_to_settings(run_no_llm, session, chat_id):  # Review Focus 2
    ev = await run_no_llm("x")
    assert ev[0].type == "error" and ev[0].data["action"]["open"] == "settings"
    assert types(ev) == ["error", "done"]
    assert ev[0].data == {
        "code": "llm_not_ready",
        "message": "LLM 연결이 필요합니다. 설정에서 연결해 주세요.",
        "action": {"open": "settings", "params": {"section": "llm"}},
    }
    assert stored(session, chat_id) == [("user", {"kind": "text", "text": "x"})]  # 대화는 남는다


async def test_llm_fails_midway_keeps_conversation(run, session, chat_id):  # Review Focus 2
    ev = await run(ScriptedLlm([calls("schedule.read", {}), FAIL("timeout")]), "x")
    assert ev[-2].type == "error" and session.query(WorkflowRun).one().status == "failed"
    assert ev[-2].data == {"code": "llm_failed", "message": "응답이 너무 늦습니다.", "reason": "timeout"}
    assert [role for role, _ in stored(session, chat_id)] == ["user", "assistant", "tool"]


async def test_daily_cost_cap_stops_the_turn_before_calling(run, session, chat_id, monkeypatch):
    from app.llm import daily_cap
    from app.store import settings as settings_store

    monkeypatch.delenv(daily_cap.ENV, raising=False)
    settings_store.set_llm_daily_usd(session, 1.0)
    session.add(LlmCall(purpose="normal", model="m", requested_model="m", routing_strategy=None, cost=1.0,
                        cost_estimated=True, latency_ms=1, ok=True))
    session.commit()
    llm = ScriptedLlm([reply("안 불려야 한다")])
    ev = await run(llm, "x")
    assert ev[-2].type == "error" and ev[-2].data == {"code": "llm_failed", "reason": "daily_cap", "message": (
        "오늘 LLM 비용 상한($1.00)에 닿아 내일 다시 쓸 수 있습니다. 관리자가 개발 콘솔 → 「하네스·차단 시험」 탭에서 상한을 바꿀 수 있습니다.")}
    assert llm.requests == [] and session.query(LlmCall).count() == 1  # 보내지 않았고 기록도 없다
    assert stored(session, chat_id) == [("user", {"kind": "text", "text": "x"})]


async def test_ui_context_reaches_prompt(run, spy_llm, sid):
    await run(spy_llm, "이거 당겨 줘", ui=UiContext("schedule", sid, "A2020"))
    assert "A2020" in spy_llm.last_messages_text


# ── 사건 차례·워크플로우 기록(R13) ───────────────────────────────────


async def test_tool_turn_event_order(run, sid):
    llm = ScriptedLlm([calls("schedule.read", {}, text="일정을 읽겠습니다."), reply("두 개입니다.")])
    ev = await run(llm, "몇 개야?", ui=UiContext("schedule", sid, None))
    assert types(ev) == [
        "text", "workflow", "tool_start", "tool_end", "workflow", "text", "workflow", "usage", "done",
    ]
    start, end = ev[2].data, ev[3].data
    run_id = ev[1].data["run_id"]
    assert start == {
        "run_id": run_id, "n": 1, "call_id": "call_1", "tool": "schedule.read", "program": "schedule-table",
        "arguments": "{}",
    }
    assert end["ok"] is True and end["error"] is None and end["tool"] == "schedule.read" and end["ms"] >= 0
    assert (end["run_id"], end["n"], end["call_id"]) == (run_id, 1, "call_1")
    step = {"n": 1, "tool": "schedule.read", "program": "schedule-table"}
    assert ev[1].data == {"run_id": run_id, "status": "running", "steps": [{**step, "status": "running"}],
                          "wait_reason": None}
    assert ev[4].data == {"run_id": run_id, "status": "running", "steps": [{**step, "status": "done"}],
                          "wait_reason": None}
    assert ev[6].data == {"run_id": run_id, "status": "done", "steps": [{**step, "status": "done"}],
                          "wait_reason": None}
    assert ev[0].data == {"text": "일정을 읽겠습니다."} and ev[5].data == {"text": "두 개입니다."}


async def test_no_run_row_for_a_pure_text_answer(run, session):
    await run(ScriptedLlm([reply("안녕하세요")]), "안녕")
    assert session.query(WorkflowRun).count() == 0 and session.query(WorkflowStep).count() == 0


async def test_step_records_why_program_model_tokens_cost_and_ms(run, session, sid):
    why = "일정을 먼저 읽겠습니다. " + "가" * 300
    first = calls("schedule.read", {}, text=why, model="m-1", prompt_tokens=7, completion_tokens=3, cost=0.01)
    await run(ScriptedLlm([first, reply("끝")]), "몇 개야?", ui=UiContext("schedule", sid, None))
    step = session.query(WorkflowStep).one()
    assert (step.n, step.tool, step.program, step.status) == (1, "schedule.read", "schedule-table", "done")
    assert step.why == why.strip()[:200] and len(step.why) == 200
    assert (step.model, step.tokens, step.cost) == ("m-1", 10, 0.01) and step.ms >= 0
    assert json.loads(step.input_json) == {} and json.loads(step.output_json)["activity_count"] == 2
    run_row = session.query(WorkflowRun).one()
    assert (run_row.title, run_row.request, run_row.status) == ("몇 개야?", "몇 개야?", "done")
    assert run_row.ended_at is not None and run_row.started_at is not None


async def test_failed_tool_step_keeps_the_error(run, session):
    await run(ScriptedLlm([calls("schedule.read", {}), reply("일정이 없네요")]), "x")
    step = session.query(WorkflowStep).one()
    assert step.status == "failed" and json.loads(step.output_json) == {"error": "대상 일정이 없습니다."}


async def test_run_title_is_the_request_cut_at_40(run, session):
    text = "가" * 60
    await run(ScriptedLlm([calls("schedule.read", {}), reply("끝")]), text)
    assert session.query(WorkflowRun).one().title == "가" * 40


# ── 트랜잭션(R2) ────────────────────────────────────────────────────


async def test_no_write_is_pending_or_locked_during_llm_calls(run, session):
    path = session.get_bind().url.database
    seen: list = []

    def probe(_body):
        seen.append(bool(session.new or session.dirty or session.deleted))
        con = sqlite3.connect(path, timeout=0)
        try:
            con.execute("BEGIN IMMEDIATE")
            con.rollback()
            seen.append("free")
        except sqlite3.OperationalError:
            seen.append("locked")
        finally:
            con.close()

    def writer(args: Empty, ctx) -> Empty:  # 쓰고 flush 만 하는 도구
        ctx.session.add(User(login_id="w", name="w", role="user", password_hash="x"))
        ctx.session.flush()
        return Empty()

    with registered("writer", writer):
        await run(ScriptedLlm([calls("writer", {}), reply("끝")], on_request=probe), "써 줘")
    assert seen == [False, "free", False, "free"]
    assert session.query(LlmCall).count() == 2  # 사용량 기록 세션도 막히지 않았다
    assert session.scalar(select(User).where(User.login_id == "w")) is not None  # 도구의 쓰기는 저장됐다


async def test_failed_tool_writes_are_rolled_back(run, session):
    def half(args: Empty, ctx) -> Empty:
        ctx.session.add(User(login_id="half", name="h", role="user", password_hash="x"))
        ctx.session.flush()
        raise RuntimeError("boom")

    with registered("half", half):
        await run(ScriptedLlm([calls("half", {}), reply("끝")]), "x")
    session.expire_all()
    assert session.scalar(select(User).where(User.login_id == "half")) is None


# ── 대화 기록 재구성(R3·R11) ────────────────────────────────────────


def _assistant_arguments(body: dict) -> str:
    assistant = next(m for m in body["messages"] if m.get("tool_calls"))
    return assistant["tool_calls"][0]["function"]["arguments"]


@pytest.mark.parametrize(
    "raw, sent",
    [("{oops", "{oops"), (..., "{}"), (None, "{}"), (5, "5"), ("null", "{}"), ('{"a": 1}', '{"a": 1}')],
    ids=["broken", "missing", "json_null", "number", "null_text", "object"],
)
async def test_history_tool_arguments_use_raw_text_and_never_null(run, raw, sent):
    llm = ScriptedLlm([raw_call("schedule.read", raw), reply("끝")])
    await run(llm, "x")
    assert _assistant_arguments(llm.bodies[1]) == sent


class BigOut(BaseModel):
    text: str


async def test_tool_results_go_back_as_json_text_cut_at_4000(run, session, chat_id):
    def big(args: Empty, ctx) -> BigOut:
        return BigOut(text="가" * 5000)

    with registered("big", big):
        llm = ScriptedLlm([calls("big", {}), calls("schedule.read", {}, call_id="call_2"), reply("끝")])
        await run(llm, "x")
    tool_messages = [m for m in llm.bodies[2]["messages"] if m["role"] == "tool"]
    full = json.dumps({"text": "가" * 5000}, ensure_ascii=False)
    assert tool_messages[0] == {"role": "tool", "tool_call_id": "call_1", "content": full[:4000] + "\n(뒤는 생략)"}
    err_payload = json.loads(tool_messages[1]["content"])
    assert err_payload["error"] == "대상 일정이 없습니다." and "reflection" in err_payload
    assert stored(session, chat_id)[2][1]["content"] == full[:4000] + "\n(뒤는 생략)"


async def test_model_sees_only_the_last_30_messages(run, session, chat_id):
    for i in range(40):
        chats.add_message(session, chat_id, "user" if i % 2 == 0 else "assistant", {"kind": "text", "text": f"말{i:03d}"})
    session.commit()
    llm = ScriptedLlm([reply("네")])
    await run(llm, "마지막")
    texts = [m["content"] for m in llm.bodies[0]["messages"][1:]]
    assert len(texts) == 30 and texts[0] == "말011" and texts[-1] == "마지막"
    assert llm.bodies[0]["messages"][0]["role"] == "system"


def test_history_drops_orphan_tool_results_and_fills_missing_ones(session, admin_user, chat_id):
    add = lambda role, content: chats.add_message(session, chat_id, role, content)
    add("tool", {"kind": "tool_result", "tool_call_id": "old", "name": "x", "ok": True, "content": "{}"})
    add("user", {"kind": "text", "text": "둘 다 읽어 줘"})
    add("assistant", {"kind": "tool_calls", "text": "", "tool_calls": [
        {"id": "c1", "name": "schedule.read", "arguments": "{}"},
        {"id": "c2", "name": "calc.cpm", "arguments": "{}"},
    ]})
    add("tool", {"kind": "tool_result", "tool_call_id": "c1", "name": "schedule.read", "ok": True, "content": "{}"})
    add("user", {"kind": "text", "text": "다시"})
    session.commit()
    messages = build_context(session, admin_user, chat_id, NO_UI)[1:]
    assert [m["role"] for m in messages] == ["user", "assistant", "tool", "tool", "user"]
    assert messages[1]["content"] is None
    assert messages[1]["tool_calls"][1] == {
        "id": "c2", "type": "function", "function": {"name": "calc.cpm", "arguments": "{}"},
    }
    assert messages[3]["tool_call_id"] == "c2" and "실행하지 않았습니다" in messages[3]["content"]


def test_context_has_rules_levels_domain_schedule_and_condition_counts(
    session, admin_user, chat_id, sid, monkeypatch
):
    monkeypatch.setattr(context, "today", lambda: date(2026, 11, 20))
    system = build_context(session, admin_user, chat_id, UiContext("schedule", sid, "A"))[0]
    assert system["role"] == "system"
    text = system["content"]
    assert "날짜를 계산하지 말고 도구 결과의 날짜만 말한다" in text
    # I6: 날짜는 코드가 만든 날짜 도우미에서 옮겨 쓴다(모델이 날짜를 만들지 않는다)
    assert "## 날짜 도우미" in text and "- 오늘: 2026-11-20 (금)" in text and "- 올해: 2026년 · 내년: 2027년" in text
    assert "날짜 도우미에 보이는 날짜나 사용자가 연·월·일을 모두 적은 날짜만" in text
    assert "값을 짐작하지 말고 질문으로 묻는다" in text and "2027-11-30로 가정" not in text
    assert "정밀도 5단계:" in text and "분야: 건설 (construction)" in text and "construction(건설)" in text
    # m10: 도구 이름은 모델이 보는 꼴(__) 그대로
    for name in ("generate__extract_conditions", "ask__questionnaire", "ask__fill_answers", "generate__run"):
        assert name in text
    assert "generate.run" not in text and "ask.questionnaire" not in text
    assert "열린 프로그램: schedule" in text and "#1 시험 일정" in text and "완료일 2027-03-05" in text
    assert "액티비티 2개" in text and "조건 0개" in text
    assert "고른 액티비티: A 작업 A" in text and "시작 2027-03-01" in text


def test_context_condition_counts_by_layer(session, admin_user, chat_id):
    from tests import schedules

    conds = [
        {"id": "base.no_cycle", "layer": "base", "kind": "no_cycle", "params": {}, "text": "고리 없음", "source": "기본 규칙"},
        {"id": "in.finish_by", "layer": "input", "kind": "finish_by", "params": {"date": "2027-12-31"},
         "text": "준공", "source": "프롬프트"},
        {"id": "d.t", "layer": "domain", "kind": "text_only", "params": {}, "text": "글", "source": "분야 규칙",
         "enabled": False},
    ]
    sid = schedules.store(session, schedules.sample(), conds)
    text = build_context(session, admin_user, chat_id, UiContext(None, sid, None))[0]["content"]
    assert "조건 3개 (기본 1 · 분야 1 · 내 규칙 0 · 입력 1) · 꺼짐 1개 · 자동 점검 안 됨 1개" in text


def test_context_says_when_the_schedule_cannot_be_read(session, admin_user, chat_id):
    text = build_context(session, admin_user, chat_id, UiContext(None, 999, "A2020"))[0]["content"]
    assert "#999 일정을 읽을 수 없습니다: 일정을 찾을 수 없습니다." in text and "고른 액티비티: A2020" in text


# ── 사용량(R12) ─────────────────────────────────────────────────────


async def test_usage_sums_the_turn(run, session):
    first = calls("schedule.read", {}, prompt_tokens=100, completion_tokens=10, cost=0.5)
    ev = await run(ScriptedLlm([first, reply("끝", prompt_tokens=200, completion_tokens=20, cost=0.25)]), "x")
    usage = next(e for e in ev if e.type == "usage").data
    assert usage == {"input_tokens": 300, "output_tokens": 30, "cost": 0.75, "calls": 2}
    row = session.query(WorkflowRun).one()
    assert (row.tokens, row.cost) == (330, 0.75)


async def test_usage_cost_is_null_when_no_reply_reports_it(run):
    ev = await run(ScriptedLlm([reply("끝", cost=None)]), "x")
    assert next(e for e in ev if e.type == "usage").data["cost"] is None


# ── 멈춤(R10) ───────────────────────────────────────────────────────


async def test_stop_flag_ends_the_turn_between_steps(run, session, chat_id):
    def stopper(args: Empty, ctx) -> Empty:
        turns.request_stop(chat_id)
        return Empty()

    claim = turns.claim(chat_id)
    try:
        with registered("stopper", stopper):
            llm = ScriptedLlm([calls("stopper", {}), calls("stopper", {}), reply("끝")])
            ev = await run(llm, "x")
    finally:
        turns.release(chat_id, claim)
    assert ev[-2].data == {"code": "stopped", "message": "중단했습니다."} and ev[-1].type == "done"
    assert len(llm.requests) == 1 and session.query(WorkflowRun).one().status == "stopped"
    assert [e.data["status"] for e in ev if e.type == "workflow"][-1] == "stopped"


async def test_closing_the_stream_mid_turn_stops_the_run(session, admin_user, chat_id):
    add_connection(session)
    llm = ScriptedLlm([calls("schedule.read", {}), reply("끝")])
    agen = run_turn(session, admin_user, chat_id, "x", NO_UI, llm=LlmClient(session, transport=llm.transport))
    async for ev in agen:
        if ev.type == "tool_start":
            break
    await agen.aclose()
    session.expire_all()
    row, step = session.query(WorkflowRun).one(), session.query(WorkflowStep).one()
    assert (row.status, step.status) == ("stopped", "stopped") and row.ended_at is not None


async def test_cancel_during_an_llm_call_stops_the_run(session, admin_user, chat_id):
    add_connection(session)
    llm = ScriptedLlm([calls("schedule.read", {}), reply("끝")])
    llm.on_request = lambda _body: setattr(llm, "delay_s", 5) if llm.bodies else None  # 둘째 호출만 늦다
    seen: list[str] = []

    async def consume():
        client = LlmClient(session, transport=llm.transport)
        async for ev in run_turn(session, admin_user, chat_id, "x", NO_UI, llm=client):
            seen.append(ev.type)

    task = asyncio.create_task(consume())

    async def second_call_started():
        while len(llm.bodies) < 2:
            await asyncio.sleep(0.01)

    await asyncio.wait_for(second_call_started(), 2)
    task.cancel()
    with pytest.raises(asyncio.CancelledError):
        await task
    session.expire_all()
    assert session.query(WorkflowRun).one().status == "stopped" and "done" not in seen


async def test_unexpected_error_ends_with_internal_error(run, session, monkeypatch, caplog):
    def broken(self, *args):
        word = "chat"
        raise RuntimeError(f"secret-{word}-text")  # 코드 줄(추적에 보임)에 글이 그대로 있지 않게

    monkeypatch.setattr(WorkflowLog, "step_finished", broken)
    ev = await run(ScriptedLlm([calls("schedule.read", {}), reply("끝")]), "x")
    assert ev[-2].data == {"code": "internal_error", "message": "처리 중 문제가 생겼습니다."} and ev[-1].type == "done"
    session.expire_all()
    assert session.query(WorkflowRun).one().status == "failed"
    assert "RuntimeError" in caplog.text and "broken" in caplog.text  # 종류와 위치만
    assert "secret-chat-text" not in caplog.text  # 예외 글(SQL 값·대화 글일 수 있음)은 남기지 않는다


# ── 도구가 내는 사건(바로 흘려보냄)·질문지·생성 결과 ──────────────────


async def test_tool_events_reach_the_stream_while_the_tool_runs(session, admin_user, chat_id):
    add_connection(session)
    gate = asyncio.Event()

    async def slow(args: Empty, ctx) -> Empty:
        ctx.emit(AgentEvent("card", {"kind": "progress"}))
        await gate.wait()
        return Empty()

    async def consume(agen) -> list[str]:
        seen = []
        async for ev in agen:
            seen.append(ev.type)
            if ev.type == "card":
                gate.set()  # 도구가 끝나기 전에 카드를 받았다
        return seen

    with registered("slow", slow):
        llm = ScriptedLlm([calls("slow", {}), reply("끝")])
        agen = run_turn(session, admin_user, chat_id, "x", NO_UI, llm=LlmClient(session, transport=llm.transport))
        seen = await asyncio.wait_for(consume(agen), 3)
    assert seen.index("tool_start") < seen.index("card") < seen.index("tool_end")


def _question(qid: str) -> dict:
    return {"id": qid, "group": "범위", "question": f"{qid} 는?", "assumption": f"{qid} 가정"}


async def test_questionnaire_tool_gets_the_chat_session_id(run, session, chat_id):
    args = {"purpose": "generate", "domain": "construction", "title": "일정 질문", "questions": [_question(x) for x in ("a", "b", "c")]}
    ev = await run(ScriptedLlm([calls("ask.questionnaire", args), reply("질문지에 답해 주세요.")]), "일정 만들어 줘")
    qid = next(e.data["id"] for e in ev if e.type == "questionnaire")
    assert session.get(QuestionnaireRecord, qid).chat_session_id == chat_id
    assert {"program": "questionnaire", "params": {"id": str(qid)}} in [e.data for e in ev if e.type == "open_window"]


async def test_questionnaire_submission_starts_a_turn_with_answers_and_assumptions(run, session, chat_id):
    questions = [
        Question(id="floors", group="범위", question="지상 몇 층인가요?", assumption="5층으로 가정합니다.",
                 options=[{"value": "5", "label": "5층"}, {"value": "10", "label": "10층"}]),
        Question(id="finish", group="날짜", question="준공 목표일은?", assumption="18개월 뒤로 가정합니다."),
    ]
    qid = qstore.create(session, purpose="generate", title="질문", questions=questions, prefilled=[],
                        domain="construction", level="L3", chat_session_id=chat_id)
    qstore.answer(session, qid, "floors", "10")
    qstore.submit(session, qid)
    llm = ScriptedLlm([reply("조건을 다시 뽑겠습니다.")])
    await run(llm, None, questionnaire_id=qid)
    role, content = stored(session, chat_id)[0]
    assert role == "user" and content == {
        "kind": "questionnaire_submitted", "questionnaire_id": qid,
        "answers": [{"question_id": "floors", "question": "지상 몇 층인가요?", "value": "10", "label": "10층"}],
        "assumed": [{"question_id": "finish", "question": "준공 목표일은?", "assumption": "18개월 뒤로 가정합니다."}],
    }
    user_text = llm.last_body["messages"][-1]["content"]
    assert "질문지 제출됨" in user_text and "- 지상 몇 층인가요?: 10층" in user_text
    assert "- 준공 목표일은?: 18개월 뒤로 가정합니다." in user_text
    session.expire_all()
    assert chats.get_chat(session, chat_id).title == "질문지 답"


async def test_generation_cards_stream_live_and_the_result_card_is_not_repeated(run, session, chat_id, monkeypatch):
    asked_must(session, chat_id)
    gen = FakeLiner()
    script(gen, WBS_OK, SCHED_OK)
    monkeypatch.setattr(generate_tools, "client_for", lambda ctx: LlmClient(ctx.session, transport=gen.transport))
    args = {"domain": "construction", "level": "L3", "request": "5층 사무동", "facts": [START_FACT]}
    ev = await run(ScriptedLlm([calls("generate.run", args), reply("초안을 만들었습니다.")]), "일정 만들어 줘")
    names = types(ev)
    cards = [(i, e.data) for i, e in enumerate(ev) if e.type == "card"]
    stages = [i for i, data in cards if data["kind"] == "generation"]
    results = [(i, data) for i, data in cards if data["kind"] == "generation_result"]
    assert len(results) == 1  # 도구가 낸 카드 하나뿐(루프는 다시 만들지 않는다)
    (result, card), = results
    assert names.index("tool_start") < stages[0] < result < names.index("tool_end")
    assert card["ok"] is True and card["finish"] == "2027-04-05" and card["activity_count"] == 4
    assert len(gen.requests) == 2  # 도구 안의 LLM 호출은 도구의 가짜 Liner 로 갔다
    assert session.query(WorkflowStep).one().status == "done"


async def test_schedule_from_ui_is_remembered_by_the_session(run, session, chat_id, sid):
    llm = ScriptedLlm([reply("네"), calls("schedule.read", {}), reply("두 개")])
    await run(llm, "a", ui=UiContext("schedule", sid, None))
    await run(llm, "b")  # ui 에 일정이 없어도 대화의 일정을 쓴다
    session.expire_all()
    assert chats.get_chat(session, chat_id).schedule_id == sid
    assert session.query(WorkflowStep).one().status == "done"


def test_today_is_seoul_time(monkeypatch):
    class Clock(datetime):
        @classmethod
        def now(cls, tz=None):
            return datetime(2026, 11, 20, 15, 30, tzinfo=UTC).astimezone(tz)  # 서울은 이미 21일 0시 30분

    monkeypatch.setattr(context, "datetime", Clock)
    assert context.today() == date(2026, 11, 21) and context.today_text(date(2026, 11, 21)) == "2026-11-21 (토)"


def test_json_safe_replaces_lone_surrogates_everywhere():
    value = {"a\ud800": ["x\udfff", {"k": "ok"}], "n": 1, "f": None}
    assert json_safe(value) == {"a?": ["x?", {"k": "ok"}], "n": 1, "f": None}
    json.dumps(json_safe(value), ensure_ascii=False).encode("utf-8")


def test_default_llm_uses_the_session(session):
    assert isinstance(loop.default_llm(session), LlmClient)


# ══ Fix round 1 ════════════════════════════════════════════════════


def _lock_state(path: str) -> str:
    """다른 연결이 바로 쓰기를 잡을 수 있으면 "free"."""
    con = sqlite3.connect(path, timeout=0)
    try:
        con.execute("BEGIN IMMEDIATE")
        con.rollback()
        return "free"
    except sqlite3.OperationalError:
        return "locked"
    finally:
        con.close()


def _gen_client(monkeypatch, gen: FakeLiner) -> None:
    monkeypatch.setattr(generate_tools, "client_for", lambda ctx: LlmClient(ctx.session, transport=gen.transport))


GEN_ARGS = {"domain": "construction", "level": "L3", "request": "5층 사무동", "facts": [START_FACT]}


# ── I1: 도구 안에서 부른 LLM 도 턴 사용량에 ──


async def test_usage_counts_llm_calls_made_inside_tools(run, session, chat_id, monkeypatch):
    asked_must(session, chat_id)
    gen = FakeLiner()
    script(gen, WBS_OK, SCHED_OK)
    _gen_client(monkeypatch, gen)
    ev = await run(ScriptedLlm([calls("generate.run", GEN_ARGS), reply("끝")]), "일정 만들어 줘")
    usage = next(e for e in ev if e.type == "usage").data
    # 루프 2번 + 도구 안(WBS·초안) 2번. 가짜 답마다 12/5 토큰, 0.04
    assert usage == {"input_tokens": 48, "output_tokens": 20, "cost": pytest.approx(0.16), "calls": 4}
    row = session.query(WorkflowRun).one()
    assert row.tokens == 68 and row.cost == pytest.approx(0.16)


async def test_usage_leaves_out_earlier_turns_and_other_chats(run, session, admin_user):
    other = chats.create_chat(session, user_id=admin_user.id).id
    session.add(LlmCall(chat_session_id=other, purpose="normal", model="m", requested_model="m",
                        input_tokens=999, output_tokens=0, latency_ms=1, ok=True))
    session.commit()
    await run(ScriptedLlm([reply("하나")]), "a")
    ev = await run(ScriptedLlm([reply("둘", prompt_tokens=1, completion_tokens=2, cost=0.5)]), "b")
    assert next(e for e in ev if e.type == "usage").data == {
        "input_tokens": 1, "output_tokens": 2, "cost": 0.5, "calls": 1,
    }


async def test_failed_llm_call_counts_as_a_call(run):
    ev = await run(ScriptedLlm([calls("schedule.read", {}), FAIL("timeout")]), "x")
    assert next(e for e in ev if e.type == "usage").data == {
        "input_tokens": 12, "output_tokens": 5, "cost": 0.04, "calls": 2,
    }


# ── I2: 카드·질문지·승인 사건은 event 메시지로 저장 ──


async def test_tool_events_are_saved_as_event_messages_outside_the_model_history(run, session, chat_id):
    def emitter(args: Empty, ctx) -> Empty:
        ctx.emit(AgentEvent("card", {"kind": "progress-card", "n": 1}))
        ctx.emit(AgentEvent("questionnaire", {"id": 5}))
        ctx.emit(AgentEvent("open_window", {"program": "x", "params": {}}))  # 저장하지 않는다
        ctx.emit(AgentEvent("approval", {"id": 9}))
        return Empty()

    with registered("emitter", emitter):
        llm = ScriptedLlm([calls("emitter", {}), reply("끝"), reply("다음")])
        await run(llm, "x")
        await run(llm, "y")
    rows = stored(session, chat_id)
    assert [r for r, _ in rows] == [
        "user", "assistant", "event", "event", "event", "tool", "assistant", "user", "assistant",
    ]
    assert [c for r, c in rows if r == "event"] == [
        {"type": "card", "data": {"kind": "progress-card", "n": 1}},
        {"type": "questionnaire", "data": {"id": 5}},
        {"type": "approval", "data": {"id": 9}},
    ]
    for body in llm.bodies[1:]:  # 같은 턴의 다음 요청과 다음 턴의 요청 모두(지시문에는 공정률 프로그램 id "progress" 가 있다)
        assert "progress-card" not in json.dumps(body["messages"], ensure_ascii=False)
    assert [m["role"] for m in llm.bodies[2]["messages"][1:]] == ["user", "assistant", "tool", "assistant", "user"]


async def test_event_messages_do_not_use_up_the_history_window(run, session, chat_id):
    for i in range(29):
        chats.add_message(session, chat_id, "user" if i % 2 == 0 else "assistant", {"kind": "text", "text": f"말{i:03d}"})
    for _ in range(10):
        chats.add_message(session, chat_id, "event", {"type": "card", "data": {"kind": "x"}})
    session.commit()
    llm = ScriptedLlm([reply("네")])
    await run(llm, "마지막")
    texts = [m["content"] for m in llm.bodies[0]["messages"][1:]]
    assert len(texts) == 30 and texts[0] == "말000" and texts[-1] == "마지막"


async def test_events_are_written_after_the_tool_not_while_it_waits_on_the_llm(run, session):
    path = session.get_bind().url.database
    seen: list[str] = []
    inner = ScriptedLlm([reply("안쪽")], on_request=lambda _b: seen.append(_lock_state(path)))

    async def talker(args: Empty, ctx) -> Empty:
        ctx.emit(AgentEvent("card", {"kind": "progress"}))
        await asyncio.sleep(0.05)  # 루프가 사건을 받아 갈 틈(이때 쓰면 아래 LLM 호출 동안 잠금이 남는다)
        client = LlmClient(ctx.session, transport=inner.transport)
        await client.chat("light", [{"role": "user", "content": "x"}], chat_session_id=ctx.chat_session_id)
        return Empty()

    with registered("talker", talker):
        await run(ScriptedLlm([calls("talker", {}), reply("끝")]), "x")
    assert seen == ["free"]
    assert session.query(ChatMessage).filter(ChatMessage.role == "event").count() == 1


def test_history_skips_event_rows_between_a_call_and_its_result(session, admin_user, chat_id):
    add = lambda role, content: chats.add_message(session, chat_id, role, content)
    add("user", {"kind": "text", "text": "읽어 줘"})
    add("assistant", {"kind": "tool_calls", "text": "", "tool_calls": [{"id": "c1", "name": "schedule.read", "arguments": "{}"}]})
    add("event", {"type": "card", "data": {"kind": "x"}})
    add("tool", {"kind": "tool_result", "tool_call_id": "c1", "name": "schedule.read", "ok": True, "content": "{}"})
    session.commit()
    messages = build_context(session, admin_user, chat_id, NO_UI)[1:]
    assert [m["role"] for m in messages] == ["user", "assistant", "tool"]
    assert messages[2]["content"] == "{}"  # 진짜 결과가 짝으로 남았다(채운 결과가 아님)


# ── I3: generate.run 안에서도 멈춤 ──


async def test_stop_during_generate_run_stops_before_its_next_llm_call(run, session, chat_id, monkeypatch):
    asked_must(session, chat_id)
    gen = ScriptedLlm()
    gen.on_request = lambda _b: turns.request_stop(chat_id) if len(gen.bodies) == 1 else None  # 둘째(초안) 요청 중
    script(gen, WBS_OK, SCHED_LATE_BY_3, SCHED_OK)
    _gen_client(monkeypatch, gen)
    llm = ScriptedLlm([calls("generate.run", {**GEN_ARGS, "conditions": [FINISH_BY.to_dict()]}), reply("끝")])
    claim = turns.claim(chat_id)
    try:
        ev = await run(llm, "일정 만들어 줘")
    finally:
        turns.release(chat_id, claim)
    assert len(gen.requests) == 2 and len(llm.requests) == 1  # 고침 요청도, 루프의 다음 요청도 없다
    assert ev[-2].data["code"] == "stopped" and ev[-1].type == "done"
    session.expire_all()
    step, row = session.query(WorkflowStep).one(), session.query(WorkflowRun).one()
    assert (step.status, row.status) == ("stopped", "stopped")
    out = json.loads(step.output_json)
    assert out["ok"] is False and isinstance(out["draft_id"], int)  # 1회차 초안(가장 나은 안)은 저장했다
    assert out["reason"] == "중단해서 지금까지 가장 나은 초안(1회차, 위반 1)을 저장했습니다."
    assert session.query(ScheduleDraft).count() == 1


async def test_generation_stopped_before_its_first_call_saves_nothing(session, admin_user):
    add_connection(session)
    gen = FakeLiner()
    ctx = ToolContext(session=session, user=admin_user, schedule_id=None, emit=lambda e: None,
                      stop_requested=lambda: True)
    r = await generate(ctx, LlmClient(session, transport=gen.transport), domain="construction", level="L3",
                       request="5층 사무동", facts=[START_FACT])
    assert (r.ok, r.draft_id, r.schedule, r.reason) == (False, None, None, "중단했습니다.")
    assert gen.requests == [] and session.query(ScheduleDraft).count() == 0


def test_tool_context_never_stops_by_default(session):
    assert ToolContext(session=session, user=None, schedule_id=None, emit=lambda e: None).stop_requested() is False


# ── I5: 턴을 시작하다 실패해도 error·done 으로 끝남 ──


async def test_unreadable_schedule_summary_does_not_break_the_turn(run, monkeypatch, sid, spy_llm):
    def boom(*args, **kwargs):
        raise RuntimeError("x")

    monkeypatch.setattr(context, "view_data", boom)
    ev = await run(spy_llm, "x", ui=UiContext("schedule", sid, None))
    assert types(ev) == ["text", "usage", "done"]
    assert f"- 대상 일정: #{sid} 일정을 읽을 수 없습니다." in spy_llm.last_messages_text


async def test_failure_while_starting_the_turn_ends_with_error_and_done(run, monkeypatch):
    def boom(*args, **kwargs):
        raise RuntimeError("x")

    monkeypatch.setattr(loop, "build_context", boom)
    llm = ScriptedLlm([reply("안 불림")])
    ev = await run(llm, "x")
    assert types(ev) == ["error", "done"] and ev[0].data["code"] == "internal_error" and llm.requests == []


# ── I6: 날짜 도우미(코드가 계산) ──


@pytest.mark.parametrize(
    "text, expected",
    [
        ("11월 30일 준공", [("11월 30일", date(2026, 11, 30))]),
        ("1월 10일 착공", [("1월 10일", date(2027, 1, 10))]),
        ("11월 20일", [("11월 20일", date(2026, 11, 20))]),  # 오늘은 아직 지나지 않았다
        ("2028년 3월 2일", [("2028년 3월 2일", date(2028, 3, 2))]),
        ("내년 11월 30일", [("내년 11월 30일", date(2027, 11, 30))]),
        ("올해 12월 1일", [("올해 12월 1일", date(2026, 12, 1))]),
        ("2월 29일", [("2월 29일", date(2028, 2, 29))]),  # 다음 윤년
        ("2월 30일", [("2월 30일", None)]),  # 없는 날
        ("12 월 1 일, 12월 1일", [("12 월 1 일", date(2026, 12, 1)), ("12월 1일", date(2026, 12, 1))]),
        ("내년 3월, 다음 달 초", []),  # 일이 없는 날짜는 계산하지 않는다
    ],
)
def test_month_days_resolve_to_the_nearest_future_date(text, expected):
    assert context.month_days(text, date(2026, 11, 20)) == expected


def test_date_helper_lines_in_the_context(session, admin_user, chat_id, monkeypatch):
    monkeypatch.setattr(context, "today", lambda: date(2026, 11, 20))
    chats.add_message(session, chat_id, "user", {"kind": "text", "text": "11월 30일 준공, 1월 10일 착공, 2월 30일"})
    session.commit()
    text = build_context(session, admin_user, chat_id, NO_UI)[0]["content"]
    assert "- '11월 30일' → 2026-11-30 (월)" in text and "- '1월 10일' → 2027-01-10 (일)" in text
    assert "- '2월 30일' → 없는 날짜입니다" in text


def test_date_helper_reads_the_request_and_the_answers_on_resume(session, admin_user, chat_id, monkeypatch):
    monkeypatch.setattr(context, "today", lambda: date(2026, 11, 20))
    chats.add_message(session, chat_id, "user", {"kind": "text", "text": "11월 30일 준공"})
    chats.add_message(session, chat_id, "assistant", {"kind": "text", "text": "질문지에 답해 주세요."})
    chats.add_message(session, chat_id, "user", {
        "kind": "questionnaire_submitted", "questionnaire_id": 1,
        "answers": [{"question_id": "s", "question": "착공일은?", "value": "12월 1일", "label": "12월 1일"}],
        "assumed": [],
    })
    session.commit()
    text = build_context(session, admin_user, chat_id, NO_UI)[0]["content"]
    assert "- '11월 30일' → 2026-11-30 (월)" in text and "- '12월 1일' → 2026-12-01 (화)" in text


# ── m1: 기다리는 동안 ping ──


async def test_pings_while_waiting_for_the_llm_and_a_tool(run, monkeypatch):
    monkeypatch.setattr(loop, "PING_INTERVAL_S", 0.05)

    async def slow(args: Empty, ctx) -> Empty:
        await asyncio.sleep(0.3)
        return Empty()

    with registered("slow", slow):
        llm = ScriptedLlm([calls("slow", {}), reply("끝")])
        llm.delay_s = 0.3
        ev = await run(llm, "x")
    names = types(ev)
    assert "ping" in names[: names.index("tool_start")]  # LLM 을 기다리는 동안
    assert "ping" in names[names.index("tool_start"): names.index("tool_end")]  # 도구를 기다리는 동안
    assert [n for n in names if n != "ping"] == [
        "workflow", "tool_start", "tool_end", "workflow", "text", "workflow", "usage", "done",
    ]


def test_ping_is_an_sse_comment():
    assert to_sse(AgentEvent("ping", {})) == ": ping\n\n"


# ── m3: 글을 저장한 뒤에 text 사건 ──


async def test_assistant_text_is_saved_before_its_text_event(session, admin_user, chat_id):
    add_connection(session)
    llm = ScriptedLlm([calls("schedule.read", {}, text="읽겠습니다."), reply("끝입니다.")])
    agen = run_turn(session, admin_user, chat_id, "x", NO_UI, llm=LlmClient(session, transport=llm.transport))
    seen = []
    async for ev in agen:
        if ev.type == "text":
            last = [c for r, c in stored(session, chat_id) if r == "assistant"][-1]
            seen.append(last["text"])
    assert seen == ["읽겠습니다.", "끝입니다."]


# ── m9: JSON 이 아닌 값도 글로 ──


def test_to_sse_turns_non_json_values_into_text():
    assert to_sse(AgentEvent("card", {"d": date(2027, 3, 1)})) == 'event: card\ndata: {"d": "2027-03-01"}\n\n'


# ── 답 잘림(finish_reason "length") ──


@pytest.mark.parametrize(
    ("text", "finish", "shown"),
    [
        ("긴 설명의 앞부분", "length", "긴 설명의 앞부분 (답이 길어 잘렸습니다)"),
        ("", "length", "(답이 길어 잘렸습니다)"),  # 글 없이 잘려도 알린다
        ("다 쓴 답", "stop", "다 쓴 답"),
    ],
)
async def test_text_answer_cut_by_length_says_so(run, session, chat_id, text, finish, shown):
    ev = await run(ScriptedLlm([reply(text, finish_reason=finish)]), "길게 설명해 줘")
    assert [e.data["text"] for e in ev if e.type == "text"] == [shown]
    assert stored(session, chat_id)[-1] == ("assistant", {"kind": "text", "text": shown})  # 저장한 글도 같다
    assert session.query(LlmCall).one().finish_reason == finish


async def test_waiting_workflow_resumes_across_questionnaire_turns(run, session, chat_id):
    ask_args = {
        "purpose": "generate",
        "title": "R&D 주제 확인",
        "questions": [
            {
                "id": "q_topic",
                "group": "주제",
                "question": "어떤 연구개발 과제인가요?",
                "assumption": "차세대 배터리 소재 개발",
            }
        ],
    }
    ev1 = await run(ScriptedLlm([calls("ask.questionnaire", ask_args), reply("주제를 알려 주세요.")]), "R&D 일정 만들어 줘")
    wf_ev1 = [e.data for e in ev1 if e.type == "workflow"][-1]
    wf = session.query(WorkflowRun).one()
    assert wf.status == "waiting" and wf.ended_at is None
    assert wf_ev1["run_id"] == wf.id and wf_ev1["status"] == "waiting"
    assert [(s["n"], s["tool"], s["status"]) for s in wf_ev1["steps"]] == [(1, "ask.questionnaire", "done")]
    tokens_after_turn1 = wf.tokens

    ev2 = await run(
        ScriptedLlm([calls("ask.questionnaire", {**ask_args, "domain": "rnd", "round": 2}), reply("세부 일정을 확인해 주세요.")]),
        "차세대 전고체 배터리 개발입니다",
    )
    wf_ev2 = [e.data for e in ev2 if e.type == "workflow"][-1]
    session.expire_all()
    runs = session.scalars(select(WorkflowRun).where(WorkflowRun.chat_session_id == chat_id)).all()
    assert len(runs) == 1 and runs[0].id == wf.id
    assert runs[0].status == "waiting" and runs[0].ended_at is None
    assert runs[0].tokens >= tokens_after_turn1
    assert wf_ev2["status"] == "waiting" and [s["n"] for s in wf_ev2["steps"]] == [1, 2]

    ev3 = await run(ScriptedLlm([calls("schedule.read", {}), reply("생성을 완료했습니다.")]), "진행해 주세요")
    wf_ev3 = [e.data for e in ev3 if e.type == "workflow"][-1]
    session.expire_all()
    wf_final = session.get(WorkflowRun, wf.id)
    assert wf_final.status == "done" and wf_final.ended_at is not None
    assert wf_ev3["run_id"] == wf.id and wf_ev3["status"] == "done"
    assert [(s["n"], s["tool"]) for s in wf_ev3["steps"]] == [
        (1, "ask.questionnaire"),
        (2, "ask.questionnaire"),
        (3, "schedule.read"),
    ]


# ══ 11-23 시나리오 재검증: 공정표 가져오기 단추(I1)·카드 중복(I2) ═══════════════

# 빈 칸 없는 가상 공정표 — 열 대응(columns)을 넘기면 가져오기에 LLM 이 들지 않는다.
IMPORT_CSV = (
    "ID,작업,기간,선행,시작,종료\n"
    "S,착공,0,,2027-03-02,\n"
    "A,가설 울타리,5,S,2027-03-02,2027-03-06\n"
    "B,터파기,4,A,,\n"
    "F,준공,0,B,,\n"
)
IMPORT_COLUMNS = {
    "id_col": "ID", "name_col": "작업", "wbs_col": None, "duration_col": "기간", "pred_col": "선행",
    "start_col": "시작", "finish_col": "종료", "resource_col": None, "start_constraint": False,
    "finish_constraint": False,
}


def _put_csv(session, text: str) -> int:
    """표 파일 한 줄과 원본을 바로 넣는다(파일 작업 없이)."""
    data = text.encode()
    sha = hashlib.sha256(data).hexdigest()
    raw_path(sha).parent.mkdir(parents=True, exist_ok=True)
    raw_path(sha).write_bytes(data)
    admin = session.scalars(select(User).where(User.login_id == "admin")).one()
    row = FileRow(sha256=sha, name="가상_공정표.csv", ext="csv", kind="table", size=len(data), status="extracted",
                  uploaded_by=admin.id)
    session.add(row)
    session.commit()
    return row.id


def _button_text(fid: int) -> str:
    """대화 카드 [일정 초안으로 가져오기]가 보내는 글(frontend ScheduleFileCard.tsx)."""
    return f"네, 확인했으니 이 파일(#{fid})을 일정 초안으로 가져와 줘."


def _tool_ends(ev: list[AgentEvent]) -> list[tuple[str, bool]]:
    return [(e.data["tool"], e.data["ok"]) for e in ev if e.type == "tool_end"]


async def test_import_button_imports_even_when_the_model_drops_confirmed(run, session, chat_id, monkeypatch):
    """I1: 단추가 보낸 글이면 모델이 confirmed 를 빼도 루프가 가져오기로 부른다 — 초안은 하나이고 승인 건은 없다(결과 카드에서
    멈춘다). 확인 카드가 없는 대화면 채울 분야·정밀도가 없어 도구가 되묻는다(실패) — 그래도 확인으로 바뀌지 않는다.
    (읽기 없이 열 대응으로 가져오는 것은 예전 카드의 단추 턴뿐이라, 가져오는 쪽은 예전 카드가 있는 대화로 본다.)"""
    gen = FakeLiner()
    gen.push(import_files.no_proposals())
    _gen_client(monkeypatch, gen)
    fid = _put_csv(session, IMPORT_CSV)
    llm = ScriptedLlm([calls("schedule.import", {"file_id": fid, "sheet": None}), reply("분야를 알려 주세요.")])
    ev = await run(llm, _button_text(fid))  # 카드가 없는 대화: confirmed 만 채워진다
    assert _tool_ends(ev) == [("schedule.import", False)]
    assert "분야(domain)" in next(e.data["error"] for e in ev if e.type == "tool_end")
    _old_card(session, chat_id, fid)
    llm = ScriptedLlm([calls("schedule.import", {"file_id": fid, "sheet": None}),  # confirmed 를 뺐다(run 24 의 인자)
                       reply("초안을 만들었습니다.")])
    ev = await run(llm, _button_text(fid))
    assert _tool_ends(ev) == [("schedule.import", True)]
    assert len(session.scalars(select(ScheduleDraft)).all()) == 1 and len(gen.requests) == 1  # 가져온 뒤 제안 한 번뿐
    cards = [e.data["kind"] for e in ev if e.type == "card"]
    assert "schedule_file" not in cards and cards.count("generation_result") == 1
    assert [e.type for e in ev].count("approval") == 0 and _approvals(session) == []
    steps = session.scalars(select(WorkflowStep).order_by(WorkflowStep.n)).all()
    assert all(json.loads(s.input_json)["confirmed"] is True for s in steps)  # 기록에도 실제로 부른 인자


async def test_import_button_runs_the_import_only_once_per_turn(run, session, chat_id, monkeypatch):
    """I1: 한 턴에 같은 파일을 다시 가져오려 하면 실행하지 않고 실패 결과(초안이 하나 더 생기지 않는다)."""
    _gen_client(monkeypatch, FakeLiner())
    fid = _put_csv(session, IMPORT_CSV)
    _old_card(session, chat_id, fid)
    importing = {"file_id": fid, "domain": "construction", "level": "L2", "columns": IMPORT_COLUMNS}
    llm = ScriptedLlm([
        calls("schedule.import", importing),
        calls("schedule.import", importing, call_id="call_2"),
        calls("schedule.import", {**importing, "confirmed": True, "level": "L3"}, call_id="call_3"),
        reply("초안을 만들었습니다."),
    ])
    ev = await run(llm, _button_text(fid))
    assert _tool_ends(ev) == [("schedule.import", True), ("schedule.import", False), ("schedule.import", False)]
    assert len(session.scalars(select(ScheduleDraft)).all()) == 1
    assert [e.data["kind"] for e in ev if e.type == "card"].count("generation_result") == 1
    last_tool = json.loads(llm.last_body["messages"][-1]["content"])
    assert "이미 가져왔습니다" in last_tool["reflection"] and "인자를 고치" not in last_tool["reflection"]


@pytest.mark.parametrize(("output", "says", "never"), [
    ({"step": "drafted", "draft": {"draft_id": 7}}, "이미 가져왔습니다", None),
    ({"step": "asked", "draft": None, "questionnaire": {"id": 3}}, "질문지", "가져왔습니다"),
    ({"step": "drafted", "draft": {"draft_id": None}}, "초안을 만들지 못했습니다", "가져왔습니다"),
])
def test_repeat_import_refusal_says_what_really_happened(session, admin_user, chat_id, output, says, never):
    """I1(리뷰): 「이미 가져왔습니다」는 초안을 정말 만들었을 때만. 질문지만 열었거나 초안이 없으면 그대로 말한다."""
    turn = loop._Turn(session, admin_user, chat_id, NO_UI, None)
    args = {"file_id": 5, "confirmed": True, "domain": "construction", "level": "L2"}
    call = loop._Call("c1", "schedule.import", args, json.dumps(args))
    turn.note_import(call, registry.ToolResult(ok=True, output=output, error=None, ms=1))
    why = turn._import_again(call)
    assert why is not None and says in why
    if never:
        assert never not in why


# 까닭: 고침 D′ — 확인 단계가 주 근무일 질문 카드를 더 낸다. 이 시험은 카드 수를 세므로 분야 기본값으로 답한 것으로 둔다
async def test_repeated_check_in_a_turn_shows_one_card_and_never_imports(run, session, monkeypatch):
    """I2: 단추 글이 아닌 턴에서 확인을 되풀이하면 두 번째부터는 실행하지 않는다 — 카드 하나, 판단 LLM 두 번(첫 확인)뿐,
    가져오지 않는다(confirmed 를 채우지 않는다). 되돌려 주는 글은 「다시 부르지 말라」이고 「인자를 고치라」가 아니다."""
    import_files.answer_domain_week(monkeypatch)
    gen = FakeLiner()
    gen.push(chat_body(json.dumps({"is_schedule": True, "reason": "공정표"})),
             chat_body(json.dumps({**IMPORT_COLUMNS, "blanks": "estimate", "questions": [], "reason": "빈 칸 없음"})))
    _gen_client(monkeypatch, gen)
    fid = _put_csv(session, IMPORT_CSV)
    llm = ScriptedLlm([
        calls("schedule.import", {"file_id": fid}),
        calls("schedule.import", {"file_id": fid}, call_id="call_2"),
        reply("액티비티 4개인 공정표입니다. [일정 초안으로 가져오기]를 누르거나 가져오라고 하시면 가져옵니다."),
    ])
    ev = await run(llm, "첨부한 공정표를 새 일정 초안으로 가져와 줘")
    assert _tool_ends(ev) == [("schedule.import", True), ("schedule.import", False)]
    assert [e.data["kind"] for e in ev if e.type == "card"] == ["schedule_file"]
    assert len(gen.requests) == 2 and session.scalars(select(ScheduleDraft)).all() == []
    last_tool = json.loads(llm.last_body["messages"][-1]["content"])
    assert "이미 확인" in last_tool["reflection"] and "인자를 고치" not in last_tool["reflection"]


async def test_import_button_fills_what_the_check_step_found(run, session, monkeypatch):
    """I1(재확인): 단추 턴에 모델이 confirmed=true 만 넣고 분야·정밀도·열 대응을 빼도, 이 대화의 확인 카드 값
    (확인한 읽기 reading_id·열 대응·시트·카드에 보인 기본 분야·정밀도)으로 채워 한 번에 가져온다 — 실패 호출이 없다."""
    gen = FakeLiner()
    gen.push(chat_body(json.dumps({"is_schedule": True, "reason": "공정표"})),
             chat_body(json.dumps({**IMPORT_COLUMNS, "blanks": "estimate", "questions": [], "reason": "빈 칸 없음"})))
    _gen_client(monkeypatch, gen)
    fid = _put_csv(session, IMPORT_CSV)
    await run(ScriptedLlm([calls("schedule.import", {"file_id": fid}), reply("공정표입니다.")]), "첨부한 공정표를 확인해 줘.")
    llm = ScriptedLlm([
        calls("schedule.import", {"file_id": fid, "sheet": None, "confirmed": True}),  # run 43 의 인자
        reply("초안을 만들었습니다."),
    ])
    ev = await run(llm, _button_text(fid))
    assert _tool_ends(ev) == [("schedule.import", True)]
    assert len(session.scalars(select(ScheduleDraft)).all()) == 1
    assert len(gen.requests) == 3  # 판단은 확인 때 두 번뿐 — 더한 호출은 가져온 뒤 제안 한 번
    assert [e.type for e in ev].count("approval") == 0
    step = session.scalars(select(WorkflowStep).order_by(WorkflowStep.id.desc())).first()
    args = json.loads(step.input_json)  # 기록에도 실제로 부른 인자
    rid = session.scalars(select(ImportReading)).one().id
    assert (args["confirmed"], args["domain"], args["level"], args["reading_id"]) == (True, "general", "L1", rid)
    assert "columns" not in args  # 열 대응은 확인한 읽기에 있다 — 카드의 columns 를 인자로 넘기지 않는다


async def test_button_turn_fills_the_reading_id_from_the_card(run, session, monkeypatch):
    """Review Focus 5: 단추 턴에 모델이 reading_id 를 빼도 이 대화의 확인 카드에 실린 읽기로 가져온다 — 실제로 부른 인자에
    카드의 값이 들어가고, 그 읽기는 쓴 것으로 남는다(가져올 때 판단 LLM 이 늘지 않는다)."""
    gen = FakeLiner()
    gen.push(chat_body(json.dumps({"is_schedule": True, "reason": "공정표"})),
             chat_body(json.dumps({**IMPORT_COLUMNS, "blanks": "estimate", "questions": [], "reason": "빈 칸 없음"})))
    _gen_client(monkeypatch, gen)
    fid = _put_csv(session, IMPORT_CSV)
    ev = await run(ScriptedLlm([calls("schedule.import", {"file_id": fid}), reply("공정표입니다.")]), "첨부한 공정표를 확인해 줘.")
    card = next(e.data for e in ev if e.type == "card" and e.data["kind"] == "schedule_file")
    rid = session.scalars(select(ImportReading)).one().id
    assert card["reading_id"] == rid
    llm = ScriptedLlm([calls("schedule.import", {"file_id": fid, "confirmed": True}), reply("초안을 만들었습니다.")])
    ev = await run(llm, _button_text(fid))
    assert _tool_ends(ev) == [("schedule.import", True)] and len(gen.requests) == 3  # 확인 2 + 제안 1
    step = session.scalars(select(WorkflowStep).order_by(WorkflowStep.id.desc())).first()
    assert json.loads(step.input_json)["reading_id"] == rid
    session.expire_all()
    assert session.get(ImportReading, rid).used_at is not None


async def test_button_of_an_already_used_reading_shows_a_new_check_card(run, session, monkeypatch):
    """이미 가져온(쓰인) 읽기의 카드 단추를 또 누르면 막다른 길이 아니다: 도구가 가져오지 않고 다시 읽어 새 확인 카드를 띄운다.
    같은 턴에 모델이 또 불러도 그 새 카드로 가져오지 않는다(사용자가 확인한 뒤에) — 초안은 처음 것 하나, 실패한 호출의
    모델용 글(「confirmed=false 로…」)은 어디에도 없다."""
    judged = (chat_body(json.dumps({"is_schedule": True, "reason": "공정표"})),
              chat_body(json.dumps({**IMPORT_COLUMNS, "blanks": "estimate", "questions": [], "reason": "빈 칸 없음"})))
    gen = FakeLiner()
    gen.push(*judged, import_files.no_proposals(), *judged)
    _gen_client(monkeypatch, gen)
    fid = _put_csv(session, IMPORT_CSV)
    await run(ScriptedLlm([calls("schedule.import", {"file_id": fid}), reply("공정표입니다.")]), "첨부한 공정표를 확인해 줘.")
    await run(ScriptedLlm([calls("schedule.import", {"file_id": fid}), reply("초안을 만들었습니다.")]), _button_text(fid))
    used = session.scalars(select(ImportReading)).one().id
    llm = ScriptedLlm([calls("schedule.import", {"file_id": fid}),
                       calls("schedule.import", {"file_id": fid}, call_id="call_2"),
                       reply("앞서 확인한 내용을 쓸 수 없어 다시 읽었습니다. 카드를 확인해 주세요.")])
    ev = await run(llm, _button_text(fid))
    assert _tool_ends(ev) == [("schedule.import", True), ("schedule.import", False)]
    [card] = [e.data for e in ev if e.type == "card" and e.data["kind"] == "schedule_file"]
    assert card["reading_id"] != used and card["notes"][0].startswith("앞서 확인한 읽기를 쓸 수 없어 다시 읽었습니다")
    assert [e.data["kind"] for e in ev if e.type == "card"].count("generation_result") == 0
    assert len(session.scalars(select(ScheduleDraft)).all()) == 1 and len(gen.requests) == 5  # 확인 2 + 제안 1 + 다시 확인 2
    refused = next(e.data["error"] for e in ev if e.type == "tool_end" and not e.data["ok"])
    assert refused == loop.CHECK_AGAIN.format(fid)
    assert [e.data for e in ev if e.type == "workflow"][-1]["status"] == "done"
    assert not any("confirmed=false" in json.dumps(e.data, ensure_ascii=False) for e in ev)


JUDGED = (json.dumps({"is_schedule": True, "reason": "공정표"}),
          json.dumps({**IMPORT_COLUMNS, "blanks": "estimate", "questions": [], "reason": "빈 칸 없음"}))


@pytest.mark.parametrize("second", ["new_id", "no_id", "columns"])
async def test_import_in_the_turn_of_its_check_is_refused(run, session, monkeypatch, second):
    """사용자가 본 적 없는 카드로는 가져오지 않는다: 이 턴에 확인한 파일의 confirmed=true 는(새 reading_id 를 넣든, 빼든,
    columns 를 넘기든) 실행하지 않는다 — 초안 없음, 판단 LLM 은 확인의 두 번뿐."""
    gen = FakeLiner()
    gen.push(*(chat_body(x) for x in JUDGED))
    _gen_client(monkeypatch, gen)
    fid = _put_csv(session, IMPORT_CSV)
    importing = {"file_id": fid, "confirmed": True, "domain": "construction", "level": "L2"}
    importing |= {"new_id": {"reading_id": 1}, "no_id": {}, "columns": {"columns": IMPORT_COLUMNS}}[second]
    llm = ScriptedLlm([calls("schedule.import", {"file_id": fid}),
                       calls("schedule.import", importing, call_id="call_2"),
                       reply("공정표입니다. 카드를 확인하고 가져오라고 해 주세요.")])
    ev = await run(llm, "첨부한 공정표를 새 일정 초안으로 가져와 줘")
    assert _tool_ends(ev) == [("schedule.import", True), ("schedule.import", False)]
    assert next(e.data["error"] for e in ev if e.type == "tool_end" and not e.data["ok"]) == loop.CHECK_AGAIN.format(fid)
    assert session.scalars(select(ScheduleDraft)).all() == [] and len(gen.requests) == 2
    assert session.scalars(select(ImportReading)).one().used_at is None


# 까닭: 고침 D′ — 확인 단계가 주 근무일 질문 카드를 더 낸다. 이 시험은 카드 수를 세므로 분야 기본값으로 답한 것으로 둔다
async def test_a_recheck_is_not_followed_by_an_import_in_the_same_turn(run, session, monkeypatch):
    """단추 턴이 아닌 턴: 낡은 읽기로 가져오라고 해 도구가 다시 확인했으면(그림 — 판독 한 번), 같은 인자로 또 불러도 그 턴에는
    가져오지 않고 다시 읽지도 않는다."""
    import_files.answer_domain_week(monkeypatch)
    read = chat_body(json.dumps({"is_schedule": True, "reason": "공정표", "notes": [], "rows": import_files.PHOTO_ROWS}))
    gen = FakeLiner()
    gen.push(read, read)
    _gen_client(monkeypatch, gen)
    fid = import_files.put_fixture(session, "photo_schedule.png")
    await run(ScriptedLlm([calls("schedule.import", {"file_id": fid}), reply("공정표 사진입니다.")]), "이 사진을 확인해 줘.")
    old = session.scalars(select(ImportReading)).one()
    old.used_at = datetime.now(UTC)  # 그 읽기는 이미 쓰였다
    session.commit()
    stale = {"file_id": fid, "confirmed": True, "domain": "construction", "level": "L2", "reading_id": old.id}
    llm = ScriptedLlm([calls("schedule.import", stale), calls("schedule.import", stale, call_id="call_2"),
                       calls("schedule.import", {k: v for k, v in stale.items() if k != "reading_id"}, call_id="call_3"),
                       reply("다시 읽었습니다. 카드를 확인해 주세요.")])
    ev = await run(llm, "그 사진을 일정으로 가져와 줘")
    assert _tool_ends(ev) == [("schedule.import", True), ("schedule.import", False), ("schedule.import", False)]
    assert [e.data["kind"] for e in ev if e.type == "card"] == ["schedule_file"]
    assert session.scalars(select(ScheduleDraft)).all() == [] and len(gen.requests) == 2  # 판독은 턴마다 한 번
    assert "confirmed=true" in import_tool.NEXT_AFTER_CHECK and "다음 턴" in import_tool.NEXT_AFTER_CHECK


async def test_second_picture_in_one_turn_is_refused(run, session, monkeypatch):
    """사진은 한 번에 한 장: 한 턴에 그림 한 장의 확인이 끝났으면 다른 그림의 schedule.import 는 실행하지 않는다."""
    gen = FakeLiner()
    gen.push(chat_body(json.dumps({"is_schedule": True, "reason": "공정표", "notes": [], "rows": import_files.PHOTO_ROWS})))
    _gen_client(monkeypatch, gen)
    first = import_files.put_fixture(session, "photo_schedule.png")
    data = (import_files.FIXTURES / "photo_schedule.png").read_bytes() + b"\0"
    second = import_files.put_data(session, data, "둘째_장.png")
    table = _put_csv(session, IMPORT_CSV)
    gen.push(chat_body(json.dumps({"is_schedule": False, "reason": "자재 표"})))
    llm = ScriptedLlm([
        calls("schedule.import", {"file_id": first}),
        calls("schedule.import", {"file_id": second}, call_id="call_2"),
        calls("schedule.import", {"file_id": table}, call_id="call_3"),  # 표 파일은 막지 않는다
        reply("첫 장만 확인했습니다. 나머지는 한 장씩 올려 주세요."),
    ])
    ev = await run(llm, "공정표 사진 두 장을 가져와 줘")
    assert _tool_ends(ev) == [("schedule.import", True), ("schedule.import", False), ("schedule.import", True)]
    refused = [e.data["error"] for e in ev if e.type == "tool_end" and not e.data["ok"]]
    assert refused == [loop.ONE_PICTURE.format(first)] and "한 장씩 따로" in refused[0]
    assert len(gen.requests) == 2 and len(session.scalars(select(ImportReading)).all()) == 1


async def test_save_button_turn_submits_an_imported_draft(run, session, chat_id, monkeypatch):
    """재확인 2(#49)를 새 흐름으로: 가져오기는 초안을 만들고 결과 카드에서 멈춘다 — 승인 건이 없고 실행은 「완료」다(생성 흐름과
    같다). 저장 단추 글로 온 다음 턴의 out.submit_change 가 승인 건을 만들고 그 실행은 승인 대기(waiting)다."""
    _gen_client(monkeypatch, FakeLiner())
    fid = _put_csv(session, IMPORT_CSV)
    _old_card(session, chat_id, fid)
    importing = {"file_id": fid, "confirmed": True, "domain": "construction", "level": "L2", "columns": IMPORT_COLUMNS}
    ev = await run(ScriptedLlm([calls("schedule.import", importing), reply("초안을 만들었습니다.")]), _button_text(fid))
    assert [e.type for e in ev].count("approval") == 0 and _approvals(session) == []
    assert session.scalars(select(WorkflowRun)).one().status == "done"
    assert [e.data for e in ev if e.type == "workflow"][-1]["status"] == "done"
    assert _result_card(ev)["reviewable"] is True
    did = session.scalars(select(ScheduleDraft)).one().id
    llm = ScriptedLlm([calls("out.submit_change", {"draft_id": did, "title": "가상 공정표"}), reply("승인함에서 승인을 기다립니다.")])
    ev = await run(llm, _save_text(did))
    assert _tool_ends(ev) == [("out.submit_change", True)] and [a.draft_id for a in _approvals(session)] == [did]
    assert [e.data for e in ev if e.type == "workflow"][-1]["status"] == "waiting"


async def test_an_import_that_opens_a_questionnaire_leaves_the_run_waiting_for_an_answer(run, session, monkeypatch):
    """재확인 3(#51): 가져오기가 빈 칸을 묻는 질문을 열고 멈추면 실행은 「완료」가 아니라 답변 대기(waiting, wait_reason answer)."""
    question = {"id": "dur", "group": "기간", "question": "터파기 기간은?", "why": "기간 칸이 비었습니다.",
                "options": [{"value": "4", "label": "4일", "hint": None, "recommended": True}],
                "allow_free": True, "assumption": "4일로 봅니다."}
    gen = FakeLiner()  # 빈 칸을 물을지는 확인 때 판단을 받아 읽기에 둔다 — 그래서 확인 턴과 가져오기(단추) 턴 둘로 간다
    gen.push(chat_body(json.dumps({"is_schedule": True, "reason": "공정표"})),
             chat_body(json.dumps({**IMPORT_COLUMNS, "blanks": "ask", "questions": [question], "reason": "빈 칸"})))
    _gen_client(monkeypatch, gen)
    fid = _put_csv(session, IMPORT_CSV.replace("B,터파기,4,A", "B,터파기,,A"))
    await run(ScriptedLlm([calls("schedule.import", {"file_id": fid}), reply("공정표입니다.")]), "첨부한 공정표를 확인해 줘.")
    importing = {"file_id": fid, "confirmed": True, "domain": "construction", "level": "L2"}
    ev = await run(ScriptedLlm([calls("schedule.import", importing), reply("질문에 답해 주세요.")]), _button_text(fid))
    assert any(e.type == "card" and e.data.get("kind") == "mini_questions" for e in ev)
    assert session.scalars(select(WorkflowRun).order_by(WorkflowRun.id.desc())).first().status == "waiting"
    assert len(gen.requests) == 2  # 가져올 때 다시 판단하지 않는다
    last = [e.data for e in ev if e.type == "workflow"][-1]
    assert (last["status"], last["wait_reason"]) == ("waiting", "answer")


async def test_an_import_makes_no_schedule_even_when_approvals_are_automatic(run, session, chat_id, monkeypatch):
    """리뷰를 새 흐름으로: 승인이 자동(바로 반영)이어도 가져오기는 일정을 만들지 않는다 — 이 턴의 뒤 도구는 일정을 보지 못하고,
    저장 단추 턴의 out.submit_change 가 일정을 만들면 그 턴의 뒤 도구가 그 일정을 본다."""
    from app.store.settings import set_approval_mode

    set_approval_mode(session, "auto")
    _gen_client(monkeypatch, FakeLiner())
    fid = _put_csv(session, IMPORT_CSV)
    _old_card(session, chat_id, fid)
    seen: list[int | None] = []

    def spy(args: Empty, ctx) -> Empty:
        seen.append(ctx.schedule_id)
        return Empty()

    importing = {"file_id": fid, "confirmed": True, "domain": "construction", "level": "L2", "columns": IMPORT_COLUMNS}
    with registered("spy_sid", spy):
        ev = await run(ScriptedLlm([calls("schedule.import", importing), calls("spy_sid", {}, call_id="c2"), reply("끝")]),
                       _button_text(fid))
        output = json.loads(session.scalars(select(WorkflowStep).where(WorkflowStep.tool == "schedule.import")).one()
                            .output_json)
        assert "approval" not in output and seen == [None] and _approvals(session) == []
        assert [e.data for e in ev if e.type == "workflow"][-1]["status"] == "done"
        did = output["draft"]["draft_id"]
        save = [calls("out.submit_change", {"draft_id": did, "title": "가상 공정표"}), calls("spy_sid", {}, call_id="c2"),
                reply("저장했습니다.")]
        await run(ScriptedLlm(save), _save_text(did))
    [approval] = _approvals(session)
    assert approval.status == "auto" and seen == [None, approval.schedule_id] and approval.schedule_id is not None


async def test_import_button_keeps_what_the_model_did_give(run, session, monkeypatch):
    """I1(재확인): 모델이 넣은 값은 그대로 두고 빠진 칸만 채운다."""
    gen = FakeLiner()
    gen.push(chat_body(json.dumps({"is_schedule": True, "reason": "공정표"})),
             chat_body(json.dumps({**IMPORT_COLUMNS, "blanks": "estimate", "questions": [], "reason": "빈 칸 없음"})))
    _gen_client(monkeypatch, gen)
    fid = _put_csv(session, IMPORT_CSV)
    await run(ScriptedLlm([calls("schedule.import", {"file_id": fid}), reply("공정표입니다.")]), "첨부한 공정표를 확인해 줘.")
    llm = ScriptedLlm([calls("schedule.import", {"file_id": fid, "domain": "construction"}), reply("끝")])
    ev = await run(llm, _button_text(fid))
    assert _tool_ends(ev) == [("schedule.import", True)]
    step = session.scalars(select(WorkflowStep).order_by(WorkflowStep.id.desc())).first()
    args = json.loads(step.input_json)
    assert (args["domain"], args["level"]) == ("construction", "L1") and "columns" not in args


# ── Task 8(7 검토에서 넘어온 것): 열 대응(columns)은 예전 카드의 단추 턴에만 · 「가져오기 호출인가」는 도구와 같게 ──


def _old_card(session, chat_id: int, fid: int) -> None:
    """확인한 읽기(reading_id)가 없던 때의 확인 카드 — 열 대응(columns)만 실려 있다."""
    data = {"kind": "schedule_file", "file_id": fid, "sheet": None, "rows": 4, "columns": IMPORT_COLUMNS,
            "domain": "construction", "level": "L2"}
    chats.add_message(session, chat_id, "event", {"type": "card", "data": data})
    session.commit()


async def test_columns_from_the_model_are_dropped_outside_an_old_card_button_turn(run, session, monkeypatch):
    """단추 턴이 아니면 모델이 넘긴 columns 는 쓰지 않는다 — 읽기 없이 가져오지 않고 확인 단계로 가 카드를 띄운다."""
    gen = FakeLiner()
    gen.push(*(chat_body(x) for x in JUDGED))
    _gen_client(monkeypatch, gen)
    fid = _put_csv(session, IMPORT_CSV)
    importing = {"file_id": fid, "confirmed": True, "domain": "construction", "level": "L2", "columns": IMPORT_COLUMNS}
    ev = await run(ScriptedLlm([calls("schedule.import", importing), reply("카드를 확인해 주세요.")]), "이 공정표를 가져와 줘")
    assert _tool_ends(ev) == [("schedule.import", True)]
    # 까닭: 고침 D′ — 확인 단계는 파일 카드 뒤에 주 근무일 질문 카드를 낸다
    assert [e.data["kind"] for e in ev if e.type == "card"] == ["schedule_file", "mini_questions"]
    assert session.scalars(select(ScheduleDraft)).all() == [] and len(gen.requests) == 2
    step = session.scalars(select(WorkflowStep).order_by(WorkflowStep.id.desc())).first()
    assert "columns" not in json.loads(step.input_json)  # 기록에도 실제로 부른 인자


async def test_columns_from_the_model_are_dropped_on_a_button_turn_of_a_card_with_a_reading(run, session, monkeypatch):
    gen = FakeLiner()
    gen.push(*(chat_body(x) for x in JUDGED), import_files.no_proposals())
    _gen_client(monkeypatch, gen)
    fid = _put_csv(session, IMPORT_CSV)
    await run(ScriptedLlm([calls("schedule.import", {"file_id": fid}), reply("공정표입니다.")]), "첨부한 공정표를 확인해 줘.")
    wrong = {**IMPORT_COLUMNS, "name_col": "종료"}
    llm = ScriptedLlm([calls("schedule.import", {"file_id": fid, "columns": wrong}), reply("초안을 만들었습니다.")])
    ev = await run(llm, _button_text(fid))
    assert _tool_ends(ev) == [("schedule.import", True)]
    step = session.scalars(select(WorkflowStep).order_by(WorkflowStep.id.desc())).first()
    args = json.loads(step.input_json)
    assert "columns" not in args and args["reading_id"] == session.scalars(select(ImportReading)).one().id
    draft = session.scalars(select(ScheduleDraft)).one()
    assert [a["name"] for a in draft.schedule_json["activities"]][:2] == ["착공", "가설 울타리"]


async def test_old_card_button_turn_imports_with_the_cards_columns(run, session, chat_id, monkeypatch):
    """예전 카드(columns 는 있고 reading_id 는 없다)의 단추 턴만 열 대응으로 가져온다 — 모델이 다른 columns 를 넣어도 카드의 것."""
    gen = FakeLiner()
    gen.push(import_files.no_proposals())
    _gen_client(monkeypatch, gen)
    fid = _put_csv(session, IMPORT_CSV)
    _old_card(session, chat_id, fid)
    wrong = {**IMPORT_COLUMNS, "name_col": "종료"}
    llm = ScriptedLlm([calls("schedule.import", {"file_id": fid, "columns": wrong}), reply("초안을 만들었습니다.")])
    ev = await run(llm, _button_text(fid))
    assert _tool_ends(ev) == [("schedule.import", True)] and len(gen.requests) == 1  # 제안 한 번뿐 — 판단 LLM 없음
    step = session.scalars(select(WorkflowStep).order_by(WorkflowStep.id.desc())).first()
    assert json.loads(step.input_json)["columns"] == IMPORT_COLUMNS
    assert len(session.scalars(select(ScheduleDraft)).all()) == 1


def test_import_tool_does_not_invite_the_model_to_fill_columns():
    text = import_tool.ImportIn.model_json_schema()["properties"]["columns"]["description"]
    assert "넣지 않는다" in text and "다시 판단하지 않는다" not in text


@pytest.mark.parametrize(("more", "refused"), [
    ({"confirmed": True}, True),
    ({"confirmed": "true"}, True),  # pydantic 이 참으로 읽는 꼴
    ({"confirmed": 1}, True),
    ({"confirmed": "yes", "sheet": "다른 시트"}, True),  # 시트를 바꿔도
    ({"answers": [{"question": "기간은?", "answer": "4일"}], "sheet": "다른 시트"}, True),  # confirmed 를 빼고 답을 지어내도
    ({"confirmed": False, "assumed": [{"question": "기간은?", "assumption": "4일"}], "sheet": "다른 시트"}, True),
    ({"confirmed": "아마도", "sheet": "다른 시트"}, False),  # 참으로 읽히지 않는 값 — 가져오기가 아니다(도구가 인자 오류로 거절)
    ({"sheet": "다른 시트"}, False),  # 다른 시트의 확인은 막지 않는다
])
def test_import_in_the_turn_of_its_check_is_judged_like_the_tool_does(session, admin_user, chat_id, more, refused):
    """이 턴에 확인한 파일의 「가져오기」 호출은 실행하지 않는다 — 가져오기인지는 도구와 같게 본다(confirmed 가 pydantic 이
    참으로 읽는 값이거나 answers·assumed 가 있음)."""
    turn = loop._Turn(session, admin_user, chat_id, NO_UI, None)
    check = {"file_id": 5}
    turn.note_import(loop._Call("c1", "schedule.import", check, json.dumps(check)),
                     registry.ToolResult(ok=True, output={"step": "checked"}, error=None, ms=1))
    args = {"file_id": 5, "domain": "construction", "level": "L2", **more}
    why = turn._import_again(loop._Call("c2", "schedule.import", args, json.dumps(args)))
    assert (why == loop.CHECK_AGAIN.format(5)) is refused and (why is None) is not refused


VARIANT_IDS = (7, 7.0, "7", " 7 ", "7.0", "+7", "07")  # 도구(pydantic)가 모두 파일 7 로 읽는 표기


@pytest.mark.parametrize("file_id", VARIANT_IDS)
@pytest.mark.parametrize(("seen", "refusal"), [
    ({"step": "checked"}, loop.CHECK_AGAIN),  # 이 턴에 확인한 파일은 이 턴에 가져오지 않는다
    ({"step": "drafted", "draft": {"draft_id": 3}}, loop.IMPORT_AGAIN),  # 한 턴에 한 번만 가져온다
])
def test_import_gates_read_the_file_id_like_the_tool_does(session, admin_user, chat_id, file_id, seen, refusal):
    """같은 턴 문은 file_id 를 도구와 같게(정수로) 읽는다 — 표기만 바꾼 호출(7.0·"07"·" 7 ")이 문을 지나가지 않는다."""
    assert import_tool.ImportIn(file_id=file_id, confirmed=True).file_id == 7
    turn = loop._Turn(session, admin_user, chat_id, NO_UI, None)
    first = {"file_id": 7, "confirmed": seen["step"] != "checked", "domain": "construction", "level": "L2"}
    turn.note_import(loop._Call("c1", "schedule.import", first, json.dumps(first)),
                     registry.ToolResult(ok=True, output=seen, error=None, ms=1))
    args = {"file_id": file_id, "confirmed": True, "domain": "construction", "level": "L2"}
    assert turn._import_again(loop._Call("c2", "schedule.import", args, json.dumps(args))) == refusal.format("7")


@pytest.mark.parametrize("file_id", VARIANT_IDS)
def test_a_check_noted_under_any_spelling_blocks_the_plain_import(session, admin_user, chat_id, file_id):
    turn = loop._Turn(session, admin_user, chat_id, NO_UI, None)
    check = {"file_id": file_id}
    turn.note_import(loop._Call("c1", "schedule.import", check, json.dumps(check)),
                     registry.ToolResult(ok=True, output={"step": "checked"}, error=None, ms=1))
    assert ("checked", "7", None) in turn.import_seen
    args = {"file_id": 7, "confirmed": True, "domain": "construction", "level": "L2"}
    assert turn._import_again(loop._Call("c2", "schedule.import", args, json.dumps(args))) == loop.CHECK_AGAIN.format("7")


@pytest.mark.parametrize("file_id", VARIANT_IDS)
def test_button_turn_knows_its_file_under_any_spelling(session, admin_user, chat_id, file_id):
    turn = loop._Turn(session, admin_user, chat_id, NO_UI, None)
    turn.import_file = "7"
    assert turn._button_import("schedule.import", {"file_id": file_id}) is True
    assert turn._button_import("schedule.import", {"file_id": 8}) is False
    assert turn._button_import("schedule.import", {"file_id": "일곱"}) is False


def test_repeat_after_the_start_month_question_says_how_to_answer_it(session, admin_user, chat_id):
    """시작 연·월을 물은 턴에 또 부르면: 빈 칸 질문지의 글(answers·assumed)이 아니라 시작 연·월 답을 넣는 법을 말한다."""
    turn = loop._Turn(session, admin_user, chat_id, NO_UI, None)
    args = {"file_id": 5}
    asked = {"step": "asked", "draft": None, "questionnaire": {"id": 3}, "next": import_tool.NEXT_AFTER_ANCHOR}
    call = loop._Call("c1", "schedule.import", args, json.dumps(args))
    turn.note_import(call, registry.ToolResult(ok=True, output=asked, error=None, ms=1))
    why = turn._import_again(call)
    assert why == loop.ASKED_START_AGAIN.format("5")
    assert "timeline_start" in why and "confirmed=false" in why and "answers" not in why


# ── 같은 호출이 같은 까닭으로 되풀이해 실패하면 세 번째는 실행하지 않는다(I1 재확인) ──


@pytest.fixture
def failing_tool():
    """도구 'stubborn' {n}: 부를 때마다 센다. n 이 0 이면 늘 같은 까닭으로 실패, -1 이면 역할 거절(현장 관리자), 아니면 성공."""
    seen: list[int] = []

    def stubborn(args: SpyIn, ctx) -> Empty:
        seen.append(args.n)
        if args.n == 0:
            raise ToolError("n 이 0 이면 안 됩니다.")
        if args.n == -1:
            raise ToolError(FIELD_READ_ONLY_MESSAGE)
        return Empty()

    with registered("stubborn", stubborn):
        yield seen


async def test_third_identical_failing_call_is_not_run(run, session, failing_tool):
    llm = ScriptedLlm([
        calls("stubborn", {"n": 0}),
        calls("stubborn", {"n": 0}, call_id="call_2"),
        calls("stubborn", {"n": 0}, call_id="call_3"),
        reply("멈춥니다."),
    ])
    ev = await run(llm, "해 줘")
    assert failing_tool == [0, 0]  # 세 번째는 실행하지 않았다
    assert _tool_ends(ev) == [("stubborn", False)] * 3
    third = json.loads(llm.bodies[3]["messages"][-1]["content"])
    assert "n 이 0 이면 안 됩니다." in third["error"] and "인자를 바꿔" in third["error"]
    assert third["reflection"] == third["error"]
    assert ev[-1].type == "done" and not any(e.type == "error" for e in ev)


async def test_a_refused_call_asked_again_ends_the_turn_without_asking_the_model_again(run, session, failing_tool):
    """I1(재확인 리뷰): 같은 실패 호출을 14번 되풀이하는 모델 — 실패 둘·거절 하나 뒤, 거절한 호출이 또 오면 모델을 더 부르지
    않고 턴을 끝낸다(LLM 4번). 끝 까닭은 단계 한도가 아니라 되풀이 실패(repeated_failure), 사용자에게는 코드가 쓴 글."""
    llm = ScriptedLlm([calls("stubborn", {"n": 0}, call_id=f"c{i}") for i in range(14)] + [reply("안 불림")])
    ev = await run(llm, "해 줘")
    assert len(llm.requests) == 4
    assert failing_tool == [0, 0]
    assert _tool_ends(ev) == [("stubborn", False)] * 3
    err = next(e.data for e in ev if e.type == "error")
    assert (err["code"], err["tool"]) == ("repeated_failure", "stubborn")
    assert err["message"] == "「stubborn」 — 같은 요청이 같은 까닭으로 거듭 실패해 멈췄습니다. 까닭: n 이 0 이면 안 됩니다."
    assert ev[-1].type == "done" and not any(e.type == "text" for e in ev)
    run_row = session.scalars(select(WorkflowRun)).one()
    assert run_row.status == "failed"
    end = session.scalars(select(TraceEvent).where(TraceEvent.kind == "end")).one()
    assert (end.label, end.error) == ("failed", err["message"])


async def test_repeated_role_refusals_say_the_account_cannot_do_it(run, session, failing_tool):
    """I1(재확인 리뷰): 두 번의 실패가 역할 거절이면 「인자를 바꾸라」고 하지 않고 이 계정으로는 할 수 없다고 한다."""
    llm = ScriptedLlm([calls("stubborn", {"n": -1}, call_id=f"c{i}") for i in range(5)] + [reply("안 불림")])
    ev = await run(llm, "새 프로젝트 하나 만들어 줘")
    assert len(llm.requests) == 4 and failing_tool == [-1, -1]
    third = json.loads(llm.bodies[3]["messages"][-1]["content"])
    assert "인자를 바꿔" not in third["error"] and "이 계정으로는 할 수 없" in third["error"]
    err = next(e.data for e in ev if e.type == "error")
    assert err["code"] == "repeated_failure" and "인자" not in err["message"]
    assert err["message"] == f"「stubborn」 — 이 계정으로는 할 수 없는 요청이라 거듭 거절되어 멈췄습니다. 까닭: {FIELD_READ_ONLY_MESSAGE}"


async def test_a_successful_write_lets_the_failed_call_run_again(run, session):
    """I1(리뷰): X 실패 · X 실패 · Y(쓰기, 원인을 고침) 성공 · X — 세 번째 X 는 실행해 성공한다(되풀이 실패로 끊지 않는다).
    예: 일정이 없어 읽기가 두 번 실패 → 프로젝트를 만든 뒤 다시 읽기."""
    state = {"ready": False, "reads": 0}

    def needs(args: Empty, ctx) -> Empty:
        state["reads"] += 1
        if not state["ready"]:
            raise ToolError("대상 일정이 없습니다.")
        return Empty()

    def fixer(args: Empty, ctx) -> Empty:
        state["ready"] = True
        return Empty()

    with registered("needs", needs), registered("fixer", fixer, mutates=True):
        llm = ScriptedLlm([calls("needs", {}), calls("needs", {}, call_id="c2"), calls("fixer", {}, call_id="c3"),
                           calls("needs", {}, call_id="c4"), reply("읽었습니다.")])
        ev = await run(llm, "읽어 줘")
    assert state["reads"] == 3
    assert _tool_ends(ev) == [("needs", False), ("needs", False), ("fixer", True), ("needs", True)]
    assert not any(e.type == "error" for e in ev)


async def test_a_call_with_changed_arguments_still_runs(run, session, failing_tool):
    llm = ScriptedLlm([
        calls("stubborn", {"n": 0}),
        calls("stubborn", {"n": 0}, call_id="call_2"),
        calls("stubborn", {"n": 1}, call_id="call_3"),
        reply("됐습니다."),
    ])
    ev = await run(llm, "해 줘")
    assert failing_tool == [0, 0, 1]
    assert _tool_ends(ev) == [("stubborn", False), ("stubborn", False), ("stubborn", True)]


async def test_repeated_failures_are_counted_per_turn(run, session, failing_tool):
    await run(ScriptedLlm([calls("stubborn", {"n": 0}), calls("stubborn", {"n": 0}, call_id="c2"), reply("x")]), "1")
    await run(ScriptedLlm([calls("stubborn", {"n": 0}), reply("y")]), "2")
    assert failing_tool == [0, 0, 0]  # 다음 턴의 첫 호출은 실행한다


CARD_TSX = Path(__file__).resolve().parents[3] / "frontend/src/programs/chat/cards/ScheduleFileCard.tsx"


@pytest.mark.skipif(not CARD_TSX.exists(), reason="frontend 폴더가 없는 환경")
def test_the_card_button_sends_the_text_the_loop_recognizes():
    """I1: 카드 단추가 보내는 글(ScheduleFileCard.tsx)과 루프가 알아보는 글(IMPORT_BUTTON)이 같다."""
    sent = re.search(r"send\(`([^`]+)`\)", CARD_TSX.read_text(encoding="utf-8")).group(1)
    assert loop.IMPORT_BUTTON.fullmatch(sent.replace("${fileId}", "7")).group(1) == "7"
    assert loop.IMPORT_BUTTON.fullmatch("이 파일로 일정 초안을 만들어 줘(#7)") is None


# ══ 초안 뒤 멈춤: 저장 단추 글로 온 턴에서만 out.submit_change(draft_id) ═══════════


def _save_text(draft_id: int) -> str:
    """결과 카드의 [이대로 저장 요청]·초안 검토 창의 [저장 요청]이 보내는 글(gates.SAVE_BUTTON)."""
    return f"초안(#{draft_id})을 이대로 저장 요청해 줘."


def _approvals(session) -> list[Approval]:
    session.expire_all()
    return list(session.scalars(select(Approval)))


def _result_card(ev: list[AgentEvent]) -> dict:
    return next(e.data for e in ev if e.type == "card" and e.data["kind"] == "generation_result")


async def test_submit_draft_is_refused_outside_button_turn(run, session, chat_id, monkeypatch):
    """모델이 generate.run 뒤 같은 턴에 submit(draft_id) 를 불러도 실행하지 않는다 — 요청에 「저장까지 해줘」가 있어도.
    승인 건은 생기지 않고 모델에게는 SAVE_NEEDS_BUTTON 이 돌아간다. 초안에서 멈춘 턴은 승인 대기가 아니다."""
    asked_must(session, chat_id)
    gen = FakeLiner()
    script(gen, WBS_OK, SCHED_OK)
    _gen_client(monkeypatch, gen)
    llm = ScriptedLlm([
        calls("generate.run", GEN_ARGS),
        calls("out.submit_change", {"draft_id": 1, "title": "5층 사무동"}, call_id="call_2"),
        reply("초안을 만들었습니다. [초안 검토]에서 확인해 주세요."),
    ])
    ev = await run(llm, "5층 사무동 일정 만들고 저장까지 해줘")
    assert session.scalars(select(ScheduleDraft)).one().id == 1
    assert _tool_ends(ev) == [("generate.run", True), ("out.submit_change", False)]
    assert _approvals(session) == [] and "approval" not in types(ev)
    refused = json.loads(llm.last_body["messages"][-1]["content"])
    assert refused == {"error": gates.SAVE_NEEDS_BUTTON, "reflection": gates.SAVE_NEEDS_BUTTON}
    assert ev[-1].type == "done" and not any(e.type == "error" for e in ev)
    assert session.scalars(select(WorkflowRun)).one().status == "done"


async def test_a_gate_refused_submit_opens_no_window_and_is_refused_not_failed(run, session, chat_id, monkeypatch):
    """문이 거절한 저장 요청은 창을 열지 않고(tool_start 에 program 없음 · refused) 「거절」 단계로 남는다 — 화면 사건(tool_end ·
    workflow 단계 · 저장된 tool 메시지)은 refused 를 싣고, 실행 기록(workflow_steps)은 개발 콘솔이 보는 그대로 failed + 문 글."""
    asked_must(session, chat_id)
    gen = FakeLiner()
    script(gen, WBS_OK, SCHED_OK)
    _gen_client(monkeypatch, gen)
    llm = ScriptedLlm([
        calls("generate.run", GEN_ARGS),
        calls("out.submit_change", {"draft_id": 1, "title": "5층 사무동"}, call_id="call_2"),
        reply("초안을 만들었습니다. [초안 검토]에서 확인해 주세요."),
    ])
    ev = await run(llm, "5층 사무동 일정 만들고 저장까지 해줘")
    starts = {e.data["tool"]: e.data for e in ev if e.type == "tool_start"}
    assert starts["out.submit_change"]["program"] is None and starts["out.submit_change"]["refused"] is True
    assert "refused" not in starts["generate.run"]
    assert "open_window" not in types(ev)
    ends = {e.data["tool"]: e.data for e in ev if e.type == "tool_end"}
    assert (ends["out.submit_change"]["ok"], ends["out.submit_change"]["refused"]) == (False, True)
    assert "refused" not in ends["generate.run"]
    last = [e.data for e in ev if e.type == "workflow"][-1]
    assert last["status"] == "done" and [s["status"] for s in last["steps"]] == ["done", "refused"]
    tool_messages = [c for role, c in stored(session, chat_id) if role == "tool"]
    assert [c.get("refused") for c in tool_messages] == [None, True]
    step = session.scalars(select(WorkflowStep).where(WorkflowStep.tool == "out.submit_change")).one()
    assert step.status == "failed" and json.loads(step.output_json) == {"error": gates.SAVE_NEEDS_BUTTON}


async def test_a_real_tool_failure_is_still_failed_not_refused(run, session, failing_tool):
    """문이 아닌 실패(도구 오류)는 그대로 실패 — refused 를 싣지 않는다."""
    ev = await run(ScriptedLlm([calls("stubborn", {"n": 0}), reply("실패했습니다.")]), "해 줘")
    end = next(e.data for e in ev if e.type == "tool_end")
    assert end["ok"] is False and "refused" not in end
    assert [s["status"] for s in [e.data for e in ev if e.type == "workflow"][-1]["steps"]] == ["failed"]


async def test_a_gate_refused_generate_stays_refused_when_the_waiting_run_goes_on(run, session, monkeypatch):
    """질문을 연 턴에 문이 거절한 generate.run 은 — 그 실행을 다음 턴이 이어 가도(기록에서 단계를 다시 읽어도) — 「거절」."""
    gen = FakeLiner()
    script(gen, WBS_OK, SCHED_OK)
    _gen_client(monkeypatch, gen)
    llm = ScriptedLlm([calls("ask.questionnaire", MUST_ASK), calls("generate.run", GEN_ARGS, call_id="c2"),
                       reply("두 가지만 확인해 주세요.")])
    ev = await run(llm, "5층 사무동 일정 만들어 줘")
    assert next(e.data for e in ev if e.type == "tool_start" and e.data["tool"] == "generate.run")["refused"] is True
    assert [s["status"] for s in [e.data for e in ev if e.type == "workflow"][-1]["steps"]] == ["done", "refused"]
    ev = await run(ScriptedLlm([calls("generate.run", GEN_ARGS), reply("초안을 만들었습니다.")]), "카드 질문에 답합니다.")
    assert [s["status"] for s in [e.data for e in ev if e.type == "workflow"][-1]["steps"]] == ["done", "refused", "done"]


async def test_a_saved_skill_with_submit_in_its_steps_does_not_get_past_the_button(run, session, admin_user, chat_id):
    """저장해 둔 스킬의 도구 순서에 submit 이 들어 있어도 같다 — 단추 글이 아닌 턴이면 실행하지 않는다."""
    did = make_draft(session, chat_session_id=chat_id)
    session.add(SkillRow(name="사무동 일정 저장", description="생성 뒤 저장", triggers_json=["사무동"],
                         steps_json=[{"tool": "generate.run"}, {"tool": "out.submit_change"}], created_by=admin_user.id))
    session.commit()
    llm = ScriptedLlm([calls("out.submit_change", {"draft_id": did, "title": "사무동"}), reply("초안 검토에서 확인해 주세요.")])
    ev = await run(llm, "사무동 일정 저장 다시 해 줘")
    assert "`out.submit_change`" in llm.bodies[0]["messages"][0]["content"]  # 스킬의 도구 순서가 지시문에 붙었다
    assert _tool_ends(ev) == [("out.submit_change", False)] and _approvals(session) == []


async def test_a_refused_draft_submit_asked_again_ends_the_turn_with_words_for_the_user(run, session, chat_id, monkeypatch):
    """초안을 만든 턴에서 거절한 저장 요청을 모델이 또 부르면 — 제목만 바꿔 불러도 — 모델을 더 부르지 않고 턴을 끝낸다(LLM 3번).
    초안을 만들고 문에서 멈춘 턴은 실패가 아니다: 실행은 done 으로 끝나고, 사용자는 도구 이름·「실패」 없이 사람에게 하는 말
    (SAVE_STOPPED)만 본다."""
    asked_must(session, chat_id)
    gen = FakeLiner()
    script(gen, WBS_OK, SCHED_OK)
    _gen_client(monkeypatch, gen)
    submits = [calls("out.submit_change", {"draft_id": 1, "title": f"사무동 {i}"}, call_id=f"c{i}") for i in range(14)]
    llm = ScriptedLlm([calls("generate.run", GEN_ARGS), *submits, reply("안 불림")])
    ev = await run(llm, "5층 사무동 일정 만들고 저장까지 해 줘")
    assert len(llm.requests) == 3 and _tool_ends(ev) == [("generate.run", True), ("out.submit_change", False)]
    assert not any(e.type == "error" for e in ev) and ev[-1].type == "done"
    assert [e.data["text"] for e in ev if e.type == "text"] == [gates.SAVE_STOPPED]
    assert gates.SAVE_STOPPED == "초안은 [초안 검토]에서 확인하거나 [이대로 저장 요청]을 눌러 저장을 요청합니다."
    assert stored(session, chat_id)[-1] == ("assistant", {"kind": "text", "text": gates.SAVE_STOPPED})
    assert _approvals(session) == [] and session.scalars(select(ScheduleDraft)).one().id == 1
    assert session.scalars(select(WorkflowRun)).one().status == "done"
    assert [e.data for e in ev if e.type == "workflow"][-1]["status"] == "done"
    end = session.scalars(select(TraceEvent).where(TraceEvent.kind == "end")).one()
    assert (end.label, end.error) == ("done", None)


async def test_a_refused_draft_submit_does_not_end_the_turn_for_other_calls(run, session, chat_id, sid):
    """문이 거절한 뒤에도 다른 호출(읽기)은 그대로 실행한다 — 턴을 끝내는 것은 같은 턴에 또 온 초안 저장 요청뿐이다."""
    did = make_draft(session, chat_session_id=chat_id)
    llm = ScriptedLlm([
        calls("out.submit_change", {"draft_id": did, "title": "사무동"}),
        calls("schedule.read", {}, call_id="c2"),
        reply("초안 검토에서 확인해 주세요."),
    ])
    ev = await run(llm, "저장까지 해 줘", ui=UiContext("schedule", sid, None))
    assert _tool_ends(ev) == [("out.submit_change", False), ("schedule.read", True)]
    assert [e.data["text"] for e in ev if e.type == "text"] == ["초안 검토에서 확인해 주세요."]


async def test_button_turn_submits_draft(run, session, chat_id, monkeypatch):
    """생성 턴 → 단추 글 턴: 승인 건은 두 번째 턴에서만 생기고, 그 턴은 승인 대기로 끝난다."""
    asked_must(session, chat_id)
    gen = FakeLiner()
    script(gen, WBS_OK, SCHED_OK)
    _gen_client(monkeypatch, gen)
    await run(ScriptedLlm([calls("generate.run", GEN_ARGS), reply("초안을 만들었습니다.")]), "5층 사무동 일정 만들어 줘")
    did = session.scalars(select(ScheduleDraft)).one().id
    assert _approvals(session) == []
    llm = ScriptedLlm([calls("out.submit_change", {"draft_id": did, "title": "5층 사무동"}), reply("승인함에서 승인을 기다립니다.")])
    ev = await run(llm, _save_text(did))
    assert _tool_ends(ev) == [("out.submit_change", True)] and types(ev).count("approval") == 1
    assert [a.draft_id for a in _approvals(session)] == [did]
    assert [e.data for e in ev if e.type == "workflow"][-1]["status"] == "waiting"


async def test_the_approval_request_is_the_users_request_not_the_card_answers_or_the_button(run, session, chat_id, monkeypatch):
    """요청 → 두 질문 카드의 답 글(MiniQuestionsCard) → 생성 → 저장 단추 글: 승인 건의 「요청」은 처음 요청 글이다."""
    gen = FakeLiner()
    script(gen, WBS_OK, SCHED_OK)
    _gen_client(monkeypatch, gen)
    asked = "5층 사무동 신축 일정 만들어 줘. 착공은 2027년 3월"
    await run(ScriptedLlm([calls("ask.questionnaire", MUST_ASK), reply("두 가지만 확인해 주세요.")]), asked)
    answers = "카드 질문에 답합니다.\n- 꼭 들어가야 하는 작업이 있나요?: 문화재 조사\n- 꼭 지켜야 하는 날짜가 있나요?: 답하지 않음 (가정: 없음)"
    await run(ScriptedLlm([calls("generate.run", GEN_ARGS), reply("초안을 만들었습니다.")]), answers)
    did = session.scalars(select(ScheduleDraft)).one().id
    llm = ScriptedLlm([calls("out.submit_change", {"draft_id": did, "title": "5층 사무동"}), reply("승인함에서 승인을 기다립니다.")])
    await run(llm, _save_text(did))
    assert [a.request for a in _approvals(session)] == [asked]


async def test_button_turn_submits_only_the_draft_of_its_button(run, session, chat_id):
    """단추 글의 초안 id 와 다른 초안은 그 턴에서도 저장을 요청하지 않는다."""
    mine, other = make_draft(session, chat_session_id=chat_id), make_draft(session, chat_session_id=chat_id)
    llm = ScriptedLlm([calls("out.submit_change", {"draft_id": other, "title": "다른 초안"}), reply("그 초안은 검토에서 확인해 주세요.")])
    ev = await run(llm, _save_text(mine))
    assert _tool_ends(ev) == [("out.submit_change", False)] and _approvals(session) == []
    assert json.loads(llm.last_body["messages"][-1]["content"])["error"] == gates.SAVE_NEEDS_BUTTON


async def test_generation_card_and_import_card_are_both_reviewable(run, session, chat_id, monkeypatch):
    """generate.run 의 결과 카드에도, 가져오기의 결과 카드에도 reviewable 이 실린다(카드가 [초안 검토]·[이대로 저장 요청]을
    띄운다) — 가져온 초안도 결과 카드에서 멈춘다."""
    asked_must(session, chat_id)
    gen = FakeLiner()
    script(gen, WBS_OK, SCHED_OK)
    _gen_client(monkeypatch, gen)
    ev = await run(ScriptedLlm([calls("generate.run", GEN_ARGS), reply("초안을 만들었습니다.")]), "일정 만들어 줘")
    card = _result_card(ev)
    assert card["reviewable"] is True and isinstance(card["draft_id"], int)
    fid = _put_csv(session, IMPORT_CSV)
    _old_card(session, chat_id, fid)
    importing = {"file_id": fid, "confirmed": True, "domain": "construction", "level": "L2", "columns": IMPORT_COLUMNS}
    ev = await run(ScriptedLlm([calls("schedule.import", importing), reply("초안을 만들었습니다.")]), _button_text(fid))
    card = _result_card(ev)
    assert card["reviewable"] is True and isinstance(card["draft_id"], int)


async def test_an_imported_draft_is_not_submitted_without_the_save_button(run, session, chat_id, monkeypatch):
    """schedule.import 는 초안을 승인함에 내지 않는다. 모델이 가져온 턴에 이어서 out.submit_change 를 불러도 문이 거절한다 —
    가져온 초안도 생성한 초안과 같은 문을 지난다(저장 단추 글로 온 턴에서만)."""
    _gen_client(monkeypatch, FakeLiner())
    fid = _put_csv(session, IMPORT_CSV)
    _old_card(session, chat_id, fid)
    importing = {"file_id": fid, "confirmed": True, "domain": "construction", "level": "L2", "columns": IMPORT_COLUMNS}
    llm = ScriptedLlm([calls("schedule.import", importing),
                       calls("out.submit_change", {"draft_id": 1, "title": "가상 공정표"}, call_id="call_2"),
                       reply("초안을 만들었습니다. [이대로 저장 요청]을 눌러 주세요.")])
    ev = await run(llm, _button_text(fid))
    assert _tool_ends(ev) == [("schedule.import", True), ("out.submit_change", False)] and types(ev).count("approval") == 0
    assert session.scalars(select(ScheduleDraft)).one().id == 1 and _approvals(session) == []
    assert json.loads(llm.last_body["messages"][-1]["content"])["error"] == gates.SAVE_NEEDS_BUTTON
    assert session.scalars(select(WorkflowRun)).one().status == "done"


async def test_the_approval_of_a_button_turn_keeps_the_request_that_asked_for_the_schedule(run, session, chat_id, monkeypatch):
    """요청 글 → 생성 턴 → 단추 글 턴: 승인 건의 「요청」은 단추 글이 아니라 처음 요청 글이다(승인함에서 무엇을 청했는지 보인다)."""
    asked_must(session, chat_id)
    gen = FakeLiner()
    script(gen, WBS_OK, SCHED_OK)
    _gen_client(monkeypatch, gen)
    await run(ScriptedLlm([calls("generate.run", GEN_ARGS), reply("초안을 만들었습니다.")]), "5층 사무동 일정 만들어 줘")
    did = session.scalars(select(ScheduleDraft)).one().id
    llm = ScriptedLlm([calls("out.submit_change", {"draft_id": did, "title": "5층 사무동"}), reply("승인함에서 승인을 기다립니다.")])
    await run(llm, _save_text(did))
    assert [a.request for a in _approvals(session)] == ["5층 사무동 일정 만들어 줘"]


async def test_the_approval_of_a_chat_with_only_the_button_text_has_no_request(run, session, chat_id):
    """단추 글만 있는 대화면 요청 글은 비어 있다(단추 글을 요청으로 남기지 않는다)."""
    did = make_draft(session, chat_session_id=chat_id)
    llm = ScriptedLlm([calls("out.submit_change", {"draft_id": did, "title": "사무동"}), reply("승인함에서 승인을 기다립니다.")])
    await run(llm, _save_text(did))
    assert [a.request for a in _approvals(session)] == [""]


# ══ 두 질문 항상 묻기: 꼭 넣을 작업·꼭 지킬 날짜를 물은 다음 턴부터 generate.run ═══════════

MUST_ASK = {"purpose": "generate", "title": "꼭 지킬 것", "domain": "construction", "level": "L3", "questions": []}


def _refusal(llm: ScriptedLlm) -> dict:
    return json.loads(llm.last_body["messages"][-1]["content"])


async def test_generate_without_questions_is_refused(run, session, monkeypatch):
    """두 질문이 나간 적 없는 대화의 generate.run 은 실행하지 않는다 — 초안 0개, 모델에게는 GENERATE_NEEDS_ASK."""
    gen = FakeLiner()
    script(gen, WBS_OK, SCHED_OK)
    _gen_client(monkeypatch, gen)
    llm = ScriptedLlm([calls("generate.run", GEN_ARGS), reply("먼저 여쭙겠습니다.")])
    ev = await run(llm, "5층 사무동 일정 만들어 줘")
    assert _tool_ends(ev) == [("generate.run", False)] and gen.requests == []
    assert session.query(ScheduleDraft).count() == 0
    assert _refusal(llm) == {"error": GENERATE_NEEDS_ASK, "reflection": GENERATE_NEEDS_ASK}
    assert ev[-1].type == "done" and not any(e.type == "error" for e in ev)


# 까닭: 고침 D′ — 코드가 붙이는 질문에 주 근무일(must_week_days)이 더해졌다
async def test_generate_runs_the_turn_after_the_two_questions_and_asks_again_for_the_next_schedule(run, session, monkeypatch):
    """질문이 없어도 `questions: []` 로 부르면 두 질문만 카드로 뜬다 → 다음 턴의 generate.run 은 실행한다.
    초안이 생긴 뒤 같은 대화에서 또 만들려면 다시 물어야 한다."""
    gen = FakeLiner()
    script(gen, WBS_OK, SCHED_OK)
    _gen_client(monkeypatch, gen)
    ev = await run(ScriptedLlm([calls("ask.questionnaire", MUST_ASK), reply("두 가지만 확인해 주세요.")]), "5층 사무동 일정 만들어 줘")
    card = next(e.data for e in ev if e.type == "card")
    assert [x["id"] for x in card["questions"]] == ["must_activities", "must_dates", "must_week_days"]
    assert [e.data for e in ev if e.type == "workflow"][-1]["status"] == "waiting"
    ev = await run(ScriptedLlm([calls("generate.run", GEN_ARGS), reply("초안을 만들었습니다.")]), "카드 질문에 답합니다.")
    assert _tool_ends(ev) == [("generate.run", True)] and session.query(ScheduleDraft).count() == 1
    llm = ScriptedLlm([calls("generate.run", GEN_ARGS), reply("먼저 여쭙겠습니다.")])
    ev = await run(llm, "10층으로 하나 더 만들어 줘")
    assert _tool_ends(ev) == [("generate.run", False)] and _refusal(llm)["error"] == GENERATE_NEEDS_ASK
    assert session.query(ScheduleDraft).count() == 1


async def test_generate_in_the_turn_that_asked_waits_for_the_answer(run, session, monkeypatch):
    """질문을 연 바로 그 턴의 generate.run 은 실행하지 않는다(답은 다음 턴에 온다) — 턴은 답을 기다리며 끝난다."""
    _gen_client(monkeypatch, FakeLiner())
    llm = ScriptedLlm([calls("ask.questionnaire", MUST_ASK), calls("generate.run", GEN_ARGS, call_id="c2"),
                       reply("두 가지만 확인해 주세요.")])
    ev = await run(llm, "5층 사무동 일정 만들어 줘")
    assert _tool_ends(ev) == [("ask.questionnaire", True), ("generate.run", False)]
    assert _refusal(llm) == {"error": GENERATE_SAME_TURN, "reflection": GENERATE_SAME_TURN}
    assert session.query(ScheduleDraft).count() == 0
    assert session.scalars(select(WorkflowRun)).one().status == "waiting"


def _must_cards(session, chat_id) -> list[dict]:
    """대화에 저장된 두 질문 카드(event 메시지 card:mini_questions)."""
    return [c["data"] for role, c in stored(session, chat_id)
            if role == "event" and c["type"] == "card" and c["data"]["kind"] == "mini_questions"]


async def test_a_refused_generate_asked_again_ends_the_turn_with_words_for_the_user(run, session, chat_id, monkeypatch):
    """거절한 generate.run 을 모델이 묻지도 않고 또 부르면 — 인자를 바꿔 불러도 — 모델을 더 부르지 않고 턴을 끝낸다(LLM 2번).
    묻겠다고만 하고 끝나지 않게 루프가 두 질문을 직접 연다(거절된 호출의 분야·정밀도로 ask.questionnaire 를 부른 것과 같다).
    실패로 끝나지 않고(done), 사용자는 카드와 사람에게 하는 말(GENERATE_STOPPED)만 본다. 답한 다음 턴에는 생성이 돈다."""
    gen = FakeLiner()
    script(gen, WBS_OK, SCHED_OK)
    _gen_client(monkeypatch, gen)
    again = [calls("generate.run", {**GEN_ARGS, "request": f"5층 사무동 {i}"}, call_id=f"c{i}") for i in range(14)]
    llm = ScriptedLlm([*again, reply("안 불림")])
    ev = await run(llm, "5층 사무동 일정 만들어 줘")
    assert len(llm.requests) == 2 and _tool_ends(ev) == [("generate.run", False)]
    assert not any(e.type == "error" for e in ev) and ev[-1].type == "done"
    assert [e.data["text"] for e in ev if e.type == "text"] == [gates.GENERATE_STOPPED]
    # 까닭: 고침 D′ — 코드가 묻는 것에 주 근무일이 더해졌다
    assert gates.GENERATE_STOPPED == "일정을 만들기 전에 꼭 넣을 작업·꼭 지킬 날짜·주 근무일을 먼저 여쭙니다."
    cards = [e.data for e in ev if e.type == "card"]
    assert [(c["kind"], c["title"], [q["id"] for q in c["questions"]]) for c in cards] == [
        ("mini_questions", "일정 만들기 전 확인", ["must_activities", "must_dates", "must_week_days"])]  # 고침 D′: 주 근무일
    assert types(ev).index("card") < types(ev).index("text")  # 카드가 먼저, 말이 끝
    assert _must_cards(session, chat_id) == cards  # 대화에 저장됐다(다시 열어도 보이고, 다음 턴이 물은 것으로 안다)
    assert stored(session, chat_id)[-1] == ("assistant", {"kind": "text", "text": gates.GENERATE_STOPPED})
    assert session.query(ScheduleDraft).count() == 0 and gen.requests == []
    assert session.scalars(select(WorkflowRun)).one().status == "done"
    assert [e.data for e in ev if e.type == "workflow"][-1]["status"] == "done"

    ev = await run(ScriptedLlm([calls("generate.run", GEN_ARGS), reply("초안을 만들었습니다.")]), "카드 질문에 답합니다.")
    assert _tool_ends(ev) == [("generate.run", True)] and session.query(ScheduleDraft).count() == 1


@pytest.mark.parametrize("args", [
    pytest.param({"level": "L3", "request": "5층 사무동"}, id="no_domain"),
    pytest.param({**GEN_ARGS, "domain": "../farm"}, id="bad_domain"),
    pytest.param({**GEN_ARGS, "level": "L9"}, id="bad_level"),
])
async def test_a_refused_generate_asked_again_ends_with_words_only_when_the_questions_cannot_be_opened(
        run, session, chat_id, monkeypatch, args):
    """거절된 generate.run 의 인자로 질문을 열 수 없으면(분야가 없거나 올바르지 않음) 카드 없이 말 한 줄로 끝난다(done)."""
    _gen_client(monkeypatch, FakeLiner())
    llm = ScriptedLlm([calls("generate.run", args), calls("generate.run", args, call_id="c2"), reply("안 불림")])
    ev = await run(llm, "일정 만들어 줘")
    assert len(llm.requests) == 2 and _tool_ends(ev) == [("generate.run", False)]
    assert "card" not in types(ev) and _must_cards(session, chat_id) == []
    assert [e.data["text"] for e in ev if e.type == "text"] == [gates.GENERATE_STOPPED]
    assert not any(e.type == "error" for e in ev)
    assert session.scalars(select(WorkflowRun)).one().status == "done"
    assert session.query(QuestionnaireRecord).count() == 0


async def test_generate_asked_again_after_opening_the_questions_ends_the_turn_waiting(run, session, monkeypatch):
    """generate.run 거절 → 질문 카드 → 또 generate.run: 두 번째 거절에서 턴을 끝낸다. 질문을 열어 둔 턴이라 답을 기다린다."""
    _gen_client(monkeypatch, FakeLiner())
    llm = ScriptedLlm([calls("generate.run", GEN_ARGS), calls("ask.questionnaire", MUST_ASK, call_id="c2"),
                       calls("generate.run", GEN_ARGS, call_id="c3"), reply("안 불림")])
    ev = await run(llm, "5층 사무동 일정 만들어 줘")
    assert len(llm.requests) == 3 and _tool_ends(ev) == [("generate.run", False), ("ask.questionnaire", True)]
    assert [e.data["text"] for e in ev if e.type == "text"] == [gates.GENERATE_STOPPED]
    assert not any(e.type == "error" for e in ev)
    assert [e.data["title"] for e in ev if e.type == "card"] == ["꼭 지킬 것"]  # 모델이 연 카드 하나뿐 — 루프가 또 열지 않는다
    assert session.scalars(select(WorkflowRun)).one().status == "waiting"


async def _rejected_first_save(session, admin_user, chat_id: int) -> int:
    """이 대화의 초안 저장 요청이 「거부하고 다시 짜기」로 거부된 승인 건."""
    did = make_draft(session, chat_session_id=chat_id)
    ctx = ToolContext(session=session, user=admin_user, schedule_id=None, emit=lambda e: None, chat_session_id=chat_id)
    r = await registry.call("out.submit_change", {"draft_id": did, "title": "사무동 신축"}, ctx)
    assert r.ok, r.error
    row = approvals_store.get(session, r.output["approval_id"])
    assert approvals_store.record_decision(session, row, "rejected", by="관리자", note="준공을 당겨서 다시", retry=True)
    session.commit()
    return row.id


async def test_rejected_retry_turn_is_exempt(run, session, admin_user, chat_id, monkeypatch):
    """승인 거부 뒤 다시 짜기 턴(approval_id 로 시작): 두 질문을 다시 묻지 않고 generate.run 을 실행한다.
    그 턴에서도 새 초안의 out.submit_change(draft_id) 는 실행하지 않는다 — 승인 건은 생기지 않는다."""
    aid = await _rejected_first_save(session, admin_user, chat_id)
    gen = FakeLiner()
    script(gen, WBS_OK, SCHED_OK)
    _gen_client(monkeypatch, gen)
    llm = ScriptedLlm([
        calls("generate.run", GEN_ARGS),
        calls("out.submit_change", {"draft_id": 2, "title": "사무동 신축"}, call_id="c2"),
        reply("다시 만들었습니다. [초안 검토]에서 확인해 주세요."),
    ])
    ev = await run(llm, None, approval_id=aid)
    assert stored(session, chat_id)[0][1]["kind"] == "approval_rejected"
    assert _tool_ends(ev) == [("generate.run", True), ("out.submit_change", False)]
    assert _refusal(llm)["error"] == gates.SAVE_NEEDS_BUTTON
    assert [d.id for d in session.scalars(select(ScheduleDraft).order_by(ScheduleDraft.id))] == [1, 2]
    assert [(a.id, a.status) for a in _approvals(session)] == [(aid, "rejected")] and "approval" not in types(ev)


async def test_a_field_account_is_told_it_cannot_generate_not_to_ask_first(session):
    """현장 관리자의 generate.run 은 두 질문 문이 아니라 도구의 역할 거절로 끝난다(F4) — 물어도 만들 수 없는 계정이다."""
    add_connection(session)
    field = User(login_id="field1", name="현장", role="field", password_hash="x")
    session.add(field)
    session.commit()
    field_chat = chats.create_chat(session, user_id=field.id).id
    llm = ScriptedLlm([calls("generate.run", GEN_ARGS), reply("이 계정으로는 새 일정을 만들 수 없습니다.")])
    client = LlmClient(session, transport=llm.transport)
    ev = [e async for e in run_turn(session, field, field_chat, "일정 만들어 줘", NO_UI, llm=client)]
    assert [e.data["error"] for e in ev if e.type == "tool_end"] == [FIELD_READ_ONLY_MESSAGE]
    assert _refusal(llm)["reflection"] == loop.ROLE_REFUSED


def _own(qid: str) -> dict:
    """에이전트가 직접 만든 질문(두 질문의 id 를 흉내 낸 것 포함)."""
    return {"id": qid, "group": "확인", "question": f"{qid} 는 괜찮나요?", "assumption": "괜찮음"}


OWN_MUST = [_own("must_activities"), _own("must_dates")]


@pytest.mark.parametrize("ask", [
    pytest.param({"purpose": "generate", "title": "확인", "questions": OWN_MUST}, id="no_domain"),
    pytest.param({"purpose": "generate", "title": "확인", "questions": [_own("topic"), _own("must_dates")]}, id="no_domain_mixed"),
    pytest.param({"purpose": "clarify", "title": "확인", "domain": "construction", "questions": OWN_MUST}, id="other_purpose"),
    pytest.param({"purpose": "generate", "title": "확인", "domain": "construction", "must": False,
                  "questions": [_own("scope"), *OWN_MUST]}, id="import_flag_card"),
    pytest.param({"purpose": "generate", "title": "확인", "domain": "construction", "must": False,
                  "questions": [_own("a"), _own("b"), _own("c"), *OWN_MUST]}, id="import_flag_sheet"),
])
async def test_the_agents_own_must_questions_do_not_open_the_gate(run, session, chat_id, monkeypatch, ask):
    """에이전트가 must_* id 로 직접 만든 질문은 대화에 나가지 않는다 — 분야 없는 카드·다른 목적의 카드·숨긴 칸 must=false
    어느 길로도 두 질문 문을 지날 수 없다. 다음 턴의 generate.run 은 거절된다."""
    gen = FakeLiner()
    script(gen, WBS_OK, SCHED_OK)
    _gen_client(monkeypatch, gen)
    await run(ScriptedLlm([calls("ask.questionnaire", ask), reply("확인해 주세요.")]), "5층 사무동 일정 만들어 줘")
    out_ids = {q["id"] for card in _must_cards(session, chat_id) for q in card["questions"]}
    out_ids |= {q["id"] for row in session.scalars(select(QuestionnaireRecord)) for q in row.questions_json}
    assert not out_ids & {"must_activities", "must_dates"}
    llm = ScriptedLlm([calls("generate.run", GEN_ARGS), reply("먼저 여쭙겠습니다.")])
    ev = await run(llm, "답했습니다. 만들어 주세요.")
    assert _tool_ends(ev) == [("generate.run", False)] and _refusal(llm)["error"] == GENERATE_NEEDS_ASK
    assert session.query(ScheduleDraft).count() == 0 and gen.requests == []


# ══ 맞춰 달라고 하기: 초안을 바탕으로 다시 만드는 호출(base_draft_id)만 두 질문 없이 ═══════════

FIT_TEXT = "초안(#{})의 지킬 수 없는 날짜와 남은 위반을 맞춰 줘."


async def _unmet_draft(session, admin_user, chat_id, gen: FakeLiner) -> int:
    """이 대화의 초안(두 질문은 나간 적 없다)에 검토 창이 골조 종료를 지킬 수 없는 날(2일 늦음)로 못 박아 둔 것."""
    script(gen, WBS_OK, SCHED_OK)
    ctx = ToolContext(session=session, user=admin_user, schedule_id=None, emit=lambda e: None, chat_session_id=chat_id)
    made = await generate(ctx, LlmClient(session, transport=gen.transport), domain="construction", level="L3",
                          request="5층 사무동", facts=[START_FACT])
    drafts_store.set_edits(session, session.get(ScheduleDraft, made.draft_id),
                           {"removed": [], "start_pins": {}, "finish_pins": {"A1020": "2027-04-02"}})
    return made.draft_id


async def test_fit_request_turn_is_exempt_from_must_questions(run, session, admin_user, chat_id, monkeypatch):
    """검토 창의 [에이전트에게 맞춰 달라고 하기] 글로 온 턴: generate.run(base_draft_id) 는 두 질문 없이 실행되고 새 초안이 생긴다."""
    gen = FakeLiner()
    did = await _unmet_draft(session, admin_user, chat_id, gen)
    _gen_client(monkeypatch, gen)
    script(gen, sched(18))
    llm = ScriptedLlm([calls("generate.run", {**GEN_ARGS, "base_draft_id": did}), reply("새 초안을 만들었습니다.")])
    ev = await run(llm, FIT_TEXT.format(did))
    assert _tool_ends(ev) == [("generate.run", True)] and len(gen.requests) == 3
    new = session.scalars(select(ScheduleDraft).order_by(ScheduleDraft.id.desc())).first()
    assert new.id != did and new.chat_session_id == chat_id and new.report_json["violations"] == []
    card = [e.data for e in ev if e.type == "card" and e.data["kind"] == "generation_result"][-1]
    assert card["draft_id"] == new.id and card["reviewable"] is True


@pytest.mark.parametrize("given", [{}, {"base_draft_id": None}, {"base_draft_id": 999}, {"base_draft_id": "x"}])
async def test_fit_button_turn_fills_the_base_draft_of_its_button(run, session, admin_user, chat_id, monkeypatch, given):
    """I4: 맞춰 달라고 하기 단추 글로 온 턴의 generate.run 은 모델이 base_draft_id 를 빼거나 다른 값을 넣어도 루프가 그 글의
    초안 id 로 채운다 — 두 질문 문이 돌려보내지 않고 그 초안을 바탕으로 고치기만 한다(가져오기 단추가 confirmed 를 채우듯).
    기록(단계 입력·tool_start·대화에 남는 호출)에도 실제로 부른 인자가 남는다."""
    gen = FakeLiner()
    did = await _unmet_draft(session, admin_user, chat_id, gen)
    _gen_client(monkeypatch, gen)
    script(gen, sched(18))
    llm = ScriptedLlm([calls("generate.run", {**GEN_ARGS, **given}), reply("새 초안을 만들었습니다.")])
    ev = await run(llm, FIT_TEXT.format(did))
    assert _tool_ends(ev) == [("generate.run", True)] and len(gen.requests) == 3  # 고침 요청 하나뿐 — 새로 만들지 않았다
    new = session.scalars(select(ScheduleDraft).order_by(ScheduleDraft.id.desc())).first()
    assert new.id != did and new.report_json["violations"] == []
    assert next(c for c in new.conditions_json if c["id"] == "in.milestone_by.A1020")["source"] == "초안 검토"
    step = session.scalars(select(WorkflowStep).order_by(WorkflowStep.id.desc())).first()
    assert json.loads(step.input_json)["base_draft_id"] == did
    assert json.loads(next(e.data["arguments"] for e in ev if e.type == "tool_start"))["base_draft_id"] == did
    recorded = next(c for role, c in stored(session, chat_id) if role == "assistant" and c["kind"] == "tool_calls")
    assert json.loads(recorded["tool_calls"][0]["arguments"])["base_draft_id"] == did
    assert not any(e.type == "questionnaire" or (e.type == "card" and e.data["kind"] == "mini_questions") for e in ev)


async def test_fit_button_turn_leaves_a_right_base_draft_and_other_tools_alone(run, session, admin_user, chat_id, monkeypatch):
    """모델이 그 초안 id 를 바로 넣었으면 인자 글을 고쳐 쓰지 않고, 다른 도구의 인자에는 손대지 않는다."""
    gen = FakeLiner()
    did = await _unmet_draft(session, admin_user, chat_id, gen)
    _gen_client(monkeypatch, gen)
    script(gen, sched(18))
    asked = {"text": "5층 사무동"}
    llm = ScriptedLlm([calls("generate.extract_conditions", asked), calls("generate.run", {**GEN_ARGS, "base_draft_id": did}),
                       reply("새 초안을 만들었습니다.")])
    ev = await run(llm, FIT_TEXT.format(did))
    starts = [json.loads(e.data["arguments"]) for e in ev if e.type == "tool_start"]
    assert starts == [asked, {**GEN_ARGS, "base_draft_id": did}]


async def test_a_plain_turn_does_not_fill_a_base_draft(run, session, admin_user, chat_id, monkeypatch):
    """단추 글이 아닌 턴의 generate.run 은 그대로다 — 바탕 초안 없이 두 질문 문에 걸린다."""
    gen = FakeLiner()
    did = await _unmet_draft(session, admin_user, chat_id, gen)
    _gen_client(monkeypatch, gen)
    llm = ScriptedLlm([calls("generate.run", GEN_ARGS), reply("먼저 여쭙겠습니다.")])
    ev = await run(llm, f"초안(#{did})을 좀 더 맞춰 줄 수 있어?")
    assert _tool_ends(ev) == [("generate.run", False)] and _refusal(llm)["error"] == GENERATE_NEEDS_ASK
    assert len(gen.requests) == 2 and session.query(ScheduleDraft).count() == 1


async def test_the_approval_request_skips_the_fit_button_text_too(run, session, chat_id, monkeypatch):
    """요청 → 생성 → [에이전트에게 맞춰 달라고 하기] → [저장 요청]: 승인 건의 요청 글은 단추 글들이 아니라 처음 요청이다."""
    asked_must(session, chat_id)
    gen = FakeLiner()
    script(gen, WBS_OK, SCHED_OK, sched(18))
    _gen_client(monkeypatch, gen)
    await run(ScriptedLlm([calls("generate.run", GEN_ARGS), reply("초안을 만들었습니다.")]), "5층 사무동 일정 만들어 줘")
    did = session.query(ScheduleDraft).one().id
    drafts_store.set_edits(session, session.get(ScheduleDraft, did),
                           {"removed": [], "start_pins": {}, "finish_pins": {"A1020": "2027-04-02"}})
    fit = ScriptedLlm([calls("generate.run", {**GEN_ARGS, "base_draft_id": did}), reply("새 초안을 만들었습니다.")])
    await run(fit, FIT_TEXT.format(did))
    new = session.scalars(select(ScheduleDraft.id).order_by(ScheduleDraft.id.desc())).first()
    assert new != did
    save = ScriptedLlm([calls("out.submit_change", {"draft_id": new, "title": "사무동"}), reply("승인함에서 승인을 기다립니다.")])
    await run(save, _save_text(new))
    assert [(a.draft_id, a.request) for a in _approvals(session)] == [(new, "5층 사무동 일정 만들어 줘")]
