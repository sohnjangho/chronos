"""실측 파일 둘(real_form.xlsx · real_photo.png)을 도구 schedule.import 로 확인 → 가져오기(Task 4): 확인 단계가 코드가 못 읽은
날짜·기간 칸을 LLM 에 한 번 묻고(검증을 통과한 값만 — 읽기의 cells 에 둔다), 가져올 때는 그 값을 다시 검증만 한다(LLM 없음).
수용 기준: 엑셀 21+4 · 사진 9+1 · 원본 대조 differ 0 · 묶음 5개 WBS. 「원본 날짜를 읽지 못한 작업」 수(F5)도 여기서 본다.

판단·판독·해석은 가짜 LLM(ScriptedLlm) 대본이고 날짜·수는 코드가 센다.
"""

import re
from datetime import date

import httpx
import pytest
from sqlalchemy.orm.attributes import flag_modified

import app.tools.generate as generate_tools
from app.core.model import Constraint
from app.files import schedule_cells
from app.files.schedule_cells import CELLS_FAILED
from app.files.schedule_import import FIRST_ROW, ImportedRow, ImportedRows, Plan
from app.llm.client import LlmClient, LlmNotReady
from app.store.drafts import get_draft, review_of
from app.store.schedules import from_json, run
from app.store.tables import ImportReading
from app.tools.generate import import_schedule as import_tool
from app.tools.registry import call
from tests.gen_doubles import reply, user_text
from tests.import_files import (
    LAYOUTS,
    PLANS,
    REAL_LAYOUT,
    REAL_PLAN,
    answer_domain_week,
    no_proposals,
    put_data,
    put_fixture,
    real_photo_rows,
    truth,
)
from tests.llm_doubles import add_connection
from tests.loop_doubles import ScriptedLlm

COLS = ("id_col", "name_col", "wbs_col", "duration_col", "pred_col", "start_col", "finish_col", "resource_col")
ANSWER = truth("real_form")
_ISO_CELL = re.compile(r"\d{4}-\d{2}-\d{2}")  # 코드가 읽는 날짜 칸(날짜 칸 · YYYY-MM-DD 글) — 나머지(3/6·27.03.10)는 못 읽는다


def _line(t: dict) -> int:
    """정답 작업의 파일 행: 머리 6줄 + 자기 묶음까지의 묶음 제목 줄 + 작업 차례."""
    return 6 + ANSWER["groups"].index(t["group"]) + 1 + t["no"]


TRUTH_CELLS = [{"line": _line(t), "field": field, "value": t[key]} for t in ANSWER["tasks"]
               for field, cell, key in (("start", "start_cell", "start"), ("finish", "end_cell", "end"))
               if not _ISO_CELL.match(t[cell])]  # 정답으로 채운 25칸
NO_START = [str(t["no"]) for t in ANSWER["tasks"] if not _ISO_CELL.match(t["start_cell"])]  # 시작 칸을 못 읽는 작업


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


def detect(layout: dict) -> dict:
    return reply({"is_schedule": True, "reason": "작업명·기간·일정 열이 있는 공정표입니다.", "layout": layout})


def mapped(plan) -> dict:
    return reply({**plan.model_dump(include=set(COLS)), "blanks": "estimate", "questions": [],
                  "start_constraint": False, "finish_constraint": False, "reason": "열 이름으로 대응했습니다."})


def mapped_real() -> dict:
    return mapped(REAL_PLAN)


def cells_reply(items: list[dict]) -> dict:
    return reply({"cells": items})


def read_answer(rows: list[dict]) -> dict:
    return reply({"is_schedule": True, "reason": "작업·기간·날짜가 있는 공정표", "notes": [], "rows": rows})


def estimate(*ids: str) -> dict:
    return reply({"activities": [{"id": i, "name": "", "kind": "task", "wbs": "", "od": 1, "tags": [],
                                  "predecessors": []} for i in ids]})


