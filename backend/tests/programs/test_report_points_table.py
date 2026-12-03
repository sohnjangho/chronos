"""④ 관리 포인트(points_table): 줄 · 수 · 기준은 관리 포인트 창과 같은 읽기(points.service.view)의 값이다."""

from app.programs.points import service as points_service
from app.programs.reports import generator, learn_outline
from app.programs.reports.bindings import points_table
from tests import milestone_kit, report_kit

BASIS = {"tf_days": 3, "window_weeks": 3}


# 표 칸은 글이라 여유(일)는 str(tf) 로 견준다(지시서 시험의 int 비교는 칸 형식과 맞지 않았다)
async def test_rows_are_the_points_view(session):
    assert learn_outline.infer_binding("9. 중점 관리 공정") == ("table", "points_table")
    sid = milestone_kit.late(session)
    v = points_service.view(session, sid)
    blk = await report_kit.one(session, sid, "points_table")
    b = v["basis"]
    assert blk.lead.startswith(f"앞으로 {b['window_weeks']}주 안의 크리티컬·여유 {b['tf_days']}일 이하 작업 {len(v['points'])}개")
    rows = blk.tables[0].rows
    assert [(r[0], r[3], r[4]) for r in rows] == [(p["name"], str(p["tf"]), "크리티컬" if p["critical"] else "크리티컬 직전") for p in v["points"][:15]]
    assert [r[1] for r in rows] == [generator.format_date(p["es"], "YYYY.MM.DD") for p in v["points"][:15]]
    assert [r[2] for r in rows] == [generator.format_date(p["ef"], "YYYY.MM.DD") for p in v["points"][:15]]
    assert blk.tables[0].columns == ["작업", "시작", "종료", "여유(일)", "구분", "바뀜", "위험 메모"]
    report_kit.golden("points_table", blk)


def test_screen_api_and_block_agree(client, admin, session):
    sid = milestone_kit.late(session)
    api = client.get(f"/api/schedules/{sid}/points", headers=admin).json()
    blk = points_table.build(report_kit.sec("points_table"), report_kit.ctx(session, sid))
    assert api["points"], "시험 일정에 포인트가 있어야 한다"
    assert [r[0] for r in blk.tables[0].rows] == [p["name"] for p in api["points"]][:15]
    assert [r[3] for r in blk.tables[0].rows] == [str(p["tf"]) for p in api["points"]][:15]
    assert f"작업 {len(api['points'])}개" in blk.lead
    assert f"앞으로 {api['basis']['window_weeks']}주 안의" in blk.lead


def _fake(**over) -> dict:
    point = {"activity_id": "B", "name": "골조 공사", "critical": True, "tf": 0, "es": "2027-03-11", "ef": "2027-03-24"}
    return {"points": [point], "basis": BASIS, "diff": None, "risks": [], **over}


def test_changed_and_risk_cells(session, monkeypatch):
    fake = _fake(diff={"added": [], "tightened": [["B", 4, 0]], "became_critical": []},
                 risks=[{"activity_id": "B", "status": "ok", "line": "3월 지난 10년 강수일 평균 7.2일 · 기상청"}])
    monkeypatch.setattr(points_service, "view", lambda *a, **k: fake)
    blk = points_table.build(report_kit.sec("points_table"), report_kit.ctx(session, milestone_kit.late(session)))
    assert blk.tables[0].rows[0][5:] == ["여유 4→0", "3월 지난 10년 강수일 평균 7.2일 · 기상청"]
    assert blk.lead.endswith(" · 새로 생김 0 · 여유 줄어듦 1")


def test_new_count_is_added_plus_became_critical_and_marks_rows(session, monkeypatch):
    p2 = {"activity_id": "C", "name": "외장 공사", "critical": False, "tf": 2, "es": "2027-03-15", "ef": "2027-03-19"}
    fake = _fake(diff={"added": [p2], "tightened": [], "became_critical": ["B"]})
    fake["points"].append(p2)
    monkeypatch.setattr(points_service, "view", lambda *a, **k: fake)
    blk = points_table.build(report_kit.sec("points_table"), report_kit.ctx(session, 1))
    assert blk.lead.endswith(" · 새로 생김 2 · 여유 줄어듦 0")
    assert [r[5] for r in blk.tables[0].rows] == ["새로 생김", "새로 생김"]


def test_risk_memo_is_only_the_first_ok_line(session, monkeypatch):
    risks = [{"activity_id": "B", "status": "none", "line": "프로젝트 주소가 없어 날씨를 보지 않음"},
             {"activity_id": "B", "status": "skipped", "line": "건너뜀"},
             {"activity_id": "B", "status": "ok", "line": "첫 근거 줄"},
             {"activity_id": "B", "status": "ok", "line": "둘째 근거 줄"}]
    monkeypatch.setattr(points_service, "view", lambda *a, **k: _fake(risks=risks))
    blk = points_table.build(report_kit.sec("points_table"), report_kit.ctx(session, 1))
    assert blk.tables[0].rows[0][6] == "첫 근거 줄"
    monkeypatch.setattr(points_service, "view", lambda *a, **k: _fake(risks=risks[:2]))
    assert points_table.build(report_kit.sec("points_table"), report_kit.ctx(session, 1)).tables[0].rows[0][6] == ""


def test_rows_over_fifteen_are_cut_and_counted_but_the_lead_is_not(session, monkeypatch):
    many = [{"activity_id": f"A{i}", "name": f"작업 {i}", "critical": False, "tf": 1, "es": "2027-03-11", "ef": "2027-03-12"} for i in range(18)]
    monkeypatch.setattr(points_service, "view", lambda *a, **k: _fake(points=many))
    blk = points_table.build(report_kit.sec("points_table"), report_kit.ctx(session, 1))
    assert len(blk.tables[0].rows) == 15 and blk.tables[0].more == 3 and "작업 18개" in blk.lead


