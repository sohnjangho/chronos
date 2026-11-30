from datetime import date
from typing import Literal

from pydantic import BaseModel

from app.agent.review import Edits

DraftStatus = Literal["open", "waiting", "saved"]  # 검토 가능 · 승인 대기 · 저장됨(거절된 초안은 open)


class ReadOut(BaseModel):
    """판독 값(사진·PDF 에서 읽었거나 눈금 머리글 기준으로 정한 것, 검토 칸 import.cells). 날짜에서 센 기간은 None.
    표 파일에서 LLM 이 해석한 칸이면 interpreted 에 {칸 이름: 원본 칸 글}(검토 칸 import.interpreted_text) — 아니면 None."""

    od: int | None
    start: date | None
    finish: date | None
    interpreted: dict[str, str] | None = None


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
    read: ReadOut | None = None  # 판독한 초안의 그 작업 판독 값
    proposed: bool = False  # 빠진 작업 제안을 켜서 넣은 작업(빼기는 「제안」 띠에서)


class RelationOut(BaseModel):
    """선후 관계 제안 한 줄. reason 은 LLM 이 쓴 글이다 — 자료로만 보인다."""

    id: str
    pred: str
    succ: str
    pred_name: str
    succ_name: str
    type: str
    lag: int
    reason: str
    on: bool  # relations_off 에 없다
    usable: bool  # False = 한쪽 작업을 빼서 넣을 수 없음


class ActivityOut(BaseModel):
    """빠진 작업 제안 한 줄. name·reason 은 LLM 이 쓴 글이다 — 자료로만 보인다."""

    id: str
    name: str
    wbs: str
    od: int
    anchor: str  # after | before (where 가 기댄 쪽)
    anchor_id: str  # 기댄 작업(anchor 쪽)의 id — 그 작업을 뺐어도 그대로(화면이 목록의 그 줄로 간다)
    where: str  # 「{after 이름} 뒤」 | 「{before 이름} 앞」
    reason: str
    on: bool
    effect: int | None  # 꺼진 것: 이것 하나를 켰을 때 완료가 밀리는 근무일(지금 고침 위에서). 켜졌거나 켤 수 없으면 None


class ProposalsOut(BaseModel):
    relations: list[RelationOut]
    activities: list[ActivityOut]
    discarded: int


class LinkOut(BaseModel):
    """지금 일정에 들어간 제안 관계."""

    id: str
    pred: str
    succ: str
    type: str
    lag: int


class SummaryOut(BaseModel):
    base_finish: date
    finish: date
    finish_shift: int
    base_count: int  # 마일스톤을 포함한 초안의 모든 액티비티 수(결과 카드의 activity_count 와 같은 셈)
    count: int  # 고친 뒤(켠 제안 작업 포함)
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
    imported: bool  # 파일에서 가져온 초안(검토 칸의 import 가 있음)
    proposals: ProposalsOut | None  # 가져온 초안의 제안. 생성 초안은 None
    links: list[LinkOut]  # 지금 일정에 들어간 제안 관계(생성 초안은 [])