def importing(fid: int, **over) -> dict:
    return {"file_id": fid, "confirmed": True, "domain": "construction", "level": "L2", **over}


def cards(events: list, kind: str) -> list[dict]:
    return [e.data for e in events if e.type == "card" and e.data.get("kind") == kind]


def computed(draft) -> dict:
    """초안을 화면과 같게 계산한 (es, ef) — id 마다."""
    return {i: (r.es, r.ef) for i, r in run(from_json(draft.schedule_json), draft.conditions_json).rows.items()}


async def real_checked(ctx, llm, session, cells: list[dict] | object) -> tuple[int, dict]:
    """실측 엑셀을 확인한다(판단 2 + 칸 해석 1). cells 는 칸 해석 답(목록) 또는 대본에 넣을 응답 그대로."""
    fid = put_fixture(session, "real_form.xlsx")
    llm.push(detect(REAL_LAYOUT.model_dump(mode="json")), mapped_real(),
             cells_reply(cells) if isinstance(cells, list) else cells)
    r = await call("schedule.import", {"file_id": fid}, ctx)
    assert r.ok, r.error
    return fid, r.output


async def test_real_form_card_shows_groups_interpreted_cells_and_skipped_text(ctx, events, llm, session):
    fid = put_fixture(session, "real_form.xlsx")
    llm.push(detect(REAL_LAYOUT.model_dump(mode="json")), mapped_real(), cells_reply(TRUTH_CELLS))
    r = await call("schedule.import", {"file_id": fid}, ctx)
    card = cards(events, "schedule_file")[-1]
    assert r.ok and card["rows"] == 25 and card["blank_rows"] == 0 and len(llm.bodies) == 3
    assert len(TRUTH_CELLS) == 25
    assert card["interpreted"]["count"] == 25 and card["interpreted"]["lines"][0] == "8행 종료일 '3/6' → 2027-03-06"
    assert len(card["interpreted"]["lines"]) == 21 and card["interpreted"]["lines"][-1] == "외 5개"
    assert {"reason": "묶음 제목 줄", "count": 5, "examples": ["1. 가설 및 토공사", "2. 기초 및 골조공사", "3. 마감공사"]} in card["skipped"]
    assert not any("읽지 못해" in n or n.startswith("LLM 이 해석한 칸") for n in card["notes"])
    # 까닭: 최종 검토 I1 — 실측 표의 기간은 달력일 수와 같아 「맞지 않는 작업」이 아니다
    assert not any(n.startswith("기간 칸과 날짜가 맞지 않는 작업") for n in card["notes"])
    assert r.output["notes"][0].startswith("LLM 이 해석한 칸 25개(예: 8행 종료일 '3/6' → 2027-03-06)")
    assert "<file_content>" in user_text(llm, 2) and "27.03.10" in user_text(llm, 2)
    stored = session.get(ImportReading, r.output["reading_id"]).payload_json
    assert stored["cells"] == TRUTH_CELLS  # 검증을 통과한 해석 그대로(파일 차례)


