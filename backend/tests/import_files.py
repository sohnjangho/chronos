"""가져오기 시험 파일(tests/fixtures/import/) 을 시험 DB 에 넣는다 — 파일 한 줄 + 원본(뒤 작업 줄 없이)."""

import hashlib
from pathlib import Path

from sqlalchemy import select

from app.store.files import raw_path
from app.store.tables import FileRow, User

FIXTURES = Path(__file__).parent / "fixtures" / "import"
KINDS = {"xlsx": "sheet", "png": "image", "csv": "table"}


def put_data(session, data: bytes, name: str) -> int:
    """data 를 name 으로 올린 것처럼 넣고 파일 id 를 돌려준다(종류는 확장자로: xlsx sheet · png image · csv table)."""
    sha = hashlib.sha256(data).hexdigest()
    path = raw_path(sha)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(data)
    admin = session.scalars(select(User).where(User.login_id == "admin")).one()
    ext = name.rsplit(".", 1)[-1]
    row = FileRow(sha256=sha, name=name, ext=ext, kind=KINDS[ext], size=len(data),
                  status="extracted", uploaded_by=admin.id)
    session.add(row)
    session.commit()
    return row.id


def put_fixture(session, name: str) -> int:
    """시험 파일 name(tests/fixtures/import/) 을 넣는다."""
    return put_data(session, (FIXTURES / name).read_bytes(), name)
