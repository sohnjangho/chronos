import dataclasses
import json
from datetime import UTC, datetime

import httpx
import pytest

import app.tools.generate as generate_tools
from app.llm.client import LlmClient
from app.store import approvals, chats
from app.store.drafts import get_draft, review_of, set_edits
from app.store.tables import ScheduleDraft
from app.tools.generate.extract_conditions import EXTRACT_SCHEMA
from app.tools.out.submit_change import (
    NO_DRAFT_MESSAGE,
    OTHER_CHAT_DRAFT_MESSAGE,
    USED_DRAFT_MESSAGE,
    WAITING_DRAFT_MESSAGE,
)
from app.tools.registry import call, list_tools
from tests.gen_doubles import (
    FINISH,
    SCHED_LATE_BY_1,
    SCHED_LATE_BY_3,
    SCHED_OK,
    START_FACT,
    WBS_OK,
    act,
    sched,
    script,
    user_text,
)
from tests.llm_doubles import FakeLiner, add_connection, chat_body

_FIELDS = ("date", "resource_id", "capacity", "days_per_week", "holidays", "start_md", "end_md", "tag", "days",
           "after_start")


def cond(kind: str, text: str, source: str = "프롬프트", **fields) -> dict:
    """LLM 이 내는 조건 한 줄(strict 모양: 안 쓰는 칸은 null)."""
    return {"kind": kind, "text": text, "source": source, **{f: fields.get(f) for f in _FIELDS}}


def extracted(conditions=(), facts=(), assumptions=(), unknown=()) -> dict:
    return {
        "conditions": list(conditions),
        "facts": list(facts),
        "assumptions": list(assumptions),
        "unknown": list(unknown),
    }


@pytest.fixture
def liner() -> FakeLiner:
    return FakeLiner()


@pytest.fixture(autouse=True)
def fake_llm(session, liner, monkeypatch):
    """도구가 쓰는 LLM 을 가짜 Liner 로 바꾼다(기본 연결 하나)."""
    add_connection(session)
    monkeypatch.setattr(generate_tools, "client_for", lambda ctx: LlmClient(ctx.session, transport=liner.transport))


def extract_args(**over) -> dict:
    return {"text": "5층 사무동, 2027년 11월 30일 준공", "domain": "construction", "level": "L3", **over}


def test_generate_tools_are_registered():
    specs = {t.name: t for t in list_tools()}
    assert {"generate.extract_conditions", "generate.run"} <= set(specs)
    assert not {"generate.make_wbs", "generate.make_schedule"} & set(specs)
    assert specs["generate.run"].mutates and not specs["generate.extract_conditions"].mutates  # run 은 초안을 저장한다


async def test_extract_builds_input_conditions_with_ids_and_sources(ctx, liner):
    script(liner, extracted(
        [
            cond("finish_by", "2027-11-30 준공", date="2027-11-30"),
            cond("resource_cap", "타워크레인 2대", "질문지", resource_id="tower_crane", capacity=2),
            cond("text_only", "민원 많은 지역", "가정"),
            cond("text_only", "야간 작업 없음", "질문지"),
            cond("blocked_period", "동절기 타설 금지", start_md=[12, 1], end_md=[2, 28], tag="타설"),
        ],
        facts=[{"label": "층수", "value": "지상 5층", "source": "프롬프트"}],
        assumptions=[{"label": "주 근무일", "value": "6일"}],
        unknown=["주요 자원 대수"],
    ))
    r = await call("generate.extract_conditions", extract_args(), ctx)
    assert r.ok, r.error
    out = r.output
    assert [(c["id"], c["layer"], c["source"]) for c in out["conditions"]] == [
        ("in.finish_by", "input", "프롬프트"),
        ("in.resource_cap.tower_crane", "input", "질문지"),
        ("in.text_only", "input", "가정"),
        ("in.text_only.2", "input", "질문지"),
        ("in.blocked_period.타설", "input", "프롬프트"),
    ]
    assert out["conditions"][0]["params"] == {"date": "2027-11-30"} and out["conditions"][2]["params"] == {}
    assert out["conditions"][4]["params"] == {"start_md": [12, 1], "end_md": [2, 28], "tag": "타설"}
    assert out["facts"] == [{"label": "층수", "value": "지상 5층", "source": "프롬프트"}]
    assert out["assumptions"] == [{"label": "주 근무일", "value": "6일", "source": "가정"}]
    assert out["unknown"] == ["주요 자원 대수"] and out["dropped"] == []


async def test_extract_drops_invalid_condition_and_reports_it(ctx, liner):
    script(liner, extracted([cond("finish_by", "준공", date="2027-13-45"), cond("max_duration", "한 작업 30일 이내", days=30)]))
    r = await call("generate.extract_conditions", extract_args(), ctx)
    assert [c["id"] for c in r.output["conditions"]] == ["in.max_duration"]
    assert r.output["dropped"] == [{"kind": "finish_by", "reason": "'date' 칸 값이 올바르지 않습니다: 날짜(YYYY-MM-DD)"}]


async def test_extract_drops_unknown_resource_id(ctx, liner):
    script(liner, extracted([cond("resource_cap", "굴착기 1대", resource_id="excavator", capacity=1)]))
    r = await call("generate.extract_conditions", extract_args(), ctx)
    assert r.output["conditions"] == []
    assert r.output["dropped"] == [{"kind": "resource_cap", "reason": "없는 자원입니다: excavator"}]


