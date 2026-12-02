"""마일스톤 추적의 「지연 분석」: 선행 작업 경로 · 반영된 지연 사건 · 사유 한 줄(사실만).

주 5일 달력(공휴일 없음), 기준일 2027-03-03(수). 막대는 손으로 만든다.
A 기초 공사 → B 골조 공사 → C 마감 공사, A→M1 · B→M2 · C→M3.
"""

from dataclasses import replace
from datetime import date

from app.core.calendar import WorkCalendar
from app.core.model import CalendarSpec
from app.core.progress import Bar
from app.programs.milestones.promises import Promise
from app.programs.milestones.rows import line
from app.programs.milestones.why import (
    NO_DELAYS,
    PLAN_LATE,
    DelayFact,
    chain,
    cut,
    reason,
    why,
)

CAL = WorkCalendar(CalendarSpec(days_per_week=5))
DATA_DATE = date(2027, 3, 3)


def D(month: int, day: int) -> date:
    return date(2027, month, day)


def bar(i: str, plan: tuple[date, date] | None, now: tuple[date, date], *, kind: str = "task",
        done: date | None = None) -> Bar:
    """plan = (Plan 시작, Plan 종료) 또는 None, now = (지금 시작, 지금 종료), done = 실적 종료."""
    ps, pf = plan if plan else (None, None)
    return Bar(id=i, kind=kind, wbs="1", weight=0.0, plan_start=ps, plan_finish=pf, start=now[0], finish=now[1],
               actual_start=now[0] if done else None, actual_finish=done, progress=1.0 if done else 0.0, tags=())


def ms(i: str, plan: date | None, now: date, done: date | None = None) -> Bar:
    return bar(i, (plan, plan) if plan else None, (now, now), kind="finish_ms", done=done)


def rel(pred: str, succ: str) -> dict:
    return {"pred": pred, "succ": succ, "type": "FS", "lag": 0}


BARS = {
    "A": bar("A", (D(3, 1), D(3, 5)), (D(3, 1), D(3, 10))),
    "B": bar("B", (D(3, 8), D(3, 19)), (D(3, 11), D(3, 24))),
    "C": bar("C", (D(3, 22), D(3, 26)), (D(3, 25), D(3, 31))),
    "M1": ms("M1", D(3, 5), D(3, 10)),
    "M2": ms("M2", D(3, 19), D(3, 24)),
    "M3": ms("M3", D(3, 26), D(3, 31)),
}
RELS = [rel("A", "B"), rel("B", "C"), rel("A", "M1"), rel("B", "M2"), rel("C", "M3")]
NAMES = {"A": "기초 공사", "B": "골조 공사", "C": "마감 공사", "M1": "기초 완료", "M2": "골조 완료", "M3": "준공"}
L2 = line(BARS["M2"], Promise("milestone_by", D(3, 22), "in.ms.M2"), CAL, DATA_DATE)


def test_chain_follows_the_latest_predecessor():
    assert chain("M2", BARS, RELS, set()) == ["B", "A"] and chain("M3", BARS, RELS, set()) == ["C", "B", "A"]


def test_chain_tie_goes_to_critical_then_id():
    bars = {**BARS, "X": bar("X", None, (D(3, 1), D(3, 9))), "Y": bar("Y", None, (D(3, 1), D(3, 9))),
            "T": ms("T", None, D(3, 10))}
    rels = [rel("Y", "T"), rel("X", "T")]
    assert chain("T", bars, rels, {"Y"}) == ["Y"]
    assert chain("T", bars, rels, set()) == ["X"]


def test_chain_stops_at_an_id_it_has_passed():
    assert chain("M2", BARS, [*RELS, rel("M2", "A")], set()) == ["B", "A"]


def test_shown_chain_is_the_unfinished_and_the_last_finished():
    bars = {**BARS, "A": replace(BARS["A"], actual_start=D(3, 1), actual_finish=D(3, 10), progress=1.0),
            "Z": bar("Z", (D(2, 22), D(2, 26)), (D(2, 22), D(2, 26)), done=D(2, 26))}
    rels = [*RELS, rel("Z", "A")]
    facts = [DelayFact("Z", 2, "장비 고장", D(2, 24), "reflected")]
    w = why(L2, bars, rels, {**NAMES, "Z": "터파기"}, {"B"}, facts, CAL, False)
    assert [c["id"] for c in w["chain"]] == ["B", "A"]  # Z 는 사슬에 있지만 보이지 않는다
    assert w["chain"][0] == {"id": "B", "name": "골조 공사", "start": D(3, 11), "finish": D(3, 24), "done": False,
                             "critical": True}
    assert (w["chain"][1]["done"], w["chain"][1]["critical"]) == (True, False)
    assert [d["activity_id"] for d in w["delays"]] == ["Z"]  # 지연은 사슬 전체에서

    long = {f"T{n}": bar(f"T{n}", None, (D(3, n), D(3, n))) for n in range(1, 9)}
    long["X"] = ms("X", None, D(3, 10))
    long_rels = [rel(f"T{n}", f"T{n + 1}") for n in range(1, 8)] + [rel("T8", "X")]
    lx = line(long["X"], Promise("plan", None, None), CAL, DATA_DATE)
    w = why(lx, long, long_rels, {k: k for k in long}, set(), [], CAL, False)
    assert [c["id"] for c in w["chain"]] == ["T8", "T7", "T6", "T5", "T4", "T3"]


