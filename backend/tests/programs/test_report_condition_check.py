"""⑤ 조건 점검(condition_check): 수와 줄은 조건 창과 같은 읽기(conditions.service.get_conditions)의 값이다.
조건 읽기에는 사용자가 필요하다 — 만들기 · [다시 만들기] · 에이전트 도구(report.generate) 모두 사용자를 맥락(Ctx)까지 넘긴다."""

import json
from dataclasses import replace

import pytest

from app.errors import ApiError
from app.programs.conditions import service as conditions_service
from app.programs.conditions.schemas import (
    ConditionOut,
    LayersOut,
    ResourceOut,
    SummaryOut,
)
from app.programs.milestones import service as milestones_service
from app.programs.reports import bindings, learn_outline, schemas
from app.programs.reports import service as reports_service
from app.programs.reports.bindings import condition_check, promise_table
from app.programs.reports.bindings.context import Ctx
from app.tools.context import ToolContext
from app.tools.registry import call, load_all
from tests import milestone_kit, report_kit, report_samples

SEC = {"id": "c1", "heading": "조건 점검", "block_kind": "table", "data_binding": "condition_check"}
NO_USER = "자료를 읽지 못했습니다 — 보고서를 만든 사람을 알 수 없어 조건을 읽지 못했습니다"
HEAD = "3. 계약 마일스톤 기한 준수"  # 학습한 양식이 ① 절에 붙인 제목 — 「표 참조」는 등록부 이름이 아니라 이 제목(R-36)
REF = f"— ({HEAD} 표 참조)"
GONE = "없는 액티비티를 가리킵니다."
COND_LABELS = report_kit.ROOT / "frontend/src/shared/reports/__fixtures__/cond_labels.json"  # 화면 시험(sameText.test.ts)도 읽는다


def _expected_rows(out, names: dict[str, str] | None = None) -> list[list[str]]:
    """조건 창의 겹(base → domain → mine → input)에서 위반 줄 먼저, 그다음 자동 점검 안 됨 줄 — 낱말 · 이름표 · 글은 창의 것
    (① 절이 없는 양식이라 날짜 조건도 점검 글 그대로 — R-36). 창과 다른 것은 작업을 가리키는 조건의 이름 덧붙임뿐(R-42 ⑦)."""
    layers = [out.layers.base, out.layers.domain, out.layers.mine, out.layers.input]
    return [[word, condition_check.report_label(c, out.resources, out.deadline_label, names or {}), c.message]
            for state, word in (("violated", "위반"), ("uncheckable", "자동 점검 안 됨"))
            for layer in layers for c in layer if c.state == state]


def test_compliance_word_alone_does_not_learn_condition_check():
    # R-21 ③: 낱말 「준수여부」를 뺐다 — 안전 · 품질 「준수 여부」와 「마일스톤 준수 여부」는 옛 길로. 계약 조건 절은 그대로 ⑤
    assert learn_outline.infer_binding("안전 수칙 준수 여부") == ("manual", "manual_input")
    assert learn_outline.infer_binding("품질 기준 준수여부") == ("manual", "manual_input")
    assert learn_outline.infer_binding("마일스톤 준수 여부") == ("table", "milestone_table")
    assert learn_outline.infer_binding("10. 계약 조건 준수") == ("table", "condition_check")


def test_learning_hint_uses_the_window_words():
    """학습 프롬프트의 ⑤ 슬롯 줄도 조건 창의 낱말(통과 · 위반 · 자동 점검 안 됨)로."""
    from app.programs.reports import registry
    hint = registry.spec_of("condition_check").hint
    assert "통과·위반·자동 점검 안 됨" in hint and not any(w in hint for w in ("지킴", "어김", "어긴", "점검하지 않음"))
    assert f"- condition_check (block_kind='table'): {hint}" in registry.prompt_lines()