async def test_real_form_imports_with_the_original_dates_and_no_second_interpretation(ctx, events, llm, session):
    fid, out = await real_checked(ctx, llm, session, TRUTH_CELLS)
    llm.push(no_proposals())
    r = await call("schedule.import", importing(fid, reading_id=out["reading_id"]), ctx)
    assert r.ok, r.error
    assert len(llm.bodies) == 4  # 판단 2 + 칸 해석 1 + 제안 1(추정 없음 · 가져올 때 해석 다시 없음)
    assert r.output["dates"] == {"compared": 50, "differ": 0, "items": [], "unread": 0}
    draft = get_draft(session, r.output["draft"]["draft_id"])
    got = computed(draft)
    same = [t["no"] for t in ANSWER["tasks"]
            if tuple(d.isoformat() for d in got[str(t["no"])]) == (t["start"], t["end"])]
    rest = [t for t in ANSWER["tasks"] if t["no"] not in same]
    assert len(same) == 21 and [t["no"] for t in rest] == [9, 14, 20, 24]
    assert all(got[str(t["no"])][1].isoformat() == t["end"] for t in rest)  # 시작만 다음 근무일(원본 시작일이 쉬는 날)
    s = from_json(draft.schedule_json)
    assert [n.name for n in s.wbs] == ANSWER["groups"]  # 묶음 제목 다섯이 WBS(파일 이름 뿌리 없음)
    assert {a.wbs for a in s.activities} == {n.code for n in s.wbs}
    assert len(s.activities) == 25 and s.relations == ()
    start = {str(t["no"]): date.fromisoformat(t["start"]) for t in ANSWER["tasks"]}
    assert all(a.constraint == Constraint("SNET", start[a.id]) for a in s.activities)
    assert len(review_of(draft)["import"]["interpreted"]) == 19
    assert [a["source"] for a in r.output["draft"]["assumptions"]].count("LLM 해석") == 1
    notes = r.output["notes"]  # 대조 줄 · 제안 줄 바로 뒤가 읽기 알림의 맨 앞(해석한 칸)
    assert notes[notes.index(import_tool.NONE_PROPOSED) + 1].startswith("LLM 이 해석한 칸 25개(예: 8행 종료일 '3/6' → 2027-03-06)")
    assert any(n.startswith("LLM 이 해석한 칸 25개") for n in cards(events, "generation_result")[-1]["notes"])


async def test_real_form_without_an_interpretation_counts_the_unread_tasks(ctx, events, llm, session):
    fid, out = await real_checked(ctx, llm, session, [])
    card = cards(events, "schedule_file")[-1]
    assert "interpreted" not in card and any("읽지 못해 비웠습니다" in n for n in card["notes"])
    assert not any(n.startswith("LLM 이 해석한 칸") for n in out["notes"])
    llm.push(estimate(*NO_START), no_proposals())
    r = await call("schedule.import", importing(fid, reading_id=out["reading_id"]), ctx)
    assert r.ok, r.error
    assert r.output["dates"]["unread"] == 19 and len(llm.bodies) == 5
    notes = r.output["notes"]
    at = next(k for k, n in enumerate(notes) if n.startswith(("원본과 날짜가 다른 작업", "원본 날짜와 같습니다")))
    assert notes[at + 1] == import_tool.UNREAD_DATES.format(19)
    assert import_tool.UNREAD_DATES.format(19) in cards(events, "generation_result")[-1]["notes"]


async def test_failed_interpretation_still_shows_the_card(ctx, events, llm, session):
    _, out = await real_checked(ctx, llm, session, httpx.Response(500))
    card = cards(events, "schedule_file")[-1]
    assert CELLS_FAILED in card["notes"] and "interpreted" not in card and len(llm.bodies) == 3
    assert CELLS_FAILED in out["notes"]


async def test_llm_not_ready_for_the_cells_still_shows_the_card(ctx, events, llm, session, monkeypatch):
    """칸 해석을 부를 때 LLM 이 준비되지 않았으면(LlmNotReady — interpret 는 잡지 않는다) 해석 없이 비운 채 카드를 낸다."""
    async def not_ready(*args, **kwargs):
        raise LlmNotReady("no_connection")
    monkeypatch.setattr(schedule_cells, "interpret", not_ready)
    fid = put_fixture(session, "real_form.xlsx")
    llm.push(detect(REAL_LAYOUT.model_dump(mode="json")), mapped_real())
    r = await call("schedule.import", {"file_id": fid}, ctx)
    assert r.ok, r.error
    card = cards(events, "schedule_file")[-1]
    assert "interpreted" not in card and CELLS_FAILED in card["notes"]
    assert any("읽지 못해 비웠습니다" in n for n in card["notes"])
    assert session.get(ImportReading, r.output["reading_id"]).payload_json["cells"] == []


