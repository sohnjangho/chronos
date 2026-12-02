"""⑦ 근거 자료(evidence_list): 근거 목록 API(GET /api/evidence?schedule_id=)가 읽는 같은 함수(evidence.service.list_evidence)의
줄(날씨 근거 제외)을 근거 id 차례로. 제목 · 출처 · 날짜 · 쓰인 곳만 싣는다(내용 · 검색어 · id · 저장 경로는 싣지 않는다).
"""

import pytest
from sqlalchemy import event, select

from app.harness.conditions import Condition
from app.llm.search import SearchHit
from app.programs.evidence import service as evidence_service
from app.programs.reports import bindings, learn_outline, registry
from app.programs.reports.bindings import condition_check, evidence_list
from app.store import evidence as store
from app.store.evidence import WEATHER_MODE
from app.store.tables import User
from tests import report_kit, schedules

LABEL = "골조 1개 층 10일"
FINISH_BY = Condition("in.finish_by", "input", "finish_by", {"date": "2027-12-31"}, "준공 2027.12.31 이전", "프롬프트")


@pytest.fixture(autouse=True)
def fake_llm(monkeypatch):
    monkeypatch.setenv("CHRONOS_FAKE_LLM", "1")


def _hit(title, url, date="2026-03-01", host="example.com") -> SearchHit:
    return SearchHit(title=title, url=url, hostname=host, description="층당 8~12일", date=date)


def _search(session, hits, mode="web", query="골조 공기") -> list[int]:
    _, items = store.record_search(session, chat_session_id=None, query=query, mode=mode, ok=True, error_code=None,
                                   latency_ms=1, hits=hits)
    return [i.id for i in items]


def _sid(session, *, conditions=None) -> int:
    return schedules.store(session, schedules.sample(), conditions=conditions or [FINISH_BY.to_dict()])


def _two_web_and_weather(session):
    sid = _sid(session)
    web = _search(session, [_hit("골조 공기 기준", "https://example.com/a"), _hit("양생 기준", "https://example.com/b", None)])
    weather = _search(session, [_hit("기후 자료", "https://example.com/w")], mode=WEATHER_MODE)
    store.link(session, evidence_ids=web, schedule_id=sid, assumption_label=LABEL)
    store.link(session, evidence_ids=weather, schedule_id=sid, assumption_label="우천 일수")
    session.commit()
    return sid


def _admin(session) -> User:
    return session.scalars(select(User).where(User.login_id == "admin")).one()


async def test_rows_are_the_linked_evidence_without_weather(session):
    assert learn_outline.infer_binding("붙임. 참고 자료 및 출처") == ("table", "evidence_list")
    sid = _two_web_and_weather(session)
    out = [e for e in evidence_service.list_evidence(session, _admin(session), sid, None) if e.mode != WEATHER_MODE]
    blk = await report_kit.one(session, sid, "evidence_list", user=_admin(session))
    t = blk.tables[0]
    assert len(out) == 2 and blk.lead == "이 일정의 조건·가정을 받친 근거 2건"
    assert t.columns == ["제목", "출처", "날짜", "쓰인 곳"]
    assert [(r[0], r[1], r[3]) for r in t.rows] == [(e.title, e.hostname, LABEL) for e in out]
    assert [r[2] for r in t.rows] == ["2026.03.01", "—"] and t.row_links == [e.url for e in out]
    assert "기후" not in " ".join(r[0] for r in t.rows)  # 날씨 근거는 ⑯ 에만(양식에 ⑯ 이 없어도 뺀다)
    report_kit.golden("evidence_list", blk)


async def test_no_linked_evidence_is_one_line(session):
    sid = _sid(session)
    blk = await report_kit.one(session, sid, "evidence_list", user=_admin(session))
    assert blk.text == "이 일정에 붙은 근거가 없습니다" and blk.tables == [] and blk.lead == ""


async def test_only_weather_evidence_is_the_empty_line(session):
    sid = _sid(session)
    store.link(session, evidence_ids=_search(session, [_hit("기후", "https://example.com/w")], mode=WEATHER_MODE),
               schedule_id=sid, assumption_label="우천")
    session.commit()
    blk = await report_kit.one(session, sid, "evidence_list", user=_admin(session))
    assert blk.text == "이 일정에 붙은 근거가 없습니다" and blk.tables == []


async def test_used_where_joins_labels_and_condition_names(session):
    sid = _sid(session)
    ids = _search(session, [_hit("준공 기준", "https://example.com/a")])
    store.link(session, evidence_ids=ids, schedule_id=sid, condition_id="in.finish_by")
    store.link(session, evidence_ids=ids, schedule_id=sid, assumption_label=LABEL)
    store.link(session, evidence_ids=ids, schedule_id=sid, condition_id="gone.id")
    session.commit()
    blk = await report_kit.one(session, sid, "evidence_list", user=_admin(session))
    # 조건 창의 이름표 — 건설 일정의 finish_by 는 분야의 기한 낱말 「준공 기한」(Task 7 검토 I-2: 「완료 기한」은 낱말을 넘기지 않아서였다) · 못 찾으면 조건 id
    assert blk.tables[0].rows[0][3] == f"준공 기한 2027.12.31 · {LABEL} · gone.id"


