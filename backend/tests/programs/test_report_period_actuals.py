"""⑭ 기간 안의 실적(period_actuals): 보고 기간 [시작, cut] 안에 실제로 착수 · 완료한 작업과 기간 시작 때의 버전 이후 진도가
바뀐 작업. 날짜 · 진도는 공정률 창과 같은 읽기(progress_service.bars_of(view))에서, 차이는 같은 달력 · 꼬리표의 근무일 셈에서.
시작 버전 = 저장된 Data Date 가 기간 시작보다 앞인 버전 가운데 가장 큰 번호(created_at 은 쓰지 않는다)."""

from dataclasses import replace
from datetime import date

import pytest
from sqlalchemy import event

from app.core.calendar import WorkCalendar
from app.programs.progress import service as progress_service
from app.programs.reports import fmt, learn_outline, period, registry
from app.programs.reports.bindings import period_actuals
from app.store import diff as diff_store
from tests import milestone_kit, report_kit

LATE_CONDS = [milestone_kit.cond("finish_by", "2027-04-09"), milestone_kit.cond("milestone_by", "2027-03-22", "M2")]


@pytest.fixture(autouse=True)
def fake_llm(monkeypatch):
    monkeypatch.setenv("CHRONOS_FAKE_LLM", "1")


def _save(session, sid: int, data_date: date, *, base=None, conds=LATE_CONDS, **acts) -> int:
    """지금 버전 다음 버전 — base(기본: 밀린 일정 v2)에 Data Date 와 작업별 칸(acts = {id: {칸: 값}})을 바꿔 저장. 새 버전 번호."""
    s = base or milestone_kit.slipped(milestone_kit.base())
    s = replace(s, data_date=data_date, activities=tuple(replace(a, **acts.get(a.id, {})) for a in s.activities))
    n = milestone_kit.save_now(session, sid, s, conds)
    session.commit()
    return n


def test_start_version_is_the_last_one_whose_data_date_is_before_the_start(session):
    sid = milestone_kit.late(session)  # v1 = Plan(Data Date 없음) · v2 = Data Date 3/3
    assert period.start_version(session, sid, date(2027, 3, 4)) == 2
    assert period.start_version(session, sid, date(2027, 3, 3)) is None  # 같은 날은 「앞」이 아니다
    assert period.start_version(session, sid, date(2027, 3, 1)) is None  # v1 은 Data Date 가 없다
    assert _save(session, sid, date(2027, 3, 8), A={"progress": 0.6}) == 3
    assert period.start_version(session, sid, date(2027, 3, 9)) == 3
    assert period.start_version(session, sid, date(2027, 3, 8)) == 2
    assert period.start_version(session, sid + 1, date(2027, 3, 9)) is None  # 다른 일정의 버전은 보지 않는다


def test_start_version_reads_only_the_number_and_the_data_date(session):
    sid = milestone_kit.late(session)
    seen = []

    def spy(conn, cursor, statement, *a):
        seen.append(statement)
    engine = session.get_bind()
    event.listen(engine, "before_cursor_execute", spy)
    try:
        period.start_version(session, sid, date(2027, 3, 4))
    finally:
        event.remove(engine, "before_cursor_execute", spy)
    # 고르는 칸은 번호와 Data Date 하나뿐 — 스냅숏 통째 · 실제 시각(created_at)은 읽지 않는다
    assert len(seen) == 1 and seen[0].split("FROM")[0].split() == [
        "SELECT", "schedule_versions.n,", "CAST(JSON_EXTRACT(schedule_versions.snapshot_json,", "?)", "AS", "VARCHAR)", "AS", "anon_1"]


D = date  # 줄임


def _span(data_date: date, start: date | None = None, end: date | None = None) -> period.Period:
    return period.resolve(data_date, "monthly", start, end)


def _actuals(session) -> int:
    """late + v3(Data Date 3/10): A 실제 3/1~3/5(진도 1) · B 실제 착수 3/8(진도 0.2) · M1 실제 완료 3/5. v2 = Data Date 3/3 ·
    A 착수 3/1 · 진도 0.2. Plan: A 3/1~3/5 · B 3/8~3/19 · C 3/22~3/26."""
    sid = milestone_kit.late(session)
    _save(session, sid, D(2027, 3, 10), A={"actual_finish": D(2027, 3, 5), "progress": 1.0, "rd": 0},
          B={"actual_start": D(2027, 3, 8), "progress": 0.2, "rd": 8}, M1={"actual_finish": D(2027, 3, 5)})
    return sid


