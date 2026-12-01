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
    for line, x in zip(r.output["rows"], api["rows"], strict=True):
        assert f"| {x['status_text']} |" in line and line.endswith(f"까닭: {x['reason']}")
        assert f"대비 {x['delta']:+d}근무일" in line and f"{x['kind_label']} {x['promise']}" in line
    assert r.output["rows"][1] == ("M2 골조 완료 | 기한 조건 2027-03-22 | 예상·실적 2027-03-24 | 대비 +2근무일 | 남은 19일 | "
                                   "늦을 전망 · 2일 | 조건 위반 | 까닭: 골조 공사 종료가 기준 계획보다 3일 늦음")
    # 최종 검토 B-I1: 「왜」는 focus_id 줄(M2) 먼저, 그다음 줄 차례
    assert [w["id"] for w in r.output["why"]] == ["M2", "M1", "M3"] and r.output["note"] == NOTE
    assert r.output["total"] == len(api["rows"])
    assert "_chain_ids" not in str(r.output)


async def test_quiet_schedule_has_no_why(ctx, session):
    r = await call("milestones.read", {}, replace(ctx, schedule_id=kit.quiet(session)))
    assert r.ok and r.output["why"] == [] and r.output["headline"] == "남은 약속 3개 모두 지킬 전망"


async def test_many_rows_are_cut_but_counted(ctx, session, monkeypatch):
    monkeypatch.setattr(mod, "ROWS_LIMIT", 5)
    r = await call("milestones.read", {}, replace(ctx, schedule_id=kit.many(session)))
    assert r.ok and len(r.output["rows"]) == 5 and r.output["total"] == 19


async def test_no_schedule_is_a_tool_error(ctx):
    r = await call("milestones.read", {}, ctx)
    assert not r.ok


def test_tool_is_read_only():
    assert spec("milestones.read").mutates is False and spec("milestones.read").program == "milestones"


async def test_many_fits_the_result_limit_and_keeps_why_and_note(ctx, session):
    """최종 검토 B-I1: 많을 때도 결과 글이 도구 결과 상한 안에 들고, 「왜」(focus_id 줄 먼저)·note 가 남는다."""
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
    assert [x["id"] for x in out["why"]] == ["K13", "K14", "K16", "K17", "K18", "K15"]  # 늦는 줄 → 빠듯한 줄
    shown = len(out["rows"])
    assert 6 <= shown < 19  # 위험한 줄(늦을 전망 5 · 빠듯함 1)은 모두 담긴다
    assert [x.split(" ")[0] for x in out["rows"][:6]] == ["K13", "K14", "K16", "K17", "K18", "K15"]
    assert out["note"].startswith(NOTE) and f"외 {19 - shown}줄은 창에서" in out["note"]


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
    assert r.output["why"][0]["id"] == "K13" and "줄은 창에서" in r.output["note"]
