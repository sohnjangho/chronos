"""나가는 글에 건설 말이 남지 않는다(일반 일정 용어 계획 — PM 결정 12-03, 모든 분야가 일반 일정 말을 쓴다).

용어 Task 마다 자기 파일·폴더를 SCOPE 에 더한다 — 더하면 실패, 고치면 통과(test_milestone_words.py 와 같은 방식).
들어오는 말(입력 인식) · 저장 열쇠 · 분야·시험 자료 · 옛 보고서 고정 자료는 ALLOW 에 그 파일의 줄 정규식으로 봐준다
(None = 파일 통째). .py 는 docstring 과 주석만 있는 줄을, .ts·.tsx·.css 는 주석만 있는 줄을 뺀다. .md 는 아무 줄도
빼지 않는다. 코드 줄 끝의 주석은 본다.
"""

import re
from datetime import date
from pathlib import Path

import pytest

from tests.test_milestone_words import _COMMENT_ONLY, SUFFIXES, _docstring_lines

ROOT = Path(__file__).resolve().parents[2]
FRONTEND = ROOT / "frontend"
RETIRED = r"준공|공정률|공정표|주공정|공종|착공|시공사|공정 (?:보고서|요약|지표|성과|흐름|수치|계획가|차이|효율)|공기 준수|건설·플랜트|건설·제조|건설 현장"
SCOPE: list[str] = [  # 파일 통째(폴더는 그 아래 SUFFIXES, 시험 파일 · __fixtures__ · testKit 은 뺀다) — 뒤 Task 가 더한다
    "backend/app/domains/loader.py", "backend/app/programs/conditions/words.py",  # Task 1
    "backend/app/agent/prompts", "backend/app/tools", "backend/app/agent/context.py", "backend/app/agent/must_ask.py",  # Task 2
    "backend/app/agent/ops.py", "backend/app/agent/loop.py", "backend/app/agent/proposals.py",
    "backend/app/agent/generation_build.py", "backend/app/llm/fake.py",
    "backend/app/harness/checks.py", "backend/app/core/delay.py", "backend/app/store/visuals.py",  # Task 3
    "backend/app/programs/export/book.py", "backend/app/programs/export/book_more.py",
    "backend/app/files/schedule_import.py", "backend/app/files/schedule_reading.py",
    "backend/app/programs/projects/service.py", "backend/app/outreach/site_name.py",
    "backend/app/programs/contacts/csv_import.py", "backend/app/programs/contacts/service.py",
    "backend/app/programs/progress/field.py", "backend/app/outreach/voice/instructions.py",
    "backend/app/outreach/text/instructions.py", "backend/app/outreach/worker.py", "backend/app/outreach/harness",
    "backend/app/outreach/drafting.py", "backend/app/programs/devconsole/catalog.py",
    "backend/app/programs/devconsole/harness_milestones.py", "backend/app/programs/devconsole/harness_live.py",
    "backend/app/programs/devconsole/harness_fixes.py", "backend/app/programs/devconsole/harness_reports.py",
    "backend/app/programs/reports", "frontend/src/programs/reports", "frontend/src/shared/reports",  # Task 4
    "frontend/src/os", "frontend/src/programs/progress", "frontend/src/programs/chat",  # Task 5
    "frontend/src/programs/approvals", "frontend/src/programs/compare", "frontend/src/programs/conditions",
    "frontend/src/programs/cpm", "frontend/src/programs/delays", "frontend/src/programs/explorer",
    "frontend/src/programs/points", "frontend/src/programs/settings", "frontend/src/programs/devconsole",
    "frontend/src/programs/contacts", "frontend/src/programs/projects", "frontend/src/programs/library",
    "frontend/src/programs/export", "frontend/src/shared",
]
ALLOW: dict[str, str | None] = {  # 경로 → 그 파일에서 봐주는 줄의 정규식(None = 파일 통째)
    "backend/app/agent/context.py": r'^\s*\("(actuals|import)", \(|AXIS_ORDER',  # 입력 인식 · 저장 열쇠
    "backend/app/agent/generation_build.py": r'"착공", "착공일"',  # 입력 인식(START_LABELS)
    "backend/app/agent/prompts/extract.md": r"착공|준공",  # 입력 인식(조건 뽑기)
    "backend/app/agent/prompts/import_detect.md": None,  # 입력 인식(올린 파일 판정)
    "backend/app/agent/prompts/import_read.md": None,  # 입력 인식(올린 파일 판정)
    "backend/app/agent/prompts/import_cells.md": None,  # 입력 인식(올린 파일 판정)
    "backend/app/tools/ui/open_window.py": r"옛 이름 공정률",  # 입력 인식(창 이름 옛 별칭)
    "backend/app/agent/prompts/system.md": r"사용자가 「준공」",  # 입력 인식(새 줄: 옛 말도 알아듣는다)
    "backend/app/agent/prompts/outreach_draft.md": r"상대\(이름·담당·협력사·공종·언어\)",  # 저장 열쇠(drafting.py 의 자료 열쇠 「공종」, 판정 G-2)
    "backend/app/programs/reports/learn_outline.py": r'^\s*\(\("',  # 입력 인식(RULES)
    "backend/app/programs/reports/learner.py": r"건설 공정 보고서 양식도 읽는다",  # 입력 인식(학습기는 옛 건설 양식도 읽는다 — 용어 표 28)
    "backend/app/programs/reports/registry.py": r"words=\(",  # 입력 인식
    "backend/app/programs/reports/columns.py": None,  # 입력 인식(COL_WORDS)
    "backend/app/programs/reports/generator.py": r'"준공 차이"',  # 입력 인식(옛 양식 열, 판정 G-4)
    "backend/app/programs/reports/export.py": r'aria-label="월간 공정률 S-커브"',  # 옛 보고서 고정 자료
    "frontend/src/programs/reports/ReportCharts.tsx": r'aria-label="월간 공정률 S-커브"',  # 옛 보고서 고정 자료(판정 G-3)
    "backend/app/outreach/site_name.py": r"^CONSTRUCTION_WORDS",  # 입력 인식
    "backend/app/programs/contacts/csv_import.py": r"^COLUMNS = ",  # 입력 인식
    "backend/app/outreach/harness": r"공종",  # 협력사를 상대로 한 AI 범위 규칙(상대가 쓰는 말 — 사람 화면에 나오지 않는 내부 규칙)
    "backend/app/outreach/drafting.py": r'"공종": _hide',  # LLM 에 주는 자료 열쇠(outreach_draft.md 와 같은 열쇠, 판정 G-2)
    "backend/app/programs/devconsole/harness_live.py": r"_act\(|Activity\(|Condition\(|GEN_FINISH|\"label\": \"착공일\"|ImportedRows|_file\(",  # 분야·시험 자료
    "backend/app/programs/devconsole/harness_fixes.py": r"IMPORT_ROWS|ImportedRows|\"label\": \"착공일\"|\(7, \"준공\"",  # 분야·시험 자료
    "backend/app/programs/devconsole/harness_milestones.py": r"Activity\(",  # 분야·시험 자료
    "backend/app/programs/devconsole/catalog.py": r"Condition\(|WbsNode\(|Activity\(",  # 분야·시험 자료
    "backend/app/files/classify.py": r"^(AXES|AGENT_AXES) = ",  # 저장 열쇠
    "backend/app/tools/data/set_file_axes.py": r"Axis = Literal|종류·공종·현장·시기·출처",  # 저장 열쇠
    "backend/app/tools/data/search_files.py": r'"공종": \[|종류·공종·현장·시기·출처',  # 저장 열쇠
    "backend/app/agent/prompts/guides/files.md": r"종류·공종·현장·시기·출처",  # 저장 열쇠
    "backend/app/agent/prompts/classify_file.md": r"trade\(공종\)|공정표",  # 저장 열쇠(축 값)
    "frontend/src/programs/library/libraryApi.ts": r"^export const (AXES|AXIS_LABEL)",  # 저장 열쇠(AXIS_LABEL 은 열쇠 → 화면 이름 매핑)
    "frontend/src/programs/progress/index.ts": r"aliases: \['공정률'\]",  # 입력 인식(찾기 옛 이름)
    "frontend/src/shared/files/FileChip.tsx": r"for \(const key of \[",  # 저장 열쇠
}


