"""연결 자료 등록부 — 학습기의 규칙표 · 값 목록 · 프롬프트와 화면 고르개(GET /api/reports/bindings)가 한 곳에서 나온다."""

import re
from pathlib import Path
from typing import get_args

from app.programs.reports import learn_outline, learner, registry, schemas

PROGRAMS = Path(__file__).resolve().parents[3] / "frontend" / "src" / "programs"


def test_registry_has_the_ten_old_bindings_and_one_place_feeds_the_learner():
    old = {"summary_prose", "kpi_summary", "wbs_table", "milestone_table", "s_curve_month", "spi_trend", "delay_table",
           "lookahead_3w", "scenario_compare", "manual_input"}
    assert old <= registry.ids() == learn_outline.VALID_BINDINGS
    assert sorted(registry.ids()) == learner.LEARN_SCHEMA["properties"]["sections"]["items"]["properties"]["data_binding"]["enum"]
    assert all(f"- {s.id} (block_kind='{s.kind}')" in learner.SYSTEM_PROMPT for s in registry.specs())
    assert {s.group for s in registry.specs()} <= set(registry.GROUPS)
    assert {s.id for s in registry.specs() if s.half} >= {"summary_prose", "manual_input", "kpi_summary", "s_curve_month", "spi_trend"}
    assert not registry.allows_half("wbs_table") and not registry.allows_half("없는것") and registry.kind_of("없는것") == "manual"


def test_old_rules_keep_their_order_behind_the_new_rows():
    assert learn_outline.RULES[len(registry.learn_rules()):] == learn_outline._OLD_RULES
    assert learn_outline.infer_binding("5. 주요 마일스톤 추적") == ("table", "milestone_table")


def test_bindings_api_lists_groups_in_order(client, admin):
    got = client.get("/api/reports/bindings", headers=admin).json()
    assert got["groups"] == list(registry.GROUPS) and [i["id"] for i in got["items"]] == [s.id for s in registry.specs()]
    assert client.get("/api/reports/bindings").status_code == 401


def test_every_registered_binding_has_a_screen_name_and_a_learner_rule():
    """등록부에 줄을 더하면 화면 이름 · 프롬프트 설명 · 학습 규칙(낱말)이 함께 있어야 한다 — 하나라도 빠지면 여기서 걸린다.
    직접 입력은 규칙이 못 맞출 때의 값이라 낱말이 없다. 여는 창은 화면에 있는 프로그램 id 만."""
    ruled = {binding for _words, _kind, binding in learn_outline.RULES}
    programs = {m.group(1) for p in PROGRAMS.glob("*/index.ts")
                if (m := re.search(r"^\s*id:\s*'([^']+)'", p.read_text(encoding="utf-8"), re.MULTILINE))}
    for s in registry.specs():
        assert s.label.strip() and s.hint.strip(), s.id
        # Task 28 고침 1(I2): ⑩ visual_tables 는 일부러 낱말이 없다(확실한 낱말이 없다 — LLM 길로만 이어진다, R-37)
        assert s.id in ("manual_input", "visual_tables") or s.id in ruled, f"{s.id} 의 학습 낱말이 규칙표에 없습니다"
        assert s.window is None or s.window in programs, f"{s.id} 의 창 {s.window} 이 화면 프로그램에 없습니다"
        assert s.kind in learn_outline.VALID_BLOCK_KINDS, f"{s.id} 의 종류 {s.kind} 는 블록 종류가 아닙니다"
    assert len(registry.specs()) == len(registry.ids())  # 같은 id 가 두 번 없다
    assert set(get_args(registry.Kind)) == set(get_args(schemas.BlockKind)) == learn_outline.VALID_BLOCK_KINDS


def test_manual_input_stays_last_in_the_picker_and_the_prompt():
    """「그 밖」 묶음에 줄이 더해져도 직접 입력은 맨 끝 — 프롬프트의 manual_input 줄이 「위 ChronOS 공정 데이터와 무관한」
    으로 그 위의 슬롯 줄 전부를 가리키고, 화면 고르개에서도 묶음 끝에 선다."""
    slots = [line for line in learner.SYSTEM_PROMPT.splitlines() if re.match(r"- \w+ \(block_kind='", line)]
    assert registry.specs()[-1].id == "manual_input"
    assert slots[-1].startswith("- manual_input (") and len(slots) == len(registry.specs())