async def test_stored_cells_are_revalidated_at_import(ctx, llm, session):
    fid, out = await real_checked(ctx, llm, session, TRUTH_CELLS)
    stored = session.get(ImportReading, out["reading_id"])
    stored.payload_json["cells"] = [{"line": 8, "field": "finish", "value": "2099-01-01"} if (c["line"], c["field"]) == (8, "finish")
                                    else c for c in stored.payload_json["cells"]]
    flag_modified(stored, "payload_json")
    session.commit()
    llm.push(no_proposals())
    r = await call("schedule.import", importing(fid, reading_id=out["reading_id"]), ctx)
    assert r.ok, r.error
    assert len(llm.bodies) == 4  # 가져올 때 LLM 에 다시 묻지 않는다(검증만)
    assert (r.output["dates"]["compared"], r.output["dates"]["unread"]) == (49, 1)  # 1번 작업의 종료 칸은 비었다
    notes = r.output["notes"]
    assert notes[notes.index(import_tool.NONE_PROPOSED) + 1].startswith("LLM 이 해석한 칸 24개")


MISFIT_CSV = "ID,작업,기간,선행,시작,종료\nA,울타리,5,,2027-03-02,3/6\nB,터파기,3,,2027-03-08,3/20\n"
MISFIT_CELLS = [{"line": 2, "field": "finish", "value": "2027-03-06"}, {"line": 3, "field": "finish", "value": "2027-03-20"}]
MISFIT_PLAN = Plan(id_col="ID", name_col="작업", duration_col="기간", pred_col="선행", start_col="시작", finish_col="종료")


async def test_check_card_lists_only_the_interpretations_it_uses(ctx, events, llm, session):
    """최종 검토 M1: 확인 카드의 해석 묶음·도구 결과의 해석 줄은 settle 뒤(기본 분야 달력) 값 — 기간과 맞지 않아 쓰지 않은 B 의
    「3/20」은 「해석한 칸」에 없고 「쓰지 않았습니다」로만 보인다. 읽기에 두는 cells 는 settle 전 그대로(가져올 때 다시 거른다)."""
    fid = put_data(session, MISFIT_CSV.encode(), "해석_공정.csv")
    llm.push(detect(FIRST_ROW.model_dump(mode="json")), mapped(MISFIT_PLAN), cells_reply(MISFIT_CELLS))
    r = await call("schedule.import", {"file_id": fid}, ctx)
    assert r.ok, r.error
    card = cards(events, "schedule_file")[-1]
    assert card["interpreted"] == {"count": 1, "lines": ["2행 종료일 '3/6' → 2027-03-06"]}
    assert "3행 종료일 해석 '3/20' — 기간 칸과 맞지 않아 쓰지 않았습니다" in card["notes"]
    assert r.output["notes"][0] == "LLM 이 해석한 칸 1개(예: 2행 종료일 '3/6' → 2027-03-06) — 확인 카드의 값을 확인하세요"
    assert session.get(ImportReading, r.output["reading_id"]).payload_json["cells"] == MISFIT_CELLS


async def test_interpreted_date_dropped_at_import_shows_the_real_count_and_why(ctx, events, llm, session):
    """가져올 때 기간과 맞지 않아 버린 칸만큼 결과의 수가 줄고, 결과 카드에 그 까닭(기간 칸과 맞지 않아 쓰지 않았습니다)이
    보인다. B 의 「3/20」은 칸 글·범위로는 맞지만 기간 3일과 맞지 않는다."""
    fid = put_data(session, MISFIT_CSV.encode(), "해석_공정.csv")
    llm.push(detect(FIRST_ROW.model_dump(mode="json")), mapped(MISFIT_PLAN), cells_reply(MISFIT_CELLS))
    out = (await call("schedule.import", {"file_id": fid}, ctx)).output
    # 까닭: 최종 검토 M1 — 확인 카드의 해석 수도 settle 뒤 값(기본 분야 달력에서도 B 는 맞지 않는다)
    assert cards(events, "schedule_file")[-1]["interpreted"]["count"] == 1
    llm.push(no_proposals())
    r = await call("schedule.import", importing(fid, reading_id=out["reading_id"]), ctx)
    assert r.ok, r.error
    dropped = "3행 종료일 해석 '3/20' — 기간 칸과 맞지 않아 쓰지 않았습니다"
    result = cards(events, "generation_result")[-1]["notes"]
    assert "LLM 이 해석한 칸 1개(예: 2행 종료일 '3/6' → 2027-03-06) — 확인 카드의 값을 확인하세요" in result
    assert dropped in result and r.output["dates"]["unread"] == 1
    assert import_tool.UNREAD_DATES.format(1) in result