async def test_extract_drops_kind_not_allowed(ctx, liner):
    script(liner, extracted([cond("milestone_by", "골조 완료 9월", date="2027-09-30"), cond("no_cycle", "고리 없음")]))
    r = await call("generate.extract_conditions", extract_args(), ctx)
    assert r.output["conditions"] == []
    assert [d["kind"] for d in r.output["dropped"]] == ["milestone_by", "no_cycle"]
    assert r.output["dropped"][0]["reason"] == "쓸 수 없는 조건 종류입니다: milestone_by"


async def test_extract_calendar_without_holidays_uses_pack_default(ctx, liner):
    script(liner, extracted([cond("calendar", "주 5일 근무", days_per_week=5), cond("calendar", "공휴일 지정", days_per_week=6, holidays=["2027-04-01"])]))
    r = await call("generate.extract_conditions", extract_args(), ctx)
    params = [c["params"] for c in r.output["conditions"]]
    assert params == [{"days_per_week": 5, "holidays": "KR"}, {"days_per_week": 6, "holidays": ["2027-04-01"]}]
    assert [c["id"] for c in r.output["conditions"]] == ["in.calendar", "in.calendar.2"]


async def test_extract_request_is_light_strict_and_carries_answers_and_assumed(ctx, liner):
    script(liner, extracted())
    args = extract_args(
        answers=[{"question": "지하층이 있나요?", "answer": "지하 1층"}],
        assumed=[{"question": "타워크레인 몇 대?", "assumption": "1대로 가정"}],
    )
    r = await call("generate.extract_conditions", args, ctx)
    assert r.ok and r.output == {"conditions": [], "facts": [], "assumptions": [], "unknown": [], "dropped": [], "required": [],
                                 "pending_pins": []}
    body = liner.last_body
    assert body["routing_strategy"] == "cost"  # light
    assert body["response_format"]["json_schema"] == {"name": "result", "schema": EXTRACT_SCHEMA, "strict": True}
    text = user_text(liner, 0)
    assert "2027년 11월 30일 준공" in text and "지하 1층" in text and "1대로 가정" in text
    assert "작업 분류별 액티비티, 선후 관계, 달력, 주요 자원" in text  # L3 에 꼭 있어야 하는 것


async def test_extract_drops_resource_cap_at_rough_levels(ctx, liner):
    script(liner, extracted([cond("resource_cap", "타워크레인 1대", resource_id="tower_crane", capacity=1)]))
    r = await call("generate.extract_conditions", extract_args(level="L2"), ctx)
    assert r.output["conditions"] == []
    assert r.output["dropped"] == [{"kind": "resource_cap", "reason": "개략 일정(L1·L2)에서는 자원을 다루지 않습니다."}]


async def test_extract_drops_dates_whose_year_is_not_in_the_text(ctx, liner):
    script(liner, extracted(
        [cond("finish_by", "11월 30일 준공", date="2026-11-30"), cond("max_duration", "한 작업 30일 이내", days=30)],
        facts=[{"label": "착공일", "value": "2026-12-01", "source": "프롬프트"}, {"label": "층수", "value": "5층", "source": "프롬프트"}],
        unknown=["준공 기한의 연도: '11월 30일'"],
    ))
    r = await call("generate.extract_conditions", extract_args(text="5층 사무동, 12월 1일 착공, 11월 30일 준공"), ctx)
    out = r.output
    assert [c["id"] for c in out["conditions"]] == ["in.max_duration"]
    assert out["facts"] == [{"label": "층수", "value": "5층", "source": "프롬프트"}]
    reason = "원문에 연도가 없는 날짜는 쓰지 않습니다."
    assert out["dropped"] == [{"kind": "finish_by", "reason": reason}, {"kind": "fact", "reason": reason}]
    assert out["unknown"] == ["준공 기한의 연도: '11월 30일'"]


async def test_extract_takes_the_year_from_answers_and_assumed(ctx, liner):
    script(liner, extracted(
        [cond("finish_by", "준공 기한", "질문지", date="2027-11-30"),
         cond("calendar", "공휴일", "가정", days_per_week=6, holidays=["2028-01-03"])],
    ))
    args = extract_args(
        text="5층 사무동 일정",
        answers=[{"question": "준공 기한은?", "answer": "2027-11-30"}],
        assumed=[{"question": "추가 휴일?", "assumption": "2028년 1월 3일 쉼"}],
    )
    r = await call("generate.extract_conditions", args, ctx)
    assert [c["id"] for c in r.output["conditions"]] == ["in.finish_by", "in.calendar"] and r.output["dropped"] == []


START_0607 = cond("start_after", "2027년 6월 7일 착수", date="2027-06-07")
WEEKS_16 = cond("finish_by", "착수 후 16주 안에 완료", after_start={"amount": 16, "unit": "주"})


async def test_extract_turns_weeks_after_start_into_a_finish_date(ctx, liner):
    """A4: 「시작 후 16주」 기한은 코드가 달력 주로 날짜를 셈한다(시작일 + 7×16 − 1일)."""
    script(liner, extracted([WEEKS_16, START_0607]))
    r = await call("generate.extract_conditions", extract_args(text="2027년 6월 7일 착수, 착수 후 16주 안에 완료"), ctx)
    out = r.output
    finish = next(c for c in out["conditions"] if c["kind"] == "finish_by")
    assert finish["id"] == "in.finish_by" and finish["params"] == {"date": "2027-09-26"}
    assert finish["text"] == "착수 후 16주 안에 완료 (시작일 2027-06-07 + 16주)"
    assert out["dropped"] == [] and out["unknown"] == []


