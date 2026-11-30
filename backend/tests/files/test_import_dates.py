"""원본 날짜 지키기(app.files.schedule_import, Task 5): 날짜에서 기간(근무일) · 선행 없는 작업 시작 고정 · 원본 대조.

달력은 이 코드베이스의 분야 달력(construction: 주 6일, 2027-03-01 삼일절). 날짜·기간은 코드가 파일에서 센다 — LLM 은
색 없는 간트 줄의 추정 한 번만(대본). 자료는 모두 가상(5층 사무동 신축).
"""

from datetime import date

import pytest
from sqlalchemy import select

from app.agent.generation import generate
from app.core.cpm import CpmResult, CpmRow
from app.core.model import Activity, CalendarSpec, Constraint, Relation, Schedule
from app.files.schedule_import import (
    BLANK_LIMIT,
    CALENDAR_UNDATED,
    DATES_WIN,
    MAX_OD,
    Grid,
    ImportedRow,
    ImportedRows,
    ImportProblem,
    Layout,
    Plan,
    Timeline,
    calendar_of,
    check_blanks,
    convert,
    date_diffs,
    off_day_rows,
    read_grid,
    settle,
    table_from,
)
from app.files.schedule_reading import rows_from_reading
from app.llm.client import LlmClient
from app.store.schedules import run
from app.store.tables import User
from app.tools.context import ToolContext
from tests.gen_doubles import reply
from tests.import_files import (
    LAYOUTS,
    PLANS,
    put_data,
    put_fixture,
    real_photo_rows,
    truth,
)
from tests.llm_doubles import add_connection
from tests.loop_doubles import ScriptedLlm

CAL = calendar_of("construction")  # 주 6일 · 대한민국 공휴일


def rows_of(*rows: ImportedRow, **more) -> ImportedRows:
    return ImportedRows("공정.csv", rows, ({"code": "0", "name": "공정.csv", "parent": None},), **more)


def row(aid: str = "A", line: int = 2, *, od=None, preds=None, start=None, finish=None) -> ImportedRow:
    return ImportedRow(line, aid, f"작업 {aid}", "0", od, preds, start, finish)


def settled(*, cal: CalendarSpec = CAL, **fields) -> ImportedRow:
    unit = {k: fields.pop(k) for k in ("duration_unit", "span_unit") if k in fields}
    return settle(rows_of(row(**fields), **unit), cal).rows[0]


def test_calendar_is_the_domain_calendar():
    assert CAL.days_per_week == 6 and date(2027, 3, 1) in CAL.holidays
    assert calendar_of("general").days_per_week == 5


def test_duration_is_counted_from_dates_on_a_six_day_week_with_a_holiday():
    r = settled(start=date(2027, 2, 27), finish=date(2027, 3, 3))  # 토 · (일) · (삼일절) · 화 · 수
    assert (r.od, r.od_from) == (3, "dates")


# 까닭: F2 — 날짜가 기간보다 앞선다(옛 test_file_duration_wins_over_dates 를 고친 것). 최종 검토 I1 — 기간 5 는 달력일 수(2/27~3/3)와
# 같아 「맞지 않는 작업」으로 세지 않는다
def test_dates_win_over_the_file_duration():
    got = settle(rows_of(row(od=5, start=date(2027, 2, 27), finish=date(2027, 3, 3))), CAL)
    assert (got.rows[0].od, got.rows[0].od_from) == (3, "dates") and DATES_WIN.format(1) not in got.notes


def test_duration_that_fits_neither_workdays_nor_calendar_days_is_counted():
    """기간 5 · 3/15(월)~3/17(수) 는 근무일 3·달력일 3 — 둘 다 아니면 「맞지 않는 작업」으로 센다(날짜를 따른다)."""
    got = settle(rows_of(row(od=5, start=date(2027, 3, 15), finish=date(2027, 3, 17))), CAL)
    assert (got.rows[0].od, got.rows[0].od_from) == (3, "dates") and DATES_WIN.format(1) in got.notes