def test_condition_column_is_the_window_label():
    """「조건」 칸은 조건 창의 이름표(labels.ts condLabel)와 같은 규칙 — 화면 시험과 같은 고정 자료로 묶는다."""
    fixture = json.loads(COND_LABELS.read_text(encoding="utf-8"))
    resources = [ResourceOut(**r) for r in fixture["resources"]]
    filler = {"source": "", "enabled": True, "editable": False, "state": "passed", "message": None, "overridden_by": None, "used_by": None}
    # 위젯 병합 뒤 창의 이름표가 분야의 기한 낱말 · 「마일스톤 기한」 · 「시작 지정일」을 쓴다 — 고정 자료에 기한 낱말을 더함
    got = [condition_check.cond_label(ConditionOut(**filler, **case), resources, fixture["deadline_label"]) for case, _ in fixture["cases"]]
    assert got == [label for _, label in fixture["cases"]]


async def test_summary_and_rows_are_the_conditions_reading(session):
    assert learn_outline.infer_binding("7. 계약 조건 준수 여부") == ("table", "condition_check")
    sid, user = milestone_kit.late(session), report_samples.admin_of(session)
    out = conditions_service.get_conditions(session, sid, user)
    blk = await report_kit.one(session, sid, "condition_check", user=user)
    s = out.summary
    # R-21 · R-25: 기본·분야 규칙(base + domain)과 건 조건(mine + input)을 나눠 말한다. 낱말은 조건 창의 「통과 · 위반 · 자동 점검 안 됨」
    assert blk.lead == f"기본·분야 규칙 4개 · 건 조건 2개 — 통과 {s.passed} · 위반 {s.violated} · 자동 점검 안 됨 {s.uncheckable}"
    assert (s.passed, s.violated, s.uncheckable) == (5, 1, 0)
    counted = lambda layer: sum(c.state != "off" for c in layer)
    by_layer = [counted(out.layers.base) + counted(out.layers.domain), counted(out.layers.mine) + counted(out.layers.input)]
    assert by_layer == [4, 2] and sum(by_layer) == s.passed + s.violated + s.uncheckable   # 겹으로 가른 수의 합 == 창의 summary
    t = blk.tables[0]
    assert t.columns == ["구분", "조건", "내용"] and t.more == 0
    rows = t.rows
    assert s.violated >= 1 and [r[0] for r in rows][: s.violated] == ["위반"] * s.violated
    names = {"M1": "기초 완료", "M2": "골조 완료", "M3": "준공"}
    assert rows == _expected_rows(out, names)                                       # 창과 같은 줄 · 같은 글(이름 덧붙임 밖)
    # M2 의 기한 조건(위반): 「조건」 칸은 창의 이름표. 이 양식에는 ① 절이 없어 내용은 점검 글 그대로(R-36 — 「표 참조」는 ① 이 실을 때만)
    m2 = next(c for c in out.layers.input if c.id == "in.milestone_by.M2")
    # 위젯 병합 뒤 창의 이름표가 「M2 마일스톤 기한 …」(옛 「M2 기한 …」).
    # 전체 검토 I-7 · R-42 ⑦: 보고서는 고객이 「M2」를 찾을 수 없어 id 뒤에 작업 이름을 덧붙인다 — 창의 이름표(condLabel)와 다른 곳은 이것뿐
    assert condition_check.cond_label(m2, out.resources, out.deadline_label) == "M2 마일스톤 기한 2027.03.22"
    assert m2.state == "violated" and ["위반", "M2 골조 완료 · 마일스톤 기한 2027.03.22", m2.message] in rows
    report_kit.golden("condition_check", blk)


