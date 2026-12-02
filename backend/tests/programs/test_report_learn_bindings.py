"""학습한 양식이 새 연결 자료 13가지에 이어진다(Task 28 · 판정 R-37).

낱말 규칙(등록부의 words · learn_outline.infer_binding)은 LLM 에 주는 초안이자 LLM 을 못 쓸 때의 대비책일 뿐이다 — 확실한 낱말만
잇고, 애매한 제목은 초안에서 직접 입력으로 두어 LLM 이 정한다. 코드는 LLM 의 답을 검증한다(등록된 id · 원본의 줄 · 차례).
LLM 은 대본(tests/llm_doubles — test_report_learner.scripted)이다. 실제 LLM 을 부르지 않는다.
"""

from datetime import date

import pytest
from sqlalchemy import select

from app.programs.export.book_milestones import MILESTONE_HEAD
from app.programs.reports import bindings, columns, generator
from app.programs.reports.bindings import delay_analysis, period_actuals, promise_table
from app.store.tables import User
from tests import milestone_kit, report_kit

NEW = ("promise_table", "plan_variance", "critical_path", "points_table", "condition_check", "delay_analysis", "evidence_list",
       "risk_level", "resource_load", "visual_tables", "changes_since", "period_actuals", "weather_notes")
FAILED = "자료를 읽지 못했습니다"


@pytest.fixture(autouse=True)
def fake_llm(monkeypatch):
    """생성의 요약 글은 코드 문안 — 학습의 대본 LLM 은 시험마다 따로 끼운다(scripted 가 fake 를 끄지 않아도 되는 길만 쓴다)."""
    monkeypatch.setenv("CHRONOS_FAKE_LLM", "1")


def _admin(session) -> User:
    return session.scalars(select(User).where(User.login_id == "admin")).one()


def _late_with_a_delay(session) -> int:
    sid = milestone_kit.late(session)
    milestone_kit.delay(session, sid, "B", 2, "자재 반입 지연", date(2027, 3, 11), status="open")
    return sid


# ── 표 열 이름: 새 것 가운데 ⑥(표 1)과 ⑭ 만 따라 한다(설계 4.2) ──────────────────────────────────
def test_column_words_moved_out_of_the_generator_and_cover_the_two_new_tables():
    assert generator._fit_columns is columns.fit_columns and generator._pick is columns.pick
    assert generator._COL_WORDS is columns.COL_WORDS
    assert set(columns.COL_WORDS) == {"wbs_table", "milestone_table", "delay_table", "lookahead_3w", "scenario_compare",
                                      "delay_analysis", "period_actuals"}
    assert len(columns.COL_WORDS["delay_analysis"]) == len(delay_analysis.DELAY_COLUMNS)  # 기본 열마다 낱말 한 묶음
    assert len(columns.COL_WORDS["period_actuals"]) == len(period_actuals.COLUMNS)


async def test_learned_columns_are_followed_only_where_allowed(session):
    sid = _late_with_a_delay(session)
    learned = ["공종", "원인", "귀책", "준공 영향"]
    plain = await report_kit.one(session, sid, "delay_analysis")
    delay_blk = await report_kit.one(session, sid, "delay_analysis", sec={"table_columns": learned})
    first = plain.tables[0].rows[0]  # 기본 열: 작업 · 사건(원인) · 지연 · 여유 흡수 · 준공 영향 · 책임 · 상태
    assert delay_blk.tables[0].columns == learned and delay_blk.tables[0].rows[0][:2] == ["골조 공사", "자재 반입 지연"]
    assert delay_blk.tables[0].rows[0] == [first[0], first[1], first[5], first[4]]  # 값이 뜻대로 든다
    assert (delay_blk.lead, delay_blk.tables[0].caption, delay_blk.tables[0].note) == \
        (plain.lead, plain.tables[0].caption, plain.tables[0].note)
    assert delay_blk.tables[1] == plain.tables[1]  # 표 2 「만회안 효과」는 열 고정
    # ① 은 양식 열을 줘도 엑셀 책 MILESTONE_HEAD 에서 이름으로 고른 여덟 그대로(R-19 — 번호가 아니라 이름)
    promise_blk = await report_kit.one(session, sid, "promise_table", sec={"table_columns": learned})
    assert promise_blk.tables[0].columns == list(promise_table.PICKED) and set(promise_table.PICKED) <= set(MILESTONE_HEAD)
    assert len(promise_blk.tables[0].columns) == 8


async def test_period_actuals_follows_learned_columns_and_keeps_its_own_when_they_do_not_fit(session):
    sid = milestone_kit.late(session)  # A 실제 착수 3/1
    plain = await report_kit.one(session, sid, "period_actuals")
    learned = ["공종", "수행일", "계획일", "편차", "비고"]
    blk = await report_kit.one(session, sid, "period_actuals", sec={"table_columns": learned})
    row = plain.tables[0].rows[0]  # 기본 열: 구분 · 작업 · 실적 날짜 · Plan 날짜 · 차이 · 진도
    assert blk.tables[0].columns == learned and blk.tables[0].rows[0] == [row[1], row[2], row[3], row[4], "—"]
    assert blk.lead == plain.lead
    odd = await report_kit.one(session, sid, "period_actuals", sec={"table_columns": ["가", "나"]})  # 절반도 못 맞추면 기본 열
    assert odd.tables == plain.tables


@pytest.mark.parametrize("binding", NEW)
async def test_columns_that_fit_nothing_never_change_a_new_block(session, binding):
    """뜻을 알 수 없는 양식 열은 열세 가지 어느 것도 바꾸지 않는다 — 따르는 둘(⑥ · ⑭)은 기본 열로 돌아가고 나머지는 열을 보지 않는다."""
    sid = _late_with_a_delay(session)
    kind = "kpi" if binding in ("plan_variance", "risk_level") else "table"
    plain = bindings.build(report_kit.sec(binding, kind), report_kit.ctx(session, sid, user=_admin(session)))
    odd = bindings.build(report_kit.sec(binding, kind, table_columns=["가", "나"] if kind == "table" else []),
                         report_kit.ctx(session, sid, user=_admin(session)))
    assert odd == plain and not plain.text.startswith(FAILED)
