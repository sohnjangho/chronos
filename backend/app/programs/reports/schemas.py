"""보고서 스키마(월간 · 분기별, 일간 제외)."""

from typing import Literal

from pydantic import BaseModel, Field

MAX_HEADING_LEVEL = 9  # 제목 단계의 끝 — Word 읽개 · 절 목록(`#{1,9}`) · LearnOutlineItem.level 이 같이 쓴다(최종 검토 I2)

Cadence = Literal["monthly", "quarterly"]
BlockKind = Literal["prose", "kpi", "table", "chart", "manual"]
DataBinding = Literal[
    "summary_prose",
    "kpi_summary",
    "wbs_table",
    "milestone_table",
    "s_curve_month",
    "spi_trend",
    "delay_table",
    "lookahead_3w",
    "scenario_compare",
    "manual_input",
]


class TemplateSection(BaseModel):
    id: str = Field(min_length=1, max_length=60)
    heading: str = Field(min_length=1, max_length=160)
    block_kind: BlockKind
    data_binding: DataBinding
    table_columns: list[str] = Field(default_factory=list)
    section_prompt: str = ""


class LearnOutlineItem(BaseModel):
    """원본의 제목 후보 한 줄(양식 항목이 된 것 · 싣지 않은 것) — 원본 차례."""

    order: int  # 원본에서의 차례(1부터) = 프롬프트의 후보 번호 c{order}. 글 · 그림 길의 에이전트 결과에서는 그 목록의 차례
    level: int = Field(ge=1, le=MAX_HEADING_LEVEL)  # 제목 단계(목록 줄은 바로 위 제목 + 1, 목차 · 표지 줄은 1)
    heading: str  # 원본 제목(뼈대 글의 번호 포함, 표시는 뺌)
    status: Literal["bound", "manual", "dropped"]
    data_binding: DataBinding | None = None  # bound · manual 일 때
    section_id: str | None = None  # 초안 항목 id — dropped 면 None
    table_columns: list[str] = Field(default_factory=list)  # 이 줄 아래의 원본 표 열(싣지 않은 후보도)
    reason: str = ""  # manual · dropped 의 까닭(화면 글)
    decided_by: Literal["rule", "agent"] = "rule"
    mark: Literal["heading", "list", "toc", "cover"] = "heading"  # 읽개의 표시(# · (목록) · (목차) · (표지))


class LearnCoverage(BaseModel):
    source: Literal["docx", "text", "image", "builtin"]  # 무엇으로 초안을 만들었나(builtin = 제목을 못 찾아 기본 양식)
    headings_total: int  # 초안이 항목 단계로 본 제목 줄 수(mark heading · level ∈ 초안의 항목 단계)
    captured: int  # 그 가운데 (에이전트 판단 뒤) 항목이 된 수 — 늘 headings_total 이하. 다른 단계 · 표시에서 올린 항목은 bound · manual 에만
    bound: int  # outline 의 상태별 수
    manual: int
    dropped: int
    tables_total: int  # 항목 아래의 표 수
    tables_with_columns: int  # 그 가운데 열 이름을 읽은 표 수
    order_kept: bool  # 초안 항목의 차례가 원본 차례와 같은가
    llm: Literal["used", "skipped", "failed"]  # AI 분석을 썼나 / 부르지 않았나(가짜 LLM · Word 뼈대에 후보 없음) / 실패해 규칙만 썼나


class StyleMemory(BaseModel):
    tone: str = "~습니다 (간결한 보고서 체)"
    date_format: str = "YYYY.MM.DD"
    number_precision: int = Field(default=1, ge=0, le=2)
    header_note: str = ""
    learned_rules: list[str] = Field(default_factory=list)


class TemplateOut(BaseModel):
    id: int | None = None
    builtin_key: str | None = None
    schedule_id: int | None = None
    project_name: str | None = None
    cadence: Cadence
    name: str
    is_default: bool
    is_builtin: bool
    source_file_id: int | None = None
    source_file_name: str | None = None
    sections: list[TemplateSection]
    style: StyleMemory
    created_by: str
    updated_at: str | None = None


