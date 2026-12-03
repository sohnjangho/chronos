"""나가는 글에 건설 말이 남지 않는다(일반 일정 용어 계획 — PM 결정 12-03, 모든 분야가 일반 일정 말을 쓴다).

나무 전체를 본다: `backend/app` · `frontend/src` 의 SUFFIXES 파일과 `backend/app` 의 .yaml(판정 G-8). 뺄 것은 OUTSIDE(화면 묶음 ·
씨앗 · 개발 콘솔 시나리오 자료 · 화면 그림 · 건설 분야 자료)와 시험 쪽 파일(_skipped). 들어오는 말(입력 인식) · 저장 열쇠 ·
분야·시험 자료 · 옛 보고서 고정 자료는 ALLOW 에 그 파일의 줄 정규식으로 봐준다(None = 파일 통째) — 나가는 글은 넣지 않는다.
.py 는 docstring 과 주석만 있는 줄(삼중따옴표 글 안의 `#` 줄은 글이라 본다)을, .ts·.tsx·.css 는 주석만 있는 줄을, .yaml 은 `#`
줄을 뺀다. .md 는 아무 줄도 빼지 않는다. 코드 줄 끝의 주석은 본다.
"""

import io
import re
import tokenize
from datetime import date
from pathlib import Path

import pytest

from tests.test_milestone_words import _COMMENT_ONLY, SUFFIXES, _docstring_lines

