"""보고서 스키마(월간 · 분기별, 일간 제외)."""

import logging
from datetime import date
from typing import Annotated, Any, Literal

from pydantic import BaseModel, BeforeValidator, Field, field_validator
from pydantic_core import PydanticCustomError

from app.programs.reports import registry

log = logging.getLogger(__name__)

MAX_HEADING_LEVEL = 9  # 제목 단계의 끝 — Word 읽개 · 절 목록(`#{1,9}`) · LearnOutlineItem.level 이 같이 쓴다(최종 검토 I2)

Cadence = Literal["monthly", "quarterly"]
BlockKind = Literal["prose", "kpi", "table", "chart", "manual"]
DataBinding = Annotated[str, Field(max_length=64)]  # 연결 자료 id — 등록부(registry)가 아는 값은 TemplateSection 이 쓸 때 걸러 낸다. 읽을 때는 모르는 값도 받는다(길이만 막는다)
Width = Literal["full", "half"]


class TemplateSection(BaseModel):
    id: str = Field(min_length=1, max_length=60)
    heading: str = Field(min_length=1, max_length=160)
    block_kind: BlockKind
    data_binding: DataBinding
    table_columns: list[str] = Field(default_factory=list)
    section_prompt: str = ""
    width: Width = "full"

    @field_validator("data_binding")
    @classmethod
    def _known_binding(cls, v: str) -> str:
        """쓸 때(양식 만들기 · 고치기 · 학습 결과)는 등록부에 있는 값만 — 읽기는 `read` 가 먼저 바꾼다."""
        if v not in registry.ids():
            raise PydanticCustomError("literal_error", "연결 자료는 등록부에 있는 값이어야 합니다")
        return v

    @classmethod
    def read_all(cls, raws: list[dict[str, Any]]) -> list["TemplateSection"]:
        """저장된 양식의 항목들을 읽는다 — 등록부에 없는(문자열이 아닌 것 포함) 연결 자료는 직접 입력으로(양식 목록 전체가 오류가 되지 않게).
        바꾼 것이 있으면 경고를 양식 하나에 한 번만 남긴다. 저장된 줄은 고치지 않는다."""
        ids = registry.ids()
        out: list[TemplateSection] = []
        changed: list[str] = []
        for raw in raws:
            binding = raw.get("data_binding")
            if not isinstance(binding, str) or binding not in ids:
                changed.append(f"{raw.get('id')!r}={binding!r}"[:120])
                raw = {**raw, "data_binding": "manual_input", "block_kind": "manual"}
            out.append(cls.model_validate(raw))
        if changed:
            log.warning("양식 항목 %d개의 연결 자료를 알 수 없어 직접 입력으로 읽습니다: %s", len(changed), ", ".join(changed[:5]))
        return out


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


MAX_TABLE_COLUMNS = 24
MAX_TABLE_ROWS = 2000
MAX_CELL_CHARS = 2000
MAX_BLOCK_TABLES = 12
MAX_LEAD_CHARS = 2000


def _cell(v: Any) -> str:
    """칸은 글로 둔다 — 수 · 참거짓 · 빈 값은 글로 바꾸고, 목록 · 사전은 받지 않는다."""
    if v is None:
        return ""
    if isinstance(v, str):
        return v
    if isinstance(v, (bool, int, float)):
        return str(v)
    raise ValueError("표의 칸은 글 또는 수여야 합니다")


Cell = Annotated[str, BeforeValidator(_cell), Field(max_length=MAX_CELL_CHARS)]


class ReportTable(BaseModel):
    """새 연결 자료의 표 — 한 블록에 여러 개(`ReportBlock.tables`)."""

    caption: str = ""
    columns: list[str] = Field(default_factory=list, max_length=MAX_TABLE_COLUMNS)
    groups: list[dict] = Field(default_factory=list, max_length=MAX_TABLE_COLUMNS)  # 표 머리 묶음 [{label, span}] — 없으면 빈 목록
    rows: list[Annotated[list[Cell], Field(max_length=MAX_TABLE_COLUMNS)]] = Field(default_factory=list, max_length=MAX_TABLE_ROWS)  # 칸은 글(수는 글로). 글 안의 「\n」 뒤는 작은 글(둘째 줄)
    more: int = 0  # 잘린 줄 수 → 「외 n개」
    note: str = ""  # 표 아래 한 줄. rows 가 비면 표 대신 이 글
    row_links: list[str] = Field(default_factory=list, max_length=MAX_TABLE_ROWS)  # 줄마다 첫 칸의 주소("" = 없음)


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
    width: Width = "full"
    lead: str = Field(default="", max_length=MAX_LEAD_CHARS)
    tables: list[ReportTable] = Field(default_factory=list, max_length=MAX_BLOCK_TABLES)
    # 만들개가 자료를 읽지 못한 블록(text = 「자료를 읽지 못했습니다 — …」) — 화면이 그 블록에 「읽지 못함」을 단다(R-42 ⑥).
    # 참일 때만 싣는다: 다른 블록 · 옛 블록의 저장 꼴은 그대로(옛 블록은 칸 없이 거짓으로 읽힌다)
    failed: bool = Field(default=False, exclude_if=lambda v: not v)


class ReportGenerateIn(BaseModel):
    cadence: Cadence
    template_id: int | None = None
    use_builtin: bool = False
    period_label: str | None = Field(default=None, max_length=60)
    period_start: date | None = None  # 보고 기간 — 빈 쪽은 기준일이 든 달 · 분기(period.resolve)
    period_end: date | None = None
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
    period_start: str | None = None  # ISO 날짜. 기간 칸 전에 만든 보고서는 None([다시 만들기] 때 채운다)
    period_end: str | None = None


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
