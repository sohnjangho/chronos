"""원본 양식 내보내기(설계 2·6절): 일정·초안이 원본 표와 이어졌는지(꺼졌으면 까닭), 이어졌으면 그 원본 사본에 그 칸만 적는다.

- 미리보기와 파일은 같은 _prepared(고칠 목록 → 쓸 수 없는 칸을 「그대로 둠」으로 옮긴 목록 → 사본)를 쓴다. 미리보기도 사본을
  실제로 만들어 본다 — 미리보기는 되는데 파일이 거부되는 일이 없다. token 은 그 목록 + 파일 이름의 해시(edits_token).
- 원본 파일은 sha256 으로 찾는다(숨긴 파일도 된다 — 완전히 지운 뒤 같은 내용을 다시 올리면 다시 켜진다). 읽기만 한다.
- LLM 을 부르지 않는다.
"""

import hashlib
import io
from dataclasses import dataclass, replace

from openpyxl import load_workbook
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.errors import ApiError
from app.files import csv_patch, xlsx_patch
from app.files.original_edits import (
    EditList,
    OriginalOptions,
    SourceSheet,
    build_edits,
    edits_token,
    read_source,
)
from app.files.schedule_import import ImportProblem, Origin
from app.files.xlsx_patch import PatchProblem, writes_of
from app.programs.drafts.service import SAVED_MESSAGE
from app.programs.export import service
from app.programs.export.book import (
    FORMAT_LABEL,
    TARGET_LABEL,
    Format,
    Target,
    safe_file_name,
)
from app.programs.export.schemas import FormatState, OriginalPreviewOut, TargetState
from app.programs.schedule.schemas import ScheduleView
from app.store.drafts import review_of
from app.store.files import raw_path
from app.store.sources import get_source
from app.store.tables import FileRow, ScheduleDraft

# 까닭 글(앞 다섯은 spec 그대로)
NO_TABLE = "사진·PDF 로 가져온 일정은 덮어 적을 원본 표가 없습니다"
NOT_IMPORTED = "이 일정은 가져온 일정이 아닙니다"
NO_LINK = "이 기능 전에 가져온 일정이라 원본과의 연결이 없습니다"
CPM_PDF_ONLY = "CPM 네트워크는 그림이라 인쇄용 PDF 로만 냅니다"
DRAFT_ELSEWHERE = "초안 검토 창에서 여세요"
FILE_GONE = "원본 파일이 자료함에서 완전히 지워져 덮어 적을 수 없습니다"
FILE_CHANGED = "원본 파일의 내용이 가져올 때와 달라 덮어 적을 수 없습니다"
BARS_ONLY = "원본에 날짜 칸이 없고 색칠 막대뿐이라 덮어 적을 칸이 없습니다"
NOT_FOR_TARGET = "원본 양식은 간트·스케줄표·초안에서만 냅니다"
WORD_REPORT_ONLY = "Word 는 보고서만 냅니다"
NO_XLSX = "{}는 엑셀로 내지 않습니다"  # 보고서
DRAFT_ONLY = "저장 전 초안에서는 초안만 냅니다"  # 초안 길의 다른 대상
# 쓸 수 없는 칸(미리보기 때 「그대로 둠」으로 옮긴다)
BLOCKED = "그대로 둠 — 배열 수식·데이터 표 범위 안의 칸이라 적지 않습니다"
ENCODING_KEPT = "그대로 둠 — 원본 인코딩({})으로 적을 수 없는 글자가 있습니다"
BLOCKED_NOTE = "적을 수 없는 칸 {}개는 그대로 둡니다"
TABLE_NOTE = "덧붙인 줄은 엑셀 표 범위 밖에 놓입니다 — 표 범위는 늘어나지 않습니다"
UNKNOWN_SHEET = "모르는 시트 이름입니다: {}"
CSV_TYPE = "text/csv"

GROUP = {"gantt": "일정", "table": "일정", "cpm": "일정", "progress": "진행·보고", "report": "진행·보고",
         "compare": "검토", "draft": "검토"}
XLSX_TARGETS = ("gantt", "table", "progress", "compare", "draft")
ORIGINAL_TARGETS = ("gantt", "table", "draft")
_TABLE_METHOD = "표에서 읽음"  # 가져오기의 method_of 글 머리


