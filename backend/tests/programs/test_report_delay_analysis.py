"""⑥ 지연 분석과 만회안 효과(delay_analysis): 지연 기록 창과 같은 묶음(store.delays.report)의 사건별 몫 · 합과,
비교판 요약 표와 같은 함수(scenarios.compare.summary)의 안마다 당김 효과. 새 계산 없음 — 고르고 자르고 글로 바꾸기만.
"""

import re
from dataclasses import replace
from datetime import date
from pathlib import Path

import pytest
from sqlalchemy import event, select

from app.errors import ApiError
from app.programs.reports import bindings, fmt, learn_outline, registry
from app.programs.reports.bindings import delay_analysis
from app.programs.scenarios import compare
from app.store import delays as delays_store
from app.store import scenarios
from app.store.schedules import load
from app.store.tables import User
from app.tools.context import ToolContext
from app.tools.registry import call
from tests import milestone_kit, report_kit

FORMAT_TS = Path(__file__).resolve().parents[3] / "frontend/src/programs/delays/format.ts"


@pytest.fixture(autouse=True)
def fake_llm(monkeypatch):
    monkeypatch.setenv("CHRONOS_FAKE_LLM", "1")


def _event(session, sid: int, act: str, days: int, cause: str, day: date, *, resp: str = "undecided",
           status: str = "open") -> int:
    row = delays_store.create(session, schedule_id=sid, activity_id=act, start_date=day, days=days, cause=cause,
                              responsibility=resp, daily_cost=None, evidence="", source="user", created_by="시험",
                              status=status)
    session.commit()
    return row.id


def _copy(session, sid: int, name: str, **ods) -> int:
    """만약에 복사본(source agent) — 지금 버전에서 작업 기간(od)만 바꾼 것. 당김 효과는 비교판이 읽을 때 copy_accel 로 센다."""
    schedule, conditions, n = load(session, sid)
    changed = replace(schedule, activities=tuple(replace(a, od=ods[a.id]) if a.id in ods else a for a in schedule.activities))
    row = scenarios.create(session, schedule_id=sid, base_version=n, name=name, source="agent", schedule=changed,
                           conditions=conditions, created_by="시험")
    session.commit()
    return row.id


def _plan_rows(sides: list[dict], ctx, delayed: dict[str, int] | None = None) -> list[list[str]]:
    """비교판 요약의 안(새것부터)에서 기대 줄 — 당김 효과가 있거나 셀 수 없는 까닭이 있는 복사본만.
    delayed = ref → 그 안이 넣고 뜬 열린 지연 수(저장된 delay_event_ids, 없으면 0)."""
    out = []
    for s in sides:
        if not s["ref"].startswith("s:") or not (s["accel"] or s["accel_reason"]):
            continue
        a = s["accel"]
        stale = " · 기준 일정이 바뀌었습니다" if s["stale"] and s["status"] == "open" else ""
        k = (delayed or {}).get(s["ref"], 0)
        base = f"v{s['version']}에 열린 지연 {k}건을 넣고 뜬 안" if k else f"v{s['version']}에서 뜬 안"
        out.append([f"{s['label']}\n{base}{stale}",
                    str(a["pulled_days"]) if a else "—",
                    f"{a['pulled_days']}일 중 {a['finish_gain']}일" if a else s["accel_reason"],
                    ctx.day(s["finish"]),
                    " → ".join(c["name"] or c["activity_id"] for c in a["next_chain"]) if a and a["next_chain"] else "—",
                    {"open": "검토 중", "submitted": "승인 대기"}[s["status"]]])
    return out


