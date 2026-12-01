"""내보내기 API 의 일: 일정 보기 자료 → 책(+ token), 접속 기록, xlsx 응답."""

from datetime import date, datetime
from urllib.parse import quote
from zoneinfo import ZoneInfo

from fastapi import Response
from sqlalchemy.orm import Session

from app import db
from app.errors import ApiError
from app.programs.drafts import service as drafts
from app.programs.export.book import (
    FORMAT_LABEL,
    TARGET_LABEL,
    Book,
    Format,
    Target,
    book_token,
)
from app.programs.export.book_gantt import gantt_book, table_book
from app.programs.export.book_milestones import milestone_book
from app.programs.export.book_more import compare_book, draft_book, progress_book
from app.programs.export.schemas import BookIn, OptionsOut
from app.programs.milestones import service as milestones
from app.programs.progress.service import progress
from app.programs.scenarios.compare import compare
from app.programs.schedule.service import get_view
from app.store import activity
from app.store.drafts import newer_draft_id
from app.store.schedules import NotFound, from_json, get_record, load
from app.store.tables import ScheduleDraft, User

STALE = "미리보기와 내용이 달라졌습니다 — 다시 불러옵니다."
UNKNOWN_SHEETS = "모르는 시트 이름입니다: {}"
NO_SHEETS = "넣을 시트를 하나 이상 고르세요."
NO_OTHER = "견줄 안을 고르세요."
DRAFT_PRINT = "초안 인쇄는 초안에서 알립니다."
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
    무엇이 달라져도 책이 달라지면 token 도 달라진다."""
    if body.target == "progress":
        out = progress(session, schedule_id, body.unit)
        book = progress_book(out, get_record(session, schedule_id).name, today=today(), opt=body.options)
    elif body.target == "milestones":
        book = milestone_book(milestones.read(session, schedule_id), today=today(), opt=body.options)
    elif body.target == "compare":
        if body.other is None:
            raise ApiError(422, "export_other", NO_OTHER)
        out = compare(session, schedule_id, body.base, body.other)
        record = get_record(session, schedule_id)
        book = compare_book(out, record.name, record.current_version, today=today(), opt=body.options)
    else:
        view = get_view(session, schedule_id)
        maker = gantt_book if body.target == "gantt" else table_book
        book = maker(view, body.options, today=today())
    _check_sheets(book, body.options.sheets)
    return book, book_token(book)


def draft_book_of(session: Session, row: ScheduleDraft, body: BookIn) -> tuple[Book, str]:
    """초안 책과 token(book_of 와 같은 책의 해시). body.target 은 보지 않는다. 저장된 초안 409·넣을 수 없는 고침 422."""
    view = drafts.draft_view(session, row)
    newer = newer_draft_id(session, row) is not None
    book = draft_book(view, body.options, drafts.draft_stamp(row), today=today(), newer=newer)
    _check_sheets(book, body.options.sheets)
    return book, book_token(book)


def check_draft_open(session: Session, row: ScheduleDraft) -> None:
    """저장된 초안은 내보내지 않는다(저장된 일정에서) — 409."""
    if drafts.status_of(session, row) == "saved":
        raise ApiError(409, "draft_saved", drafts.SAVED_MESSAGE)


def log_export(user: User, schedule_id: int | None, target: Target, fmt: Format, route: str,
               device_id: int | None = None) -> None:
    """내려받기·인쇄 한 번 = 접속 기록 한 줄(파일 내용은 남기지 않는다). device_id 는 미들웨어와 같은 토큰의 기기."""
    activity.record_safely(db.current_engine(), user_id=user.id, method="POST", route=route, status=200,
                           schedule_id=schedule_id, device_id=device_id,
                           feature=f"내보내기 · {TARGET_LABEL[target]} · {FORMAT_LABEL[fmt]}")


def xlsx_response(data: bytes, name: str, media_type: str = XLSX_TYPE) -> Response:
    return Response(content=data, media_type=media_type,
                    headers={"Content-Disposition": f"attachment; filename*=UTF-8''{quote(name)}"})


def options(session: Session, *, schedule_id: int | None = None, draft: ScheduleDraft | None = None) -> OptionsOut:
    """내보내기 창 ① 의 대상×형식 켜짐/꺼짐과 까닭(둘 가운데 하나). 원본 양식은 연결·원본 파일·꾸러미를 본 상태."""
    # original 이 이 모듈(today·STALE)을 부르므로 여기서 부른다
    from app.programs.export import original

    if draft is None:
        check_schedule(session, schedule_id)
        record = get_record(session, schedule_id)
        schedule, _, _ = load(session, schedule_id)
        name, version, count, off = record.name, record.current_version, len(schedule.activities), None
        origin, reason = original.origin_of(session, schedule_id=schedule_id)
    else:
        off = drafts.SAVED_MESSAGE if drafts.status_of(session, draft) == "saved" else None
        count = len(from_json(draft.schedule_json).activities)
        if off is None:
            try:
                count = len(drafts.draft_view(session, draft).activities)
            except ApiError as e:  # 넣을 수 없는 고침(422) — 창은 열리고 형식마다 꺼짐 + 까닭
                if e.status_code != 422:
                    raise
                off = original.DRAFT_BROKEN
        name, version = drafts._title(session, draft), None
        origin, reason = original.origin_of(session, draft=draft)
    if off is not None:  # 저장된·계산할 수 없는 초안은 모두 꺼진다(원본을 볼 것도 없다)
        state, row = original.FormatState(on=False, reason=off), None
    else:
        state, row = original.original_state(session, origin, reason)
    targets = original.targets(state, draft_route=draft is not None, off=off)
    source = {"file_name": row.name, "sheet": origin.sheet} if state.on and row is not None and origin is not None else None
    return OptionsOut(schedule_id=schedule_id if draft is None else None, draft_id=None if draft is None else draft.id,
                      name=name, version=version, activities=count, targets=targets, source=source)
