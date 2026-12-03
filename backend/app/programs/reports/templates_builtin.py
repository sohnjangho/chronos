"""기본 제공 보고서 양식(월간 · 분기별)."""

from app.programs.reports import registry
from app.programs.reports.schemas import (
    Cadence,
    StyleMemory,
    TemplateOut,
    TemplateSection,
)


def _numbered(rows: list[tuple[str, str, str, dict]]) -> list[TemplateSection]:
    """(연결 자료, 종류, 번호 없는 제목, 그 밖의 칸) 줄에 차례대로 id 「s{n}」 과 제목 앞 「{n}. 」 을 붙인다 —
    뒤 묶음이 줄을 끼워도 번호를 손으로 고치지 않는다."""
    return [
        TemplateSection(id=f"s{n}", heading=f"{n}. {heading}", block_kind=kind, data_binding=binding, **extra)
        for n, (binding, kind, heading, extra) in enumerate(rows, 1)
    ]


def _new(binding: str) -> tuple[str, str, str, dict]:
    """새 연결 자료의 줄 — 제목은 등록부의 화면 이름, 종류는 등록부의 종류."""
    spec = registry.spec_of(binding)
    assert spec is not None, binding
    return binding, spec.kind, spec.label, {}


_WBS_COLS = ["WBS", "가중치", "계획(%)", "실적(%)", "차이(%p)"]

# 묶음 B: 월간의 delay_table 자리는 ⑥ delay_analysis 가 대신한다(delay_table 은 등록부에 남는다).
# ① 자리(월간 5 · 분기 6): ① promise_table(설계 3.5 — 옛 milestone_table 자리를 대신한다, rulings R-6). 옛 것은 고르개에 남는다.
BUILTIN_MONTHLY = TemplateOut(
    id=None,
    builtin_key="monthly",
    schedule_id=None,
    project_name=None,
    cadence="monthly",
    name="기본 월간 진행 보고서",
    is_default=False,
    is_builtin=True,
    sections=_numbered([
        ("summary_prose", "prose", "월간 진행 요약",
         {"section_prompt": "이번 달 계획 대비 실적 진도율, SPI, 완료 전망과 핵심 조치를 3~4문장으로 요약"}),
        ("kpi_summary", "kpi", "핵심 일정 지표", {}),
        _new("plan_variance"),
        _new("risk_level"),
        _new("promise_table"),
        ("wbs_table", "table", "WBS 작업 분류별 진도율 현황", {"table_columns": _WBS_COLS}),
        _new("period_actuals"),
        ("s_curve_month", "chart", "월간 진도율 S-커브", {}),
        _new("changes_since"),
        _new("delay_analysis"),
        _new("condition_check"),
        _new("points_table"),
        ("lookahead_3w", "table", "익월 중점 추진 일정", {"table_columns": ["일자", "구분", "작업명", "선행·유의사항"]}),
    ]),
    style=StyleMemory(tone="~습니다 (간결한 보고서 체)", date_format="YYYY.MM.DD", number_precision=1),
    created_by="ChronOS",
)

BUILTIN_QUARTERLY = TemplateOut(
    id=None,
    builtin_key="quarterly",
    schedule_id=None,
    project_name=None,
    cadence="quarterly",
    name="기본 분기별 진행 보고서",
    is_default=False,
    is_builtin=True,
    sections=_numbered([
        ("summary_prose", "prose", "분기 경영 요약",
         {"section_prompt": "분기 전체 진도 성과, SPI 추세, 마일스톤 완료 리스크와 차분기 전략을 핵심 위주로 정리"}),
        ("kpi_summary", "kpi", "분기 핵심 일정 성과 (KPI)", {}),
        _new("plan_variance"),
        _new("risk_level"),
        ("spi_trend", "chart", "분기 SPI 추이 및 진행 흐름", {}),
        _new("promise_table"),
        ("wbs_table", "table", "WBS 작업 분류별 누적 진도", {"table_columns": _WBS_COLS}),
        _new("changes_since"),
        _new("delay_analysis"),
        ("scenario_compare", "table", "만회 시나리오 비교 및 차분기 전략",
         {"table_columns": ["시나리오", "예상 완료일", "완료일 차이", "크리티컬 수", "상태"]}),
        _new("condition_check"),
        _new("resource_load"),  # 묶음 C(설계 3.5): 분기 끝에 ⑨ 자원 부하 · ⑦ 근거 자료. ③ · ⑩ · ⑯ 은 고르개에만
        _new("evidence_list"),
    ]),
    style=StyleMemory(tone="~습니다 (경영 보고서 체)", date_format="YYYY.MM.DD", number_precision=1),
    created_by="ChronOS",
)


def builtin_template(cadence: Cadence) -> TemplateOut:
    return BUILTIN_QUARTERLY.model_copy(deep=True) if cadence == "quarterly" else BUILTIN_MONTHLY.model_copy(deep=True)