# R-21 로 lead 가 겹을 나눠 말한다 — 가짜 겹에도 기본 규칙 줄을 넣는다(옛 시험은 빈 겹에 summary 만 3 이었다)
# R-25: 「기본·분야 규칙」, 건 조건 0 의 문장에도 세 수를 붙인다(분야 규칙은 자동 점검 안 됨일 수 있다)
def test_nothing_broken_is_the_sentence_only_and_no_conditions_is_one_line(session, monkeypatch):
    c = report_kit.ctx(session, milestone_kit.late(session), user=report_samples.admin_of(session)); out = c.conditions()
    base = out.layers.base[:3]
    assert all(b.state == "passed" for b in base)
    empty = LayersOut(base=[], domain=[], mine=[], input=[])
    only_base = LayersOut(base=base, domain=[], mine=[], input=[])
    monkeypatch.setattr(Ctx, "conditions", lambda self: out.model_copy(update={"layers": only_base, "summary": SummaryOut(passed=3, violated=0, uncheckable=0)}))
    blk = condition_check.build(report_kit.sec("condition_check"), c)
    assert (blk.lead, blk.tables, blk.text) == ("이 일정에 따로 건 조건은 없습니다 — 기본·분야 규칙 3개: 통과 3 · 위반 0 · 자동 점검 안 됨 0", [], "")
    input_ok = out.layers.input[0].model_copy(update={"state": "passed", "message": None})
    with_input = LayersOut(base=base, domain=[], mine=[], input=[input_ok])
    monkeypatch.setattr(Ctx, "conditions", lambda self: out.model_copy(update={"layers": with_input, "summary": SummaryOut(passed=4, violated=0, uncheckable=0)}))
    blk = condition_check.build(report_kit.sec("condition_check"), c)
    assert (blk.lead, blk.tables, blk.text) == ("기본·분야 규칙 3개 · 건 조건 1개 — 통과 4 · 위반 0 · 자동 점검 안 됨 0", [], "")
    monkeypatch.setattr(Ctx, "conditions", lambda self: out.model_copy(update={"layers": empty, "summary": SummaryOut(passed=0, violated=0, uncheckable=0)}))
    blk = condition_check.build(report_kit.sec("condition_check"), c)
    assert (blk.lead, blk.tables, blk.text) == ("", [], "이 일정에는 조건이 없습니다")


def test_rows_over_twelve_are_cut_and_counted_but_the_lead_is_not(session, monkeypatch):
    c = report_kit.ctx(session, milestone_kit.late(session), user=report_samples.admin_of(session)); out = c.conditions()
    m2 = next(x for x in out.layers.input if x.state == "violated")
    many = [m2.model_copy(update={"id": f"v{i}", "text": f"조건 {i}"}) for i in range(15)]
    many = [m.model_copy(update={"kind": "text_only"}) for m in many]   # 이름표가 조건 글 그대로인 종류(R-21 — 「조건」 칸은 창의 이름표)
    big = out.model_copy(update={"layers": LayersOut(base=out.layers.base[:1], domain=[], mine=[], input=many),
                                 "summary": SummaryOut(passed=1, violated=15, uncheckable=0)})
    monkeypatch.setattr(Ctx, "conditions", lambda self: big)
    blk = condition_check.build(report_kit.sec("condition_check"), c)
    assert blk.lead == "기본·분야 규칙 1개 · 건 조건 15개 — 통과 1 · 위반 15 · 자동 점검 안 됨 0"   # R-25 의 lead
    assert [r[1] for r in blk.tables[0].rows] == [f"조건 {i}" for i in range(12)] and blk.tables[0].more == 3


def test_domain_rules_are_not_conditions_the_user_set(session, monkeypatch):
    """R-25: 분야 묶음이 넣은 규칙(② 겹)은 「건 조건」이 아니다 — 사용자가 아무것도 걸지 않은 일정은 0 의 문장, 수는 그대로 보인다."""
    c = report_kit.ctx(session, milestone_kit.late(session), user=report_samples.admin_of(session)); out = c.conditions()
    m2 = next(x for x in out.layers.input if x.state == "violated")
    domain = [m2.model_copy(update={"id": f"dm.{i}", "layer": "domain", "kind": "text_only", "text": f"분야 규칙 {i}",
                                    "state": "uncheckable", "message": "생성할 때 지침으로만 씁니다."}) for i in range(4)]
    layers = LayersOut(base=out.layers.base[:3], domain=domain, mine=[], input=[])
    monkeypatch.setattr(Ctx, "conditions", lambda self: out.model_copy(update={"layers": layers, "summary": SummaryOut(passed=3, violated=0, uncheckable=4)}))
    blk = condition_check.build(report_kit.sec("condition_check"), c)
    assert blk.lead == "이 일정에 따로 건 조건은 없습니다 — 기본·분야 규칙 7개: 통과 3 · 위반 0 · 자동 점검 안 됨 4"
    assert [r[:2] for r in blk.tables[0].rows] == [["자동 점검 안 됨", f"분야 규칙 {i}"] for i in range(4)]


