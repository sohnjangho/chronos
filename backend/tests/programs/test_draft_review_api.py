"""초안 검토 API(/api/drafts/{id}/review): 빼기·못 박기를 초안에 두고 날짜를 코드로 다시 계산한다."""

from dataclasses import replace
from datetime import UTC, date, datetime

import pytest
from sqlalchemy import select

from app.agent import turns
from app.agent.generation import PIN_SOURCE, UNBOUND_PIN
from app.core.model import Activity, Constraint, Relation, WbsNode
from app.harness.checks import CheckReport
from app.harness.conditions import DATE_RANGE_MESSAGE, Condition
from app.programs.drafts.service import _named
from app.security.passwords import hash_password
from app.security.tokens import issue_token
from app.store import approvals, chats, drafts
from app.store.activity import feature_name
from app.store.messages import FIELD_READ_ONLY_MESSAGE
from app.store.tables import User
from tests import schedules
from tests.approval_doubles import assembled, finish_by
from tests.helpers import auth
from tests.schedules import make, task

REQUIRED = [{"item": "인허가", "activity_ids": ["B"]}]


def ms(i: str, kind: str, wbs: str) -> Activity:
    return Activity(id=i, name=f"마일스톤 {i}", kind=kind, wbs=wbs, od=0)


def net(b_constraint: Constraint | None = None):
    """START → A(3) → X(2) → B(2) → FINISH. 2027-03-01(월) 시작, 주 5일. B 는 WBS 2 인데 목록에서 X 보다 앞."""
    acts = [ms("START", "start_ms", "1"), task("A", 3), task("B", 2, wbs="2", constraint=b_constraint),
            task("X", 2), ms("FINISH", "finish_ms", "2")]
    rels = [Relation("START", "A"), Relation("A", "X"), Relation("X", "B"), Relation("B", "FINISH")]
    return replace(make(acts, rels), wbs=(WbsNode("1", "골조", None), WbsNode("2", "마감", None)))


def start_on(aid: str, day: str) -> dict:
    return {"id": f"in.start_on.{aid}", "layer": "input", "kind": "start_on",
            "params": {"activity_id": aid, "date": day}, "text": f"{aid} {day} 시작", "source": "생성 질문"}


def make_draft(session, owner_id: int | None = 1, conditions: tuple[dict, ...] = (), schedule=None,
               required: list[dict] = REQUIRED, assumptions: tuple[dict, ...] = ()) -> int:
    chat_id = None if owner_id is None else chats.create_chat(session, user_id=owner_id, schedule_id=None).id
    return drafts.create_draft(
        session, chat_session_id=chat_id, domain="rnd", level="L3", schedule=schedule or net(),
        conditions=[Condition.from_dict(d) for d in assembled(*conditions)],
        report=CheckReport([], [], []), assumptions=list(assumptions), required=required,
    )


def url(draft_id: int) -> str:
    return f"/api/drafts/{draft_id}/review"


def rows(body: dict) -> dict[str, dict]:
    return {r["id"]: r for r in body["rows"]}


@pytest.fixture
def field(session) -> dict[str, str]:
    row = User(login_id="site1", name="현장", role="field", password_hash=hash_password("field-pass"))
    session.add(row)
    session.commit()
    return auth(issue_token(row.id))


def _user_id(session, login_id: str) -> int:
    return session.scalars(select(User.id).where(User.login_id == login_id)).one()


def test_old_draft_without_review_json_opens(client, session, admin):
    d = make_draft(session)
    row = drafts.get_draft(session, d)
    row.review_json = None
    session.commit()
    res = client.get(url(d), headers=admin)
    assert res.status_code == 200
    body = res.json()
    assert body["edits"] == {"removed": [], "start_pins": {}, "finish_pins": {}}
    assert len(body["rows"]) == len(net().activities)
    assert [r["id"] for r in body["rows"]] == ["START", "A", "X", "B", "FINISH"]  # WBS 순, 그 안은 초안 순서
    assert body["status"] == "open" and body["schedule_id"] is None
    assert (body["domain"], body["level"]) == ("rnd", "L3")
    assert body["wbs"] == [{"code": "1", "name": "골조", "parent": None}, {"code": "2", "name": "마감", "parent": None}]
    assert not any(r["required"] for r in body["rows"])  # 옛 줄은 요청한 작업이 없다


