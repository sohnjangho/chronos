"""out.prepare_export — 대화에서 내보내기: 켜짐/꺼짐은 내보내기 창 ① 의 판정 그대로, 요약은 코드가 세고, 파일은 만들지 않는다(설계 7·10절)."""

import inspect
from dataclasses import replace

import pytest
from sqlalchemy import select

from app.agent.context import UiContext, build_context, select_guides
from app.agent.loop import run_turn
from app.llm.client import LlmClient
from app.programs.export import original, service, xlsx_write
from app.programs.export.original import CPM_PDF_ONLY
from app.store import chats
from app.store.activity import ActivityLog
from app.store.tables import ChatMessage, User
from app.tools.out import prepare_export as tool_module
from app.tools.registry import call, list_tools
from tests.llm_doubles import add_connection
from tests.loop_doubles import ScriptedLlm, calls, reply
from tests.programs.test_draft_review_api import make_draft
from tests.programs.test_export_original_api import _changed, _linked_sid, _preview

NOTE = "파일은 아직 나가지 않았습니다 — 사용자가 창에서 미리보기를 보고 내려받습니다."


def boom(*a, **k):
    raise AssertionError("도구가 파일을 만들었다")


def cards(events, kind: str) -> list[dict]:
    return [e.data for e in events if e.type == "card" and e.data.get("kind") == kind]


def spec(name: str):
    return {s.name: s for s in list_tools(enabled_only=False)}[name]


@pytest.fixture
def sched_ctx(ctx, sid):
    return replace(ctx, schedule_id=sid)


@pytest.fixture
def no_files(monkeypatch):
    """파일을 만드는 길(책 → xlsx, 원본 사본)을 모두 막는다 — 불리면 실패."""
    from app.files import csv_patch, xlsx_patch

    monkeypatch.setattr(xlsx_write, "write_xlsx", boom)
    monkeypatch.setattr(xlsx_patch, "patch_xlsx", boom)
    monkeypatch.setattr(csv_patch, "patch_csv", boom)
    monkeypatch.setattr(service, "log_export", boom)


def _export_rows(session) -> list[ActivityLog]:
    session.expire_all()
    return list(session.scalars(select(ActivityLog).where(ActivityLog.feature.like("내보내기%"))))


# ── 작업 지시서의 시험 ──────────────────────────────────────────────


async def test_card_is_emitted_and_no_file_is_made(sched_ctx, events, no_files, session):  # spec 10절 「에이전트가 파일을 만들지 않는다」
    r = await call("out.prepare_export", {}, sched_ctx)
    assert r.ok, r.error
    assert r.output["ready"] is True and (r.output["target"], r.output["format"]) == ("gantt", "xlsx")
    [card] = cards(events, "export_ready")
    assert card["activities"] == r.output["activities"] == 2  # sample_schedule: A·B
    assert card["schedule_id"] == sched_ctx.schedule_id and card["draft_id"] is None
    assert (card["target_label"], card["format_label"]) == ("간트", "엑셀")
    assert r.output["note"] == NOTE
    assert not _export_rows(session)  # 접속 기록에 내려받기 줄이 없다
    assert not {"file", "data", "bytes", "content", "url"} & set(r.output)  # 결과에 파일이 없다


def test_tool_module_cannot_write_files():
    src = inspect.getsource(tool_module)
    assert not [m for m in ("xlsx_write", "xlsx_patch", "csv_patch", "write_xlsx", "original_file") if m in src]


async def test_unavailable_combination_says_why(sched_ctx, events):
    r = await call("out.prepare_export", {"target": "cpm", "format": "xlsx"}, sched_ctx)
    assert r.ok and r.output["ready"] is False
    assert r.output["reason"] == CPM_PDF_ONLY and r.output["available"] == ["pdf"]
    [card] = cards(events, "export_ready")
    assert card["ready"] is False and card["reason"] == CPM_PDF_ONLY and card["available"] == ["pdf"]


async def test_original_reports_the_changed_cells(ctx, session, events, client, admin, no_files):
    sid, _ = _linked_sid(session, sched=_changed({"1": 7, "5": 6}))  # 날짜·기간 3칸 다름
    r = await call("out.prepare_export", {"schedule_id": sid, "format": "original"}, ctx)
    assert r.ok and r.output["ready"] is True and r.output["changed_cells"] == 3
    assert cards(events, "export_ready")[0]["changed_cells"] == 3
    assert not _export_rows(session)


async def test_no_schedule_is_a_tool_error(ctx, events):
    r = await call("out.prepare_export", {}, ctx)
    assert not r.ok and r.error == "내보낼 일정이 없습니다. 일정을 먼저 골라 주세요."
    assert not cards(events, "export_ready")


async def test_other_users_draft_is_refused(ctx, session, events):
    other = User(login_id="planner2", name="다른 사람", role="user", password_hash="x")
    session.add(other)
    session.commit()
    d = make_draft(session)  # 관리자(1)의 대화
    r = await call("out.prepare_export", {"draft_id": d}, replace(ctx, user=other))
    assert not r.ok and r.error == "초안을 찾을 수 없습니다."
    assert not cards(events, "export_ready")


def test_tool_is_not_mutating():
    assert spec("out.prepare_export").mutates is False


# ── 덧붙인 시험 ─────────────────────────────────────────────────────


async def test_own_draft_is_a_draft_card(ctx, session, events, no_files):
    d = make_draft(session)
    r = await call("out.prepare_export", {"draft_id": d}, ctx)  # 대상을 주지 않아도 초안
    assert r.ok and r.output["ready"] is True and r.output["target"] == "draft"
    [card] = cards(events, "export_ready")
    assert card["draft_id"] == d and card["schedule_id"] is None and card["target_label"] == "초안"
    assert card["activities"] == r.output["activities"] > 0