async def _blk(session, sid: int, span: period.Period):
    return await report_kit.one(session, sid, "period_actuals", period=span)


async def test_started_in_period(session):
    assert learn_outline.infer_binding("3. 금월 추진 실적") == ("table", "period_actuals")
    sid = milestone_kit.late(session)  # A 실제 착수 3/1 · 기준일 3/3 · v1 에는 Data Date 가 없다
    blk = await _blk(session, sid, _span(D(2027, 3, 3)))
    # 전체 검토 M-4: 시작 버전이 없으면 「진도 변화 0개」를 말하지 않는다(0 이라 하고 싣지 않았다고도 하던 것)
    assert blk.lead == ("2027.03.01~2027.03.31(기준일 2027.03.03 까지) 착수 1개 · 완료 0개"
                        " · 기간 시작 때의 버전이 없어 진도 변화는 싣지 않았습니다")
    # R-31: 진도의 둘째 값은 「지금」이 아니라 기간 끝(cut 때의 버전) — 열 이름이 그것을 말한다
    assert blk.tables[0].columns == ["구분", "작업", "실적 날짜", "Plan 날짜", "차이(근무일)", "진도(기간 시작 → 기간 끝)"]
    # 칸은 글(schemas.Cell) — 지시서의 수 0 은 「0」. 차이 글은 공정률 창 마일스톤 표의 「차이」(signed(delta, 0)) 꼴
    assert blk.tables[0].rows == [["착수", "기초 공사", "2027.03.01", "2027.03.01", "0", "—"]]
    assert (blk.tables[0].more, blk.text, blk.width) == (0, "", "full")
    report_kit.golden("period_actuals", blk)


async def test_progress_change_needs_a_version_before_the_period(session):
    sid = milestone_kit.late(session)  # v2: Data Date 3/3 · A 진도 0.2
    assert _save(session, sid, D(2027, 3, 8), A={"progress": 0.6}) == 3  # v3: Data Date 3/8 · A 진도 0.6
    assert period.start_version(session, sid, D(2027, 3, 4)) == 2 and period.start_version(session, sid, D(2027, 3, 1)) is None
    blk = await _blk(session, sid, _span(D(2027, 3, 8), D(2027, 3, 4), D(2027, 3, 31)))
    assert blk.tables[0].rows == [["진행", "기초 공사", "—", "—", "—", "20 → 60%"]]  # 착수 3/1 은 기간 밖
    # R-31: lead 가 두 기준 버전과 그 Data Date 를 말한다(끝 = Data Date ≤ cut 3/8 인 가장 큰 번호 v3)
    assert blk.lead == ("2027.03.04~2027.03.31(기준일 2027.03.08 까지) 착수 0개 · 완료 0개 · 진도 변화 1개"
                        " · 진도 v2(2027.03.03) → v3(2027.03.08)")


async def test_finish_row_uses_the_progress_calendar(session):
    sid = milestone_kit.late(session)
    _save(session, sid, D(2027, 3, 9), A={"actual_finish": D(2027, 3, 9), "progress": 1.0, "rd": 0})
    blk = await _blk(session, sid, _span(D(2027, 3, 9)))
    rows = blk.tables[0].rows
    assert rows == [["착수·완료", "기초 공사", "2027.03.09", "2027.03.05", "+2", "—"]]  # 완료일이 기준일(= cut) 그날
    # 차이 = 공정률 창의 forecast_delta(같은 달력 · 꼬리표) = WorkCalendar.workdays_between(3/5, 3/9, tags) = 2
    c = report_kit.ctx(session, sid)
    a = next(b for b in progress_service.bars_of(c.view()) if b.id == "A")
    assert progress_service.forecast_delta(c.calendar(), a, a.plan_finish) == 2
    assert WorkCalendar(milestone_kit.CAL5).workdays_between(D(2027, 3, 5), D(2027, 3, 9), a.tags) == 2


@pytest.mark.parametrize("start, end", [(D(2027, 6, 1), D(2027, 6, 30)),  # 기간 전체가 기준일 뒤(cut < 시작, R-28)
                                        (D(2027, 2, 1), D(2027, 2, 28))])  # 기간에 실적이 없다
