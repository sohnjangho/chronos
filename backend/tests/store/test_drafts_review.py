"""초안의 검토 칸(schedule_drafts.review_json): 요청한 작업·검토 고침을 둔다. 옛 줄(NULL)도 읽는다."""

import pytest

from app.harness.checks import CheckReport
from app.store import approvals, drafts
from tests.schedules import sample

REQUIRED = [{"item": "인허가", "activity_ids": ["B"]}]


NO_PROPOSALS = {"relations": [], "activities": [], "discarded": 0}  # 제안 칸의 기본값(가져온 초안에만 채워진다)


def _draft(session, **k) -> int:
    return drafts.create_draft(session, chat_session_id=None, domain="construction", level="L3", schedule=sample(),
                               conditions=[], report=CheckReport([], [], []), assumptions=[], **k)


def test_create_draft_keeps_required_and_empty_edits(session):
    row = drafts.get_draft(session, _draft(session, required=REQUIRED))
    assert row.review_json == {"required": REQUIRED, "edits": {}, "import": None}  # import: 파일에서 가져온 출처(생성 초안은 None)
    assert drafts.review_of(row) == {"required": REQUIRED, "edits": {}, "import": None, "proposals": NO_PROPOSALS}


def test_old_row_without_review_json_reads_empty(session):
    row = drafts.get_draft(session, _draft(session))
    row.review_json = None
    session.commit()
    assert drafts.review_of(row) == {"required": [], "edits": {}, "import": None, "proposals": NO_PROPOSALS}


def test_set_edits_saves_and_keeps_required(session):
    draft_id = _draft(session, required=REQUIRED)
    drafts.set_edits(session, drafts.get_draft(session, draft_id), {"removed": ["A"]})
    session.expire_all()
    assert drafts.review_of(drafts.get_draft(session, draft_id)) == {"required": REQUIRED, "edits": {"removed": ["A"]},
                                                                     "import": None, "proposals": NO_PROPOSALS}


def test_set_edits_on_old_row(session):
    draft_id = _draft(session)
    row = drafts.get_draft(session, draft_id)
    row.review_json = None
    session.commit()
    drafts.set_edits(session, row, {"removed": ["A"]})
    session.expire_all()
    assert drafts.get_draft(session, draft_id).review_json == {"required": [], "edits": {"removed": ["A"]}, "import": None,
                                                               "proposals": NO_PROPOSALS}


def test_set_edits_keeps_proposals_saved_meanwhile(session):
    """검토 고침을 쓰기 직전에 줄을 새로 읽는다 — 그 사이 다른 세션이 저장한 제안을 덮지 않는다."""
    from sqlalchemy.orm import Session

    draft_id = _draft(session)
    row = drafts.get_draft(session, draft_id)
    assert drafts.review_of(row)["proposals"] == NO_PROPOSALS  # 먼저 읽어 둔 줄
    saved = {"relations": [], "activities": [], "discarded": 3}
    with Session(session.get_bind()) as other:
        assert drafts.set_proposals(other, drafts.get_draft(other, draft_id), saved) is True
    drafts.set_edits(session, row, {"removed": ["A"]})
    session.expire_all()
    review = drafts.review_of(drafts.get_draft(session, draft_id))
    assert review["proposals"] == saved and review["edits"] == {"removed": ["A"]}


@pytest.mark.parametrize("status", [None, "pending", "approved", "rejected", "conflict", "auto"])
def test_waiting_check_matches_the_approvals_store(session, status):
    """set_proposals 가 쓰지 않는 「승인을 기다림」은 승인 표의 판단(approvals.pending_for_draft)과 같아야 한다."""
    draft_id = _draft(session)
    if status is not None:
        approvals.create(session, kind="first_save", title="t", reasons_json=[], schedule_id=None, draft_id=draft_id,
                         base_version=0, summary_json={}, diff_json=[], snapshot_json={}, conditions_json=[],
                         changes_json=[], status=status, request="", chat_session_id=None, requested_by="에이전트",
                         requested_kind="agent")
        session.commit()
    waiting = approvals.pending_for_draft(session, draft_id)
    assert waiting == (status == "pending")
    assert drafts.set_proposals(session, drafts.get_draft(session, draft_id), NO_PROPOSALS) is (not waiting)