@pytest.mark.parametrize(("od", "basis"), [(26, "work"), (23, "calendar")])
def test_duration_equal_to_either_count_is_not_a_mismatch_whatever_the_basis(od, basis):
    """최종 검토 I1: 3/15~4/9 는 근무일 23·달력일 26 — basis 와 관계없이 둘 가운데 하나와 같으면 세지 않는다(_misfit 과 같은 기준)."""
    got = settle(rows_of(row(od=od, start=date(2027, 3, 15), finish=date(2027, 4, 9)), duration_basis=basis), CAL)
    assert got.rows[0].od == 23 and not any("맞지 않는" in n for n in got.notes)


def test_matching_duration_adds_no_note():
    assert DATES_WIN.format(1) not in settle(rows_of(row(od=3, start=date(2027, 2, 27), finish=date(2027, 3, 3))), CAL).notes


# 2027-03-15(월)~04-09(금) 는 근무일 23일(일요일 셋을 뺌)·달력일 26일
def test_calendar_day_duration_that_matches_the_dates_is_not_a_mismatch():
    got = settle(rows_of(row(od=26, start=date(2027, 3, 15), finish=date(2027, 4, 9)), duration_basis="calendar"), CAL)
    assert got.rows[0].od == 23 and not any("맞지 않는" in n for n in got.notes)


def test_calendar_day_duration_with_only_a_start_is_counted_in_workdays():
    r = settle(rows_of(row(od=26, start=date(2027, 3, 15)), duration_basis="calendar"), CAL).rows[0]
    assert (r.od, r.od_from, r.finish) == (23, "file", None)


def test_calendar_day_duration_with_only_a_finish_is_counted_backwards():
    assert settle(rows_of(row(od=26, finish=date(2027, 4, 9)), duration_basis="calendar"), CAL).rows[0].od == 23


def test_work_day_duration_with_only_a_start_is_unchanged():
    assert settled(od=26, start=date(2027, 3, 15)).od == 26


def test_milestone_with_equal_dates_stays_a_milestone():  # Review Focus 1
    r = settled(od=0, start=date(2027, 3, 2), finish=date(2027, 3, 2))
    assert (r.od, r.od_from) == (0, "file")


def test_calendar_day_duration_without_dates_is_kept_and_counted():
    assert CALENDAR_UNDATED.format(1) in settle(rows_of(row(od=7), duration_basis="calendar"), CAL).notes


def test_week_unit_duration_is_not_counted_as_a_mismatch():
    """주·월 기간은 근사라 「맞지 않는 작업」으로 세지 않는다(날짜는 따른다)."""
    got = settle(rows_of(row(od=1, start=date(2027, 3, 15), finish=date(2027, 3, 19)), duration_unit="week"), CAL)
    assert (got.rows[0].od, got.rows[0].od_from) == (5, "dates") and not any("맞지 않는" in n for n in got.notes)


def test_matching_duration_keeps_the_file_as_its_source():
    """날짜에서 센 근무일이 파일 기간과 같으면 출처는 파일 그대로(가정 줄 「날짜에서 셌습니다」에 들지 않는다)."""
    r = settled(od=3, start=date(2027, 2, 27), finish=date(2027, 3, 3))
    assert (r.od, r.od_from) == (3, "file")


def test_dates_without_a_workday_keep_the_file_duration_without_counting():
    got = settle(rows_of(row(od=1, start=date(2027, 3, 7), finish=date(2027, 3, 7))), CAL)  # 일요일 하루
    assert (got.rows[0].od, got.rows[0].od_from) == (1, "file") and not any("맞지 않는" in n for n in got.notes)


def test_calendar_duration_between_dates_without_a_workday_is_kept_with_a_note():
    got = settle(rows_of(row(od=1, start=date(2027, 3, 7), finish=date(2027, 3, 7)), duration_basis="calendar"), CAL)
    assert got.rows[0].od == 1 and "2행 기간이 달력일인데 시작~종료에 근무일이 없어 그대로 썼습니다" in got.notes


def test_calendar_duration_from_one_date_without_a_workday_is_estimated():
    got = settle(rows_of(row(od=1, start=date(2027, 3, 7)), duration_basis="calendar"), CAL)  # 일요일 시작 · 달력일 1
    assert (got.rows[0].od, got.rows[0].od_from) == (None, None)
    assert "2행 시작~종료에 근무일이 없어 기간을 추정합니다" in got.notes


