"""개발 콘솔: 턴 목록, 턴 하나의 에이전트 구조(칸 아홉)와 실행 추적 시간표, LLM 사용량.

구조 칸(차례): request 요청 받기 · context 컨텍스트 조립 · skill 스킬 찾기 · plan 워크플로우 짜기 ·
judge 판단 (모델) · tool 도구 실행 · check 조건 점검 · approval 승인 판단 · respond 응답·기록.
- skill 은 늘 skipped. plan = 첫 llm 사건, judge = 나머지 llm 사건(count).
- 단계(workflow_steps)는 도구 이름으로 check(harness.check·generate.run) · approval(out.submit_change·
  scenario.submit·rules.propose) · tool(그 밖).
- respond 는 end 사건이 있으면 past. 들른 칸은 past, 들르지 않은 칸은 todo.
- 턴이 돌고 있으면 끝나지 않은 사건(ms 없는 llm, running 단계)의 칸이 now, 없으면 judge 가 now.

detail = {in, out, ms, model, settings}:
- request: in = 모델이 읽은 사용자 글.
- context: in = {parts: [{name, chars, tokens, share}], history_count, tool_count}, ms = 조립 시간.
  tokens 는 첫 호출의 입력 토큰을 글자 수에 비례해 나눈 어림(첫 호출 토큰이 없으면 null), share 는 글자 비중 %.
- skill: in = "스킬은 묶음 3에서 — 지금은 늘 없음".
- plan·judge: in/out = (judge 는 마지막) llm 사건의 input_text / output_text(실패면 오류 글), ms = 합, model.
- tool·check·approval: in = [{n, tool, input}], out = [{n, status, output}], ms = 합.
  settings: check "점검 한도 5회", approval "승인 수준: <승인 수준 한국어>".
- respond: out = 마지막 답 글(실패·멈춤이면 그 안내), ms = 턴 전체 시간.
"""

import json
import time
from collections import Counter
from datetime import UTC, datetime, timedelta
from zoneinfo import ZoneInfo

from sqlalchemy import case, func, select
from sqlalchemy.orm import Session

from app.agent import gates, loop, must_ask, turns
from app.agent.context import wire
from app.agent.generation import REPEAT_REASON
from app.agent.loop import MAX_STEPS
from app.config import Settings
from app.core.calendar import KOREA_HOLIDAYS
from app.errors import ApiError
from app.files import vectors
from app.info import generic
from app.llm import assignments, daily_cap
from app.llm.assignments import default_connection
from app.llm.connections import secret_is_sendable
from app.programs.devconsole import outreach_branches, outreach_view, points_view
from app.programs.devconsole.schemas import (
    ActiveTurnOut,
    CallCount,
    DbHealthOut,
    DevUsageOut,
    HealthOut,
    HolidayHealthOut,
    InfoApiHealthOut,
    InfoConnOut,
    LlmCapOut,
    LlmHealthOut,
    NodeDetail,
    NodeOut,
    PresenceHealthOut,
    QdrantHealthOut,
    ReuseCount,
    ReuseHealthOut,
    SearchHealthOut,
    StopTurnOut,
    StructureOut,
    TimelineItem,
    ToolToggleOut,
    TurnDetail,
    TurnOut,
    UsageCountersOut,
    UsageGroup,
    VisionHealthOut,
)
from app.security.crypto import SecretUnreadable, decrypt
from app.store import devices, evidence_reuse
from app.store import settings as settings_store
from app.store import traces as store
from app.store.evidence import INFO_MODE, NOT_SEARCH_MODES, REUSE_MODE, WEATHER_MODE
from app.store.messages import FIELD_READ_ONLY_MESSAGE
from app.store.settings import get_agent_config
from app.store.tables import (
    Approval,
    ChatSession,
    EvidenceItem,
    EvidenceLink,
    EvidenceSearch,
    FileRow,
    InfoConnection,
    LlmAssignment,
    LlmCall,
    LlmConnection,
    ReportRow,
    ScheduleRecord,
    SkillRow,
    TraceEvent,
    User,
    WorkflowRun,
    WorkflowStep,
)
from app.store.timeutil import as_utc
from app.store.traces import UsageTotals
from app.store.workflows import steps_of
from app.tools import registry