async def test_schedule_that_is_gone_is_a_tool_error(ctx):
    r = await call("out.prepare_export", {"schedule_id": 99999}, ctx)
    assert not r.ok and r.error == "일정을 찾을 수 없습니다."


async def test_report_card_keeps_the_report_id(sched_ctx, events):
    r = await call("out.prepare_export", {"target": "report", "format": "docx", "report_id": 7}, sched_ctx)
    assert r.ok and r.output["ready"] is True and r.output["changed_cells"] is None
    assert cards(events, "export_ready")[0]["report_id"] == 7


async def test_not_linked_original_says_why_and_what_works(sched_ctx, events):
    r = await call("out.prepare_export", {"format": "original"}, sched_ctx)
    assert r.ok and r.output["ready"] is False and r.output["reason"] == original.NOT_IMPORTED
    assert r.output["available"] == ["xlsx", "pdf"] and r.output["changed_cells"] is None


async def test_milestones_target(sched_ctx, events):
    """여덟째 대상 「마일스톤」(preflight P7): 엑셀·PDF 는 되고 원본 양식·Word 는 까닭과 함께 꺼진다. 설명 글에도 대상이 있다."""
    r = await call("out.prepare_export", {"target": "milestones", "format": "pdf"}, sched_ctx)
    assert r.ok and r.output["ready"] is True and r.output["target"] == "milestones"
    assert cards(events, "export_ready")[0]["target_label"] == "마일스톤"
    r = await call("out.prepare_export", {"target": "milestones", "format": "original"}, sched_ctx)
    assert r.ok and r.output["ready"] is False
    assert r.output["reason"] == original.MILESTONES_ONLY and r.output["available"] == ["xlsx", "pdf"]
    assert "milestones 마일스톤" in spec("out.prepare_export").description


async def test_original_count_matches_the_preview(ctx, session, client, admin):
    sid, _ = _linked_sid(session, sched=_changed({"2": 9}))
    r = await call("out.prepare_export", {"schedule_id": sid, "format": "original"}, ctx)
    assert r.output["changed_cells"] == _preview(client, admin, sid)["counts"]["changed"]


async def test_loop_stores_the_card_and_sends_no_file(session, sid, no_files):
    """대본 LLM 이 「내보내 줘」에 도구를 부르면: 카드가 대화에 남고, 내려받기 기록·파일이 없다."""
    add_connection(session)
    admin = session.scalars(select(User).where(User.login_id == "admin")).one()
    chat_id = chats.create_chat(session, user_id=admin.id, schedule_id=sid).id
    llm = ScriptedLlm([calls("out.prepare_export", {}), reply("카드에서 대상·형식을 바꿀 수 있습니다.")])
    ui = UiContext(None, sid, None)
    events = [e async for e in run_turn(session, admin, chat_id, "내보내 줘", ui, llm=LlmClient(session, transport=llm.transport))]
    assert cards(events, "export_ready") and events[-1].type == "done"
    session.expire_all()
    saved = [m.content_json for m in session.scalars(select(ChatMessage).where(ChatMessage.session_id == chat_id))]
    assert any("export_ready" in str(c) for c in saved)
    assert not _export_rows(session)
    assert "export" in select_guides("내보내 줘", ui, has_files=False)
    system = build_context(session, admin, chat_id, ui)[0]["content"]
    assert "out__prepare_export" in system


# ── Task 18: 앞 검토가 넘긴 작은 고침 ────────────────────────────────


@pytest.mark.parametrize("text", ["엑셀 파일로 뽑아 줘", "공정표 다운로드 하고 싶어", "공정표를 내려받고 싶어", "스케줄표를 파일로 줘"])
def test_common_download_words_pick_the_export_guide(text):
    assert "export" in select_guides(text, UiContext(None, None, None), has_files=False)


async def test_a_draft_that_cannot_be_computed_is_a_korean_reason(ctx, session, events):
    """초안의 계산이 안 되면(선후 관계 고리) 「도구 실행 중 오류: ScheduleError」가 아니라 한국어 까닭(다른 out 도구와 같은 방식)."""
    from app.core.model import Relation
    from tests.programs.test_draft_review_api import net

    base = net()
    d = make_draft(session, schedule=replace(base, relations=base.relations + (Relation("B", "A"),)))
    r = await call("out.prepare_export", {"draft_id": d}, ctx)
    assert not r.ok and r.error == "선후 관계가 고리를 이룹니다."
    assert not cards(events, "export_ready")


async def test_original_count_matches_the_preview_with_an_array_formula(ctx, session, client, admin):
    """배열 수식 범위 안의 칸은 「그대로 둠」으로 옮겨진 같은 목록 — 도구의 수 == 미리보기의 수, 그대로 둔 칸이 1 이상."""
    from openpyxl.worksheet.formula import ArrayFormula

    from tests.fixtures.export.make import SHEET, form
    from tests.programs.test_export_original_api import _put_workbook

    wb = form()
    wb[SHEET]["E4"] = ArrayFormula("E4:E5", "=D4:D5+F4:F5-1")  # 원본 양식 API 시험과 같은 픽스처
    fid, sha = _put_workbook(session, wb, "array.xlsx")
    sid, _ = _linked_sid(session, sched=_changed({"2": 9}), origin_change=lambda o: replace(o, file_id=fid, sha256=sha))
    r = await call("out.prepare_export", {"schedule_id": sid, "format": "original"}, ctx)
    p = _preview(client, admin, sid)
    assert r.ok and r.output["changed_cells"] == p["counts"]["changed"]
    assert p["counts"]["kept"] >= 1
