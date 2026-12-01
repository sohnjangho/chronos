"""milestones.read — 읽기 API 와 같은 숫자·글을 줄여 담는다(다시 셈하지 않음). 자료는 tests/milestone_kit.py."""

from dataclasses import replace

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
    assert [(x["id"], x["delta"], x["status_text"], x["reason"]) for x in r.output["rows"]] == [
        (x["id"], x["delta"], x["status_text"], x["reason"]) for x in api["rows"]]
    assert [w["id"] for w in r.output["why"]] == ["M1", "M2", "M3"] and r.output["note"] == NOTE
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