ROOT = Path(__file__).resolve().parents[2]
FRONTEND = ROOT / "frontend"
RETIRED = r"준공|공정률|공정표|주공정|공종|착공|시공사|크리티컬 경로|공정 (?:보고서|요약|지표|성과|흐름|수치|계획가|차이|효율)|공기 준수|건설·플랜트|건설·제조|건설 현장"
TREE = ["backend/app", "frontend/src"]
TREE_SUFFIXES = SUFFIXES | {".yaml"}  # 판정 G-8 — yaml 의 이름표도 나가는 글
OUTSIDE = (  # 나무에서 뺀다(까닭)
    "backend/app/web",  # 화면 묶음(빌드 결과 — frontend/src 에서 본다)
    "backend/app/seed",  # 씨앗 자료(시연 일정 · 작업 이름 — 사용자 자료와 같은 자리)
    "backend/app/outreach/scenarios",  # 개발 콘솔 시나리오 자료(상대가 하는 말 — 입력)
    "frontend/src/assets",  # 그림 · 글꼴
    "backend/app/domains/construction",  # 건설 분야 자료(공종 목록 · 견본 일정, 판정 G-8)
)
_COMMENT_ONLY_ALL = {**_COMMENT_ONLY, ".yaml": re.compile(r"^\s*#")}
ALLOW: dict[str, str | None] = {  # 경로 → 그 파일에서 봐주는 줄의 정규식(None = 파일 통째). 모두 까닭 한 줄
    "backend/app/agent/context.py": r'^\s*\("(actuals|import)", \(|^AXIS_ORDER = ',  # 입력 인식(안내 고르기 낱말) · 저장 열쇠(축 이름)
    "backend/app/agent/generation_build.py": r'"착공", "착공일"',  # 입력 인식(START_LABELS)
    "backend/app/agent/prompts/extract.md": (  # 입력 인식(조건 뽑기 — 사용자가 쓴 시작·기한 말과 옛 사실 이름표)
        r'"착공 후 120일"|시작/착공/착수/발주|완료/준공/납품/취득 기한|"시작일" 또는 "착공일"|완료 기한\(준공·납품·취득 — 예: 「완료일 11월'),
    "backend/app/info/templates.yaml": r"착공예정일·실제착공일|stcnsSchedDay=착공예정일",  # 외부 API(건축HUB 인허가) 자료 칸 이름
    "backend/app/agent/prompts/import_detect.md": (  # 입력 인식(올린 표가 공정표인지 · 시트 이름 · 공종 묶음 줄을 알아보는 줄)
        r"올린 표가 공정표\(일정표\)인지|^- 공정표(: |가 아님: )|공정표가 아니어도 채운다|^- sheet: 공정표가 있는 시트|공종·층처럼"),
    "backend/app/agent/prompts/import_read.md": (  # 입력 인식(올린 공정표 그림·PDF 판독 · 공종 묶음 줄)
        r"올린 공정표 사진|공정표의 값으로만 본다|^공정표인가$|공종·층처럼"),
    "backend/app/agent/prompts/import_cells.md": r"올린 공정표 파일에서",  # 입력 인식(올린 파일 이름)
    "backend/app/tools/ui/open_window.py": r"옛 이름 공정률",  # 입력 인식(창 이름 옛 별칭)
    "backend/app/agent/prompts/system.md": r"사용자가 「준공」",  # 입력 인식(옛 말도 알아듣는다)
    "backend/app/agent/prompts/outreach_draft.md": r"상대\(이름·담당·협력사·공종·언어\)",  # 저장 열쇠(drafting.py 의 자료 열쇠, G-2)
    "backend/app/programs/reports/learn_outline.py": r'^\s*\(\("',  # 입력 인식(RULES)
    "backend/app/programs/reports/learner.py": (  # 입력 인식(학습기는 옛 건설 양식도 읽는다 — 용어 표 28 · t6-fixes 2)
        r"건설 공정 보고서 양식도 읽는다|올린 양식의 건설 말도 같은 슬롯이다: 공정률=진도율, 준공=완료일, 공종=작업 분류, 주공정=크리티컬 패스"),
    "backend/app/programs/reports/registry.py": r"words=\(",  # 입력 인식(학습 낱말)
    "backend/app/programs/reports/columns.py": r'^\s*("\w+": \[)?\("',  # 입력 인식(COL_WORDS — 원본 표 열 이름 낱말)
    "backend/app/programs/reports/generator.py": r'"준공 차이"',  # 입력 인식(옛 양식 열, 판정 G-4)
    "backend/app/programs/reports/export.py": r'aria-label="월간 공정률 S-커브"',  # 옛 보고서 고정 자료(판정 G-3)
    "frontend/src/programs/reports/ReportCharts.tsx": r'aria-label="월간 공정률 S-커브"',  # 옛 보고서 고정 자료(판정 G-3)
    "backend/app/outreach/site_name.py": r"^CONSTRUCTION_WORDS",  # 입력 인식(부를 이름에서 떼는 말)
    "backend/app/programs/contacts/csv_import.py": r"^COLUMNS = ",  # 입력 인식(CSV 머리)
    "backend/app/outreach/drafting.py": r'"공종": _hide',  # LLM 에 주는 자료 열쇠(outreach_draft.md 와 같은 열쇠, 판정 G-2)
    "backend/app/programs/devconsole/harness_live.py": (  # 분야·시험 자료(개발 콘솔 가짜 일정 · 올린 파일 줄)
        r"_act\(|Activity\(|Condition\(|GEN_FINISH|\"label\": \"착공일\"|ImportedRows|_file\("),
    "backend/app/programs/devconsole/harness_fixes.py": r"IMPORT_ROWS|ImportedRows|\"label\": \"착공일\"|\(7, \"준공\"",  # 분야·시험 자료
    "backend/app/programs/devconsole/harness_milestones.py": r"Activity\(",  # 분야·시험 자료
    "backend/app/programs/devconsole/catalog.py": r"Condition\(|WbsNode\(|Activity\(",  # 분야·시험 자료
    "backend/app/files/classify.py": r"^(AXES|AGENT_AXES) = ",  # 저장 열쇠(자료함 축)
    "backend/app/tools/data/set_file_axes.py": r"Axis = Literal|종류·공종·현장·시기·출처",  # 저장 열쇠(자료함 축)
    "backend/app/tools/data/search_files.py": r'"공종": \[|종류·공종·현장·시기·출처',  # 저장 열쇠(자료함 축)
    "backend/app/agent/prompts/guides/files.md": r"종류·공종·현장·시기·출처",  # 저장 열쇠(자료함 축)
    "backend/app/agent/prompts/classify_file.md": r"trade\(공종\)|공정표",  # 저장 열쇠(축 값)
    "frontend/src/programs/library/libraryApi.ts": r"^export const (AXES|AXIS_LABEL|VALUE_LABEL)",  # 저장 열쇠(AXIS_LABEL · VALUE_LABEL 은 저장 열쇠·값 → 화면 이름, G-15)
    "frontend/src/programs/progress/index.ts": r"aliases: \['공정률'\]",  # 입력 인식(찾기 옛 이름)
    "frontend/src/shared/files/FileChip.tsx": r"for \(const key of \[",  # 저장 열쇠(자료함 축)
}


