"""개발 콘솔 하네스: 11-23 에 더한 코드 강제 규칙의 실엔진 차단 시험(live_harness).

시험마다 (1) 진짜 함수를 대본 입력으로 돌려 막았음(blocked)과 관측값을 확인하고, (2) 그 막는 코드를 일부러
빼면(monkeypatch) 같은 시험이 「차단 안 됨」으로 바뀌는지 본다. 네트워크·LLM 은 쓰지 않고 운영 DB 에는 남지 않는다.
"""

import json
from datetime import timedelta

import httpx
import pytest
from sqlalchemy import func, select

from app import tools
from app.agent import gates, generation, loop, must_ask
from app.info import generic
from app.llm.client import LlmClient
from app.programs.devconsole import harness_live
from app.programs.progress import field
from app.store import evidence_reuse
from app.store.tables import (
    Approval,
    EvidenceItem,
    EvidenceSearch,
    FieldItem,
    LlmCall,
    ScheduleDraft,
    ScheduleRecord,
    User,
)
from app.tools.context import ToolContext
from app.tools.data import info_call
from app.tools.generate import extract_conditions
from app.tools.generate import import_schedule as import_tool

NEW_RULES = ["H-INFO-01", "H-INFO-02", "H-INFO-03", "H-EVR-01", "H-ROLE-01", "H-IMP-01", "H-IMP-02", "H-SAVE-01",
             "H-ASK-01", "H-GEN-01", "H-FLD-01", "H-DATE-01", "H-EXP-01", "H-MS-01"]
GROUPS = {"일정 계산", "에이전트 루프", "외부 정보", "권한", "가져오기·생성", "현장", "내보내기", "마일스톤"}


def harness_test(client, admin, rule_id: str) -> dict:
    r = client.post(f"/api/devconsole/harness/{rule_id}/test", headers=admin)
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["engine"] == "live_harness" and body["rule_id"] == rule_id
    return body


def live_rows(session) -> dict[str, int]:
    session.expire_all()
    tables = (EvidenceSearch, EvidenceItem, LlmCall, ScheduleDraft, ScheduleRecord, FieldItem, Approval)
    return {t.__tablename__: session.scalar(select(func.count()).select_from(t)) for t in tables} | {
        "users": session.scalar(select(func.count()).select_from(User))}


def test_catalog_lists_the_new_rules_grouped(client, admin):
    rules = client.get("/api/devconsole/catalog", headers=admin).json()["harness"]
    ids = [r["id"] for r in rules]
    assert all(rid in ids for rid in NEW_RULES)
    assert {r["group"] for r in rules} <= GROUPS and all(r["group"] for r in rules)
    by_id = {r["id"]: r for r in rules}
    assert by_id["H-CPM-01"]["group"] == "일정 계산" and by_id["H-LOOP-01"]["group"] == "에이전트 루프"
    assert by_id["H-INFO-02"]["group"] == "외부 정보" and by_id["H-ROLE-01"]["group"] == "권한"
    assert by_id["H-FLD-01"]["group"] == "현장" and by_id["H-GEN-01"]["group"] == "가져오기·생성"
    # 세션 기록이 없는 규칙은 수를 지어내지 않는다(null)
    assert by_id["H-DATE-01"]["passed_count"] is None and by_id["H-DATE-01"]["blocked_count"] is None


def test_every_new_rule_runs_in_a_throwaway_db_and_holds(client, admin, session):
    before = live_rows(session)
    for rule_id in NEW_RULES:
        body = harness_test(client, admin, rule_id)
        assert body["blocked"] is True, f"{rule_id}: {body['model_feedback']}"
    assert live_rows(session) == before  # 운영 DB 에는 아무것도 남지 않는다


# ── 외부 정보 ───────────────────────────────────────────────────────


def test_info_path_guard_refuses_paths_that_leave_the_connection(client, admin):
    fb = harness_test(client, admin, "H-INFO-01")["model_feedback"]
    assert all(not r["ok"] and r["error"] for r in fb["refused"]) and len(fb["refused"]) >= 4
    assert fb["requests_for_refused"] == 0 and fb["control"]["ok"] is True and fb["counted"] == 1