@pytest.mark.parametrize(("amount", "unit", "day"), [(8, "개월", "2028-02-06"), (30, "일", "2027-07-06"),
                                                     (1, "개월", "2027-07-06")])
async def test_extract_after_start_days_and_months(ctx, liner, amount, unit, day):
    script(liner, extracted([START_0607, cond("finish_by", "완료", after_start={"amount": amount, "unit": unit})]))
    r = await call("generate.extract_conditions", extract_args(text="2027년 6월 7일 착수"), ctx)
    assert [c["params"] for c in r.output["conditions"] if c["kind"] == "finish_by"] == [{"date": day}]


async def test_extract_after_start_uses_a_start_fact_and_ignores_the_llm_date(ctx, liner):
    weeks = cond("finish_by", "착수 후 16주 안에 완료", date="2027-09-30", after_start={"amount": 16, "unit": "주"})
    script(liner, extracted([weeks], facts=[{"label": "착수일", "value": "2027-06-07", "source": "프롬프트"}]))
    r = await call("generate.extract_conditions", extract_args(text="2027-06-07 착수, 16주 안에 완료"), ctx)
    assert [c["params"] for c in r.output["conditions"]] == [{"date": "2027-09-26"}]


async def test_extract_after_start_without_a_start_stays_unknown(ctx, liner):
    script(liner, extracted([WEEKS_16]))
    r = await call("generate.extract_conditions", extract_args(text="착수 후 16주 안에 완료"), ctx)
    out = r.output
    assert out["conditions"] == [] and out["dropped"] == []
    assert out["unknown"] == ["시작일(완료 기한 「착수 후 16주 안에 완료」의 날짜 계산에 필요)"]


def test_extract_prompt_asks_for_after_start():
    from app.agent.generation_steps import system_prompt
    from app.domains.loader import load

    text = system_prompt("extract", load("construction"))
    assert "after_start" in text and "16주" in text


def test_extract_prompt_forbids_converting_yearless_dates():
    from app.agent.generation_steps import system_prompt
    from app.domains.loader import load

    text = system_prompt("extract", load("construction"))
    assert "연도·월·일" in text and "unknown" in text and "내년 3월" in text


async def test_extract_llm_failure_is_a_tool_error(ctx, liner):
    script(liner, httpx.ReadTimeout("느림"))
    r = await call("generate.extract_conditions", extract_args(), ctx)
    assert not r.ok and r.error == "응답이 너무 늦습니다."


async def test_extract_not_json_is_a_tool_error(ctx, liner):
    script(liner, "모르겠습니다")
    r = await call("generate.extract_conditions", extract_args(), ctx)
    assert not r.ok and r.error == "조건을 읽지 못했습니다. 다시 시도해 주세요."


@pytest.mark.parametrize("whole", [False, True], ids=["cut_json", "complete_json"])
async def test_extract_reply_cut_by_length_is_a_clear_tool_error(ctx, liner, whole):
    body = json.dumps(extracted(conditions=[cond("text_only", "야간 작업 금지")]), ensure_ascii=False)
    liner.push(chat_body(body if whole else body[:40], finish_reason="length"))  # 잘린 답은 모양이 맞아도 쓰지 않는다
    r = await call("generate.extract_conditions", extract_args(), ctx)
    assert not r.ok and r.error == "답이 길이 제한에 걸려 잘렸습니다. 요청을 나누어 다시 시도해 주세요."


async def test_extract_rejects_invalid_domain(ctx):
    r = await call("generate.extract_conditions", extract_args(domain="../ship"), ctx)
    assert not r.ok and r.error == "올바르지 않은 분야입니다: ../ship"


async def test_extract_accepts_custom_domain_and_dynamic_resources(ctx, liner):
    script(
        liner,
        extracted(
            [cond("resource_cap", "선임 연구원 2명", "프롬프트", resource_id="senior_researcher", capacity=2)],
            facts=[{"label": "시작일", "value": "2027-03-02", "source": "프롬프트"}],
        ),
    )
    r = await call("generate.extract_conditions", extract_args(domain="rnd", text="2027년 3월 2일 시작 전고체 배터리 R&D"), ctx)
    assert r.ok, r.error
    assert [c["id"] for c in r.output["conditions"]] == ["in.resource_cap.senior_researcher"]
    assert r.output["dropped"] == []


async def test_extract_returns_required(ctx, liner):
    """꼭 넣을 작업: LLM 답의 required 를 다듬어(공백·빈 것·겹친 것) 그대로 돌려준다. 칸이 없는 답은 []."""
    asked = extracted() | {"required": [" 소방 완공검사 ", "", "사용승인", "소방 완공검사", "  "]}
    script(liner, asked, extracted(), extracted() | {"required": [f"작업 {n}" for n in range(40)]})
    r = await call("generate.extract_conditions", extract_args(), ctx)
    assert r.ok, r.error
    assert r.output["required"] == ["소방 완공검사", "사용승인"]
    assert (await call("generate.extract_conditions", extract_args(), ctx)).output["required"] == []
    capped = (await call("generate.extract_conditions", extract_args(), ctx)).output["required"]
    assert capped == [f"작업 {n}" for n in range(30)]  # generate.run 이 받는 한도와 같다


