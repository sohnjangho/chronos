"""⑤ 조건 점검(condition_check): 수와 줄은 조건 창과 같은 읽기(conditions.service.get_conditions)의 값이다.
조건 읽기에는 사용자가 필요하다 — 만들기 · [다시 만들기] · 에이전트 도구(report.generate) 모두 사용자를 맥락(Ctx)까지 넘긴다."""

from dataclasses import replace

from app.programs.conditions import service as conditions_service
from app.programs.conditions.schemas import LayersOut, SummaryOut
from app.programs.reports import learn_outline
from app.programs.reports import service as reports_service
from app.programs.reports.bindings import condition_check
from app.programs.reports.bindings.context import Ctx
from app.tools.context import ToolContext
from app.tools.registry import call, load_all
from tests import milestone_kit, report_kit, report_samples

SEC = {"id": "c1", "heading": "조건 점검", "block_kind": "table", "data_binding": "condition_check"}
NO_USER = "자료를 읽지 못했습니다 — 보고서를 만든 사람을 알 수 없어 조건을 읽지 못했습니다"


def _expected_rows(out) -> list[list[str]]:
    """조건 창의 겹(base → domain → mine → input)에서 어김 줄 먼저, 그다음 점검하지 않음 줄 — 글은 창의 글 그대로."""
    layers = [out.layers.base, out.layers.domain, out.layers.mine, out.layers.input]
    return [[word, c.text, c.message] for state, word in (("violated", "어김"), ("uncheckable", "점검하지 않음"))
            for layer in layers for c in layer if c.state == state]


async def test_summary_and_rows_are_the_conditions_reading(session):
    assert learn_outline.infer_binding("7. 계약 조건 준수 여부") == ("table", "condition_check")
    sid, user = milestone_kit.late(session), report_samples.admin_of(session)
    out = conditions_service.get_conditions(session, sid, user)
    blk = await report_kit.one(session, sid, "condition_check", user=user)
    s = out.summary
    assert blk.lead == f"조건 {s.passed + s.violated + s.uncheckable}개 — 지킴 {s.passed} · 어김 {s.violated} · 점검하지 않음 {s.uncheckable}"
    t = blk.tables[0]
    assert t.columns == ["구분", "조건", "내용"] and t.more == 0
    rows = t.rows
    assert s.violated >= 1 and [r[0] for r in rows][: s.violated] == ["어김"] * s.violated
    assert rows == _expected_rows(out)                                              # 창과 같은 줄 · 같은 글
    # M2 의 기한 조건(어김): ① 이 등록되기 전에는 점검 글 그대로(R-7 — 「— (… 표 참조)」는 Task 7)
    m2 = next(c for c in out.layers.input if c.id == "in.milestone_by.M2")
    assert m2.state == "violated" and ["어김", m2.text, m2.message] in rows
    report_kit.golden("condition_check", blk)


def test_nothing_broken_is_the_sentence_only_and_no_conditions_is_one_line(session, monkeypatch):
    c = report_kit.ctx(session, milestone_kit.late(session), user=report_samples.admin_of(session)); out = c.conditions()
    empty = LayersOut(base=[], domain=[], mine=[], input=[])
    monkeypatch.setattr(Ctx, "conditions", lambda self: out.model_copy(update={"layers": empty, "summary": SummaryOut(passed=3, violated=0, uncheckable=0)}))
    blk = condition_check.build(report_kit.sec("condition_check"), c)
    assert (blk.lead, blk.tables, blk.text) == ("조건 3개 — 지킴 3 · 어김 0 · 점검하지 않음 0", [], "")
    monkeypatch.setattr(Ctx, "conditions", lambda self: out.model_copy(update={"layers": empty, "summary": SummaryOut(passed=0, violated=0, uncheckable=0)}))
    blk = condition_check.build(report_kit.sec("condition_check"), c)
    assert (blk.lead, blk.tables, blk.text) == ("", [], "이 일정에는 조건이 없습니다")


def test_rows_over_twelve_are_cut_and_counted_but_the_lead_is_not(session, monkeypatch):
    c = report_kit.ctx(session, milestone_kit.late(session), user=report_samples.admin_of(session)); out = c.conditions()
    m2 = next(x for x in out.layers.input if x.state == "violated")
    many = [m2.model_copy(update={"id": f"v{i}", "text": f"조건 {i}"}) for i in range(15)]
    big = out.model_copy(update={"layers": LayersOut(base=[], domain=[], mine=[], input=many),
                                 "summary": SummaryOut(passed=1, violated=15, uncheckable=0)})
    monkeypatch.setattr(Ctx, "conditions", lambda self: big)
    blk = condition_check.build(report_kit.sec("condition_check"), c)
    assert blk.lead == "조건 16개 — 지킴 1 · 어김 15 · 점검하지 않음 0"
    assert [r[1] for r in blk.tables[0].rows] == [f"조건 {i}" for i in range(12)] and blk.tables[0].more == 3


def test_broken_rows_come_first_whatever_their_layer(session, monkeypatch):
    c = report_kit.ctx(session, milestone_kit.late(session), user=report_samples.admin_of(session)); out = c.conditions()
    m2 = next(x for x in out.layers.input if x.state == "violated")
    skipped = m2.model_copy(update={"id": "b.x", "layer": "base", "state": "uncheckable", "text": "말 조건", "message": "생성할 때 지침으로만 씁니다."})
    mixed = out.model_copy(update={"layers": LayersOut(base=[skipped], domain=[], mine=[], input=[m2]),
                                   "summary": SummaryOut(passed=0, violated=1, uncheckable=1)})
    monkeypatch.setattr(Ctx, "conditions", lambda self: mixed)
    rows = condition_check.build(report_kit.sec("condition_check"), c).tables[0].rows
    assert rows == [["어김", m2.text, m2.message], ["점검하지 않음", "말 조건", "생성할 때 지침으로만 씁니다."]]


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
    assert seen == ["admin"] and blk["text"] == "" and blk["lead"].startswith("조건 ")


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
    assert all(b["text"] == "" and b["lead"].startswith("조건 ") for b in blocks)