@pytest.mark.parametrize(("mine", "source"), [("A", "파일(LLM 해석 포함)"), ("B", "파일")])
def test_start_date_fact_says_when_the_earliest_start_was_interpreted(mine, source):
    """최종 검토 M3: 착공일(가장 이른 시작일)이 LLM 이 해석한 시작일이면 출처 글이 그것을 말한다."""
    rows = ImportedRows("공정.csv", tuple(
        ImportedRow(k, i, f"작업 {i}", "0", 3, (), date(2027, 3, d), date(2027, 3, d + 2),
                    interpreted=("start",) if i == mine else ())
        for k, (i, d) in enumerate((("A", 2), ("B", 8)), start=2)), ({"code": "0", "name": "공정.csv", "parent": None},))
    facts = import_tool._facts(rows, import_tool.ImportIn(file_id=1))
    assert facts[1] == {"label": "착공일", "value": "2027-03-02", "source": source}


async def test_reading_without_cells_imports_as_before(ctx, llm, session):
    """cells 칸이 없는 옛 읽기는 지금 동작 그대로 가져온다."""
    fid = put_fixture(session, "titled.xlsx")
    llm.push(detect(LAYOUTS["titled"].model_dump(mode="json")), mapped(PLANS["titled"]))
    out = (await call("schedule.import", {"file_id": fid}, ctx)).output
    stored = session.get(ImportReading, out["reading_id"])
    assert stored.payload_json.pop("cells") == []
    flag_modified(stored, "payload_json")
    session.commit()
    llm.push(no_proposals())
    r = await call("schedule.import", importing(fid, reading_id=out["reading_id"]), ctx)
    assert r.ok, r.error
    assert r.output["dates"]["differ"] == 0 and r.output["dates"]["unread"] == 0 and len(llm.bodies) == 3


async def test_real_photo_imports_with_the_original_dates(ctx, events, llm, session):
    fid = put_fixture(session, "real_photo.png")
    llm.push(read_answer(real_photo_rows()))  # 실측 판독 = 정답(기간은 달력일), duration_basis 칸 없음
    out = (await call("schedule.import", {"file_id": fid}, ctx)).output
    llm.push(no_proposals())
    r = await call("schedule.import", importing(fid, reading_id=out["reading_id"]), ctx)
    assert r.ok, r.error
    assert len(llm.bodies) == 2
    assert r.output["dates"] == {"compared": 20, "differ": 0, "items": [], "unread": 0}
    answer = truth("real_photo")
    got = computed(get_draft(session, r.output["draft"]["draft_id"]))
    same = [t["no"] for t in answer["tasks"]
            if tuple(d.isoformat() for d in got[str(t["no"])]) == (t["start"], t["end"])]
    rest = [t for t in answer["tasks"] if t["no"] not in same]
    assert len(same) == 9 and [t["no"] for t in rest] == [6]
    assert got["6"][1].isoformat() == rest[0]["end"] and got["6"][0].isoformat() != rest[0]["start"]  # 시작만 다음 근무일
    # 까닭: 최종 검토 I1 — 판독한 기간은 달력일 수와 같아 「맞지 않는 작업」이 아니다
    assert not any(n.startswith("기간 칸과 날짜가 맞지 않는 작업") for n in r.output["notes"])