async def test_nothing_in_period(session, start, end):
    blk = await _blk(session, milestone_kit.late(session), _span(D(2027, 3, 3), start, end))
    assert blk.tables == [] and blk.text == "이 기간에 착수·완료한 작업이 없습니다" and blk.lead == ""


async def test_period_after_the_data_date_reads_no_versions(session, monkeypatch):
    """R-28 — 기간 전체가 기준일 뒤면 실적을 거르지도 버전을 읽지도 않고 빈 글(오류가 아니다)."""
    sid = _actuals(session)
    calls = []
    monkeypatch.setattr(period, "start_version", lambda *a, **k: calls.append("start_version"))
    blk = await _blk(session, sid, _span(D(2027, 3, 10), D(2027, 4, 1), D(2027, 4, 30)))
    assert (blk.text, blk.tables, calls) == ("이 기간에 착수·완료한 작업이 없습니다", [], [])


async def test_actuals_after_the_data_date_are_not_shown(session):
    """기간 끝(3/31)이 기준일(3/10) 뒤면 cut = 기준일 — 기준일 뒤에 적힌 실적(B 착수 3/12)은 싣지 않는다."""
    sid = milestone_kit.late(session)
    _save(session, sid, D(2027, 3, 10), A={"actual_finish": D(2027, 3, 5), "progress": 1.0, "rd": 0},
          B={"actual_start": D(2027, 3, 12), "progress": 0.1, "rd": 9})
    blk = await _blk(session, sid, _span(D(2027, 3, 10)))
    assert blk.tables[0].rows == [["착수·완료", "기초 공사", "2027.03.05", "2027.03.05", "0", "—"]]


async def test_milestones_are_not_rows(session):
    blk = await _blk(session, _actuals(session), _span(D(2027, 3, 10), D(2027, 3, 1), D(2027, 3, 31)))
    assert "기초 완료" not in [r[1] for r in blk.tables[0].rows]  # M1 실제 완료 3/5 — 마일스톤은 ①
    assert [r[1] for r in blk.tables[0].rows] == ["기초 공사", "골조 공사"]


NO_START = " · 기간 시작 때의 버전이 없어 진도 변화는 싣지 않았습니다"  # 이때는 「진도 변화 0개」가 없다(전체 검토 M-4)


@pytest.mark.parametrize("start, end, lead, rows", [
    # 전날 착수 · 기간 안 완료 → 「완료」(착수는 세지 않는다). B 는 기간 첫날 뒤 착수
    (D(2027, 3, 2), D(2027, 3, 31), "2027.03.02~2027.03.31(기준일 2027.03.10 까지) 착수 1개 · 완료 1개" + NO_START,
     [["완료", "기초 공사", "2027.03.05", "2027.03.05", "0", "—"], ["착수", "골조 공사", "2027.03.08", "2027.03.08", "0", "—"]]),
    # 기간 첫날 착수(B 3/8)는 든다. R-31: 기간 앞(3/5)에 끝난 A 는 시작 버전 v2(3/3) 이후 진도가 바뀌었어도 「진행」이 아니다
    # (옛 기대는 「진행 20 → 100%」 — 기간 밖의 진도였다)
    (D(2027, 3, 8), D(2027, 3, 31), ("2027.03.08~2027.03.31(기준일 2027.03.10 까지) 착수 1개 · 완료 0개 · 진도 변화 0개"
                                     " · 진도 v2(2027.03.03) → v3(2027.03.10)"),
     [["착수", "골조 공사", "2027.03.08", "2027.03.08", "0", "—"]]),
    # cut = 끝 3/5(기준일 3/10 앞): 그날 완료한 A 는 든다, cut 뒤 착수(B 3/8)는 빠진다
    (D(2027, 3, 1), D(2027, 3, 5), "2027.03.01~2027.03.05 착수 1개 · 완료 1개" + NO_START,
     [["착수·완료", "기초 공사", "2027.03.05", "2027.03.05", "0", "—"]]),
    # cut = 3/4: 완료(3/5)가 cut 뒤라 착수만
    (D(2027, 3, 1), D(2027, 3, 4), "2027.03.01~2027.03.04 착수 1개 · 완료 0개" + NO_START,
     [["착수", "기초 공사", "2027.03.01", "2027.03.01", "0", "—"]]),
    # 하루짜리 기간(3/5 ~ 3/5): 그날 완료한 A. R-31: 끝 기준 = Data Date ≤ cut 3/5 인 가장 큰 번호 = v2(시작과 같다) —
    # 기간 안에 저장된 버전이 없어 진도 변화 없음(옛 기대의 B 「0 → 20%」는 cut 뒤 3/8 착수의 진도였다)
    (D(2027, 3, 5), D(2027, 3, 5), "2027.03.05~2027.03.05 착수 0개 · 완료 1개 · 진도 변화 0개 · 진도 v2(2027.03.03) → v2(2027.03.03)",
     [["완료", "기초 공사", "2027.03.05", "2027.03.05", "0", "—"]]),
])
async def test_period_edges_are_inclusive(session, start, end, lead, rows):
    blk = await _blk(session, _actuals(session), _span(D(2027, 3, 10), start, end))
    assert (blk.lead, blk.tables[0].rows) == (lead, rows)


