"""가져오기의 주 근무일 질문(고침 D′): 확인 턴에 파일 카드와 함께 「주 5일/6일/7일」 질문 카드가 나온다(추천 = 파일 날짜의
요일, 까닭 한 줄). 답은 코드가 대화의 카드 답 글에서 읽어 달력으로 쓴다(모델이 인자로 옮기지 않는다) — 확인·가져오기 두
단계가 같은 값. 답 없이 가져오면 추천값 + 알림 한 줄. 자료는 모두 가상."""

from dataclasses import replace

import pytest

import app.tools.generate as generate_tools
from app.llm.client import LlmClient
from app.store import chats
from app.store.drafts import get_draft
from app.store.tables import FileRow, ImportReading
from app.tools.generate import import_schedule as import_tool
from app.tools.registry import call
from tests.gen_doubles import reply
from tests.import_files import no_proposals
from tests.llm_doubles import add_connection
from tests.loop_doubles import ScriptedLlm
from tests.tools.test_import_tool import csv_plan, importing, put

# 월~금 날짜뿐인 건설 표: 추천 주 5일(건설 기본은 주 6일)
WEEKDAYS_CSV = "ID,작업,기간,선행,시작,종료\nA,울타리,5,,2027-03-02,2027-03-08\nB,터파기,3,A,2027-03-09,2027-03-11\n"
QUESTION = "「{}」 파일의 일정은 한 주에 며칠 일하나요?"  # 사용자에게는 파일 이름(번호는 보이지 않는다 — 검토 Minor)
NAME = "평일_공정.csv"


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


def cards(events, kind: str) -> list[dict]:
    return [e.data for e in events if e.type == "card" and e.data.get("kind") == kind]


async def check(cx, llm, fid: int, events: list):
    """확인 한 번. 루프가 하듯 도구가 낸 사건(카드)을 대화에 남긴다 — 답 읽기는 그 파일의 질문 카드 뒤의 답만 본다."""
    llm.push(reply({"is_schedule": True, "reason": "공정표"}), csv_plan())
    before = len(events)
    r = await call("schedule.import", {"file_id": fid}, cx)
    assert r.ok, r.error
    for e in events[before:]:
        chats.add_message(cx.session, cx.chat_session_id, "event", {"type": e.type, "data": e.data})
    cx.session.commit()
    return r


def answer(session, cx, text: str, name: str = NAME) -> None:
    chats.add_message(session, cx.chat_session_id, "user",
                      {"kind": "text", "text": f"카드 질문에 답합니다.\n- {QUESTION.format(name)}: {text}"})
    session.commit()


def payload(session, rid: int) -> dict:
    session.expire_all()
    return session.get(ImportReading, rid).payload_json


async def test_the_check_turn_asks_the_week_with_a_recommendation(cx, events, llm, session):
    fid = put(session, WEEKDAYS_CSV.encode(), "평일_공정.csv", "table")
    r = await check(cx, llm, fid, events)
    [card] = cards(events, "mini_questions")
    [q] = card["questions"]
    assert (q["id"], q["question"], q["allow_free"]) == (f"import_week_{fid}", QUESTION.format(NAME), False)
    assert f"#{fid}" not in q["question"]
    assert q["why"].startswith("원본 날짜가 모두 월~금이라 주 5일을 권합니다 — 이 분야의 기본은")  # 확인 카드의 기본 분야
    assert [(o["label"], o["recommended"]) for o in q["options"]] == [("주 5일", True), ("주 6일", False), ("주 7일", False)]
    assert q["assumption"] == "추천값 주 5일로 가져옵니다"
    assert [e.data["kind"] for e in events if e.type == "card"] == ["schedule_file", "mini_questions"]  # 파일 카드가 먼저
    assert payload(session, r.output["reading_id"])["days_per_week"] == 5


async def test_an_answer_of_six_days_is_used_by_the_check_and_the_import(cx, events, llm, session):
    fid = put(session, WEEKDAYS_CSV.encode(), "평일_공정.csv", "table")
    await check(cx, llm, fid, events)
    answer(session, cx, "주 6일")
    events.clear()
    r = await check(cx, llm, fid, events)  # 답을 받은 뒤의 다시 확인 — 이미 답했으니 다시 묻지 않는다
    assert cards(events, "mini_questions") == [] and payload(session, r.output["reading_id"])["days_per_week"] == 6
    llm.push(no_proposals())
    done = await call("schedule.import", importing(fid, reading_id=r.output["reading_id"]), cx)
    assert done.ok, done.error
    draft = get_draft(session, done.output["draft"]["draft_id"])
    assert draft.schedule_json["calendar"]["days_per_week"] == 6
    assert not any(n.startswith("달력:") for n in done.output["notes"])


