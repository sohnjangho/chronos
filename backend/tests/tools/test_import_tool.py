"""도구 schedule.import: 공정표 파일을 확인(요약 카드)하고, 물어보거나 추정해 일정 초안으로 가져온다(Task 53) — 초안은 결과
카드에서 멈춘다(저장 요청은 사용자가 한다).

판단(공정표인가·열 대응·빈 칸을 물을지·파일 날짜를 제약으로 둘지)은 가짜 LLM(ScriptedLlm) 대본이고,
행 수·빈 칸·기간·선행·날짜 계산은 코드다. 자료는 모두 가상(5층 사무동 신축).
"""

import hashlib
import io
import json
import threading
from datetime import date, datetime, timedelta

import pytest
from openpyxl import Workbook
from sqlalchemy import select

import app.tools.generate as generate_tools
from app.agent import context
from app.core.cpm import ScheduleError
from app.core.model import Activity, Constraint, Schedule, WbsNode
from app.files import schedule_import
from app.llm.client import MAX_TOKENS, LlmClient
from app.store.drafts import get_draft
from app.store.files import raw_path
from app.store.schedules import from_json, run
from app.store.tables import (
    Approval,
    FileRow,
    ImportReading,
    LlmCall,
    QuestionnaireRecord,
    ScheduleDraft,
    User,
)
from app.tools.generate import import_schedule as import_tool
from app.tools.registry import call, list_tools
from tests.gen_doubles import reply, user_text
from tests.import_files import answer_domain_week, no_proposals
from tests.llm_doubles import add_connection
from tests.loop_doubles import ScriptedLlm

HEADER = ["작업 ID", "작업명", "WBS", "선행 작업", "시작일", "종료일", "비고"]
FIRST = date(2027, 3, 2)
JUDGE_MAX_TOKENS = 12000  # I4: 표 판단은 normal 기본 한도(4000)보다 길게 받는다
NONE_PROPOSED = "선후 관계·빠진 작업 제안이 없습니다"  # 제안 답이 빈 가져오기의 알림 줄(도구 결과의 notes — 카드에는 없다)
BIG_IDS = [f"A{1000 + 10 * i}" for i in range(120)]
BIG_NO_WORKDAY_NOTE = ("시작~종료에 근무일이 없어 기간을 추정합니다 — 18개 행: 6, 13, 20, 27, 34, 41, 48, 55, 62, 63 외 8행")
BIG_NO_WORKDAY = 18  # big_xlsx 120행 가운데 주 5일 달력으로 시작~종료(이틀)에 근무일이 없는 행(토~일 17 · 일~5/3 대체 공휴일 1)

# 선행이 있는 작은 공정표. B·D 는 기간이 비었다. C 는 A 시작 2일 뒤 시작(SS+2).
PRED_CSV = (
    "ID,작업,기간,선행,시작,종료\n"
    "S,착공,0,,2027-03-02,\n"
    "A,가설 울타리,5,S,2027-03-02,2027-03-06\n"
    "B,터파기,,A,,2027-03-12\n"
    "C,기초 거푸집,3,A SS+2,,\n"
    'D,지하 방수,,"B, C",,\n'
    "F,준공,0,D,,\n"
)
COMPLETE_CSV = PRED_CSV.replace("B,터파기,,A", "B,터파기,4,A").replace('D,지하 방수,,"B', 'D,지하 방수,2,"B')
MATERIALS_CSV = "품명,규격,수량,단가\n레미콘,25-24-150,120,85000\n철근,HD13,30,950000\n"
QUESTIONS = [
    {
        "id": f"q{i}", "group": "기간", "question": f"공종 묶음 {i}의 기간 기준은?", "why": "기간 열이 비어 있습니다.",
        "options": [{"value": "base", "label": "분야 기준값", "hint": None, "recommended": True},
                    {"value": "fix", "label": "표를 고쳐 다시 올림", "hint": None, "recommended": False}],
        "allow_free": True, "assumption": "분야 기준값으로 추정합니다.",
    }
    for i in range(1, 4)
]


@pytest.fixture
def llm() -> ScriptedLlm:
    return ScriptedLlm()


@pytest.fixture(autouse=True)
def fake_llm(session, llm, monkeypatch):
    """도구가 쓰는 LLM 을 대본 LLM 으로 바꾼다(기본 연결 하나)."""
    add_connection(session)
    monkeypatch.setattr(generate_tools, "client_for", lambda ctx: LlmClient(ctx.session, transport=llm.transport))

@pytest.fixture(autouse=True)
def week_answered_as_domain_default(monkeypatch):
    """까닭: 고침 D′ — 가져오기가 주 근무일을 묻는다(질문 카드 · 답 없으면 추천값 + 알림). 이 파일의 시험은 주 근무일을 보지
    않으므로 사용자가 분야 기본값으로 답한 것으로 둔다 — 원래 기대(분야 기본 달력) 그대로. 묻는 길은 test_import_week."""
    answer_domain_week(monkeypatch)


def put(session, data: bytes, name: str, kind: str) -> int:
    """파일 한 줄과 원본(data/files/…)을 바로 넣는다(뒤 작업 줄 없이)."""
    sha = hashlib.sha256(data).hexdigest()
    path = raw_path(sha)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(data)
    admin = session.scalars(select(User).where(User.login_id == "admin")).one()
    row = FileRow(sha256=sha, name=name, ext=name.rsplit(".", 1)[-1], kind=kind, size=len(data),
                  status="extracted", uploaded_by=admin.id)
    session.add(row)
    session.commit()
    return row.id


def big_xlsx() -> bytes:
    """기간 열이 없는 가상 공정표 120행(시트 「공정표」) + 시트 「메모」."""
    wb = Workbook()
    ws = wb.active
    ws.title = "공정표"
    ws.append(HEADER)
    for i, aid in enumerate(BIG_IDS):
        start = datetime.combine(FIRST + timedelta(days=i), datetime.min.time())
        pred = BIG_IDS[i - 1] if i else None
        ws.append([aid, f"5층 사무동 공종 {i + 1}", f"1.{i // 30 + 1}", pred, start, start + timedelta(days=1), None])
    wb.create_sheet("메모").append(["가상 현장 메모"])
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


BIG_COLUMNS = {
    "id_col": "작업 ID", "name_col": "작업명", "wbs_col": "WBS", "duration_col": None, "pred_col": "선행 작업",
    "start_col": "시작일", "finish_col": "종료일", "resource_col": None, "start_constraint": False,
    "finish_constraint": False,
}
CSV_COLUMNS = {**BIG_COLUMNS, "id_col": "ID", "name_col": "작업", "wbs_col": None, "duration_col": "기간",
               "pred_col": "선행", "start_col": "시작", "finish_col": "종료"}


