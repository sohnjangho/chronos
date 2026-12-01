from typing import Annotated

from fastapi import APIRouter, Depends, Request, Response
from sqlalchemy.orm import Session

from app.db import get_session
from app.errors import ApiError
from app.files.schedule_import import Origin
from app.programs.drafts import service as drafts
from app.programs.export import original, service
from app.programs.export.book import preview
from app.programs.export.schemas import (
    BookIn,
    BookPreviewOut,
    OptionsOut,
    OriginalIn,
    OriginalPreviewOut,
    PrintedIn,
)
from app.programs.export.xlsx_write import write_xlsx
from app.programs.schedule.schemas import ScheduleView
from app.programs.schedule.service import get_view
from app.security.deps import current_user, require_editor
from app.store.tables import User

# 일정을 볼 수 있는 사람(로그인한 사람)은 누구나. 접속 기록은 미들웨어가 아니라 여기서 내려받기·인쇄만 적는다.
PREFIX = "/api/schedules/{schedule_id}/export"
router = APIRouter(prefix=PREFIX, tags=["export"], dependencies=[Depends(current_user)])

SessionDep = Annotated[Session, Depends(get_session)]
UserDep = Annotated[User, Depends(current_user)]
EditorDep = Annotated[User, Depends(require_editor)]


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
    """화면이 [인쇄]를 누를 때 부른다 — 기록만 남긴다. 초안은 초안 길(초안을 볼 수 있는 사람만)로."""
    if body.target == "draft":
        raise ApiError(422, "export_target", service.DRAFT_PRINT)
    service.check_schedule(session, schedule_id)
    service.log_export(user, schedule_id, body.target, body.format, f"{PREFIX}/printed", request.state.device_id)
    return Response(status_code=204)


@router.get("/options")
def export_options(schedule_id: int, session: SessionDep) -> OptionsOut:
    return service.options(session, schedule_id=schedule_id)


def _linked(session: Session, schedule_id: int, body: OriginalIn) -> tuple[ScheduleView, Origin]:
    """(일정 보기 자료, 원본 연결). 연결이 없으면 409 export_unavailable(까닭). 초안은 초안 길로."""
    if body.target == "draft":
        raise ApiError(422, "export_target", original.DRAFT_ELSEWHERE)
    service.check_schedule(session, schedule_id)
    origin, reason = original.origin_of(session, schedule_id=schedule_id)
    if origin is None:
        raise ApiError(409, "export_unavailable", reason or original.NOT_IMPORTED)
    return get_view(session, schedule_id), origin


@router.post("/original/preview")
def original_preview(schedule_id: int, body: OriginalIn, session: SessionDep) -> OriginalPreviewOut:
    view, origin = _linked(session, schedule_id, body)
    return original.original_preview(session, view, origin, body.options, body.sheet)


@router.post("/original/file")
def original_file(schedule_id: int, body: OriginalIn, request: Request, session: SessionDep, user: UserDep) -> Response:
    view, origin = _linked(session, schedule_id, body)
    data, name = original.original_file(session, view, origin, body.options, token=body.token)
    service.log_export(user, schedule_id, body.target, "original", f"{PREFIX}/original/file", request.state.device_id)
    return service.xlsx_response(data, name, original.media_type(origin, name))


# 저장 전 초안: 그 초안을 볼 수 있는 사람만(초안 검토 API 와 같은 require_editor + drafts.find — 남의 초안은 404).
DRAFT_PREFIX = "/api/drafts/{draft_id}/export"
draft_router = APIRouter(prefix=DRAFT_PREFIX, tags=["export"])


@draft_router.get("/view")
def draft_view(draft_id: int, session: SessionDep, user: EditorDep) -> ScheduleView:
    """인쇄용 PDF 가 그릴 초안의 일정 보기 자료(검토 계산 그대로)."""
    return drafts.draft_view(session, drafts.find(session, draft_id, user))


@draft_router.post("/book/preview")
def draft_book_preview(draft_id: int, body: BookIn, session: SessionDep, user: EditorDep) -> BookPreviewOut:
    book, token = service.draft_book_of(session, drafts.find(session, draft_id, user), body)
    return BookPreviewOut(token=token, **preview(book))


@draft_router.post("/book/file")
def draft_book_file(draft_id: int, body: BookIn, request: Request, session: SessionDep, user: EditorDep) -> Response:
    book, token = service.draft_book_of(session, drafts.find(session, draft_id, user), body)
    if body.token is not None and body.token != token:
        raise ApiError(409, "export_stale", service.STALE)
    data = write_xlsx(book)
    service.log_export(user, None, "draft", "xlsx", f"{DRAFT_PREFIX}/book/file", request.state.device_id)
    return service.xlsx_response(data, book.file_name)


@draft_router.post("/printed", status_code=204)
def draft_printed(draft_id: int, body: PrintedIn, request: Request, session: SessionDep, user: EditorDep) -> Response:
    """초안 [인쇄] 기록. body.target 은 보지 않는다(늘 초안)."""
    service.check_draft_open(session, drafts.find(session, draft_id, user))
    service.log_export(user, None, "draft", body.format, f"{DRAFT_PREFIX}/printed", request.state.device_id)
    return Response(status_code=204)


@draft_router.get("/options")
def draft_options(draft_id: int, session: SessionDep, user: EditorDep) -> OptionsOut:
    return service.options(session, draft=drafts.find(session, draft_id, user))


def _draft_linked(session: Session, row) -> tuple[ScheduleView, Origin]:
    """(초안의 보기 자료 — 저장된 초안 409, 원본 연결). body.target 은 보지 않는다(늘 초안)."""
    view = drafts.draft_view(session, row)
    origin, reason = original.origin_of(session, draft=row)
    if origin is None:
        raise ApiError(409, "export_unavailable", reason or original.NOT_IMPORTED)
    return view, origin


@draft_router.post("/original/preview")
def draft_original_preview(draft_id: int, body: OriginalIn, session: SessionDep, user: EditorDep) -> OriginalPreviewOut:
    view, origin = _draft_linked(session, drafts.find(session, draft_id, user))
    return original.original_preview(session, view, origin, body.options, body.sheet, draft=True)


@draft_router.post("/original/file")
def draft_original_file(draft_id: int, body: OriginalIn, request: Request, session: SessionDep,
                        user: EditorDep) -> Response:
    view, origin = _draft_linked(session, drafts.find(session, draft_id, user))
    data, name = original.original_file(session, view, origin, body.options, token=body.token, draft=True)
    service.log_export(user, None, "draft", "original", f"{DRAFT_PREFIX}/original/file", request.state.device_id)
    return service.xlsx_response(data, name, original.media_type(origin, name))