def test_cells_are_cut_at_the_cell_limit(session, monkeypatch):
    """R-17: 칸 글은 칸 한도에서 자른다(블록 전체가 실패 줄이 되지 않게). 한도를 줄여 작은 글로 본다."""
    c = report_kit.ctx(session, milestone_kit.late(session), user=report_samples.admin_of(session)); out = c.conditions()
    m2 = next(x for x in out.layers.input if x.state == "violated")
    wordy = m2.model_copy(update={"kind": "text_only", "text": "가" * 11, "message": "나" * 11})
    monkeypatch.setattr(schemas, "MAX_CELL_CHARS", 10)
    monkeypatch.setattr(Ctx, "conditions", lambda self: out.model_copy(update={
        "layers": LayersOut(base=[], domain=[], mine=[], input=[wordy]), "summary": SummaryOut(passed=0, violated=1, uncheckable=0)}))
    blk = condition_check.build(report_kit.sec("condition_check"), c)
    assert blk.tables[0].rows == [["위반", "가" * 9 + "…", "나" * 9 + "…"]]
    short = wordy.model_copy(update={"text": "가" * 10, "message": "나" * 10})
    monkeypatch.setattr(Ctx, "conditions", lambda self: out.model_copy(update={
        "layers": LayersOut(base=[], domain=[], mine=[], input=[short]), "summary": SummaryOut(passed=0, violated=1, uncheckable=0)}))
    assert condition_check.build(report_kit.sec("condition_check"), c).tables[0].rows == [["위반", "가" * 10, "나" * 10]]


def test_broken_rows_come_first_whatever_their_layer(session, monkeypatch):
    c = report_kit.ctx(session, milestone_kit.late(session), user=report_samples.admin_of(session)); out = c.conditions()
    m2 = next(x for x in out.layers.input if x.state == "violated")
    # 말 조건은 종류도 text_only(M2 를 베껴 milestone_by 가 남으면 Task 7 뒤 내용이 ① 표 참조가 된다)
    skipped = m2.model_copy(update={"id": "b.x", "layer": "base", "kind": "text_only", "state": "uncheckable", "text": "말 조건",
                                    "message": "생성할 때 지침으로만 씁니다."})
    mixed = out.model_copy(update={"layers": LayersOut(base=[skipped], domain=[], mine=[], input=[m2]),
                                   "summary": SummaryOut(passed=0, violated=1, uncheckable=1)})
    monkeypatch.setattr(Ctx, "conditions", lambda self: mixed)
    rows = condition_check.build(report_kit.sec("condition_check"), c).tables[0].rows
    # R-21: 낱말은 창의 「위반 · 자동 점검 안 됨」, 「조건」 칸은 창의 이름표(기본 규칙은 조건 글 그대로) — 위젯 병합 뒤 「M2 마일스톤 기한 …」
    # R-36: ① 절이 없는 맥락(만들개를 바로 부름)이라 날짜 조건(M2)도 점검 글 그대로
    # R-42 ⑦: 보고서는 작업을 가리키는 조건에 작업 이름을 덧붙인다(「M2 골조 완료 · …」)
    assert rows == [["위반", "M2 골조 완료 · 마일스톤 기한 2027.03.22", m2.message], ["자동 점검 안 됨", "말 조건", "생성할 때 지침으로만 씁니다."]]


async def test_without_a_user_the_block_is_one_failure_line(session):
    blk = await report_kit.one(session, milestone_kit.late(session), "condition_check")   # 사용자 없이 생성기를 부름
    assert (blk.text, blk.lead, blk.tables) == (NO_USER, "", [])