def _string_body_lines(text: str) -> set[int]:
    """여러 줄 문자열(f-글 포함) 안의 줄 번호 — 첫 줄 다음부터. 그 줄의 `#` 는 주석이 아니라 글이다."""
    out: set[int] = set()
    starts: list[int] = []
    for tok in tokenize.generate_tokens(io.StringIO(text).readline):
        name = tokenize.tok_name[tok.type]
        if name == "FSTRING_START":
            starts.append(tok.start[0])
        elif name == "FSTRING_END":
            out.update(range(starts.pop() + 1, tok.end[0] + 1))
        elif tok.type == tokenize.STRING:
            out.update(range(tok.start[0] + 1, tok.end[0] + 1))
    return out


def retired_lines(path: Path, allow: str | None = None) -> list[tuple[int, str]]:
    """path 에서 옛 건설 말이 든 줄(번호, 글). allow 정규식에 맞는 줄은 봐준다."""
    text = path.read_text(encoding="utf-8")
    skip = _docstring_lines(text) if path.suffix == ".py" else set()
    in_string = _string_body_lines(text) if path.suffix == ".py" else set()
    comment = _COMMENT_ONLY_ALL.get(path.suffix)
    pattern, kept = re.compile(RETIRED), re.compile(allow) if allow else None
    return [
        (n, line.strip())
        for n, line in enumerate(text.splitlines(), 1)
        if n not in skip and not (comment and n not in in_string and comment.match(line)) and pattern.search(line)
        and not (kept and kept.search(line))
    ]


def _skipped(f: Path) -> bool:
    """시험 쪽 파일: 시험 · 고정 자료 폴더, 시험 파일, testKit, 시험 틀(vitest 를 import 하는 도우미 — 화면 코드는 하지 않는다)."""
    name = f.name
    return ("tests" in f.parts or "__fixtures__" in f.parts or ".test." in name or (name.startswith("test_") and f.suffix == ".py")
            or name.startswith(("testKit", "test-"))
            or (f.suffix in (".ts", ".tsx") and "from 'vitest'" in f.read_text(encoding="utf-8")))


def _files(target: str) -> list[Path]:
    p = ROOT / target
    if p.is_file():
        return [p]
    outside = tuple(ROOT / o for o in OUTSIDE)
    return sorted(f for f in p.rglob("*") if f.suffix in TREE_SUFFIXES and not any(f.is_relative_to(o) for o in outside)
                  and not _skipped(f))


def _allow_key(rel: str) -> str | None:
    return next((k for k in ALLOW if rel == k or rel.startswith(k + "/")), None)


def retired_in(target: str) -> list[str]:
    files = _files(target)
    assert files, f"훑을 파일이 없다: {target}"
    out = []
    for f in files:
        rel = f.relative_to(ROOT).as_posix()
        key = _allow_key(rel)
        if key is not None and ALLOW[key] is None:
            continue
        out += [f"{rel}:{n}: {line}" for n, line in retired_lines(f, ALLOW.get(key) if key else None)]
    return out


@pytest.mark.skipif(not FRONTEND.is_dir(), reason="frontend 폴더가 없다(Docker backend 컨테이너)")
@pytest.mark.parametrize("top", TREE)
def test_no_retired_words_anywhere(top):
    assert retired_in(top) == []


@pytest.mark.skipif(not FRONTEND.is_dir(), reason="frontend 폴더가 없다(Docker backend 컨테이너)")
def test_every_allow_entry_is_still_needed():
    """ALLOW 의 줄마다 그 파일에서 실제로 봐주는 줄이 있다 — 쓰이지 않는 허용이 남지 않게(좁게 둔다)."""
    for key, allow in ALLOW.items():
        path = ROOT / key
        assert path.is_file(), key
        if allow is not None:
            assert len(retired_lines(path)) > len(retired_lines(path, allow)), key


def _note_uses_retired(note: dict) -> list[str]:
    """알림 줄에서 옛 말을 쓴 글. 「…」 안은 말을 가리키는 것(「공정률」로 찾아도 된다)이라 보지 않는다."""
    texts = [note.get("title", ""), note.get("notice", ""), *(x for k in ("added", "fixed", "safety") for x in note.get(k) or [])]
    return [t for t in texts if re.search(RETIRED, re.sub(r"「[^」]*」", "", str(t)))]