def test_first_view_shows_draft_dates(client, session, admin):
    body = client.get(url(make_draft(session)), headers=admin).json()
    b = rows(body)["B"]
    assert (b["base_start"], b["base_finish"], b["start"], b["finish"]) == ("2027-03-08", "2027-03-09") * 2
    assert b["shift"] == 0 and b["critical"] and b["required"] and not b["removed"]
    assert (b["start_pin"], b["finish_pin"], b["start_late"], b["finish_late"], b["start_note"]) == (None,) * 5
    assert [r["removable"] for r in body["rows"]] == [False, True, True, True, False]
    s = body["summary"]
    assert (s["base_finish"], s["finish"], s["finish_shift"]) == ("2027-03-09", "2027-03-09", 0)
    assert (s["base_count"], s["count"], s["pinned"], s["unmet"], s["critical"]) == (5, 5, 0, 0, 5)
    tasks = sum(a.kind == "task" for a in net().activities)
    assert s["base_count"] == tasks + 2  # 결과 카드(activity_count)처럼 마일스톤 2개도 센다
    assert body["violations"] == [] and body["notes"] == []


def test_put_remove_and_pin_recomputes(client, session, admin):
    d = make_draft(session)
    body = client.put(url(d), json={"removed": ["X"], "start_pins": {"B": "2027-03-15"}}, headers=admin).json()
    row = rows(body)
    assert row["X"]["removed"] and row["X"]["start"] is None and row["X"]["finish"] is None and row["X"]["shift"] == 0
    assert row["X"]["removable"]  # 뺀 작업은 되돌릴 수 있다
    assert row["B"]["start_pin"] == "2027-03-15" and row["B"]["start"] == "2027-03-15"
    assert row["B"]["finish"] == "2027-03-16" and row["B"]["shift"] == 5
    assert body["summary"]["count"] == body["summary"]["base_count"] - 1 and body["summary"]["pinned"] == 1
    assert body["summary"]["finish_shift"] == 5
    assert "「작업 X」을 빼고 앞·뒤 작업을 바로 이었습니다." in body["notes"]
    assert client.get(url(d), headers=admin).json()["edits"]["removed"] == ["X"]  # 저장됨


def test_last_task_is_not_removable(client, session, admin):
    body = client.put(url(make_draft(session)), json={"removed": ["A", "X"]}, headers=admin).json()
    assert rows(body)["B"]["removable"] is False
    assert rows(body)["A"]["removable"] is True


def test_unmet_pin_reports_late_days(client, session, admin):
    body = client.put(url(make_draft(session)), json={"finish_pins": {"B": "2027-03-05"}}, headers=admin).json()
    b = rows(body)["B"]
    assert b["finish_pin"] == "2027-03-05" and b["finish_late"] == 2 and b["start_late"] is None
    assert body["summary"]["unmet"] == 1 and body["summary"]["pinned"] == 1
    assert "「작업 B」(B) 종료가 기한보다 2일 늦습니다." in body["violations"]  # 위반 글에 작업 이름


def test_unmet_start_pin_reports_late_days(client, session, admin):
    body = client.put(url(make_draft(session)), json={"start_pins": {"X": "2027-03-01"}}, headers=admin).json()
    assert rows(body)["X"]["start_late"] == 3 and body["summary"]["unmet"] == 1
    assert "「작업 X」(X) 시작이 못 박은 날보다 3일 늦습니다." in body["violations"]



def test_violation_names_only_the_matching_id(client, session, admin):
    """A10 과 A100 이 섞여도 각 위반 글은 자기 작업 이름만 받는다."""
    s = make([task("A10", 3), task("A100", 2)], [Relation("A10", "A100")])
    d = make_draft(session, schedule=s, required=[])
    body = client.put(url(d), json={"finish_pins": {"A10": "2027-03-02", "A100": "2027-03-03"}}, headers=admin).json()
    assert sorted(body["violations"]) == ["「작업 A100」(A100) 종료가 기한보다 2일 늦습니다.",
                                          "「작업 A10」(A10) 종료가 기한보다 1일 늦습니다."]



def test_named_replaces_only_the_leading_id():
    """점검 글은 「{id} 종료가 …」·「{id} 시작이 …」 꼴이다 — 글 맨 앞 낱말이 그 id 일 때만 바꾸고 그 밖은 그대로 둔다."""
    names = {"A10": "기초 철근 배근", "A100": "지붕", "10": "기초"}
    assert _named("A10 종료가 기한보다 2일 늦습니다.", ("A10",), names) == "「기초 철근 배근」(A10) 종료가 기한보다 2일 늦습니다."
    assert _named("A100 다음 A10 이 늦습니다.", ("A10",), names) == "A100 다음 A10 이 늦습니다."  # 맨 앞이 아니면 그대로
    assert _named("A100 종료가 늦습니다.", ("A10", "A100"), names) == "「지붕」(A100) 종료가 늦습니다."
    assert _named("A10의 종료가 늦습니다.", ("A10",), names) == "A10의 종료가 늦습니다."  # 맨 앞 낱말이 id 가 아니다
    assert _named("ZZ 가 늦습니다.", ("ZZ",), names) == "ZZ 가 늦습니다."  # 이름을 못 찾으면 그대로