def test_no_points_is_one_line(session, monkeypatch):
    monkeypatch.setattr(points_service, "view", lambda *a, **k: {"points": [], "basis": BASIS, "diff": None, "risks": []})
    blk = points_table.build(report_kit.sec("points_table"), report_kit.ctx(session, 1))
    assert (blk.text, blk.lead, blk.tables) == ("앞으로 3주 안에 관리 포인트가 없습니다", "", [])


async def test_template_without_the_binding_reads_no_points(session, monkeypatch):
    calls = []
    real = points_service.view
    monkeypatch.setattr(points_service, "view", lambda *a, **k: calls.append(1) or real(*a, **k))
    await report_kit.one(session, milestone_kit.late(session), "plan_variance")
    assert calls == []


def _real_diff_schedule(session) -> int:
    """버전 1: A(3)→B(2) 주공정, C(3)·D(3) 여유 2(포인트), E(1) 여유 4(포인트 아님).
    버전 2: C 4일(여유 2→1 줄어듦) · D 5일(포인트였다가 주공정이 됨) · E 3일(새 포인트)."""

    from app.core.model import Relation
    from app.store.versions import save_new_version
    from tests.schedules import make, store, task

    def sched(**ods):
        acts = [task("A", 3), task("B", 2), task("C", 3), task("D", 3), task("E", 1)]
        return make([task(a.id, ods.get(a.id, a.od)) for a in acts], [Relation("A", "B")])
    sid = store(session, sched())
    save_new_version(session, sid, sched(C=4, D=5, E=3), [], by_kind="user", by_name="홍길동", note="고침", changes=[],
                     base_version=1, plan_change=False)
    return sid


def test_block_agrees_with_the_screen_card_on_a_real_diff(client, admin, session):
    sid = _real_diff_schedule(session)
    api = client.get(f"/api/schedules/{sid}/points", headers=admin).json()
    d = api["diff"]
    assert d["added"] and d["became_critical"] and d["tightened"], "시험 일정은 세 갈래의 바뀜을 모두 가져야 한다"
    blk = points_table.build(report_kit.sec("points_table"), report_kit.ctx(session, sid))
    card = api["card"]
    new_ids = {p["activity_id"] for p in card["new"]}
    tight = {t["activity_id"]: (t["before_tf"], t["tf"]) for t in card["tightened"]}
    assert new_ids == {p["activity_id"] for p in d["added"]} | set(d["became_critical"])
    fmt = lambda s: generator.format_date(s, "YYYY.MM.DD")
    expected = [[p["name"], fmt(p["es"]), fmt(p["ef"]), str(p["tf"]), "크리티컬" if p["critical"] else "크리티컬 직전",
                 "새로 생김" if p["activity_id"] in new_ids else f"여유 {tight[p['activity_id']][0]}→{tight[p['activity_id']][1]}"
                 if p["activity_id"] in tight else "", ""] for p in api["points"]]
    assert blk.tables[0].rows == expected
    assert blk.lead.endswith(f" · 새로 생김 {len(card['new'])} · 여유 줄어듦 {len(card['tightened'])}")
    assert len(card["new"]) == len(d["added"]) + len(d["became_critical"]) > len(d["added"])  # added 만 세면 달라진다


# ── 「새로 생김」·「여유 줄어듦」은 카드 모듈의 같은 함수(card.changed_ids)에서 ─────────────────────
def test_card_changed_ids_is_the_card_rule():
    """새 포인트 = (added ∪ became_critical) 가운데 지금 포인트인 것 · 여유 줄어듦 = 새 포인트가 아니고 지금 포인트인 것(diff 차례)."""
    from app.points import card
    assert card.changed_ids(["E"], ["D", "X"], ["C", "D", "Z"], {"C", "D", "E"}) == ({"D", "E"}, ["C"])


def test_block_takes_the_sets_from_the_card_module(session, monkeypatch):
    from app.points import card
    seen, real = [], card.changed_ids
    monkeypatch.setattr(card, "changed_ids", lambda *a: seen.append(a) or real(*a))
    p2 = {"activity_id": "C", "name": "외장 공사", "critical": False, "tf": 2, "es": "2027-03-15", "ef": "2027-03-19"}
    fake = _fake(diff={"added": [p2], "tightened": [["B", 4, 0]], "became_critical": []})
    fake["points"].append(p2)
    monkeypatch.setattr(points_service, "view", lambda *a, **k: fake)
    blk = points_table.build(report_kit.sec("points_table"), report_kit.ctx(session, 1))
    assert len(seen) == 1 and blk.lead.endswith(" · 새로 생김 1 · 여유 줄어듦 1")


def test_lead_counts_all_new_points_not_only_the_cards_first_max_new(client, admin, session):
    """카드는 새 포인트를 points_max_new 개까지 싣고 나머지는 「외 n」(more) — 보고서 lead 는 자르기 전 전체 수다."""
    from app.store.settings import set_points_config
    set_points_config(session, {"max_new": 1})
    sid = _real_diff_schedule(session)
    card = client.get(f"/api/schedules/{sid}/points", headers=admin).json()["card"]
    assert (len(card["new"]), card["more"]) == (1, 1)
    blk = points_table.build(report_kit.sec("points_table"), report_kit.ctx(session, sid))
    assert blk.lead.endswith(f" · 새로 생김 {len(card['new']) + card['more']} · 여유 줄어듦 {len(card['tightened'])}")
    assert " · 새로 생김 2 · " in blk.lead