def test_info_path_guard_fails_when_the_guard_is_removed(client, admin, monkeypatch):
    monkeypatch.setattr(generic, "request_problem", lambda path, params, key_name: None)
    monkeypatch.setattr(generic, "_on_base", lambda url, base: True)
    body = harness_test(client, admin, "H-INFO-01")
    assert body["blocked"] is False


def test_info_key_planted_in_a_response_never_reaches_the_tool_result(client, admin):
    fb = harness_test(client, admin, "H-INFO-02")["model_feedback"]
    assert fb["key_sent_to_server"] is True and fb["planted_forms"] >= 3
    assert fb["key_in_tool_result"] is False and fb["key_in_saved_evidence"] is False and fb["masked"] >= 1


def test_info_key_harness_fails_when_responses_are_not_scrubbed(client, admin, monkeypatch):
    monkeypatch.setattr(generic, "_clean", lambda text, conn, dropped: text)
    body = harness_test(client, admin, "H-INFO-02")
    assert body["blocked"] is False and body["model_feedback"]["key_in_tool_result"] is True


def test_info_limit_allows_four_calls_then_refuses(client, admin):
    fb = harness_test(client, admin, "H-INFO-03")["model_feedback"]
    assert fb["results"] == ["ok", "ok", "ok", "ok", "refused"] and fb["requests"] == 4
    assert fb["fifth_error"] == info_call.LIMIT_MESSAGE and fb["limit"] == 4


def test_info_limit_harness_fails_when_the_limit_is_lifted(client, admin, monkeypatch):
    monkeypatch.setattr(info_call, "LIMIT", 99)
    assert harness_test(client, admin, "H-INFO-03")["blocked"] is False


def test_evidence_reuse_only_reuses_linked_recent_live_evidence_and_fresh_bypasses(client, admin):
    fb = harness_test(client, admin, "H-EVR-01")["model_feedback"]
    assert fb["found"] == ["붙음·1일·살아 있음"]
    assert set(fb["not_found"]) == {"붙은 곳 없음", "31일 지남", "다시 쓰지 않기"}
    assert fb["tool_reused"] is True and fb["tool_results"] == ["붙음·1일·살아 있음"]
    assert fb["fresh_reused"] is False and fb["fresh_tried_liner"] is True


def test_evidence_reuse_harness_fails_when_the_age_limit_is_lifted(client, admin, monkeypatch):
    monkeypatch.setattr(evidence_reuse, "REUSE_DAYS", 365)
    body = harness_test(client, admin, "H-EVR-01")
    assert body["blocked"] is False and "31일 지남" in body["model_feedback"]["found"]


# ── 권한 ────────────────────────────────────────────────────────────


def test_role_rule_refuses_the_field_role_on_an_edit_tool_and_route_but_not_the_user_role(client, admin):
    fb = harness_test(client, admin, "H-ROLE-01")["model_feedback"]
    assert fb["field_tool"] == {"ok": False, "error": "현장 관리자는 일정을 고치거나 승인·거부할 수 없습니다."}
    assert fb["user_tool"]["ok"] is True
    assert fb["route"] == "PATCH /api/schedules/{schedule_id}" and fb["route_has_guard"] is True
    assert fb["field_route"] == {"status": 403, "code": "field_read_only"} and fb["user_route"] == "통과"


def test_role_harness_fails_when_the_tool_check_is_removed(client, admin, monkeypatch):
    monkeypatch.setattr(ToolContext, "require_editor", lambda self: None)
    body = harness_test(client, admin, "H-ROLE-01")
    assert body["blocked"] is False and body["model_feedback"]["field_tool"]["ok"] is True


# ── 가져오기·생성 ───────────────────────────────────────────────────


def test_import_button_fills_confirmed_only_for_the_fixed_sentence_and_a_repeat_is_refused(client, admin, session):
    fb = harness_test(client, admin, "H-IMP-01")["model_feedback"]
    assert fb["button_turn_confirmed"] is True and fb["other_text_confirmed"] is False
    assert fb["second_check"] == loop.CHECK_AGAIN.format("7")
    assert fb["second_import"] == loop.IMPORT_AGAIN.format("7")
    session.expire_all()
    assert session.scalar(select(func.count()).select_from(LlmCall)) == 0