NODES = (
    ("request", "요청 받기"), ("context", "컨텍스트 조립"), ("skill", "스킬 찾기"), ("plan", "워크플로우 짜기"),
    ("judge", "판단 (모델)"), ("tool", "도구 실행"), ("check", "조건 점검"), ("approval", "승인 판단"),
    ("respond", "응답·기록"),
)
CHECK_TOOLS = frozenset({"harness.check", "generate.run", "schedule.import"})
APPROVAL_TOOLS = frozenset({"out.submit_change", "scenario.submit", "rules.propose"})
SKILL_NOTE = "일치하는 스킬 없음"
CHECK_SETTING = "점검 한도 5회"
MODE_LABELS = {"all": "모두 승인", "important": "중요한 것만", "auto": "자동"}
REQUEST_LIMIT = 60
NOT_FOUND_MESSAGE = "실행 추적을 찾을 수 없습니다."
_ERROR_LIMIT = 200
SEOUL = ZoneInfo("Asia/Seoul")
# 루프가 같은 가져오기·확인 되풀이를 실행하지 않고 돌려준 글(loop.IMPORT_AGAIN 등)의 앞부분 — 「거절」로 보인다.
IMPORT_REFUSALS = tuple(
    t.split("{}")[0] for t in (loop.IMPORT_AGAIN, loop.ASKED_AGAIN, loop.ASKED_START_AGAIN, loop.NO_DRAFT_AGAIN, loop.CHECK_AGAIN,
                               loop.ONE_PICTURE)
)
# 루프가 두 질문(꼭 넣을 작업·꼭 지킬 날짜) 문에서 generate.run 을 실행하지 않고 돌려준 글 — 「거절」로 보인다.
GENERATE_REFUSALS = (must_ask.GENERATE_NEEDS_ASK, must_ask.GENERATE_SAME_TURN)


def _cell(tool: str) -> str:
    if tool in CHECK_TOOLS:
        return "check"
    return "approval" if tool in APPROVAL_TOOLS else "tool"


def _request(row: store.TurnRow) -> str:
    return wire("user", row.content)["content"] if row.content else ""


def _status(row: store.TurnRow) -> str:
    if row.end_status is not None:
        return row.end_status
    return "running" if row.latest and turns.is_running(row.chat_session_id) else "stopped"


def _turn_out(row: store.TurnRow) -> TurnOut:
    return TurnOut(
        turn_id=row.turn_id, chat_session_id=row.chat_session_id, user_name=row.user_name,
        request=_request(row)[:REQUEST_LIMIT], started_at=row.started_at, status=_status(row),
        llm_calls=row.llm_calls, tool_calls=row.tool_calls, tokens=row.tokens, cost=row.cost, ms=row.ms,
        cost_estimated=row.cost_estimated,
    )


def list_turns(session: Session, limit: int) -> list[TurnOut]:
    return [_turn_out(r) for r in store.turns(session, limit)]


def get_turn(session: Session, turn_id: int) -> TurnDetail:
    row = store.turn(session, turn_id)
    if row is None:
        raise ApiError(404, "not_found", NOT_FOUND_MESSAGE)
    events = store.events(session, turn_id)
    steps = steps_of(session, row.run_id) if row.run_id is not None else []
    inner = store.inner_calls(session, row.chat_session_id, row.started_at, row.ended_at)
    turn = _turn_out(row)
    cfg = get_agent_config(session)
    structure = _structure(
        row, events, steps, running=turn.status == "running", mode=cfg["approval_mode"],
        max_steps=cfg["max_steps"], check_retries=cfg["max_check_retries"], inner=inner,
    )
    timeline = _timeline(events, steps, inner, row.started_at, _request(row))
    outreach_branches.light_calls(session, steps, structure, timeline)  # 위임 통화의 그 뒤(Task 110 — call_placed)
    points = points_view.for_turn(session, row.started_at, row.ended_at)  # 이 턴 동안 바뀐 관리 포인트(계획 5)
    return TurnDetail(turn=turn, structure=structure, timeline=timeline, points=points)


def _counted(session: Session, since: datetime, *where) -> CallCount:
    failed = func.coalesce(func.sum(case((EvidenceSearch.ok.is_(False), 1), else_=0)), 0)
    calls, bad = session.execute(select(func.count(), failed).where(EvidenceSearch.created_at >= since, *where)).one()
    return CallCount(calls=calls, failed=int(bad))


