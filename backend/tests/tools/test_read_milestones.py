"""milestones.read — 읽기 API 와 같은 숫자·글을 줄여 담는다(다시 셈하지 않음). 자료는 tests/milestone_kit.py."""

import json
from dataclasses import replace
from datetime import date

from app.agent.context import RESULT_LIMIT
from app.store.settings import set_agent_config
from app.tools.data import read_milestones as mod
from app.tools.data.read_milestones import NOTE
from app.tools.registry import call, list_tools
from tests import milestone_kit as kit
from tests import schedules


def spec(name: str):
    return {s.name: s for s in list_tools(enabled_only=False)}[name]


async def test_tool_returns_the_same_numbers_as_the_api(ctx, session, client, admin):
    sid = kit.late(session)
    r = await call("milestones.read", {}, replace(ctx, schedule_id=sid))
    api = client.get(f"/api/schedules/{sid}/milestones", headers=admin).json()
    assert r.ok and (r.output["headline"], r.output["detail"]) == (api["summary"]["headline"], api["summary"]["detail"])
    assert r.output["summary"]["focus_id"] == api["summary"]["focus_id"] == "M2"
    assert "headline" not in r.output["summary"] and "detail" not in r.output["summary"]
    # 최종 검토 B-I1: 줄은 줄마다 한 줄 글(설계 7절)로 바뀌었다 — 값은 API 의 것을 그대로 잇는다
    assert [x.split(" | ")[0] for x in r.output["rows"]] == [f"{x['id']} {x['name']}" for x in api["rows"]]
    # 마일스톤 위젯 Task 2: 조각 이름을 새 말로(용어 표 69) — 기한 줄은 deadline · deadline_delta, 기한 없는 줄은 「기한 없음(Plan …)」
    for line, x in zip(r.output["rows"], api["rows"], strict=True):
        assert f"| {x['status_text']} |" in line and line.endswith(f"사유: {x['reason']}")
        if x["deadline"] is None:
            assert f"| 기한 없음(Plan {x['plan']}) |" in line and "기한 대비" not in line
        else:
            assert f"기한 대비 {x['deadline_delta']:+d}근무일" in line and f"{x['kind_label']} {x['deadline']}" in line
        if x["plan_delta"] is not None:  # Task 10: 「Plan 대비 +n근무일」 조각
            assert f"Plan 대비 {x['plan_delta']:+d}근무일" in line
    assert r.output["rows"][1] == ("M2 골조 완료 | 마일스톤 기한 2027-03-22 | 실적·예측 2027-03-24 | 기한 대비 +2근무일 | Plan 대비 +3근무일 | 잔여 19일 | "
                                   "지연 전망 · 2일 | 조건 위반 | 사유: 골조 공사 종료가 Plan 보다 3일 늦음")
    # 최종 검토 B-I1: 지연 분석은 focus_id 줄(M2) 먼저, 그다음 줄 차례
    assert [w["id"] for w in r.output["why"]] == ["M2", "M1", "M3"] and r.output["note"] == NOTE
    assert r.output["total"] == len(api["rows"])
    assert "_chain_ids" not in str(r.output)


async def test_quiet_schedule_has_no_why(ctx, session):
    r = await call("milestones.read", {}, replace(ctx, schedule_id=kit.quiet(session)))
    assert r.ok and r.output["why"] == [] and r.output["headline"] == "남은 기한 마일스톤 3개 모두 기한 내 전망"


async def test_many_rows_are_cut_but_counted(ctx, session, monkeypatch):
    monkeypatch.setattr(mod, "ROWS_LIMIT", 5)
    r = await call("milestones.read", {}, replace(ctx, schedule_id=kit.many(session)))
    assert r.ok and len(r.output["rows"]) == 5 and r.output["total"] == 19


async def test_no_schedule_is_a_tool_error(ctx):
    r = await call("milestones.read", {}, ctx)
    assert not r.ok


# 마일스톤 위젯 Task 8: 마일스톤 추적은 공정률 창의 위젯 — 도구가 읽는 동안 공정률 창이 앞으로 온다(꺼진 위젯은 켜지 않는다: 화면 agentView).
def test_tool_is_read_only():
    assert spec("milestones.read").mutates is False and spec("milestones.read").program == "progress"


async def test_many_fits_the_result_limit_and_keeps_why_and_note(ctx, session):
    """최종 검토 B-I1: 많을 때도 결과 글이 도구 결과 상한 안에 들고, 지연 분석(focus_id 줄 먼저)·note 가 남는다."""
    sid = kit.many(session)
    kit.delay(session, sid, "T13", 3, "철근 반입 늦음", date(2027, 3, 1))
    kit.delay(session, sid, "T11", 2, "자재", date(2027, 3, 2), "open")
    r = await call("milestones.read", {}, replace(ctx, schedule_id=sid))
    size = len(json.dumps(r.output, ensure_ascii=False))
    assert r.ok and size <= RESULT_LIMIT, size
    out = r.output
    assert out["total"] == 19 and out["summary"]["focus_id"] == "K13"
    w = out["why"][0]
    assert w["id"] == "K13"
    assert w["delays"] == [{"activity_id": "T13", "name": "골조 공사 1", "days": 3, "cause": "철근 반입 늦음",
                            "date": "2027-03-01"}]
    assert (w["open_count"], w["open_names"]) == (1, ["지하 공사 3"])
    assert w["chain"][:2] == ["골조 공사 1 2027-05-27~2027-06-02", "지하 공사 4 2027-05-17~2027-05-21"]
    assert [c.split(" 2027")[0] for c in w["chain"]] == ["골조 공사 1", "지하 공사 4", "지하 공사 3", "지하 공사 2",
                                                        "지하 공사 1", "기초 공사 4"]
    assert [x["id"] for x in out["why"]] == ["K13", "K14", "K16", "K17", "K18", "K15"]  # 지연 전망 줄 → 여유 부족 줄
    shown = len(out["rows"])
    assert 6 <= shown < 19  # 위험한 줄(지연 전망 5 · 여유 부족 1)은 모두 담긴다
    assert [x.split(" ")[0] for x in out["rows"][:6]] == ["K13", "K14", "K16", "K17", "K18", "K15"]
    # 마일스톤 위젯 Task 2: 잘림 note 는 공정률 창의 위젯을 가리킨다(용어 표 72)
    assert out["note"].startswith(NOTE) and f"외 {19 - shown}줄은 진도율 창의 마일스톤 추적에서." in out["note"]