# ── 연결과 켜짐/꺼짐 ─────────────────────────────────────────────────────────────


def _off(reason: str) -> FormatState:
    return FormatState(on=False, reason=reason)


def _reason_of(imported: dict | None) -> str:
    """연결이 없는 가져오기 출처(검토 칸 import) → 까닭."""
    if not imported:
        return NOT_IMPORTED
    if "source" in imported:  # 열쇠가 있다: None 이면 판독(사진·PDF), 있는데 읽지 못하면 연결 없음
        return NO_TABLE if imported["source"] is None else NO_LINK
    return NO_LINK if str(imported.get("method") or "").startswith(_TABLE_METHOD) else NO_TABLE


def origin_of(session: Session, *, schedule_id: int | None = None,
              draft: ScheduleDraft | None = None) -> tuple[Origin | None, str | None]:
    """(연결, 꺼진 까닭) — 둘 가운데 하나만 있다. 일정은 schedule_sources, 없으면 그 일정으로 저장된 초안의 import 로 까닭을
    가른다. 초안은 그 초안의 import.source."""
    if draft is None:
        if (got := get_source(session, schedule_id)) is not None:
            return got, None
        saved = session.scalars(select(ScheduleDraft).where(ScheduleDraft.schedule_id == schedule_id)
                                .order_by(ScheduleDraft.id)).first()
        return None, _reason_of(review_of(saved)["import"] if saved is not None else None)
    imported = review_of(draft)["import"]
    if imported and imported.get("source") is not None:
        try:
            return Origin.from_json(imported["source"]), None
        except (KeyError, TypeError, ValueError):
            return None, NO_LINK
    return None, _reason_of(imported)


def _file_row(session: Session, origin: Origin) -> FileRow | None:
    return session.scalar(select(FileRow).where(FileRow.sha256 == origin.sha256))


def _state(session: Session, origin: Origin | None, reason: str | None,
           check: bool) -> tuple[FormatState, FileRow | None, bytes | None]:
    """(상태, 파일 줄, 원본 바이트). check = 꾸러미를 고칠 수 있는지도 본다(미리보기·파일은 사본을 만들며 같은 검사를 지난다)."""
    if origin is None:
        return _off(reason or NOT_IMPORTED), None, None
    row = _file_row(session, origin)
    path = None if row is None else raw_path(row.sha256)
    if path is None or not path.is_file():
        return _off(FILE_GONE), row, None
    if all(origin.columns.get(f) is None for f in ("start", "finish", "duration")):
        return _off(BARS_ONLY), row, None
    data = path.read_bytes()
    if hashlib.sha256(data).hexdigest() != origin.sha256:
        return _off(FILE_CHANGED), row, None
    if check:
        try:
            if origin.kind == "sheet":
                xlsx_patch.check_xlsx(data, origin.sheet or "")
            else:
                csv_patch.unencodable(data, ())
        except PatchProblem as e:
            return _off(e.message), row, None
    return FormatState(on=True), row, data


def original_state(session: Session, origin: Origin | None, reason: str | None) -> tuple[FormatState, FileRow | None]:
    """원본 양식 형식의 켜짐/꺼짐(까닭)과 원본 파일 줄. 꾸러미를 고칠 수 없으면(읽을 수 없음·암호·너무 큼…) 꺼짐 + 그 까닭."""
    state, row, _ = _state(session, origin, reason, check=True)
    return state, row


def _static(target: Target, fmt: Format, original: FormatState) -> FormatState:
    """설계 2절의 표."""
    if fmt == "pdf":
        return FormatState(on=True)
    if target == "cpm":
        return _off(CPM_PDF_ONLY)
    if fmt == "xlsx":
        return FormatState(on=True) if target in XLSX_TARGETS else _off(NO_XLSX.format(TARGET_LABEL[target]))
    if fmt == "docx":
        return FormatState(on=True) if target == "report" else _off(WORD_REPORT_ONLY)
    return original if target in ORIGINAL_TARGETS else _off(NOT_FOR_TARGET)