def _counters(session: Session, days: int) -> UsageCountersOut:
    """기간(사용량 표와 같은 서울 날짜 창) 안의 정보 API·날씨·Liner 검색·다시 쓰기 수와 그림 읽기·임베딩 호출 합,
    관리 포인트의 Premium Data·MCP·Search Agent 호출 수."""
    since = store._since(days)
    points = store.point_calls(session, since)
    llm = {"vision": UsageTotals(), "embedding": UsageTotals()}
    for call in session.scalars(select(LlmCall).where(LlmCall.created_at >= since, LlmCall.purpose.in_(llm))):
        llm[call.purpose].add(call)
    return UsageCountersOut(
        info_api=_counted(session, since, EvidenceSearch.mode == INFO_MODE),
        weather=_counted(session, since, EvidenceSearch.mode == WEATHER_MODE),
        searches=_counted(session, since, EvidenceSearch.mode.notin_(NOT_SEARCH_MODES)),
        reuses=ReuseCount(calls=_counted(session, since, EvidenceSearch.mode == REUSE_MODE).calls),
        vision=llm["vision"], embedding=llm["embedding"],
        knowledge=points.knowledge, mcp=points.mcp, search_agent=points.search_agent,
    )


def usage(session: Session, *, days: int, group: UsageGroup) -> DevUsageOut:
    base = store.usage(session, days=days, group=group)
    return DevUsageOut(**base.model_dump(), counters=_counters(session, days),
                       outreach=outreach_view.usage(session, days), llm_cap=LlmCapOut(**daily_cap.status(session)))


def write_llm_cap(session: Session, cap_usd: float | None) -> LlmCapOut:
    """하루 LLM 비용 상한을 저장한다. 환경 변수로 정해져 있으면 409 fixed_by_env(아무것도 적지 않는다)."""
    if daily_cap.env_cap() is not None:
        raise ApiError(409, "fixed_by_env", f"상한이 환경 변수 {daily_cap.ENV} 로 정해져 있어 화면에서 바꿀 수 없습니다.")
    settings_store.set_llm_daily_usd(session, cap_usd)
    return LlmCapOut(**daily_cap.status(session))


# ── 구조 ────────────────────────────────────────────────────────────


def _detail(**fields) -> NodeDetail:
    return NodeDetail.model_validate(fields)


def _sum_ms(items: list) -> int | None:
    values = [i.ms for i in items if i.ms is not None]
    return sum(values) if values else None


def _context_detail(ctx: TraceEvent | None, llms: list[TraceEvent]) -> NodeDetail:
    if ctx is None:
        return _detail()
    try:
        body = json.loads(ctx.input_text)
    except ValueError:
        body = {}
    parts = body.get("parts", [])
    total = sum(p["chars"] for p in parts)
    tokens = llms[0].input_tokens if llms else 0
    body["parts"] = [
        {**p, "tokens": round(tokens * p["chars"] / total) if tokens and total else None,
         "share": round(100 * p["chars"] / total, 1) if total else 0.0}
        for p in parts
    ]
    return _detail(**{"in": body}, ms=ctx.ms)


def _llm_detail(llms: list[TraceEvent]) -> NodeDetail:
    if not llms:
        return _detail()
    last = llms[-1]
    return _detail(**{"in": last.input_text}, out=last.output_text or last.error, ms=_sum_ms(llms), model=last.model)


def _steps_detail(steps: list[WorkflowStep], settings: str | None) -> NodeDetail:
    return _detail(
        **{"in": [{"n": s.n, "tool": s.tool, "input": s.input_json} for s in steps]},
        out=[{"n": s.n, "status": s.status, "output": s.output_json} for s in steps],
        ms=_sum_ms(steps), settings=settings,
    )


def _now(llms: list[TraceEvent], steps: list[WorkflowStep]) -> str:
    """돌고 있는 턴에서 지금 칸."""
    open_llm = next((e for e in llms if e.ms is None), None)
    if open_llm is not None:
        return "plan" if open_llm is llms[0] else "judge"
    open_step = next((s for s in steps if s.status == "running"), None)
    return _cell(open_step.tool) if open_step is not None else "judge"


def _parsed_output(step: WorkflowStep) -> dict:
    try:
        out = json.loads(step.output_json or "")
        return out if isinstance(out, dict) else {}
    except (ValueError, TypeError):
        return {}


def _step_error(step: WorkflowStep) -> str:
    if step.status != "failed":
        return step.status
    try:
        return str(json.loads(step.output_json or "")["error"])[:_ERROR_LIMIT]
    except (ValueError, KeyError, TypeError):
        return step.status


def _button_file(request: str) -> str | None:
    """가져오기 단추 글(loop.IMPORT_BUTTON)로 온 턴이면 그 파일 id."""
    found = loop.IMPORT_BUTTON.fullmatch(request.strip())
    return found.group(1) if found else None