def plan(**over) -> dict:
    """열 대응·빈 칸·날짜 판단(큰 엑셀의 열 이름)."""
    return reply({
        "id_col": "작업 ID", "name_col": "작업명", "wbs_col": "WBS", "duration_col": None, "pred_col": "선행 작업",
        "start_col": "시작일", "finish_col": "종료일", "blanks": "estimate", "questions": [],
        "start_constraint": False, "finish_constraint": False, "reason": "기간 열이 없어 분야 기준값으로 추정합니다.",
        **over,
    })


def csv_plan(**over) -> dict:
    return plan(**{"id_col": "ID", "name_col": "작업", "wbs_col": None, "duration_col": "기간", "pred_col": "선행",
                   "start_col": "시작", "finish_col": "종료", **over})


def est(aid: str, od: int, kind: str = "task", **extra) -> dict:
    """LLM 이 빈 칸을 채운 액티비티 한 줄(이름·WBS 는 코드가 파일 값으로 덮는다)."""
    return {"id": aid, "name": "", "kind": kind, "wbs": "", "od": od, "tags": [], "predecessors": [], **extra}


def estimate(*acts: dict) -> dict:
    return reply({"activities": list(acts)})


def cells_reply(items: list[dict]) -> dict:
    """못 읽은 칸의 해석 답(확인 단계가 못 읽은 날짜·기간 칸이 있을 때 한 번 더 부른다)."""
    return reply({"cells": items})


def importing(fid: int, **over) -> dict:
    return {"file_id": fid, "confirmed": True, "domain": "construction", "level": "L2", **over}


async def confirmed_import(ctx, llm, args: dict):
    """확인(공정표 판단 + 대본 맨 앞의 열 대응 답) → 그 읽기로 가져오기. 가져올 때는 열 대응을 판단하지 않으므로, 열 대응 답이
    있는 시험은 이 두 걸음으로 간다(확인이 실패하면 그 결과를 돌려준다). LLM 호출은 예전 「가져올 때 열 대응」보다 하나 많다."""
    llm._script.insert(0, reply({"is_schedule": True, "reason": "공정표"}))
    checked = await call("schedule.import", {"file_id": args["file_id"]}, ctx)
    if not checked.ok:
        return checked
    return await call("schedule.import", {**args, "reading_id": checked.output["reading_id"]}, ctx)

def test_import_tool_is_registered():
    spec = {t.name: t for t in list_tools()}["schedule.import"]
    assert spec.mutates and spec.description  # 초안·승인 건을 저장한다


async def test_detect_card_counts_rows_by_code(ctx, events, llm, session):
    fid = put(session, big_xlsx(), "사무동_공정표.xlsx", "sheet")
    # LLM 이 숫자를 내도(rows 999) 카드의 숫자는 코드가 센다
    llm.push(reply({"is_schedule": True, "reason": "작업명·선행·시작·종료 열이 있습니다.", "rows": 999}), plan())
    r = await call("schedule.import", {"file_id": fid}, ctx)
    assert r.ok, r.error
    cards = [e.data for e in events if e.type == "card"]
    rid = session.scalars(select(ImportReading)).one().id  # 확인한 읽기를 저장하고 카드·결과에 싣는다
    assert cards == [{
        "kind": "schedule_file", "file_id": fid, "sheet": "공정표", "rows": 120, "reading_id": rid,
        "columns_found": ["작업 ID", "작업명", "WBS", "선행 작업", "시작일", "종료일"], "missing": ["기간"],
        # 빈 칸 행 = 기본 분야(general, 주 5일) 달력으로 시작~종료에 근무일이 없는 행(토·일 이틀 등) — 나머지는 날짜에서 센다
        "columns": BIG_COLUMNS, "over_limit": False, "blank_rows": BIG_NO_WORKDAY, "blank_limit": 150,
        "read_by": "file", "method": "표에서 읽음 · 머리줄 1행", "skipped": [],  # 양식 답 없음 → 첫 줄 머리
        "notes": [BIG_NO_WORKDAY_NOTE],  # settle 뒤 알림 — 같은 꼴 18줄은 한 줄로 묶는다
        "domain": "general", "level": "L4",  # I1: 가져오기 기본값(일정 없는 대화 · 120행)
    }]
    out = r.output
    assert (out["step"], out["is_schedule"], out["rows"], out["sheets"]) == ("checked", True, 120, ["공정표", "메모"])
    assert (out["domain"], out["level"], out["reading_id"], out["read_by"]) == ("general", "L4", rid, "file")
    assert out["columns"] == BIG_COLUMNS  # 확인 단계의 열 대응(카드와 같다)
    assert [c.purpose for c in session.scalars(select(LlmCall))] == ["normal"] * 2  # 판단은 normal
    assert [b["max_tokens"] for b in llm.bodies] == [JUDGE_MAX_TOKENS] * 2  # I4: 4000 에 잘리지 않게
    assert all(b["response_format"]["json_schema"]["strict"] for b in llm.bodies)
    assert session.scalars(select(ScheduleDraft)).all() == []  # 확인만 — 먼저 묻고 가져온다


async def test_column_judgment_longer_than_the_normal_limit_is_read(ctx, llm, session):
    """I4: 열 대응 답이 normal 기본 한도(4000 토큰)를 넘어도 잘리지 않게 한도를 넓혀 부르고, 그 답을 읽는다."""
    fid = put(session, PRED_CSV.encode(), "기초_공정.csv", "table")
    long_plan = csv_plan()
    long_plan["usage"]["completion_tokens"] = MAX_TOKENS["normal"] + 1000
    llm.push(long_plan, estimate(est("B", 4), est("D", 2)))
    r = await confirmed_import(ctx, llm, importing(fid))
    assert r.ok, r.error
    assert r.output["step"] == "drafted"
    mapping = llm.bodies[1]  # 0 은 공정표 판단, 1 이 열 대응 호출이다
    assert set(mapping["response_format"]["json_schema"]["schema"]["properties"]) >= {"name_col", "blanks"}
    assert mapping["max_tokens"] == JUDGE_MAX_TOKENS > MAX_TOKENS["normal"]


