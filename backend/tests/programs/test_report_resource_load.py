"""⑨ 자원 부하(resource_load): 그림 창(POST /api/schedules/{id}/visuals, kind resource_load)이 받는 같은 표
(store.visuals.build)의 열 · 줄을 그대로, 한도 넘은 날 많은 순으로. 새 계산 없음 — 자원 맞춤(core.resources.level)은 그 표가 부른다.
"""

from datetime import date

import pytest
from sqlalchemy import event

from app.agent import context
from app.core.model import Resource
from app.llm import visualization
from app.programs.reports import bindings, fmt, learn_outline, registry
from app.programs.reports.bindings import resource_load
from app.store import visuals as visuals_store
from tests import report_kit, schedules
from tests.llm_doubles import add_connection
from tests.visual_doubles import VisualMock

TODAY = date(2027, 3, 1)
CREW = Resource("crew", "작업반", "개", 5)
CRANE = Resource("crane", "타워크레인", "대", 1)
LIFT = Resource("lift", "리프트", "대", 1)


@pytest.fixture(autouse=True)
def fake_llm(monkeypatch):
    monkeypatch.setenv("CHRONOS_FAKE_LLM", "1")
    monkeypatch.setattr(context, "today", lambda: TODAY)


def _over(session):
    """작업반(넘지 않음 · 일정 차례 첫째) · 타워크레인(실적 착수가 겹쳐 넘는 날 3일) · 리프트(1일)."""
    acts = [schedules.task("C", 2, resources=("crew",)),
            schedules.task("A", 3, resources=("crane",), actual_start=date(2027, 3, 1)),
            schedules.task("B", 3, resources=("crane",), actual_start=date(2027, 3, 1)),
            schedules.task("D", 1, resources=("lift",), actual_start=date(2027, 3, 8)),
            schedules.task("E", 1, resources=("lift",), actual_start=date(2027, 3, 8))]
    return schedules.store(session, schedules.make(acts, [], [CREW, CRANE, LIFT]))


def _used(session):
    sch = schedules.make([schedules.task("A", 3, resources=("crane",)), schedules.task("B", 2, resources=("crane",))], [],
                         [CRANE])
    return schedules.store(session, sch)


async def test_rows_are_the_resource_table(session):
    assert learn_outline.infer_binding("8. 자원 투입 현황") == ("table", "resource_load")
    sid = _used(session)
    vt = visuals_store.build(session, "resource_load", sid, today=TODAY)
    blk = await report_kit.one(session, sid, "resource_load")
    t = blk.tables[0]
    assert t.columns == vt.columns and [[r[0], r[1], r[2], r[4]] for r in t.rows] == [
        [str(r[0]), str(r[1]), str(r[2]), str(r[4])] for r in vt.rows]
    assert t.rows[0][3] == fmt.format_date(vt.rows[0][3], "YYYY.MM.DD")
    # Task 28(묶음 C 고침): lead 가 집계 범위를 말한다 — 「일정 전체 기준」(보고 기간이 아니다)
    assert blk.lead == ("한도를 넘는 자원 1개(일정 전체 기준)" if vt.rows[0][4] > 0 else "한도를 넘는 자원이 없습니다(일정 전체 기준)")
    report_kit.golden("resource_load", blk)


async def test_over_the_limit_first_and_said_in_words(session):
    sid = _over(session)
    vt = visuals_store.build(session, "resource_load", sid, today=TODAY)
    assert [r[0] for r in vt.rows] == ["작업반", "타워크레인", "리프트"] and [r[4] for r in vt.rows] == [0, 3, 1]  # 화면 표는 일정 차례
    blk = await report_kit.one(session, sid, "resource_load")
    t = blk.tables[0]
    assert [r[0] for r in t.rows] == ["타워크레인", "리프트", "작업반"]  # 한도 넘은 날 많은 순
    assert [r[4] for r in t.rows] == ["3", "1", "0"]
    # Task 28(묶음 C 고침): lead 가 집계 범위를 말한다 — 「일정 전체 기준」(보고 기간이 아니다)
    assert blk.lead == "한도를 넘는 자원 2개(일정 전체 기준)"  # 색이 아니라 글로


