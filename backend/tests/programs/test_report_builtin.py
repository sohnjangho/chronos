"""기본 제공 양식(묶음 A): 월간 · 분기의 차례와 번호, 새 일정에서 LLM 없이 모든 블록이 실제 값으로 만들어지고 세 출력이 그린다.

① 자리(월간 5 · 분기 6)는 ① 마일스톤 추적(promise_table, 등록부 이름표)이다 — Task 7 이 옛 milestone_table 을 바꿨다(R-6 · A6).
옛 milestone_table 은 고르개 · 옛 양식 · 저장된 보고서를 위해 등록부에 그대로 남는다.
"""

import io
import zipfile

from app.programs.reports import registry
from app.programs.reports.templates_builtin import BUILTIN_MONTHLY, builtin_template
from app.store.tables import ReportRow
from tests import milestone_kit

# 묶음 B(Task 21): 기간 안의 실적 · 지난 보고 이후 달라진 것 · 지연 분석과 만회안 효과를 더하고, 월간의 delay_table 자리는 ⑥ 이 대신한다
MONTHLY = ["summary_prose", "kpi_summary", "plan_variance", "risk_level", "promise_table", "wbs_table", "period_actuals",
           "s_curve_month", "changes_since", "delay_analysis", "condition_check", "points_table", "lookahead_3w"]
# 묶음 C(Task 28): 분기 끝에 ⑨ 자원 부하 · ⑦ 근거 자료(설계 3.5 — 12 · 13번). 월간은 그대로. ③ · ⑩ · ⑯ 은 고르개에만
QUARTERLY = ["summary_prose", "kpi_summary", "plan_variance", "risk_level", "spi_trend", "promise_table", "wbs_table",
             "changes_since", "delay_analysis", "scenario_compare", "condition_check", "resource_load", "evidence_list"]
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
    # R-6: ① 이 등록되어(Task 7) 그 자리를 promise_table 로 바꿨다 — 옛 milestone_table 은 기본에서 빠지고 등록부에는 남는다
    assert "promise_table" in registry.ids() and "milestone_table" in registry.ids()
    assert all("milestone_table" not in [s.data_binding for s in secs] for secs in (m, q))
    # 묶음 B: 월간의 delay_table 은 ⑥ 이 대신하고, delay_table 은 사용자 양식 · 저장된 보고서를 위해 등록부에 남는다
    assert "delay_table" in registry.ids() and "delay_table" not in [s.data_binding for s in m]
    assert "delay_table" not in [s.data_binding for s in q]


def test_new_sections_are_titled_by_the_registry_and_old_ones_keep_their_text():
    m = {s.data_binding: s for s in builtin_template("monthly").sections}
    q = {s.data_binding: s for s in builtin_template("quarterly").sections}
    for secs in (m, q):
        for b in ("plan_variance", "risk_level", "promise_table", "period_actuals", "changes_since", "delay_analysis",
                  "condition_check", "points_table", "resource_load", "evidence_list"):
            if b in secs:
                assert secs[b].heading.split(". ", 1)[1] == registry.spec_of(b).label
                assert (secs[b].table_columns, secs[b].section_prompt) == ([], "")
    # 옛 절: 제목(번호 뒤) · 열 · 절 지시는 지금 글 그대로
    assert m["summary_prose"].heading == "1. 월간 진행 요약"
    assert m["summary_prose"].section_prompt == "이번 달 계획 대비 실적 진도율, SPI, 완료 전망과 핵심 조치를 3~4문장으로 요약"
    # ① 은 새 절(등록부 이름표 「마일스톤 추적」 — 위 고리가 본다). 옛 「5. 주요 마일스톤 추적」(milestone_table)은 Task 7 이 바꿨다
    assert m["promise_table"].heading == "5. 마일스톤 추적"
    assert m["wbs_table"].heading == "6. WBS 작업 분류별 진도율 현황"
    assert m["lookahead_3w"].heading == "13. 익월 중점 추진 일정"  # 묶음 B 가 앞에 세 절을 끼워 번호가 11 → 13
    assert q["spi_trend"].heading == "5. 분기 SPI 추이 및 진행 흐름"
    assert q["promise_table"].heading == "6. 마일스톤 추적"
    assert q["scenario_compare"].table_columns == ["시나리오", "예상 완료일", "완료일 차이", "크리티컬 수", "상태"]
    # 묶음 C: 분기의 끝 두 절(설계 3.5) — 월간에는 없다. 기본에 없는 것(고르개에만): ③ 주공정 · ⑩ 요약 표 · ⑯ 날씨
    assert (q["resource_load"].heading, q["evidence_list"].heading) == ("12. 자원 부하", "13. 근거 자료")
    assert len(q) == 13 and len(m) == 13 and not {"resource_load", "evidence_list"} & set(m)
    assert not {"critical_path", "visual_tables", "weather_notes"} & (set(m) | set(q))
    assert q["summary_prose"].section_prompt == "분기 전체 진도 성과, SPI 추세, 마일스톤 완료 리스크와 차분기 전략을 핵심 위주로 정리"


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
        assert by["promise_table"]["lead"] and len(by["promise_table"]["tables"][0]["rows"]) == 3  # ① 마일스톤 셋
        # 묶음 B: 자료가 있는 절은 실제 값, 없는 절은 블록 자신의 빈 상태 글(보고서에 「자료를 읽지 못했습니다」가 아니다)
        for b in ("period_actuals", "changes_since", "delay_analysis"):
            if b in by:
                assert by[b]["lead"] or by[b]["tables"] or by[b]["text"], b
        if cadence == "quarterly":  # 묶음 C: 자원 부하는 그림 창의 표(시험 일정에는 자원이 없어 그 창의 글), 근거는 빈 글 — 실패 줄이 아니다
            assert by["resource_load"]["tables"] or by["resource_load"]["text"]
            assert by["evidence_list"]["text"] == "이 일정에 붙은 근거가 없습니다"
        if cadence == "monthly":  # 고침 1(Minor 4): 「자료 없음」 한 줄로는 통과하지 못한다 — 시험 일정에는 포인트 줄이 있다
            assert by["points_table"]["lead"] and by["points_table"]["tables"][0]["rows"]

        html = client.get(f"/api/schedules/{sid}/reports/{rep['id']}/export?format=html", headers=admin)
        assert html.status_code == 200
        assert [b["heading"] for b in blocks if f"<h2>{b['heading']}</h2>" in html.text] == [b["heading"] for b in blocks]
        assert FAILED not in html.text
        docx = client.get(f"/api/schedules/{sid}/reports/{rep['id']}/export?format=docx", headers=admin)
        assert docx.status_code == 200
        xml = zipfile.ZipFile(io.BytesIO(docx.content)).read("word/document.xml").decode("utf-8")
        assert all(b["heading"] in xml for b in blocks) and FAILED not in xml
        assert by["condition_check"]["lead"] in html.text and by["condition_check"]["lead"] in xml