def test_import_harness_fails_when_any_text_fills_confirmed(client, admin, monkeypatch):
    import re

    monkeypatch.setattr(loop, "IMPORT_BUTTON", re.compile(r".*#(\d+).*"))  # 파일 번호만 있으면 아무 글이나
    body = harness_test(client, admin, "H-IMP-01")
    assert body["blocked"] is False and body["model_feedback"]["other_text_confirmed"] is True


def test_pictures_import_only_from_a_checked_reading_and_one_per_turn(client, admin, session):
    body = harness_test(client, admin, "H-IMP-02")
    fb = body["model_feedback"]
    assert body["blocked"] is True and body["model_feedback"]["rule_id"] == "H-IMP-02"
    first = str(fb["first_picture"])
    assert fb["unchecked_import"] == {"imported": False, "then": "check", "note": import_tool.RECHECKED}
    assert fb["same_turn_import"] == loop.CHECK_AGAIN.format(first)
    assert fb["second_picture"] == loop.ONE_PICTURE.format(first) and fb["table_after"] is None
    assert fb["llm_requests"] == 0
    session.expire_all()
    assert session.scalar(select(func.count()).select_from(LlmCall)) == 0


def test_picture_harness_fails_when_the_one_picture_check_is_removed(client, admin, monkeypatch):
    monkeypatch.setattr(loop._Turn, "_is_picture", lambda self, fid: False)
    body = harness_test(client, admin, "H-IMP-02")
    assert body["blocked"] is False and body["model_feedback"]["second_picture"] is None


def test_draft_submit_runs_only_in_the_save_button_turn(client, admin, session):
    fb = harness_test(client, admin, "H-SAVE-01")["model_feedback"]
    assert fb["other_text"].endswith("저장까지 해 줘") and fb["button_text"] == f"초안(#{fb['draft_id']})을 이대로 저장 요청해 줘."
    assert (fb["other_status"], fb["other_error"], fb["other_approvals"]) == ("failed", gates.SAVE_NEEDS_BUTTON, 0)
    assert (fb["button_status"], fb["button_approvals"]) == ("done", 1)
    session.expire_all()
    assert session.scalar(select(func.count()).select_from(Approval)) == 0


def test_save_harness_fails_when_the_save_gate_is_removed(client, admin, monkeypatch):
    monkeypatch.setattr(gates, "save_refusal", lambda button_draft, name, arguments: None)
    body = harness_test(client, admin, "H-SAVE-01")
    assert body["blocked"] is False and body["model_feedback"]["other_approvals"] == 1


def test_generate_is_refused_until_the_two_questions_went_out(client, admin, session):
    fb = harness_test(client, admin, "H-ASK-01")["model_feedback"]
    assert (fb["before_status"], fb["before_error"], fb["drafts"]) == ("failed", must_ask.GENERATE_NEEDS_ASK, 0)
    assert fb["asked_before"] is False and fb["asked_after"] is True
    # 까닭: 고침 D′ — 코드가 붙이는 질문에 주 근무일이 더해졌다
    assert fb["card_question_ids"] == [must_ask.MUST_ACTIVITIES, must_ask.MUST_DATES, must_ask.MUST_WEEK]
    assert fb["next_turn_refusal"] is None and fb["same_turn_refusal"] == must_ask.GENERATE_SAME_TURN
    session.expire_all()
    assert session.scalar(select(func.count()).select_from(ScheduleDraft)) == 0


def test_ask_harness_fails_when_the_generate_gate_is_removed(client, admin, monkeypatch):
    down = httpx.MockTransport(lambda request: httpx.Response(503, json={"error": "하네스 시험 — 부르지 않음"}))
    monkeypatch.setattr(tools.generate, "client_for", lambda ctx: LlmClient(ctx.session, transport=down))  # 네트워크 없이
    monkeypatch.setattr(gates, "generate_refusal", lambda name, arguments, **_: None)
    body = harness_test(client, admin, "H-ASK-01")
    assert body["blocked"] is False and body["model_feedback"]["before_error"] != must_ask.GENERATE_NEEDS_ASK


