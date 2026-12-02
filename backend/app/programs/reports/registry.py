"""연결 자료 등록부 — 연결 자료 하나의 이름표(id · 화면 이름 · 묶음 · 블록 종류 · 절반 허락 · 학습 낱말과 한 줄 설명 · 여는 창).

학습기의 규칙표(learn_outline.RULES) · 값 목록(VALID_BINDINGS · 응답 스키마의 enum) · 프롬프트의 슬롯 줄과 화면 고르개
(GET /api/reports/bindings)가 모두 여기서 나온다. 스키마를 import 하지 않는 순수 자료다(스키마가 이 모듈을 쓴다).
연결 자료 id 는 더하기만 하고 지우거나 이름을 바꾸지 않는다(옛 양식 · 보고서가 그 id 를 저장하고 있다).
"""

from dataclasses import dataclass
from typing import Literal

from app.programs.milestones.sentence import TITLE as MILESTONES_TITLE

Kind = Literal["prose", "kpi", "table", "chart", "manual"]  # 블록 종류 — schemas.BlockKind 와 같은 값(시험이 견준다)
GROUPS = ("요약·지표", "기한·마일스톤", "실적·변경", "지연·만회", "위험·조건", "그 밖")


@dataclass(frozen=True)
class BindingSpec:
    id: str
    label: str  # 화면 고르개의 이름
    group: str  # GROUPS 가운데 하나
    kind: Kind  # 블록 종류
    half: bool  # 절반 너비를 허락하는가(설계 5.5)
    words: tuple[str, ...] = ()  # 학습 규칙의 낱말(새 13가지만 — 옛 10가지의 규칙은 learn_outline 의 표 그대로)
    hint: str = ""  # 학습 프롬프트의 한 줄 설명
    window: str | None = None  # 「외 n개」 옆 단추가 여는 프로그램 id — frontend/src/programs/*/index.ts 의 id


# 설계 4.2 표의 차례 — 학습 규칙표에서 새 연결 자료의 줄이 이 차례로 옛 규칙 앞에 선다
LEARN_ORDER: tuple[str, ...] = ("changes_since", "period_actuals", "plan_variance", "critical_path", "points_table",
                                "condition_check", "delay_analysis", "risk_level", "resource_load", "visual_tables",
                                "weather_notes", "evidence_list", "promise_table")

