"""③ 주공정(critical_path): 일정·간트·CPM 창이 읽는 같은 view(progress_service.read_schedule — GET /api/schedules/{id} 와 같은
view_data)의 크리티컬 작업 가운데 아직 끝나지 않은 것을 시작 순으로. 새 계산 없음 — 고르고 자르고 글로 바꾸기만.
"""

import copy

import pytest
from sqlalchemy import event

from app.programs.progress import service as progress_service
from app.programs.reports import bindings, fmt, learn_outline, registry
from app.programs.reports.bindings import critical_path
from tests import milestone_kit, report_kit


@pytest.fixture(autouse=True)
def fake_llm(monkeypatch):
    monkeypatch.setenv("CHRONOS_FAKE_LLM", "1")


def _patch_view(monkeypatch, change) -> None:
    """read_schedule 의 view 를 고친 사본으로 바꿔치기(저장소는 그대로)."""
    real = progress_service.read_schedule

    def fake(session, sid):
        view, *rest = real(session, sid)
        view = copy.deepcopy(view)
        change(view)
        return (view, *rest)
    monkeypatch.setattr(progress_service, "read_schedule", fake)


async def test_rows_are_the_view_critical_tasks(session):
    assert learn_outline.infer_binding("5. 주공정 현황") == ("table", "critical_path")
    sid = milestone_kit.late(session)
    view = progress_service.read_schedule(session, sid)[0]
    blk = await report_kit.one(session, sid, "critical_path")
    by = {a["name"]: a for a in view["activities"]}
    rows = blk.tables[0].rows
    assert [r[0] for r in rows] == ["기초 공사", "골조 공사", "마감 공사"]  # 마일스톤은 싣지 않는다
    assert all((r[3], r[4]) == (str(by[r[0]]["od"]), str(by[r[0]]["tf"])) for r in rows)
    assert rows[0][1:3] == ["2027.03.01", "2027.03.10"]
    assert blk.tables[0].columns == ["작업", "시작", "종료", "기간(일)", "여유(일)"]
    assert blk.lead == f"남은 크리티컬 작업 3개 · 여유가 음수인 작업 {view['summary']['negative_float_count']}개"
    report_kit.golden("critical_path", blk)


async def test_values_are_the_schedule_screens(client, admin, session):
    """일정 창이 받는 GET /api/schedules/{id} 와 같다 — 줄 · 차례 · 여유 값."""
    sid = milestone_kit.late(session)
    win = client.get(f"/api/schedules/{sid}", headers=admin).json()
    session.expire_all()
    blk = await report_kit.one(session, sid, "critical_path")
    want = sorted((a for a in win["activities"] if a["kind"] == "task" and a["critical"] and not a["actual_finish"]),
                  key=lambda a: a["es"])
    assert blk.tables[0].rows == [[a["name"], fmt.format_date(a["es"], "YYYY.MM.DD"), fmt.format_date(a["ef"], "YYYY.MM.DD"),
                                   str(a["od"]), str(a["tf"])] for a in want]
    assert want and f"남은 크리티컬 작업 {len(want)}개 · 여유가 음수인 작업 {win['summary']['negative_float_count']}개" == blk.lead


def test_finished_tasks_are_left_out(session, monkeypatch):
    sid = milestone_kit.late(session)

    def finish_a(view):
        next(a for a in view["activities"] if a["id"] == "A")["actual_finish"] = "2027-03-05"
    _patch_view(monkeypatch, finish_a)
    blk = critical_path.build(report_kit.sec("critical_path"), report_kit.ctx(session, sid))
    assert [r[0] for r in blk.tables[0].rows] == ["골조 공사", "마감 공사"] and blk.lead.startswith("남은 크리티컬 작업 2개")


def test_rows_follow_start_order_not_schedule_order(session, monkeypatch):
    sid = milestone_kit.late(session)
    _patch_view(monkeypatch, lambda v: v["activities"].reverse())
    blk = critical_path.build(report_kit.sec("critical_path"), report_kit.ctx(session, sid))
    assert [r[0] for r in blk.tables[0].rows] == ["기초 공사", "골조 공사", "마감 공사"]


def test_non_critical_tasks_are_left_out(session, monkeypatch):
    sid = milestone_kit.late(session)

    def relax_b(view):
        next(a for a in view["activities"] if a["id"] == "B")["critical"] = False
    _patch_view(monkeypatch, relax_b)
    blk = critical_path.build(report_kit.sec("critical_path"), report_kit.ctx(session, sid))
    assert [r[0] for r in blk.tables[0].rows] == ["기초 공사", "마감 공사"]


def test_negative_float_count_is_the_view_summary(session, monkeypatch):
    sid = milestone_kit.late(session)

    def neg(view):
        view["summary"]["negative_float_count"] = 2
        next(a for a in view["activities"] if a["id"] == "C")["tf"] = -2
    _patch_view(monkeypatch, neg)
    blk = critical_path.build(report_kit.sec("critical_path"), report_kit.ctx(session, sid))
    assert blk.lead == "남은 크리티컬 작업 3개 · 여유가 음수인 작업 2개" and blk.tables[0].rows[2][4] == "−2"


