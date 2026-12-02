"""마일스톤이 보이는 자리에 옛 말이 남지 않는다(마일스톤 위젯 설계 3-14절 · 부록 1 의 범위).

용어 Task 마다 자기 파일을 SCOPE(파일·폴더 통째)나 LINES(needle 이 든 줄만)에 더한다 — 더하면 실패, 고치면 통과.
.py 는 docstring 과 주석만 있는 줄(#)을 빼고, 그 밖은 주석만 있는 줄(//, *, /*, {/*)을 뺀다. 코드 줄 끝의 주석은 본다.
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
]
LINES: dict[str, str] = {}  # 그 파일에서 needle 이 든 줄만 본다(다른 기능의 말이 같은 파일에 있다) — 뒤 Task 가 더한다
EXTRA: dict[str, str] = {}  # 파일마다 OLD 에 더해 볼 옛 말(판정 R-15) — 뒤 Task 가 더한다
SUFFIXES = {".py", ".ts", ".tsx", ".css", ".md"}
_COMMENT_ONLY = re.compile(r"^\s*(#|//|\*|/\*|\{/\*)")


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
    return [
        (n, line.strip())
        for n, line in enumerate(text.splitlines(), 1)
        if n not in skip and not _COMMENT_ONLY.match(line) and (needle is None or needle in line) and pattern.search(line)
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