def targets(original: FormatState, *, draft_route: bool, saved: bool = False) -> list[TargetState]:
    """일곱 대상 × 네 형식. 일정의 길에서는 초안이 모두 꺼지고(DRAFT_ELSEWHERE), 초안의 길에서는 초안만 켜진다
    (저장된 초안은 모두 SAVED_MESSAGE)."""
    out = []
    for target, label in TARGET_LABEL.items():
        if saved:
            formats = dict.fromkeys(FORMAT_LABEL, _off(SAVED_MESSAGE))
        elif draft_route != (target == "draft"):
            formats = dict.fromkeys(FORMAT_LABEL, _off(DRAFT_ONLY if draft_route else DRAFT_ELSEWHERE))
        else:
            formats = {f: _static(target, f, original) for f in FORMAT_LABEL}
        out.append(TargetState(target=target, label=label, group=GROUP[target], formats=formats))
    return out


# ── 미리보기와 파일 ──────────────────────────────────────────────────────────────


@dataclass(frozen=True)
class _Prepared:
    data: bytes  # 원본 바이트
    source: SourceSheet
    edits: EditList
    file_name: str
    copy: bytes  # 고친 사본
    token: str


def _unavailable(reason: str) -> ApiError:
    return ApiError(409, "export_unavailable", reason)


def _writable(edits: EditList, origin: Origin, data: bytes) -> EditList:
    """사본에 적을 수 없는 칸(배열 수식·데이터 표 범위 안 · CSV 인코딩 밖 글자)을 「그대로 둠」으로 옮긴 목록. 덧붙임이 있고
    그 시트에 엑셀 표가 있으면 알림 한 줄. 꾸러미 자체를 고칠 수 없으면 409."""
    writes = writes_of(edits, origin)
    try:
        if origin.kind == "sheet":
            blocked, tables = xlsx_patch.blocked_cells(data, origin.sheet or "", {(w.row, w.col) for w in writes})
            note = BLOCKED
        else:
            (blocked, encoding), tables = csv_patch.unencodable(data, writes), False
            note = ENCODING_KEPT.format(encoding)
    except PatchProblem as e:
        raise _unavailable(e.message) from None
    table_note = tables and bool(edits.appended)
    if not blocked and not table_note:
        return edits
    moved = [e for e in edits.edits if (e.row, e.col) in blocked and e.kind in ("change", "append")]
    notes = list(edits.notes)
    for e in moved:  # 옮긴 칸의 알림(ISO_NOTE)은 그 칸을 적지 않으니 뺀다
        if e.note and e.note in notes:
            notes.remove(e.note)
    notes += [BLOCKED_NOTE.format(len(moved))] if moved else []
    notes += [TABLE_NOTE] if table_note else []
    kept = {id(e) for e in moved}
    return replace(edits, notes=tuple(notes), edits=tuple(
        replace(e, kind="kept", new="", value=None, write=None, note=note) if id(e) in kept else e for e in edits.edits))


def _copy_name(row: FileRow, origin: Origin, view: ScheduleView) -> str:
    """「{원본 이름(확장자 앞)}_ChronOS_{기준일 또는 오늘}.{원본 확장자}」."""
    stem, dot, ext = row.name.rpartition(".")
    if not dot or not stem:
        stem, ext = row.name, "xlsx" if origin.kind == "sheet" else "csv"
    day = view.data_date or service.today()
    return f"{safe_file_name(stem)}_ChronOS_{day.isoformat()}.{safe_file_name(ext)}"


def _prepared(session: Session, view: ScheduleView, origin: Origin, opt: OriginalOptions) -> _Prepared:
    """미리보기와 파일이 함께 쓰는 한 벌: 원본 확인(꺼졌으면 409 export_unavailable) → 고칠 목록 → 쓸 수 없는 칸 옮김 → 사본."""
    state, row, data = _state(session, origin, None, check=False)
    if not state.on or row is None or data is None:
        raise _unavailable(state.reason or FILE_GONE)
    try:
        source = read_source(raw_path(row.sha256), origin.kind, origin.sheet)
    except ImportProblem as e:
        raise _unavailable(e.message) from None
    edits = _writable(build_edits(view, origin, source, opt), origin, data)
    writes = writes_of(edits, origin)
    try:
        copy = xlsx_patch.patch_xlsx(data, origin.sheet or "", writes) if origin.kind == "sheet" else \
            csv_patch.patch_csv(data, writes)
    except PatchProblem as e:
        raise _unavailable(e.message) from None
    name = _copy_name(row, origin, view)
    return _Prepared(data, source, edits, name, copy, edits_token(edits, name))


