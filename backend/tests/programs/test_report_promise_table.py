"""① 마일스톤 추적(promise_table): 마일스톤 위젯 · PDF · 엑셀과 같은 읽기 한 함수(milestones.service.read — ctx.milestones())의
한 문장과 줄. 새 계산 없음 — 고르고 자르고 글로 바꾸기만. 표 칸은 엑셀 책의 MILESTONE_HEAD 에서 이름으로 고른다(R-19).
"""

import ast
import re
from pathlib import Path

import pytest
from sqlalchemy import event

from app.programs.export.book_milestones import MILESTONE_HEAD as H
from app.programs.milestones import sentence
from app.programs.milestones import service as milestones_service
from app.programs.reports import bindings, fmt, learn_outline, registry, schemas
from app.programs.reports.bindings import promise_table
from app.programs.reports.bindings.context import Ctx
from tests import milestone_kit, report_kit, schedules

# 실행 확인 7(abc-fix 8b): 머리 묶음 · 칸 차례 · 칸 이름은 공정률 창의 위젯과 그 PDF 그대로 — 실적·예측은 묶음 밖 앞,
# 「◇ 기한 대비」 · 「─ Plan 대비」 각 2칸(기한 · 차이 / Plan · 차이). 묶음 이름과 칸 이름이 겹치지 않는다(옛 「기한 대비(근무일)」 칸 이름)
COLUMNS = ["상태", "마일스톤", "실적·예측", "기한", "차이", "Plan", "차이", "사유"]
GROUPS = [{"label": "", "span": 3}, {"label": "◇ 기한 대비", "span": 2}, {"label": "─ Plan 대비", "span": 2}, {"label": "", "span": 1}]
FORMAT_TS = report_kit.ROOT / "frontend/src/shared/milestones/format.ts"


@pytest.fixture(autouse=True)
def fake_llm(monkeypatch):
    monkeypatch.setenv("CHRONOS_FAKE_LLM", "1")


def _day(d) -> str:
    return fmt.format_date(d, "YYYY.MM.DD")


async def test_block_is_the_milestone_reading(session):
    assert learn_outline.infer_binding("3. 계약 마일스톤 기한 준수") == ("table", "promise_table")
    sid = milestone_kit.late(session)
    out = milestones_service.read(session, sid)
    blk = await report_kit.one(session, sid, "promise_table")
    t = blk.tables[0]
    # 전체 검토 M-3: 한 문장과 자세한 글을 빈칸만이 아니라 「 · 」로 잇는다(「…기한 내 전망 ▲ 골조 완료」로 붙어 읽히지 않게)
    assert blk.lead == " · ".join(x for x in (out.summary.headline, out.summary.detail) if x)
    # R-19: 칸은 MILESTONE_HEAD 의 차례(위젯 계획이 화면 차례로 바꿈)가 아니라 이름으로 — 지시서의 번호(0,1,3,4,5,7,8,10)는 옛 차례였다
    assert t.columns == COLUMNS and set(COLUMNS) - {"차이"} <= set(H)
    assert t.groups == GROUPS and [g["span"] for g in t.groups] == [3, 2, 2, 1]
    assert [r[0] for r in t.rows] == [f"{r.glyph} {r.status_text}" for r in out.rows]          # 서버 차례 · 서버 글
    assert [r[1] for r in t.rows] == [f"{r.name}\n{r.kind_label}" for r in out.rows]
    assert [(r[4], r[6], r[7]) for r in t.rows] == [(r.deadline_delta_text or "—", r.plan_delta_text or "—", r.reason) for r in out.rows]
    assert [(r[2], r[3], r[5]) for r in t.rows] == [(_day(r.forecast), _day(r.deadline), _day(r.plan)) for r in out.rows]
    assert t.more == 0 and len(t.rows) == 3
    assert t.note == "차이 · 여유는 근무일"  # 재검토 I-C · R-43 ③: 칸 이름이 위젯의 「차이」가 되며 사라진 단위를 표 아래 한 줄로
    report_kit.golden("promise_table", blk)