def _many(session) -> int:
    """작업 19개(T01~T19 각 5일 한 줄, Plan T01 3/1~3/5 · T02 3/8~3/12 · T03 3/15~3/19 · T04 3/22~3/26 · T05 3/29~4/2).
    v2(Data Date 3/3): T01 착수 3/1 진도 0.4 · T02 착수 3/3 진도 0.1. v3(Data Date 3/24): T01 진도 0.9(안 끝남) ·
    T02 완료 3/11 · T03 3/15~3/19 · T04 착수 3/23 · T05 착수 3/22."""
    plan = milestone_kit.many_base()
    sid = milestone_kit.store(session, plan, [], slip=False)
    _save(session, sid, D(2027, 3, 3), base=plan, conds=[], T01={"actual_start": D(2027, 3, 1), "progress": 0.4},
          T02={"actual_start": D(2027, 3, 3), "progress": 0.1})
    _save(session, sid, D(2027, 3, 24), base=plan, conds=[], T01={"actual_start": D(2027, 3, 1), "progress": 0.9},
          T02={"actual_start": D(2027, 3, 3), "actual_finish": D(2027, 3, 11), "progress": 1.0},
          T03={"actual_start": D(2027, 3, 15), "actual_finish": D(2027, 3, 19), "progress": 1.0},
          T04={"actual_start": D(2027, 3, 23), "progress": 0.2}, T05={"actual_start": D(2027, 3, 22), "progress": 0.1})
    return sid


MANY_ROWS = [["완료", "토공 공사 2", "2027.03.11", "2027.03.12", "−1", "—"],
             ["착수·완료", "토공 공사 3", "2027.03.19", "2027.03.19", "0", "—"],
             ["착수", "기초 공사 1", "2027.03.22", "2027.03.29", "−5", "—"],  # 날짜 순 — 일정 차례(T04 앞)가 아니다
             ["착수", "토공 공사 4", "2027.03.23", "2027.03.22", "+1", "—"],
             ["진행", "토공 공사 1", "—", "—", "—", "40 → 90%"]]
MANY_LEAD = ("2027.03.04~2027.03.31(기준일 2027.03.24 까지) 착수 3개 · 완료 2개 · 진도 변화 1개"
             " · 진도 v2(2027.03.03) → v3(2027.03.24)")


async def test_order_is_finish_then_both_then_start_then_progress(session):
    blk = await _blk(session, _many(session), _span(D(2027, 3, 24), D(2027, 3, 4)))
    assert (blk.lead, blk.tables[0].rows, blk.tables[0].more) == (MANY_LEAD, MANY_ROWS, 0)


async def test_cap_drops_progress_then_start_rows_and_keeps_the_counts(session, monkeypatch):
    monkeypatch.setattr(period_actuals, "CAP", 3)
    blk = await _blk(session, _many(session), _span(D(2027, 3, 24), D(2027, 3, 4)))
    assert (blk.lead, blk.tables[0].rows, blk.tables[0].more) == (MANY_LEAD, MANY_ROWS[:3], 2)