async def test_an_answer_after_the_check_is_used_by_the_import_without_another_check(cx, events, llm, session):
    """검토 I4: 실제 흐름 「확인 → 카드로 답(다시 확인 없이) → [가져오기]」. 읽기에는 확인 때의 추천값 5 가 있어도 가져오기는
    답한 6 을 쓰고 「답하지 않음」 알림이 없다. 확인 카드의 숫자는 추천값 달력으로 센 그대로 남는다(받아들인 성질)."""
    fid = put(session, WEEKDAYS_CSV.encode(), NAME, "table")
    r = await check(cx, llm, fid, events)
    assert payload(session, r.output["reading_id"])["days_per_week"] == 5
    answer(session, cx, "주 6일")
    llm.push(no_proposals())
    done = await call("schedule.import", importing(fid, reading_id=r.output["reading_id"]), cx)
    assert done.ok, done.error
    assert get_draft(session, done.output["draft"]["draft_id"]).schedule_json["calendar"]["days_per_week"] == 6
    assert not any(n.startswith(("달력:", "주 근무일")) for n in done.output["notes"])


async def test_importing_without_an_answer_uses_the_recommendation_and_says_so(cx, events, llm, session):
    fid = put(session, WEEKDAYS_CSV.encode(), "평일_공정.csv", "table")
    r = await check(cx, llm, fid, events)
    llm.push(no_proposals())
    done = await call("schedule.import", importing(fid, reading_id=r.output["reading_id"]), cx)
    assert done.ok, done.error
    draft = get_draft(session, done.output["draft"]["draft_id"])
    assert draft.schedule_json["calendar"]["days_per_week"] == 5
    assert "달력: 주 5일(추천값 — 답하지 않음)" in done.output["notes"]
    assert "달력: 주 5일(추천값 — 답하지 않음)" in cards(events, "generation_result")[0]["notes"]


async def test_answers_of_two_files_do_not_mix_even_with_the_same_name(cx, events, llm, session):
    """파일 번호를 보이지 않아도 답이 섞이지 않는다: 답은 그 파일의 질문 카드 뒤, 같은 글의 다른 파일 카드 앞의 것만."""
    first = put(session, WEEKDAYS_CSV.encode(), NAME, "table")
    second = put(session, (WEEKDAYS_CSV + "C,되메우기,2,B,2027-03-12,2027-03-15\n").encode(), NAME, "table")
    other = put(session, (WEEKDAYS_CSV + "D,정리,1,B,2027-03-12,2027-03-12\n").encode(), "다른_공정.csv", "table")
    await check(cx, llm, first, events)
    answer(session, cx, "주 7일")
    await check(cx, llm, second, events)
    answer(session, cx, "주 6일")
    row = {i: session.get(FileRow, i) for i in (first, second, other)}
    assert import_tool.week_answered(cx, row[first]).days == 7 and import_tool.week_answered(cx, row[second]).days == 6
    assert import_tool.week_answered(cx, row[other]).text is None  # 묻지 않은 파일


async def test_a_reading_from_before_the_question_imports_the_domain_calendar_quietly(cx, events, llm, session):
    """배포 전에 받은 읽기(질문을 한 적 없음 — 읽기에 days_per_week 가 없다)는 분야 기본 달력으로, 「답하지 않음」 알림 없이."""
    fid = put(session, WEEKDAYS_CSV.encode(), NAME, "table")
    llm.push(reply({"is_schedule": True, "reason": "공정표"}), csv_plan())
    r = await call("schedule.import", {"file_id": fid}, cx)  # 질문 카드를 대화에 남기지 않는다(묻지 않은 것과 같다)
    stored = session.get(ImportReading, r.output["reading_id"])
    stored.payload_json = {k: v for k, v in stored.payload_json.items() if k != "days_per_week"}
    session.commit()
    llm.push(no_proposals())
    done = await call("schedule.import", importing(fid, reading_id=r.output["reading_id"]), cx)
    assert done.ok, done.error
    assert get_draft(session, done.output["draft"]["draft_id"]).schedule_json["calendar"]["days_per_week"] == 6
    assert not any(n.startswith(("달력:", "주 근무일")) for n in done.output["notes"])


async def test_an_unreadable_answer_imports_the_recommendation_and_says_so(cx, events, llm, session):
    """검토 I1: 옛 카드·손으로 친 글 「주 5일이 아니라 6일」은 5 로 읽지 않는다 — 추천값으로 가져오고 알린다."""
    fid = put(session, WEEKDAYS_CSV.encode(), "평일_공정.csv", "table")
    r = await check(cx, llm, fid, events)
    answer(session, cx, "주 5일이 아니라 6일")
    llm.push(no_proposals())
    done = await call("schedule.import", importing(fid, reading_id=r.output["reading_id"]), cx)
    assert done.ok, done.error
    assert get_draft(session, done.output["draft"]["draft_id"]).schedule_json["calendar"]["days_per_week"] == 5
    assert "주 근무일 답을 읽지 못해 주 5일(추천값)로 했습니다 — 바꾸려면 말씀해 주세요" in done.output["notes"]