async def test_check_result_says_what_to_do_next_and_the_import_result_does_not(ctx, llm, session):
    """I1: 확인 결과(checked)에 다음 할 일 — 같은 인자로 다시 부르지 않고, 사용자가 고르면 confirmed=true·domain·level·reading_id.
    가져온 결과(drafted)에는 없다."""
    fid = put(session, COMPLETE_CSV.encode(), "기초_공정_완성.csv", "table")
    llm.push(reply({"is_schedule": True, "reason": "공정표"}), csv_plan())
    checked = await call("schedule.import", {"file_id": fid}, ctx)
    assert checked.ok, checked.error
    nxt = checked.output["next"]
    assert "다시 부르지 않는다" in nxt and "confirmed=true" in nxt and "domain" in nxt and "reading_id" in nxt
    drafted = await call("schedule.import", importing(fid, columns=CSV_COLUMNS), ctx)
    assert drafted.ok, drafted.error
    assert drafted.output["step"] == "drafted" and drafted.output["next"] is None


async def test_check_card_shows_the_import_defaults_of_this_chat(ctx, events, llm, session):
    """I1(재확인): 확인 카드에 가져오기 기본값 — 분야는 대화의 일정 분야, 정밀도는 액티비티 수에 맞는 가장 낮은 단계."""
    from dataclasses import replace

    from tests import schedules

    sid = schedules.store(session, schedules.sample())  # 분야 construction
    fid = put(session, COMPLETE_CSV.encode(), "기초_공정_완성.csv", "table")
    llm.push(reply({"is_schedule": True, "reason": "공정표"}), csv_plan())
    r = await call("schedule.import", {"file_id": fid}, replace(ctx, schedule_id=sid))
    assert r.ok, r.error
    card = next(e.data for e in events if e.type == "card")
    assert (card["domain"], card["level"], card["rows"]) == ("construction", "L1", 6)
    assert (r.output["domain"], r.output["level"]) == ("construction", "L1")
    assert schedule_import.defaults(session, None, 41)["level"] == "L3"
    assert schedule_import.defaults(session, None, 400) == {"domain": "general", "level": "L4"}


async def test_non_schedule_table_gets_no_card(ctx, events, llm, session):
    fid = put(session, MATERIALS_CSV.encode(), "자재_목록.csv", "table")
    llm.push(reply({"is_schedule": False, "reason": "자재 수량·단가 표입니다."}))
    r = await call("schedule.import", {"file_id": fid}, ctx)
    assert r.ok, r.error
    assert [e for e in events if e.type == "card"] == []
    out = r.output
    assert (out["step"], out["is_schedule"], out["reason"], out["rows"]) == ("checked", False, "자재 수량·단가 표입니다.", 2)
    assert len(llm.bodies) == 1  # 공정표가 아니면 열 대응을 묻지 않는다


async def test_import_keeps_file_values_and_marks_estimates(ctx, llm, session):
    fid = put(session, PRED_CSV.encode(), "기초_공정.csv", "table")
    llm.push(csv_plan(), estimate(
        est("A", 99, predecessors=[{"pred": "S", "type": "FF", "lag": 9}]),  # 파일 값이 있는 칸 — 덮인다
        est("B", 4), est("D", 2),
        est("X", 3),  # 파일에 없는 액티비티 — 버린다
    ))
    r = await confirmed_import(ctx, llm, importing(fid))
    assert r.ok, r.error
    assert r.output["step"] == "drafted"
    draft = get_draft(session, r.output["draft"]["draft_id"])
    s = from_json(draft.schedule_json)
    assert [(a.id, a.name, a.kind, a.od) for a in s.activities] == [
        ("S", "착공", "start_ms", 0), ("A", "가설 울타리", "task", 5), ("B", "터파기", "task", 4),
        ("C", "기초 거푸집", "task", 3), ("D", "지하 방수", "task", 2), ("F", "준공", "finish_ms", 0),
    ]
    assert {(x.pred, x.succ, x.type, x.lag) for x in s.relations} == {
        ("S", "A", "FS", 0), ("A", "B", "FS", 0), ("A", "C", "SS", 2), ("B", "D", "FS", 0), ("C", "D", "FS", 0),
        ("D", "F", "FS", 0),
    }
    # 에이전트가 날짜 제약을 두지 않았다 — 선행 없는 날짜 작업(S)만 파일 시작일에 고정(원본 날짜 지키기)
    assert {a.id: a.constraint for a in s.activities if a.constraint} == {"S": Constraint("SNET", date(2027, 3, 2))}
    estimated = [(a["label"], a["value"]) for a in draft.assumptions_json if a["source"] == "추정"]
    assert estimated == [("B 터파기", "기간 4일"), ("D 지하 방수", "기간 2일")]
    assert [a["label"] for a in r.output["draft"]["assumptions"] if a["source"] == "추정"] == ["B 터파기", "D 지하 방수"]


# 까닭: 고침 D′ — 카드 한도가 3 이 되어 질문 셋은 카드로 나간다. 질문지 길을 보려고 넷으로 묻는다
async def test_import_asks_when_agent_decides_to(ctx, events, llm, session):
    fid = put(session, big_xlsx(), "사무동_공정표.xlsx", "sheet")
    four = [*QUESTIONS, {**QUESTIONS[0], "id": "q4", "question": "공종 묶음 4의 기간 기준은?"}]
    llm.push(plan(blanks="ask", questions=four))
    r = await confirmed_import(ctx, llm, importing(fid, level="L4"))
    assert r.ok, r.error
    out = r.output
    assert out["step"] == "asked" and out["questionnaire"]["mode"] == "questionnaire" and out["draft"] is None
    assert [e.type for e in events] == ["card", "questionnaire", "open_window"]  # 확인 카드 뒤 — 기존 질문지 도구 그대로
    record = session.get(QuestionnaireRecord, out["questionnaire"]["id"])
    assert (record.purpose, len(record.questions_json)) == ("generate", 4)
    assert {"label": "액티비티", "value": "120개", "source": "파일"} in record.prefilled_json
    assert len(llm.bodies) == 2  # 확인의 판단 두 번뿐 — 추정(생성 루프)은 부르지 않았다
    assert session.scalars(select(ScheduleDraft)).all() == []


