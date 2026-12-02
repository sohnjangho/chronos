"""⑩ 요약 표(visual_tables): 그림 창(POST /api/schedules/{id}/visuals)이 받는 같은 두 표(store.visuals.build 의 delay_impact ·
scenario_compare)의 열 · 줄 그대로 — 그림 없이. 새 계산 없음.
"""

import inspect
from dataclasses import replace
from datetime import date

import pytest
from sqlalchemy import event

from app.agent import context
from app.core.cpm import ScheduleError
from app.llm import visualization
from app.programs.reports import bindings, fmt, learn_outline, registry
from app.programs.reports.bindings import visual_tables
from app.store import scenarios
from app.store import visuals as visuals_store
from app.store.schedules import load
from tests import milestone_kit, report_kit
from tests.llm_doubles import add_connection
from tests.visual_doubles import VisualMock

TODAY = date(2027, 3, 3)


@pytest.fixture(autouse=True)
def fake_llm(monkeypatch):
    monkeypatch.setenv("CHRONOS_FAKE_LLM", "1")
    monkeypatch.setattr(context, "today", lambda: TODAY)


def _delayed(session) -> int:
    sid = milestone_kit.late(session)
    milestone_kit.delay(session, sid, "B", 2, "자재 반입 지연", date(2027, 3, 11), status="open")
    return sid


def _with_scenario(session, sid: int, name: str = "A 늘림 안") -> None:
    schedule, conditions, n = load(session, sid)
    longer = replace(schedule, activities=(replace(schedule.activities[0], od=5), *schedule.activities[1:]))
    scenarios.create(session, schedule_id=sid, base_version=n, name=name, source="agent", schedule=longer,
                     conditions=conditions, created_by="시험")
    session.commit()


async def test_two_tables_each_caught_on_its_own(session):
    # Task 28 고침 1(I2 · R-37): 한 낱말짜리 넓은 낱말을 뺐다 — 확실한 꼴만 초안에서 잇고 나머지는 LLM 이 정한다
    assert learn_outline.infer_binding("부록. 공정 총괄표") == ("manual", "manual_input")
    sid = _delayed(session)
    vt = visuals_store.build(session, "delay_impact", sid, today=TODAY)
    session.commit()
    blk = await report_kit.one(session, sid, "visual_tables")
    assert (blk.tables[0].caption, blk.tables[0].columns) == (vt.title, vt.columns)
    assert blk.tables[0].rows == [[str(c) for c in r] for r in vt.rows]  # 칸은 글(수는 글로)
    assert (blk.tables[1].rows, blk.tables[1].note) == ([], "비교할 만약에 안이 없습니다.")
    assert (blk.lead, blk.text) == ("", "")
    report_kit.golden("visual_tables", blk)


async def test_both_empty_still_draws_two_notes(session):
    blk = await report_kit.one(session, milestone_kit.late(session), "visual_tables")
    assert [t.note for t in blk.tables] == ["기록한 지연이 없습니다.", "비교할 만약에 안이 없습니다."]
    assert [t.caption for t in blk.tables] == ["지연 영향", "안 비교"]


async def test_both_tables_filled(session):
    sid = _delayed(session)
    _with_scenario(session, sid)
    d = visuals_store.build(session, "delay_impact", sid, today=TODAY)
    s = visuals_store.build(session, "scenario_compare", sid, today=TODAY)
    blk = await report_kit.one(session, sid, "visual_tables")
    a, b = blk.tables
    assert (a.caption, a.columns, a.rows) == (d.title, d.columns, [[str(c) for c in r] for r in d.rows])
    assert (b.caption, b.columns) == (s.title, s.columns)
    assert [r[0] for r in b.rows] == ["지금 일정", "A 늘림 안"]
    assert [r[1] for r in b.rows] == [f"{x[1][:4]}.{x[1][5:7]}.{x[1][8:]}" for x in s.rows]  # 준공 칸만 날짜 표기
    assert [r[2:] for r in b.rows] == [[str(c) for c in r[2:]] for r in s.rows]
    assert a.note == b.note == ""


@pytest.fixture
def liner(monkeypatch, session):
    monkeypatch.setattr(visualization, "MIN_GAP_S", 0.0)
    add_connection(session)
    monkeypatch.setattr(visualization, "TRANSPORT", VisualMock(500))


