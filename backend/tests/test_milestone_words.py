"""마일스톤이 보이는 자리에 옛 말이 남지 않는다(마일스톤 위젯 설계 3-14절 · 부록 1 의 범위).

용어 Task 마다 자기 파일을 SCOPE(파일·폴더 통째)나 LINES(needle 이 든 줄만)에 더한다 — 더하면 실패, 고치면 통과.
.py 는 docstring 과 주석만 있는 줄(#)을 빼고, .ts·.tsx·.css 는 주석만 있는 줄(//, *, /*, {/*)을 뺀다. .md 는 아무 줄도
빼지 않는다(「## …」 머리 줄도 본다). 코드 줄 끝의 주석은 본다.
"""

import ast
import re
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
FRONTEND = ROOT / "frontend"
OLD = (r"약속|지킬 전망|늦을 전망|빠듯|기준 계획|남은 날|까닭|못 박|일찍|끝남|그날|예상일|지금 예상|한 줄 흐름|오늘\(기준일\)"
       r"|이르는 작업|기록된 지연|반영하지 않은|마일스톤 흐름|흐름 기간|마일스톤 현황|마일스톤 창")
SCOPE = [  # 파일 통째(폴더는 그 아래 *.py·*.ts·*.tsx·*.css·*.md, 시험 파일 *.test.* 과 __fixtures__ 는 뺀다)
    "backend/app/programs/milestones", "backend/app/tools/data/read_milestones.py", "backend/app/programs/export/book_milestones.py",
    "backend/app/programs/devconsole/harness_milestones.py", "backend/app/agent/prompts/guides/milestones.md",  # Task 2
    "backend/app/programs/conditions/words.py",  # Task 4: 조건 종류 이름(용어 표 77~79)
    "frontend/src/shared/milestones", "frontend/src/programs/export/pdf/MilestonePages.tsx",
    "frontend/src/programs/conditions/labels.ts", "frontend/src/programs/progress/KpiRow.tsx",  # Task 4: 조건 종류 이름 · KPI 줄
    "frontend/src/programs/progress/milestones",  # Task 3 · Task 7(창의 본문이 공정률 창의 위젯으로 옮겨 왔다)
]
LINES: dict[str, str] = {  # 그 파일에서 needle 이 든 줄만 본다(다른 기능의 말이 같은 파일에 있다) — 뒤 Task 가 더한다
    "frontend/src/programs/export/StepOptions.tsx": "ms",  # Task 3: msPlan · msDone · msWhy 줄
    "backend/app/harness/checks.py": "시작이",  # Task 4: start_on 위반 글(용어 표 80)
    "frontend/src/shared/schedule/format.ts": "early",  # Task 4: 스케줄표 상태 「앞섬」(용어 표 81 · 부록 3)
    "backend/app/programs/export/book_gantt.py": "early",  # Task 4: 엑셀 상태(용어 표 82)
    "backend/app/tools/ui/open_window.py": "milestones(",  # Task 8: open_window 설명의 milestones(용어 표 74)
    "backend/app/agent/prompts/system.md": "milestones",  # Task 8: 프로그램 목록(용어 표 75)
}
EXTRA: dict[str, str] = {  # 파일마다 OLD 에 더해 볼 옛 말(판정 R-15) — 뒤 Task 가 더한다
    "frontend/src/programs/export/StepOptions.tsx": "계획 마일스톤|끝난 것|왜 상자",  # Task 3: 용어 표 66 · 67
    "frontend/src/shared/schedule/format.ts": "선행",  # Task 4: 「선행 -2일」 · 거르기 「선행」(칸 이름 「선행」은 columns.tsx 에 그대로)
    "backend/app/programs/export/book_gantt.py": "선행",  # Task 4
    "backend/app/programs/conditions/words.py": r"\"finish_by\": \"완료 기한\"|\] 기한 ",  # Task 4: 78번 「{id} 기한」 · 77번 고정 「완료 기한」
    "frontend/src/programs/conditions/labels.ts": r"`완료 기한 |'완료 기한 날짜|\} 기한 ",  # Task 4: 77 · 78번(대체어 기본값 '완료 기한' 만 남는다)
    "frontend/src/programs/progress/KpiRow.tsx": "준공 여유|기한 넘김",  # Task 4: 83 · 84번
}
SUFFIXES = {".py", ".ts", ".tsx", ".css", ".md"}
_SOURCE_COMMENT = re.compile(r"^\s*(//|\*|/\*|\{/\*)")
_COMMENT_ONLY = {".py": re.compile(r"^\s*#"), ".ts": _SOURCE_COMMENT, ".tsx": _SOURCE_COMMENT, ".css": _SOURCE_COMMENT}  # .md 는 없음