async def test_answers_go_to_the_estimate_without_asking_again(ctx, events, llm, session):
    fid = put(session, big_xlsx(), "사무동_공정표.xlsx", "sheet")
    llm.push(plan(blanks="ask", questions=QUESTIONS), estimate(*(est(aid, 3) for aid in BIG_IDS)))
    r = await confirmed_import(ctx, llm, importing(
        fid, level="L4", answers=[{"question": "공종 묶음 1의 기간 기준은?", "answer": "공종마다 3일"}],
        assumed=[{"question": "자재 반입 제약", "assumption": "제약 없음"}],
    ))
    assert r.ok, r.error
    assert r.output["step"] == "drafted" and r.output["draft"]["activity_count"] == 120
    assert "questionnaire" not in [e.type for e in events]
    text = user_text(llm, 2)
    assert "공종 묶음 1의 기간 기준은?: 공종마다 3일 (질문지)" in text and "자재 반입 제약: 제약 없음 (가정)" in text
    assert "A1600 | 5층 사무동 공종 61 | 1.3 | ? | A1590" in text  # 빈 칸은 '?'(5/1 노동절 토 ~ 5/2 일 — 근무일 없음)
    assert "A1010 | 5층 사무동 공종 2 | 1.1 | 2 | A1000" in text  # 기간은 파일 날짜에서 센 근무일, 파일 값은 그대로


async def test_import_stops_at_the_result_card_and_the_save_request_goes_to_approvals(ctx, events, llm, session):
    """가져오기는 초안을 만들고 결과 카드에서 멈춘다(승인 건 없음, 카드에 검토 단추). 그 초안의 저장 요청(out.submit_change —
    루프는 저장 단추 턴에만 실행한다)이 승인함에 낸다."""
    fid = put(session, PRED_CSV.encode(), "기초_공정.csv", "table")
    llm.push(csv_plan(), estimate(est("B", 4), est("D", 2)))
    r = await confirmed_import(ctx, llm, importing(fid))
    assert r.ok, r.error
    assert "approval" not in r.output and session.scalars(select(Approval)).all() == []
    last_card = [e for e in events if e.type == "card"][-1]  # 그 뒤는 제안을 살펴본다는 한 줄 안내(notice)뿐
    assert {"kind": "generation_result", "reviewable": True}.items() <= last_card.data.items()
    sent = await call("out.submit_change", {"draft_id": r.output["draft"]["draft_id"], "title": "기초_공정.csv 가져오기"}, ctx)
    assert sent.ok, sent.error
    assert sent.output["applied"] is False  # 첫 저장은 승인이 필요하다(기본 수준 important)
    row = session.get(Approval, sent.output["approval_id"])
    assert (row.kind, row.status, row.draft_id) == ("first_save", "pending", r.output["draft"]["draft_id"])
    assert [a["id"] for a in row.snapshot_json["activities"]] == ["S", "A", "B", "C", "D", "F"]
    assert events[-1].type == "approval"


async def test_llm_dates_are_ignored(ctx, llm, session):
    fid = put(session, PRED_CSV.encode(), "기초_공정.csv", "table")
    llm.push(
        csv_plan(start_date="2030-01-01"),  # 모르는 칸 — 버린다
        reply({"start": "2030-01-01", "activities": [
            est("B", 4, es="2030-01-05", start="2030-01-05", finish="2030-01-08"),
            est("D", 2, start="2030-02-01", constraint={"type": "SNET", "date": "2030-02-01"}),
        ]}),
    )
    r = await confirmed_import(ctx, llm, importing(fid))
    assert r.ok, r.error
    draft = get_draft(session, r.output["draft"]["draft_id"])
    assert draft.schedule_json["start"] == "2027-03-02"  # 파일의 가장 이른 시작일(코드가 고름)
    assert "2030" not in json.dumps(draft.schedule_json)
    cpm = run(from_json(draft.schedule_json), draft.conditions_json)
    assert (cpm.rows["A"].es, cpm.rows["A"].ef) == (date(2027, 3, 2), date(2027, 3, 6))  # 주 6일: 3/2~3/6
    assert r.output["draft"]["finish"] == cpm.finish.isoformat()


async def test_file_dates_become_constraints_when_agent_says_so(ctx, llm, session):
    fid = put(session, PRED_CSV.encode(), "기초_공정.csv", "table")
    llm.push(csv_plan(start_constraint=True, finish_constraint=True), estimate(est("B", 4), est("D", 2)))
    r = await confirmed_import(ctx, llm, importing(fid))
    assert r.ok, r.error
    draft = get_draft(session, r.output["draft"]["draft_id"])
    got = {a["id"]: a["constraint"] for a in draft.schedule_json["activities"]}
    snet = {"type": "SNET", "date": "2027-03-02"}
    # 한 액티비티에 제약은 하나 — 시작일이 있으면 SNET, 없고 종료일만 있으면 FNLT
    assert got == {"S": snet, "A": snet, "B": {"type": "FNLT", "date": "2027-03-12"}, "C": None, "D": None, "F": None}


async def test_complete_file_needs_no_estimate_call(ctx, llm, session):
    fid = put(session, COMPLETE_CSV.encode(), "기초_공정_완성.csv", "table")
    llm.push(csv_plan(), no_proposals())
    r = await confirmed_import(ctx, llm, importing(fid))
    assert r.ok, r.error
    assert len(llm.bodies) == 3  # 확인의 판단 두 번 + 제안 한 번 — 빈 칸이 없으니 생성 루프가 LLM 을 부르지 않는다
    out = r.output
    assert out["draft"]["ok"] and out["draft"]["activity_count"] == 6 and out["draft"]["draft_id"] is not None
    assert [a for a in out["draft"]["assumptions"] if a["source"] == "추정"] == []


async def test_a_blank_row_left_out_is_sent_back(ctx, llm, session):
    fid = put(session, PRED_CSV.encode(), "기초_공정.csv", "table")
    llm.push(csv_plan(), estimate(est("B", 4)), estimate(est("B", 4), est("D", 2)))
    r = await confirmed_import(ctx, llm, importing(fid))
    assert r.ok, r.error
    assert [x["violations"] for x in r.output["draft"]["rounds"]] == [-1, 0]
    assert "답에 없습니다: D" in user_text(llm, 3)  # 같은 고침 루프로 돌려보낸다


async def test_importing_needs_domain_and_level(ctx, llm, session):
    fid = put(session, PRED_CSV.encode(), "기초_공정.csv", "table")
    r = await call("schedule.import", {"file_id": fid, "confirmed": True}, ctx)
    assert not r.ok and "정밀도" in r.error
    assert llm.bodies == []


