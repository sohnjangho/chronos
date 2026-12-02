"""양식 학습 실측: 견본 Word 둘을 실행 중인 서버(실제 LLM 이 연결된 격리 사본)에 올려 학습시키고, 「규칙의 초안 → LLM 이 정한 것」의
차이를 절마다 표로 찍는다(판정 R-37 — 낱말 규칙은 초안일 뿐이고 무엇에 이을지는 LLM 이 정한다).

사용(backend 폴더에서, 환경 변수로만 받는다):
    CHRONOS_URL=http://127.0.0.1:8218 CHRONOS_TOKEN=<로그인 토큰> CHRONOS_SCHEDULE_ID=<일정 id> \\
        .venv/bin/python scripts/probe_report_learning.py [monthly] [quarterly]

- 서버 주소 · 로그인 토큰 · 일정 id 는 환경 변수에서만 읽는다. 토큰은 Authorization 머리글에만 싣고 찍지 않으며 파일에 쓰지 않는다.
  이 스크립트는 LLM 키를 모른다 — LLM 은 서버가 제 연결로 부른다. `.env` 를 읽지 않는다.
- 하는 일: 견본(tests/fixtures/reports/*_sample.docx)을 자료함에 올리고(POST /api/files) 학습 API(POST /api/reports/templates/learn,
  저장하지 않음)를 부른다. 그 서버의 자료함에 견본 파일 한 줄이 남는다 — 실서버가 아니라 격리 사본에서 돌린다.
- 초안은 서버에 묻지 않고 이 저장소의 코드로 만든다(read_docx → build_outline — 서버가 만드는 초안과 같은 함수).
- 찍는 것: 절마다 제목 · 초안의 연결 자료 · 최종 연결 자료 · 누가 정했나(decided_by) · 까닭, 그리고 coverage.llm 과 알림.
  실패하면 HTTP 상태와 서버의 오류 글만 찍는다(요청 머리글 · 본문은 찍지 않는다).
- 시험이 이 파일을 부르지 않는다(네트워크).
"""

import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))  # 앱 패키지(app)를 찾게 한다

import httpx

from app.programs.reports.docx_reader import read_docx
from app.programs.reports.learn_outline import build_outline

SAMPLES = Path(__file__).resolve().parent.parent / "tests" / "fixtures" / "reports"
ENV_URL, ENV_TOKEN, ENV_SCHEDULE = "CHRONOS_URL", "CHRONOS_TOKEN", "CHRONOS_SCHEDULE_ID"
TIMEOUT_S = 120  # 학습 한 번(LLM 45초 한도)에 넉넉한 시간
NAMES = ("monthly", "quarterly")


def draft_of(path: Path) -> dict[str, str]:
    """제목 → 초안의 연결 자료(규칙만) — 서버의 학습기가 LLM 에 주는 초안과 같은 함수로."""
    read = read_docx(path)
    outline = build_outline(read.skeleton, title=read.title, docx=True)
    return {s.heading: s.data_binding for s in outline.sections}


def rows_of(draft: dict[str, str], outline: list[dict]) -> list[list[str]]:
    """표의 줄: 절이 된 줄 모두와, 싣지 않았지만 LLM 이 정한 줄(초안에서 뺀 것)."""
    rows = []
    for item in outline:
        if item["status"] == "dropped" and item.get("decided_by") != "agent":
            continue
        before = draft.get(item["heading"], "(초안에 없음)")
        after = item.get("data_binding") or "(싣지 않음)"
        mark = "" if before == after else "≠"
        rows.append([item["heading"], before, after, mark, item.get("decided_by", ""), item.get("reason", "")])
    return rows


def table(rows: list[list[str]]) -> str:
    head = ["제목", "초안", "최종", "", "누가", "까닭"]
    return "\n".join(" | ".join(cells) for cells in [head, *rows])


def _error(res: httpx.Response) -> str:
    """HTTP 상태와 서버의 오류 글만(본문 전체 · 머리글은 찍지 않는다)."""
    try:
        body = res.json()
        message = str(body.get("message") or body.get("detail") or "")[:200] if isinstance(body, dict) else ""
    except ValueError:
        message = ""
    return f"HTTP {res.status_code} {message}".strip()


def learn(client: httpx.Client, name: str, schedule_id: int) -> dict | str:
    """견본 하나를 올리고 학습 API 를 부른다. 실패하면 오류 글."""
    path = SAMPLES / f"{name}_sample.docx"
    up = client.post("/api/files", files=[("files", (path.name, path.read_bytes(), "application/octet-stream"))])
    if up.status_code != 200:
        return f"올리기 실패 — {_error(up)}"
    file_id = up.json()["items"][0]["file_id"]
    res = client.post("/api/reports/templates/learn", json={"file_id": file_id, "schedule_id": schedule_id})
    return res.json() if res.status_code == 200 else f"학습 실패 — {_error(res)}"


def main(argv: list[str]) -> int:
    url, token, schedule = (os.environ.get(k, "").strip() for k in (ENV_URL, ENV_TOKEN, ENV_SCHEDULE))
    names = [a for a in argv if a in NAMES] or list(NAMES)
    if not url or not token or not schedule.isdigit():
        print(f"환경 변수가 필요합니다: {ENV_URL}(서버 주소) · {ENV_TOKEN}(로그인 토큰) · {ENV_SCHEDULE}(일정 id, 숫자)")
        return 2
    with httpx.Client(base_url=url.rstrip("/"), headers={"Authorization": f"Bearer {token}"}, timeout=TIMEOUT_S) as client:
        for name in names:
            draft = draft_of(SAMPLES / f"{name}_sample.docx")
            got = learn(client, name, int(schedule))
            print(f"\n== {name}_sample.docx ==")
            if isinstance(got, str):
                print(got)
                continue
            rows = rows_of(draft, got.get("outline") or [])
            cov = got.get("coverage") or {}
            print(f"LLM: {cov.get('llm')} · 자료와 이은 절 {cov.get('bound')} · 직접 입력 {cov.get('manual')} · "
                  f"초안과 다른 줄 {sum(bool(r[3]) for r in rows)}")
            print(table(rows))
            for note in got.get("notes") or []:
                print(f"- {note}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