# ── 생성 길마다 사용자가 맥락까지 온다 ─────────────────────────────────────────────
def _spy(monkeypatch) -> list[str]:
    """get_conditions 가 받은 사용자의 login_id 를 쌓는다(값은 진짜 읽기 그대로)."""
    seen, real = [], conditions_service.get_conditions

    def spy(session, schedule_id, user):
        seen.append(user.login_id)
        return real(session, schedule_id, user)
    monkeypatch.setattr(conditions_service, "get_conditions", spy)
    return seen


def _template(client, headers, sid: int, *sections: dict) -> int:
    r = client.post("/api/reports/templates", headers=headers,
                    json={"schedule_id": sid, "cadence": "monthly", "name": "조건 양식", "sections": list(sections)})
    assert r.status_code == 200, r.text
    return r.json()["id"]


def _block(report: dict) -> dict:
    return next(b for b in report["blocks"] if b["data_binding"] == "condition_check")


def test_create_passes_the_user(client, session, admin, monkeypatch):
    sid = milestone_kit.late(session)
    _template(client, admin, sid, SEC)
    seen = _spy(monkeypatch)
    r = client.post(f"/api/schedules/{sid}/reports", headers=admin, json={"cadence": "monthly"})
    assert r.status_code == 200, r.text
    blk = _block(r.json())
    assert seen == ["admin"] and blk["text"] == "" and blk["lead"].startswith("기본·분야 규칙 ")   # R-25 의 lead 머리


def test_regenerate_passes_the_user(client, session, admin, user, monkeypatch):    # 양식에 condition_check 가 있는 보고서
    sid = milestone_kit.late(session)
    _template(client, admin, sid, SEC)
    made = client.post(f"/api/schedules/{sid}/reports", headers=admin, json={"cadence": "monthly", "title": "3월 보고"}).json()
    seen = _spy(monkeypatch)
    r = client.post(f"/api/schedules/{sid}/reports/{made['id']}/regenerate", headers=user, json={})   # 다른 사람이 다시 만듦
    blk = _block(r.json())
    assert r.status_code == 200 and not blk["text"].startswith("자료를 읽지 못했습니다")
    assert seen == ["user1"]                                                        # 다시 만드는 사람이 맥락까지 온다
    keep = ("id", "created_by", "title", "period_label", "status", "cadence", "template_id")
    assert {k: r.json()[k] for k in keep} == {k: made[k] for k in keep}             # 주인 · 제목 · 기간 · 상태는 그대로


def test_template_without_the_binding_reads_no_conditions(client, session, admin, monkeypatch):
    sid = milestone_kit.late(session)
    _template(client, admin, sid, {**SEC, "data_binding": "kpi_summary", "block_kind": "kpi"})
    seen = _spy(monkeypatch)
    assert client.post(f"/api/schedules/{sid}/reports", headers=admin, json={"cadence": "monthly"}).status_code == 200
    assert seen == []


async def test_agent_tool_passes_the_user(client, session, admin, monkeypatch):
    load_all()
    sid = milestone_kit.late(session)
    _template(client, admin, sid, SEC)
    me = report_samples.admin_of(session)
    seen = _spy(monkeypatch)
    ctx = ToolContext(session=session, user=me, schedule_id=sid, emit=lambda e: None)
    res = await call("report.generate", {"cadence": "monthly"}, ctx)
    assert res.ok, res.error
    # 사용자가 없는 문맥(대화 밖)은 도구의 「에이전트」 사용자(_actor)로 — 깨지지 않고 조건을 읽는다
    res2 = await call("report.generate", {"cadence": "monthly"}, replace(ctx, user=None))
    assert res2.ok, res2.error
    assert seen == ["admin", "agent"]
    blocks = [_block(reports_service.get_report(session, sid, r.output["report_id"]).model_dump()) for r in (res, res2)]
    assert all(b["text"] == "" and b["lead"].startswith("기본·분야 규칙 ") for b in blocks)   # R-25 의 lead 머리


# R-36: 날짜 조건의 「내용」은 양식에 ① 절이 있고 ① 표에 실린 줄이 그 조건의 기한(같은 종류 · 같은 날, 마일스톤 기한 · 시작 지정일은
# 같은 액티비티)을 보일 때만 「— ({① 절 제목} 표 참조)」. 그 밖에는 조건 창의 점검 글 그대로.