def step_signals(step: WorkflowStep, button_file: str | None) -> list[str]:
    """단계 하나의 기록(입력·출력·오류)이 보여 주는 오늘(11-23) 더한 신호. 기록에 없으면 켜지 않는다."""
    signals: list[str] = []
    out = _parsed_output(step)
    done = step.status == "done"
    if step.tool == "info.call" and done:
        signals.append("info_used")
    if step.tool == "evidence.search" and done:
        signals.append("evidence_reused" if out.get("reused") is True else "evidence_fresh")
    error = _step_error(step) if step.status == "failed" else ""
    refused = step.tool == "schedule.import" and error.startswith(IMPORT_REFUSALS)
    if step.tool == "schedule.import" and button_file is not None and not refused:  # 거절된 되풀이는 가져오지 않았다
        try:
            args = json.loads(step.input_json or "")
        except ValueError:
            args = None
        if isinstance(args, dict) and args.get("confirmed") is True and str(args.get("file_id")) == button_file:
            signals.append("import_confirmed")
    if refused:
        signals.append("import_refused")
    if step.tool == "out.submit_change" and error == gates.SAVE_NEEDS_BUTTON:  # 저장 단추 턴이 아니라 루프가 실행하지 않았다
        signals.append("save_refused")
    if step.tool == "generate.run" and error in GENERATE_REFUSALS:  # 두 질문을 묻기 전(또는 방금 물은 턴)이라 실행하지 않았다
        signals.append("generate_refused")
    draft = out.get("draft")
    reasons = (out.get("reason"), draft.get("reason") if isinstance(draft, dict) else None)
    if step.tool in ("generate.run", "schedule.import") and REPEAT_REASON in reasons:
        signals.append("repair_stopped")
    if error == FIELD_READ_ONLY_MESSAGE:
        signals.append("role_blocked")
    return signals + outreach_branches.step_flags(step.tool, step.status, out)  # 연락 가지(Task 109)


def _branch_signals(llms: list[TraceEvent], steps: list[WorkflowStep], skill_ev: TraceEvent | None = None,
                    *, request: str = "", inner: list[LlmCall] = ()) -> tuple[list[str], dict | None]:
    """실제 실행 기록에서 분기 플래그와 하네스 점검 요약을 뽑는다."""
    lit: list[str] = []
    if skill_ev is not None and skill_ev.output_text:
        lit.append("skill_matched")
    loop_vision = sum(e.label == "vision" for e in llms)
    if loop_vision:
        lit.append("vision_turn")
    if sum(c.purpose == "vision" for c in inner) > loop_vision:  # 루프 자신의 그림 읽기 호출보다 많으면 도구가 부른 것
        lit.append("vision_tool")
    button_file = _button_file(request)
    for s in steps:
        lit += [flag for flag in step_signals(s, button_file) if flag not in lit]
    if any(s.tool.startswith("files.") or s.tool == "schedule.import" for s in steps):
        lit.append("files_used")
    if any(s.tool == "info.weather" for s in steps):
        lit.append("weather_used")
    failed_seen = False
    for s in steps:
        if s.status == "failed":
            failed_seen = True
        elif failed_seen and s.status == "done":
            lit.append("self_corrected")
            break

    check_steps = [s for s in steps if s.tool in CHECK_TOOLS]
    harness_summary: dict | None = None
    if check_steps:
        rounds, passed, violations, uncheckable = 0, 0, 0, 0
        for s in check_steps:
            out = _parsed_output(s)
            r = out.get("rounds")
            rounds += len(r) if isinstance(r, list) else (r if isinstance(r, int) else 1)
            for key, acc in (("passed", "p"), ("violations", "v"), ("uncheckable", "u")):
                val = out.get(key)
                n = len(val) if isinstance(val, list) else (val if isinstance(val, int) else 0)
                if acc == "p":
                    passed += n
                elif acc == "v":
                    violations += n
                else:
                    uncheckable += n
            if isinstance(out.get("uncheckable_count"), int):
                uncheckable += out["uncheckable_count"]
        if rounds > len(check_steps) or violations > 0:
            lit.append("check_repair")
        harness_summary = {
            "tools": [s.tool for s in check_steps],
            "rounds": rounds,
            "passed": passed,
            "violations": violations,
            "uncheckable": uncheckable,
        }

    for s in steps:
        if s.tool not in APPROVAL_TOOLS:
            continue
        out = _parsed_output(s)
        if out.get("applied") is False or (out.get("approval_id") and out.get("applied") is not True):
            if "approval_inbox" not in lit:
                lit.append("approval_inbox")
        elif out.get("applied") is True and "approval_auto" not in lit:
            lit.append("approval_auto")
    return lit, harness_summary