def test_condition_and_evidence_sections_write_the_same_label(session):
    """같은 보고서의 ⑤ 와 ⑦ 이 건설 일정의 준공 기한 조건을 같은 이름표(조건 창의 것)로 쓴다."""
    early = Condition("in.finish_by", "input", "finish_by", {"date": "2027-03-02"}, "준공 2027.03.02 이전", "프롬프트")
    sid = _sid(session, conditions=[early.to_dict()])                                    # 3/5 에 끝나 위반 — ⑤ 에 실린다
    store.link(session, evidence_ids=_search(session, [_hit("준공 기준", "https://example.com/a")]), schedule_id=sid,
               condition_id="in.finish_by")
    session.commit()
    secs = [report_kit.sec("condition_check", id="c"), report_kit.sec("evidence_list", id="e")]
    built = bindings.build_all(secs, report_kit.ctx(session, sid, user=_admin(session)))
    cc, ev = built[0].tables[0].rows, built[1].tables[0].rows
    assert cc[0][1] == ev[0][3] == "준공 기한 2027.03.02"
    assert condition_check.cond_label is evidence_list.cond_label


async def test_condition_names_are_not_read_without_condition_links(session, monkeypatch):
    """가정 이름표만 붙은 근거는 조건 창을 읽지 않는다 — 사용자를 몰라도 만들어진다."""
    sid = _two_web_and_weather(session)
    blk = evidence_list.build(report_kit.sec("evidence_list"), report_kit.ctx(session, sid))  # user 없음
    assert blk.tables[0].rows[0][3] == LABEL


async def test_same_block_for_every_user(session, user_token):
    """누르는 사람에 따라 달라지지 않는다 — 일정 근거는 로그인한 누구에게나 같은 목록(list_evidence 가 사용자를 보지 않는다)."""
    sid = _two_web_and_weather(session)
    other = session.scalars(select(User).where(User.login_id == "user1")).one()
    a = await report_kit.one(session, sid, "evidence_list", user=_admin(session))
    b = await report_kit.one(session, sid, "evidence_list", user=other)
    assert a.model_dump() == b.model_dump() and a.tables


async def test_only_title_source_date_and_used_where_are_disclosed(session):
    sid = _two_web_and_weather(session)
    blk = await report_kit.one(session, sid, "evidence_list", user=_admin(session))
    dumped = blk.model_dump_json()
    assert "층당 8~12일" not in dumped and "골조 공기\"" not in dumped  # 요약글 · 검색어는 없다
    assert set(blk.tables[0].row_links) == {"https://example.com/a", "https://example.com/b"}
    assert all(len(r) == 4 for r in blk.tables[0].rows)


async def test_retired_evidence_stays_as_on_the_list_screen(session):
    """목록 API 는 「다시 쓰지 않기」 줄을 빼지 않는다(이미 붙은 곳에는 그대로 보인다) — 보고서도 같다."""
    sid = _sid(session)
    ids = _search(session, [_hit("낡은 근거", "https://example.com/old")])
    store.link(session, evidence_ids=ids, schedule_id=sid, assumption_label=LABEL)
    from app.store import evidence_reuse
    assert evidence_reuse.set_retired(session, ids[0], True)
    session.commit()
    shown = [e.title for e in evidence_service.list_evidence(session, _admin(session), sid, None)]
    blk = await report_kit.one(session, sid, "evidence_list", user=_admin(session))
    assert shown == ["낡은 근거"] and [r[0] for r in blk.tables[0].rows] == shown


async def test_hostile_file_name_is_a_safe_bounded_cell(session):
    sid = _sid(session)
    names = ["<script>alert(1)</script>", "첫 줄\n둘째 줄\x07\x00끝", "길" * 3000]
    ids = _search(session, [_hit(n, f"https://example.com/{i}") for i, n in enumerate(names)])
    store.link(session, evidence_ids=ids, schedule_id=sid, assumption_label=LABEL)
    session.commit()
    blk = await report_kit.one(session, sid, "evidence_list", user=_admin(session))
    cells = [r[0] for r in blk.tables[0].rows]
    assert all(len(c) <= 2000 for c in cells) and cells[2].endswith("…") and "\n" not in cells[1]
    assert cells[0] == "<script>alert(1)</script>"  # 글 그대로 — 가리는 일은 그리는 쪽
    out = report_kit.html([blk.model_dump(mode="json")])
    assert "<script>alert(1)" not in out and "&lt;script&gt;alert(1)&lt;/script&gt;" in out
    xml = report_kit.document_xml([blk.model_dump(mode="json")])
    assert "\x07" not in xml and "<script>" not in xml


