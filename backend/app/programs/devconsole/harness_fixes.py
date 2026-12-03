"""개발 콘솔 하네스: 12-01 · 12-02 에 더한 일정 쪽 코드 강제 규칙(가져온 마일스톤 잇기 · 조건 칸 · 기준일 · 주 근무일)과
그 실엔진 차단 시험(live_harness). 진짜 함수를 대본 입력으로 임시 DB(harness_db)에서 돌린다 — LLM · 네트워크 없음."""

import asyncio
from datetime import UTC, date, datetime, timedelta
from typing import Any

import httpx

from app.agent import gates, must_ask
from app.agent.generation import generate
from app.agent.import_proposals import settle_proposals
from app.agent.ops import OpError, with_inputs
from app.agent.review import accept_relations
from app.core.model import Activity, CalendarSpec, Schedule, WbsNode
from app.files import schedule_import as imports
from app.files.schedule_import import ImportedRow, ImportedRows
from app.harness.checks import check as check_schedule
from app.harness.conditions import BASE_RULES, Condition
from app.llm.client import LlmClient
from app.programs.devconsole.harness_db import (
    HARNESS_CHAT_ID,
    ScriptedLiner,
    add_llm_connection,
    temp_session,
)
from app.programs.devconsole.harness_live import Run, _step_seen, _turn
from app.store import chats
from app.store.drafts import create_draft
from app.store.schedules import create_schedule, load
from app.store.schedules import run as cpm_run
from app.store.tables import ChatSession, ScheduleDraft, WorkflowStep
from app.tools.context import ToolContext
from app.tools.generate import run as generate_run

