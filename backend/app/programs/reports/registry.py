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
    words: tuple[str, ...] = ()  # 학습 초안의 낱말(새 13가지만 — 옛 10가지의 규칙은 learn_outline 의 표 그대로). 확실한 것만(R-37)
    hint: str = ""  # 학습 프롬프트의 한 줄 설명
    window: str | None = None  # 「외 n개」 옆 단추가 여는 프로그램 id — frontend/src/programs/*/index.ts 의 id


# 설계 4.2 표의 차례 — 학습 규칙표에서 새 연결 자료의 줄이 이 차례로 옛 규칙 앞에 선다
LEARN_ORDER: tuple[str, ...] = ("changes_since", "period_actuals", "plan_variance", "critical_path", "points_table",
                                "condition_check", "delay_analysis", "risk_level", "resource_load", "visual_tables",
                                "weather_notes", "evidence_list", "promise_table")

# 낱말(words)은 LLM 에 주는 초안이자 LLM 을 못 쓸 때의 대비책일 뿐이다(판정 R-37) — 그 낱말이 제목에 있으면 사람도 망설임 없이 그
# 자료라고 할 것만 둔다. 늘리지 않는다. 애매한 제목은 초안에서 직접 입력으로 남고 LLM 이 정한다.
# 한 줄 설명(hint)은 LLM 이 고를 때 읽는 글이다 — 그 자료가 무엇을 보이고 무엇을 보이지 않는지를 말해 헷갈리는 짝을 가른다.
_SPECS: tuple[BindingSpec, ...] = (
    BindingSpec("summary_prose", "에이전트 진행 요약 (문장 작성)", "요약·지표", "prose", True,
                hint="핵심 요약·경영 요약·총평·개요·금월 추진 요약 서술 문단(에이전트가 쓰는 글만 — 표·카드·등급 없음)"),
    BindingSpec("kpi_summary", "핵심 일정 지표 (KPI)", "요약·지표", "kpi", True,
                hint="계획/실적 진도율, SPI, 예상 완료일, 잔여일 등 핵심 KPI 지표 카드"),
    BindingSpec("s_curve_month", "월간 진도율 S-커브 차트", "요약·지표", "chart", True,
                hint="월별/누적 진도율 S-커브 추이 그래프"),
    BindingSpec("spi_trend", "일정 수행 지수(SPI) 추이 차트", "요약·지표", "chart", True,
                hint="SPI·일정 효율 추이 그래프"),
    BindingSpec("milestone_table", "마일스톤 달성·예측 표", "기한·마일스톤", "table", False,
                hint="주요 마일스톤·이정표·완료 전망 표 — Plan(계획)·예측·차이만, 원본 표의 열 이름을 따라 한다. 기한 대비는 없다"),
    BindingSpec("wbs_table", "WBS 작업 분류별 진도율 표", "실적·변경", "table", False,
                hint="WBS·작업 분류별 진도율/실적 현황 표"),
    BindingSpec("lookahead_3w", "예정 일정 (Lookahead) 표", "실적·변경", "table", False,
                hint="3주 룩어헤드·차기/익월/향후 착수 예정 작업 표"),
    BindingSpec("delay_table", "지연 현황 및 만회 대책 표", "지연·만회", "table", False,
                hint="지연 작업·지연 원인·리스크/이슈를 사건 목록으로만(사건·책임·완료일 영향·상태) — 원본 표의 열 이름을 따라 한다. "
                     "여유 흡수·책임별 합·만회안 효과는 없다"),
    BindingSpec("scenario_compare", "만약에 시나리오 비교 표", "지연·만회", "table", False,
                hint="만회안·단축안·시나리오를 안끼리 견주는 표(예상 완료일·완료일 차이·크리티컬 수·상태). 지연 사건은 없다"),
    BindingSpec("plan_variance", "계획 이행률과 편차", "요약·지표", "kpi", True,
                words=("계획이행률", "공정준수율", "계획대비편차", "공정편차"), window="progress",
                hint="계획 이행률(누계)·크리티컬 패스 편차·완료일 편차·기한 여유 카드 — 진도율·SPI 카드는 kpi_summary"),
    BindingSpec("risk_level", "위험 등급", "위험·조건", "kpi", True,
                words=("위험등급",),  # 「종합판정」(품질 시험의 종합 판정) · 「신호등」(신호등 교체 공사)은 뺐다
                hint="주의할 일정 위젯의 등급(위험·주의·양호) 하나와 그 수 다섯 카드 — 서술 글이 아니고 위험 요인·리스크 목록도 아니다"),
    BindingSpec("condition_check", "조건 점검", "위험·조건", "table", True,
                words=("계약조건", "조건점검", "제약조건"), window="conditions",
                hint="이 일정에 건 조건(계약 기한·제약·기본 규칙)의 통과·위반·자동 점검 안 됨 수와 위반한 조건 목록 — "
                     "안전·품질 수칙의 준수 여부가 아니다"),
    BindingSpec("points_table", "관리 포인트", "위험·조건", "table", False,
                words=("관리포인트", "중점관리공정", "집중관리공정", "관심공정"), window="points",
                hint="앞으로 n주 안의 크리티컬·크리티컬 직전 작업(남은 크리티컬 패스 전체는 critical_path) — 안전·품질의 중점 관리 사항이 아니다"),
    BindingSpec("changes_since", "지난 보고 이후 달라진 것", "실적·변경", "table", False,
                words=("전월대비", "전회대비", "지난보고", "달라진"), window="compare",
                hint="지난 보고서 때의 버전과 지금 일정의 작업별 차이(첫 보고는 Plan 과) — 일정 날짜를 견준다. "
                     "설계·계약·인력의 변경 내역이 아니다"),
    BindingSpec("period_actuals", "기간 안의 실적", "실적·변경", "table", False,
                words=("금월실적", "당월실적", "금회실적", "추진실적", "수행실적", "주요실적", "분기실적"), window="progress",
                hint="보고 기간 안에 착수·완료한 작업과 진도가 바뀐 작업 목록 — 작업 분류별 누계 진도율은 wbs_table, "
                     "실적을 풀어 쓴 글은 summary_prose, 다음 기간 계획은 lookahead_3w"),
    BindingSpec("delay_analysis", "지연 분석과 만회안 효과", "지연·만회", "table", False,
                words=("지연분석", "지연영향분석", "귀책", "만회효과", "만회대책"), window="delays",
                hint="지연별 여유 흡수·완료일 영향·책임별 합과 만회안마다 당김이 완료일에 반영되는 정도(표 둘) — "
                     "안끼리의 완료일·크리티컬 비교는 scenario_compare"),
    BindingSpec("visual_tables", "요약 표(지연 영향 · 안 비교)", "지연·만회", "table", False,
                # 낱말 없음 — 「총괄표 · 요약표 · 종합표」는 공정 전체의 표이지 이 자료가 아니다. LLM 이 뜻으로만 잇는다
                hint="그림 창의 검증된 표 둘(지연 영향·안 비교)을 그림 없이 — 일정 전체의 총괄·요약 표가 아니다"),
    BindingSpec("critical_path", "크리티컬 패스", "위험·조건", "table", False,
                words=("주공정", "크리티컬", "criticalpath", "임계경로"), window="gantt",
                hint="남은 크리티컬 작업 전체를 시작 순으로(시작·종료·기간·여유) — 지연 분석·위험 등급은 싣지 않는다"),
    BindingSpec("resource_load", "자원 부하", "그 밖", "table", False,
                words=("자원투입", "자원부하", "자원배분"),  # 「자원 순환」 · 「인력 투입 실적」을 가져가지 않게
                hint="일정에 넣은 자원(인력·장비)마다 한도·최고 사용·한도 넘은 날 — 투입 인원 실적·자재 반입 현황이 아니다"),
    BindingSpec("weather_notes", "날씨", "그 밖", "table", True,
                words=("날씨", "기상현황", "기상조건", "기상여건"),  # 「기상 장비 반입」 · 「강우 대비 배수 계획」 · 작업 불능일 집계는 아니다
                hint="이 일정에 붙은 날씨(평년 통계) 근거의 글 — 이번 기간의 관측값·작업 불능일 집계가 아니다"),
    BindingSpec("evidence_list", "근거 자료", "그 밖", "table", False,
                words=("근거자료", "참고자료", "출처"),
                hint="이 일정의 조건·가정에 붙은 근거(제목·출처·날짜·쓰인 곳) 목록 — 수치의 산정 근거나 지연 사유를 풀어 쓴 글이 아니다"),
    BindingSpec("promise_table", MILESTONES_TITLE, "기한·마일스톤", "table", False,
                words=("계약마일스톤", "기한준수"), window="progress",  # 위젯 계획 뒤 마일스톤 추적은 진도율 창 안에 있다
                hint="마일스톤마다 기한 대비·Plan 대비를 한 표에(마일스톤 추적) — 상태·사유까지, 열 고정(원본 열 이름을 따르지 않는다)"),
    BindingSpec("manual_input", "직접 입력", "그 밖", "manual", True,
                hint="위 ChronOS 일정 데이터와 무관한 순수 자유 기입란(예: 현장 안전 특기사항, 발주처 일반 전달메모)에만 사용"),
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