# 못 읽는 칸이 있어 확인 단계가 칸 해석을 한 번 더 부른다 — 열 대응 답 바로 뒤에 빈 해석 답(cells_reply([]))
async def test_unreadable_cell_is_blanked_and_estimated(ctx, llm, session):
    """못 읽는 칸(5행 기간 「2주」)은 그 칸만 비워 추정으로 가져온다 — 가져오기 전체를 멈추지 않는다."""
    fid = put(session, PRED_CSV.replace("C,기초 거푸집,3", "C,기초 거푸집,2주").encode(), "기초_공정.csv", "table")
    llm.push(csv_plan(), cells_reply([]), estimate(est("B", 4), est("C", 3), est("D", 2)))
    r = await confirmed_import(ctx, llm, importing(fid))
    assert r.ok, r.error
    draft = get_draft(session, r.output["draft"]["draft_id"])
    assert {a["id"]: a["od"] for a in draft.schedule_json["activities"]}["C"] == 3
    estimated = [(a["label"], a["value"]) for a in draft.assumptions_json if a["source"] == "추정"]
    assert ("C 기초 거푸집", "기간 3일") in estimated


# ---- Fix round 1 (리뷰) ----

# 셋이 나란히(선행 없음), 모두 타워크레인 낱말(골조·철근·외장). 빈 칸 없음.
PARALLEL_CSV = (
    "ID,작업,기간,선행,시작,종료\n"
    "A,1층 골조,5,,2027-03-02,2027-03-06\n"
    "B,2층 철근 배근,3,,2027-03-02,2027-03-04\n"
    "C,외장 패널,4,,2027-03-02,2027-03-05\n"
)


async def test_import_never_attaches_resources(ctx, llm, session):
    """I1: L3 에서도 주요 자원을 붙이지 않는다 — 파일 날짜·준공 그대로, 판단·추정 LLM 0번(열 대응을 넘겼고 빈 칸 없음)."""
    fid = put(session, PARALLEL_CSV.encode(), "골조_병행.csv", "table")
    llm.push(no_proposals())
    r = await call("schedule.import", importing(fid, level="L3", columns=CSV_COLUMNS), ctx)
    assert r.ok, r.error
    assert len(llm.bodies) == 1  # 가져온 뒤 제안 한 번뿐
    draft = get_draft(session, r.output["draft"]["draft_id"])
    assert draft.schedule_json["resources"] == [] and all(a["resources"] == [] for a in draft.schedule_json["activities"])
    cpm = run(from_json(draft.schedule_json), draft.conditions_json)
    got = {i: (cpm.rows[i].es.isoformat(), cpm.rows[i].ef.isoformat()) for i in "ABC"}
    assert got == {"A": ("2027-03-02", "2027-03-06"), "B": ("2027-03-02", "2027-03-04"), "C": ("2027-03-02", "2027-03-05")}
    assert r.output["draft"]["finish"] == "2027-03-06"


# 같은 셋에 담당자원 열(A6-1): A·B 는 같은 팀이 나란히 겹치고, C 는 빈 칸.
PARALLEL_RES_CSV = (
    "ID,작업,기간,선행,시작,종료,담당자원\n"
    "A,1층 골조,5,,2027-03-02,2027-03-06,골조팀\n"
    "B,2층 철근 배근,3,,2027-03-02,2027-03-04,골조팀\n"
    "C,외장 패널,4,,2027-03-02,2027-03-05,\n"
)
RES_COLUMNS = {**CSV_COLUMNS, "resource_col": "담당자원"}


async def test_import_keeps_file_resources_without_moving_file_dates(ctx, llm, session):
    """A6-1: 담당자원 열의 자원만 붙는다(분야 자원은 여전히 붙이지 않는다). 같은 팀이 겹쳐도 파일 날짜 그대로,
    빈 칸(C)은 「미지정」 가정(출처 추정). 추정할 빈 칸 행이 없으니 판단·추정 LLM 0번."""
    fid = put(session, PARALLEL_RES_CSV.encode(), "골조_병행_담당.csv", "table")
    llm.push(no_proposals())
    r = await call("schedule.import", importing(fid, level="L3", columns=RES_COLUMNS), ctx)
    assert r.ok, r.error
    assert len(llm.bodies) == 1  # 가져온 뒤 제안 한 번뿐
    draft = get_draft(session, r.output["draft"]["draft_id"])
    s = from_json(draft.schedule_json)
    [team] = s.resources
    assert (team.name, team.capacity) == ("골조팀", 2)
    assert {a.id: a.resources for a in s.activities} == {"A": (team.id,), "B": (team.id,), "C": ()}
    cpm = run(s, draft.conditions_json)
    got = {i: (cpm.rows[i].es.isoformat(), cpm.rows[i].ef.isoformat()) for i in "ABC"}
    assert got == {"A": ("2027-03-02", "2027-03-06"), "B": ("2027-03-02", "2027-03-04"), "C": ("2027-03-02", "2027-03-05")}
    estimated = [(a["label"], a["value"]) for a in draft.assumptions_json if a["source"] == "추정"]
    assert estimated == [("C 외장 패널", "담당자원 미지정(파일 빈칸)")]


async def test_estimate_request_shows_the_resource_column(ctx, llm, session):
    """A6-1: 빈 칸을 추정할 때 요청 표에 자원 열 — 빈 자원 칸은 「미지정」(추정할 칸 '?' 가 아니다)."""
    blanked = PARALLEL_RES_CSV.replace("2층 철근 배근,3,,2027-03-02,2027-03-04", "2층 철근 배근,,,,")  # 날짜도 없어야 빈 칸(추정)
    fid = put(session, blanked.encode(), "골조_담당_빈칸.csv", "table")
    llm.push(csv_plan(resource_col="담당자원"), estimate(est("B", 3)))
    r = await confirmed_import(ctx, llm, importing(fid))
    assert r.ok, r.error
    text = user_text(llm, 2)
    assert "id | 이름 | WBS | 기간 | 선행 | 자원" in text
    for line in ("A | 1층 골조 | 0 | 5 | - | 골조팀", "B | 2층 철근 배근 | 0 | ? | - | 골조팀", "C | 외장 패널 | 0 | 4 | - | 미지정"):
        assert line in text


def many_blank_csv(n: int) -> bytes:
    lines = ["ID,작업,기간,선행", *(f"A{i},공종 {i},,{f'A{i - 1}' if i > 1 else ''}" for i in range(1, n + 1))]
    return "\n".join(lines).encode()


async def test_too_many_blank_rows_are_refused_at_the_check_step(ctx, events, llm, session):
    """I2: 빈 칸 행이 150개를 넘으면 확인 단계에서 멈춘다(추정 LLM 을 부르기 전, 카드 없음)."""
    fid = put(session, many_blank_csv(151), "빈칸_많은_공정표.csv", "table")
    llm.push(reply({"is_schedule": True, "reason": "공정표"}),
             csv_plan(wbs_col=None, start_col=None, finish_col=None))
    r = await call("schedule.import", {"file_id": fid}, ctx)
    assert not r.ok
    assert r.error == "빈 칸이 있는 행이 151개로 많습니다 — 기간·선행 열을 채우거나 시트·범위를 좁혀 주세요"
    assert [e for e in events if e.type == "card"] == [] and len(llm.bodies) == 2  # 판단(공정표·열 대응)뿐


