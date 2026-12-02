"""⑯ 날씨(weather_notes): 이 일정에 붙은 날씨 근거(평년 통계, mode weather)를 근거 목록 API 와 같은 함수(list_evidence)의 줄에서 그대로.
예보 줄(검색 글이 「3일 예보」로 끝남)은 빼고 새것부터 5건. 기상청을 부르지 않는다 — 저장된 글만 읽는다.
"""

import inspect
import socket

import pytest
from sqlalchemy import event, select

from app.llm.search import SearchHit
from app.points import risk
from app.programs.evidence import service as evidence_service
from app.programs.reports import bindings, learn_outline, registry
from app.programs.reports.bindings import weather_notes
from app.store import evidence as store
from app.store.evidence import WEATHER_MODE
from app.store.tables import User
from app.tools.data import weather
from tests import report_kit, schedules

HISTORY_QUERY = "가상시 3월 날씨(지난 10년)"
FORECAST_QUERY = "가상시 3일 예보"


@pytest.fixture(autouse=True)
def fake_llm(monkeypatch):
    monkeypatch.setenv("CHRONOS_FAKE_LLM", "1")


def _hit(title, description="평균기온 -3.2℃ · 1mm 이상 강수 7일. 출처: 기상청 ASOS 일자료 · 공공데이터포털") -> SearchHit:
    return SearchHit(title=title, url="https://www.data.go.kr", hostname="data.go.kr", description=description, date=None)


def _weather(session, sid, query, title, description=None, *, link=True) -> int:
    hit = _hit(title) if description is None else _hit(title, description)
    _, items = store.record_search(session, chat_session_id=None, query=query, mode=WEATHER_MODE, ok=True, error_code=None,
                                   latency_ms=1, hits=[hit])
    if link:
        store.link(session, evidence_ids=[items[0].id], schedule_id=sid, assumption_label="우천 일수")
    return items[0].id


def _sid(session) -> int:
    return schedules.store(session, schedules.sample())


def _with_history_and_forecast(session):
    sid = _sid(session)
    history = _weather(session, sid, HISTORY_QUERY, "가상시 기후 3월 — 기상청 ASOS 일자료 · 공공데이터포털")
    _weather(session, sid, FORECAST_QUERY, "가상시 예보 2027-03-03 — 기상청 단기예보 · 공공데이터포털", "하루별 …")
    session.commit()
    return sid, history


def _admin(session) -> User:
    return session.scalars(select(User).where(User.login_id == "admin")).one()


def _listed(session, sid):
    return {e.id: e for e in evidence_service.list_evidence(session, _admin(session), sid, None)}


async def test_rows_are_weather_history_evidence_as_written(session):
    assert learn_outline.infer_binding("10. 기상 현황") == ("table", "weather_notes")
    sid, history = _with_history_and_forecast(session)
    shown = _listed(session, sid)[history]
    blk = await report_kit.one(session, sid, "weather_notes", user=_admin(session))
    assert blk.lead == "이 일정의 가정에 쓰인 날씨 근거 1건 — 평년 통계이며 이번 기간의 관측값이 아닙니다"
    t = blk.tables[0]
    assert t.columns == ["자료", "내용"]
    # 글 그대로(음수 부호만 보고서의 U+2212) — 예보 줄은 없다
    assert t.rows == [[shown.title, shown.description.replace("-3.2", "−3.2")]]
    assert "예보" not in t.rows[0][0] and "−3.2℃" in t.rows[0][1] and "-3.2" not in t.rows[0][1]
    report_kit.golden("weather_notes", blk)


# Task 28: 예보 판단을 긍정형으로 바꿨다 — 「3일 예보로 끝나지 않으면 싣는다」가 아니라 「평년 통계의 검색 글 꼴일 때만 싣는다」.
# 옛 판정은 관리 포인트 겨냥 검색의 예보 줄(「관리 포인트 예보 …」 — 「3일 예보」로 끝나지 않는다)을 기후로 실었다
def test_climate_form_matches_the_two_writers():
    """평년 통계를 남기는 두 곳(info.weather 도구 · 관리 포인트 겨냥 검색)의 검색 글이 「(지난 n년)」으로 끝난다 — 글을 바꾸면 알린다."""
    assert "월 날씨(지난 {args.years}년)" in inspect.getsource(weather)
    assert "월(지난 {HISTORY_YEARS}년)" in inspect.getsource(risk)
    assert "3일 예보" in inspect.getsource(weather) and "관리 포인트 예보 " in inspect.getsource(risk)