async def test_block_agrees_with_the_milestones_api(client, admin, session):
    """공정률 창의 마일스톤 추적 위젯이 받는 GET /api/schedules/{id}/milestones 와 같다 — 줄 · 차례 · 상태 글 · 두 차이 글 · 사유."""
    sid = milestone_kit.late(session)
    win = client.get(f"/api/schedules/{sid}/milestones", headers=admin).json()
    session.expire_all()
    blk = await report_kit.one(session, sid, "promise_table")
    want = [[f"{r['glyph']} {r['status_text']}", f"{r['name']}\n{r['kind_label']}", _day(r["forecast"]), _day(r["deadline"]),
             r["deadline_delta_text"] or "—", _day(r["plan"]), r["plan_delta_text"] or "—", r["reason"]] for r in win["rows"]]
    assert blk.tables[0].rows == want
    assert blk.lead == " · ".join(x for x in (win["summary"]["headline"], win["summary"]["detail"]) if x)
    texts = {r["deadline_delta_text"] for r in win["rows"]} | {r["plan_delta_text"] for r in win["rows"]}
    assert {"+2일 초과", "여유 7일"} <= texts and "+3일 지연" in texts                   # 화면의 말 그대로(다시 꾸미지 않는다)
    assert any(r["status_text"].startswith("지연 전망") and r["glyph"] for r in win["rows"])           # 상태는 글 + 모양 글자


def test_head_words_are_the_widget_and_pdf_words():
    """칸 이름 「차이」와 묶음 머리는 위젯 · PDF 의 상수(frontend shared/milestones/format.ts COL · GROUP_HEAD)와 같은 글."""
    ts = FORMAT_TS.read_text(encoding="utf-8")
    col = dict(re.findall(r"(\w+): '([^']*)'", re.search(r"export const COL = \{(.*?)\}", ts, re.DOTALL)[1]))
    glyph = dict(re.findall(r"(\w+): '([^']*)'", re.search(r"const BASIS_GLYPH = \{(.*?)\}", ts, re.DOTALL)[1]))
    assert promise_table.DELTA == col["delta"]
    assert [g["label"] for g in GROUPS[1:3]] == [f"{glyph['deadline']} {col['deadlineDelta']}", f"{glyph['plan']} {col['planDelta']}"]
    assert [col[k] for k in ("status", "name", "forecast", "deadline", "delta", "plan", "delta", "reason")] == COLUMNS


def test_columns_are_picked_by_name_not_by_position(session, monkeypatch):
    sid = milestone_kit.late(session)
    monkeypatch.setattr(promise_table, "MILESTONE_HEAD", tuple(reversed(H)))   # 차례가 바뀌어도 같은 칸
    assert promise_table.build(report_kit.sec("promise_table"), report_kit.ctx(session, sid)).tables[0].columns == COLUMNS


def test_a_column_name_gone_from_the_export_head_fails_loudly(session, monkeypatch):
    sid = milestone_kit.late(session)
    monkeypatch.setattr(promise_table, "MILESTONE_HEAD", tuple(h for h in H if h != "사유"))
    with pytest.raises(ValueError):
        promise_table.build(report_kit.sec("promise_table"), report_kit.ctx(session, sid))
    blk = bindings.build(report_kit.sec("promise_table"), report_kit.ctx(session, sid))      # 보고서에서는 그 블록만 실패 한 줄
    assert blk.text == bindings.READ_FAILED.format(bindings.UNKNOWN_REASON) and blk.tables == []


def test_cut_drops_done_rows_first(session):
    a, b, c = milestones_service.read(session, milestone_kit.late(session)).rows
    assert promise_table.cut([a.model_copy(update={"done": True}), b, c], 2) == ([b, c], 1)
    assert promise_table.cut([a, b, c], 2) == ([a, b], 1) and promise_table.cut([a, b, c], 20) == ([a, b, c], 0)