def test_named_keeps_the_numbers_of_a_numeric_id():
    """id 가 숫자(가져온 파일의 10)여도 글 속의 같은 숫자(늦은 일수)는 건드리지 않는다."""
    names = {"10": "기초"}
    assert _named("10 종료가 기한보다 10일 늦습니다.", ("10",), names) == "「기초」(10) 종료가 기한보다 10일 늦습니다."
    assert _named("10 시작이 못 박은 날보다 10일 늦습니다.", ("10",), names) == "「기초」(10) 시작이 못 박은 날보다 10일 늦습니다."


def test_violation_of_a_numeric_id_keeps_its_day_count(client, session, admin):
    """가져온 파일처럼 id 가 숫자(10)인 작업이 10일 늦어도 일수는 그대로다."""
    s = make([task("10", 15)], [])
    d = make_draft(session, schedule=s, required=[])
    body = client.put(url(d), json={"finish_pins": {"10": "2027-03-05"}}, headers=admin).json()
    assert body["violations"] == ["「작업 10」(10) 종료가 기한보다 10일 늦습니다."]


def test_violation_without_an_id_stays(client, session, admin):
    body = client.get(url(make_draft(session, conditions=(finish_by("2027-03-05"),))), headers=admin).json()
    assert body["violations"] == ["준공이 기한보다 2일 늦습니다."]

def test_reset_with_empty_edits(client, session, admin):
    d = make_draft(session)
    first = client.get(url(d), headers=admin).json()
    client.put(url(d), json={"removed": ["X"], "finish_pins": {"B": "2027-03-05"}}, headers=admin)
    body = client.put(url(d), json={}, headers=admin).json()
    assert body["rows"] == first["rows"] and body["summary"] == first["summary"]
    assert body["edits"] == {"removed": [], "start_pins": {}, "finish_pins": {}}


def test_other_users_draft_is_404(client, session, user, admin):
    mine = make_draft(session, owner_id=_user_id(session, "user1"))
    others = make_draft(session, owner_id=_user_id(session, "admin"))
    no_chat = make_draft(session, owner_id=None)
    assert client.get(url(mine), headers=user).status_code == 200
    for d in (others, no_chat, 999):
        for res in (client.get(url(d), headers=user), client.put(url(d), json={}, headers=user)):
            assert res.status_code == 404
            assert res.json()["message"] == "초안을 찾을 수 없습니다."
    assert client.get(url(others), headers=admin).status_code == 200  # 관리자는 남의 초안도 본다
    assert client.get(url(no_chat), headers=admin).status_code == 200


def test_field_role_403(client, session, field):
    d = make_draft(session)
    for res in (client.get(url(d), headers=field), client.put(url(d), json={}, headers=field)):
        assert res.status_code == 403
        assert res.json()["code"] == "field_read_only" and res.json()["message"] == FIELD_READ_ONLY_MESSAGE


def test_needs_login(client, session):
    assert client.get(url(make_draft(session))).status_code == 401


def _approval(session, d: int, status: str) -> None:
    approvals.create(session, kind="first_save", title="R&D 일정", reasons_json=["first_save"], schedule_id=None,
                     draft_id=d, base_version=0, summary_json={}, diff_json=[], snapshot_json={}, conditions_json=[],
                     changes_json=[], status=status, request="R&D 일정", chat_session_id=None,
                     requested_by="에이전트", requested_kind="agent")
    session.commit()


def test_waiting_draft_put_409(client, session, admin):
    d = make_draft(session)
    _approval(session, d, "pending")
    res = client.put(url(d), json={"removed": ["X"]}, headers=admin)
    assert res.status_code == 409
    assert res.json()["code"] == "draft_closed" and res.json()["message"] == "이미 저장을 요청한 초안입니다."
    assert client.get(url(d), headers=admin).json()["status"] == "waiting"


def test_rejected_draft_is_open_again(client, session, admin):
    d = make_draft(session)
    _approval(session, d, "rejected")
    assert client.get(url(d), headers=admin).json()["status"] == "open"
    assert client.put(url(d), json={"removed": ["X"]}, headers=admin).status_code == 200


