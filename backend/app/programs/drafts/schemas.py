from datetime import date
from typing import Literal

from pydantic import BaseModel

from app.agent.review import Edits

DraftStatus = Literal["open", "waiting", "saved"]  # 검토 가능 · 승인 대기 · 저장됨(거절된 초안은 open)


class RowOut(BaseModel):
    id: str
    name: str
    wbs: str
    kind: str
    removed: bool
    removable: bool  # 작업(task)이고 빼도 작업이 하나 이상 남는다. 뺀 줄은 되돌릴 수 있으니 true
    required: bool  # 생성 때 꼭 넣으라고 한 작업(review_json.required)
    critical: bool  # 고친 뒤 계산의 크리티컬
    base_start: date  # 고치기 전 초안의 계산 날짜
    base_finish: date
    start: date | None  # 고친 뒤(뺀 작업은 None)
    finish: date | None
    shift: int  # 종료가 밀린 근무일(+) / 당겨진(−), 뺀 작업 0
    start_pin: date | None  # 지금 못 박힌 날(초안 것 + 고침)
    finish_pin: date | None
    start_late: int | None  # 못 박은 날보다 늦은 근무일(지킬 수 없음), 아니면 None
    finish_late: int | None
    start_note: str | None  # 쉬는 날 못 박기 · 파일의 종료 기한(FNLT) 작업 안내


class SummaryOut(BaseModel):
    base_finish: date
    finish: date
    finish_shift: int
    base_count: int  # 마일스톤을 포함한 모든 액티비티 수(결과 카드의 activity_count 와 같은 셈)
    count: int
    pinned: int
    unmet: int
    critical: int


class ReviewOut(BaseModel):
    draft_id: int
    status: DraftStatus
    schedule_id: int | None
    chat_session_id: int | None
    domain: str
    level: str
    title: str
    wbs: list[dict]
    rows: list[RowOut]
    summary: SummaryOut
    violations: list[str]
    notes: list[str]
    edits: Edits
    newer_draft_id: int | None  # 같은 대화에서 이 초안 뒤에 만든 가장 새 초안(에이전트가 맞춰 만든 것 등), 없으면 None
    chat_running: bool  # 이 초안의 대화에서 지금 턴이 돌고 있는가(대화 상세의 running 과 같은 출처). 대화가 없으면 false