def test_cut_drops_the_last_done_rows_and_keeps_server_order(session):
    a, b, c = milestones_service.read(session, milestone_kit.late(session)).rows
    a2, c2 = a.model_copy(update={"done": True}), c.model_copy(update={"done": True})
    assert promise_table.cut([a2, b, c2], 2) == ([a2, b], 1)                            # 뒤의 완료 줄부터
    assert promise_table.cut([a2, b, c2], 1) == ([b], 2)                                # 완료 줄을 다 빼고도 넘치지 않으면 그만
    assert promise_table.cut([a, b, c2], 1) == ([a], 2)                                 # 완료 줄을 빼도 넘치면 뒤를 자른다


def test_cap_keeps_the_risky_rows_and_counts_the_rest_but_not_the_lead(session, monkeypatch):
    sid = milestone_kit.late(session)
    c = report_kit.ctx(session, sid)
    out = c.milestones()
    first_done = out.model_copy(update={"rows": [out.rows[0].model_copy(update={"done": True}), *out.rows[1:]]})
    monkeypatch.setattr(Ctx, "milestones", lambda self: first_done)
    monkeypatch.setattr(promise_table, "CAP", 2)
    blk = promise_table.build(report_kit.sec("promise_table"), c)
    t = blk.tables[0]
    assert [r[1].split("\n")[0] for r in t.rows] == [r.name for r in out.rows[1:]] and t.more == 1
    assert blk.lead == " · ".join(x for x in (out.summary.headline, out.summary.detail) if x)   # summary 의 수는 줄이지 않는다


async def test_no_milestones_is_one_line(session):
    blk = await report_kit.one(session, schedules.store(session, schedules.sample()), "promise_table")
    assert blk.tables == [] and blk.text == sentence.EMPTY and blk.lead == ""


async def test_no_deadline_compares_with_plan_and_leaves_deadline_cells_empty(session):
    sid = milestone_kit.store(session, milestone_kit.base(), [])
    out = milestones_service.read(session, sid)
    blk = await report_kit.one(session, sid, "promise_table")
    assert out.summary.basis == "plan" and blk.lead.startswith(out.summary.headline)
    assert [(r[3], r[4]) for r in blk.tables[0].rows] == [("—", "—")] * len(out.rows)  # 기한 · 차이(칸 차례는 위젯 그대로 — 실행 확인 7)
    assert [r[6] for r in blk.tables[0].rows] == [r.plan_delta_text or "—" for r in out.rows]


def test_cells_are_cut_at_the_cell_limit_and_never_dropped(session, monkeypatch):
    sid = milestone_kit.late(session)
    c = report_kit.ctx(session, sid)
    out = c.milestones()
    wordy = out.model_copy(update={"rows": [r.model_copy(update={"reason": "가" * 30}) for r in out.rows]})
    monkeypatch.setattr(Ctx, "milestones", lambda self: wordy)
    monkeypatch.setattr(schemas, "MAX_CELL_CHARS", 10)
    rows = promise_table.build(report_kit.sec("promise_table"), c).tables[0].rows
    assert [r[7] for r in rows] == ["가" * 9 + "…"] * len(out.rows)


def test_two_sections_read_milestones_once(session, monkeypatch):
    sid = milestone_kit.late(session)
    calls, real = [], milestones_service.read
    monkeypatch.setattr(milestones_service, "read", lambda *a: calls.append(a) or real(*a))
    secs = [report_kit.sec("promise_table", id="a"), report_kit.sec("promise_table", id="b")]
    built = bindings.build_all(secs, report_kit.ctx(session, sid))
    assert len(calls) == 1 and built[0].tables == built[1].tables


