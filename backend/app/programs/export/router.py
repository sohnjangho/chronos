from typing import Annotated

from fastapi import APIRouter, Depends, Request, Response
from sqlalchemy.orm import Session

from app.db import get_session
from app.errors import ApiError
from app.programs.export import service
from app.programs.export.book import preview
from app.programs.export.schemas import BookIn, BookPreviewOut, PrintedIn
from app.programs.export.xlsx_write import write_xlsx
from app.security.deps import current_user
from app.store.tables import User

# 일정을 볼 수 있는 사람(로그인한 사람)은 누구나. 접속 기록은 미들웨어가 아니라 여기서 내려받기·인쇄만 적는다.
PREFIX = "/api/schedules/{schedule_id}/export"
router = APIRouter(prefix=PREFIX, tags=["export"], dependencies=[Depends(current_user)])

SessionDep = Annotated[Session, Depends(get_session)]
UserDep = Annotated[User, Depends(current_user)]


@router.post("/book/preview")
def book_preview(schedule_id: int, body: BookIn, session: SessionDep) -> BookPreviewOut:
    book, token = service.book_of(session, schedule_id, body)
    return BookPreviewOut(token=token, **preview(book))


@router.post("/book/file")
def book_file(schedule_id: int, body: BookIn, request: Request, session: SessionDep, user: UserDep) -> Response:
    book, token = service.book_of(session, schedule_id, body)
    if body.token is not None and body.token != token:
        raise ApiError(409, "export_stale", service.STALE)
    data = write_xlsx(book)
    service.log_export(user, schedule_id, body.target, "xlsx", f"{PREFIX}/book/file", request.state.device_id)
    return service.xlsx_response(data, book.file_name)


@router.post("/printed", status_code=204)
def printed(schedule_id: int, body: PrintedIn, request: Request, session: SessionDep, user: UserDep) -> Response:
    """화면이 [인쇄]를 누를 때 부른다 — 기록만 남긴다."""
    service.check_schedule(session, schedule_id)
    service.log_export(user, schedule_id, body.target, body.format, f"{PREFIX}/printed", request.state.device_id)
    return Response(status_code=204)