async def test_assumed_data_date_is_said(ctx, session):
    """최종 검토 B-Minor: Data Date 가 없는 일정이면 기준일을 오늘로 가정했다고 싣는다."""
    r = await call("milestones.read", {}, replace(ctx, schedule_id=kit.store(session, kit.base(), [], slip=False)))
    assert r.ok and r.output["data_date_assumed"] is True
    r = await call("milestones.read", {}, replace(ctx, schedule_id=kit.late(session)))
    assert r.output["data_date_assumed"] is False


async def test_result_follows_the_configured_limit(ctx, session):
    """루프가 자르는 길이는 설정 tool_output_limit 이다 — 그 값을 줄이면 결과도 그 안에 든다."""
    set_agent_config(session, {"tool_output_limit": 2000})
    r = await call("milestones.read", {}, replace(ctx, schedule_id=kit.many(session)))
    assert r.ok and len(json.dumps(r.output, ensure_ascii=False)) <= 2000
    assert r.output["why"][0]["id"] == "K13" and "줄은 진도율 창의 마일스톤 추적에서." in r.output["note"]  # Task 2: 용어 표 72


async def test_row_lines(ctx, session):
    """마일스톤 위젯 Task 2(용어 표 69 · 76b · R-10): 줄 글의 조각 이름 · basis 의 한글 · note."""
    sid = kit.late(session)
    kit.delay(session, sid, "A", 3, "비로 타설 중지", date(2027, 3, 3))  # preflight 1: 지연 사유는 기록을 넣어 본다
    out = (await call("milestones.read", {}, replace(ctx, schedule_id=sid))).output
    rows = out["rows"]

    def line(i: str) -> str:
        return next(x for x in rows if x.startswith(f"{i} "))

    # preflight 1: kit.late 의 차례는 M1 → M2 → M3, M2 는 크리티컬이 아니다
    assert rows[1] == ("M2 골조 완료 | 마일스톤 기한 2027-03-22 | 실적·예측 2027-03-24 | 기한 대비 +2근무일 | Plan 대비 +3근무일 | 잔여 19일 | "
                       "지연 전망 · 2일 | 조건 위반 | 사유: 기초 공사 3일 지연(비로 타설 중지)")
    assert "기한 없음(Plan 2027-03-05) | 실적·예측 2027-03-10 | Plan 대비 +3근무일 |" in line("M1")  # Task 10
    assert "기한 없음(Plan 2027-03-05)" in line("M1") and "기한 대비" not in line("M1") and "잔여" not in line("M1")
    assert line("M3").startswith("M3 준공 | 완료 기한 2027-04-09 | 실적·예측 2027-03-31 | 기한 대비 -7근무일 | Plan 대비 ")  # Task 10: 기한 대비 다음 조각
    assert out["summary"]["basis"] == "기한 마일스톤" and out["note"].startswith("사유는 이 결과의 사실(반영된 지연 사건 · Plan 대비 일수)만")
    plan_only = (await call("milestones.read", {}, replace(ctx, schedule_id=kit.store(session, kit.base(), [])))).output
    assert plan_only["summary"]["basis"] == "Plan(기한 없음)"
    none = (await call("milestones.read", {}, replace(ctx, schedule_id=kit.store(session, schedules.sample(), [], slip=False))))
    assert none.output["summary"]["basis"] == "마일스톤 없음"


def test_row_line_without_a_plan_date():
    """판정 R-10: Plan 날짜도 없는 줄의 둘째 조각은 「Plan 없음」."""
    row = {"id": "X", "name": "새 마일스톤", "kind_label": "Plan", "deadline": None, "deadline_delta": None, "plan_delta": None, "plan": None,
           "forecast": "2027-03-10", "days_left": None, "status_text": "Plan 없음", "violated": False, "critical": False,
           "reason": ""}
    assert mod._row_line(row) == "X 새 마일스톤 | Plan 없음 | 실적·예측 2027-03-10 | Plan 없음"


def test_cut_notes_point_at_the_widget():
    """잘림 note(용어 표 72): 「지연 분석 외 n개」 · 「외 n줄」은 공정률 창의 마일스톤 추적을 가리킨다."""
    head = mod.MilestonesReadOut(schedule_id=1, version=1, data_date=date(2027, 3, 3), data_date_assumed=False,
                                 headline="h", detail=None, summary={}, total=5, note=NOTE, why=[], rows=[])
    why = [{"id": "W1", "pad": "가" * 300}, {"id": "W2", "pad": "나" * 300}]
    rows = ["r1", "r2", "r3", "r4", "r5"]
    want = head.model_copy(update={"why": why[:1], "rows": rows[:2], "note": NOTE
                                   + " 지연 분석 외 1개는 진도율 창의 마일스톤 추적에서. 외 3줄은 진도율 창의 마일스톤 추적에서."})
    got = mod._fit(head, why, rows, mod._size(want))
    assert got == want