def _docstring_lines(text: str) -> set[int]:
    """모듈 · 클래스 · 함수 docstring 이 차지하는 줄 번호(1부터)."""
    out: set[int] = set()
    for node in ast.walk(ast.parse(text)):
        if isinstance(node, (ast.Module, ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef)) and node.body:
            first = node.body[0]
            if isinstance(first, ast.Expr) and isinstance(first.value, ast.Constant) and isinstance(first.value.value, str):
                out.update(range(first.lineno, first.end_lineno + 1))
    return out


def old_words(path: Path, needle: str | None = None, extra: str = "") -> list[tuple[int, str]]:
    """path 에서 옛 말이 든 줄(번호, 글). needle 이 있으면 그것이 든 줄만 본다."""
    text = path.read_text(encoding="utf-8")
    skip = _docstring_lines(text) if path.suffix == ".py" else set()
    pattern = re.compile(OLD + (f"|{extra}" if extra else ""))
    comment = _COMMENT_ONLY.get(path.suffix)
    return [
        (n, line.strip())
        for n, line in enumerate(text.splitlines(), 1)
        if n not in skip and not (comment and comment.match(line)) and (needle is None or needle in line) and pattern.search(line)
    ]


def _files(target: str) -> list[Path]:
    p = ROOT / target
    if p.is_file():
        return [p]
    return sorted(f for f in p.rglob("*") if f.suffix in SUFFIXES and ".test." not in f.name and "__fixtures__" not in f.parts)


def old_words_in(target: str) -> list[str]:
    files = _files(target)
    assert files, f"훑을 파일이 없다: {target}"
    return [f"{f.relative_to(ROOT)}:{n}: {line}" for f in files
            for n, line in old_words(f, LINES.get(target), EXTRA.get(target, ""))]


@pytest.mark.skipif(not FRONTEND.is_dir(), reason="frontend 폴더가 없다(Docker backend 컨테이너)")
@pytest.mark.parametrize("target", [*SCOPE, *LINES])
def test_no_old_words_on_milestone_surfaces(target):
    assert old_words_in(target) == []


def test_old_words_sees_code_and_trailing_comments_but_not_docstrings(tmp_path):
    f = tmp_path / "x.py"
    f.write_text('"""약속 docstring"""\n# 약속 주석\nA = "약속"\nB = 1  # 까닭\nC = "Plan"\n', encoding="utf-8")
    assert old_words(f) == [(3, 'A = "약속"'), (4, "B = 1  # 까닭")]
    assert old_words(f, needle="B") == [(4, "B = 1  # 까닭")]
    assert old_words(f, extra="Plan") == [(3, 'A = "약속"'), (4, "B = 1  # 까닭"), (5, 'C = "Plan"')]


def test_old_words_reads_markdown_headings_and_skips_only_source_comments(tmp_path):
    """.md 는 「## …」 머리 줄도 본다(주석이 아니다). .ts 는 주석만 있는 줄을 빼고, .py 의 「//」 줄은 뺄 까닭이 없어 본다."""
    md = tmp_path / "guide.md"
    md.write_text("## 마일스톤(약속한 날)\n- 사유는 사실만\n", encoding="utf-8")
    assert old_words(md) == [(1, "## 마일스톤(약속한 날)")]
    ts = tmp_path / "x.ts"
    ts.write_text("// 약속\n * 까닭\nconst a = '끝남';\n", encoding="utf-8")
    assert old_words(ts) == [(3, "const a = '끝남';")]
    py = tmp_path / "y.py"
    py.write_text('A = 1\n# 약속\nB = "// 까닭"\n', encoding="utf-8")
    assert old_words(py) == [(3, 'B = "// 까닭"')]


def test_the_only_old_words_left_are_search_keywords():
    """옛말(「약속한 날」 · 「약속」)이 코드에 남는 곳은 안내를 고르는 찾는 말뿐이다(사용자가 「약속」이라고 쳐도 찾게 — 용어 표 76)."""
    from app.agent.context import _GUIDE_RULES

    rule = next(r for r in _GUIDE_RULES if r[0] == "milestones")
    # 판정 R-29: 맨 「기한」을 빼고 마일스톤 말(마일스톤 기한 · 기한 대비 · 기한 내 · 지연 전망 · Plan 대비)로 좁혔다(물음은 소문자로 본다).
    # 판정 R-39: 맨 「기한 내」도 「준공 기한 내로」를 잡아 「마일스톤 기한 내」로 좁혔다.
    assert rule == ("milestones", ("마일스톤", "마일스톤 기한", "마일스톤 추적", "기한 대비", "마일스톤 기한 내", "지연 전망", "plan 대비",
                                   "약속한 날", "약속", "지키고"), ("progress",))
    assert "기한" not in rule[1] and "기한 내" not in rule[1]
