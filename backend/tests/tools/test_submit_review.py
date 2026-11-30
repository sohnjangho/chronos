"""out.submit_change 가 초안 검토 수정(뺀 작업·못 박은 날짜)을 넣어 승인 건을 만든다."""

from dataclasses import replace

import pytest

from app.store import chats
from app.store.drafts import review_of, set_edits
from app.store.tables import Approval, ScheduleDraft
from app.tools.registry import call
from tests.approval_doubles import crane, imported_draft, make_draft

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
    assert "proposal_note" not in row.summary_json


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


# ── 가져온 초안의 제안: 검토 창을 열지 않고 저장 요청해도 켜진 선후 관계 제안이 들어간다 ─────────────────

def relations_of(snapshot: dict) -> set[tuple[str, str]]:
    return {(r["pred"], r["succ"]) for r in snapshot["relations"]}


async def test_submit_applies_relations_that_are_on_by_default(cx, session, chat):
    did = imported_draft(session, chat_session_id=chat)
    assert review_of(session.get(ScheduleDraft, did))["edits"] == {}  # 검토 창을 연 적이 없다
    r = await call("out.submit_change", {"draft_id": did, "title": "t"}, cx)
    assert r.ok, r.error
    row = session.get(Approval, r.output["approval_id"])
    assert ("A", "B") in relations_of(row.snapshot_json)
    assert next(a for a in row.snapshot_json["activities"] if a["id"] == "B").get("constraint") is None  # 고정이 풀렸다
    assert row.summary_json["proposal_note"] == "제안한 선후 관계 1개 포함" and "review_note" not in row.summary_json


async def test_submit_with_activity_on(cx, session, chat):
    did = imported_draft(session, chat_session_id=chat)
    set_edits(session, session.get(ScheduleDraft, did), {"activities_on": ["P1"]})
    r = await call("out.submit_change", {"draft_id": did, "title": "t"}, cx)
    assert r.ok, r.error
    row = session.get(Approval, r.output["approval_id"])
    assert "P1" in {a["id"] for a in row.snapshot_json["activities"]}
    assert {("B", "P1"), ("P1", "C")} <= relations_of(row.snapshot_json)
    assert row.summary_json["proposal_note"] == "제안한 선후 관계 1개 포함 · 빠진 작업 제안 1개 포함"


async def test_submit_with_every_relation_off_has_no_proposal_note(cx, session, chat):
    did = imported_draft(session, chat_session_id=chat)
    set_edits(session, session.get(ScheduleDraft, did), {"relations_off": ["r1"]})
    draft = session.get(ScheduleDraft, did)
    r = await call("out.submit_change", {"draft_id": did, "title": "t"}, cx)
    assert r.ok, r.error
    row = session.get(Approval, r.output["approval_id"])
    assert row.snapshot_json == draft.schedule_json
    assert "proposal_note" not in row.summary_json and "review_note" not in row.summary_json


async def test_submit_text_without_proposals_is_unchanged(cx, session, chat):
    did = imported_draft(session, chat_session_id=chat)
    set_edits(session, session.get(ScheduleDraft, did),
              {"relations_off": ["r1"], "removed": ["C"], "start_pins": {"B": "2027-03-15"}})
    r = await call("out.submit_change", {"draft_id": did, "title": "t"}, cx)
    assert r.ok, r.error
    row = session.get(Approval, r.output["approval_id"])
    assert row.summary_json["review_note"] == "검토에서 고침: 뺌 1 · 못 박음 1" and "proposal_note" not in row.summary_json


async def test_submit_with_malformed_stored_proposals_ignores_them(cx, session, chat):
    did = imported_draft(session, chat_session_id=chat)
    draft = session.get(ScheduleDraft, did)
    draft.review_json = {**review_of(draft), "proposals": {"relations": "깨짐"}, "edits": {"activities_on": ["P1"]}}
    session.commit()
    r = await call("out.submit_change", {"draft_id": did, "title": "t"}, cx)
    assert r.ok, r.error
    row = session.get(Approval, r.output["approval_id"])
    assert row.snapshot_json == draft.schedule_json and "proposal_note" not in row.summary_json


async def test_submit_skips_stale_proposal_ids_like_the_review(cx, session, chat):
    """저장된 고침에 지금 제안에 없는 id 가 남아 있어도(제안을 다시 만든 뒤 등) 검토 GET 처럼 빼고 저장 요청한다."""
    did = imported_draft(session, chat_session_id=chat)
    set_edits(session, session.get(ScheduleDraft, did), {"relations_off": ["r9"], "activities_on": ["P1", "P9"]})
    r = await call("out.submit_change", {"draft_id": did, "title": "t"}, cx)
    assert r.ok, r.error
    row = session.get(Approval, r.output["approval_id"])
    assert ("A", "B") in relations_of(row.snapshot_json)  # r1 은 켜진 그대로
    assert "P1" in {a["id"] for a in row.snapshot_json["activities"]} and "P9" not in str(row.snapshot_json)
    assert row.summary_json["proposal_note"] == "제안한 선후 관계 1개 포함 · 빠진 작업 제안 1개 포함"