def _structure(row: store.TurnRow, events: list[TraceEvent], steps: list[WorkflowStep], *, running: bool,
               mode: str, max_steps: int = MAX_STEPS, check_retries: int = 5, inner: list[LlmCall] = ()) -> StructureOut:
    llms = [e for e in events if e.kind == "llm"]
    ctx = next((e for e in events if e.kind == "context"), None)
    skill_ev = next((e for e in events if e.kind == "skill"), None)
    end = next((e for e in events if e.kind == "end"), None)
    cells: dict[str, list[WorkflowStep]] = {"tool": [], "check": [], "approval": []}
    for step in steps:
        cells[_cell(step.tool)].append(step)
    settings = {"tool": None, "check": f"점검 한도 {check_retries}회", "approval": f"승인 수준: {MODE_LABELS.get(mode, mode)}"}
    skill_matched = skill_ev is not None and bool(skill_ev.output_text)
    skill_detail = (
        _detail(**{"in": skill_ev.input_text}, out=skill_ev.output_text, ms=skill_ev.ms)
        if skill_matched
        else _detail(**{"in": skill_ev.input_text if skill_ev is not None else SKILL_NOTE})
    )
    found = {
        "request": (1, _detail(**{"in": _request(row)})),
        "context": (int(ctx is not None), _context_detail(ctx, llms)),
        "skill": (int(skill_matched), skill_detail),
        "plan": (len(llms[:1]), _llm_detail(llms[:1])),
        "judge": (len(llms[1:]), _llm_detail(llms[1:])),
        **{k: (len(v), _steps_detail(v, settings[k])) for k, v in cells.items()},
        "respond": (int(end is not None), _detail(out=end.output_text, ms=end.ms) if end else _detail()),
    }
    now = _now(llms, steps) if running else None
    nodes = []
    for key, label in NODES:
        count, detail = found[key]
        if key == "skill":
            state = "past" if skill_matched else "skipped"
        else:
            state = "now" if key == now else "past" if count else "todo"
        nodes.append(NodeOut(key=key, label=label, state=state, count=count, detail=detail))
    edges_lit, harness_summary = _branch_signals(llms, steps, skill_ev, request=_request(row), inner=inner)
    return StructureOut(
        nodes=nodes, loop_count=len(llms), limit=max_steps,
        edges_lit=edges_lit, harness_summary=harness_summary,
    )


# ── 시간표 ──────────────────────────────────────────────────────────


def _call_count(llm: TraceEvent) -> int | None:
    """그 답이 부른 도구 수(output_text 의 tool_calls). 답이 없으면(실패·호출 중) 0, 읽을 수 없으면(잘림) None."""
    if not llm.output_text:
        return 0
    try:
        return len(json.loads(llm.output_text)["tool_calls"])
    except (ValueError, KeyError, TypeError):
        return None


def _event_item(e: TraceEvent) -> TimelineItem:
    return TimelineItem(
        seq=0, kind=e.kind, label=e.label if e.kind == "context" else f"모델 호출 ({e.label})",
        started_at=as_utc(e.started_at), ms=e.ms, model=e.model, input_tokens=e.input_tokens,
        output_tokens=e.output_tokens, cost=e.cost, cost_estimated=bool(e.cost_estimated), ok=e.ok, error=e.error, input_text=e.input_text,
        output_text=e.output_text, parallel_group=None,
    )


def _step_item(step: WorkflowStep, start: datetime, group: int | None, button_file: str | None) -> TimelineItem:
    ok = step.status in ("done", "running")
    return TimelineItem(
        seq=0, kind="tool", label=step.tool, started_at=start, ms=step.ms, model=None, input_tokens=0,
        output_tokens=0, cost=None, ok=ok, error=None if ok else _step_error(step), input_text=step.input_json,
        output_text=step.output_json or "", parallel_group=group, signals=step_signals(step, button_file),
    )