@pytest.mark.parametrize("query, climate", [
    (HISTORY_QUERY, True),                                         # info.weather 의 평년 통계
    ("관리 포인트 기후 가상시 3월(지난 10년)", True),                 # 관리 포인트 겨냥 검색의 평년 통계
    (FORECAST_QUERY, False),                                       # info.weather 의 예보
    ("관리 포인트 예보 가상시 2027-03-03~2027-03-05", False),        # 관리 포인트 겨냥 검색의 예보
    ("가상시 날씨", False), ("(지난 10년) 뒤에 글", False), ("", False),  # 꼴이 아니면 싣지 않는다
])
def test_only_the_climate_statistics_query_form_is_shown(query, climate):
    assert weather_notes.is_climate(query) is climate


async def test_point_forecast_evidence_is_not_shown_as_climate(session):
    sid = _sid(session)
    _weather(session, sid, "관리 포인트 예보 가상시 2027-03-03~2027-03-05", "가상시 예보 — 관리 포인트", "하루별 …")
    session.commit()
    blk = await report_kit.one(session, sid, "weather_notes", user=_admin(session))
    assert blk.text.startswith("이 일정에 붙은 날씨 근거가 없습니다") and blk.tables == []
    kept = _weather(session, sid, "관리 포인트 기후 가상시 3월(지난 10년)", "가상시 기후 3월 — 관리 포인트")
    session.commit()
    blk = await report_kit.one(session, sid, "weather_notes", user=_admin(session))
    assert [r[0] for r in blk.tables[0].rows] == [_listed(session, sid)[kept].title]


async def test_retired_weather_evidence_is_not_in_the_report(session):
    """고침 1(M5): 「다시 쓰지 않기」 한 날씨 근거는 ⑦ 처럼 싣지 않는다(R-35 ③ — 한 보고서 안에서 기준이 같다)."""
    from app.store import evidence_reuse

    sid = _sid(session)
    old = _weather(session, sid, "가상시 2월 날씨(지난 10년)", "2월 기후")
    _weather(session, sid, HISTORY_QUERY, "3월 기후")
    assert evidence_reuse.set_retired(session, old, True)
    session.commit()
    blk = await report_kit.one(session, sid, "weather_notes", user=_admin(session))
    assert [r[0] for r in blk.tables[0].rows] == ["3월 기후"] and blk.lead.startswith("이 일정의 가정에 쓰인 날씨 근거 1건")
    secs = [report_kit.sec("evidence_list", id="e"), report_kit.sec("weather_notes", id="w")]
    built = bindings.build_all(secs, report_kit.ctx(session, sid, user=_admin(session)))  # 두 절이 함께 있어도 한 번 읽은 것을 나눠 쓴다
    assert [r[0] for r in built[1].tables[0].rows] == ["3월 기후"]


def test_weather_is_only_in_the_weather_section_and_the_rest_only_in_the_evidence_section(session):
    """한 양식에 ⑦ 과 ⑯ 이 함께 있을 때: 날씨 평년 통계는 ⑯ 에만, 그 밖의 근거는 ⑦ 에만, 예보는 어디에도 없다."""
    sid, _ = _with_history_and_forecast(session)
    _, items = store.record_search(session, chat_session_id=None, query="골조 공기", mode="web", ok=True, error_code=None,
                                   latency_ms=1, hits=[SearchHit(title="골조 공기 기준", url="https://example.com/a",
                                                                 hostname="example.com", description="층당 8~12일", date=None)])
    store.link(session, evidence_ids=[items[0].id], schedule_id=sid, assumption_label="골조 1개 층 10일")
    session.commit()
    secs = [report_kit.sec("evidence_list", id="e"), report_kit.sec("weather_notes", id="w")]
    built = bindings.build_all(secs, report_kit.ctx(session, sid, user=_admin(session)))
    evidence, climate = [r[0] for r in built[0].tables[0].rows], [r[0] for r in built[1].tables[0].rows]
    assert evidence == ["골조 공기 기준"] and climate == ["가상시 기후 3월 — 기상청 ASOS 일자료 · 공공데이터포털"]
    assert not set(evidence) & set(climate) and "예보" not in built[0].model_dump_json() + built[1].model_dump_json()


