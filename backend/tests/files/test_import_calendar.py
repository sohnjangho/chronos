"""가져오기의 주 근무일 추천값(전체 흐름 r1 결함 6, 고침 D′): 작업(기간 0 이 아닌 줄)의 시작·종료 날짜의 요일을 본다 —
일요일이 있으면 주 7일, 토요일이 있으면 주 6일, 토·일이 없으면 주 5일. 볼 날짜가 없으면 분야 기본값. 마일스톤·눈금 날짜·앱
공휴일 표의 날짜는 빼고 본다. 추천의 까닭 한 줄(질문 글에 싣는다)도 코드가 만든다. 정하는 것은 사용자의 답이다."""

from datetime import date

from app.files.schedule_import import (
    ImportedRow,
    ImportedRows,
    calendar_from,
    calendar_of,
    settle,
)
from tests.agent.test_import_milestones import figure

D = date.fromisoformat
CONSTRUCTION = calendar_of("construction")  # 주 6일
MANUFACTURING = calendar_of("manufacturing")  # 주 5일


def rows(*spec: tuple, span: bool = False) -> ImportedRows:
    """(id, 기간, 시작, 종료) 줄들. 날짜는 ISO 글이나 None."""
    return ImportedRows("공정.png", tuple(
        ImportedRow(k, aid, f"작업 {aid}", "0", od, None, s and D(s), f and D(f), read_by="llm", span_dates=span)
        for k, (aid, od, s, f) in enumerate(spec, start=1)), ({"code": "0", "name": "공정", "parent": None},))


def test_r1_figure_of_weekdays_recommends_five_days_with_a_reason():
    cal, why = calendar_from(figure(), CONSTRUCTION)
    assert (cal.days_per_week, cal.holidays) == (5, CONSTRUCTION.holidays)
    assert why == "원본 날짜가 모두 월~금이라 주 5일을 권합니다 — 이 분야의 기본은 주 6일"
    settled = {r.id: r.od for r in settle(figure(), cal).rows}
    assert settled["6"] == 25  # 터파기 03-29~04-30 — 주 6일이면 29


def test_a_saturday_recommends_six_days_and_a_sunday_seven():
    cal, why = calendar_from(rows(("A", 5, "2027-03-02", "2027-03-06")), CONSTRUCTION)  # 03-06 토
    assert (cal.days_per_week, why) == (6, "원본에 토요일 날짜가 있어 주 6일을 권합니다 — 이 분야의 기본은 주 6일")
    cal, why = calendar_from(rows(("A", 5, "2027-03-07", "2027-03-11"), ("B", 3, "2027-03-02", "2027-03-06")),
                             CONSTRUCTION)  # 03-07 일
    assert (cal.days_per_week, why) == (7, "원본에 일요일 날짜가 있어 주 7일을 권합니다 — 이 분야의 기본은 주 6일")


def test_no_dates_recommend_the_domain_calendar():
    assert calendar_from(rows(("A", 5, None, None), ("B", 3, None, None)), CONSTRUCTION) == (
        CONSTRUCTION, "원본에 요일을 볼 날짜가 없어 이 분야의 기본인 주 6일을 권합니다")


def test_holidays_milestones_and_timeline_dates_are_not_looked_at():
    weekdays = ("A", 5, "2027-03-02", "2027-03-05")
    assert calendar_from(rows(weekdays, ("B", 3, "2027-04-28", "2027-05-01")), CONSTRUCTION)[0].days_per_week == 5  # 05-01 토 노동절
    assert calendar_from(rows(weekdays, ("M", 0, "2027-03-06", "2027-03-06")), CONSTRUCTION)[0].days_per_week == 5  # 토 마일스톤
    assert calendar_from(rows(("A", 5, "2027-03-06", "2027-03-07"), span=True), CONSTRUCTION)[0] == CONSTRUCTION


def test_weekdays_in_a_five_day_domain_recommend_its_default():
    cal, why = calendar_from(rows(("A", 5, "2027-03-02", "2027-03-05")), MANUFACTURING)
    assert (cal, why) == (MANUFACTURING, "원본 날짜가 모두 월~금이라 주 5일을 권합니다 — 이 분야의 기본은 주 5일")