def _step_items(llms: list[TraceEvent], steps: list[WorkflowStep], turn_start: datetime,
                button_file: str | None = None) -> list[TimelineItem]:
    """단계를 그것을 부른 llm 사건(답의 tool_calls 수만큼 차례대로)에 잇는다. 시작은 그 답이 끝난 때부터
    앞 단계 시간을 더한 어림이다. 읽을 수 없는 답(잘림)을 만나면 그 뒤 단계는 모두 짝 없이(null)
    앞 단계 뒤에(앞 단계가 없으면 그 답 뒤에) 차례로 둔다."""
    queue = list(steps)
    items, cursor = [], turn_start

    def place(step: WorkflowStep, group: int | None) -> None:
        nonlocal cursor
        items.append(_step_item(step, cursor, group, button_file))
        cursor += timedelta(milliseconds=step.ms or 0)

    for llm in llms:
        if not queue:
            break
        count = _call_count(llm)
        end = as_utc(llm.started_at) + timedelta(milliseconds=llm.ms or 0)
        if count is None:
            cursor = max(cursor, end) if items else end
            break
        if count:
            cursor = end
        for _ in range(min(count, len(queue))):
            place(queue.pop(0), llm.seq)
    for step in queue:
        place(step, None)
    return items


def _inner_item(call: LlmCall) -> TimelineItem:
    created = as_utc(call.created_at)
    return TimelineItem(
        seq=0, kind="inner_llm", label=f"도구 안 모델 호출 ({call.purpose})",
        started_at=created - timedelta(milliseconds=call.latency_ms), ms=call.latency_ms, model=call.model,
        input_tokens=call.input_tokens, output_tokens=call.output_tokens, cost=call.cost,
        cost_estimated=bool(call.cost_estimated), ok=call.ok,
        error=call.error_code, input_text="", output_text="", parallel_group=None,
    )


def _timeline(events: list[TraceEvent], steps: list[WorkflowStep], inner: list[LlmCall],
              turn_start: datetime, request: str = "") -> list[TimelineItem]:
    """context·llm·tool(단계)·inner_llm 을 시각 순으로(같은 시각은 이 차례). seq 는 1부터 다시 매긴다."""
    llms = [e for e in events if e.kind == "llm"]
    items = [_event_item(e) for e in events if e.kind in ("context", "llm")]
    items += _step_items(llms, steps, turn_start, _button_file(request))
    items += [_inner_item(c) for c in inner]
    items.sort(key=lambda t: t.started_at)
    for seq, item in enumerate(items, 1):
        item.seq = seq
    return items


# ── 시스템 진단 · 턴 제어 · 도구 제어 ────────────────────────────────


def _llm_health(session: Session) -> LlmHealthOut:
    conn_count = session.scalar(select(func.count()).select_from(LlmConnection)) or 0
    assign_count = session.scalar(select(func.count()).select_from(LlmAssignment)) or 0
    conn = default_connection(session)
    if conn is None:
        return LlmHealthOut(
            status="warn",
            connections_count=conn_count,
            assignments_count=assign_count,
            key_ready=False,
            message="기본 LLM 연결이 설정되지 않았습니다.",
        )
    key_ready = False
    try:
        key = decrypt(conn.secret_ciphertext)
        key_ready = secret_is_sendable(key)
    except SecretUnreadable:
        key_ready = False
    return LlmHealthOut(
        status="ok" if key_ready else "error",
        connections_count=conn_count,
        assignments_count=assign_count,
        default_name=conn.name,
        default_provider=conn.provider,
        default_base_url=conn.base_url,
        key_ready=key_ready,
        message="기본 연결 및 인증 키 준비됨" if key_ready else "저장된 API 키를 읽을 수 없거나 비어 있습니다.",
    )


def _qdrant_health() -> QdrantHealthOut:
    store_obj = vectors.STORE
    if store_obj is None:
        return QdrantHealthOut(status="off", message="CHRONOS_QDRANT_URL 미설정 (키워드 검색만 사용)")
    t0 = time.perf_counter()
    try:
        available = store_obj.available()
    except Exception:  # noqa: BLE001
        available = False
    latency_ms = round((time.perf_counter() - t0) * 1000)
    if not available:
        return QdrantHealthOut(status="error", latency_ms=latency_ms, message="Qdrant 서버에 연결할 수 없습니다.")
    cols: list[str] = []
    points = 0
    try:
        cols = store_obj.collections()
        for name in cols:
            info = store_obj.client.get_collection(name)
            points += int(getattr(info, "points_count", 0) or 0)
    except Exception:  # noqa: BLE001, S110 — 점 수를 못 읽어도 연결 상태는 그대로 보인다
        pass
    return QdrantHealthOut(
        status="ok",
        collections=cols,
        points_count=points,
        latency_ms=latency_ms,
        message=f"연결 정상 (컬렉션 {len(cols)}개 · 벡터 {points:,}건)",
    )