def test_extract_asks_for_required():
    from app.agent.generation_steps import system_prompt
    from app.agent.must_ask import MUST_QUESTIONS
    from app.domains.loader import load

    assert "required" in EXTRACT_SCHEMA["required"] and EXTRACT_SCHEMA["properties"]["required"]["items"] == {"type": "string"}
    line = next(x for x in system_prompt("extract", load("construction")).splitlines() if x.startswith("- required:"))
    assert f"「{MUST_QUESTIONS[0].question}」" in line and "「없음」" in line and "빈 목록 `[]`" in line  # 질문 글은 코드 상수와 같다


def test_agent_is_told_to_pass_required_on_to_run():
    """extract 가 읽은 꼭 넣을 작업은 에이전트가 generate__run 의 required 로 넘겨야 생성 루프에 닿는다."""
    from app.agent.generation_steps import PROMPTS

    line = next(x for x in (PROMPTS / "system.md").read_text(encoding="utf-8").splitlines() if "`required`" in x)
    assert "`generate__extract_conditions` 의 `required`" in line and "`generate__run` 의 `required` 로" in line
    specs = {t.name: t for t in list_tools()}
    assert all("required" in specs[name].description for name in ("generate.extract_conditions", "generate.run"))


def pin(text: str, side: str, day: str) -> dict:
    """LLM 이 내는(그리고 도구가 돌려주는) 못 박을 날짜 한 줄."""
    return {"text": text, "side": side, "date": day}


async def test_extract_returns_pending_pins(ctx, liner):
    """특정 작업의 날짜: 연도가 원문에 있는 것만 다듬어(공백·빈 글·겹친 것) 돌려준다. 칸이 없는 답은 []."""
    asked = extracted() | {"pending_pins": [
        pin(" 심의 2027년 3월 15일 시작 ", "start", "2027-03-15"), pin("골조 2027년 9월 30일까지", "finish", "2027-09-30"),
        pin("심의 2027년 3월 15일 시작", "start", "2027-03-15"), pin("  ", "start", "2027-03-16"),
    ]}
    script(liner, asked, extracted(), extracted() | {"pending_pins": [pin(f"작업 {n} 시작", "start", "2027-03-15") for n in range(40)]})
    r = await call("generate.extract_conditions", extract_args(), ctx)
    assert r.ok, r.error
    assert r.output["pending_pins"] == [pin("심의 2027년 3월 15일 시작", "start", "2027-03-15"),
                                        pin("골조 2027년 9월 30일까지", "finish", "2027-09-30")]
    assert r.output["unknown"] == [] and r.output["dropped"] == [] and r.output["conditions"] == []
    assert (await call("generate.extract_conditions", extract_args(), ctx)).output["pending_pins"] == []
    capped = (await call("generate.extract_conditions", extract_args(), ctx)).output["pending_pins"]
    assert [p["text"] for p in capped] == [f"작업 {n} 시작" for n in range(30)]  # generate.run 이 받는 한도와 같다


async def test_extract_pin_without_year_is_unknown(ctx, liner):
    """연도가 원문에 없는 날짜(LLM 이 지어낸 연도)는 못 박지 않고 unknown 으로 남긴다 — 답·가정에 연도가 있으면 쓴다."""
    reply = extracted(unknown=["주요 자원 대수"]) | {"pending_pins": [pin("심의 3월 15일 시작", "start", "2028-03-15")]}
    script(liner, reply, reply)
    r = await call("generate.extract_conditions", extract_args(), ctx)
    assert r.ok and r.output["pending_pins"] == [] and r.output["dropped"] == []
    assert r.output["unknown"] == ["주요 자원 대수", "못 박을 날짜의 연도: 「심의 3월 15일 시작」"]
    assumed = [{"question": "꼭 지켜야 하는 날짜가 있나요?", "assumption": "심의 2028-03-15 시작"}]
    r = await call("generate.extract_conditions", extract_args(assumed=assumed), ctx)
    assert r.output["pending_pins"] == [pin("심의 3월 15일 시작", "start", "2028-03-15")] and r.output["unknown"] == ["주요 자원 대수"]


async def test_extract_drops_pin_with_a_bad_date(ctx, liner):
    script(liner, extracted() | {"pending_pins": [pin("심의 시작", "start", "2027-02-30"), pin("골조 끝", "finish", "3월 15일"),
                                                  pin("검사 2027년 4월 1일까지", "finish", "2027-04-01")]})
    r = await call("generate.extract_conditions", extract_args(), ctx)
    assert r.output["pending_pins"] == [pin("검사 2027년 4월 1일까지", "finish", "2027-04-01")] and r.output["unknown"] == []
    assert r.output["dropped"] == [{"kind": "pin", "reason": "'date' 칸 값이 올바르지 않습니다: 날짜(YYYY-MM-DD)"}] * 2


def test_extract_asks_for_pending_pins():
    from app.agent.generation_steps import system_prompt
    from app.agent.must_ask import MUST_QUESTIONS
    from app.domains.loader import load

    row = EXTRACT_SCHEMA["properties"]["pending_pins"]["items"]
    assert "pending_pins" in EXTRACT_SCHEMA["required"] and row["required"] == ["text", "side", "date"]
    assert row["properties"]["side"] == {"type": "string", "enum": ["start", "finish"]}
    line = next(x for x in system_prompt("extract", load("construction")).splitlines() if x.startswith("- pending_pins:"))
    asked = MUST_QUESTIONS[1].question.split(" (")[0]  # 질문 글(예시 앞까지)은 코드 상수와 같다
    assert f"「{asked}」" in line and "finish_by" in line and "빈 목록 `[]`" in line
    assert "못 박을 날짜의 연도: 「" in line  # 연도 없는 날짜는 unknown 으로