def test_new_update_notes_are_general():
    """deploy/updates.jsonl 의 12-04 부터의 줄(이 계획과 그 뒤)은 화면 알림이라 일반 말로 쓴다."""
    import json

    planned = {"title": "일정 용어를 일반 말로 — 진도율 · 완료일 · 일정표",  # 계획 Task 6 Step 3 의 줄 — 통과해야 한다
               "notice": "모든 분야의 화면 · 에이전트 답 · 새 보고서가 일반 일정 말을 씁니다(진도율 · 완료일 · 완료 기한 · 일정표 · "
                         "크리티컬 패스 · 작업 분류). 「공정률」 · 「준공」처럼 써도 알아듣고, 찾기에 「공정률」을 치면 진도율 창이 "
                         "나옵니다. 이미 만든 보고서와 저장한 양식의 글은 그대로입니다."}
    assert _note_uses_retired(planned) == [] and _note_uses_retired({"notice": "공정률 창이 바뀌었습니다"}) != []
    path = ROOT / "deploy/updates.jsonl"
    if not path.is_file():
        pytest.skip("deploy/updates.jsonl 이 없다(Docker backend 컨테이너)")
    for line in path.read_text(encoding="utf-8").splitlines():
        if line.strip() and (note := json.loads(line)).get("at", "") >= "2026-12-04":
            assert _note_uses_retired(note) == [], note.get("at")


def test_retired_lines_skips_comments_docstrings_and_allowed(tmp_path):
    f = tmp_path / "x.py"
    f.write_text('"""준공 docstring"""\n# 준공 주석\nA = "준공"\nB = "완료일"  # 공정률\nC = "착공"\n', encoding="utf-8")
    assert retired_lines(f) == [(3, 'A = "준공"'), (4, 'B = "완료일"  # 공정률'), (5, 'C = "착공"')]
    assert retired_lines(f, allow=r"착공") == [(3, 'A = "준공"'), (4, 'B = "완료일"  # 공정률')]
    md = tmp_path / "guide.md"
    md.write_text("## 공정표\n- 일정표 가져오기\n", encoding="utf-8")
    assert retired_lines(md) == [(1, "## 공정표")]
    prompt = tmp_path / "prompt.py"  # 삼중따옴표 글 안의 `#` 줄(마크다운 제목)은 주석이 아니다
    prompt.write_text('P = """\n# 공정표 읽기\n"""\nQ = f"""\n# 준공 {1}\n"""\n# 공정표 주석\n', encoding="utf-8")
    assert retired_lines(prompt) == [(2, "# 공정표 읽기"), (5, "# 준공 {1}")]
    yml = tmp_path / "x.yaml"
    yml.write_text("# 준공 주석\nname: 공정률\n", encoding="utf-8")
    assert retired_lines(yml) == [(2, "name: 공정률")]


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


# ── Task 6: 앞 Task 검토에서 모은 고침(t6-fixes.md) ──────────────────────────────────────────────────────────
def test_project_name_conflicts_say_두_프로젝트():
    from app.programs.projects import service

    for msg in (service.NAME_TAKEN, service.TAKEN):
        assert "두 프로젝트를" in msg and "두 현장을" not in msg


def test_learner_prompt_maps_construction_headings_to_the_same_slots():
    from app.programs.reports import learner, registry

    line = "올린 양식의 건설 말도 같은 슬롯이다: 공정률=진도율, 준공=완료일, 공종=작업 분류, 주공정=크리티컬 패스"
    prompt = learner.SYSTEM_PROMPT
    assert registry.prompt_lines() in prompt and line in prompt
    assert prompt.index(registry.prompt_lines()) < prompt.index(line) < prompt.index("[자료와 지시]")  # 슬롯 목록 뒤 · 주입 방어 앞