class TemplateListOut(BaseModel):
    current_project: list[TemplateOut]
    other_projects: list[TemplateOut]
    builtins: list[TemplateOut]


class TemplateLearnIn(BaseModel):
    file_id: int
    schedule_id: int
    cadence: Cadence | None = None
    name: str | None = None
    auto_save: bool = False


class TemplateLearnOut(BaseModel):
    suggested_name: str
    suggested_cadence: Cadence
    source_file_id: int
    source_file_name: str
    analysis_summary: str
    sections: list[TemplateSection]
    style: StyleMemory
    saved_template: TemplateOut | None = None
    notes: list[str] = Field(default_factory=list)  # 읽지 않은 것 · AI 분석의 알림(화면 글 그대로)
    outline: list[LearnOutlineItem] = Field(default_factory=list)  # 원본의 제목 후보마다 무엇이 됐는지(누가 정했는지)
    coverage: LearnCoverage | None = None


class TemplateCreateIn(BaseModel):
    schedule_id: int
    cadence: Cadence
    name: str = Field(min_length=1, max_length=160)
    is_default: bool = True
    source_file_id: int | None = None
    source_file_name: str | None = None
    sections: list[TemplateSection] = Field(min_length=1)
    style: StyleMemory = Field(default_factory=StyleMemory)


class TemplateUpdateIn(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=160)
    cadence: Cadence | None = None
    is_default: bool | None = None
    sections: list[TemplateSection] | None = None
    style: StyleMemory | None = None


class TemplateAdoptIn(BaseModel):
    schedule_id: int
    is_default: bool = True
    name: str | None = Field(default=None, min_length=1, max_length=160)


class ReportBlock(BaseModel):
    id: str
    heading: str
    block_kind: BlockKind
    data_binding: DataBinding
    text: str = ""
    auto_text: bool = False  # 서술을 AI 에게 받지 못해 코드가 만든 문안으로 채웠다(화면에만 알린다)
    metrics: list[dict] = Field(default_factory=list)
    table: dict | None = None
    chart: dict | None = None


class ReportGenerateIn(BaseModel):
    cadence: Cadence
    template_id: int | None = None
    use_builtin: bool = False
    period_label: str | None = Field(default=None, max_length=60)
    title: str | None = Field(default=None, max_length=200)
    extra_note: str = ""


class ReportUpdateIn(BaseModel):
    title: str | None = Field(default=None, min_length=1, max_length=200)
    period_label: str | None = Field(default=None, min_length=1, max_length=60)
    status: Literal["draft", "final"] | None = None
    blocks: list[ReportBlock] | None = None


class ReportRegenerateIn(BaseModel):
    template_id: int | None = None
    use_builtin: bool = False
    extra_note: str = ""


class ReportReviseIn(BaseModel):
    block_id: str
    instruction: str = Field(min_length=1, max_length=500)
    remember_rule: bool = False


class ReportSummaryOut(BaseModel):
    id: int
    schedule_id: int
    template_id: int | None
    template_name: str
    cadence: Cadence
    period_label: str
    title: str
    data_date: str
    schedule_version: int
    status: str
    created_by: str
    updated_at: str


class ReportOut(ReportSummaryOut):
    blocks: list[ReportBlock]
    style: StyleMemory


class ReportListOut(BaseModel):
    items: list[ReportSummaryOut]


class BindingOut(BaseModel):
    """연결 자료 등록부의 한 줄(화면 고르개)."""

    id: str
    label: str
    group: str
    kind: str
    half: bool
    window: str | None = None


class BindingsOut(BaseModel):
    groups: list[str]  # 묶음 차례
    items: list[BindingOut]  # 묶음 차례, 묶음 안은 등록부에 적힌 차례