def test_agent_is_told_to_pass_pending_pins_on_to_run():
    """extract 가 읽은 못 박을 날짜는 에이전트가 generate__run 의 pins 로 넘겨야 생성 루프에 닿는다."""
    from app.agent.generation_steps import PROMPTS

    line = next(x for x in (PROMPTS / "system.md").read_text(encoding="utf-8").splitlines() if "`pending_pins`" in x)
    assert "`generate__extract_conditions` 의 `pending_pins`" in line and "`generate__run` 의 `pins` 로" in line
    specs = {t.name: t for t in list_tools()}
    assert "pending_pins" in specs["generate.extract_conditions"].description and "pins" in specs["generate.run"].description


def run_args(**over) -> dict:
    finish_by = {"id": "in.finish_by", "layer": "input", "kind": "finish_by", "params": {"date": FINISH},
                 "text": f"{FINISH} 준공", "source": "프롬프트"}
    return {"domain": "construction", "level": "L3", "request": "5층 사무동", "facts": [START_FACT],
            "conditions": [finish_by], "assumptions": [], **over}


async def test_run_generates_and_stores_draft(ctx, liner, session, events):
    script(liner, WBS_OK, SCHED_LATE_BY_3, SCHED_OK)
    r = await call("generate.run", run_args(), ctx)
    assert r.ok, r.error
    out = r.output
    assert out["ok"] and out["finish"] == FINISH and out["activity_count"] == 4 and out["critical_count"] == 4
    assert out["rounds"] == [{"n": 1, "activity_count": 4, "violations": 1}, {"n": 2, "activity_count": 4, "violations": 0}]
    assert out["violations"] == [] and out["notices"] == [] and out["conflict"] == [] and out["reason"] is None
    assert out["warnings"] == ["액티비티가 4개입니다. L3는 50~100개입니다."]
    assert out["assumptions"] == [{  # 고침이 골조를 23일 → 20일로 줄였다(A1)
        "label": "A1020 1층 골조 기간", "value": "조건을 맞추려 23일 → 20일(근무일)로 줄였습니다 — 확인 필요",
        "source": "고침", "evidence_ids": []}]
    assert session.get(ScheduleDraft, out["draft_id"]) is not None
    stages = {e.data["stage"] for e in events if e.type == "card" and e.data["kind"] == "generation"}
    assert stages == {"wbs", "schedule", "compute", "critical", "check"}


async def test_run_reports_violations_at_the_limit(ctx, liner):
    # 기본 한도 5회. 위반이 회차마다 달라야 한도까지 돈다(같은 위반이 이어지면 먼저 멈춘다)
    script(liner, WBS_OK, SCHED_LATE_BY_3, SCHED_LATE_BY_1, SCHED_LATE_BY_3, SCHED_LATE_BY_1, SCHED_LATE_BY_3)
    r = await call("generate.run", run_args(), ctx)
    assert r.ok and not r.output["ok"] and r.output["conflict"] == ["in.finish_by"] and len(r.output["rounds"]) == 5
    v = r.output["violations"][0]
    # A3(리뷰): 위반 수가 같으면 어긴 양이 작은 안(1일 늦음)이 남는다 — 마지막(3일 늦음)이 아니다
    assert v["condition_id"] == "in.finish_by" and v["amount"] == 1 and v["message"] == "완료일이 기한보다 1일 늦습니다."
    assert r.output["reason"] == "조건을 모두 맞추지 못했습니다." and r.output["draft_id"] is not None


async def test_run_passes_required_to_the_loop(ctx, liner, session, events):
    """generate.run 의 required: 초안에 없으면 위반으로 고침 회차에 가고, 끝까지 없으면 결과 카드의 위반으로 센다."""
    fire = [act("A9", "소방 완공검사", "1.1.1", 2, ["A1000"])]
    found = sched(frame_preds=("A1010", "A9"), extra=fire) | {"required_map": [{"n": 1, "activity_ids": ["A9"]}]}
    script(liner, WBS_OK, SCHED_OK, found, WBS_OK, SCHED_OK, SCHED_OK)
    r = await call("generate.run", run_args(required=["소방 완공검사"]), ctx)
    assert r.ok, r.error
    assert r.output["ok"] and [x["violations"] for x in r.output["rounds"]] == [1, 0]
    assert review_of(get_draft(session, r.output["draft_id"]))["required"] == [{"item": "소방 완공검사", "activity_ids": ["A9"]}]
    r = await call("generate.run", run_args(required=["소방 완공검사"]), ctx)
    missing = {"condition_id": "in.required.1", "message": "요청한 작업 「소방 완공검사」이 초안에 없습니다.",
               "activity_ids": [], "amount": None}
    assert not r.output["ok"] and r.output["violations"] == [missing] and r.output["conflict"] == ["in.required.1"]
    card = [e.data for e in events if e.type == "card" and e.data["kind"] == "generation_result"][-1]
    assert card["ok"] is False and card["violations"] == [missing]
    # 짝이 없는 항목도 요청한 작업으로 남긴다(짝지은 액티비티는 빈 목록)
    assert review_of(get_draft(session, r.output["draft_id"]))["required"] == [{"item": "소방 완공검사", "activity_ids": []}]