def _search_health(session: Session, llm_health: LlmHealthOut) -> SearchHealthOut:
    since = (datetime.now(UTC) - timedelta(days=7)).replace(tzinfo=None)
    calls = session.scalar(
        select(func.count()).select_from(EvidenceSearch).where(
            EvidenceSearch.mode.notin_(NOT_SEARCH_MODES), EvidenceSearch.created_at >= since
        )
    ) or 0
    failed = session.scalar(
        select(func.count()).select_from(EvidenceSearch).where(
            EvidenceSearch.mode.notin_(NOT_SEARCH_MODES),
            EvidenceSearch.created_at >= since,
            EvidenceSearch.ok.is_(False),
        )
    ) or 0
    ready = llm_health.default_provider == "liner" and llm_health.key_ready
    msg = (
        f"Liner Search/MCP 준비됨 (최근 7일 {calls}회 · 실패 {failed}건)"
        if ready
        else "Liner 기본 연결이 있어야 웹·법령 근거 검색이 동작합니다."
    )
    return SearchHealthOut(status="ok" if ready else "warn", ready=ready, calls_7d=calls, failed_7d=failed, message=msg)


def _db_health(session: Session) -> DbHealthOut:
    db_file = Settings().data_dir / "chronos.db"
    size = db_file.stat().st_size if db_file.exists() else 0
    counts = {
        "users": session.scalar(select(func.count()).select_from(User)) or 0,
        "schedules": session.scalar(select(func.count()).select_from(ScheduleRecord)) or 0,
        "chats": session.scalar(select(func.count()).select_from(ChatSession)) or 0,
        "workflow_runs": session.scalar(select(func.count()).select_from(WorkflowRun)) or 0,
        "files": session.scalar(select(func.count()).select_from(FileRow).where(FileRow.deleted_at.is_(None))) or 0,
        "approvals": session.scalar(select(func.count()).select_from(Approval).where(Approval.status == "pending")) or 0,
        "reports": session.scalar(select(func.count()).select_from(ReportRow)) or 0,
        "skills": session.scalar(select(func.count()).select_from(SkillRow)) or 0,
    }
    return DbHealthOut(status="ok", size_bytes=size, counts=counts)


def _info_api_health(session: Session) -> InfoApiHealthOut:
    """정보 API 연결: 이름·종류·마지막 시험·시각만(주소·키·끝 4자리 없음). 이름은 그 연결의 키로 한 번 더 지운다."""
    rows = list(session.scalars(select(InfoConnection).order_by(InfoConnection.id)))
    if not rows:
        return InfoApiHealthOut(status="off", count=0, connections=[], message="연결한 정보 API 가 없습니다(설정 → 정보 API).")
    conns = []
    for r in rows:
        try:
            name = generic.scrub(r.name, decrypt(r.secret_ciphertext), key_name=r.key_name)
        except SecretUnreadable:
            name = r.name
        checked = as_utc(r.checked_at) if r.checked_at is not None else None
        conns.append(InfoConnOut(id=r.id, name=name, kind=r.preset, status=r.status, checked_at=checked))
    failed = sum(c.status == "failed" for c in conns)
    message = f"연결 {len(conns)}개" + (f" · 마지막 연결 시험 실패 {failed}개" if failed else " · 마지막 연결 시험 실패 없음")
    return InfoApiHealthOut(status="warn" if failed else "ok", count=len(conns), connections=conns, message=message)


def _reuse_health(session: Session) -> ReuseHealthOut:
    """다시 쓸 수 있는 근거 수(evidence_reuse.find 와 같은 조건, 낱말 맞추기만 빼고)와 최근 7일 다시 쓰기·Liner 검색 수."""
    now = datetime.now(UTC)
    window = (now - timedelta(days=evidence_reuse.REUSE_DAYS)).replace(tzinfo=None)
    week = (now - timedelta(days=7)).replace(tzinfo=None)
    linked = select(EvidenceLink.id).where(EvidenceLink.evidence_id == EvidenceItem.id).exists()
    reusable = session.scalar(
        select(func.count()).select_from(EvidenceItem).join(EvidenceSearch, EvidenceSearch.id == EvidenceItem.search_id)
        .where(EvidenceSearch.mode.in_(evidence_reuse.REUSE_MODES), linked, EvidenceItem.created_at >= window,
               EvidenceItem.retired.is_(False))
    ) or 0
    in_week = (EvidenceSearch.created_at >= week,)
    reused = session.scalar(select(func.count()).select_from(EvidenceSearch)
                            .where(EvidenceSearch.mode == REUSE_MODE, *in_week)) or 0
    searched = session.scalar(select(func.count()).select_from(EvidenceSearch)
                              .where(EvidenceSearch.mode.notin_(NOT_SEARCH_MODES), *in_week)) or 0
    return ReuseHealthOut(reusable=reusable, reused_7d=reused, searches_7d=searched, days=evidence_reuse.REUSE_DAYS)