def test_tables_are_the_visuals_window(client, user, session, liner):
    """그림 창이 받는 두 표(응답의 열 · 줄)와 블록의 표 · 차례 · 열 · 줄이 같다."""
    sid = _delayed(session)
    _with_scenario(session, sid)
    win = {k: client.post(f"/api/schedules/{sid}/visuals", json={"kind": k}, headers=user).json()
           for k in ("delay_impact", "scenario_compare")}
    session.expire_all()
    blk = visual_tables.build(report_kit.sec("visual_tables"), report_kit.ctx(session, sid))
    assert [t.columns for t in blk.tables] == [win["delay_impact"]["columns"], win["scenario_compare"]["columns"]]
    assert blk.tables[0].rows == [[str(c) for c in r] for r in win["delay_impact"]["rows"]]
    assert [r[0] for r in blk.tables[1].rows] == [r[0] for r in win["scenario_compare"]["rows"]]
    assert [r[2:] for r in blk.tables[1].rows] == [[str(c) for c in r[2:]] for r in win["scenario_compare"]["rows"]]
    assert blk.tables[1].rows[0][1] == win["scenario_compare"]["rows"][0][1].replace("-", ".")


def test_negative_numbers_use_the_minus_sign(session, monkeypatch):
    sid = _delayed(session)
    real = visuals_store.build

    def fake(s, kind, sid_, *a, **k):
        vt = real(s, kind, sid_, *a, **k)
        return replace(vt, rows=[[*r[:3], -2, r[4]] for r in vt.rows]) if kind == "delay_impact" else vt
    monkeypatch.setattr(visuals_store, "build", fake)
    blk = visual_tables.build(report_kit.sec("visual_tables"), report_kit.ctx(session, sid))
    assert blk.tables[0].rows[0][3] == "−2"
    assert "-" not in "".join(c for r in blk.tables[0].rows for c in r)


def test_cells_go_through_the_reports_number_text():
    """Task 28(묶음 C 고침): 칸의 수는 fmt.plain_number 를 거친다(R-33 — 빼기 부호를 만들개가 따로 만들지 않는다)."""
    assert "MINUS" not in inspect.getsource(visual_tables)
    assert [visual_tables._cell(c) for c in (-2, 0, 5, -2.5, 1.5)] == [fmt.plain_number(-2), "0", "5", "−2.5", "1.5"]
    assert [visual_tables._cell(c) for c in (True, "-3일", "가-나", None)] == ["True", "-3일", "가-나", "None"]  # 수가 아닌 칸은 글 그대로


def test_table_names_are_the_visuals_windows_titles(client, user, session, liner):
    """표를 못 읽었을 때 그 자리에 쓰는 이름(NAMES)이 그림 창 응답의 title 과 같다 — 창이 이름을 바꾸면 여기서 걸린다."""
    sid = _delayed(session)
    _with_scenario(session, sid)
    for kind, name in visual_tables.NAMES.items():
        win = client.post(f"/api/schedules/{sid}/visuals", json={"kind": kind}, headers=user).json()
        assert win["title"] == name == visuals_store.build(session, kind, sid, today=TODAY).title
    blk = visual_tables.build(report_kit.sec("visual_tables"), report_kit.ctx(session, sid))
    assert [t.caption for t in blk.tables] == list(visual_tables.NAMES.values())
    empty = visual_tables.build(report_kit.sec("visual_tables"), report_kit.ctx(session, milestone_kit.late(session)))
    assert [t.caption for t in empty.tables] == list(visual_tables.NAMES.values())  # 자료 없음 줄도 같은 이름


def test_broken_schedule_is_the_blocks_failure_line_and_the_rest_is_built(session, monkeypatch):
    """ScheduleError 갈래: 깨진 일정이면 표 자리의 한 줄(TableError 갈래)이 아니라 이 블록만 「자료를 읽지 못했습니다 — {일정 API 의 글}」.
    예외는 밖으로 나가지 않고 다른 블록은 만들어진다."""
    sid = _delayed(session)

    def broken(*a, **k):
        raise ScheduleError("cycle", {"path": ["A", "B", "A"]})
    monkeypatch.setattr(visuals_store, "build", broken)
    secs = [report_kit.sec("visual_tables", id="v"), report_kit.sec("critical_path", id="c")]
    built = bindings.build_all(secs, report_kit.ctx(session, sid))
    assert built[0].text == "자료를 읽지 못했습니다 — 선후 관계가 고리를 이룹니다." and built[0].tables == []
    assert "A" not in built[0].text and built[1].tables and not built[1].text  # detail 은 싣지 않는다 · 뒤 블록은 그대로
    with pytest.raises(ScheduleError):  # 만들개 자신은 삼키지 않는다 — 틀(bindings.build)이 블록마다 잡는다
        visual_tables.build(report_kit.sec("visual_tables"), report_kit.ctx(session, sid))