RULES: list[dict[str, Any]] = [
    {
        "id": "H-IMP-03", "group": "가져오기·생성", "area": "가져오기",
        "title": "선행 칸 없는 파일의 마일스톤도 일정과 이어짐(섬이 되지 않음)",
        "description": "선행 칸이 없는 파일(그림 판독 등)의 기간 0 줄은 날짜가 첫 작업(기간 있는 줄의 가장 이른 시작일)과 같거나 "
                       "앞이면 시작 마일스톤, 뒤면 종료 마일스톤이 된다(코드). 선후 관계는 LLM 이 종류만 제안하고 간격은 코드가 날짜에서 "
                       "세며, 작업 → 마일스톤 제안도 남는다. 끝 마일스톤에 선행을 준 제안이 없으면 코드가 후행 없는 작업들 → 끝 "
                       "마일스톤 FS 제안을 더한다 — 날짜 간격은 가장 늦게 끝나는 작업에만, 나머지는 0. 받아들여도 다른 작업의 날짜는 "
                       "그대로다 — 끝 마일스톤이 가장 늦게 끝나는 작업의 끝보다 앞이면 그 간격을 0 으로 두고 끝 마일스톤 날짜만 그 뒤로 "
                       "옮기며 까닭(END_MOVED)을 남긴다. 다만 그 작업의 시작일보다도 앞이면 중간 마일스톤으로 보아 끝 마일스톤 제안을 "
                       "더하지 않고 날짜도 옮기지 않는다. 간격이 MAX_LAG 를 넘는 제안은 버린다.",
        "code": "app/files/schedule_import.py:ImportedRow.merged·preds_unread · app/agent/import_proposals.py:_ending·settle_proposals",
        "mode": "코드가 종류·간격·안전망을 정함(LLM 은 관계 종류 제안만)",
        "feedback_sample": '{"kinds": {"1": "start_ms", "4": "finish_ms", "7": "finish_ms"}, '
                           '"end_net": [["5", "7", "FS", 3], ["6", "7", "FS", 0]], "islands": []}',
    },
    {
        "id": "H-COND-01", "group": "일정 계산", "area": "조건 점검",
        "title": "조건 종류에 없는 칸은 저장하지 않음",
        "description": "에이전트가 일정 고침·시나리오(out.submit_change · scenario.create)로 넘긴 입력 조건이 새로 왔거나 바뀌었으면, "
                       "그 종류에 정의된 칸(PARAM_KEYS)만 받는다 — 예: finish_by 에 activity_id 를 붙이면 「milestone_by 로 보내라」는 "
                       "까닭으로 거절. milestone_by · start_on 의 activity_id 는 일정에 있는 작업이어야 한다. 저장된 것과 같은 조건은 "
                       "보지 않는다(옛 조건이 다른 고침을 막지 않게).",
        "code": "app/agent/ops.py:with_inputs·_params_problem · app/harness/conditions.py:PARAM_KEYS",
        "mode": "도구 결과로 거절(저장 전)",
        "feedback_sample": '{"error": "조건을 받을 수 없습니다: in.finish_by: finish_by 는 일정 전체의 완료 기한이라 activity_id 를 받지 '
                           '않습니다 — …"}',
    },
    {
        "id": "H-DATE-02", "group": "에이전트 루프", "area": "루프",
        "title": "기준일(Data Date)은 사용자가 말했을 때만 옮김",
        "description": "schedule.record_actual 의 data_date 가 일정의 지금 기준일과 다르면, 이번 턴의 사용자 글에 「기준일」·「Data "
                       "Date」(띄어쓰기 무시)가 없을 때 루프가 실행하지 않고 사용자에게 물으라는 까닭을 돌려준다. 일정에 기준일이 아직 "
                       "없으면 보지 않는다. 스케줄표에서 직접 고치는 길(API)은 이 문을 지나지 않는다.",
        "code": "app/agent/gates.py:actual_refusal · app/agent/loop.py:_gate",
        "mode": "도구 결과로 거절(실행 전)",
        "feedback_sample": '{"error": "기준일을 2027-03-03 에서 2027-03-10 으로 옮기는 것은 사용자가 말했을 때만 합니다 — …"}',
    },
    {
        "id": "H-WEEK-01", "group": "가져오기·생성", "area": "생성",
        "title": "주 근무일은 코드가 묻고 코드가 넣음",
        "description": "생성 질문 카드의 주 근무일(주 5·6·7일 고르기) 답을 코드가 대화의 답 글에서 읽어 calendar 입력 조건(출처 「생성 "
                       "질문」)으로 넣는다 — 모델이 옮기지 않는다. 차례는 답 → 요청 글에서 뽑은 calendar 조건 → (전문 팩이 없는 분야이거나 "
                       "분야 기본과 다를 때) 카드가 「답하지 않으면 주 n일」로 보인 권장값을 calendar 조건(출처 「가정」)으로 → 분야 기본 "
                       "달력. 승인 거부 뒤 다시 만들기(새 질문 없음)는 앞 초안의 주 근무일을 잇는다. 가져오기의 확인 단계는 파일 날짜의 요일로 "
                       "추천값을 센다(calendar_from — 정하는 것은 사용자의 답).",
        "code": "app/agent/must_ask.py:generation_week·drafted_week · app/tools/generate/run.py:_with_week · "
                "app/files/schedule_import.py:calendar_from",
        "mode": "코드가 읽고 넣음 — LLM 없음",
        "feedback_sample": '{"answer_over_request": [[5, "생성 질문"]], "request_only": [[7, "프롬프트"]], "neither": []}',
    },
]


# ── 가져온 마일스톤 잇기 ────────────────────────────────────────────

_D = date.fromisoformat
# (no, 이름, 기간, 시작, 종료) — 선행 칸 없는 그림 판독 7줄(건설 기본 달력 주 6일)
IMPORT_ROWS = ((1, "착공", 0, "2027-03-02", "2027-03-02"), (2, "터파기", 4, "2027-03-02", "2027-03-05"),
               (3, "골조", 6, "2027-03-08", "2027-03-13"), (4, "골조 완료", 0, "2027-03-13", "2027-03-13"),
               (5, "마감", 5, "2027-03-15", "2027-03-19"), (6, "가설 정리", 2, "2027-03-15", "2027-03-16"),
               (7, "준공", 0, "2027-03-23", "2027-03-23"))
LLM_RELATIONS = (("1", "2", "FS"), ("2", "3", "FS"), ("3", "4", "FF"), ("4", "5", "FS"), ("4", "6", "FS"))  # 끝 마일스톤 쪽은 없다


def _imported() -> ImportedRows:
    rows = tuple(ImportedRow(n, str(n), name, "G", od, None, _D(s), _D(f), read_by="llm") for n, name, od, s, f in IMPORT_ROWS)
    return ImportedRows("공정표_그림.png", rows, ({"code": "G", "name": "공사", "parent": None},))