def test_building_writes_nothing(session):
    sid = milestone_kit.late(session)
    c = report_kit.ctx(session, sid)
    c.milestones()
    session.commit()
    writes = []

    def spy(conn, cursor, statement, *a):
        if statement.lstrip().split()[0].upper() in {"INSERT", "UPDATE", "DELETE", "REPLACE"}:
            writes.append(statement)
    engine = session.get_bind()
    event.listen(engine, "before_cursor_execute", spy)
    try:
        blk = promise_table.build(report_kit.sec("promise_table"), c)
    finally:
        event.remove(engine, "before_cursor_execute", spy)
    assert blk.tables[0].rows and writes == []
    assert not (session.new or session.dirty or session.deleted)


async def test_template_without_the_binding_reads_no_milestones(session, monkeypatch):
    calls = []
    monkeypatch.setattr(milestones_service, "read", lambda *a: calls.append(a))
    sid = milestone_kit.late(session)
    await report_kit.one(session, sid, "plan_variance", kind="kpi")
    assert calls == []


def test_registry_entry():
    s = registry.spec_of("promise_table")
    assert (s.label, s.group, s.kind, s.half, s.window) == (sentence.TITLE, "기한·마일스톤", "table", False, "progress")
    assert sentence.TITLE == "마일스톤 추적"                     # 화면 위젯 이름(progress/widgetLayout.ts)과 같은 글
    # Task 28 고침 1(I2 · R-37): 한 낱말짜리 넓은 낱말을 뺐다 — 확실한 꼴만 초안에서 잇고 나머지는 LLM 이 정한다
    assert s.words == ("계약마일스톤", "기한준수")
    # Task 28(R-37): 한 줄 설명이 무엇을 보이지 않는지까지 말한다 — 앞머리는 그대로, 전체 글은 test_report_learn_bindings 가 본다
    assert s.hint.startswith("마일스톤마다 기한 대비·Plan 대비를 한 표에(마일스톤 추적)")


def test_old_milestone_table_stays_for_old_templates():
    s = registry.spec_of("milestone_table")
    assert (s.label, s.group, s.kind, s.half, s.words) == ("마일스톤 달성·예측 표", "기한·마일스톤", "table", False, ())
    assert "milestone_table" not in bindings.BUILDERS                 # 옛 갈래(generator) 그대로
    assert learn_outline.infer_binding("5. 주요 마일스톤 추적") == ("table", "milestone_table")


# Task 28 고침 1(I2): 「약속」을 뺐다(「발주처 약속 사항」) — 「약속한 날」은 초안에서 잇지 않는다
@pytest.mark.parametrize("heading", ["3. 계약 마일스톤 기한 준수", "마일스톤 기한준수 현황"])
def test_learning_words(heading):
    assert learn_outline.infer_binding(heading) == ("table", "promise_table")


@pytest.mark.parametrize("heading", ["약속한 날", "발주처 약속 사항"])
def test_bare_promise_word_stays_manual_in_the_draft(heading):
    assert learn_outline.infer_binding(heading) == ("manual", "manual_input")


def test_promise_table_has_no_words_of_its_own():           # 마일스톤 낱말을 베껴 적지 않는다 — 한글 글 상수가 없다(한 줄 docstring 제외)
    # R-19: 칸 이름은 MILESTONE_HEAD 에서 이름으로 고르므로 그 열쇠(MILESTONE_HEAD 의 원소)만 허락한다
    tree = ast.parse(Path(promise_table.__file__).read_text(encoding="utf-8"))
    docs = {ast.get_docstring(n) for n in ast.walk(tree) if isinstance(n, (ast.Module, ast.FunctionDef))}
    assert [c.value for c in ast.walk(tree) if isinstance(c, ast.Constant) and isinstance(c.value, str)
            and c.value not in docs and c.value not in H and c.value not in (promise_table.DELTA, promise_table.UNIT)
            and re.search("[가-힣]", c.value)] == []
    # 예외 둘째(R-43 ③): 표 아래 단위 한 줄 「차이 · 여유는 근무일」 — 위젯은 범례로 말하고 보고서는 그 범례를 싣지 않는다
    # 위 예외 하나(실행 확인 7): 칸 이름 「차이」는 위젯 · PDF 의 글(format.ts COL.delta — test_head_words_are_the_widget_and_pdf_words)