async def test_outputs_show_the_address(session):
    sid = _two_web_and_weather(session)
    blk = await report_kit.one(session, sid, "evidence_list", user=_admin(session))
    data = [blk.model_dump(mode="json")]
    assert '<a href="https://example.com/a">골조 공기 기준</a>' in report_kit.html(data)
    assert "골조 공기 기준 (https://example.com/a)" in report_kit.document_xml(data)


async def test_unsafe_address_is_not_a_link(session):
    sid = _sid(session)
    ids = _search(session, [_hit("나쁜 주소", "javascript:alert(1)")])
    store.link(session, evidence_ids=ids, schedule_id=sid, assumption_label=LABEL)
    session.commit()
    blk = await report_kit.one(session, sid, "evidence_list", user=_admin(session))
    assert "href=\"javascript" not in report_kit.html([blk.model_dump(mode="json")])


async def test_cap_keeps_the_first_and_counts_the_rest(session, monkeypatch):
    sid = _sid(session)
    ids = _search(session, [_hit(f"근거 {i}", f"https://example.com/{i}") for i in range(5)])
    store.link(session, evidence_ids=ids, schedule_id=sid, assumption_label=LABEL)
    session.commit()
    monkeypatch.setattr(evidence_list, "CAP", 3)
    blk = evidence_list.build(report_kit.sec("evidence_list"), report_kit.ctx(session, sid))
    t = blk.tables[0]
    assert [r[0] for r in t.rows] == ["근거 0", "근거 1", "근거 2"] and t.more == 2 and len(t.row_links) == 3
    assert blk.lead == "이 일정의 조건·가정을 받친 근거 5건"  # 수는 자르기 전 전체


async def test_order_is_by_evidence_id(session):
    sid = _sid(session)
    ids = _search(session, [_hit("가", "https://example.com/1"), _hit("나", "https://example.com/2")])
    store.link(session, evidence_ids=list(reversed(ids)), schedule_id=sid, assumption_label=LABEL)
    session.commit()
    blk = await report_kit.one(session, sid, "evidence_list", user=_admin(session))
    assert [r[0] for r in blk.tables[0].rows] == ["가", "나"]


def test_two_sections_read_the_list_once(session, monkeypatch):
    sid = _two_web_and_weather(session)
    calls, real = [], evidence_service.list_evidence
    monkeypatch.setattr(evidence_service, "list_evidence", lambda *a: calls.append(a) or real(*a))
    secs = [report_kit.sec("evidence_list", id="a"), report_kit.sec("evidence_list", id="b")]
    built = bindings.build_all(secs, report_kit.ctx(session, sid, user=_admin(session)))
    assert len(calls) == 1 and built[0].tables == built[1].tables


def test_building_writes_nothing(session):
    sid = _two_web_and_weather(session)
    writes = []

    def spy(conn, cursor, statement, *a):
        if statement.lstrip().split()[0].upper() in {"INSERT", "UPDATE", "DELETE", "REPLACE"}:
            writes.append(statement)
    engine = session.get_bind()
    event.listen(engine, "before_cursor_execute", spy)
    try:
        blk = evidence_list.build(report_kit.sec("evidence_list"), report_kit.ctx(session, sid, user=_admin(session)))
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
    s = registry.spec_of("evidence_list")
    assert (s.label, s.group, s.kind, s.half, s.window) == ("근거 자료", "그 밖", "table", False, None)
    # R-35 ⑤: 「근거」 → 「근거자료 · 참고자료 · 출처」만(「공정률 산정 근거」 · 「지연 사유 및 근거」 · 「근거리」를 가져갔다)
    assert s.words == ("근거자료", "참고자료", "출처")
    # Task 28(R-37): 한 줄 설명이 무엇을 보이지 않는지까지 말한다 — 앞머리는 그대로, 전체 글은 test_report_learn_bindings 가 본다
    assert s.hint.startswith("이 일정의 조건·가정에 붙은 근거(제목·출처·날짜·쓰인 곳)")


# R-35 ⑤ 의 목록에 없는 「참고문헌」은 초안에서 잇지 않는다(LLM 이 정한다)
@pytest.mark.parametrize("heading", ["붙임. 참고 자료", "근거 자료", "출처"])
def test_learning_words(heading):
    assert learn_outline.infer_binding(heading) == ("table", "evidence_list")


@pytest.mark.parametrize("heading", ["공정률 산정 근거", "지연 사유 및 근거", "근거리 자재 조달", "참고문헌"])
def test_bare_evidence_word_does_not_take_other_sections(heading):
    assert learn_outline.infer_binding(heading)[1] != "evidence_list"