def test_unsaved_draft_is_titled_by_its_number_not_the_chat_title(client, session, admin):
    """저장 전 초안의 이름은 「초안 #id」 — 대화 제목(요청 글 전체)이 창 제목·머리에 들어가지 않는다."""
    d = make_draft(session)
    row = drafts.get_draft(session, d)
    chats.get_chat(session, row.chat_session_id).title = "5층 사무동 신축 일정 만들고 저장까지 해 줘. 착공은 2027년 3월"
    session.commit()
    assert client.get(url(d), headers=admin).json()["title"] == f"초안 #{d}"


def test_saved_status_has_schedule_id(client, session, admin):
    d = make_draft(session)
    sid = schedules.store(session, net())
    row = drafts.get_draft(session, d)
    row.used_at, row.schedule_id = datetime.now(UTC), sid
    session.commit()
    body = client.get(url(d), headers=admin).json()
    assert (body["status"], body["schedule_id"], body["title"]) == ("saved", sid, "시험 일정")
    assert client.put(url(d), json={}, headers=admin).status_code == 409


@pytest.mark.parametrize(("body", "message"), [
    ({"removed": ["ZZ"]}, "없는 작업입니다: ZZ"),
    ({"start_pins": {"B": "1800-01-01"}}, DATE_RANGE_MESSAGE),
])
def test_bad_edits_422(client, session, admin, body, message):
    d = make_draft(session)
    res = client.put(url(d), json=body, headers=admin)
    assert res.status_code == 422
    assert res.json()["code"] == "invalid_review" and res.json()["message"] == message
    assert client.get(url(d), headers=admin).json()["edits"]["removed"] == []  # 저장하지 않았다


def test_generation_pin_shows_and_can_be_released(client, session, admin):
    d = make_draft(session, conditions=(start_on("B", "2027-03-15"),))
    first = client.get(url(d), headers=admin).json()
    assert rows(first)["B"]["start_pin"] == "2027-03-15" and rows(first)["B"]["start"] == "2027-03-15"
    assert first["summary"]["pinned"] == 1 and first["edits"]["start_pins"] == {}
    body = client.put(url(d), json={"start_pins": {"B": None}}, headers=admin).json()
    assert rows(body)["B"]["start_pin"] is None and rows(body)["B"]["start"] == "2027-03-08"
    assert rows(body)["B"]["shift"] == -5 and body["summary"]["pinned"] == 0


def test_pin_on_a_day_off_notes_the_next_workday(client, session, admin):
    body = client.put(url(make_draft(session)), json={"start_pins": {"B": "2027-03-13"}}, headers=admin).json()
    b = rows(body)["B"]
    assert b["start"] == "2027-03-15" and b["start_late"] is None and b["start_note"] == "쉬는 날이라 3.15 시작"


def test_start_pin_on_fnlt_activity_notes_it_is_not_computed(client, session, admin):
    d = make_draft(session, schedule=net(Constraint("FNLT", date(2027, 3, 31))))
    b = rows(client.put(url(d), json={"start_pins": {"B": "2027-03-15"}}, headers=admin).json())["B"]
    assert b["start"] == "2027-03-08"
    assert b["start_note"] == "이 작업은 파일의 종료 기한이 있어 시작 못 박기가 계산에 들어가지 않습니다"


def _same_chat_draft(session, d: int) -> int:
    row = drafts.get_draft(session, d)
    return drafts.create_draft(
        session, chat_session_id=row.chat_session_id, domain=row.domain, level=row.level, schedule=net(),
        conditions=[], report=CheckReport([], [], []), assumptions=[],
    )


def test_newer_draft_of_the_same_chat_is_reported(client, session, admin):
    """그 대화에서 이 초안 뒤에 만든 초안 가운데 가장 새것(맞춰 달라고 한 결과). 다른 대화의 초안은 세지 않는다."""
    d = make_draft(session)
    assert client.get(url(d), headers=admin).json()["newer_draft_id"] is None
    make_draft(session)  # 다른 대화의 더 새로운 초안
    assert client.get(url(d), headers=admin).json()["newer_draft_id"] is None
    _same_chat_draft(session, d)
    newest = _same_chat_draft(session, d)
    assert client.get(url(d), headers=admin).json()["newer_draft_id"] == newest
    assert client.get(url(newest), headers=admin).json()["newer_draft_id"] is None
    assert client.put(url(d), json={"removed": ["X"]}, headers=admin).json()["newer_draft_id"] == newest