def test_report_generator_and_hints_speak_general_words(session):
    from app.programs.progress import service as progress_service
    from app.programs.reports import generator, registry
    from app.programs.reports.bindings.delay_analysis import RESP
    from app.programs.reports.schemas import StyleMemory
    from tests import schedules

    sid = schedules.store(session, schedules.sample())
    session.commit()
    txt = generator._deterministic_summary("현장", "monthly", "2027년 4월", progress_service.progress(session, sid, "month"), [],
                                           StyleMemory())
    assert "선행 작업 관리" in txt and "선행 공정" not in txt
    assert generator._RESP_LABEL["ours"] == RESP["ours"] == "수행사"  # 고객 문서는 3인칭(G-10 · G-11)
    hint = {s.id: s.hint for s in registry.specs()}
    assert "일정 전체" in hint["visual_tables"] and "일정 데이터" in hint["manual_input"]
    assert [h for h in hint.values() if "공정" in h] == []


def test_outreach_scope_rules_say_작업_분류():
    from app.outreach.harness import rules_text

    for text in (rules_text._TRADE, rules_text._ALL_TRADES):
        assert "작업 분류" in text and "공종" not in text


def test_old_and_new_words_pick_the_same_guides():
    from app.agent import context
    from app.agent.context import UiContext

    ui = UiContext(None, None, None)
    for old, new, guide in (("공정률 몇 %야?", "진도율 몇 %야?", "actuals"), ("공정표 파일 가져와", "일정표 파일 가져와", "import"),
                            ("공정표 가져와", "일정표 가져와", "import"), ("공정표를 가져와", "일정표를 가져와", "import")):
        assert context.select_guides(old, ui, False) == context.select_guides(new, ui, False), (old, new)
        assert guide in context.select_guides(new, ui, False)


def test_approval_title_the_presentation_page_clicks_is_unchanged():
    """발표 페이지가 승인 상세 제목 「지연 반영안 (n건)」을 글로 부른다 — 두 곳의 이름이 그대로다(화면 쪽은 os/presentationNames.test.ts)."""
    from app.programs.delays import service
    from app.tools.respond import make_shortening

    assert service.DELAY_NAME == make_shortening.DELAY_NAME == "지연 반영안 ({}건)"


def test_import_prompts_role_lines_are_general():
    """올린 파일을 읽는 LLM 지시의 역할 줄도 다른 역할 줄(용어 표 28)과 같게 — 올린 파일의 「공정표」 · 「공종」 말은 입력 인식이라 남는다."""
    prompts = ROOT / "backend/app/agent/prompts"
    first = {name: (prompts / name).read_text(encoding="utf-8").splitlines()[0] for name in
             ("import_detect.md", "import_read.md", "import_cells.md")}
    assert first["import_detect.md"].startswith("너는 일정 계획가다.") and first["import_read.md"].startswith("너는 일정 계획가다.")
    assert first["import_cells.md"].startswith("너는 일정표 칸 해석기다.")
    assert all(ALLOW[f"backend/app/agent/prompts/{name}"] is not None for name in first)  # 파일 통째 허용 없음


def test_generation_repair_note_calls_the_computed_end_완료일():
    """고침 지시의 계산 결과는 끝 날짜(완료일)다 — 기한 이름(완료 기한 · 납기)이 아니다(G-7, 최종 검토 M-5)."""
    from types import SimpleNamespace

    from app.agent.generation import _Loop
    from app.domains.loader import load

    for domain in ("construction", "manufacturing"):
        me = SimpleNamespace(pack=load(domain), sent=set(), violation_note="")
        cpm = SimpleNamespace(critical_path=["A", "B"], finish=date(2027, 6, 30))
        note = _Loop.repair_note(me, SimpleNamespace(violations=[]), [], cpm)
        assert "코드가 계산한 결과: 완료일 2027-06-30, 크리티컬 패스 A → B" in note, note


def test_wbs_table_is_named_like_the_progress_window():
    """보고서의 WBS 표 이름은 진도율 창 위젯(「WBS 묶음별 진도율」)과 같은 「WBS 묶음별」 — 「작업 분류」는 공종의 새 이름으로만(G-13)."""
    from app.programs.reports import registry
    from app.programs.reports.templates_builtin import builtin_template

    spec = {s.id: s for s in registry.specs()}["wbs_table"]
    assert spec.label == "WBS 묶음별 진도율 표" and "작업 분류" not in spec.hint
    headings = [s.heading for c in ("monthly", "quarterly") for s in builtin_template(c).sections if s.data_binding == "wbs_table"]
    assert headings and all("WBS 묶음별" in h for h in headings), headings