# 책임 차례(발주처 · 불가항력 · 수행사 · 미정)는 지연 기록 창 그대로, ours 의 글만 문서 독자(발주처)를 위해 「수행사」(고침 1 I-1 · 일반 일정 용어).
# lead 의 책임별 합은 무엇의 합인지 말한다 — 창 KPI 「책임별 준공 영향」(근무일)(고침 1 m-3).
# 칸은 글(schemas.Cell)이라 지시서의 수 2 · absorbed · finish_delta 는 창의 표 글(「2」 · 「0」 · 「+2」)로 견준다.
async def test_totals_and_rows_are_the_delay_report(session):
    assert learn_outline.infer_binding("6. 지연 분석 및 만회 대책") == ("table", "delay_analysis")
    assert learn_outline.infer_binding("지연 현황") == ("table", "delay_table")  # 옛 표는 옛 낱말로 그대로
    sid = milestone_kit.late(session)
    milestone_kit.delay(session, sid, "B", 2, "자재 반입 지연", date(2027, 3, 11), status="open")
    rep = delays_store.report(session, sid)
    session.commit()
    blk = await report_kit.one(session, sid, "delay_analysis")
    t = rep["totals"]
    ev = rep["events"][0]
    # 전체 검토 I-4 · R-42 ④: 열린 지연은 아직 일정에 없다 — 「밀었고」(과거) 대신 「넣으면 … 밀립니다(아직 반영 전)」
    assert blk.lead == (f"기록된 지연 1건 — 열린 지연 1건을 지금 일정(v2)에 넣으면 완료일이 {t['finish_impact']}일 밀립니다"
                        f"(아직 반영 전 · 완료일 {fmt.format_date(rep['finish']['with_open'], 'YYYY.MM.DD')} · 여유 흡수 {t['absorbed']}일 · "
                        f"책임별 근무일: 발주처 0 · 불가항력 0 · 수행사 0 · 미정 {t['by_responsibility']['undecided']})")
    first, plans = blk.tables
    assert (first.caption, first.columns) == ("지연별 영향", delay_analysis.DELAY_COLUMNS)
    assert first.rows == [["골조 공사", "자재 반입 지연", "2", str(ev["impact"]["absorbed"]),
                           fmt.signed_number(ev["impact"]["finish_delta"]), "미정", "열림"]]
    assert first.note == "열린 지연의 몫은 지금 일정(v2)에 넣어 본 값입니다"
    assert (plans.caption, plans.columns) == ("만회안 효과", delay_analysis.PLAN_COLUMNS)
    assert (plans.rows, plans.note) == ([], "만회안이 없습니다")
    report_kit.golden("delay_analysis", blk)


async def test_values_are_the_delay_windows(client, admin, session):
    """지연 기록 창(GET …/delays)이 보이는 합 · 사건과 같다 — 준공 영향 큰 순, 넣지 못한 사건 다음, 분석 전은 맨 뒤."""
    sid = milestone_kit.late(session)
    _event(session, sid, "C", 3, "설계 변경", date(2027, 3, 25), resp="owner")
    _event(session, sid, "B", 1, "강풍", date(2027, 3, 12), resp="force")
    _event(session, sid, "M2", 2, "마일스톤에 적음", date(2027, 3, 20), resp="ours")  # 넣을 수 없음(applied False)
    _event(session, sid, "A", 1, "옛 사건", date(2027, 3, 2), resp="ours", status="reflected")  # 분석 전(영향 없음)
    win = client.get(f"/api/schedules/{sid}/delays", headers=admin).json()
    session.expire_all()
    blk = await report_kit.one(session, sid, "delay_analysis")
    t, f = win["totals"], win["finish"]
    by = t["by_responsibility"]
    # I-4 · R-42 ④: 반영됨 · 분석 없음 사건은 열린 지연의 합에 들지 않고 따로 「반영됨 1건 … (분석 없음)」
    assert blk.lead == (f"기록된 지연 4건 — 열린 지연 {t['open_count']}건을 지금 일정(v{win['version']})에 넣으면 완료일이 "
                        f"{t['finish_impact']}일 밀립니다(아직 반영 전 · 완료일 {fmt.format_date(f['with_open'], 'YYYY.MM.DD')} · "
                        f"여유 흡수 {t['absorbed']}일 · 책임별 근무일: 발주처 {by['owner']} · 불가항력 {by['force']} · "
                        f"수행사 {by['ours']} · 미정 {by['undecided']}) · 반영됨 1건은 지금 일정에 들어 있습니다(분석 없음)")
    events = {e["cause"]: e for e in win["events"]}
    applied = sorted((e for e in win["events"] if e["impact"] and e["impact"]["applied"]),
                     key=lambda e: e["impact"]["finish_delta"], reverse=True)
    resp = {"owner": "발주처", "force": "불가항력", "ours": "수행사", "undecided": "미정"}
    want = [[e["activity_name"], e["cause"], str(e["days"]), str(e["impact"]["absorbed"]),
             fmt.signed_number(e["impact"]["finish_delta"]), resp[e["responsibility"]], "열림"] for e in applied]
    want += [["골조 완료", "마일스톤에 적음", "2", "—", "—", "수행사", "열림"],
             ["기초 공사", "옛 사건", "1", "—", "분석 전", "수행사", "반영됨"]]
    assert blk.tables[0].rows == want
    assert events["마일스톤에 적음"]["impact"]["applied"] is False and events["옛 사건"]["impact"] is None
    assert len(applied) == 2  # 넣은 사건 둘이 준공 영향 큰 순으로 앞에
    # 반영된 사건은 분석이 없으니 note 에는 열린 지연의 기준만
    assert blk.tables[0].note == f"열린 지연의 몫은 지금 일정(v{win['version']})에 넣어 본 값입니다"