async def test_values_are_the_progress_windows(session):
    """기간이 실적 전체를 덮으면 착수 · 완료 수 = 공정률 창 「작업」 카드의 수(counts), 날짜 = 같은 읽기(bars_of(view)),
    완료 줄의 차이 = forecast_delta(공정률 창 마일스톤 표와 같은 셈)."""
    sid = _many(session)
    blk = await _blk(session, sid, _span(D(2027, 3, 24), D(2027, 3, 1)))
    counts = progress_service.progress(session, sid, "month").counts
    assert blk.lead.endswith(f"착수 {counts.done + counts.in_progress}개 · 완료 {counts.done}개" + NO_START)
    c = report_kit.ctx(session, sid)
    bars = {b.id: b for b in progress_service.bars_of(c.view())}
    names = {a["id"]: a["name"] for a in c.view()["activities"]}
    rows = {r[1]: r for r in blk.tables[0].rows}
    for i in ("T02", "T03"):
        b = bars[i]
        assert rows[names[i]][2:5] == [c.day(b.actual_finish), c.day(b.plan_finish),
                                       period_actuals.signed(progress_service.forecast_delta(c.calendar(), b, b.plan_finish))]
    for i in ("T01", "T04", "T05"):
        b = bars[i]
        assert rows[names[i]][2:5] == [c.day(b.actual_start), c.day(b.plan_start),
                                       period_actuals.signed(c.calendar().workdays_between(b.plan_start, b.actual_start, b.tags))]


@pytest.mark.parametrize("n, text", [(2, "+2"), (0, "0"), (-5, "−5"), (None, "—")])
def test_difference_text_is_the_progress_windows(n, text):
    assert period_actuals.signed(n) == text  # 공정률 창 MilestoneTable 「차이」: signed(delta, 0), 없으면 —
    if n is not None:  # M-2: 부호 규칙은 fmt 하나 — signed_days 는 같은 수 글에 「일」을 붙인 것
        assert fmt.signed_number(n) == text and fmt.signed_days(n) == text + "일"


async def test_without_a_period_the_default_range_of_the_data_date(session):
    sid = _actuals(session)
    blk = await report_kit.one(session, sid, "period_actuals")  # 생성기를 바로 부르는 길 — Ctx.period 가 None
    assert blk == await _blk(session, sid, _span(D(2027, 3, 10)))


async def test_no_plan_date_means_no_difference(session, monkeypatch):
    sid = milestone_kit.late(session)
    real = progress_service.bars_of
    monkeypatch.setattr(progress_service, "bars_of", lambda v: [replace(b, plan_start=None) for b in real(v)])
    blk = await _blk(session, sid, _span(D(2027, 3, 3)))
    assert blk.tables[0].rows == [["착수", "기초 공사", "2027.03.01", "—", "—", "—"]]


def test_registry_entry():
    s = registry.spec_of("period_actuals")
    assert (s.label, s.group, s.kind, s.half, s.window) == ("기간 안의 실적", "실적·변경", "table", False, "progress")
    assert s.words == ("금월실적", "당월실적", "금회실적", "추진실적", "수행실적", "주요실적", "분기실적")
    # Task 28(R-37): 한 줄 설명이 무엇을 보이지 않는지까지 말한다 — 앞머리는 그대로, 전체 글은 test_report_learn_bindings 가 본다
    assert s.hint.startswith("보고 기간 안에 착수·완료한 작업과 진도가 바뀐 작업")


@pytest.mark.parametrize("heading", ["4. 금월 추진 실적", "당월 실적", "금회 실적 현황", "수행 실적", "주요 실적", "분기 실적"])
def test_learning_words(heading):
    assert learn_outline.infer_binding(heading) == ("table", "period_actuals")


def test_building_writes_nothing(session):
    sid = _actuals(session)
    c = report_kit.ctx(session, sid, period=_span(D(2027, 3, 10), D(2027, 3, 8)))
    c.progress(), c.view()  # 생성기 · 다른 블록이 먼저 읽는 것 — 이 블록이 더 하는 것만 본다
    writes = []

    def spy(conn, cursor, statement, *a):
        if statement.lstrip().split()[0].upper() in {"INSERT", "UPDATE", "DELETE", "REPLACE"}:
            writes.append(statement)
    engine = session.get_bind()
    event.listen(engine, "before_cursor_execute", spy)
    try:
        blk = period_actuals.build(report_kit.sec("period_actuals"), c)
    finally:
        event.remove(engine, "before_cursor_execute", spy)
    # R-31 뒤 이 기간(3/8~)에는 진도 변화 줄이 없지만 두 기준 버전(v2 · v3)은 읽었다
    assert blk.lead.endswith("진도 v2(2027.03.03) → v3(2027.03.10)") and writes == []
    assert not (session.new or session.dirty or session.deleted)


