"""내보내기 API 의 일: 일정 보기 자료 → 책(+ token), 접속 기록, xlsx 응답."""

from datetime import date, datetime
from urllib.parse import quote
from zoneinfo import ZoneInfo

from fastapi import Response
from sqlalchemy.orm import Session

from app import db
from app.errors import ApiError
from app.programs.export.book import (
    FORMAT_LABEL,
    TARGET_LABEL,
    Book,
    Format,
    Target,
    book_token,
)
from app.programs.export.book_gantt import gantt_book, table_book
from app.programs.export.schemas import BookIn
from app.programs.schedule.service import get_view
from app.store import activity
from app.store.schedules import NotFound, get_record
from app.store.tables import User

STALE = "그 사이 일정이 바뀌었습니다 — 미리보기를 다시 불러옵니다."
UNKNOWN_SHEETS = "모르는 시트 이름입니다: {}"
NO_SHEETS = "넣을 시트를 하나 이상 고르세요."
XLSX_TYPE = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
SEOUL = ZoneInfo("Asia/Seoul")


def today() -> date:
    """오늘(서울). 시험은 이 함수를 바꿔 끼운다."""
    return datetime.now(SEOUL).date()


def check_schedule(session: Session, schedule_id: int) -> None:
    try:
        get_record(session, schedule_id)
    except NotFound:
        raise ApiError(404, "not_found", "일정을 찾을 수 없습니다.") from None


def _check_sheets(book: Book, asked: list[str] | None) -> None:
    """책은 모르는 시트 이름을 말없이 뺀다 — API 는 모르는 이름이나 빈 책을 422 로 막는다."""
    if asked is None:
        return
    have = {s.name for s in book.sheets}
    unknown = [n for n in dict.fromkeys(asked) if n not in have]
    if unknown:
        raise ApiError(422, "export_sheets", UNKNOWN_SHEETS.format(", ".join(unknown)))
    if not book.sheets:
        raise ApiError(422, "export_sheets", NO_SHEETS)


def book_of(session: Session, schedule_id: int, body: BookIn) -> tuple[Book, str]:
    """(책, token). 미리보기와 파일이 함께 쓴다. token 은 책 전체의 해시(book_token) — 버전·이름·가중치 방식·옵션·날짜
    무엇이 달라져도 책이 달라지면 token 도 달라진다. progress·compare 는 Task 4."""
    view = get_view(session, schedule_id)
    if body.target == "gantt":
        book = gantt_book(view, body.options, today=today())
    elif body.target == "table":
        book = table_book(view, body.options, today=today())
    else:
        raise ApiError(422, "export_target", f"{TARGET_LABEL[body.target]} 엑셀은 아직 만들 수 없습니다.")
    _check_sheets(book, body.options.sheets)
    return book, book_token(book)


def log_export(user: User, schedule_id: int | None, target: Target, fmt: Format, route: str,
               device_id: int | None = None) -> None:
    """내려받기·인쇄 한 번 = 접속 기록 한 줄(파일 내용은 남기지 않는다). device_id 는 미들웨어와 같은 토큰의 기기."""
    activity.record_safely(db.current_engine(), user_id=user.id, method="POST", route=route, status=200,
                           schedule_id=schedule_id, device_id=device_id,
                           feature=f"내보내기 · {TARGET_LABEL[target]} · {FORMAT_LABEL[fmt]}")


def xlsx_response(data: bytes, name: str) -> Response:
    return Response(content=data, media_type=XLSX_TYPE,
                    headers={"Content-Disposition": f"attachment; filename*=UTF-8''{quote(name)}"})
