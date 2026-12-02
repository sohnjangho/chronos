"""마일스톤 추적 응답 칸. 화면 타입·내보내기 책·에이전트 도구가 이 이름을 쓴다."""

from datetime import date
from typing import Literal

from pydantic import BaseModel

from app.programs.milestones.promises import PromiseKind
from app.programs.milestones.rows import Status


class ChainOut(BaseModel):
    id: str
    name: str
    start: date
    finish: date
    done: bool
    critical: bool


class DelayLineOut(BaseModel):
    activity_id: str
    name: str
    days: int
    cause: str
    date: date


class WhyOut(BaseModel):
    promise: date | None
    forecast: date
    delta: int | None
    plan: date | None
    violated: bool
    plan_note: str | None
    chain: list[ChainOut]
    delays: list[DelayLineOut]
    open_count: int
    open_names: list[str]


class RowOut(BaseModel):
    """promise · delta = 상태를 정한 견주는 날과 그 차이(기한이 있으면 기한, 없으면 Plan) — 차트의 ◇ · 상태 · 지연 분석이 쓴다.
    표의 칸은 새 칸을 쓴다: deadline* = 기한(날짜 조건이 걸린 줄만, 없으면 None) · plan* = Plan 종료 대비(Plan 이 없으면 None)."""

    id: str
    name: str
    group: str  # 맨 위 WBS 코드(없으면 "")
    kind: PromiseKind
    kind_label: str
    promise: date | None
    forecast: date
    done: bool
    delta: int | None
    days_left: int | None
    plan: date | None
    critical: bool
    status: Status
    status_text: str
    glyph: str
    violated: bool
    reason: str  # cut(reason_full)
    reason_full: str
    why: WhyOut
    deadline: date | None  # 기한 줄은 조건의 날짜(= promise, 시작 지정일도 그 날 그대로), 기한 없는 줄은 None
    deadline_delta: int | None  # 기한 줄은 delta 와 같은 값(시작 지정일은 다음 근무일과 견줌), 기한 없는 줄은 None
    deadline_delta_text: str | None  # 「+n일 초과」 · 「여유 n일」 · 「당일」 · None
    plan_delta: int | None  # Plan 종료 대비 근무일 — 공정률 API milestones[].delta 와 같은 값
    plan_delta_text: str | None  # 「+n일 지연」 · 「n일 앞섬」 · 「0일」 · None


class GroupOut(BaseModel):
    code: str
    name: str
    total: int
    late: int
    tight: int


class CountsOut(BaseModel):
    """표의 상태 칩 — 모든 줄."""

    all: int
    late: int
    tight: int
    ok: int
    done: int


class SummaryOut(BaseModel):
    """맨 위 수와 한 문장 — basis 의 줄만 센다. focus_id = 한 문장·지연 분석 상자가 말하는 줄(없으면 None)."""

    basis: Literal["promise", "plan", "none"]  # none = 마일스톤 없음
    total: int
    remaining: int
    keeping: int
    late: int
    tight: int
    done: int
    done_late: int
    tone: Literal["late", "tight", "ok", "done", "none"]
    headline: str
    detail: str | None
    focus_id: str | None


class SpanOut(BaseModel):
    start: date
    finish: date


class MilestonesOut(BaseModel):
    schedule_id: int
    name: str
    version: int
    data_date: date
    data_date_assumed: bool
    span: SpanOut
    many: bool
    summary: SummaryOut
    counts: CountsOut
    groups: list[GroupOut]
    rows: list[RowOut]
    deadline_label: str  # 분야의 완료 기한 낱말(일정 보기 display.deadline_label, 없으면 「완료 기한」)