def _holiday_health() -> HolidayHealthOut:
    """달력 "KR" 공휴일 표(app.core.calendar.KOREA_HOLIDAYS)에 있는 해. 올해·내년이 없으면 warn."""
    counts = Counter(d.year for d in KOREA_HOLIDAYS)
    years = sorted(counts)
    this = datetime.now(SEOUL).year
    missing = [y for y in (this, this + 1) if y not in counts]
    message = f"달력 KR 공휴일 표: {'·'.join(map(str, years))}년"
    if missing:
        message += f" — {'·'.join(map(str, missing))}년 표가 없어 그 해 공휴일은 일하는 날로 셉니다"
    return HolidayHealthOut(status="warn" if missing else "ok", years=years, counts=dict(counts), message=message)


def _vision_health(session: Session) -> VisionHealthOut:
    """그림 읽기(vision) 배정: 모델·연결·키(사진 판독·그림 턴이 쓴다)."""
    found = assignments.resolve(session, "vision")
    stored = session.get(LlmAssignment, "vision") is not None
    conn = session.get(LlmConnection, found.connection_id) if found.connection_id is not None else None
    if conn is None:
        return VisionHealthOut(status="warn", model=found.model, connection_name=None, stored=stored, key_ready=False,
                               message="그림 읽기 배정에 연결이 없습니다 — 사진 판독은 「판독하지 않음」으로 남습니다.")
    try:
        key_ready = secret_is_sendable(decrypt(conn.secret_ciphertext))
    except SecretUnreadable:
        key_ready = False
    message = ("그림 읽기 모델 준비됨" if key_ready else "저장된 키를 읽을 수 없습니다 — 설정에서 키를 다시 넣어 주세요.")
    return VisionHealthOut(status="ok" if key_ready else "error", model=found.model, connection_name=conn.name,
                           stored=stored, key_ready=key_ready, message=message)


def health(session: Session) -> HealthOut:
    llm_h = _llm_health(session)
    qdrant_h = _qdrant_health()
    search_h = _search_health(session, llm_h)
    db_h = _db_health(session)
    running = turns.active_turns()
    titles = {}
    if running:
        cids = [t["chat_session_id"] for t in running]
        rows = session.scalars(select(ChatSession).where(ChatSession.id.in_(cids)))
        titles = {r.id: r.title or f"대화 #{r.id}" for r in rows}
    active = [
        ActiveTurnOut(
            chat_session_id=t["chat_session_id"],
            title=titles.get(t["chat_session_id"], f"대화 #{t['chat_session_id']}"),
            stop_requested=t["stop_requested"],
        )
        for t in running
    ]
    return HealthOut(llm=llm_h, qdrant=qdrant_h, search=search_h, db=db_h, active_turns=active,
                     info_api=_info_api_health(session), evidence_reuse=_reuse_health(session),
                     holidays=_holiday_health(), vision=_vision_health(session),
                     notify=outreach_view.notify_health(session), presence=_presence_health(session))


def _presence_health(session: Session) -> PresenceHealthOut:
    people, count = devices.online_counts(session)
    return PresenceHealthOut(online_users=people, online_devices=count)


def stop_turn(chat_session_id: int) -> StopTurnOut:
    return StopTurnOut(chat_session_id=chat_session_id, stopped=turns.request_stop(chat_session_id))


def toggle_tool(session: Session, tool_name: str, enabled: bool) -> ToolToggleOut:
    registry.load_all()
    known = {t.name for t in registry.list_tools(enabled_only=False)}
    if tool_name not in known:
        raise ApiError(404, "not_found", f"도구를 찾을 수 없습니다: {tool_name}")
    registry.set_enabled(tool_name, enabled)
    settings_store.set_tool_enabled(session, tool_name, enabled)
    return ToolToggleOut(name=tool_name, enabled=enabled)