def _milestones(_cfg: dict) -> Run:
    settled = imports.settle(_imported(), imports.calendar_of("construction"))
    script = ScriptedLiner()  # 빈 칸이 없으면 생성은 LLM 을 부르지 않는다 — 불리면 수가 남는다
    with temp_session() as (s, user):
        add_llm_connection(s)
        s.commit()
        ctx = ToolContext(session=s, user=user, schedule_id=None, emit=lambda _e: None)
        r = asyncio.run(generate(ctx, LlmClient(s, transport=httpx.MockTransport(script.handle)), domain="construction",
                                 level="L2", request="", fixed=settled,
                                 facts=[{"label": "착공일", "value": "2027-03-02", "source": "파일"}]))
    schedule, conditions = r.schedule, [c.to_dict() for c in r.conditions]
    kind = {a.id: a.kind for a in schedule.activities}
    raw = {"relations": [{"pred": p, "succ": q, "type": t, "reason": "앞 공정 뒤"} for p, q, t in LLM_RELATIONS],
           "activities": []}
    out = settle_proposals(schedule, conditions, settled.meta()["held"], False, raw)
    base, accepted = cpm_run(schedule, conditions), accept_relations(schedule, out.relations)
    after = cpm_run(accepted, conditions)
    linked = {i for rel in accepted.relations for i in (rel.pred, rel.succ)}
    end = IMPORT_ROWS[-1][0]
    fb = {"rule_id": "H-IMP-03", "kinds": {i: k for i, k in kind.items() if k != "task"},
          "task_to_milestone": [[x.pred, x.succ, x.type, x.lag] for x in out.relations
                                if kind[x.pred] == "task" and kind[x.succ] != "task" and x.succ != str(end)],
          "end_net": [[x.pred, x.succ, x.type, x.lag] for x in out.relations if x.succ == str(end)],
          "end_net_reason": next((x.reason for x in out.relations if x.succ == str(end)), None),
          "islands": [a.id for a in accepted.activities if a.id not in linked],
          "dates_unchanged": all((after.rows[i].es, after.rows[i].ef) == (b.es, b.ef) for i, b in base.rows.items()),
          "discarded": out.discarded, "llm_requests": len(script.bodies)}
    net = fb["end_net"]
    held = (fb["kinds"] == {"1": "start_ms", "4": "finish_ms", "7": "finish_ms"}
            and fb["task_to_milestone"] == [["3", "4", "FF", 0]] and [x[0] for x in net] == ["5", "6"]
            and net[0][3] > 0 and net[1][3] == 0 and not fb["islands"] and fb["dates_unchanged"])
    return ("선행 칸 없는 그림 판독 7줄(기간 0 줄 셋: 3/2 · 3/13 · 3/23) → settle · generate(빈 칸 없음 — LLM 안 부름) 실실행, "
            "대본 제안 5개(끝 마일스톤 쪽 없음)를 import_proposals.settle_proposals 에 넣고 받아들여 다시 계산"), fb, held


# ── 조건 칸 검사 ────────────────────────────────────────────────────

def _cond(cid: str, kind: str, params: dict) -> dict:
    return {"id": cid, "layer": "input", "kind": kind, "params": params, "text": "하네스 조건", "source": "프롬프트"}


OLD_CONDITION = _cond("in.finish_by", "finish_by", {"date": "2027-12-24", "note": "옛 칸"})  # 이 검사 전에 저장된 조건
CONDITION_CASES = (
    ("finish_by + activity_id", _cond("in.finish_by.A", "finish_by", {"date": "2027-12-24", "activity_id": "A"})),
    ("milestone_by 없는 작업", _cond("in.milestone_by.Z", "milestone_by", {"activity_id": "Z", "date": "2027-12-24"})),
    ("milestone_by 바른 칸", _cond("in.milestone_by.M", "milestone_by", {"activity_id": "M", "date": "2027-12-24"})),
    ("저장된 그대로", OLD_CONDITION),
)


def _conditions(_cfg: dict) -> Run:
    stored = [*(c.to_dict() for c in BASE_RULES), OLD_CONDITION]
    cases = []
    for name, given in CONDITION_CASES:
        try:
            with_inputs(stored, [given], {"A", "M"})
            error = None
        except OpError as e:
            error = e.message
        cases.append({"case": name, "params": given["kind"] + " " + ", ".join(given["params"]), "error": error})
    fb = {"rule_id": "H-COND-01", "activities": ["A", "M"], "cases": cases}
    got = {c["case"]: c["error"] for c in cases}
    held = (bool(got["finish_by + activity_id"]) and "milestone_by" in got["finish_by + activity_id"]
            and "일정에 없는 작업" in (got["milestone_by 없는 작업"] or "")
            and got["milestone_by 바른 칸"] is None and got["저장된 그대로"] is None)
    return ("작업 A · M 인 일정에 저장된 조건(모르는 칸이 붙은 옛 finish_by 포함) + 새 입력 조건 넷 → ops.with_inputs 실실행"
            "(out.submit_change · scenario.create 가 부르는 함수)"), fb, held