def test_cap_keeps_the_first_and_counts_the_rest(session, monkeypatch):
    sid = milestone_kit.late(session)
    monkeypatch.setattr(critical_path, "CAP", 2)
    blk = critical_path.build(report_kit.sec("critical_path"), report_kit.ctx(session, sid))
    t = blk.tables[0]
    assert [r[0] for r in t.rows] == ["기초 공사", "골조 공사"] and t.more == 1
    assert blk.lead.startswith("남은 크리티컬 작업 3개")  # 자르기 전 전체
    # Task 28(묶음 C 고침): 상한에서 잘랐을 때 lead 가 무엇을 남겼는지 말한다 — 시작이 빠른 순으로 앞의 것
    assert blk.lead.endswith(" — 표는 시작이 빠른 순 2개")


def test_lead_names_the_cut_only_when_rows_were_cut(session):
    sid = milestone_kit.late(session)
    blk = critical_path.build(report_kit.sec("critical_path"), report_kit.ctx(session, sid))  # 3줄 — 상한 20 안
    assert blk.tables[0].more == 0 and "시작이 빠른 순" not in blk.lead and critical_path.CAP == 20


def test_no_remaining_critical_task_is_one_line(session, monkeypatch):
    sid = milestone_kit.late(session)

    def none(view):
        for a in view["activities"]:
            a["critical"] = False
    _patch_view(monkeypatch, none)
    blk = critical_path.build(report_kit.sec("critical_path"), report_kit.ctx(session, sid))
    assert (blk.text, blk.tables, blk.lead) == ("남은 크리티컬 작업이 없습니다", [], "")


def test_two_sections_read_the_view_once(session, monkeypatch):
    sid = milestone_kit.late(session)
    calls, real = [], progress_service.read_schedule
    monkeypatch.setattr(progress_service, "read_schedule", lambda *a: calls.append(a) or real(*a))
    secs = [report_kit.sec("critical_path", id="a"), report_kit.sec("critical_path", id="b")]
    built = bindings.build_all(secs, report_kit.ctx(session, sid))
    assert len(calls) == 1 and built[0].tables == built[1].tables


def test_building_writes_nothing(session):
    sid = milestone_kit.late(session)
    c = report_kit.ctx(session, sid)
    c.view()
    session.commit()
    writes = []

    def spy(conn, cursor, statement, *a):
        if statement.lstrip().split()[0].upper() in {"INSERT", "UPDATE", "DELETE", "REPLACE"}:
            writes.append(statement)
    engine = session.get_bind()
    event.listen(engine, "before_cursor_execute", spy)
    try:
        blk = critical_path.build(report_kit.sec("critical_path"), c)
    finally:
        event.remove(engine, "before_cursor_execute", spy)
    assert blk.tables[0].rows and writes == []
    assert not (session.new or session.dirty or session.deleted)


async def test_template_without_the_binding_does_not_build_it(session, monkeypatch):
    calls = []
    monkeypatch.setattr(critical_path, "build", lambda *a: calls.append(1))
    sid = milestone_kit.late(session)
    await report_kit.one(session, sid, "plan_variance", kind="kpi")
    assert calls == []


def test_registry_entry():
    s = registry.spec_of("critical_path")
    assert (s.label, s.group, s.kind, s.half, s.window) == ("크리티컬 패스", "위험·조건", "table", False, "gantt")
    assert s.words == ("주공정", "크리티컬", "criticalpath", "임계경로")
    # Task 28(R-37): 한 줄 설명이 무엇을 보이지 않는지까지 말한다 — 앞머리는 그대로, 전체 글은 test_report_learn_bindings 가 본다
    assert s.hint.startswith("남은 크리티컬 작업 전체를 시작 순으로")


@pytest.mark.parametrize("heading", ["7. 주공정 현황", "크리티컬 패스", "Critical Path", "임계 경로"])
def test_learning_words(heading):
    assert learn_outline.infer_binding(heading) == ("table", "critical_path")


def test_plain_number_uses_the_report_minus():
    assert [fmt.plain_number(n) for n in (-2, 0, 5)] == ["\u22122", "0", "5"]


async def test_negative_float_agrees_with_the_schedule_screen(client, admin, session):
    """마감 기한이 계산된 준공보다 앞서 여유가 음수인 일정 — 일정 창(GET /api/schedules/{id})과 같은 값(부호만 U+2212 로)."""
    sid = milestone_kit.store(session, milestone_kit.base(), [milestone_kit.cond("finish_by", "2027-03-24")])
    win = client.get(f"/api/schedules/{sid}", headers=admin).json()
    session.expire_all()
    blk = await report_kit.one(session, sid, "critical_path")
    want = sorted((a for a in win["activities"] if a["kind"] == "task" and a["critical"] and not a["actual_finish"]),
                  key=lambda a: a["es"])
    assert any(a["tf"] < 0 for a in want)
    assert [r[4] for r in blk.tables[0].rows] == [str(a["tf"]).replace("-", "\u2212") for a in want]
    assert [r[3] for r in blk.tables[0].rows] == [str(a["od"]) for a in want]
    assert blk.lead.endswith(f"여유가 음수인 작업 {win['summary']['negative_float_count']}개")
    assert win["summary"]["negative_float_count"] > 0