async def test_no_weather_evidence_is_one_line(session):
    sid = _sid(session)
    blk = await report_kit.one(session, sid, "weather_notes", user=_admin(session))
    assert blk.text.startswith("이 일정에 붙은 날씨 근거가 없습니다 — ") and blk.tables == [] and blk.lead == ""


async def test_only_forecast_evidence_is_the_empty_line(session):
    sid = _sid(session)
    _weather(session, sid, FORECAST_QUERY, "가상시 예보", "하루별 …")
    session.commit()
    blk = await report_kit.one(session, sid, "weather_notes", user=_admin(session))
    assert blk.text.startswith("이 일정에 붙은 날씨 근거가 없습니다") and blk.tables == []


async def test_not_linked_or_not_weather_evidence_is_not_shown(session):
    sid = _sid(session)
    _weather(session, sid, HISTORY_QUERY, "붙지 않은 기후", link=False)  # 이 일정에 붙지 않음
    _, items = store.record_search(session, chat_session_id=None, query="골조 공기", mode="web", ok=True, error_code=None,
                                   latency_ms=1, hits=[_hit("웹 근거")])
    store.link(session, evidence_ids=[items[0].id], schedule_id=sid, assumption_label="x")
    session.commit()
    blk = await report_kit.one(session, sid, "weather_notes", user=_admin(session))
    assert blk.tables == [] and blk.text.startswith("이 일정에 붙은 날씨 근거가 없습니다")


async def test_newest_first_and_cap_counts_the_rest(session, monkeypatch):
    sid = _sid(session)
    ids = [_weather(session, sid, f"가상시 {m}월 날씨(지난 10년)", f"{m}월 기후") for m in range(1, 8)]
    session.commit()
    blk = await report_kit.one(session, sid, "weather_notes", user=_admin(session))
    t = blk.tables[0]
    assert [r[0] for r in t.rows] == [f"{m}월 기후" for m in range(7, 2, -1)] and t.more == 2  # 근거 id 큰 순 5건
    assert "7건" in blk.lead and ids == sorted(ids)
    monkeypatch.setattr(weather_notes, "CAP", 2)
    blk = weather_notes.build(report_kit.sec("weather_notes"), report_kit.ctx(session, sid, user=_admin(session)))
    assert len(blk.tables[0].rows) == 2 and blk.tables[0].more == 5


async def test_never_calls_the_weather_provider(session, monkeypatch):
    """기상청 쪽 함수·소켓이 불리면 시험이 실패한다 — 저장된 근거만 읽는다."""
    sid, _ = _with_history_and_forecast(session)

    def boom(*a, **k):
        raise AssertionError("날씨 제공자를 불렀다")
    for name in ("_conn", "_history", "_forecast"):
        monkeypatch.setattr(weather, name, boom)
    monkeypatch.setattr(socket.socket, "connect", boom)
    blk = await report_kit.one(session, sid, "weather_notes", user=_admin(session))
    assert blk.tables and blk.tables[0].rows


async def test_same_block_for_every_user(session, user_token):
    sid, _ = _with_history_and_forecast(session)
    other = session.scalars(select(User).where(User.login_id == "user1")).one()
    a = await report_kit.one(session, sid, "weather_notes", user=_admin(session))
    b = await report_kit.one(session, sid, "weather_notes", user=other)
    assert a.model_dump() == b.model_dump() and a.tables