def _sheet_names(data: bytes) -> list[str]:
    """통합 문서의 일반 시트 이름(차트 시트는 뺀다)."""
    wb = load_workbook(io.BytesIO(data), read_only=True)
    try:
        return [ws.title for ws in wb.worksheets]
    finally:
        wb.close()


def _rows(source: SourceSheet, extra: dict[tuple[int, int], str]) -> tuple[int, list[dict]]:
    """(폭, 1행부터 끝까지의 줄) — 칸은 원본 글, extra(덧붙는 칸의 새 글)가 있으면 그것."""
    texts = {k: c.text for k, c in source.cells.items()} | extra
    width = max((c for _, c in texts), default=0)
    last = max((n for n, _ in texts), default=0)
    return width, [{"n": n, "cells": [texts.get((n, c), "") for c in range(1, width + 1)]} for n in range(1, last + 1)]


def original_preview(session: Session, view: ScheduleView, origin: Origin, opt: OriginalOptions,
                     sheet: str | None) -> OriginalPreviewOut:
    """원본 시트(덧붙는 줄 포함)와 고칠 목록. sheet 가 연결된 시트가 아니면 그 시트의 줄만(고칠 것은 비움) — token·요약은 파일 전체의 것."""
    p = _prepared(session, view, origin, opt)
    names = _sheet_names(p.data) if origin.kind == "sheet" else []
    linked = (origin.sheet or names[0]) if names else None
    if sheet is not None and sheet != linked and sheet not in names:
        raise ApiError(422, "export_sheets", UNKNOWN_SHEET.format(sheet))
    names_of = {a.id: a.name for a in view.activities}
    head = {"token": p.token, "file_name": p.file_name, "sheets": names, "notes": list(p.edits.notes),
            "counts": p.edits.counts(), "summary": p.edits.summary()}
    if sheet is not None and sheet != linked:
        try:
            other = read_source(raw_path(origin.sha256), "sheet", sheet)
        except ImportProblem as e:
            raise _unavailable(e.message) from None
        width, rows = _rows(other, {})
        return OriginalPreviewOut(**head, sheet=sheet, width=width, rows=rows, merges=[list(m) for m in other.merges],
                                  edits=[], appended=[], not_appended=[], missing=[])
    width, rows = _rows(p.source, {(e.row, e.col): e.new for e in p.edits.edits if e.kind == "append"})
    name_col = origin.columns.get("name")
    row_ids = {r: aid for aid, r in origin.lines.items()}

    def row_name(r: int) -> str:
        cell = p.source.cells.get((r, name_col)) if name_col else None
        return cell.text if cell else ""

    return OriginalPreviewOut(
        **head, sheet=linked, width=width, rows=rows, merges=[list(m) for m in p.source.merges],
        edits=[{"row": e.row, "col": e.col, "field": e.field, "kind": e.kind, "old": e.old, "new": e.new,
                "activity_id": e.activity_id, "name": names_of.get(e.activity_id, ""), "note": e.note}
               for e in p.edits.edits],
        appended=[{"row": r, "activity_id": aid, "name": names_of.get(aid, "")} for r, aid in p.edits.appended],
        not_appended=[{"activity_id": aid, "name": names_of.get(aid, "")} for aid in p.edits.not_appended],
        missing=[{"row": r, "activity_id": row_ids.get(r), "name": row_name(r)} for r in p.edits.missing],
    )


def original_file(session: Session, view: ScheduleView, origin: Origin, opt: OriginalOptions,
                  token: str | None = None) -> tuple[bytes, str]:
    """(사본, 파일 이름) — 미리보기와 같은 _prepared. token 이 미리보기의 것과 다르면 409 export_stale."""
    p = _prepared(session, view, origin, opt)
    if token is not None and token != p.token:
        raise ApiError(409, "export_stale", service.STALE)
    return p.copy, p.file_name


def media_type(origin: Origin) -> str:
    return service.XLSX_TYPE if origin.kind == "sheet" else CSV_TYPE