def _bar_gantt(ticks: list[str], **timeline) -> ImportedRows:
    """기간 열이 있는 막대 간트(주 눈금 두 칸): 3일 작업의 막대가 첫 주 칸 하나에 걸쳤다."""
    grid = Grid(1, "간트.xlsx", None, [], [(1, ["번호", "작업명", "기간", *ticks]), (2, ["1", "철근 반입", "3"])],
                fills={2: (4,)})
    layout = Layout(header_rows=[1], data_start=2,
                    timeline=Timeline(first_col="D", last_col="E", date_row=1, unit="week", **timeline))
    return convert(table_from(grid, layout), Plan(id_col="번호", name_col="작업명", duration_col="기간"))


@pytest.mark.parametrize(("ticks", "timeline", "read_by"), [
    (["2027-03-01", "2027-03-08"], {}, "file"),
    (["1주", "2주"], {"anchor_date": date(2027, 3, 1)}, "llm"),
])
def test_bar_dates_do_not_override_the_duration_column(ticks, timeline, read_by):
    """막대 눈금에서 온 날짜는 기간 칸을 덮지 않는다 — 기간 3 이 남고 「맞지 않는 작업」으로 세지 않는다."""
    raw = _bar_gantt(ticks, **timeline)
    assert (raw.rows[0].start, raw.rows[0].finish, raw.rows[0].read_by) == (date(2027, 3, 1), date(2027, 3, 7), read_by)
    got = settle(raw, CAL)
    assert (got.rows[0].od, got.rows[0].od_from) == (3, "file") and not any("맞지 않는" in n for n in got.notes)


def test_calendar_basis_is_ignored_for_week_units():
    got = settle(rows_of(row(od=2, start=date(2027, 3, 15)), duration_unit="week", duration_basis="calendar"), CAL)
    assert got.rows[0].od == 12


def test_week_span_snaps_to_workdays():
    r = settled(span_unit="week", start=date(2027, 3, 1), finish=date(2027, 3, 7))  # 월(삼일절) ~ 일
    assert (r.start, r.finish, r.od) == (date(2027, 3, 2), date(2027, 3, 6), 5)


def test_week_span_without_a_workday_is_blanked_with_a_note():
    got = settle(rows_of(row(start=date(2027, 3, 7), finish=date(2027, 3, 7)), span_unit="month"), CAL)
    assert (got.rows[0].start, got.rows[0].finish, got.rows[0].od) == (None, None, None)
    assert any(n.startswith("2행") for n in got.notes)


def test_week_and_month_units_scale_by_the_calendar():
    assert settled(od=2, duration_unit="week").od == 12
    assert settled(od=1, duration_unit="month").od == 26  # 주 6일
    assert settled(od=1, duration_unit="month", cal=calendar_of("general")).od == 22  # 주 5일


def test_converted_duration_over_the_limit_is_blanked_with_a_note():
    """리뷰 이월 1: 한도는 근무일로 바꾼 값에도 — 넘으면 그 칸만 비우고 몇 행인지 알린다(멈추지도, 그대로 두지도 않는다)."""
    got = settle(rows_of(row("A", 2, od=700), row("B", 3, od=600), duration_unit="week"), CAL)  # 4200 · 3600 근무일
    assert [(r.id, r.od) for r in got.rows] == [("A", None), ("B", 3600)] and 700 * 6 > MAX_OD >= 3600
    assert [n for n in got.notes if n.startswith("2행")] and not [n for n in got.notes if n.startswith("3행")]
    assert got.rows[0].blank and (got.duration_unit, got.span_unit) == ("day", None)


def test_settled_rows_are_in_working_days():
    """리뷰 이월 1: settle 뒤의 행은 근무일(단위 day·눈금 없음) — 주·월 단위인 채로 초안에 들어가지 않는다."""
    got = settle(rows_of(row(od=3), duration_unit="month", span_unit="week"), CAL)
    assert (got.duration_unit, got.span_unit, got.rows[0].od) == ("day", None, 78)
    with pytest.raises(ValueError, match="근무일"):
        rows_of(row(od=3), duration_unit="week").merge(None)


def test_no_workday_between_dates_stays_blank_with_a_note():
    got = settle(rows_of(row(start=date(2027, 3, 7), finish=date(2027, 3, 7))), CAL)  # 일요일 하루
    assert (got.rows[0].od, got.rows[0].od_from) == (None, None)
    assert "2행 시작~종료에 근무일이 없어 기간을 추정합니다" in got.notes


