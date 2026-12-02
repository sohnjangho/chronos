"""기준일 문(gates.actual_refusal): 실적 입력이 일정의 기준일을 옮기는 것은 이번 턴의 사용자 글이 기준일을 말했을 때만
(전체 흐름 r1 결함 4). 실적 안내(actuals)는 「시작했」·「끝났」 말에도 붙는다."""

import json
from dataclasses import replace
from datetime import date

import pytest
from sqlalchemy import select

from app.agent import context
from app.agent.context import UiContext
from app.agent.loop import run_turn
from app.llm.client import LlmClient
from app.store import chats
from app.store.schedules import load
from app.store.tables import User
from app.tools import registry
from tests.llm_doubles import add_connection
from tests.loop_doubles import ScriptedLlm, calls, reply
from tests.schedules import make, store, task

NO_UI = UiContext(None, None, None)
START = {"activity_id": "A", "actual_start": "2027-03-29", "data_date": "2027-03-29"}


@pytest.fixture(autouse=True)
def all_tools():
    registry.load_all()


@pytest.fixture
def turn(session):
    """turn(대본 LLM, 글, 일정 id) → 턴의 사건 목록(스케줄표 창을 연 채)."""
    add_connection(session)
    admin = session.scalars(select(User).where(User.login_id == "admin")).one()
    chat = chats.create_chat(session, user_id=admin.id).id

    async def go(llm: ScriptedLlm, text: str, sid: int):
        client = LlmClient(session, transport=llm.transport)
        ui = UiContext("schedule-table", sid, None)
        return [e async for e in run_turn(session, admin, chat, text, ui, llm=client)]

    return go


def stored_at(session, data_date: date | None) -> int:
    """A 20일(2027-03-01 시작, 주 5일). data_date 는 일정의 기준일(None 이면 아직 없음)."""
    return store(session, replace(make([task("A", 20)]), data_date=data_date))


def ends(ev) -> list[dict]:
    return [e.data for e in ev if e.type == "tool_end"]


async def test_moving_the_data_date_without_the_user_saying_so_is_refused(turn, session):
    sid = stored_at(session, date(2027, 3, 8))
    llm = ScriptedLlm([calls("schedule.record_actual", START), reply("기준일을 3월 29일로 옮길까요?")])
    ev = await turn(llm, "터파기가 3월 29일에 시작했어", sid)
    moved = ("기준일을 2027-03-08 에서 2027-03-29 으로 옮기는 것은 사용자가 말했을 때만 합니다 — 「기준일 2027-03-29」처럼 "
             "기준일과 날짜를 함께 말해 달라고 사용자에게 물어보세요(질문지로 묻지 말고 글로)")
    [end] = ends(ev)
    assert (end["ok"], end["error"], end.get("refused")) == (False, moved, True)
    assert json.loads(llm.last_body["messages"][-1]["content"])["error"] == moved
    schedule, _, n = load(session, sid)
    assert (schedule.data_date, n) == (date(2027, 3, 8), 1)


async def test_the_data_date_moves_when_the_user_says_so(turn, session):
    sid = stored_at(session, date(2027, 3, 8))
    llm = ScriptedLlm([calls("schedule.record_actual", START), reply("넣었습니다.")])
    ev = await turn(llm, "기준일 2027-03-29. 터파기가 3월 29일에 시작했어", sid)
    assert [e["ok"] for e in ends(ev)] == [True]
    assert load(session, sid)[0].data_date == date(2027, 3, 29)


async def test_a_schedule_without_a_data_date_takes_the_first_one_as_before(turn, session):
    sid = stored_at(session, None)
    llm = ScriptedLlm([calls("schedule.record_actual", START), reply("넣었습니다.")])
    ev = await turn(llm, "터파기가 3월 29일에 시작했어", sid)
    assert [e["ok"] for e in ends(ev)] == [True]
    assert load(session, sid)[0].data_date == date(2027, 3, 29)


@pytest.mark.parametrize("text", ["터파기가 3월 29일에 시작했어", "기초가 어제 끝났어"])
def test_actuals_guide_is_picked_for_started_and_finished(text):
    """다른 안내가 걸리는 때(지연 기록 창이 열림)에도 실적 안내가 붙는다 — 아무것도 안 걸리면 전부 붙으므로 그때는 보지 않는다."""
    # 마일스톤 위젯 Task 8(preflight 20): 마일스톤 창이 없어져 그 id 는 안내를 고르지 않는다 — 창 하나로 다른 안내가 걸리는 지연 기록 창으로.
    assert "actuals" in context.select_guides(text, UiContext("delays", 1, None), has_files=False)