async def test_reflected_delay_keeps_its_analysis_and_says_so(session):
    """반영된 사건은 반영 전 마지막 분석의 몫을 그대로 싣고(창과 같다), 상태는 창처럼 「반영됨 v{n}」."""
    sid = milestone_kit.late(session)
    eid = _event(session, sid, "B", 2, "자재 반입 지연", date(2027, 3, 11))
    delays_store.report(session, sid)  # 열린 동안 분석
    delays_store.mark_reflected(session, [eid], 3)
    session.commit()
    rep = delays_store.report(session, sid)
    session.commit()
    blk = await report_kit.one(session, sid, "delay_analysis")
    ev = rep["events"][0]
    assert blk.tables[0].rows == [["골조 공사", "자재 반입 지연", "2", str(ev["impact"]["absorbed"]),
                                   fmt.signed_number(ev["impact"]["finish_delta"]), "미정", "반영됨 v3"]]
    assert blk.tables[0].note == "반영된 지연의 몫은 반영 전 마지막 분석 값입니다"
    fd = max(0, ev["impact"]["finish_delta"])  # I-4: 열린 지연이 없으면 「넣으면」 글이 없고, 반영된 몫은 반영 전 분석 값이라 밝힌다
    assert blk.lead == (f"기록된 지연 1건 — 열린 지연은 없습니다 · 반영됨 1건은 지금 일정에 들어 있습니다(반영 전 분석의 완료일 영향 "
                        f"{fd}일 · 책임별 근무일: 발주처 0 · 불가항력 0 · 수행사 0 · 미정 {fd})")


async def test_open_and_reflected_shares_are_not_added(session):
    """I-4 · R-42 ④: 열린 지연(넣어 본 값)과 반영된 지연(이미 지금 일정에 듦)의 준공 영향을 한 수로 더하지 않는다."""
    sid = milestone_kit.late(session)
    done = _event(session, sid, "A", 3, "비로 타설 중지", date(2027, 3, 2), resp="force")
    delays_store.report(session, sid)
    delays_store.mark_reflected(session, [done], 3)
    session.commit()
    _event(session, sid, "B", 2, "자재 반입 지연", date(2027, 3, 11), resp="ours")
    rep = delays_store.report(session, sid)
    session.commit()
    blk = await report_kit.one(session, sid, "delay_analysis")
    ev = {e["status"]: e for e in rep["events"]}
    m, x = (max(0, ev[k]["impact"]["finish_delta"]) for k in ("open", "reflected"))
    assert f"열린 지연 1건을 지금 일정(v{rep['version']})에 넣으면 완료일이 {m}일 밀립니다(아직 반영 전" in blk.lead
    assert f"수행사 {m} · 미정 0) · 반영됨 1건은 지금 일정에 들어 있습니다(반영 전 분석의 완료일 영향 {x}일 · " in blk.lead
    assert blk.lead.endswith(f"발주처 0 · 불가항력 {x} · 수행사 0 · 미정 0)")


