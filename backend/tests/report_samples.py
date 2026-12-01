"""양식 학습 견본(tests/fixtures/reports/) 도우미 — 파일 · 정답 · 올리기 · 작은 docx · 결과 한 줄 요약."""

import json
from pathlib import Path

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.store import files as files_store
from app.store.tables import FileRow, User
from tests.fixtures.reports import make_samples

FIXTURES = Path(__file__).parent / "fixtures" / "reports"


def path(name: str) -> Path:
    """"monthly" | "quarterly" | "monthly_resaved"(monthly 를 LibreOffice 로 다시 저장한 monthly_sample_resaved.docx)."""
    if name == "monthly_resaved":
        return FIXTURES / "monthly_sample_resaved.docx"
    return FIXTURES / f"{name}_sample.docx"


def expected(name: str) -> dict:
    """정답(<name>_sample.expected.json). monthly_resaved 는 monthly 의 정답."""
    base = "monthly" if name == "monthly_resaved" else name
    return json.loads((FIXTURES / f"{base}_sample.expected.json").read_text(encoding="utf-8"))


def upload(session: Session, user: User, name: str) -> FileRow:
    """견본을 자료함에 올린다(저장 · 글 뽑기까지) — 파일 이름은 「<name>_sample.docx」."""
    return files_store.save_upload(session, path(name).read_bytes(), f"{name}_sample.docx", user)


def admin_of(session: Session) -> User:
    """login_id 가 admin 인 사용자(시험 파일마다 `admin_user` fixture 가 이것을 부른다)."""
    return session.scalars(select(User).where(User.login_id == "admin")).one()


def summary(learned: dict) -> str:
    """학습 결과(learned["coverage"])의 한 줄 — 「절 15/15 · 표 열 6/6 · 순서 일치 · 싣지 않음 5」 꼴."""
    return make_samples.summary_of(learned["coverage"])


def tiny_docx(tmp_path: Path, name: str = "tiny.docx", **kw) -> Path:
    """작은 docx 를 tmp_path/name 에 쓴다 — kw 는 make_samples.tiny(title · headings · tables · style_names)."""
    out = tmp_path / name
    out.write_bytes(make_samples.tiny(**kw))
    return out