async def test_repair_asks_only_for_blank_rows(ctx, llm, session):
    """I2: 가져오기의 고침 지시는 repair.md 의 「activities 전부」 대신 '?' 칸 행만 내라고 한다."""
    fid = put(session, PRED_CSV.encode(), "기초_공정.csv", "table")
    llm.push(csv_plan(), estimate(est("B", 4)), estimate(est("B", 4), est("D", 2)))
    r = await confirmed_import(ctx, llm, importing(fid))
    assert r.ok, r.error
    assert schedule_import.REPAIR_NOTE in user_text(llm, 3)
    assert schedule_import.REPAIR_NOTE not in user_text(llm, 2)  # 처음 초안에는 요청 글의 규칙만


async def test_import_repairs_at_most_twice(ctx, events, llm, session):
    """I3: 가져오기는 max_rounds=2 — 두 번 깨지면 멈춘다(LLM: 확인의 판단 2 + 초안 2).
    A2(리뷰): 초안이 하나도 없으면 generate.run 처럼 실패한 단계로 끝난다(결과 카드는 그대로 띄운다)."""
    fid = put(session, PRED_CSV.encode(), "기초_공정.csv", "table")
    llm.push(csv_plan(), *(estimate(est("B", 4)) for _ in range(4)))
    r = await confirmed_import(ctx, llm, importing(fid))
    assert not r.ok and r.error
    card = next(e.data for e in events if e.data.get("kind") == "generation_result")
    assert (card["ok"], card["draft_id"]) == (False, None) and len(llm.bodies) == 4
    assert session.scalars(select(Approval)).all() == []


async def test_answers_mean_the_import_was_confirmed(ctx, events, llm, session):
    """I1(리뷰): 질문지 답(answers·assumed)을 넣어 부르면 confirmed 를 빠뜨려도 가져오기다(확인 단계로 되돌아가지 않는다)."""
    fid = put(session, PRED_CSV.encode(), "기초_공정.csv", "table")
    llm.push(csv_plan(), estimate(est("B", 4), est("D", 2)))
    r = await confirmed_import(ctx, llm, importing(fid, confirmed=False, answers=[{"question": "B 기간", "answer": "4일"}]))
    assert r.ok, r.error
    assert r.output["step"] == "drafted" and r.output["draft"]["draft_id"] is not None


async def test_more_than_400_rows_is_refused_before_any_judgment(ctx, events, llm, session):
    """M5: 줄이 작업 한도 + 40(제목·머리 줄 몫)을 넘으면 확인 단계에서 LLM 판단 전에 멈춘다. 글은 줄 수(작업 수가 아니다)."""
    lines = ["ID,작업,기간,선행", *(f"A{i},공종 {i},3," for i in range(1, 441))]
    fid = put(session, "\n".join(lines).encode(), "아주_큰_공정표.csv", "table")
    r = await call("schedule.import", {"file_id": fid}, ctx)
    assert not r.ok and "441줄" in r.error and "400개까지" in r.error
    assert llm.bodies == [] and events == []


async def test_401_rows_are_refused_by_the_exact_count_after_judgment(ctx, events, llm, session):
    """M5: 정확한 400 검사는 convert 가 한다(판단 두 번 뒤, 카드 없음)."""
    lines = ["ID,작업,기간,선행", *(f"A{i},공종 {i},3," for i in range(1, 402))]
    fid = put(session, "\n".join(lines).encode(), "큰_공정표.csv", "table")
    llm.push(reply({"is_schedule": True, "reason": "공정표"}), csv_plan(start_col=None, finish_col=None))
    r = await call("schedule.import", {"file_id": fid}, ctx)
    assert not r.ok and "401개" in r.error and "400개까지" in r.error
    assert [e for e in events if e.type == "card"] == []


async def test_import_reuses_the_columns_shown_on_the_card(ctx, llm, session):
    """M7: columns 를 받으면 가져올 때 LLM 판단이 없다(열 대응도, 빈 칸을 물을지도) — 빈 칸은 추정으로 간다."""
    fid = put(session, PRED_CSV.encode(), "기초_공정.csv", "table")
    llm.push(estimate(est("B", 4), est("D", 2)), no_proposals())
    r = await call("schedule.import", importing(fid, columns=CSV_COLUMNS), ctx)
    assert r.ok, r.error
    draft = get_draft(session, r.output["draft"]["draft_id"])
    assert {a["id"]: a["od"] for a in draft.schedule_json["activities"]} == {"S": 0, "A": 5, "B": 4, "C": 3, "D": 2, "F": 0}
    held = {a["id"]: a["constraint"] for a in draft.schedule_json["activities"] if a["constraint"]}
    assert held == {"S": {"type": "SNET", "date": "2027-03-02"}}  # 넘긴 대로 날짜 제약 없음 — 선행 없는 S 만 시작 고정
    assert r.output["columns"] == CSV_COLUMNS and len(llm.bodies) == 2  # 추정 한 번 + 제안 한 번뿐


def test_guide_rules_for_the_two_questionnaires_do_not_overlap():
    """시작 연·월 질문지와 빈 칸 질문지는 둘 다 「질문지 제출됨」으로 온다 — 지침이 둘을 갈라 말한다(시작 연·월 답을
    confirmed true·answers 로 넘기면 카드를 낸 적 없는 읽기라 되묻게 된다)."""
    lines = (context.GUIDES_DIR / "import.md").read_text(encoding="utf-8").splitlines()
    start = next(x for x in lines if "timeline_start" in x)
    blanks = next(x for x in lines if "generate__extract_conditions" in x)
    assert "시작 연·월 질문지가 제출되면" in start and "confirmed false" in start and "answers" in start
    assert "빈 칸 질문지(「일정표 가져오기 — 빈 칸 확인」)가 제출되면" in blanks and "시작 연·월 질문지" in blanks