def test_responsibility_words_are_the_delay_windows():
    """책임 글과 차례는 지연 기록 창의 RESPONSIBILITIES(frontend programs/delays/format.ts) 그대로 — 그 파일을 읽어 견준다."""
    body = re.search(r"RESPONSIBILITIES[^=]*=\s*\[(.*?)\];", FORMAT_TS.read_text(encoding="utf-8"), re.DOTALL)[1]
    screen = dict(re.findall(r"key: '(\w+)', label: '([^']*)'", body))
    # 예외 하나: 창의 「우리」는 수행사 자기 도구의 화면 글 — 발주처가 읽는 보고서에서는 누구인지 모호해 「수행사」
    # (고침 1 I-1 · 일반 일정 용어: 프로젝트 칸 「발주처·수행사」와 같은 말)
    screen["ours"] = "수행사"
    assert list(delay_analysis.RESP.items()) == list(screen.items())


async def test_plans_are_the_compare_summary_sides(client, admin, session):
    sid = milestone_kit.late(session)
    _event(session, sid, "B", 2, "자재 반입 지연", date(2027, 3, 11))
    _copy(session, sid, "골조 2일 줄임", B=8)
    _copy(session, sid, "그대로", B=10)  # 당김 없음 — 표에 없다
    _copy(session, sid, "섞음", B=8, C=7)  # 셀 수 없음 — 까닭 글
    sent = _copy(session, sid, "마감 1일 줄임", C=4)
    scenarios.set_status(session, scenarios.get(session, sent), "submitted")
    session.commit()
    sides = client.get(f"/api/schedules/{sid}/compare/summary", headers=admin).json()["sides"]
    assert sides == compare.summary(session, sid)["sides"]  # 비교판 창의 요약 표가 부르는 그 함수
    blk = await report_kit.one(session, sid, "delay_analysis")
    plans = blk.tables[1]
    want = _plan_rows(sides, report_kit.ctx(session, sid))
    assert [r[0].split("\n")[0] for r in plans.rows] == ["마감 1일 줄임", "섞음", "골조 2일 줄임"]  # 새것부터 · 「그대로」 없음
    assert plans.rows == want and (plans.more, plans.note) == (0, "")
    assert plans.rows[1][1:3] == ["—", "여러 가지를 함께 바꿔 당김 효과를 따로 셀 수 없습니다"]
    assert plans.rows[0][5] == "승인 대기" and plans.rows[2][5] == "검토 중"


async def test_shortening_option_names_the_open_delays_it_was_made_on(session):
    """만회안(make_shortening — 열린 지연을 넣은 일정에서 뜬다, include_open_delays 기본 참)과 만약에 복사본(지금 버전에서 뜬다)은
    기준이 다르다 — 안 칸이 저장된 delay_event_ids 로 그 기준을 말한다(고침 1 I-2, R-29)."""
    sid = milestone_kit.late(session)
    eid = _event(session, sid, "B", 2, "자재 반입 지연", date(2027, 3, 11))
    admin = session.scalars(select(User).where(User.login_id == "admin")).one()
    r = await call("shorten.make", {}, ToolContext(session=session, user=admin, schedule_id=sid, emit=lambda e: None))
    assert r.ok, r.error
    session.commit()
    made = [scenarios.get(session, o["scenario_id"]) for o in r.output["options"]]
    assert made and all(m.source == "shorten" and m.delay_event_ids == [eid] for m in made)
    _copy(session, sid, "골조 2일 줄임", B=8)
    sides = compare.summary(session, sid)["sides"]
    blk = await report_kit.one(session, sid, "delay_analysis")
    delayed = {f"s:{m.id}": len(m.delay_event_ids) for m in made}
    assert blk.tables[1].rows == _plan_rows(sides, report_kit.ctx(session, sid), delayed)[:delay_analysis.CAP_PLANS]
    bases = [r[0].split("\n")[1] for r in blk.tables[1].rows]
    assert bases[0] == "v2에서 뜬 안" and set(bases[1:]) == {"v2에 열린 지연 1건을 넣고 뜬 안"}  # 만약에 복사본이 새것


