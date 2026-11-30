"""일정의 원본 연결(schedule_sources): 가져온 초안의 연결(검토 칸 import.source)을 첫 저장 때 일정으로 옮긴다."""

from sqlalchemy import func, select

from app.files.schedule_import import Layout, Origin
from app.harness.conditions import Condition
from app.store import approvals
from app.store.drafts import create_draft
from app.store.schedules import to_json
from app.store.sources import delete_source, get_source, save_source
from app.store.tables import ScheduleSource
from tests.approval_doubles import OK, TABLE_META, assembled, net
from tests.schedules import sample, store

ORIGIN = Origin(3, "ef" * 32, "sheet", "공정표", Layout(header_rows=[4], data_start=5).model_dump(mode="json"),
                {"id": 1, "name": 2, "duration": 3, "start": 4, "finish": 5}, {"A": 5, "B": 6, "C": 7, "D": 8}, 8,
                "day", 6)


def _saved(session, imported: dict | None) -> int:
    """가져온(imported) 초안의 첫 저장 승인 건을 반영한다 → 새 일정 id."""
    did = create_draft(session, chat_session_id=None, domain="construction", level="L3", schedule=net(),
                       conditions=[Condition.from_dict(d) for d in assembled()], report=OK, assumptions=[],
                       imported=imported)
    row = approvals.create(session, kind="first_save", title="사무동", reasons_json=["first_save"], schedule_id=None,
                           draft_id=did, base_version=0, summary_json={}, diff_json=[], snapshot_json=to_json(net()),
                           conditions_json=assembled(), changes_json=[], status="pending", request="",
                           chat_session_id=None, requested_by="에이전트", requested_kind="agent")
    approvals.apply(session, row, by_name="관리자")
    session.commit()
    return row.schedule_id


def test_first_save_moves_the_link_to_the_schedule(session):
    sid = _saved(session, TABLE_META | {"source": ORIGIN.to_json()})
    got = get_source(session, sid)
    assert got == ORIGIN and got.lines == {"A": 5, "B": 6, "C": 7, "D": 8}
    row = session.get(ScheduleSource, sid)
    assert (row.file_id, row.sha256) == (3, "ef" * 32) and row.created_at is not None


def test_generated_draft_leaves_no_link(session):
    assert get_source(session, _saved(session, None)) is None


def test_read_draft_and_an_old_imported_draft_leave_no_link(session):
    assert get_source(session, _saved(session, TABLE_META | {"source": None})) is None  # 판독(사진·PDF)
    assert get_source(session, _saved(session, TABLE_META)) is None  # 이 기능 전의 초안(열쇠 없음)


def test_broken_link_is_not_saved(session):
    sid = store(session, sample())
    assert save_source(session, sid, {"file_id": 1}) is False
    assert save_source(session, sid, "깨진 연결") is False  # type: ignore[arg-type]
    assert session.scalar(select(func.count()).select_from(ScheduleSource)) == 0


def test_a_link_that_cannot_be_read_back_is_none(session):
    sid = store(session, sample())
    assert save_source(session, sid, ORIGIN.to_json()) is True
    session.get(ScheduleSource, sid).origin_json = {"file_id": 3}
    session.flush()
    assert get_source(session, sid) is None
    delete_source(session, sid)
    assert session.get(ScheduleSource, sid) is None


def test_deleting_the_schedule_deletes_the_link(client, session, admin):
    sid = _saved(session, TABLE_META | {"source": ORIGIN.to_json()})
    assert client.delete(f"/api/schedules/{sid}", headers=admin).status_code == 200
    session.expire_all()
    assert session.get(ScheduleSource, sid) is None and get_source(session, sid) is None


def test_a_link_without_all_five_columns_is_no_link(session):
    """columns 에 id·name·duration·start·finish 가운데 빠진 열쇠가 있으면 연결이 없는 것으로 다룬다(예외가 아니라)."""
    sid = store(session, sample())
    partial = {**ORIGIN.to_json(), "columns": {"id": 1, "name": 2, "start": 4}}
    assert save_source(session, sid, partial) is False
    assert save_source(session, sid, ORIGIN.to_json()) is True
    session.get(ScheduleSource, sid).origin_json = partial
    session.flush()
    assert get_source(session, sid) is None


def test_first_save_warns_when_the_link_cannot_be_saved(session, caplog):
    with caplog.at_level("WARNING", logger="app.store.approvals"):
        sid = _saved(session, TABLE_META | {"source": {"file_id": 3}})
    assert get_source(session, sid) is None
    assert [r.levelname for r in caplog.records if r.name == "app.store.approvals"] == ["WARNING"]