def test_equal_over_days_keep_the_screens_order(session, monkeypatch):
    sid = _over(session)
    vt = visuals_store.build(session, "resource_load", sid, today=TODAY)
    rows = [["가", 1, 1, "2027-03-01", 1], ["나", 1, 1, "2027-03-02", 1], ["다", 1, 1, "2027-03-03", 2]]
    monkeypatch.setattr(visuals_store, "build", lambda *a, **k: visuals_store.VisualTable(**{**vt.__dict__, "rows": rows}))
    blk = resource_load.build(report_kit.sec("resource_load"), report_kit.ctx(session, sid))
    assert [r[0] for r in blk.tables[0].rows] == ["다", "가", "나"]


async def test_no_over_is_the_nothing_over_lead(session):
    blk = await report_kit.one(session, schedules.store(session, schedules.make(
        [schedules.task("A", 2, resources=("crew",))], [], [CREW])), "resource_load")
    # Task 28(묶음 C 고침): lead 가 집계 범위를 말한다 — 「일정 전체 기준」(보고 기간이 아니다)
    assert blk.lead == "한도를 넘는 자원이 없습니다(일정 전체 기준)" and blk.tables[0].rows[0][4] == "0"


async def test_lead_says_the_whole_schedule_whatever_the_period(session):
    """보고 기간을 줘도 값 · 글이 같다 — 자원 부하는 일정 전체를 집계하고 lead 가 그것을 말한다."""
    from app.programs.reports import period

    sid = _over(session)
    plain = await report_kit.one(session, sid, "resource_load")
    march = await report_kit.one(session, sid, "resource_load", period=period.resolve(date(2027, 3, 1), "monthly", None, None))
    june = await report_kit.one(session, sid, "resource_load",
                                period=period.resolve(date(2027, 3, 1), "monthly", date(2027, 6, 1), date(2027, 6, 30)))
    assert plain == march == june and plain.lead.endswith("(일정 전체 기준)")


async def test_no_used_resource_is_the_table_message(session):
    blk = await report_kit.one(session, schedules.store(session, schedules.sample()), "resource_load")
    assert (blk.text, blk.tables, blk.lead) == ("쓰는 자원이 없습니다.", [], "")


async def test_no_resource_at_all_is_the_table_message(session):
    blk = await report_kit.one(session, schedules.store(session, schedules.make([schedules.task("A", 2)])), "resource_load")
    assert blk.text == "쓰는 자원이 없습니다." and blk.tables == []


@pytest.fixture
def liner(monkeypatch, session):
    monkeypatch.setattr(visualization, "MIN_GAP_S", 0.0)
    add_connection(session)
    monkeypatch.setattr(visualization, "TRANSPORT", VisualMock(500))


def test_values_are_the_visuals_window(client, user, session, liner):
    """그림 창이 받는 응답(열 · 줄 — 최고 사용 · 최고 사용일 · 한도 넘은 날)과 블록이 같다."""
    sid = _over(session)
    win = client.post(f"/api/schedules/{sid}/visuals", json={"kind": "resource_load"}, headers=user).json()
    session.expire_all()
    ctx = report_kit.ctx(session, sid)
    blk = resource_load.build(report_kit.sec("resource_load"), ctx)
    want = sorted(win["rows"], key=lambda r: -r[4])
    assert blk.tables[0].columns == win["columns"]
    assert blk.tables[0].rows == [[str(r[0]), str(r[1]), str(r[2]), fmt.format_date(r[3], "YYYY.MM.DD"), str(r[4])]
                                  for r in want]
    assert {r[0]: (r[3], r[4]) for r in win["rows"]}["타워크레인"] == ("2027-03-01", 3)
    assert blk.tables[0].rows[0][3:] == ["2027.03.01", "3"]