async def test_hostile_text_is_a_safe_bounded_cell(session):
    sid = _sid(session)
    _weather(session, sid, HISTORY_QUERY, "<script>alert(1)</script>", "첫 줄\n둘째 줄\x07\x00끝" + "길" * 3000)
    session.commit()
    blk = await report_kit.one(session, sid, "weather_notes", user=_admin(session))
    row = blk.tables[0].rows[0]
    assert row[0] == "<script>alert(1)</script>" and len(row[1]) <= 2000 and row[1].endswith("…") and "\n" not in row[1]
    assert "<script>alert(1)" not in report_kit.html([blk.model_dump(mode="json")])
    assert "\x07" not in report_kit.document_xml([blk.model_dump(mode="json")])


def test_minus_only_before_a_number():
    assert weather_notes._minus("평균기온 -3.2℃ · 03-14 · 최저 -0.5℃ (-1~2) a-b") == "평균기온 −3.2℃ · 03-14 · 최저 −0.5℃ (−1~2) a-b"


def test_two_sections_read_the_list_once(session, monkeypatch):
    sid, _ = _with_history_and_forecast(session)
    calls, real = [], evidence_service.list_evidence
    monkeypatch.setattr(evidence_service, "list_evidence", lambda *a: calls.append(a) or real(*a))
    secs = [report_kit.sec("weather_notes", id="a"), report_kit.sec("evidence_list", id="b"), report_kit.sec("weather_notes", id="c")]
    built = bindings.build_all(secs, report_kit.ctx(session, sid, user=_admin(session)))
    assert len(calls) == 1 and built[0].tables == built[2].tables


def test_building_writes_nothing(session):
    sid, _ = _with_history_and_forecast(session)
    writes = []

    def spy(conn, cursor, statement, *a):
        if statement.lstrip().split()[0].upper() in {"INSERT", "UPDATE", "DELETE", "REPLACE"}:
            writes.append(statement)
    engine = session.get_bind()
    event.listen(engine, "before_cursor_execute", spy)
    try:
        blk = weather_notes.build(report_kit.sec("weather_notes"), report_kit.ctx(session, sid, user=_admin(session)))
    finally:
        event.remove(engine, "before_cursor_execute", spy)
    assert blk.tables[0].rows and writes == []
    assert not (session.new or session.dirty or session.deleted)


async def test_template_without_the_binding_does_not_build_it(session, monkeypatch):
    calls = []
    monkeypatch.setattr(evidence_service, "list_evidence", lambda *a: calls.append(a))
    await report_kit.one(session, _sid(session), "plan_variance", kind="kpi")
    assert calls == []


def test_registry_entry():
    s = registry.spec_of("weather_notes")
    assert (s.label, s.group, s.kind, s.half, s.window) == ("날씨", "그 밖", "table", True, None)
    # Task 28 고침 1(I2 · R-37): 한 낱말짜리 넓은 낱말을 뺐다 — 확실한 꼴만 초안에서 잇고 나머지는 LLM 이 정한다
    assert s.words == ("날씨", "기상현황", "기상조건", "기상여건")
    # Task 28(R-37): 한 줄 설명이 무엇을 보이지 않는지까지 말한다 — 앞머리는 그대로, 전체 글은 test_report_learn_bindings 가 본다
    assert s.hint.startswith("이 일정에 붙은 날씨(평년 통계) 근거의 글")


# Task 28 고침 1(I2): 「기상」 → 기상현황 · 기상조건 · 기상여건, 「강우 · 우천 · 작업불능일」은 뺐다(설명이 「작업 불능일 집계가 아니다」)
@pytest.mark.parametrize("heading", ["날씨", "기상 현황", "기상 조건", "현장 기상여건"])
def test_learning_words(heading):
    assert learn_outline.infer_binding(heading) == ("table", "weather_notes")


@pytest.mark.parametrize("heading", ["강우 현황", "우천 일수", "작업불능일", "기상 장비 반입", "강우 대비 배수 계획"])
def test_wide_weather_words_stay_manual_in_the_draft(heading):
    assert learn_outline.infer_binding(heading) == ("manual", "manual_input")