def retired_lines(path: Path, allow: str | None = None) -> list[tuple[int, str]]:
    """path 에서 옛 건설 말이 든 줄(번호, 글). allow 정규식에 맞는 줄은 봐준다."""
    text = path.read_text(encoding="utf-8")
    skip = _docstring_lines(text) if path.suffix == ".py" else set()
    comment = _COMMENT_ONLY.get(path.suffix)
    pattern, kept = re.compile(RETIRED), re.compile(allow) if allow else None
    return [
        (n, line.strip())
        for n, line in enumerate(text.splitlines(), 1)
        if n not in skip and not (comment and comment.match(line)) and pattern.search(line) and not (kept and kept.search(line))
    ]


def _skipped(f: Path) -> bool:
    name = f.name
    return (".test." in name or (name.startswith("test_") and f.suffix == ".py") or "__fixtures__" in f.parts
            or name.startswith("testKit") or name.endswith("Kit.ts"))


def _files(target: str) -> list[Path]:
    p = ROOT / target
    if p.is_file():
        return [p]
    return sorted(f for f in p.rglob("*") if f.suffix in SUFFIXES and not _skipped(f))


def retired_in(target: str) -> list[str]:
    files = _files(target)
    assert files, f"훑을 파일이 없다: {target}"
    out = []
    for f in files:
        rel = f.relative_to(ROOT).as_posix()
        key = next((k for k in ALLOW if rel == k or rel.startswith(k + "/")), rel)  # 폴더 키는 그 아래 파일 모두에 건다
        if key in ALLOW and ALLOW[key] is None:
            continue
        out += [f"{rel}:{n}: {line}" for n, line in retired_lines(f, ALLOW.get(key))]
    return out


@pytest.mark.skipif(not FRONTEND.is_dir(), reason="frontend 폴더가 없다(Docker backend 컨테이너)")
@pytest.mark.parametrize("target", SCOPE)
def test_no_retired_words_on_output(target):
    assert retired_in(target) == []