async def test_template_without_the_binding_reads_nothing_new(session, monkeypatch):
    calls = []
    monkeypatch.setattr(period, "start_version", lambda *a, **k: calls.append("start_version"))
    monkeypatch.setattr(diff_store, "schedule_changes", lambda *a, **k: calls.append("schedule_changes"))
    await report_kit.one(session, _actuals(session), "plan_variance", kind="kpi")
    assert calls == []
    await report_kit.one(session, _actuals(session), "period_actuals")  # 같은 가짜가 이 블록에서는 불린다(시험이 실패할 수 있다)
    assert calls == ["start_version"]


def test_end_version_is_the_last_one_whose_data_date_is_on_or_before_the_cut(session):
    sid = milestone_kit.late(session)  # v1 Data Date 없음 · v2 3/3
    assert period.end_version(session, sid, D(2027, 3, 2)) is None
    assert period.end_version(session, sid, D(2027, 3, 3)) == 2  # 같은 날도 든다(cut 날의 실적은 기간 안)
    _save(session, sid, D(2027, 3, 8), A={"progress": 0.6})
    assert (period.end_version(session, sid, D(2027, 3, 7)), period.end_version(session, sid, D(2027, 3, 8))) == (2, 3)


async def test_versions_sharing_a_data_date_take_the_larger_number(session):
    """같은 Data Date 로 두 번 저장했으면 번호가 큰(나중에 고친) 것이 그날의 버전이다 — 시작 · 끝 모두."""
    sid = milestone_kit.late(session)  # v2: 3/3 · A 0.2
    _save(session, sid, D(2027, 3, 3), A={"progress": 0.3})  # v3: 3/3 다시 · A 0.3
    _save(session, sid, D(2027, 3, 10), A={"progress": 0.7})  # v4: 3/10 · A 0.7
    assert period.start_version(session, sid, D(2027, 3, 4)) == 3 and period.end_version(session, sid, D(2027, 3, 3)) == 3
    blk = await _blk(session, sid, _span(D(2027, 3, 10), D(2027, 3, 4)))
    assert blk.tables[0].rows == [["진행", "기초 공사", "—", "—", "—", "30 → 70%"]]
    assert blk.lead.endswith("진도 변화 1개 · 진도 v3(2027.03.03) → v4(2027.03.10)")


def test_data_date_moved_backwards_is_chosen_by_number(session):
    """Data Date 가 뒤로 간 버전(v4 = 3/2, v3 = 3/12 뒤): 날짜 조건을 채우는 버전 가운데 번호가 가장 큰 것 — 날짜끼리
    견주지 않는다. 일정의 기록은 번호 차례로 쌓이고, 나중 저장이 그날까지의 실적에 대한 마지막 말이기 때문이다."""
    sid = milestone_kit.late(session)  # v2: 3/3
    _save(session, sid, D(2027, 3, 12), A={"progress": 0.8})  # v3: 3/12
    _save(session, sid, D(2027, 3, 2), A={"progress": 0.8})  # v4: 3/2 (되돌림)
    assert period.start_version(session, sid, D(2027, 3, 4)) == 4  # v2 · v4 가 3/4 앞 → 4
    assert period.end_version(session, sid, D(2027, 3, 10)) == 4  # v2 · v4 가 3/10 까지 → 4
    assert period.end_version(session, sid, D(2027, 3, 12)) == 4  # 셋 모두 → 4(3/12 의 v3 이 아니다)


def _feb(session) -> int:
    """1/25(월) 시작 작업 19개(T01 1/25~1/29 · T02 2/1~2/5 · T03 2/8~2/12 · T04 2/15~2/19 · T05 2/22~2/26 · T06 3/1~3/5).
    v2(1/29): T01 착수 1/25 진도 0.6. v3(2/26): T01 0.9 · T02 2/1~2/5 · T03 착수 2/8 0.5.
    v4(3/31): T01 완료 3/2 · T03 완료 3/10 · T04 3/1~3/5(3월에 착수 · 완료) · T05 착수 3/15 0.3. v5(4/9): v4 + T06 착수 4/5 0.1."""
    plan = replace(milestone_kit.many_base(), start=D(2027, 1, 25))
    sid = milestone_kit.store(session, plan, [], slip=False)
    t01 = {"actual_start": D(2027, 1, 25)}
    _save(session, sid, D(2027, 1, 29), base=plan, conds=[], T01={**t01, "progress": 0.6})
    feb = {"T01": {**t01, "progress": 0.9}, "T02": {"actual_start": D(2027, 2, 1), "actual_finish": D(2027, 2, 5), "progress": 1.0},
           "T03": {"actual_start": D(2027, 2, 8), "progress": 0.5}}
    _save(session, sid, D(2027, 2, 26), base=plan, conds=[], **feb)
    return sid