def test_draft_without_a_chat_has_no_newer_draft(client, session, admin):
    d = make_draft(session, owner_id=None)
    make_draft(session, owner_id=None)
    assert client.get(url(d), headers=admin).json()["newer_draft_id"] is None


# ── 요청한 작업이 초안에 없음 · 묶지 못한 못 박을 날짜(I1) · 대화의 턴이 도는지(I3) ──────────────

MISSING_PERMIT = "요청한 작업 「인허가」이 초안에 없습니다."


def test_required_item_without_a_match_is_shown_as_a_violation(client, session, admin):
    """생성이 끝내 넣지 못한 요청 작업(짝이 비었거나 짝지은 id 가 초안에 없다)은 위반 띠에 보인다. 짝이 있는 항목은 아니다."""
    required = [{"item": "인허가", "activity_ids": []}, {"item": "골조", "activity_ids": ["A"]},
                {"item": "소방 검사", "activity_ids": ["ZZ"]}]
    body = client.get(url(make_draft(session, required=required)), headers=admin).json()
    assert body["violations"] == [MISSING_PERMIT, "요청한 작업 「소방 검사」이 초안에 없습니다."]
    assert body["summary"]["unmet"] == 0  # 못 박은 날짜가 아니다


def test_missing_required_line_comes_after_the_check_violations(client, session, admin):
    d = make_draft(session, required=[{"item": "인허가", "activity_ids": []}])
    body = client.put(url(d), json={"finish_pins": {"B": "2027-03-05"}}, headers=admin).json()
    assert body["violations"] == ["「작업 B」(B) 종료가 기한보다 2일 늦습니다.", MISSING_PERMIT]


def test_required_item_removed_in_this_review_is_not_a_violation(client, session, admin):
    """사용자가 이 검토에서 뺀 요청 작업은 사용자가 정한 것이다 — 「초안에 없습니다」 줄이 없다."""
    d = make_draft(session)  # 인허가 = B
    assert client.get(url(d), headers=admin).json()["violations"] == []
    assert client.put(url(d), json={"removed": ["B"]}, headers=admin).json()["violations"] == []


def test_unbound_pin_assumption_is_shown_as_a_note(client, session, admin):
    """생성이 작업에 묶지 못한 못 박을 날짜(가정 줄 「묶지 못함」)는 여기서 직접 못 박으라는 알림으로 보인다."""
    lines = ({"label": "못 박을 날짜 「심의 3월 15일 시작」", "value": UNBOUND_PIN, "source": PIN_SOURCE},
             {"label": "층수", "value": "5층", "source": "가정"},
             {"label": "못 박을 날짜 「골조 4월 5일까지」", "value": "같은 작업(B 작업 B)의 종료에 「…」도 묶여 뒤의 것만 못 박았습니다",
              "source": PIN_SOURCE})
    d = make_draft(session, assumptions=lines)
    note = "못 박을 날짜 「심의 3월 15일 시작」은 작업에 묶지 못했습니다 — 해당 작업에 직접 못 박아 주세요."
    assert client.get(url(d), headers=admin).json()["notes"] == [note]
    body = client.put(url(d), json={"removed": ["X"]}, headers=admin).json()
    assert body["notes"] == [note, "「작업 X」을 빼고 앞·뒤 작업을 바로 이었습니다."]
    assert body["violations"] == []


def test_chat_running_follows_the_turn_of_the_drafts_chat(client, session, admin):
    """그 초안의 대화에서 턴이 도는 동안만 chat_running 이 참이다(대화 상세의 running 과 같은 출처)."""
    d = make_draft(session)
    chat_id = drafts.get_draft(session, d).chat_session_id
    assert client.get(url(d), headers=admin).json()["chat_running"] is False
    held = turns.claim(chat_id)
    try:
        assert client.get(url(d), headers=admin).json()["chat_running"] is True
        assert client.get(f"/api/chat/sessions/{chat_id}", headers=admin).json()["running"] is True
        assert client.put(url(d), json={"removed": ["X"]}, headers=admin).json()["chat_running"] is True
    finally:
        turns.release(chat_id, held)
    assert client.get(url(d), headers=admin).json()["chat_running"] is False


def test_draft_without_a_chat_is_never_chat_running(client, session, admin):
    assert client.get(url(make_draft(session, owner_id=None)), headers=admin).json()["chat_running"] is False


def test_activity_log_names():
    assert feature_name("PUT", "/api/drafts/{draft_id}/review") == "초안 검토"
    assert feature_name("GET", "/api/drafts/{draft_id}/review") == "초안 검토 보기"