def test_retired_lines_skips_comments_docstrings_and_allowed(tmp_path):
    f = tmp_path / "x.py"
    f.write_text('"""준공 docstring"""\n# 준공 주석\nA = "준공"\nB = "완료일"  # 공정률\nC = "착공"\n', encoding="utf-8")
    assert retired_lines(f) == [(3, 'A = "준공"'), (4, 'B = "완료일"  # 공정률'), (5, 'C = "착공"')]
    assert retired_lines(f, allow=r"착공") == [(3, 'A = "준공"'), (4, 'B = "완료일"  # 공정률')]
    md = tmp_path / "guide.md"
    md.write_text("## 공정표\n- 일정표 가져오기\n", encoding="utf-8")
    assert retired_lines(md) == [(1, "## 공정표")]


def test_deadline_label_is_general_but_packs_may_override():
    from app.domains.loader import DisplaySpec, load
    from app.store.view import deadline_label_of

    assert DisplaySpec().deadline_label == "완료 기한"
    assert deadline_label_of("construction") == "완료 기한"
    assert deadline_label_of("rnd") == "완료 기한" and deadline_label_of("general") == "완료 기한"
    assert deadline_label_of("manufacturing") == "납기"  # 묶음이 덮어쓴다 — 장치는 남는다(PM 확인 3)
    c = load("construction")
    assert (c.terms["start"], c.terms["deadline"]) == ("시작", "완료 기한")
    assert {"착공 준비·가설", "준공 준비", "사용승인·준공 검사"} <= {n.name for n in c.wbs_template}  # 분야 자료는 그대로


def test_condition_words_for_construction_say_완료_기한():
    from app.programs.conditions import words
    from app.store.view import deadline_label_of

    text = words.condition_text("finish_by", {"date": "2027-04-09"}, [], deadline_label_of("construction"))
    assert "완료 기한" in text and "준공" not in text
    finish = (date(2027, 8, 13), date(2027, 7, 2))
    now = words.agent_request("시험 일정", [], finish, [])
    changed = words.agent_request("시험 일정", [{"id": "in.crane", "name": "타워크레인", "before": "1대", "after": "2대"}], finish, [])
    assert "지금 완료일 " in now and "계산하면 완료일 " in changed
    assert "준공" not in now and "준공" not in changed


def test_guide_rules_still_hear_construction_words():
    from app.agent import context, generation_build
    from app.agent.context import UiContext

    rules = {name: words for name, words, _ in context._GUIDE_RULES}
    assert {"공정률", "진도율"} <= set(rules["actuals"]) and {"공정표", "일정표 파일"} <= set(rules["import"])
    assert {"착공", "착공일", "시작일"} <= generation_build.START_LABELS and generation_build.START_LABEL == "시작일"
    ui = UiContext(None, None, None)
    for old, new, guide in (("공정률 몇 %야?", "진도율 몇 %야?", "actuals"), ("공정표 파일 가져와", "일정표 파일 가져와", "import"),
                            ("준공이 늦어졌어", "완료일이 늦어졌어", "delay")):
        assert guide in context.select_guides(old, ui, False) and guide in context.select_guides(new, ui, False)


def test_system_prompt_tells_general_words():
    from app.agent import context

    prompt = context.system_prompt()
    assert "일정 말은 분야와 상관없이 일반 말로 한다: 완료일(프로젝트 끝 날짜) · 완료 기한 · 진도율 · 일정표" in prompt
    assert "사용자가 「준공」 · 「공정률」 · 「공정표」 · 「주공정」 · 「공종」 · 「착공」이라고 써도 알아듣고, 답은 일반 말로 한다" in prompt


def test_contacts_csv_accepts_both_trade_headers():
    from app.programs.contacts import csv_import

    assert csv_import.COLUMNS["공종"] == csv_import.COLUMNS["작업 분류"] == "trade"


def test_levels_yaml_descriptions_are_general():
    text = (ROOT / "backend/app/domains/levels.yaml").read_text(encoding="utf-8")
    assert re.search(RETIRED, text) is None


def test_learner_still_reads_construction_headings():
    from app.programs.reports.learn_outline import infer_binding

    for heading, binding in (("공종별 공정률", "wbs_table"), ("준공전망", "milestone_table"), ("공정지표", "kpi_summary"),
                             ("WBS 묶음별 진도율", "wbs_table"), ("완료 전망", "milestone_table"), ("핵심 일정 지표", "kpi_summary")):
        assert infer_binding(heading)[1] == binding, heading


def test_builtin_templates_speak_general_words():
    from app.programs.reports.templates_builtin import builtin_template

    assert builtin_template("monthly").name == "기본 월간 진행 보고서"
    assert builtin_template("quarterly").name == "기본 분기별 진행 보고서"
    for cadence in ("monthly", "quarterly"):
        t = builtin_template(cadence)
        assert re.search(RETIRED, t.name) is None
        texts = [x for s in t.sections for x in (s.heading, s.section_prompt, *s.table_columns)]
        assert [x for x in texts if re.search(RETIRED, x)] == []