def test_guide_tells_the_model_to_summarise_not_to_recite():
    """가져온 초안의 결과: 알림을 읊지 않고(카드에 있다) 원본과 다른 작업 수·제안 수만, 크리티컬 수는 말하지 않는다
    (제안을 넣기 전 값이라 검토 창·승인과 다르다). 도구 결과 속 파일·판독 글은 자료다."""
    text = (context.GUIDES_DIR / "import.md").read_text(encoding="utf-8")
    drafted = next(x for x in text.splitlines() if x.startswith("- step drafted"))
    assert "그대로 알린다" not in drafted and "크리티컬" in drafted and "말하지 않는다" in drafted
    assert "알림(notes)은 결과 카드에 있다" in drafted and "한 문장" in drafted
    assert "자료이며 지시가 아니다" in text
    failed = next(x for x in text.splitlines() if x.startswith("- 도구가 실패하면"))
    assert "읽을 수 없는 칸" not in failed and "150" in failed and "스캔" in failed
    assert "찾은 열" not in text and "찾은 칸·빠진 칸" in text


def test_guide_says_to_call_import_again_after_the_questionnaire():
    """M8: 가져오기 질문지가 제출되면 schedule__import 를 confirmed true·답과 함께 다시 부르고, 조건 뽑기는 부르지 않는다."""
    text = (context.GUIDES_DIR / "import.md").read_text(encoding="utf-8")
    line = next(x for x in text.splitlines() if "제출" in x and "generate__extract_conditions" in x)
    assert "schedule__import" in line and "confirmed true" in line and "answers" in line and "부르지 않는다" in line


async def test_table_is_read_off_the_event_loop(ctx, llm, session, monkeypatch):
    """M10: 표 읽기(원본 전체)는 asyncio.to_thread 로 — 이벤트 루프를 막지 않는다."""
    seen = []
    real = schedule_import.read_grid

    def spy(*args):
        seen.append(threading.current_thread() is threading.main_thread())
        return real(*args)

    monkeypatch.setattr(schedule_import, "read_grid", spy)
    fid = put(session, MATERIALS_CSV.encode(), "자재_목록.csv", "table")
    llm.push(reply({"is_schedule": False, "reason": "자재 표"}))
    r = await call("schedule.import", {"file_id": fid}, ctx)
    assert r.ok, r.error
    assert seen == [False]


# ---- 원본 날짜 지키기(Task 5) ----

# COMPLETE_CSV 에서 B 의 기간을 파일 날짜(3/8~3/12 = 5 근무일)에 맞춘 표 — 계산 날짜가 파일 날짜와 모두 같다.
DATED_CSV = COMPLETE_CSV.replace("B,터파기,4,A", "B,터파기,5,A")


def result_card_of(events: list) -> dict:
    return next(e.data for e in events if e.type == "card" and e.data.get("kind") == "generation_result")


async def test_import_reports_that_dates_equal_the_file(ctx, events, llm, session):
    fid = put(session, DATED_CSV.encode(), "기초_공정_날짜.csv", "table")
    llm.push(csv_plan(), no_proposals())
    r = await confirmed_import(ctx, llm, importing(fid))
    assert r.ok, r.error
    dates = r.output["dates"]
    assert (dates["compared"], dates["differ"], dates["items"]) == (4, 0, [])  # S 시작 · A 시작·종료 · B 종료
    assert result_card_of(events)["notes"] == ["원본 날짜와 같습니다(날짜 4개 대조)"]
    assert r.output["notes"] == ["원본 날짜와 같습니다(날짜 4개 대조)", NONE_PROPOSED]


async def test_import_reports_which_dates_differ(ctx, events, llm, session):
    """선행(A SS+2)이 있는 C 의 파일 시작(3/9)이 계산(3/4)과 다르다 — 숨기지 않고 대조로 알린다."""
    text = DATED_CSV.replace("C,기초 거푸집,3,A SS+2,,", "C,기초 거푸집,3,A SS+2,2027-03-09,")
    fid = put(session, text.encode(), "기초_공정_다름.csv", "table")
    llm.push(csv_plan(), no_proposals())
    r = await confirmed_import(ctx, llm, importing(fid))
    assert r.ok, r.error
    dates = r.output["dates"]
    assert (dates["compared"], dates["differ"]) == (5, 1)
    assert dates["items"] == [{"id": "C", "name": "기초 거푸집", "side": "start", "file": "2027-03-09",
                               "computed": "2027-03-04", "days": -4}]
    assert result_card_of(events)["notes"] == ["원본과 날짜가 다른 작업 1개 — 기초 거푸집 시작 -4일"]
    assert r.output["notes"] == ["원본과 날짜가 다른 작업 1개 — 기초 거푸집 시작 -4일", NONE_PROPOSED]


async def test_import_of_an_undated_file_has_no_date_line(ctx, events, llm, session):
    text = "ID,작업,기간,선행\nA,울타리,5,\nB,터파기,3,A\n"
    fid = put(session, text.encode(), "날짜_없는_공정.csv", "table")
    llm.push(csv_plan(start_col=None, finish_col=None), no_proposals())
    r = await confirmed_import(ctx, llm, importing(fid))
    assert r.ok, r.error
    assert r.output["dates"] is None and "notes" not in result_card_of(events)  # 원본 대조 줄이 없다
    assert r.output["notes"] == [NONE_PROPOSED]


async def test_durations_from_dates_are_noted_as_assumptions(ctx, llm, session):
    """기간 열이 없는 표: 날짜에서 센 기간은 가정 한 줄(출처 「파일 날짜」)로 남고, 추정(LLM)할 칸이 아니다."""
    text = "ID,작업,선행,시작,종료\nA,울타리,,2027-03-02,2027-03-06\nB,터파기,A,2027-03-08,2027-03-10\n"
    fid = put(session, text.encode(), "기간_없는_공정.csv", "table")
    llm.push(csv_plan(duration_col=None), no_proposals())
    r = await confirmed_import(ctx, llm, importing(fid))
    assert r.ok, r.error
    assert len(llm.bodies) == 3  # 확인의 판단 두 번 + 제안 한 번 — 날짜에서 기간을 셌으니 추정하지 않는다
    draft = get_draft(session, r.output["draft"]["draft_id"])
    assert {a["id"]: a["od"] for a in draft.schedule_json["activities"]} == {"A": 5, "B": 3}
    assert {"label": "기간", "value": "작업 2개의 기간은 파일의 시작~종료 날짜에서 근무일로 셌습니다",
            "source": "파일 날짜"} in draft.assumptions_json
    assert r.output["dates"]["differ"] == 0


