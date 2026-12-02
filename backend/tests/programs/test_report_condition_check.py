"""⑤ 조건 점검(condition_check): 수와 줄은 조건 창과 같은 읽기(conditions.service.get_conditions)의 값이다.
조건 읽기에는 사용자가 필요하다 — 만들기 · [다시 만들기] · 에이전트 도구(report.generate) 모두 사용자를 맥락(Ctx)까지 넘긴다."""

import json
from dataclasses import replace

import pytest

from app.programs.conditions import service as conditions_service
from app.programs.conditions.schemas import (
    ConditionOut,
    LayersOut,
    ResourceOut,
    SummaryOut,
)
from app.programs.reports import learn_outline, registry, schemas
from app.programs.reports import service as reports_service
from app.programs.reports.bindings import condition_check
from app.programs.reports.bindings.context import Ctx
from app.tools.context import ToolContext
from app.tools.registry import call, load_all
from tests import milestone_kit, report_kit, report_samples

SEC = {"id": "c1", "heading": "조건 점검", "block_kind": "table", "data_binding": "condition_check"}
NO_USER = "자료를 읽지 못했습니다 — 보고서를 만든 사람을 알 수 없어 조건을 읽지 못했습니다"
DATED = ("finish_by", "milestone_by", "start_on")  # 날짜 조건 — 「내용」은 ① 표를 가리킨다(R-7 · A4: 일수를 ① 과 다르게 세는 글을 싣지 않는다)


def _ref() -> str:
    return f"— ({registry.spec_of('promise_table').label} 표 참조)"
COND_LABELS = report_kit.ROOT / "frontend/src/shared/reports/__fixtures__/cond_labels.json"  # 화면 시험(sameText.test.ts)도 읽는다


def _expected_rows(out) -> list[list[str]]:
    """조건 창의 겹(base → domain → mine → input)에서 위반 줄 먼저, 그다음 자동 점검 안 됨 줄 — 낱말 · 이름표 · 글은 창의 것
    (날짜 조건의 글만 ① 표 참조 — Task 7, R-7)."""
    layers = [out.layers.base, out.layers.domain, out.layers.mine, out.layers.input]
    return [[word, condition_check.cond_label(c, out.resources, out.deadline_label), _ref() if c.kind in DATED else c.message]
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
    assert rows == _expected_rows(out)                                              # 창과 같은 줄 · 같은 글
    # M2 의 기한 조건(위반): 「조건」 칸은 창의 이름표, 내용은 ① 이 등록된 뒤(Task 7) ① 표를 가리킨다(R-7 · A4)
    m2 = next(c for c in out.layers.input if c.id == "in.milestone_by.M2")
    # 위젯 병합 뒤 창의 이름표가 「M2 마일스톤 기한 …」(옛 「M2 기한 …」)
    assert m2.state == "violated" and ["위반", "M2 마일스톤 기한 2027.03.22", "— (마일스톤 추적 표 참조)"] in rows
    assert _ref() == "— (마일스톤 추적 표 참조)"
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
    # Task 7(R-7): 날짜 조건(M2)의 내용은 ① 표 참조
    assert rows == [["위반", "M2 마일스톤 기한 2027.03.22", _ref()], ["자동 점검 안 됨", "말 조건", "생성할 때 지침으로만 씁니다."]]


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


@pytest.mark.parametrize("kind", DATED)
def test_dated_conditions_point_to_the_milestone_table_and_others_keep_the_message(session, monkeypatch, kind):
    """R-7 · A4: 날짜 조건(finish_by · milestone_by · start_on)의 내용은 ① 표를 가리킨다 — 다른 종류는 창의 점검 글 그대로."""
    c = report_kit.ctx(session, milestone_kit.late(session), user=report_samples.admin_of(session)); out = c.conditions()
    m2 = next(x for x in out.layers.input if x.state == "violated")
    dated = m2.model_copy(update={"id": "d", "kind": kind})
    other = m2.model_copy(update={"id": "o", "kind": "max_duration", "params": {"days": 5}, "message": "길이가 깁니다."})
    monkeypatch.setattr(Ctx, "conditions", lambda self: out.model_copy(update={
        "layers": LayersOut(base=[], domain=[], mine=[], input=[dated, other]), "summary": SummaryOut(passed=0, violated=2, uncheckable=0)}))
    rows = condition_check.build(report_kit.sec("condition_check"), c).tables[0].rows
    assert [r[2] for r in rows] == ["— (마일스톤 추적 표 참조)", "길이가 깁니다."]