def test_reflected_delays_are_facts_and_open_ones_are_only_counted():
    facts = [DelayFact("A", 3, "비로 타설 중지", D(3, 3), "reflected"), DelayFact("B", 1, "", D(3, 12), "reflected"),
             DelayFact("B", 2, "자재", D(3, 15), "open")]
    w = why(L2, BARS, RELS, NAMES, set(), facts, CAL, True)
    assert [(d["name"], d["days"]) for d in w["delays"]] == [("기초 공사", 3), ("골조 공사", 1)]
    assert (w["open_count"], w["open_names"], w["violated"]) == (1, ["골조 공사"], True)
    # 마일스톤 위젯 Task 2(용어 표 37): 사유 속 사건은 「—」가 아니라 괄호로
    assert reason(L2, w, BARS, NAMES, CAL) == "기초 공사 3일 지연(비로 타설 중지)"
    assert w["delays"][0] == {"activity_id": "A", "name": "기초 공사", "days": 3, "cause": "비로 타설 중지",
                              "date": D(3, 3)}
    assert (w["promise"], w["forecast"], w["delta"], w["plan"], w["plan_note"]) == (D(3, 22), D(3, 24), 2, D(3, 19), None)


def test_reason_without_a_cause_is_only_the_days():
    w = why(L2, BARS, RELS, NAMES, set(), [DelayFact("B", 1, "", D(3, 12), "reflected")], CAL, False)
    assert reason(L2, w, BARS, NAMES, CAL) == "골조 공사 1일 지연"


def test_open_delays_are_named_once_in_chain_order_and_only_on_the_chain():
    facts = [DelayFact("A", 1, "", D(3, 2), "open"), DelayFact("B", 2, "", D(3, 15), "open"),
             DelayFact("A", 1, "", D(3, 4), "open"), DelayFact("C", 4, "", D(3, 26), "open")]
    w = why(L2, BARS, RELS, NAMES, set(), facts, CAL, False)
    assert (w["open_count"], w["open_names"], w["delays"]) == (3, ["골조 공사", "기초 공사"], [])


def test_six_reflected_delays_show_five():
    facts = [DelayFact("A", 1, "가", D(3, 2), "reflected"), DelayFact("B", 4, "나", D(3, 12), "reflected"),
             DelayFact("A", 2, "다", D(3, 3), "reflected"), DelayFact("B", 2, "라", D(3, 15), "reflected"),
             DelayFact("A", 5, "마", D(3, 4), "reflected"), DelayFact("B", 1, "바", D(3, 16), "reflected"),
             DelayFact("C", 9, "사슬 밖", D(3, 26), "reflected")]
    w = why(L2, BARS, RELS, NAMES, set(), facts, CAL, False)
    assert [(d["days"], d["cause"]) for d in w["delays"]] == [(5, "마"), (4, "나"), (2, "라"), (2, "다"), (1, "바")]


def test_without_delay_records_the_reason_is_only_the_plan_gap():
    w = why(L2, BARS, RELS, NAMES, set(), [], CAL, False)
    # 마일스톤 위젯 Task 2(용어 표 38): 「기준 계획」 → 「Plan」
    assert w["delays"] == [] and reason(L2, w, BARS, NAMES, CAL) == "골조 공사 종료가 Plan 보다 3일 늦음"


def test_the_plan_gap_takes_the_largest():
    bars = {**BARS, "A": replace(BARS["A"], finish=D(3, 12))}  # A 3/5 → 3/12 = 5
    w = why(L2, bars, RELS, NAMES, set(), [], CAL, False)
    assert reason(L2, w, bars, NAMES, CAL) == "기초 공사 종료가 Plan 보다 5일 늦음"  # Task 2: 용어 표 38


