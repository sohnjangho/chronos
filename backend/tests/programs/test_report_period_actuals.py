"""⑭ 기간 안의 실적(period_actuals): 보고 기간 [시작, cut] 안에 실제로 착수 · 완료한 작업과 기간 시작 때의 버전 이후 진도가
바뀐 작업. 날짜 · 진도는 공정률 창과 같은 읽기(progress_service.bars_of(view))에서, 차이는 같은 달력 · 꼬리표의 근무일 셈에서.
시작 버전 = 저장된 Data Date 가 기간 시작보다 앞인 버전 가운데 가장 큰 번호(created_at 은 쓰지 않는다)."""

from dataclasses import replace
from datetime import date

import pytest
from sqlalchemy import event

from app.programs.reports import period
from tests import milestone_kit

LATE_CONDS = [milestone_kit.cond("finish_by", "2027-04-09"), milestone_kit.cond("milestone_by", "2027-03-22", "M2")]


@pytest.fixture(autouse=True)
def fake_llm(monkeypatch):
    monkeypatch.setenv("CHRONOS_FAKE_LLM", "1")


def _save(session, sid: int, data_date: date, **acts) -> int:
    """지금 버전 다음 버전 — 밀린 일정(v2)에 Data Date 와 작업별 칸(acts = {id: {칸: 값}})을 바꿔 저장. 새 버전 번호."""
    s = milestone_kit.slipped(milestone_kit.base())
    s = replace(s, data_date=data_date, activities=tuple(replace(a, **acts.get(a.id, {})) for a in s.activities))
    n = milestone_kit.save_now(session, sid, s, LATE_CONDS)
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
