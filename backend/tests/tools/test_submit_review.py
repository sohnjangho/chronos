"""out.submit_change 가 초안 검토 수정(뺀 작업·못 박은 날짜)을 넣어 승인 건을 만든다."""

from dataclasses import replace

import pytest

from app.store import chats
from app.store.drafts import set_edits
from app.store.tables import Approval, ScheduleDraft
from app.tools.registry import call
from tests.approval_doubles import crane, make_draft

EDITS = {"removed": ["C"], "start_pins": {"B": "2027-03-15"}, "finish_pins": {}}


@pytest.fixture
def chat(session, ctx) -> int:
    chat = chats.create_chat(session, user_id=ctx.user.id)
    chats.add_message(session, chat.id, "user", {"kind": "text", "text": "저장해 줘"})
    session.commit()
    return chat.id


@pytest.fixture
def cx(ctx, chat):
    return replace(ctx, chat_session_id=chat)


async def test_submit_applies_review_edits(cx, session, chat):
    did = make_draft(session, conditions=(crane(1),), chat_session_id=chat)
    set_edits(session, session.get(ScheduleDraft, did), EDITS)
    r = await call("out.submit_change", {"draft_id": did, "title": "t"}, cx)
    assert r.ok, r.error
    row = session.get(Approval, r.output["approval_id"])
    assert "C" not in {a["id"] for a in row.snapshot_json["activities"]}
    assert any(c["id"] == "in.start_on.B" for c in row.conditions_json)
    assert row.summary_json["review_note"] == "검토에서 고침: 뺌 1 · 못 박음 1"


async def test_submit_without_edits_is_unchanged(cx, session, chat):
    did = make_draft(session, conditions=(crane(1),), chat_session_id=chat)
    draft = session.get(ScheduleDraft, did)
    r = await call("out.submit_change", {"draft_id": did, "title": "t"}, cx)
    assert r.ok, r.error
    row = session.get(Approval, r.output["approval_id"])
    assert row.snapshot_json == draft.schedule_json and row.conditions_json == draft.conditions_json
    assert "review_note" not in row.summary_json


async def test_submit_with_noop_edits_has_no_note(cx, session, chat):
    did = make_draft(session, conditions=(crane(1),), chat_session_id=chat)
    set_edits(session, session.get(ScheduleDraft, did), {"removed": [], "start_pins": {}, "finish_pins": {}})
    r = await call("out.submit_change", {"draft_id": did, "title": "t"}, cx)
    assert "review_note" not in session.get(Approval, r.output["approval_id"]).summary_json


async def test_submit_refuses_edits_that_cannot_apply(cx, session, chat):
    did = make_draft(session, conditions=(crane(1),), chat_session_id=chat)
    set_edits(session, session.get(ScheduleDraft, did), {"removed": ["없는작업"], "start_pins": {}, "finish_pins": {}})
    r = await call("out.submit_change", {"draft_id": did, "title": "t"}, cx)
    assert not r.ok and r.error