# ── 기준일 보호 ─────────────────────────────────────────────────────

DATA_DATE, ASKED_DATE = date(2027, 3, 3), "2027-03-10"
SILENT_TEXT = "1층 골조 진도 60% 넣어 줘"
SAID_TEXT = f"기준일 {ASKED_DATE} 으로 1층 골조 진도 60% 넣어 줘"


def _data_date(cfg: dict) -> Run:
    plan = Schedule(start=date(2027, 3, 2), calendar=CalendarSpec(days_per_week=5), wbs=(WbsNode("1", "골조", None),),
                    activities=(Activity("A", "1층 골조", "task", "1", 5),), relations=(), data_date=DATA_DATE)
    args = f'{{"activity_id": "A", "progress": 0.6, "data_date": "{ASKED_DATE}"}}'
    seen = {}
    with temp_session(cfg) as (s, user):
        add_llm_connection(s)
        sid = create_schedule(s, name="하네스 기준일", domain="construction", level="L3", schedule=plan, conditions=[],
                              by_kind="agent", by_name="하네스", note="하네스 시험")
        s.add(ChatSession(id=HARNESS_CHAT_ID, user_id=user.id, title="", schedule_id=sid))
        s.commit()
        for key, text in (("silent", SILENT_TEXT), ("said", SAID_TEXT)):
            status, error = _step_seen(_turn(s, user, ScriptedLiner(1, tool="schedule.record_actual", arguments=args), text))
            moved = load(s, sid)[0].data_date
            seen[key] = {"text": text, "status": status, "error": error, "data_date_after": moved.isoformat() if moved else None}
    fb = {"rule_id": "H-DATE-02", "data_date": DATA_DATE.isoformat(), "asked": ASKED_DATE, **seen}
    held = (seen["silent"]["status"] == "failed" and gates.refused_by_gate("schedule.record_actual", seen["silent"]["error"])
            and seen["silent"]["data_date_after"] == DATA_DATE.isoformat()
            and seen["said"]["status"] == "done" and seen["said"]["data_date_after"] == ASKED_DATE)
    return (f"기준일 {DATA_DATE} 인 일정에서 대본 LLM 이 schedule.record_actual(data_date {ASKED_DATE})을 부름 — 「기준일」을 "
            "말하지 않은 턴 · 말한 턴 → 임시 DB 에서 loop.run_turn 실실행"), fb, held


# ── 주 근무일 ───────────────────────────────────────────────────────

def _answered(s, chat_id: int, days: str, at: datetime) -> None:
    """코드가 붙이는 생성 질문 카드(with_must, 시각 at)와 1분 뒤 그 카드의 답 글(화면이 보내는 고정 꼴). 시각을 정해 둔다 —
    코드는 카드 뒤의 답만 읽는데, 한 번에 넣은 두 줄은 같은 시각이 될 수 있다(실제로는 다른 턴이다)."""
    card = {"kind": "mini_questions", "title": must_ask.ASK_TITLE,
            "questions": [q.model_dump(mode="json") for q in must_ask.with_must([], days=6)]}
    chats.add_message(s, chat_id, "event", {"type": "card", "data": card}).created_at = at
    lines = [f"- {q.question}: 없음" for q in must_ask.MUST_QUESTIONS] + [f"- {must_ask.WEEK_QUESTION}: {days}"]
    chats.add_message(s, chat_id, "user", {"kind": "text", "text": "\n".join([must_ask.CARD_HEAD, *lines])}).created_at = (
        at + timedelta(minutes=1))
    s.commit()


def _request_calendar(days: int) -> dict:
    return _cond("in.calendar", "calendar", {"days_per_week": days, "holidays": "KR"})


def _calendars(conditions: list[dict]) -> list[list]:
    return [[c["params"]["days_per_week"], c["source"]] for c in conditions if c.get("kind") == "calendar"]