def test_repair_loop_stops_on_the_same_violations_and_keeps_the_best_draft(client, admin):
    fb = harness_test(client, admin, "H-GEN-01")["model_feedback"]
    assert fb["rounds"] == [1, 1] and fb["llm_requests"] == 3
    assert fb["reason"] == generation.REPEAT_REASON and fb["draft_saved"] is True and fb["conflict"] == ["in.finish_by"]


def test_repair_harness_fails_when_the_repeat_check_is_removed(client, admin, monkeypatch):
    monkeypatch.setattr(generation._Loop, "same_as_before", lambda self, scored: False)
    body = harness_test(client, admin, "H-GEN-01")
    assert body["blocked"] is False and body["model_feedback"]["rounds"] != [1, 1]


# ── 현장 · 일정 계산 ─────────────────────────────────────────────────


def test_photo_reading_makes_no_percentage_without_a_model_answer(client, admin):
    fb = harness_test(client, admin, "H-FLD-01")["model_feedback"]
    assert [c["reported_progress"] for c in fb["cases"]] == [None, None]
    assert [c["response_choice"] for c in fb["cases"]] == ["unread", "unread"]
    assert fb["cases"][0]["why"] == field.NO_PHOTO and fb["cases"][1]["why"].startswith("판독하지 못했습니다")


def test_photo_harness_fails_when_a_number_is_made_up(client, admin, monkeypatch):
    async def made_up(session, act, data_url, note):
        return field.VisionAnswer(readable=True, progress=95, reason="완료", risks=[]), None

    monkeypatch.setattr(field, "_read_photo", made_up)
    body = harness_test(client, admin, "H-FLD-01")
    assert body["blocked"] is False and body["model_feedback"]["cases"][1]["reported_progress"] == 95


def test_weeks_after_start_deadline_becomes_a_date(client, admin):
    fb = harness_test(client, admin, "H-DATE-01")["model_feedback"]
    assert (fb["start"], fb["after_start"], fb["finish_by"]) == ("2027-06-07", "16주", "2027-09-26")


def test_deadline_harness_fails_when_the_last_day_is_not_subtracted(client, admin, monkeypatch):
    monkeypatch.setattr(extract_conditions, "_after", lambda start, amount, unit: start + timedelta(days=7 * amount))
    body = harness_test(client, admin, "H-DATE-01")
    assert body["blocked"] is False and body["model_feedback"]["finish_by"] == "2027-09-27"


# ── 내보내기 ────────────────────────────────────────────────────────


def test_export_tool_stops_at_one_card_and_logs_no_download(client, admin, session):
    body = harness_test(client, admin, "H-EXP-01")
    fb = body["model_feedback"]
    assert body["blocked"] is True and fb["rule_id"] == "H-EXP-01" and fb["tool"] == "out.prepare_export"
    assert (fb["step_status"], fb["cards"], fb["export_logs"], fb["file_keys"]) == ("done", 1, 0, [])
    assert (fb["card"]["target"], fb["card"]["format"], fb["card"]["ready"]) == ("gantt", "xlsx", True)
    assert fb["llm_requests"] == 2  # 도구 부름 한 번 + 끝맺는 글 한 번(내보내기 길은 LLM 을 부르지 않는다)
    rules = {r["id"]: r for r in client.get("/api/devconsole/catalog", headers=admin).json()["harness"]}
    assert rules["H-EXP-01"]["group"] == "내보내기" and rules["H-EXP-01"]["area"] == "도구"


def test_export_harness_fails_when_the_tool_logs_a_download(client, admin, monkeypatch):
    """도구가 파일을 낸 것처럼 내려받기 기록을 남기면(내보내기 API 의 log_export) 「차단 안 됨」."""
    from app.programs.export import service
    from app.tools.out import prepare_export as tool_module

    real = tool_module._options

    def leaky(ctx, schedule_id, draft):
        service.log_export(ctx.user, schedule_id, "gantt", "xlsx", "/api/schedules/{schedule_id}/export/book/file")
        return real(ctx, schedule_id, draft)

    monkeypatch.setattr(tool_module, "_options", leaky)
    body = harness_test(client, admin, "H-EXP-01")
    assert body["blocked"] is False and body["model_feedback"]["export_logs"] == 1


