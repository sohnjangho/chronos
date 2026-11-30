"""일정 초안(schedule_drafts): 생성 루프의 결과를 승인(첫 저장) 전까지 둔다.

일정은 `to_json` 으로 넣는다. 자원 맞춤이 넣는 `pinned_start` 는 들어가지 않는다(맞춤 전 일정을 넣는다).
검토 칸(review_json)은 {required: [{item, activity_ids}], edits: {...}, import: 가져온 출처 | None, proposals: 제안} — 원래
초안 칸은 검토로 바뀌지 않는다. import 는 파일에서 가져온 초안에만 있다(ImportedRows.meta(): 누가 읽었나·시작을 고정한
작업·판독한 값·고정하지 않은 원본 시작일). proposals 는 가져온 뒤 만든 제안(agent.review.Proposals 의 모양 — 선후 관계·빠진
작업·버린 수)이고, 받아들이기 전에는 일정에 들어가지 않는다.
"""

from collections.abc import Sequence

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.model import Schedule
from app.harness.checks import CheckReport, Violation
from app.harness.conditions import Condition
from app.store.schedules import NotFound, to_json
from app.store.tables import Approval, ScheduleDraft


def violation_json(v: Violation) -> dict:
    return {
        "condition_id": v.condition_id,
        "message": v.message,
        "activity_ids": list(v.activity_ids),
        "amount": v.amount,
    }


def report_json(report: CheckReport) -> dict:
    """CheckReport → JSON 모양(칸 이름 그대로, 위반·알림은 violation_json)."""
    return {
        "passed": list(report.passed),
        "violations": [violation_json(v) for v in report.violations],
        "notices": [violation_json(v) for v in report.notices],
        "uncheckable": list(report.uncheckable),
        "skipped": list(report.skipped),
        "invalid": [dict(i) for i in report.invalid],
    }


def create_draft(
    session: Session,
    *,
    chat_session_id: int | None,
    domain: str,
    level: str,
    schedule: Schedule,
    conditions: Sequence[Condition],
    report: CheckReport,
    assumptions: Sequence[dict],
    required: Sequence[dict] = (),
    imported: dict | None = None,
) -> int:
    """초안 한 줄을 넣고 commit 한 뒤 id 를 준다. imported 는 파일에서 가져온 초안의 출처(검토 칸의 import)."""
    row = ScheduleDraft(
        chat_session_id=chat_session_id,
        domain=domain,
        level=level,
        schedule_json=to_json(schedule),
        conditions_json=[c.to_dict() for c in conditions],
        report_json=report_json(report),
        assumptions_json=[dict(a) for a in assumptions],
        review_json={"required": [dict(r) for r in required], "edits": {}, "import": imported},
    )
    session.add(row)
    session.commit()
    return row.id


def get_draft(session: Session, draft_id: int) -> ScheduleDraft:
    """없으면 NotFound."""
    row = session.get(ScheduleDraft, draft_id)
    if row is None:
        raise NotFound(draft_id)
    return row


def newer_draft_id(session: Session, row: ScheduleDraft) -> int | None:
    """같은 대화에서 이 초안 뒤에 만든 초안 가운데 가장 새것의 id. 없거나 초안에 대화가 없으면 None."""
    if row.chat_session_id is None:
        return None
    newer = select(func.max(ScheduleDraft.id)).where(ScheduleDraft.chat_session_id == row.chat_session_id,
                                                     ScheduleDraft.id > row.id)
    return session.scalar(newer)


def review_of(row: ScheduleDraft) -> dict:
    """검토 칸. 칸이 생기기 전 줄(NULL)이나 빠진 칸은 빈 값으로 읽는다."""
    return {"required": [], "edits": {}, "import": None,
            "proposals": {"relations": [], "activities": [], "discarded": 0}, **(row.review_json or {})}


def set_edits(session: Session, row: ScheduleDraft, edits: dict) -> None:
    """검토 고침(edits)을 바꾸고 commit 한다. 요청한 작업(required)·출처·제안은 그대로 — 쓰기 직전에 줄을 새로 읽어 그때의
    검토 칸에 고침만 얹는다(그 사이 저장된 제안을 덮지 않게, set_proposals 와 같은 방식)."""
    session.refresh(row)
    row.review_json = {**review_of(row), "edits": edits}
    session.commit()


def set_proposals(session: Session, row: ScheduleDraft, proposals: dict) -> bool:
    """제안(proposals)을 바꾸고 commit 한다. 일정·조건·검토 고침은 그대로 — 쓰기 직전에 줄을 새로 읽어 그때의 검토 칸에
    제안만 얹는다(제안을 만드는 동안 저장된 검토 고침을 덮지 않게). 초안이 더는 열려 있지 않으면(일정으로 저장됐거나
    승인을 기다림) 쓰지 않고 False."""
    session.refresh(row)
    pending = select(Approval.id).where(Approval.draft_id == row.id, Approval.status == "pending")
    if row.used_at is not None or session.scalar(pending) is not None:
        return False
    row.review_json = {**review_of(row), "proposals": proposals}
    session.commit()
    return True