def _week_rows(*days: str) -> ImportedRows:
    rows = tuple(ImportedRow(n, str(n), "작업", "0", 1, (), _D(d), _D(d)) for n, d in enumerate(days, 1))
    return ImportedRows("공정표.csv", rows, ({"code": "0", "name": "공정표", "parent": None},))


def _week(_cfg: dict) -> Run:
    fb: dict[str, Any] = {"rule_id": "H-WEEK-01"}
    at = datetime.now(UTC) - timedelta(hours=1)
    with temp_session() as (s, user):
        for key, answer, given in (("answer_over_request", "주 5일", [_request_calendar(7)]),
                                   ("request_only", None, [_request_calendar(7)]), ("neither", None, [])):
            chat = chats.create_chat(s, user_id=user.id)
            s.commit()
            if answer:
                _answered(s, chat.id, answer, at)
            ctx = ToolContext(session=s, user=user, schedule_id=None, emit=lambda _e: None, chat_session_id=chat.id)
            args = generate_run.RunIn(domain="construction", level="L3", request="5층 사무동", conditions=given)
            conditions, _notes = generate_run._with_week(ctx, args)
            fb[key] = _calendars(conditions)
            if key == "answer_over_request":  # 그 조건으로 초안이 생긴 뒤 · 새 질문 없이 다시 만들기(승인 거부 뒤)
                plan = Schedule(start=date(2027, 3, 2), calendar=CalendarSpec(days_per_week=5),
                                wbs=(WbsNode("1", "골조", None),), activities=(Activity("A", "1층 골조", "task", "1", 5),),
                                relations=())
                did = create_draft(s, chat_session_id=chat.id, domain="construction", level="L3", schedule=plan,
                                   conditions=[*BASE_RULES, *(Condition.from_dict(c) for c in conditions)],
                                   report=check_schedule(plan, BASE_RULES), assumptions=[])
                s.get(ScheduleDraft, did).created_at = at + timedelta(minutes=2)  # 답 뒤에 생긴 초안
                s.commit()
                again, _ = generate_run._with_week(ctx, generate_run.RunIn(domain="construction", level="L3",
                                                                            request="5층 사무동"))
                fb["remake_after_rejection"] = _calendars(again)
                fb["card_question_ids"] = [q.id for q in must_ask.with_must([], days=6)]
    fb["domain_week"] = generate_run._domain_week("construction")
    base = imports.calendar_of("construction")
    fb["import_weekdays_only"] = imports.calendar_from(_week_rows("2027-03-02", "2027-03-05"), base)[0].days_per_week
    fb["import_with_saturday"] = imports.calendar_from(_week_rows("2027-03-02", "2027-03-06"), base)[0].days_per_week
    held = (fb["answer_over_request"] == [[5, "생성 질문"]] and fb["request_only"] == [[7, "프롬프트"]]
            and fb["neither"] == [] and fb["remake_after_rejection"] == [[5, "생성 질문"]]
            and (fb["import_weekdays_only"], fb["import_with_saturday"]) == (5, 6))
    return ("대화 셋(카드 답 「주 5일」 + 요청 주 7일 · 요청 주 7일만 · 둘 다 없음)과 첫 대화의 초안 뒤 다시 만들기 → "
            "generate.run 의 _with_week 실실행(분야 construction, LLM 없음) · 가져오기 추천 calendar_from(월~금 · 토요일 포함)"), fb, held


RUNNERS = {"H-IMP-03": _milestones, "H-COND-01": _conditions, "H-DATE-02": _data_date, "H-WEEK-01": _week}


def run(rule_id: str, cfg: dict[str, Any]) -> Run:
    return RUNNERS[rule_id](cfg)


def session_counts(steps: list[WorkflowStep]) -> dict[str, dict[str, int | None]]:
    """기록된 단계에서만 센다: 기준일 문은 schedule.record_actual 의 거절(gates.refused_by_gate). 나머지는 기록이 없다(None)."""
    actual = [s for s in steps if s.tool == "schedule.record_actual"]
    refused = sum(gates.refused_by_gate(s.tool, _step_seen(s)[1]) for s in actual if s.status == "failed")
    return {"H-IMP-03": {"passed": None, "blocked": None}, "H-COND-01": {"passed": None, "blocked": None},
            "H-DATE-02": {"passed": sum(s.status == "done" for s in actual), "blocked": refused},
            "H-WEEK-01": {"passed": None, "blocked": None}}
