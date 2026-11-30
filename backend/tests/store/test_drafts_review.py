"""초안의 검토 칸(schedule_drafts.review_json): 요청한 작업·검토 고침을 둔다. 옛 줄(NULL)도 읽는다."""

from app.harness.checks import CheckReport
from app.store import drafts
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