async def test_too_many_open_plans_are_not_compared(session, monkeypatch):
    """열린 안이 문턱(MAX_OPEN_PLANS)을 넘으면 비교판 요약을 부르지 않는다(안마다 CPM · 자원 맞춤이 돈다) — 표 1 은 그대로."""
    sid = milestone_kit.late(session)
    _event(session, sid, "B", 2, "자재 반입 지연", date(2027, 3, 11))
    _copy(session, sid, "첫 안", B=8)
    _copy(session, sid, "둘째 안", C=4)
    calls, real = [], compare.summary
    monkeypatch.setattr(compare, "summary", lambda *a: calls.append(a) or real(*a))
    monkeypatch.setattr(delay_analysis, "MAX_OPEN_PLANS", 1)
    blk = await report_kit.one(session, sid, "delay_analysis")
    assert calls == [] and blk.tables[0].rows
    assert (blk.tables[1].rows, blk.tables[1].note) == ([], "열린 안이 2개라 이 보고서에서는 견주지 않았습니다 — 비교판에서 보십시오")
    monkeypatch.setattr(delay_analysis, "MAX_OPEN_PLANS", 2)  # 문턱과 같으면 견준다
    blk = await report_kit.one(session, sid, "delay_analysis")
    assert len(calls) == 1 and len(blk.tables[1].rows) == 2


async def test_plan_made_on_an_older_version_says_the_base_changed(session):
    sid = milestone_kit.late(session)
    _event(session, sid, "B", 2, "자재 반입 지연", date(2027, 3, 11))
    _copy(session, sid, "골조 2일 줄임", B=8)
    milestone_kit.save_now(session, sid, load(session, sid)[0], load(session, sid)[1])  # v3 — 복사본은 v2 에서 뜬 것
    session.commit()
    blk = await report_kit.one(session, sid, "delay_analysis")
    assert blk.tables[1].rows[0][0] == "골조 2일 줄임\nv2에서 뜬 안 · 기준 일정이 바뀌었습니다"


async def test_caps_keep_the_newest_and_count_the_rest(session, monkeypatch):
    sid = milestone_kit.late(session)
    _event(session, sid, "B", 2, "자재 반입 지연", date(2027, 3, 11))
    _event(session, sid, "C", 1, "강풍", date(2027, 3, 25))
    _copy(session, sid, "첫 안", B=8)
    _copy(session, sid, "둘째 안", C=4)
    monkeypatch.setattr(delay_analysis, "CAP_DELAYS", 1)
    monkeypatch.setattr(delay_analysis, "CAP_PLANS", 1)
    blk = await report_kit.one(session, sid, "delay_analysis")
    first, plans = blk.tables
    assert (len(first.rows), first.more) == (1, 1) and blk.lead.startswith("기록된 지연 2건 — 열린 지연 2건")  # lead 의 수는 자르기 전(I-4 로 글 꼴만 바뀜)
    assert ([r[0].split("\n")[0] for r in plans.rows], plans.more) == (["둘째 안"], 1)


async def test_uncomputable_scenario_keeps_the_delay_table(session, monkeypatch):
    sid = milestone_kit.late(session)
    _event(session, sid, "B", 2, "자재 반입 지연", date(2027, 3, 11))
    monkeypatch.setattr(compare, "summary",
                        lambda *a: (_ for _ in ()).throw(ApiError(422, "schedule_invalid", "계산할 수 없습니다.")))
    blk = await report_kit.one(session, sid, "delay_analysis")
    assert blk.tables[0].rows and blk.tables[1].rows == [] and blk.tables[1].note == "안을 계산할 수 없어 싣지 못했습니다"


async def test_other_compare_errors_fail_the_block(session, monkeypatch):
    """422 가 아닌 비교판 오류(404 등)는 틀의 「자료를 읽지 못했습니다 — {까닭}」 — 표 하나만 비우지 않는다."""
    sid = milestone_kit.late(session)
    _event(session, sid, "B", 2, "자재 반입 지연", date(2027, 3, 11))
    monkeypatch.setattr(compare, "summary",
                        lambda *a: (_ for _ in ()).throw(ApiError(404, "not_found", "일정을 찾을 수 없습니다.")))
    blk = await report_kit.one(session, sid, "delay_analysis")
    assert (blk.text, blk.tables) == ("자료를 읽지 못했습니다 — 일정을 찾을 수 없습니다.", [])