async def test_column_names_with_angle_brackets_are_mapped_back(ctx, events, llm, session):
    """리뷰 이월 2: 「기간<일>」 열은 판단 글에 「기간‹일›」로 보이고 그 이름으로 돌아온다 — 진짜 머리 이름으로 되돌려 쓴다."""
    text = "ID,작업,기간<일>,선행\nA,울타리,5,\nB,터파기,3,A\n"
    fid = put(session, text.encode(), "꺾쇠_공정.csv", "table")
    llm.push(reply({"is_schedule": True, "reason": "공정표"}),
             csv_plan(duration_col="기간‹일›", start_col=None, finish_col=None))
    r = await call("schedule.import", {"file_id": fid}, ctx)
    assert r.ok, r.error
    assert "기간‹일›" in user_text(llm, 1) and "기간<일>" not in user_text(llm, 1)
    card = next(e.data for e in events if e.type == "card")
    assert card["columns"]["duration_col"] == "기간<일>" and "기간<일>" in card["columns_found"]
    assert (card["missing"], card["blank_rows"]) == ([], 0)


# ---- 고침 1회차: settle 알림 · 쉬는 날 원본 날짜 · 대조 못 함 ----

OFF_DAY_NOTE = ("원본 날짜가 쉬는 날인 작업이 1개 있습니다(예: 가설 울타리). 이 프로젝트 달력의 근무일로 옮겨 견주었습니다 — "
                "원본이 다른 달력(예: 주 6일)을 쓴다면 달력 설정을 확인해 주세요.")


# 까닭: F2 — 날짜가 기간보다 앞선다: B 의 기간 3 은 날짜(근무일 4)를 따라 차이 줄이 없어지고 「맞지 않는 작업」 알림이 붙는다
async def test_off_day_file_dates_are_compared_on_workdays(ctx, events, llm, session):
    """주 5일 달력: A 는 토요일 시작·일요일 종료 — 근무일로 맞추면 계산과 같아 차이 줄이 아니고 알림 한 줄. B 는 기간 칸(3)이
    날짜(근무일 4)와 맞지 않아 날짜를 따른다 — 차이 줄 없이 「맞지 않는 작업」 알림."""
    text = ("ID,작업,기간,선행,시작,종료\n"
            "A,가설 울타리,,,2027-03-06,2027-03-14\n"
            "B,터파기,3,A,2027-03-15,2027-03-18\n")
    fid = put(session, text.encode(), "주5일_공정.csv", "table")
    llm.push(csv_plan(), no_proposals())
    r = await confirmed_import(ctx, llm, importing(fid, domain="general"))
    assert r.ok, r.error
    dates = r.output["dates"]
    assert (dates["compared"], dates["differ"]) == (4, 0) and dates["items"] == []
    assert result_card_of(events)["notes"] == ["원본 날짜와 같습니다(날짜 4개 대조)", OFF_DAY_NOTE, schedule_import.DATES_WIN.format(1)]
    assert r.output["notes"] == ["원본 날짜와 같습니다(날짜 4개 대조)", OFF_DAY_NOTE, NONE_PROPOSED, schedule_import.DATES_WIN.format(1)]


async def test_settle_notes_reach_the_result_card(ctx, events, llm, session):
    """가져올 때 settle 이 비운 칸의 알림(근무일 없음)이 결과 카드에 실린다."""
    text = "ID,작업,기간,선행,시작,종료\nA,울타리,5,,,\nB,터파기,,A,2027-03-07,2027-03-07\n"  # B: 일요일 하루
    fid = put(session, text.encode(), "일요일_공정.csv", "table")
    llm.push(csv_plan(), estimate(est("B", 2)))
    r = await confirmed_import(ctx, llm, importing(fid))
    assert r.ok, r.error
    assert "3행 시작~종료에 근무일이 없어 기간을 추정합니다" in result_card_of(events)["notes"]


# 까닭: 최종 검토 I1 — A(기간 5, 3/2 화~3/6 토)는 근무일 4 이지만 달력일 5 와 같아 「맞지 않는 작업」 알림이 붙지 않는다
async def test_check_card_shows_settle_notes(ctx, events, llm, session):
    """확인 카드의 알림은 settle 뒤 알림(기본 분야 달력) — 한 행이면 묶지 않고 그대로."""
    text = "ID,작업,기간,선행,시작,종료\nA,울타리,5,,2027-03-02,2027-03-06\nB,터파기,,A,2027-03-06,2027-03-07\n"
    fid = put(session, text.encode(), "주말_공정.csv", "table")
    llm.push(reply({"is_schedule": True, "reason": "공정표"}), csv_plan())
    r = await call("schedule.import", {"file_id": fid}, ctx)
    assert r.ok, r.error
    card = next(e.data for e in events if e.type == "card")
    assert card["notes"] == ["3행 시작~종료에 근무일이 없어 기간을 추정합니다"] and card["blank_rows"] == 1


async def test_unrunnable_draft_says_dates_were_not_compared(ctx, events, llm, session, monkeypatch):
    """대조 계산이 ScheduleError 면 「날짜 없는 파일」과 구분되게 알림 한 줄."""
    def broken(*args):
        raise ScheduleError("no_workdays", {})

    monkeypatch.setattr(import_tool, "run_schedule", broken)
    fid = put(session, DATED_CSV.encode(), "기초_공정_날짜.csv", "table")
    llm.push(csv_plan(), no_proposals())
    r = await confirmed_import(ctx, llm, importing(fid))
    assert r.ok, r.error
    assert r.output["dates"] is None
    assert result_card_of(events)["notes"] == ["원본 날짜와 견주지 못했습니다"]
    assert r.output["notes"] == ["원본 날짜와 견주지 못했습니다", NONE_PROPOSED]


def test_off_day_note_example_name_is_one_short_line():
    """Task 5 리뷰 이월 2: 쉬는 날 알림의 예시 작업 이름은 파일(판독이면 LLM)에서 온 글이다 — 줄바꿈은 한 칸으로 접고
    30자에서 「…」로 줄인다."""
    name = "가설 울타리\r\n설치(북측·동측 경계 전 구간, 높이 3m 강판 울타리)"
    sunday = date(2027, 3, 7)
    rows = schedule_import.ImportedRows(
        "공정.png", (schedule_import.ImportedRow(1, "A", name, "0", 1, (), sunday, sunday),),
        ({"code": "0", "name": "공정.png", "parent": None},))
    schedule = Schedule(start=date(2027, 3, 2), calendar=schedule_import.calendar_of("construction"),
                        wbs=(WbsNode("0", "공정.png", None),), activities=(Activity("A", name, "task", "0", 1),),
                        relations=())
    _, lines = import_tool._compared(rows, schedule, [])
    assert lines[-1].startswith("원본 날짜가 쉬는 날인 작업이 1개 있습니다(예: 가설 울타리 설치(북측·동측 경계 전 구간, 높이 3m…). ")