async def test_run_takes_at_most_30_required(ctx, liner):
    r = await call("generate.run", run_args(required=[f"작업 {n}" for n in range(31)]), ctx)
    assert not r.ok and r.error.startswith("입력 형식 오류: required: List should have at most 30 items") and liner.requests == []


async def test_run_binds_pins_and_reports_their_violations(ctx, liner, session, events):
    """generate.run 의 pins: LLM 이 짚은 작업의 못 박기 조건이 되어 초안에 남고, 어기면 결과 카드의 위반으로 센다."""
    start = {"text": "골조 3월 15일 시작", "side": "start", "date": "2027-03-15"}
    script(liner, WBS_OK, SCHED_OK | {"pin_map": [{"n": 1, "activity_id": "A1020"}]})
    r = await call("generate.run", run_args(conditions=[], pins=[start]), ctx)
    assert r.ok, r.error
    assert r.output["ok"] and r.output["finish"] == "2027-04-06"  # 못 박은 시작(03-15)으로 계산한 준공 — 안 박으면 04-05
    stored = get_draft(session, r.output["draft_id"]).conditions_json
    assert stored[-1] == {"id": "in.start_on.A1020", "layer": "input", "kind": "start_on", "text": "골조 3월 15일 시작",
                          "params": {"activity_id": "A1020", "date": "2027-03-15"}, "source": "생성 질문", "enabled": True,
                          "overridden_by": None, "checkable": True}
    by = {"text": "골조 4월 5일까지", "side": "finish", "date": "2027-04-05"}
    late = SCHED_LATE_BY_1 | {"pin_map": [{"n": 1, "activity_id": "A1020"}]}
    script(liner, WBS_OK, late, late)
    r = await call("generate.run", run_args(conditions=[], pins=[by]), ctx)
    violation = {"condition_id": "in.milestone_by.A1020", "message": "A1020 종료가 기한보다 1일 늦습니다.",
                 "activity_ids": ["A1020"], "amount": 1}
    assert not r.output["ok"] and r.output["violations"] == [violation] and r.output["conflict"] == ["in.milestone_by.A1020"]
    card = [e.data for e in events if e.type == "card" and e.data["kind"] == "generation_result"][-1]
    assert card["ok"] is False and card["violations"] == [violation]


async def test_run_reports_unbound_pins_as_assumptions(ctx, liner):
    script(liner, WBS_OK, SCHED_OK)
    r = await call("generate.run", run_args(pins=[{"text": "심의 3월 15일 시작", "side": "start", "date": "2027-03-15"}]), ctx)
    assert r.output["ok"] and r.output["assumptions"] == [{
        "label": "못 박을 날짜 「심의 3월 15일 시작」", "value": "묶지 못함 — 초안 검토에서 직접 못 박아 주세요",
        "source": "생성 질문", "evidence_ids": []}]


async def test_run_takes_at_most_30_pins_of_the_right_shape(ctx, liner):
    one = {"text": "심의 시작", "side": "start", "date": "2027-03-15"}
    r = await call("generate.run", run_args(pins=[one] * 31), ctx)
    assert not r.ok and r.error.startswith("입력 형식 오류: pins: List should have at most 30 items")
    for bad in (one | {"side": "middle"}, one | {"date": "3월 15일"}, one | {"activity_id": "A1020"}):
        assert not (await call("generate.run", run_args(pins=[bad]), ctx)).ok
    assert liner.requests == []


async def test_run_rejects_pins_outside_the_date_range(ctx, liner, session):
    """조건이 받는 날짜 범위(1900~2199) 밖의 못 박을 날짜는 LLM 을 부르기 전에 거절한다(틀린 조건으로 저장되지 않게)."""
    for day in ("1899-12-31", "2200-01-01"):
        r = await call("generate.run", run_args(pins=[{"text": "심의 시작", "side": "start", "date": day}]), ctx)
        assert not r.ok and r.error == "날짜는 1900년부터 2199년 사이여야 합니다."
    assert liner.requests == [] and session.query(ScheduleDraft).count() == 0


async def test_run_rejects_unreadable_condition(ctx):
    bad = {"id": "in.finish_by", "layer": "input", "kind": "finish_by", "params": {}, "text": "준공", "source": "프롬프트"}
    r = await call("generate.run", run_args(conditions=[bad]), ctx)
    assert not r.ok and r.error == "조건을 읽을 수 없습니다: in.finish_by: 'date' 칸이 없습니다."


async def test_run_rejects_invalid_domain(ctx):
    r = await call("generate.run", run_args(domain="../ship"), ctx)
    assert not r.ok and r.error == "올바르지 않은 분야입니다: ../ship"


async def test_run_llm_down(ctx, liner, session, events):
    """A2: 초안을 하나도 못 만들면 도구가 실패로 끝난다(워크플로우 단계가 failed). 결과 카드는 그대로 낸다."""
    script(liner, httpx.ReadTimeout("느림"))
    r = await call("generate.run", run_args(), ctx)
    assert not r.ok and "늦습니다" in r.error and r.error.startswith("일정을 만들지 못했습니다.")
    assert session.query(ScheduleDraft).count() == 0
    card = next(e.data for e in events if e.type == "card" and e.data["kind"] == "generation_result")
    assert card["ok"] is False and card["draft_id"] is None and "늦습니다" in card["reason"]
    assert "reviewable" not in card  # 검토할 초안이 없다