async def test_no_delays_is_one_line_and_reads_no_scenarios(session, monkeypatch):
    monkeypatch.setattr(compare, "summary", lambda *a: 1 / 0)
    blk = await report_kit.one(session, milestone_kit.late(session), "delay_analysis")
    assert (blk.text, blk.tables, blk.lead) == ("기록된 지연이 없습니다", [], "")


def test_two_sections_read_the_summary_once(session, monkeypatch):
    sid = milestone_kit.late(session)
    _event(session, sid, "B", 2, "자재 반입 지연", date(2027, 3, 11))
    calls, real = [], compare.summary
    monkeypatch.setattr(compare, "summary", lambda *a: calls.append(a) or real(*a))
    c = report_kit.ctx(session, sid)
    secs = [report_kit.sec("delay_analysis", id="a"), report_kit.sec("delay_analysis", id="b")]
    built = bindings.build_all(secs, c)
    assert len(calls) == 1 and built[0].tables == built[1].tables


def test_building_writes_nothing(session):
    sid = milestone_kit.late(session)
    _event(session, sid, "B", 2, "자재 반입 지연", date(2027, 3, 11))
    _copy(session, sid, "골조 2일 줄임", B=8)  # 만약에 복사본 — 비교판이 읽을 때 당김 효과를 센다(copy_accel)
    c = report_kit.ctx(session, sid)
    c.progress(), c.delays()  # 생성기가 먼저 읽는 것(지연 묶음의 refresh 쓰기는 생성기의 commit 앞) — 이 블록이 더 하는 것만 본다
    session.commit()
    writes = []

    def spy(conn, cursor, statement, *a):
        if statement.lstrip().split()[0].upper() in {"INSERT", "UPDATE", "DELETE", "REPLACE"}:
            writes.append(statement)
    engine = session.get_bind()
    event.listen(engine, "before_cursor_execute", spy)
    try:
        blk = delay_analysis.build(report_kit.sec("delay_analysis"), c)
    finally:
        event.remove(engine, "before_cursor_execute", spy)
    assert blk.tables[1].rows and writes == []
    assert not (session.new or session.dirty or session.deleted)


async def test_template_without_the_binding_reads_nothing_new(session, monkeypatch):
    calls = []
    monkeypatch.setattr(compare, "summary", lambda *a: calls.append("summary") or {"sides": []})
    sid = milestone_kit.late(session)
    _event(session, sid, "B", 2, "자재 반입 지연", date(2027, 3, 11))
    await report_kit.one(session, sid, "plan_variance", kind="kpi")
    assert calls == []
    await report_kit.one(session, sid, "delay_analysis")  # 같은 가짜가 이 블록에서는 불린다(시험이 실패할 수 있다)
    assert calls == ["summary"]


def test_registry_entry():
    s = registry.spec_of("delay_analysis")
    assert (s.label, s.group, s.kind, s.half, s.window) == ("지연 분석과 만회안 효과", "지연·만회", "table", False, "delays")
    # Task 28(R-37): 「영향분석」 → 「지연영향분석」(「리스크 영향 분석」 · 환경 영향 분석까지 가져갔다)
    assert s.words == ("지연분석", "지연영향분석", "귀책", "만회효과", "만회대책")
    # Task 28(R-37): 한 줄 설명이 무엇을 보이지 않는지까지 말한다 — 앞머리는 그대로, 전체 글은 test_report_learn_bindings 가 본다
    assert s.hint.startswith("지연별 여유 흡수·완료일 영향·책임별 합과 만회안마다 당김이 완료일에 반영되는 정도")


@pytest.mark.parametrize("heading", ["9. 지연 분석 및 만회 대책", "지연 영향 분석", "귀책 현황", "만회 효과", "지연 현황 및 만회 대책"])
def test_learning_words(heading):
    assert learn_outline.infer_binding(heading) == ("table", "delay_analysis")