def _sections(order: str) -> list:
    """order: "c" = ⑤ 만 · "cp" = ⑤ 다음 ① · "pc" = ① 다음 ⑤."""
    secs = {"c": report_kit.sec("condition_check", id="c"), "p": report_kit.sec("promise_table", id="p", heading=HEAD)}
    return [secs[k] for k in order]


def _contents(session, sid: int, order: str = "cp") -> list[str]:
    """양식(절 차례 order)으로 build_all 을 돌려 ⑤ 표의 「내용」 칸."""
    secs = _sections(order)
    built = bindings.build_all(secs, report_kit.ctx(session, sid, user=report_samples.admin_of(session)))
    return [r[2] for r in built[order.index("c")].tables[0].rows]


def _only(monkeypatch, out, *conds, uncheckable: int = 0) -> None:
    """조건 창 읽기를 out 에서 입력 조건만 conds 로 바꾼 것으로."""
    monkeypatch.setattr(Ctx, "conditions", lambda self: out.model_copy(update={
        "layers": LayersOut(base=[], domain=[], mine=[], input=list(conds)),
        "summary": SummaryOut(passed=0, violated=len(conds) - uncheckable, uncheckable=uncheckable)}))


def _late_m2(session):
    sid = milestone_kit.late(session)
    out = conditions_service.get_conditions(session, sid, report_samples.admin_of(session))
    return sid, out, next(c for c in out.layers.input if c.id == "in.milestone_by.M2")


@pytest.mark.parametrize("order", ["cp", "pc"])
def test_dated_row_shown_by_the_milestone_table_points_to_it_by_its_heading(session, order):
    """① 에 실린 M2(마일스톤 기한 3/22)를 가리킨다 — ⑤ 가 ① 보다 앞이어도(만드는 차례에 기대지 않는다). 글은 ① 절의 제목."""
    sid, _, _ = _late_m2(session)
    assert _contents(session, sid, order) == [REF]


def test_without_a_milestone_section_the_message_stays_and_milestones_are_not_read(session, monkeypatch):    # (b)
    sid, _, m2 = _late_m2(session)
    calls, real = [], milestones_service.read
    monkeypatch.setattr(milestones_service, "read", lambda *a: calls.append(a) or real(*a))
    assert _contents(session, sid, "c") == [m2.message] and calls == []


def test_condition_on_a_task_keeps_the_message(session, monkeypatch):                                        # (a)
    sid, out, m2 = _late_m2(session)
    _only(monkeypatch, out, m2.model_copy(update={"id": "t", "params": {"activity_id": "B", "date": "2027-03-22"},
                                                  "message": "B 종료가 기한보다 늦습니다."}))
    assert _contents(session, sid) == ["B 종료가 기한보다 늦습니다."]


def test_condition_on_a_missing_activity_keeps_the_message(session, monkeypatch):                            # (c)
    sid, out, m2 = _late_m2(session)
    _only(monkeypatch, out, m2.model_copy(update={"id": "z", "params": {"activity_id": "ZZ", "date": "2027-03-22"}, "message": GONE}))
    assert _contents(session, sid) == [GONE]


def test_finish_by_without_an_end_milestone_keeps_the_message(session):                                      # (d)
    plan = milestone_kit.base()
    plan = replace(plan, activities=tuple(replace(a, kind="start_ms") if a.id == "M3" else a for a in plan.activities))
    sid = milestone_kit.store(session, plan, [milestone_kit.cond("finish_by", "2027-03-29")])
    out = conditions_service.get_conditions(session, sid, report_samples.admin_of(session))
    fin = next(c for c in out.layers.input if c.kind == "finish_by")
    assert fin.state == "violated" and all(r.kind == "plan" for r in milestones_service.read(session, sid).rows)
    assert _contents(session, sid) == [fin.message]