async def test_run_stopped_before_any_draft_is_not_a_failure(ctx, liner, session):
    """멈춤으로 초안이 없으면 실패가 아니다(루프가 단계를 stopped 로 둔다)."""
    stopped = dataclasses.replace(ctx, stop_requested=lambda: True)
    r = await call("generate.run", run_args(), stopped)
    assert r.ok and r.output["draft_id"] is None and r.output["reason"] == "중단했습니다." and liner.requests == []


async def test_run_keeps_best_draft_when_llm_fails(ctx, liner, session):
    script(liner, WBS_OK, SCHED_LATE_BY_3, httpx.ReadTimeout("느림"))
    r = await call("generate.run", run_args(), ctx)
    out = r.output
    assert r.ok and not out["ok"] and out["draft_id"] is not None and out["conflict"] == ["in.finish_by"]
    assert out["reason"].startswith("LLM 호출이 실패해 지금까지 가장 나은 초안(1회차, 위반 1)을 저장했습니다.")
    assert out["finish"] == "2027-04-08" and session.get(ScheduleDraft, out["draft_id"]) is not None


async def test_run_removes_resource_cap_at_rough_levels(ctx, liner):
    script(liner, WBS_OK, SCHED_OK)
    crane = {"id": "in.resource_cap.tower_crane", "layer": "input", "kind": "resource_cap",
             "params": {"resource_id": "tower_crane", "capacity": 1}, "text": "타워크레인 1대", "source": "질문지"}
    r = await call("generate.run", run_args(level="L1", conditions=[crane]), ctx)
    assert r.output["ok"] and len(r.output["rounds"]) == 1
    assert "개략 일정(L1·L2)에서는 자원을 다루지 않습니다." in r.output["warnings"]


async def test_run_reports_unchecked_conditions_and_result_card(ctx, liner, events):
    script(liner, WBS_OK, SCHED_OK)
    r = await call("generate.run", run_args(), ctx)
    out = r.output
    assert out["ok"] and {"id": "construction.curing", "name": next(
        u["name"] for u in out["uncheckable"] if u["id"] == "construction.curing")} in out["uncheckable"]
    assert len(out["uncheckable"]) == 4 and out["invalid"] == []
    card = [e.data for e in events if e.type == "card" and e.data["kind"] == "generation_result"]
    assert card == [{
        "kind": "generation_result", "ok": True, "draft_id": out["draft_id"], "finish": FINISH,
        "activity_count": 4, "critical_count": 4, "assumptions": [], "violations": [],
        "uncheckable_count": 4, "invalid_count": 0, "conflict": [], "reason": None, "reviewable": True,
    }]
    spec = {t.name: t for t in list_tools()}["generate.run"]
    assert "ok 는 자동 점검한 조건만의 결과입니다. uncheckable 의 조건은 점검하지 않았으니 통과로 말하지 마세요." in spec.description


async def test_extract_output_feeds_run(ctx, liner):
    script(liner, extracted([cond("finish_by", "준공 기한", date=FINISH)], facts=[START_FACT]), WBS_OK, SCHED_OK)
    first = await call("generate.extract_conditions", extract_args(), ctx)
    args = run_args(conditions=first.output["conditions"], facts=first.output["facts"])
    r = await call("generate.run", args, ctx)
    assert r.ok and r.output["ok"] and r.output["finish"] == FINISH


# ── generate.run(base_draft_id): 초안을 바탕으로 고침 회차만 — 검토 창의 [에이전트에게 맞춰 달라고 하기] ──

FRAME_PIN = {"removed": [], "start_pins": {}, "finish_pins": {"A1020": "2027-04-02"}}  # 골조(04-05 종료)를 04-02 까지로
NOTHING_TO_FIX = "맞출 것이 없습니다 — 지킬 수 없는 날짜나 남은 위반이 없습니다."


@pytest.fixture
def cx(ctx, session):
    """대화가 있는 문맥(초안은 그 대화의 것이 된다)."""
    return dataclasses.replace(ctx, chat_session_id=chats.create_chat(session, user_id=ctx.user.id).id)


async def base_draft(cx, liner, session, edits: dict = FRAME_PIN) -> int:
    """이 대화의 바탕 초안(LLM 요청 2번)에 검토 수정을 둔다."""
    script(liner, WBS_OK, SCHED_OK)
    did = (await call("generate.run", run_args(conditions=[]), cx)).output["draft_id"]
    set_edits(session, get_draft(session, did), edits)
    return did


async def test_run_from_a_base_draft_repairs_it_and_ignores_the_models_other_inputs(cx, liner, session, events):
    """base_draft_id: 분야·정밀도는 그 초안의 것이고 모델이 넘긴 conditions·required·pins 는 쓰지 않는다(읽지도 않는다)."""
    did = await base_draft(cx, liner, session)
    script(liner, sched(18))
    args = {"domain": "software", "level": "L1", "request": "맞춰 줘", "base_draft_id": did, "conditions": [{"id": "x"}],
            "required": ["없는 작업"], "pins": [{"text": "x", "side": "finish", "date": "9999-01-01"}],
            "facts": [{"label": "착공일", "value": "2030-01-01", "source": "프롬프트"}]}
    r = await call("generate.run", args, cx)
    assert r.ok, r.error
    out = r.output
    assert out["ok"] and out["draft_id"] != did and len(liner.requests) == 3 and out["violations"] == []
    assert out["rounds"] == [{"n": 1, "activity_count": 4, "violations": 0}] and out["finish"] == "2027-04-02"
    new = get_draft(session, out["draft_id"])
    assert (new.domain, new.level, new.chat_session_id) == ("construction", "L3", cx.chat_session_id)
    assert review_of(new) == {"required": [], "edits": {}, "import": None,
                              "proposals": {"relations": [], "activities": [], "discarded": 0}}
    card = events[-1].data
    assert (card["kind"], card["draft_id"], card["reviewable"]) == ("generation_result", out["draft_id"], True)
    assert review_of(get_draft(session, did))["edits"] == FRAME_PIN  # 바탕 초안은 그대로(아직 open)