def test_caps_keep_the_first_and_count_the_rest(session, monkeypatch):
    sid = _delayed(session)
    _with_scenario(session, sid, "안 1")
    _with_scenario(session, sid, "안 2")
    monkeypatch.setattr(visual_tables, "CAP_DELAYS", 0)
    monkeypatch.setattr(visual_tables, "CAP_PLANS", 2)
    a, b = visual_tables.build(report_kit.sec("visual_tables"), report_kit.ctx(session, sid)).tables
    assert (len(a.rows), a.more) == (0, 1) and (len(b.rows), b.more) == (2, 1)


def test_caps_are_the_designs(session):
    assert (visual_tables.CAP_DELAYS, visual_tables.CAP_PLANS) == (12, 6)


def test_two_sections_read_each_table_once(session, monkeypatch):
    sid = _delayed(session)
    calls, real = [], visuals_store.build
    monkeypatch.setattr(visuals_store, "build", lambda s, kind, *a, **k: calls.append(kind) or real(s, kind, *a, **k))
    secs = [report_kit.sec("visual_tables", id="a"), report_kit.sec("visual_tables", id="b")]
    built = bindings.build_all(secs, report_kit.ctx(session, sid))
    assert sorted(calls) == ["delay_impact", "scenario_compare"] and built[0].tables == built[1].tables


def test_building_writes_nothing(session):
    sid = _delayed(session)
    _with_scenario(session, sid)
    c = report_kit.ctx(session, sid)
    c.delays()  # 지연 묶음의 영향 새로 적기(delays.report 가 처음 읽을 때 하는 캐시 쓰기 — 그림 창도 같다)는 이 블록의 몫이 아니다
    session.commit()
    writes = []

    def spy(conn, cursor, statement, *a):
        if statement.lstrip().split()[0].upper() in {"INSERT", "UPDATE", "DELETE", "REPLACE"}:
            writes.append(statement)
    engine = session.get_bind()
    event.listen(engine, "before_cursor_execute", spy)
    try:
        blk = visual_tables.build(report_kit.sec("visual_tables"), c)
    finally:
        event.remove(engine, "before_cursor_execute", spy)
    assert blk.tables[0].rows and blk.tables[1].rows and writes == []
    assert not (session.new or session.dirty or session.deleted)


async def test_template_without_the_binding_does_not_build_it(session, monkeypatch):
    calls = []
    monkeypatch.setattr(visual_tables, "build", lambda *a: calls.append(1))
    await report_kit.one(session, milestone_kit.late(session), "plan_variance", kind="kpi")
    assert calls == []


def test_registry_entry():
    s = registry.spec_of("visual_tables")
    assert (s.label, s.group, s.kind, s.half, s.window) == ("요약 표(지연 영향 · 안 비교)", "지연·만회", "table", False, None)
    # Task 28 고침 1(I2 · R-37): 한 낱말짜리 넓은 낱말을 뺐다 — 확실한 꼴만 초안에서 잇고 나머지는 LLM 이 정한다
    assert s.words == ()
    # Task 28(R-37): 한 줄 설명이 무엇을 보이지 않는지까지 말한다 — 앞머리는 그대로, 전체 글은 test_report_learn_bindings 가 본다
    assert s.hint.startswith("그림 창의 검증된 표 둘(지연 영향·안 비교)을 그림 없이")


# Task 28 고침 1(I2): ⑩ 에는 낱말이 없다 — 「총괄표 · 요약표 · 종합표」는 공정 전체의 표이지 「지연 영향 · 안 비교」 표 둘이 아니다.
# LLM 이 뜻으로만 잇는다(test_report_learn_bindings 의 LLM 길 시험)
@pytest.mark.parametrize("heading", ["공정 총괄표", "요약표", "종합표", "원가 요약표"])
def test_no_keyword_connects_the_summary_tables_in_the_draft(heading):
    assert learn_outline.infer_binding(heading)[1] != "visual_tables"
