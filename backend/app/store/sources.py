"""일정의 원본 연결(schedule_sources): 표 파일에서 가져온 일정이 원본 파일과 이어진 모양(schedule_import.Origin).

첫 저장(approvals.apply)이 초안의 검토 칸 import.source 를 여기로 옮기고, 일정을 지우면(explorer) 함께 지운다.
commit 은 부르는 쪽이 한다.
"""

from sqlalchemy import delete
from sqlalchemy.orm import Session

from app.files.schedule_import import Origin
from app.store.tables import ScheduleSource


def save_source(session: Session, schedule_id: int, origin: dict) -> bool:
    """Origin.from_json 으로 읽히는 연결만 넣는다(아니면 False). flush 만."""
    try:
        got = Origin.from_json(origin)
    except (KeyError, TypeError, ValueError):
        return False
    session.merge(ScheduleSource(schedule_id=schedule_id, file_id=got.file_id, sha256=got.sha256,
                                 origin_json=got.to_json()))
    session.flush()
    return True


def get_source(session: Session, schedule_id: int) -> Origin | None:
    """일정의 연결. 줄이 없거나 읽지 못하면 None."""
    row = session.get(ScheduleSource, schedule_id)
    if row is None:
        return None
    try:
        return Origin.from_json(row.origin_json)
    except (KeyError, TypeError, ValueError):
        return None


def delete_source(session: Session, schedule_id: int) -> None:
    """일정의 연결을 지운다. flush 만."""
    session.execute(delete(ScheduleSource).where(ScheduleSource.schedule_id == schedule_id))
    session.flush()
