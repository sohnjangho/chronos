"""기본 제공 양식(묶음 A): 월간 · 분기의 차례와 번호, 새 일정에서 LLM 없이 모든 블록이 실제 값으로 만들어지고 세 출력이 그린다.

① 마일스톤 추적(promise_table)은 아직 등록되지 않았다(R-2) — 그 자리에는 옛 milestone_table 을 옛 제목으로 둔다(R-6 · A6).
「milestone_table 이 기본에서 빠진다」 단언과 ① 교체는 Task 7 이 한다.
"""

import io
import zipfile

from app.programs.reports import registry
from app.programs.reports.templates_builtin import builtin_template
from tests import milestone_kit

MONTHLY = ["summary_prose", "kpi_summary", "plan_variance", "risk_level", "milestone_table", "wbs_table", "s_curve_month",
           "delay_table", "condition_check", "points_table", "lookahead_3w"]
QUARTERLY = ["summary_prose", "kpi_summary", "plan_variance", "risk_level", "spi_trend", "milestone_table", "wbs_table",
             "delay_table", "scenario_compare", "condition_check"]
FAILED = "자료를 읽지 못했습니다"


def test_builtin_orders():
    m = builtin_template("monthly").sections
    q = builtin_template("quarterly").sections
    assert [s.data_binding for s in m] == MONTHLY
    assert [s.data_binding for s in q] == QUARTERLY
    for secs in (m, q):
        assert [s.id for s in secs] == [f"s{i}" for i in range(1, len(secs) + 1)]
        assert all(s.heading.startswith(f"{i}. ") for i, s in enumerate(secs, 1))
        assert all(s.data_binding in registry.ids() and s.block_kind == registry.kind_of(s.data_binding) for s in secs)
    assert "promise_table" not in registry.ids()  # R-6: ① 이 등록되면(Task 7) 이 자리를 promise_table 로 바꾼다


def test_new_sections_are_titled_by_the_registry_and_old_ones_keep_their_text():
    m = {s.data_binding: s for s in builtin_template("monthly").sections}
    q = {s.data_binding: s for s in builtin_template("quarterly").sections}
    for secs in (m, q):
        for b in ("plan_variance", "risk_level", "condition_check", "points_table"):
            if b in secs:
                assert secs[b].heading.split(". ", 1)[1] == registry.spec_of(b).label
                assert (secs[b].table_columns, secs[b].section_prompt) == ([], "")
    # 옛 절: 제목(번호 뒤) · 열 · 절 지시는 지금 글 그대로
    assert m["summary_prose"].heading == "1. 월간 공정 요약"
    assert m["summary_prose"].section_prompt == "이번 달 계획 대비 실적 공정률, SPI, 준공 전망과 핵심 조치를 3~4문장으로 요약"
    assert m["milestone_table"].heading == "5. 주요 마일스톤 추적"
    assert m["milestone_table"].table_columns == ["마일스톤", "Plan", "실적·예측", "차이(일)", "상태"]
    assert m["wbs_table"].heading == "6. WBS 공종별 공정률 현황"
    assert m["delay_table"].table_columns == ["사건", "책임", "준공 영향", "상태·대책"]
    assert m["lookahead_3w"].heading == "11. 익월 중점 추진 일정"
    assert q["spi_trend"].heading == "5. 분기 SPI 추이 및 공정 흐름"
    assert q["milestone_table"].heading == "6. 핵심 마일스톤 달성 및 준공 전망"
    assert q["scenario_compare"].table_columns == ["시나리오", "예상 준공", "준공 차이", "크리티컬 수", "상태"]
    assert q["summary_prose"].section_prompt == "분기 전체 진도 성과, SPI 추세, 마일스톤 준공 리스크와 차분기 전략을 핵심 위주로 정리"


def test_builtin_report_generates_every_block(client, session, admin, monkeypatch):
    monkeypatch.setenv("CHRONOS_FAKE_LLM", "1")  # 실제 LLM 을 부르지 않는다
    sid = milestone_kit.late(session)
    for cadence, want in (("monthly", MONTHLY), ("quarterly", QUARTERLY)):
        made = client.post(f"/api/schedules/{sid}/reports", headers=admin, json={"cadence": cadence, "use_builtin": True})
        assert made.status_code == 200, made.text
        rep = made.json()
        blocks = rep["blocks"]
        assert [b["data_binding"] for b in blocks] == want and blocks[0]["block_kind"] == "prose"  # 요약이 맨 앞
        assert not any(b["text"].startswith(FAILED) for b in blocks)
        by = {b["data_binding"]: b for b in blocks}
        assert by["summary_prose"]["text"]
        assert by["plan_variance"]["metrics"] and by["risk_level"]["metrics"]  # 카드가 실제 값으로
        assert by["condition_check"]["lead"] and by["condition_check"]["tables"][0]["rows"]  # M2 기한 조건 어김
        if cadence == "monthly":
            assert by["points_table"]["lead"] or by["points_table"]["text"]

        html = client.get(f"/api/schedules/{sid}/reports/{rep['id']}/export?format=html", headers=admin)
        assert html.status_code == 200
        assert [b["heading"] for b in blocks if f"<h2>{b['heading']}</h2>" in html.text] == [b["heading"] for b in blocks]
        assert FAILED not in html.text
        docx = client.get(f"/api/schedules/{sid}/reports/{rep['id']}/export?format=docx", headers=admin)
        assert docx.status_code == 200
        xml = zipfile.ZipFile(io.BytesIO(docx.content)).read("word/document.xml").decode("utf-8")
        assert all(b["heading"] in xml for b in blocks) and FAILED not in xml
        assert by["condition_check"]["lead"] in html.text and by["condition_check"]["lead"] in xml