def test_old_builtin_report_regenerates_into_the_new_order(client, session, admin, monkeypatch):
    """옛 기본 양식(7절)으로 만든 보고서(template_id 없음)는 저장된 그대로 열리고, [다시 만들기] 하면 지금 기본 양식(13절)이 된다.
    제목 · 기간은 그대로(설계 3.4 · 확인 글)."""
    monkeypatch.setenv("CHRONOS_FAKE_LLM", "1")
    sid = milestone_kit.late(session)
    old = [("1. 월간 공정 요약", "prose", "summary_prose"), ("2. 핵심 공정 지표", "kpi", "kpi_summary"),
           ("3. WBS 공종별 공정률 현황", "table", "wbs_table"), ("4. 월간 공정률 S-커브", "chart", "s_curve_month"),
           ("5. 주요 마일스톤 추적", "table", "milestone_table"), ("6. 지연 현황 및 만회 대책", "table", "delay_table"),
           ("7. 익월 중점 추진 일정", "table", "lookahead_3w")]
    row = ReportRow(schedule_id=sid, template_id=None, template_name="기본 월간 공정 보고서", cadence="monthly", period_label="2027년 2월",
                    title="옛 기본 보고서", data_date="2027.02.26", schedule_version=1, created_by="가상 작성자",
                    blocks_json=[{"id": f"s{i}", "heading": h, "block_kind": k, "data_binding": b, "text": "옛 글"}
                                 for i, (h, k, b) in enumerate(old, 1)], style_json={})
    session.add(row)
    session.commit()
    rid = row.id
    before = client.get(f"/api/schedules/{sid}/reports/{rid}", headers=admin).json()
    assert [b["data_binding"] for b in before["blocks"]] == [b for _, _, b in old]  # 저장된 것은 그대로 열린다
    assert before["template_name"] == "기본 월간 공정 보고서"  # 저장된 양식 이름도 그대로(일반 일정 용어 — 새 이름은 다시 만들 때)

    again = client.post(f"/api/schedules/{sid}/reports/{rid}/regenerate", headers=admin, json={})
    assert again.status_code == 200, again.text
    got = again.json()
    assert [b["data_binding"] for b in got["blocks"]] == MONTHLY
    assert [b["heading"] for b in got["blocks"]] == [s.heading for s in builtin_template("monthly").sections]
    assert (got["title"], got["period_label"], got["template_name"]) == ("옛 기본 보고서", "2027년 2월", BUILTIN_MONTHLY.name)
    assert (got["period_start"], got["period_end"]) == ("2027-02-01", "2027-02-28")  # 기간은 이름표와 같은 달(R-27 — 지금 기준일 03-03 의 달이 아니다)
    assert not any(b["text"].startswith(FAILED) for b in got["blocks"])