def test_dated_row_without_a_predecessor_column_is_not_estimated():
    r = settled(start=date(2027, 3, 2), finish=date(2027, 3, 4))
    assert (r.preds, r.blank, r.hold) == ((), False, True)


def test_undated_row_still_goes_to_the_estimate():
    r = settled()
    assert (r.od, r.preds, r.blank, r.hold) == (None, None, True, False)


def test_only_predecessorless_dated_rows_are_held():
    a = row("A", od=3, preds=(), start=date(2027, 3, 2))
    b = row("B", od=2, preds=({"pred": "A", "type": "FS", "lag": 0},), start=date(2027, 3, 5))
    c = row("C", od=2, preds=())
    assert [r.hold for r in settle(rows_of(a, b, c), CAL).rows] == [True, False, False]


def test_source_notes_say_durations_came_from_dates():
    got = settle(rows_of(row("A", start=date(2027, 3, 2), finish=date(2027, 3, 4)), row("B", od=2)), CAL)
    assert got.source_notes() == [{"label": "기간", "value": "작업 1개의 기간은 파일의 시작~종료 날짜에서 근무일로 셌습니다",
                                   "source": "파일 날짜"}]
    assert settle(rows_of(row(od=2)), CAL).source_notes() == []


def test_constrain_order():
    a = row("A", od=3, preds=(), start=date(2027, 3, 2), finish=date(2027, 3, 4))
    b = row("B", od=2, preds=({"pred": "A", "type": "FS", "lag": 0},), start=date(2027, 3, 5), finish=date(2027, 3, 6))
    bare = Schedule(start=date(2027, 3, 2), calendar=CAL, wbs=(),
                    activities=(Activity("A", "작업 A", "task", "0", 3), Activity("B", "작업 B", "task", "0", 2)),
                    relations=(Relation("A", "B"),))

    def got(**flags) -> dict:
        s = settle(rows_of(a, b, **flags), CAL).constrain(bare)
        return {x.id: x.constraint for x in s.activities}
    held = Constraint("SNET", date(2027, 3, 2))
    assert got() == {"A": held, "B": None}  # 선행 없는 작업만 파일 시작일에 고정
    assert got(snet=True) == {"A": held, "B": Constraint("SNET", date(2027, 3, 5))}
    assert got(fnlt=True) == {"A": held, "B": Constraint("FNLT", date(2027, 3, 6))}  # hold 행은 fnlt 여도 SNET


def test_date_diffs_counts_workdays():
    rows = rows_of(row("A", od=3, preds=(), start=date(2027, 3, 2), finish=date(2027, 3, 4)),
                   row("B", od=2, preds=(), start=date(2027, 3, 2)))

    def at(es: date, ef: date) -> CpmRow:
        return CpmRow(es, ef, es, ef, 0, 0, True)
    cpm = CpmResult({"A": at(date(2027, 3, 2), date(2027, 3, 4)), "B": at(date(2027, 3, 4), date(2027, 3, 5))},
                    date(2027, 3, 5), ("A", "B"))
    assert date_diffs(rows, cpm, CAL) == [{"id": "B", "name": "작업 B", "side": "start", "file": date(2027, 3, 2),
                                           "computed": date(2027, 3, 4), "days": 2}]


