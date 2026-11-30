"""가져오기 시험 파일(tests/fixtures/import/) 을 시험 DB 에 넣는다 — 파일 한 줄 + 원본(뒤 작업 줄 없이)."""

import hashlib
from datetime import date
from pathlib import Path

from sqlalchemy import select

from app.files.schedule_import import Layout, Timeline
from app.store.files import raw_path
from app.store.tables import FileRow, User

FIXTURES = Path(__file__).parent / "fixtures" / "import"
KINDS = {"xlsx": "sheet", "png": "image", "csv": "table"}
LAYOUTS = {  # 시험 파일 넷의 정답 양식(표 읽는 법) — 파일 이름에서 .xlsx 를 뗀 이름
    "titled": Layout(header_rows=[4], data_start=5, skip_if_blank_col="B"),
    "two_row_header": Layout(header_rows=[1, 2], data_start=3, group_rows=True, date_order="mdy"),
    "gantt_bars": Layout(header_rows=[2, 3], data_start=4,
                         timeline=Timeline(first_col="C", last_col="N", date_row=3, unit="week",
                                           anchor_date=date(2027, 3, 1))),
    "p6_export": Layout(date_order="dmy", pred_style="attached"),
}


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