def _march_and_april(session, sid: int) -> None:
    plan = replace(milestone_kit.many_base(), start=D(2027, 1, 25))
    mar = {"T01": {"actual_start": D(2027, 1, 25), "actual_finish": D(2027, 3, 2), "progress": 1.0},
           "T02": {"actual_start": D(2027, 2, 1), "actual_finish": D(2027, 2, 5), "progress": 1.0},
           "T03": {"actual_start": D(2027, 2, 8), "actual_finish": D(2027, 3, 10), "progress": 1.0},
           "T04": {"actual_start": D(2027, 3, 1), "actual_finish": D(2027, 3, 5), "progress": 1.0},
           "T05": {"actual_start": D(2027, 3, 15), "progress": 0.3}}
    _save(session, sid, D(2027, 3, 31), base=plan, conds=[], **mar)
    _save(session, sid, D(2027, 4, 9), base=plan, conds=[], **mar, T06={"actual_start": D(2027, 4, 5), "progress": 0.1})


FEB_ROWS = [["착수·완료", "토공 공사 2", "2027.02.05", "2027.02.05", "0", "—"],
            ["착수", "토공 공사 3", "2027.02.08", "2027.02.08", "0", "—"],
            ["진행", "토공 공사 1", "—", "—", "—", "60 → 90%"]]
FEB_COUNTS = "착수 2개 · 완료 1개 · 진도 변화 1개 · 진도 v2(2027.01.29) → v3(2027.02.26)"


async def test_february_report_regenerated_in_april_keeps_its_rows(session):
    """R-31: 2월 보고서를 4월(지금 버전 v5, Data Date 4/9)에 다시 만들어도 진행 줄은 2월 안의 진도(v2 → v3)만 —
    처음 2월에 만든 것과 줄이 같다. 다시 만들기의 기간 = resolve(4/9, 월간, 저장된 2/1, 2/28)(service.regenerate_report)."""
    sid = _feb(session)
    first = await _blk(session, sid, _span(D(2027, 2, 26)))  # 2월에 만든 것(지금 버전 v3)
    assert (first.lead, first.tables[0].rows) == (f"2027.02.01~2027.02.28(기준일 2027.02.26 까지) {FEB_COUNTS}", FEB_ROWS)
    _march_and_april(session, sid)
    again = await _blk(session, sid, _span(D(2027, 4, 9), D(2027, 2, 1), D(2027, 2, 28)))
    # 기간 글만 다르다 — 기준일(4/9)이 기간 끝 뒤라 「(기준일 … 까지)」가 없다(period.text)
    assert (again.lead, again.tables[0].rows) == (f"2027.02.01~2027.02.28 {FEB_COUNTS}", FEB_ROWS)
    assert "토공 공사 4" not in [r[1] for r in again.tables[0].rows]  # 3월에 착수 · 완료한 작업은 2월 보고서에 없다


async def test_task_started_after_the_cut_is_not_a_progress_row(session):
    """R-31: 진행 줄도 착수 · 완료 줄과 같은 실적 날짜(지금 view)로 거른다 — cut 때의 버전(v3)에는 B 진도 0.2 가 있어도,
    뒤 버전(v4)이 B 의 실제 착수를 cut 뒤(3/12)로 고쳤으면 그 진도는 기간 안의 것이 아니다."""
    sid = milestone_kit.late(session)  # v2: 3/3
    _save(session, sid, D(2027, 3, 10), B={"actual_start": D(2027, 3, 8), "progress": 0.2, "rd": 8})  # v3
    _save(session, sid, D(2027, 3, 20), B={"actual_start": D(2027, 3, 12), "progress": 0.5, "rd": 5})  # v4(지금)
    blk = await _blk(session, sid, _span(D(2027, 3, 20), D(2027, 3, 4), D(2027, 3, 10)))
    assert (blk.text, blk.tables) == ("이 기간에 착수·완료한 작업이 없습니다", [])
