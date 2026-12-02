"""⑧ 위험 등급(risk_level): 등급과 수는 주의할 일정 위젯과 같은 코드(attention.service)의 값이다."""

import pytest

import app.programs.attention.service as attention_service
from app.errors import ApiError
from app.programs.reports import learn_outline
from tests import milestone_kit, report_kit

DANGER = "등급: 위험 ▲ — 여유가 음수인 작업 또는 조건 위반이 있습니다"


def item_of_matches_the_widget(session, sid, item) -> bool:
    """위젯의 목록(attention)에서 그 일정의 줄이 item_of 와 같은 값이다(사진 사람 판독 대기 수는 사용자별 덧붙임이라 뺀다)."""
    line = next(i for i in attention_service.attention(session).items if i.id == sid)
    return line == item


def test_item_of_unknown_schedule_is_404(session):
    with pytest.raises(ApiError) as e:
        attention_service.item_of(session, 99999)
    assert (e.value.status_code, e.value.code) == (404, "not_found")


async def test_level_and_counts_are_the_attention_item(session):
    # Task 28 고침 1(I2 · R-37): 한 낱말짜리 넓은 낱말을 뺐다 — 확실한 꼴만 초안에서 잇고 나머지는 LLM 이 정한다
    assert learn_outline.infer_binding("1. 공정 위험 등급") == ("kpi", "risk_level")
    assert learn_outline.infer_binding("1. 종합 판정") == ("manual", "manual_input")
    assert learn_outline.infer_binding("리스크 관리") == ("table", "delay_table")          # 옛 낱말 「리스크」는 그대로
    sid = milestone_kit.late(session)
    item = attention_service.item_of(session, sid)
    blk = await report_kit.one(session, sid, "risk_level", "kpi")
    assert item.level == "danger" and blk.lead == DANGER
    # 전체 검토 I-3 · R-42 ③: 이 수는 마일스톤까지 센다(위젯 값) — 요약 · KPI 의 「계획보다 늦은 작업」(작업만)과 낱말을 나눈다
    assert [m["label"] for m in blk.metrics] == ["여유가 음수인 작업", "조건 위반", "계획보다 늦은 작업·마일스톤", "열린 지연", "관리 포인트"]
    assert [m["value"] for m in blk.metrics] == [str(item.negative_float_count), str(item.violations), str(item.late_count),
                                                 str(item.open_delays), str(item.points_count)]
    assert all(m["sub"] == "" for m in blk.metrics)
    assert item_of_matches_the_widget(session, sid, item)
    report_kit.golden("risk_level", blk)


async def test_quiet_schedule_grade_is_exact(session):
    sid = milestone_kit.quiet(session)
    blk = await report_kit.one(session, sid, "risk_level", "kpi")
    item = attention_service.item_of(session, sid)
    # 조용한 일정도 「양호」가 아니라 「주의」다: 작업 여섯이 모두 Plan 보다 늦다(late_count 6) — 위젯과 같은 판정
    assert (item.level, item.late_count, item.negative_float_count, item.violations, item.open_delays) == ("warning", 6, 0, 0, 0)
    assert blk.lead == "등급: 주의 ◐ — 계획보다 늦은 작업·마일스톤 또는 열린 지연이 있습니다"  # I-3: 까닭 글도 같은 낱말
    assert item_of_matches_the_widget(session, sid, item)
    report_kit.golden("risk_level_quiet", blk)


def test_overall_review_heading_stays_the_summary_paragraph():
    # 「종합평가」는 흔히 총평 문단이다 — ⑧ 의 학습 낱말에서 뺐다(a-fix-1 ②). 「종합판정」은 그대로 ⑧
    assert learn_outline.infer_binding("종합 평가 및 총평") == ("prose", "summary_prose")
    assert learn_outline.infer_binding("공정 종합평가") != ("kpi", "risk_level")
    # Task 28 고침 1(I2 · R-37): 한 낱말짜리 넓은 낱말을 뺐다 — 확실한 꼴만 초안에서 잇고 나머지는 LLM 이 정한다
    assert learn_outline.infer_binding("1. 종합 판정") != ("kpi", "risk_level")  # 「종합판정」도 뺐다(품질 시험의 종합 판정)


def test_each_card_takes_its_own_count(session, monkeypatch):
    """다섯 칸이 모두 다른 값인 일정 — 칸끼리 서로 바뀌면(예: 음수 여유 ↔ 열린 지연) 실패한다."""
    from app.programs.reports.bindings import risk_level
    sid = milestone_kit.quiet(session)
    distinct = attention_service.item_of(session, sid).model_copy(
        update={"negative_float_count": 1, "violations": 2, "late_count": 3, "open_delays": 4, "points_count": 5})
    monkeypatch.setattr(attention_service, "item_of", lambda s, i: distinct)
    blk = risk_level.build(report_kit.sec("risk_level", "kpi"), report_kit.ctx(session, sid))
    assert [(m["label"], m["value"]) for m in blk.metrics] == [
        ("여유가 음수인 작업", "1"), ("조건 위반", "2"), ("계획보다 늦은 작업·마일스톤", "3"), ("열린 지연", "4"), ("관리 포인트", "5")]


def test_no_finish_says_cannot_compute(session, monkeypatch):
    from app.programs.reports.bindings import risk_level
    sid = milestone_kit.quiet(session)
    broken = attention_service.item_of(session, sid).model_copy(update={"finish": None, "level": "danger", "points_count": None})
    monkeypatch.setattr(attention_service, "item_of", lambda s, i: broken)
    blk = risk_level.build(report_kit.sec("risk_level", "kpi"), report_kit.ctx(session, sid))
    assert blk.lead == "등급: 위험 ▲ — 일정을 계산할 수 없습니다"
    assert blk.metrics[4]["value"] == "—"
