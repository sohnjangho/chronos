"""원본 양식 내보내기 시험 도우미: 시험 파일(tests/fixtures/export/)을 시험 DB 에 넣고, 같은 작업의 일정과 연결(Origin)을 만든다."""

from pathlib import Path

from app.files.schedule_import import Layout, Origin
from app.programs.schedule.schemas import ScheduleView
from app.programs.schedule.service import get_view
from app.store.files import raw_path
from app.store.tables import FileRow
from tests import schedules
from tests.fixtures.export.make import FIRST, FORM, SHEET, schedule
from tests.import_files import put_data

EXPORT = Path(__file__).parent / "fixtures" / "export"
COLUMNS = {"id": 1, "name": 3, "start": 4, "finish": 5, "duration": 6}
LAYOUT = Layout(sheet=SHEET, header_rows=[3], data_start=FIRST)


def linked(session, name: str = "form.xlsx") -> tuple[ScheduleView, Origin, Path]:
    """name 을 시험 DB 에 넣고(put_fixture 와 같은 방법), 그 표와 같은 작업 8개의 일정 보기 자료 · 그 파일을 가리키는
    연결(열 id 1 · name 3 · start 4 · finish 5 · duration 6, 줄 4~11, last_line 11, 주 6일) · 원본 경로."""
    fid = put_data(session, (EXPORT / name).read_bytes(), name)
    row = session.get(FileRow, fid)
    csv = name.endswith(".csv")
    origin = Origin(fid, row.sha256, "table" if csv else "sheet", None if csv else SHEET,
                    LAYOUT.model_copy(update={"sheet": None if csv else SHEET}).model_dump(mode="json"), dict(COLUMNS),
                    {r[0]: FIRST + k for k, r in enumerate(FORM)}, FIRST + len(FORM) - 1, "day", 6)
    return get_view(session, schedules.store(session, schedule())), origin, raw_path(row.sha256)


def moved(view: ScheduleView, **changes: dict) -> ScheduleView:
    """작업마다 바꿀 칸(es·ef·od·plan_start·plan_finish …)을 바꾼 사본 — moved(view, **{"7": {"es": d, "ef": d2}})."""
    return view.model_copy(update={"activities": [
        a.model_copy(update=changes[a.id]) if a.id in changes else a for a in view.activities]})


def without(view: ScheduleView, *ids: str) -> ScheduleView:
    """그 작업들을 뺀 사본."""
    return view.model_copy(update={"activities": [a for a in view.activities if a.id not in ids]})


def with_added(view: ScheduleView, id: str, name: str) -> ScheduleView:
    """마지막 작업을 본떠 id·이름만 바꾼 작업을 끝에 더한 사본(날짜·기간은 마지막 작업과 같다)."""
    return view.model_copy(update={"activities": [*view.activities,
                                                  view.activities[-1].model_copy(update={"id": id, "name": name})]})