def test_cap_keeps_the_first_and_counts_the_rest(session, monkeypatch):
    sid = _over(session)
    monkeypatch.setattr(resource_load, "CAP", 2)
    blk = resource_load.build(report_kit.sec("resource_load"), report_kit.ctx(session, sid))
    t = blk.tables[0]
    assert [r[0] for r in t.rows] == ["타워크레인", "리프트"] and t.more == 1
    # Task 28(묶음 C 고침): lead 가 집계 범위를 말한다 — 「일정 전체 기준」(보고 기간이 아니다)
    assert blk.lead == "한도를 넘는 자원 2개(일정 전체 기준)"


def test_two_sections_read_the_table_once(session, monkeypatch):
    sid = _over(session)
    calls, real = [], visuals_store.build
    monkeypatch.setattr(visuals_store, "build", lambda *a, **k: calls.append(a) or real(*a, **k))
    secs = [report_kit.sec("resource_load", id="a"), report_kit.sec("resource_load", id="b")]
    built = bindings.build_all(secs, report_kit.ctx(session, sid))
    assert len(calls) == 1 and built[0].tables == built[1].tables


def test_building_writes_nothing(session):
    sid = _over(session)
    session.commit()
    writes = []

    def spy(conn, cursor, statement, *a):
        if statement.lstrip().split()[0].upper() in {"INSERT", "UPDATE", "DELETE", "REPLACE"}:
            writes.append(statement)
    engine = session.get_bind()
    event.listen(engine, "before_cursor_execute", spy)
    try:
        blk = resource_load.build(report_kit.sec("resource_load"), report_kit.ctx(session, sid))
    finally:
        event.remove(engine, "before_cursor_execute", spy)
    assert blk.tables[0].rows and writes == []
    assert not (session.new or session.dirty or session.deleted)


async def test_template_without_the_binding_does_not_build_it(session, monkeypatch):
    calls = []
    monkeypatch.setattr(resource_load, "build", lambda *a: calls.append(1))
    await report_kit.one(session, _used(session), "plan_variance", kind="kpi")
    assert calls == []


def test_registry_entry():
    s = registry.spec_of("resource_load")
    assert (s.label, s.group, s.kind, s.half, s.window) == ("자원 부하", "그 밖", "table", False, None)
    # Task 28(R-37): 「인력 · 장비 · 투입현황 · 동원현황」 → 「인력/장비 투입 · 동원」 꼴만(「기상 장비 반입」 · 「장비 점검 결과」 ·
    # 「자재 투입 현황」까지 가져갔다)
    # Task 28 고침 1(I2 · R-37): 한 낱말짜리 넓은 낱말을 뺐다 — 확실한 꼴만 초안에서 잇고 나머지는 LLM 이 정한다
    assert s.words == ("자원투입", "자원부하", "자원배분")
    # Task 28(R-37): 한 줄 설명이 무엇을 보이지 않는지까지 말한다 — 앞머리는 그대로, 전체 글은 test_report_learn_bindings 가 본다
    assert "자원" in s.hint and "한도·최고 사용·한도 넘은 날" in s.hint


# 「인력 현황」 · 「동원현황」은 초안에서 잇지 않는다(LLM 이 정한다)
# Task 28 고침 1(I2): 「자원」 → 자원투입 · 자원부하 · 자원배분, 「인력/장비 투입 · 동원」은 뺐다(설명이 「투입 인원 실적이 아니다」)
@pytest.mark.parametrize("heading", ["11. 자원 투입 현황", "자원 부하", "자원 배분 계획"])
def test_learning_words(heading):
    assert learn_outline.infer_binding(heading) == ("table", "resource_load")


@pytest.mark.parametrize("heading", ["인력 현황", "동원현황", "장비 점검 결과", "인력 투입 실적", "장비 동원 현황",
                                     "자원 순환 및 폐기물 처리"])
def test_bare_people_and_equipment_words_stay_manual_in_the_draft(heading):
    assert learn_outline.infer_binding(heading) == ("manual", "manual_input")