def test_off_day_file_dates_are_compared_as_workdays():
    """고침 1회차: 원본 날짜가 쉬는 날이면 근무일로 맞춰 견준다(시작 → 다음 근무일, 종료 → 앞 근무일). 맞춘 뒤 같으면
    차이 줄이 아니고, 다르면 일수는 맞춘 날짜 기준이다. 쉬는 날인 원본 날짜가 있는 작업은 off_day_rows 로 알린다."""
    five = calendar_of("general")  # 주 5일
    a = row("A", od=5, preds=(), start=date(2027, 3, 6), finish=date(2027, 3, 14))  # 토 ~ 일
    b = row("B", od=3, preds=(), start=date(2027, 3, 7), finish=date(2027, 3, 17))  # 일 ~ 수
    rows = rows_of(a, b)

    def at(es: date, ef: date) -> CpmRow:
        return CpmRow(es, ef, es, ef, 0, 0, True)
    cpm = CpmResult({"A": at(date(2027, 3, 8), date(2027, 3, 12)), "B": at(date(2027, 3, 10), date(2027, 3, 12))},
                    date(2027, 3, 12), ("A",))
    assert date_diffs(rows, cpm, five) == [
        {"id": "B", "name": "작업 B", "side": "start", "file": date(2027, 3, 7), "computed": date(2027, 3, 10), "days": 2},
        {"id": "B", "name": "작업 B", "side": "finish", "file": date(2027, 3, 17), "computed": date(2027, 3, 12),
         "days": -3},
    ]
    assert [r.id for r in off_day_rows(rows, five)] == ["A", "B"]
    assert off_day_rows(rows_of(row(start=date(2027, 3, 6), finish=date(2027, 3, 13))), CAL) == []  # 주 6일: 토는 근무일


def test_one_day_activity_on_a_rest_day_is_not_a_false_finish_diff():
    """Task 5 리뷰 이월 1: 하루짜리 작업의 유일한 날이 쉬는 날(일요일)이면 맞춘 시작(월) > 맞춘 종료(토)다 — 종료는 맞춘
    시작과 견준다(그 행은 쉬는 날 알림·「근무일 없음」 알림이 따로 알린다)."""
    sunday, monday, tuesday = date(2027, 3, 7), date(2027, 3, 8), date(2027, 3, 9)
    rows = rows_of(row("A", od=1, preds=(), start=sunday, finish=sunday))

    def at(d: date) -> CpmResult:
        return CpmResult({"A": CpmRow(d, d, d, d, 0, 0, True)}, d, ("A",))
    assert date_diffs(rows, at(monday), CAL) == []
    assert [(x["side"], x["days"]) for x in date_diffs(rows, at(tuesday), CAL)] == [("start", 1), ("finish", 1)]


def dated_csv(n: int, dated: bool) -> bytes:
    lines = ["ID,작업,시작,종료", *(f"A{i},공종 {i}," + ("2027-03-02,2027-03-04" if dated else ",") for i in range(1, n + 1))]
    return "\n".join(lines).encode()


def test_dated_rows_without_durations_are_not_counted_as_blanks(session):
    plan = Plan(id_col="ID", name_col="작업", start_col="시작", finish_col="종료")

    def rows(n: int, dated: bool) -> ImportedRows:
        grid = read_grid(session, put_data(session, dated_csv(n, dated), f"공정_{n}.csv"), None)
        return settle(convert(table_from(grid, Layout()), plan), CAL)
    many = rows(200, True)
    check_blanks(many)  # 날짜에서 기간을 센 행은 빈 칸이 아니다
    assert many.blanks == 0 and 200 > BLANK_LIMIT
    with pytest.raises(ImportProblem, match="151개"):
        check_blanks(rows(BLANK_LIMIT + 1, False))


@pytest.fixture
def llm() -> ScriptedLlm:
    return ScriptedLlm()


@pytest.fixture
def ctx(session) -> ToolContext:
    admin = session.scalars(select(User).where(User.login_id == "admin")).one()
    return ToolContext(session=session, user=admin, schedule_id=None, emit=lambda event: None)


@pytest.mark.parametrize("name", ["titled", "two_row_header", "gantt_bars", "p6_export"])
async def test_fixture_dates_equal_the_file(name, ctx, llm, session):
    """시험 파일 넷: 가져온 초안의 계산 날짜가 파일 날짜와 같다. LLM 은 gantt_bars 의 색 없는 8행 추정 한 번뿐."""
    add_connection(session)
    client = LlmClient(session, transport=llm.transport)
    rows = settle(convert(table_from(read_grid(session, put_fixture(session, f"{name}.xlsx"), None), LAYOUTS[name]),
                          PLANS[name]), CAL)
    blank = [r.id for r in rows.rows if r.blank]
    if name == "gantt_bars":
        assert blank == ["5"]
        llm.push(reply({"activities": [{"id": "5", "name": "", "kind": "task", "wbs": "", "od": 3, "tags": [],
                                        "predecessors": []}]}))
    else:
        assert blank == []
    r = await generate(ctx, client, domain="construction", level="L2", request="", fixed=rows,
                       facts=[{"label": "착공일", "value": min(x.start for x in rows.rows if x.start).isoformat(),
                               "source": "파일"}])
    assert r.schedule is not None, r.reason
    assert date_diffs(rows, run(r.schedule, [c.to_dict() for c in r.conditions]), CAL) == []
    assert len(llm.bodies) == (1 if name == "gantt_bars" else 0)