def test_second_dated_condition_on_one_milestone_keeps_the_message(session):                                # (e)
    """M3 에 준공 기한 3/30 과 마일스톤 기한 3/29 — ① 은 이른 3/29(마일스톤 기한)만 보인다. 그것만 가리키고 준공 기한은 점검 글."""
    sid = milestone_kit.store(session, milestone_kit.base(), [milestone_kit.cond("finish_by", "2027-03-30"),
                                                              milestone_kit.cond("milestone_by", "2027-03-29", "M3")])
    out = conditions_service.get_conditions(session, sid, report_samples.admin_of(session))
    by = {c.kind: c for c in out.layers.input}
    assert by["finish_by"].state == by["milestone_by"].state == "violated"
    row = next(r for r in milestones_service.read(session, sid).rows if r.id == "M3")
    assert (row.kind, row.deadline.isoformat()) == ("milestone_by", "2027-03-29")
    got = dict(zip([c.id for c in out.layers.input], _contents(session, sid), strict=True))   # 입력 겹 차례 그대로
    assert got == {"in.finish_by": by["finish_by"].message, "in.milestone_by.M3": REF}


def test_unchecked_dated_row_keeps_the_message(session, monkeypatch):                                        # (f)
    sid, out, m2 = _late_m2(session)
    _only(monkeypatch, out, m2.model_copy(update={"state": "uncheckable", "message": "일정을 계산할 수 없어 점검하지 못했습니다."}),
          uncheckable=1)
    assert _contents(session, sid) == ["일정을 계산할 수 없어 점검하지 못했습니다."]


def test_row_cut_by_the_milestone_table_cap_keeps_the_message(session, monkeypatch):                        # (g)
    sid, _, m2 = _late_m2(session)
    monkeypatch.setattr(promise_table, "CAP", 1)                    # ① 은 첫 줄(M1)만 싣는다 — 같은 고르기 함수(promise_table.shown)
    assert _contents(session, sid) == [m2.message]


def test_failed_milestone_reading_keeps_the_message(session, monkeypatch):
    """① 이 실패 한 줄이면 가리킬 줄이 없다 — ⑤ 는 실패하지 않고 점검 글 그대로."""
    sid, _, m2 = _late_m2(session)

    def broken(*a):
        raise ApiError(422, "x", "계산할 수 없습니다.")
    monkeypatch.setattr(milestones_service, "read", broken)
    assert _contents(session, sid) == [m2.message]


def test_builtin_heading_is_used_when_the_template_keeps_it(session):
    sid, _, _ = _late_m2(session)
    secs = [report_kit.sec("promise_table", id="p", heading="5. 마일스톤 추적"), report_kit.sec("condition_check", id="c")]
    built = bindings.build_all(secs, report_kit.ctx(session, sid, user=report_samples.admin_of(session)))
    assert [r[2] for r in built[1].tables[0].rows] == ["— (5. 마일스톤 추적 표 참조)"]


def test_report_label_names_only_conditions_that_point_at_an_activity():
    """R-42 ⑦: 마일스톤 기한 · 시작 지정일만 이름을 덧붙인다. 이름을 못 찾거나 기본 규칙 · 다른 종류는 창의 이름표 그대로."""
    filler = {"source": "", "enabled": True, "editable": False, "state": "violated", "message": None, "overridden_by": None,
              "used_by": None, "text": ""}
    names = {"M2": "골조 완료", "B": "골조 공사"}

    def label(kind: str, params: dict, layer: str = "input") -> str:
        c = ConditionOut(**filler, id=f"x.{kind}", layer=layer, kind=kind, params=params)
        return condition_check.report_label(c, [], "준공 기한", names)
    assert label("milestone_by", {"activity_id": "M2", "date": "2027-03-22"}) == "M2 골조 완료 · 마일스톤 기한 2027.03.22"
    assert label("start_on", {"activity_id": "B", "date": "2027-03-05"}) == "B 골조 공사 · 시작 지정일 2027.03.05"
    assert label("milestone_by", {"activity_id": "Z9", "date": "2027-03-22"}) == "Z9 마일스톤 기한 2027.03.22"  # 없는 작업
    assert label("finish_by", {"date": "2027-04-09"}) == "준공 기한 2027.04.09"
