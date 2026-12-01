"""가져오기의 주 근무일이 표 확인 밖의 길에서도 진짜 코드로 돈다(고침 D′ 검토 I4): 그림 판독 · 시작 연·월 답 · 낡은 읽기
다시 확인 · 예전 열 대응. 다른 가져오기 시험은 「분야 기본값으로 답함」 도우미로 이 코드를 바꿔 끼우므로 여기서는 쓰지 않는다.
루프가 하듯 도구가 낸 카드를 대화에 남기고, 사용자의 카드 답 글을 대화에 넣는다. 자료는 모두 가상."""

from dataclasses import replace

import pytest

import app.tools.generate as generate_tools
from app.llm.client import LlmClient
from app.store import chats
from app.store.drafts import get_draft
from app.store.tables import FileRow
from app.tools.generate import import_schedule as import_tool
from app.tools.registry import call
from tests.import_files import no_proposals, put_data, put_fixture
from tests.llm_doubles import add_connection
from tests.loop_doubles import ScriptedLlm
from tests.tools.test_import_flow import (
    COLS,
    CSV_COLS,
    PRED_CSV,
    RECHECKED,
    detect,
    est,
    estimate,
    importing,
    mapped,
    no_year,
    read_answer,
)


@pytest.fixture
def llm() -> ScriptedLlm:
    return ScriptedLlm()


@pytest.fixture(autouse=True)
def fake_llm(session, llm, monkeypatch):
    add_connection(session)
    monkeypatch.setattr(generate_tools, "client_for", lambda ctx: LlmClient(ctx.session, transport=llm.transport))


@pytest.fixture
def cx(ctx, session):
    chat = chats.create_chat(session, user_id=ctx.user.id)
    session.commit()
    return replace(ctx, chat_session_id=chat.id)


async def run(cx, events: list, args: dict):
    """도구 한 번 + 낸 사건을 대화에 남긴다(루프처럼)."""
    before = len(events)
    r = await call("schedule.import", args, cx)
    for e in events[before:]:
        chats.add_message(cx.session, cx.chat_session_id, "event", {"type": e.type, "data": e.data})
    cx.session.commit()
    return r


def week_cards(events) -> list[dict]:
    return [q for e in events if e.type == "card" and e.data.get("kind") == "mini_questions" for q in e.data["questions"]
            if q["id"].startswith("import_week_")]


def answer(session, cx, fid: int, text: str) -> None:
    question = import_tool._week_question(session.get(FileRow, fid))
    chats.add_message(session, cx.chat_session_id, "user",
                      {"kind": "text", "text": f"카드 질문에 답합니다.\n- {question}: {text}"})
    session.commit()


def calendar_of(session, out: dict) -> int:
    return get_draft(session, out["draft"]["draft_id"]).schedule_json["calendar"]["days_per_week"]


async def test_picture_check_asks_and_the_import_uses_the_answer(cx, events, llm, session):
    fid = put_fixture(session, "photo_schedule.png")
    llm.push(read_answer())
    r = await run(cx, events, {"file_id": fid})
    assert r.ok, r.error
    assert len(week_cards(events)) == 1
    answer(session, cx, fid, "주 7일")
    llm.push(no_proposals())
    done = await run(cx, events, importing(fid, reading_id=r.output["reading_id"]))
    assert done.ok, done.error
    assert calendar_of(session, done.output) == 7 and not any(n.startswith("달력:") for n in done.output["notes"])


async def test_the_start_month_answer_card_asks_the_week_too(cx, events, llm, session):
    fid = put_fixture(session, "gantt_bars.xlsx")
    llm.push(no_year(), mapped("gantt_bars"))
    asked = await run(cx, events, {"file_id": fid})
    assert asked.output["step"] == "asked" and week_cards(events) == []  # 연·월을 먼저 묻는다
    rid = asked.output["reading_id"]
    r = await run(cx, events, {"file_id": fid, "reading_id": rid, "timeline_start": "2027-03-01"})
    assert r.ok, r.error
    assert len(week_cards(events)) == 1
    answer(session, cx, fid, "주 5일")
    llm.push(estimate(est("5", 3)), no_proposals())
    done = await run(cx, events, importing(fid, reading_id=rid))
    assert done.ok, done.error
    assert calendar_of(session, done.output) == 5


async def test_a_stale_reading_recheck_asks_the_week(cx, events, llm, session):
    fid = put_fixture(session, "titled.xlsx")
    llm.push(detect("titled"), mapped("titled"))
    first = await run(cx, events, {"file_id": fid})
    llm.push(detect("titled"), mapped("titled"))
    again = await run(cx, events, importing(fid, reading_id=first.output["reading_id"] + 100))
    assert again.ok and again.output["notes"][0] == RECHECKED and again.output["step"] == "checked"
    assert len(week_cards(events)) == 2  # 처음 확인과 다시 확인 모두 — 아직 답이 없다


async def test_the_old_columns_path_keeps_the_domain_calendar_quietly(cx, events, llm, session):
    """예전 열 대응 길(읽기 없음 — 질문을 한 적 없다): 분야 기본 달력, 「답하지 않음」 알림 없음."""
    text = PRED_CSV.replace("B,터파기,,A", "B,터파기,4,A").replace('D,지하 방수,,"B', 'D,지하 방수,2,"B')
    fid = put_data(session, text.encode(), "기초_공정_완성.csv")
    llm.push(no_proposals())
    columns = {**dict.fromkeys(COLS), **CSV_COLS, "start_constraint": False, "finish_constraint": False}
    done = await run(cx, events, importing(fid, columns=columns))
    assert done.ok, done.error
    assert done.output["reading_id"] is None
    assert calendar_of(session, done.output) == 6 and not any(n.startswith("달력:") for n in done.output["notes"])