def test_matching_table_keeps_its_notes_and_assumptions(session):
    """날짜와 기간이 맞는 보통 표(titled — 기간 칸이 다 차 있다): settle 이 알림·「날짜에서 셌습니다」 가정 줄을 더하지 않고
    기간의 출처도 파일 그대로다(바뀌기 전과 같다)."""
    raw = convert(table_from(read_grid(session, put_fixture(session, "titled.xlsx"), None), LAYOUTS["titled"]),
                  PLANS["titled"])
    got = settle(raw, CAL)
    assert all(r.od is not None for r in raw.rows) and raw.notes == ()
    assert got.notes == () and got.source_notes() == [] and {r.od_from for r in got.rows} == {"file"}
    assert [r.od for r in got.rows] == [r.od for r in raw.rows]


async def _generated(ctx, session, llm, rows: ImportedRows):
    """settle 한 행 → generate → (계산 결과, 일정). LLM 은 부르지 않는다(빈 칸이 없다)."""
    add_connection(session)
    client = LlmClient(session, transport=llm.transport)
    assert [r.id for r in rows.rows if r.blank] == []
    r = await generate(ctx, client, domain="construction", level="L2", request="", fixed=rows,
                       facts=[{"label": "착공일", "value": min(x.start for x in rows.rows if x.start).isoformat(),
                               "source": "파일"}])
    assert r.schedule is not None, r.reason
    return run(r.schedule, [c.to_dict() for c in r.conditions])


def _same_as_truth(cpm, answer: dict) -> list[int]:
    """계산 (es, ef) 가 정답의 (start, end) 와 글자 그대로 같은 줄의 no."""
    return [t["no"] for t in answer["tasks"]
            if (cpm.rows[str(t["no"])].es.isoformat(), cpm.rows[str(t["no"])].ef.isoformat()) == (t["start"], t["end"])]


async def test_real_form_dates_equal_the_answer_when_the_cells_are_read(ctx, llm, session):
    """정답 날짜를 그대로 넣은 행(칸을 다 읽었다고 치고)으로 settle → generate → 계산 날짜. 기간은 정답의 달력일, basis work."""
    answer = truth("real_form")
    raw = rows_of(*(ImportedRow(k, str(t["no"]), t["name"], "0", t["duration_days"], None,
                                date.fromisoformat(t["start"]), date.fromisoformat(t["end"]))
                    for k, t in enumerate(answer["tasks"], start=1)))
    rows = settle(raw, CAL)
    cpm = await _generated(ctx, session, llm, rows)
    assert len(rows.rows) == 25 and date_diffs(rows, cpm, CAL) == []
    assert len(_same_as_truth(cpm, answer)) == 21
    assert [int(r.id) for r in off_day_rows(rows, CAL)] == [9, 14, 20, 24]
    # 까닭: 최종 검토 I1 — 정답의 기간은 모두 달력일 수와 같아 「맞지 않는 작업」 알림이 없다
    assert not [n for n in rows.notes if n.startswith(DATES_WIN.split("{")[0])]
    assert len(llm.bodies) == 0


async def test_real_photo_dates_equal_the_answer(ctx, llm, session):
    """정답_사진을 판독 답으로 → rows_from_reading → settle → generate: 같은 줄 9 · 쉬는 날 줄은 6 하나 · 대조 차이 없음."""
    answer = truth("real_photo")
    rows = settle(rows_from_reading("real_photo.png", "사진에서 읽음", {"rows": real_photo_rows(), "notes": []}), CAL)
    cpm = await _generated(ctx, session, llm, rows)
    assert len(_same_as_truth(cpm, answer)) == 9
    assert [int(r.id) for r in off_day_rows(rows, CAL)] == [6]
    assert date_diffs(rows, cpm, CAL) == [] and len(llm.bodies) == 0