async def test_run_from_a_base_draft_with_nothing_to_fix_calls_no_llm(cx, liner, session, events):
    did = await base_draft(cx, liner, session, edits={})
    cards = len(events)
    r = await call("generate.run", {**run_args(), "base_draft_id": did}, cx)
    assert not r.ok and r.error == NOTHING_TO_FIX
    assert len(liner.requests) == 2 and session.query(ScheduleDraft).count() == 1 and len(events) == cards


def _used(session, did: int) -> None:
    get_draft(session, did).used_at = datetime.now(UTC)


def _waiting(session, did: int) -> None:
    approvals.create(session, kind="first_save", title="사무동", reasons_json=["first_save"], schedule_id=None,
                     draft_id=did, base_version=0, summary_json={}, diff_json=[], snapshot_json={}, conditions_json=[],
                     changes_json=[], status="pending", request="사무동", chat_session_id=None,
                     requested_by="에이전트", requested_kind="agent")


def _other_chat(session, did: int) -> None:
    get_draft(session, did).chat_session_id = chats.create_chat(session, user_id=1).id


@pytest.mark.parametrize(("close", "message"), [
    (_used, USED_DRAFT_MESSAGE), (_waiting, WAITING_DRAFT_MESSAGE), (_other_chat, OTHER_CHAT_DRAFT_MESSAGE),
], ids=["used", "waiting", "other_chat"])
async def test_run_refuses_a_base_draft_that_is_not_this_chats_open_draft(cx, liner, session, close, message):
    """저장했거나 승인을 기다리거나 다른 대화의 초안은 바탕으로 쓰지 않는다 — out.submit_change 와 같은 글, LLM 은 부르지 않는다."""
    did = await base_draft(cx, liner, session)
    close(session, did)
    session.commit()
    r = await call("generate.run", {**run_args(), "base_draft_id": did}, cx)
    assert not r.ok and r.error == message and len(liner.requests) == 2 and session.query(ScheduleDraft).count() == 1


async def test_fit_on_an_imported_draft_is_refused(cx, liner, session):
    """파일에서 가져온 초안(검토 칸에 import)은 맞춰 달라고 할 수 없다 — 파일의 기간을 LLM 이 바꾸지 않는다. LLM 은 부르지 않는다."""
    from app.harness.checks import CheckReport
    from app.store.drafts import create_draft
    from tests.schedules import sample

    meta = {"read_by": "file", "method": "표에서 읽음 · 머리줄 1행", "held": [], "promised": False, "cells": {}}
    did = create_draft(session, chat_session_id=cx.chat_session_id, domain="construction", level="L3", schedule=sample(),
                       conditions=[], report=CheckReport([], [], []), assumptions=[], imported=meta)
    r = await call("generate.run", {**run_args(), "base_draft_id": did}, cx)
    assert not r.ok and r.error == ("파일에서 가져온 초안은 맞춰 달라고 할 수 없습니다 — 파일의 기간을 바꾸지 않습니다. "
                                    "초안 검토에서 직접 고쳐 주세요.")
    assert liner.requests == [] and session.query(ScheduleDraft).count() == 1


async def test_run_refuses_a_missing_base_draft(cx, liner, session):
    r = await call("generate.run", {**run_args(), "base_draft_id": 99}, cx)
    assert not r.ok and r.error == NO_DRAFT_MESSAGE and liner.requests == []


async def test_run_refuses_a_base_draft_whose_review_edits_cannot_apply(cx, liner, session):
    did = await base_draft(cx, liner, session, edits={"removed": ["없는작업"], "start_pins": {}, "finish_pins": {}})
    r = await call("generate.run", {**run_args(), "base_draft_id": did}, cx)
    assert not r.ok and r.error == "없는 작업입니다: 없는작업" and len(liner.requests) == 2


def test_agent_is_told_what_to_do_with_the_fit_button_text():
    """검토 창의 [에이전트에게 맞춰 달라고 하기]가 보내는 글과 그때 부를 호출이 지시문에 있다. 그 글은 서버가 단추 글로
    알아보는 글(gates.FIT_BUTTON — 화면의 fitText 가 이 정규식과 맞는지 본다)과 같다."""
    from app.agent.gates import FIT_BUTTON
    from app.agent.generation_steps import PROMPTS

    sentence = "초안(#n)의 지킬 수 없는 날짜와 남은 위반을 맞춰 줘."
    system = (PROMPTS / "system.md").read_text(encoding="utf-8")
    line = next(x for x in system.splitlines() if f"`{sentence}`" in x)
    assert "generate__run(base_draft_id=n" in line and "턴을 끝낸다" in line
    assert FIT_BUTTON.fullmatch(sentence.replace("#n", "#12")).group(1) == "12"