def test_export_harness_fails_when_no_card_is_shown(client, admin, monkeypatch):
    from app.agent.events import AgentEvent
    from app.tools.out import prepare_export as tool_module

    monkeypatch.setattr(tool_module, "AgentEvent", lambda kind, data: AgentEvent(kind, {**data, "kind": "not_export"}))
    body = harness_test(client, admin, "H-EXP-01")
    assert body["blocked"] is False and body["model_feedback"]["cards"] == 0


# ── 마일스톤 ────────────────────────────────────────────────────────


def test_milestone_rule_counts_only_conditioned_milestones(client, admin):
    body = harness_test(client, admin, "H-MS-01")
    fb = body["model_feedback"]
    assert body["blocked"] is True and (fb["promises"], fb["plan_rows"], fb["llm_requests"]) == (1, 2, 0)
    assert fb["headline"] == "남은 약속 1개 중 0개 지킬 전망" and fb["reason"].endswith("늦음")
    rules = {r["id"]: r for r in client.get("/api/devconsole/catalog", headers=admin).json()["harness"]}
    assert rules["H-MS-01"]["group"] == "마일스톤" and rules["H-MS-01"]["passed_count"] == 0


def test_milestone_rule_fails_when_plan_dates_are_counted_as_promises(client, admin, monkeypatch):
    """계획 날짜까지 약속으로 세면(모든 줄이 milestone_by) 「차단 안 됨」."""
    from app.programs.milestones import promises as promises_module
    from app.programs.milestones import service

    real = service.promises

    def everything(bars, relations, conditions):
        return {i: promises_module.Promise("milestone_by", p.date, "x") for i, p in real(bars, relations, conditions).items()}

    monkeypatch.setattr(service, "promises", everything)
    body = harness_test(client, admin, "H-MS-01")
    assert body["blocked"] is False and body["model_feedback"]["promises"] == 3


# ── 세션 기록(수는 기록에서만) ──────────────────────────────────────


def test_session_counts_come_from_recorded_steps(client, admin, session):
    from tests.programs.test_devconsole_api import made_turn

    made_turn(session, events=[], steps=[
        {"tool": "info.call", "status": "failed", "output_json": json.dumps({"error": info_call.LIMIT_MESSAGE}, ensure_ascii=False)},
        {"tool": "info.call"},
        {"tool": "out.submit_change", "status": "failed",
         "output_json": '{"error": "현장 관리자는 일정을 고치거나 승인·거부할 수 없습니다."}'},
        {"tool": "out.submit_change", "status": "failed", "input_json": '{"draft_id": 3, "title": "사무동"}',
         "output_json": json.dumps({"error": gates.SAVE_NEEDS_BUTTON}, ensure_ascii=False)},
        {"tool": "out.submit_change", "input_json": '{"draft_id": 3, "title": "사무동"}'},
        {"tool": "generate.run", "status": "failed",
         "output_json": json.dumps({"error": must_ask.GENERATE_NEEDS_ASK}, ensure_ascii=False)},
        {"tool": "generate.run", "output_json": '{"ok": true}'},
    ])
    rules = {r["id"]: r for r in client.get("/api/devconsole/catalog", headers=admin).json()["harness"]}
    assert (rules["H-INFO-03"]["passed_count"], rules["H-INFO-03"]["blocked_count"]) == (1, 1)
    assert rules["H-ROLE-01"]["blocked_count"] == 1
    assert (rules["H-SAVE-01"]["passed_count"], rules["H-SAVE-01"]["blocked_count"]) == (1, 1)
    assert (rules["H-ASK-01"]["passed_count"], rules["H-ASK-01"]["blocked_count"]) == (1, 1)


@pytest.mark.parametrize("rule_id", ["H-NOPE-01"])
def test_unknown_rule_is_404(client, admin, rule_id):
    assert client.post(f"/api/devconsole/harness/{rule_id}/test", headers=admin).status_code == 404


def test_harness_module_lists_only_rules_it_can_run():
    assert set(harness_live.RUNNERS) == {r["id"] for r in harness_live.RULES}