def test_the_plan_gap_is_chosen_from_the_whole_chain():
    """보이는 사슬 밖의(둘째 이후의 끝난) 작업이 가장 크게 늦었으면 그 작업이 까닭에 나온다(fix round 1)."""
    bars = {**BARS, "A": replace(BARS["A"], finish=D(3, 12), actual_start=D(3, 1), actual_finish=D(3, 12), progress=1.0),
            "B": replace(BARS["B"], actual_start=D(3, 11), actual_finish=D(3, 24), progress=1.0)}
    l3 = line(bars["M3"], Promise("finish_by", D(4, 9), "in.finish_by"), CAL, DATA_DATE)
    w = why(l3, bars, RELS, NAMES, set(), [], CAL, False)
    assert [c["id"] for c in w["chain"]] == ["C", "B"]  # A 는 보이지 않는다(C 3일 · B 3일 · A 5일)
    assert reason(l3, w, bars, NAMES, CAL) == "기초 공사 종료가 Plan 보다 5일 늦음"  # Task 2: 용어 표 38


def test_nothing_late_gives_an_empty_reason():
    bars = {**BARS, "A": replace(BARS["A"], finish=D(3, 5)), "B": replace(BARS["B"], start=D(3, 8), finish=D(3, 19))}
    w = why(L2, bars, RELS, NAMES, set(), [], CAL, False)
    assert reason(L2, w, bars, NAMES, CAL) == ""


def test_done_reasons():
    def done(promise: Promise, plan: date | None, finish: date) -> str:
        m = ms("M1", plan, finish, done=finish)
        lm = line(m, promise, CAL, DATA_DATE)
        bars = {**BARS, "M1": m}
        return reason(lm, why(lm, bars, RELS, NAMES, set(), [], CAL, False), bars, NAMES, CAL)

    # 마일스톤 위젯 Task 2(용어 표 39·40): 「끝남」 → 「완료」, 기한 줄은 「기한」, 기한 없는 줄은 「Plan」
    assert done(Promise("milestone_by", D(3, 5), "c"), D(3, 5), D(3, 5)) == "기한 당일 완료(3/5)"
    assert done(Promise("milestone_by", D(3, 5), "c"), D(3, 5), D(3, 10)) == "기한보다 3일 늦게 완료(3/10)"
    assert done(Promise("milestone_by", D(3, 5), "c"), D(3, 5), D(3, 9)) == "기한보다 2일 늦게 완료(3/9)"
    assert done(Promise("milestone_by", D(3, 5), "c"), D(3, 5), D(3, 3)) == "기한보다 2일 앞서 완료(3/3)"
    assert done(Promise("plan", None, None), None, D(3, 3)) == "완료(3/3)"
    assert done(Promise("plan", None, None), None, D(3, 5)) == "완료(3/5)"
    assert done(Promise("plan", D(3, 5), None), D(3, 5), D(3, 3)) == "Plan 보다 2일 앞서 완료(3/3)"
    assert done(Promise("plan", D(3, 5), None), D(3, 5), D(3, 10)) == "Plan 보다 3일 늦게 완료(3/10)"
    assert done(Promise("plan", D(3, 5), None), D(3, 5), D(3, 5)) == "Plan 대로 완료(3/5)"


def test_plan_note_when_the_plan_is_already_past_the_promise():
    def note(p: Promise) -> str | None:
        return why(line(BARS["M2"], p, CAL, DATA_DATE), BARS, RELS, NAMES, set(), [], CAL, False)["plan_note"]

    assert note(Promise("milestone_by", D(3, 15), "c")) == PLAN_LATE.format(4)
    assert PLAN_LATE.format(4) == "Plan 이 기한보다 4일 늦게 잡혀 있습니다"  # Task 2: 용어 표 46
    assert note(Promise("milestone_by", D(3, 22), "c")) is None
    assert note(Promise("plan", D(3, 19), None)) is None


def test_long_text_is_cut_at_sixty():
    assert len(cut("가" * 80)) == 60 and cut("가" * 80).endswith("…") and cut("가" * 60) == "가" * 60


def test_plan_gap_reason():
    """마일스톤 위젯 Task 2: 사유와 Plan 메모의 낱말은 「Plan」 · 「기한」(용어 표 38·46·52)."""
    w = why(L2, BARS, RELS, NAMES, set(), [], CAL, False)
    assert reason(L2, w, BARS, NAMES, CAL) == "골조 공사 종료가 Plan 보다 3일 늦음"
    l17 = line(BARS["M2"], Promise("milestone_by", D(3, 17), "c"), CAL, DATA_DATE)
    assert why(l17, BARS, RELS, NAMES, set(), [], CAL, False)["plan_note"] == "Plan 이 기한보다 2일 늦게 잡혀 있습니다"
    assert NO_DELAYS == "반영된 지연 사건이 없습니다"
