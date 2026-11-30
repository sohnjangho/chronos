"""확인한 읽기(import_readings): 공정표 가져오기의 확인 카드가 보인 읽기를 두었다가 가져올 때 그대로 쓴다.

payload — table: {layout: Layout.model_dump(), columns: {열 대응 8칸 + start_constraint·finish_constraint}, blanks, questions,
                  reason, fell_back}
          picture·pdf: {rows: ImportedRows.to_json(), reason}
          공통: notes(그때 보인 알림 전부), domain(그 알림을 계산한 분야 달력), shown(확인 카드를 냈다 — 질문만 띄운 읽기에는 없다)
읽기는 만든 사용자·대화·파일(그때의 내용)의 것이다. reading_id 는 모델이 넘기는 값이라 찾을 때 그 셋과 파일 내용을 모두
견준다 — 하나라도 다르거나, 이미 초안을 만들었거나(used_at), READING_TTL 이 지났으면 없는 것으로 본다(까닭을 가르지 않는다).
확인할 때 활성이던 일정(schedule_id)은 적어 두기만 하고 견주지 않는다 — 그 값은 화면에서 마지막으로 누른 일정 창을 따라
바뀌므로, 확인과 [가져오기] 사이에 다른 일정 창을 눌러도 확인한 읽기를 그대로 쓴다.
"""

from datetime import UTC, datetime, timedelta

from sqlalchemy import select, update
from sqlalchemy.orm import Session

from app.store.tables import ImportReading
from app.store.timeutil import as_utc

READING_TTL = timedelta(hours=24)  # 확인한 뒤 이보다 오래 지난 읽기는 다시 확인한다


def save_reading(session: Session, *, user_id: int | None, chat_session_id: int | None, schedule_id: int | None,
                 file_id: int, sha256: str, sheet: str | None, kind: str, payload: dict) -> int:
    """읽기 한 줄을 넣고 commit 한 뒤 id 를 준다."""
    row = ImportReading(user_id=user_id, chat_session_id=chat_session_id, schedule_id=schedule_id, file_id=file_id,
                        sha256=sha256, sheet=sheet, kind=kind, payload_json=payload)
    session.add(row)
    session.commit()
    return row.id


def find_reading(session: Session, reading_id: int, *, user_id: int | None, chat_session_id: int | None,
                 file_id: int, sha256: str, now: datetime | None = None) -> ImportReading | None:
    """이 사용자·대화·파일(지금 내용)의 아직 쓰지 않은 읽기. 다른 것이거나 썼거나 오래됐으면 None."""
    row = session.get(ImportReading, reading_id)
    if row is None or row.used_at is not None:
        return None
    mine = (row.user_id, row.chat_session_id, row.file_id, row.sha256)
    if mine != (user_id, chat_session_id, file_id, sha256):
        return None
    if (now or datetime.now(UTC)) - as_utc(row.created_at) > READING_TTL:
        return None
    return row


def set_payload(session: Session, row: ImportReading, payload: dict) -> None:
    """읽기의 내용을 바꾸고 commit 한다(눈금의 시작 연·월 답 · 가져올 때의 알림)."""
    row.payload_json = payload
    session.commit()


def latest_reading(session: Session, *, user_id: int | None, chat_session_id: int | None,
                   file_id: int, sha256: str, kind: str, sheet: str | None = None,
                   now: datetime | None = None) -> ImportReading | None:
    """이 사용자·대화·파일(지금 내용)의 아직 쓰지 않은 가장 새 읽기(reading_id 를 빼고 온 가져오기). 없으면 None.
    확인 카드를 낸 읽기(payload 의 shown)만 고른다 — 질문만 띄운 읽기는 사용자가 본 것이 아니다. sheet 를 주면 그 시트의 것만."""
    rows = session.scalars(select(ImportReading).where(
        ImportReading.file_id == file_id, ImportReading.sha256 == sha256, ImportReading.kind == kind,
        ImportReading.used_at.is_(None)).order_by(ImportReading.id.desc()))
    mine = (user_id, chat_session_id)
    row = next((r for r in rows if (r.user_id, r.chat_session_id) == mine  # None 끼리도 같다
                and (r.payload_json or {}).get("shown") is True and sheet in (None, r.sheet)), None)
    if row is None or (now or datetime.now(UTC)) - as_utc(row.created_at) > READING_TTL:
        return None
    return row


def claim(session: Session, row: ImportReading) -> bool:
    """이 읽기를 쓴다고 잡는다(한 번만): 아직 안 쓴 줄일 때만 used_at 을 찍는 한 문장. 이미 쓰였으면 False. commit 한다."""
    done = session.execute(update(ImportReading).where(ImportReading.id == row.id, ImportReading.used_at.is_(None))
                           .values(used_at=datetime.now(UTC)))
    session.commit()
    return done.rowcount == 1


def release(session: Session, row: ImportReading) -> None:
    """잡았던 읽기를 풀어 준다(초안을 만들지 못했다). commit 한다."""
    session.execute(update(ImportReading).where(ImportReading.id == row.id).values(used_at=None))
    session.commit()