_SPECS: tuple[BindingSpec, ...] = (
    BindingSpec("summary_prose", "에이전트 공정 요약 (문장 작성)", "요약·지표", "prose", True,
                hint="핵심 요약·경영 요약·총평·개요·금월 추진 요약 서술 문단"),
    BindingSpec("kpi_summary", "핵심 공정 지표 (KPI)", "요약·지표", "kpi", True,
                hint="계획/실적 공정률, SPI, 예상 준공일, 잔여일 등 핵심 KPI 지표 카드"),
    BindingSpec("s_curve_month", "월간 공정률 S-커브 차트", "요약·지표", "chart", True,
                hint="월별/누적 공정률 S-커브 추이 그래프"),
    BindingSpec("spi_trend", "일정 수행 지수(SPI) 추이 차트", "요약·지표", "chart", True,
                hint="SPI·공정 효율 추이 그래프"),
    BindingSpec("milestone_table", "마일스톤 달성·예측 표", "기한·마일스톤", "table", False,
                hint="주요 마일스톤·이정표·준공 전망 표"),
    BindingSpec("wbs_table", "WBS 공종별 공정률 표", "실적·변경", "table", False,
                hint="WBS·공종별 진도/공정률/실적 현황 표"),
    BindingSpec("lookahead_3w", "예정 일정 (Lookahead) 표", "실적·변경", "table", False,
                hint="3주 룩어헤드·차기/익월/향후 착수 예정 작업 표"),
    BindingSpec("delay_table", "지연 현황 및 만회 대책 표", "지연·만회", "table", False,
                hint="지연 작업·지연 원인 분석·만회 대책·리스크/이슈 표"),
    BindingSpec("scenario_compare", "만약에 시나리오 비교 표", "지연·만회", "table", False,
                hint="만회안·단축안·시나리오 비교 표"),
    BindingSpec("plan_variance", "계획 이행률과 편차", "요약·지표", "kpi", True,
                words=("이행률", "준수율", "계획대비편차", "공정편차"), window="progress",
                hint="계획 이행률(누계)·주공정 편차·준공 편차·기한 여유 카드"),
    BindingSpec("risk_level", "위험 등급", "위험·조건", "kpi", True,
                words=("위험등급", "종합판정", "신호등"),
                hint="주의할 일정 위젯의 등급(위험·주의·양호)과 그 수 다섯"),
    BindingSpec("condition_check", "조건 점검", "위험·조건", "table", True,
                words=("계약조건", "조건점검", "제약조건"), window="conditions",
                hint="조건 통과·위반·자동 점검 안 됨 수와 위반한 조건 목록"),
    BindingSpec("points_table", "관리 포인트", "위험·조건", "table", False,
                words=("관리포인트", "중점관리", "집중관리", "관심공정"), window="points",
                hint="앞으로 n주 안의 주공정·주공정 직전 작업"),
    BindingSpec("changes_since", "지난 보고 이후 달라진 것", "실적·변경", "table", False,
                words=("전월대비", "전회대비", "지난보고", "변경사항", "변동사항", "변경내역", "달라진"), window="compare",
                hint="지난 보고서 때의 버전과 지금 일정의 작업별 차이(첫 보고는 Plan 과)"),
    BindingSpec("period_actuals", "기간 안의 실적", "실적·변경", "table", False,
                words=("금월실적", "당월실적", "금회실적", "추진실적", "수행실적", "주요실적", "분기실적"), window="progress",
                hint="보고 기간 안에 착수·완료한 작업과 진도가 바뀐 작업"),
    BindingSpec("delay_analysis", "지연 분석과 만회안 효과", "지연·만회", "table", False,
                words=("지연분석", "영향분석", "귀책", "만회효과", "만회대책"), window="delays",
                hint="지연별 흡수·준공 영향·책임별 합과 만회안마다 당김이 준공에 반영되는 정도"),
    BindingSpec("visual_tables", "요약 표(지연 영향 · 안 비교)", "지연·만회", "table", False,
                words=("총괄표", "요약표", "종합표"), hint="그림 창의 검증된 표 둘(지연 영향·안 비교)을 그림 없이"),
    BindingSpec("critical_path", "주공정(크리티컬 패스)", "위험·조건", "table", False,
                words=("주공정", "크리티컬", "criticalpath", "임계경로"), window="gantt",
                hint="남은 주공정 작업(시작 순)"),
    BindingSpec("resource_load", "자원 부하", "그 밖", "table", False,
                words=("자원", "인력", "장비", "투입현황", "동원현황"), hint="자원마다 한도·최고 사용·한도 넘은 날"),
    BindingSpec("weather_notes", "날씨", "그 밖", "table", True,
                words=("날씨", "기상", "강우", "우천", "작업불능일"), hint="이 일정에 붙은 날씨(평년 통계) 근거의 글"),
    BindingSpec("evidence_list", "근거 자료", "그 밖", "table", False,
                words=("근거", "참고자료", "출처", "참고문헌"), hint="이 일정의 조건·가정에 붙은 근거(제목·출처·날짜·쓰인 곳)"),
    BindingSpec("promise_table", MILESTONES_TITLE, "기한·마일스톤", "table", False,
                words=("약속", "계약마일스톤", "기한준수"), window="progress",  # 위젯 계획 뒤 마일스톤 추적은 공정률 창 안에 있다
                hint="마일스톤마다 기한 대비·Plan 대비를 한 표에(마일스톤 추적)"),
    BindingSpec("manual_input", "직접 입력", "그 밖", "manual", True,
                hint="위 ChronOS 공정 데이터와 무관한 순수 자유 기입란(예: 현장 안전 특기사항, 발주처 일반 전달메모)에만 사용"),
)



def _order_key(s: BindingSpec) -> tuple[int, bool]:
    """묶음 차례, 직접 입력은 늘 맨 끝(프롬프트의 그 줄이 「위」의 슬롯 줄 전부를 가리키고 고르개에서도 묶음 끝) — 안정 정렬이라
    묶음 안은 적힌 차례."""
    return GROUPS.index(s.group), s.id == "manual_input"


_ORDERED: tuple[BindingSpec, ...] = tuple(sorted(_SPECS, key=_order_key))
_BY_ID: dict[str, BindingSpec] = {s.id: s for s in _ORDERED}


def specs() -> tuple[BindingSpec, ...]:
    """묶음 차례(GROUPS), 묶음 안은 적힌 차례, manual_input 은 맨 끝."""
    return _ORDERED


def ids() -> frozenset[str]:
    return frozenset(_BY_ID)


def spec_of(binding: str) -> BindingSpec | None:
    return _BY_ID.get(binding)


def kind_of(binding: str) -> Kind:
    """연결 자료의 블록 종류. 모르면 "manual"."""
    spec = _BY_ID.get(binding)
    return spec.kind if spec else "manual"


def allows_half(binding: str) -> bool:
    """절반 너비를 허락하는가. 모르면 False."""
    spec = _BY_ID.get(binding)
    return spec.half if spec else False


def learn_rules() -> tuple[tuple[tuple[str, ...], Kind, str], ...]:
    """학습 규칙표의 새 줄 (낱말, 종류, id) — LEARN_ORDER 차례, 등록되고 낱말이 있는 것만."""
    return tuple((s.words, s.kind, s.id) for b in LEARN_ORDER if (s := _BY_ID.get(b)) is not None and s.words)


def prompt_lines() -> str:
    """학습 프롬프트의 슬롯 줄들 — specs() 차례로 「- {id} (block_kind='{kind}'): {hint}」."""
    return "\n".join(f"- {s.id} (block_kind='{s.kind}'): {s.hint}" for s in _ORDERED)
