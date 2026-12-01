"""원본 양식 내보내기(설계 2·6절): 일정·초안이 원본 표와 이어졌는지(꺼졌으면 까닭), 이어졌으면 그 원본 사본에 그 칸만 적는다.

- 미리보기와 파일은 같은 _prepared(고칠 목록 → 쓸 수 없는 칸을 「그대로 둠」으로 옮긴 목록 → 사본)를 쓴다. 미리보기도 사본을
  실제로 만들어 본다 — 미리보기는 되는데 파일이 거부되는 일이 없다. token 은 그 목록 + 파일 이름의 해시(edits_token).
- 원본 파일은 sha256 으로 찾는다(숨긴 파일도 된다 — 완전히 지운 뒤 같은 내용을 다시 올리면 다시 켜진다). 읽기만 한다.
- LLM 을 부르지 않는다.
"""

import hashlib
import io
import logging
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
    year_notes,
)
from app.files.schedule_import import (
    ImportProblem,
    Origin,
    _full_load,
    _read_styles,
    _text,
)
from app.files.xlsx_patch import PatchProblem, Write, writes_of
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

logger = logging.getLogger(__name__)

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
DRAFT_BROKEN = "초안을 계산할 수 없습니다 — 초안 검토 창에서 확인하세요"  # 열린 초안의 검토 계산이 422
MILESTONES_ONLY = "마일스톤 현황은 엑셀·PDF 로 냅니다"  # 마일스톤의 원본 양식·Word 가 꺼진 까닭
# 쓸 수 없는 칸(미리보기 때 「그대로 둠」으로 옮긴다)
BLOCKED = "그대로 둠 — 수식·배열 수식·데이터 표 칸은 엑셀이 다시 계산합니다"
ENCODING_KEPT = "그대로 둠 — 원본 인코딩({})으로 적을 수 없는 글자가 있습니다"
BLOCKED_NOTE = "적을 수 없는 칸 {}개는 그대로 둡니다"
ENCODING_NOT_APPENDED = "원본 인코딩({})으로 적을 수 없는 이름이라 덧붙이지 못한 작업 {}개"
TABLE_NOTE = "덧붙인 줄은 엑셀 표 범위 밖에 놓입니다 — 표 범위는 늘어나지 않습니다"
DRAFT_NOTE = "초안 · 저장 전 — 확정된 일정이 아닙니다"
CUT_NOTE = "외 {}은 미리보기에서 생략했습니다"  # 「30줄·134열」
HIDDEN_NOTE = "숨긴 시트 {}개는 미리보기에 보이지 않습니다"
UNKNOWN_SHEET = "모르는 시트 이름입니다: {}"
SHEET_UNREADABLE = "이 시트는 미리 볼 수 없습니다"
CSV_TYPE, TSV_TYPE = "text/csv", "text/tab-separated-values"
# 미리보기 상한: 연결된 시트는 1행부터 「마지막 자료 줄·덧붙는 줄 + MARGIN」까지(최대 MAX_ROWS), 다른 시트는 앞 OTHER_ROWS 줄.
# 열은 MAX_COLS 까지, 칸 글은 MAX_TEXT 자까지. 파일(사본)은 원본 바이트에서 만들므로 잘리지 않는다.
MARGIN, MAX_ROWS, OTHER_ROWS, MAX_COLS, MAX_TEXT = 20, 2200, 200, 60, 200
OTHER_CUT_NOTE = f"앞 {OTHER_ROWS}줄 · {MAX_COLS}열까지만 보입니다"  # 다른 시트 탭 — 그 밖은 읽지 않아 수를 세지 않는다

GROUP = {"gantt": "일정", "table": "일정", "cpm": "일정", "progress": "진행·보고", "report": "진행·보고",
         "compare": "검토", "draft": "검토", "milestones": "진행·보고"}
XLSX_TARGETS = ("gantt", "table", "progress", "compare", "draft", "milestones")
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


def _state(session: Session, origin: Origin | None, reason: str | None) -> tuple[FormatState, FileRow | None, bytes | None]:
    """(상태, 파일 줄, 원본 바이트). 켜짐/꺼짐과 미리보기·파일이 같은 차례로 본다 — 꾸러미를 고칠 수 없으면 어디서나 같은 까닭."""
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
    state, row, _ = _state(session, origin, reason)
    return state, row


def _static(target: Target, fmt: Format, original: FormatState) -> FormatState:
    """설계 2절의 표."""
    if fmt == "pdf":
        return FormatState(on=True)
    if target == "cpm":
        return _off(CPM_PDF_ONLY)
    if target == "milestones" and fmt in ("original", "docx"):
        return _off(MILESTONES_ONLY)
    if fmt == "xlsx":
        return FormatState(on=True) if target in XLSX_TARGETS else _off(NO_XLSX.format(TARGET_LABEL[target]))
    if fmt == "docx":
        return FormatState(on=True) if target == "report" else _off(WORD_REPORT_ONLY)
    return original if target in ORIGINAL_TARGETS else _off(NOT_FOR_TARGET)


def targets(original: FormatState, *, draft_route: bool, off: str | None = None) -> list[TargetState]:
    """여덟 대상 × 네 형식. 일정의 길에서는 초안이 모두 꺼지고(DRAFT_ELSEWHERE), 초안의 길에서는 초안만 켜진다.
    off 가 있으면 모두 그 까닭으로 꺼진다(저장된 초안 SAVED_MESSAGE · 계산할 수 없는 초안 DRAFT_BROKEN)."""
    out = []
    for target, label in TARGET_LABEL.items():
        if off is not None:
            formats = dict.fromkeys(FORMAT_LABEL, _off(off))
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
    after = tuple(replace(e, kind="kept", new="", value=None, write=None, note=note) if id(e) in kept else e for e in edits.edits)
    gone = set(year_notes(edits.edits)) - set(news := year_notes(after))  # 옮긴 칸이 든 연도 알림 줄은 남은 칸으로 다시 묶는다
    notes = [n for n in notes if n not in gone] + [n for n in news if n not in notes]
    return replace(edits, notes=tuple(notes), edits=after)


def _copy_name(row: FileRow, origin: Origin, view: ScheduleView, draft: bool) -> str:
    """「{원본 이름(확장자 앞)}_ChronOS_{기준일 또는 오늘}.{원본 확장자}」 — 초안이면 「…_ChronOS_초안_{날짜}…」
    (원본 칸 밖에는 적지 않으므로 초안 표시는 파일 이름에만)."""
    stem, dot, ext = row.name.rpartition(".")
    if not dot or not stem:
        stem, ext = row.name, "xlsx" if origin.kind == "sheet" else "csv"
    day = view.data_date or service.today()
    mark = "_초안" if draft else ""
    return f"{safe_file_name(stem)}_ChronOS{mark}_{day.isoformat()}.{safe_file_name(ext)}"


def _unwritable_names(view: ScheduleView, origin: Origin, opt: OriginalOptions, data: bytes) -> tuple[set[str], str]:
    """(CSV 원본 인코딩으로 이름을 적을 수 없어 덧붙이지 않을 작업 id, 인코딩) — 이름이 빈 줄을 만들지 않게."""
    if origin.kind != "table" or not opt.append or origin.columns.get("name") is None:
        return set(), ""
    added = [a for a in view.activities if a.id not in origin.lines]
    try:
        bad, encoding = csv_patch.unencodable(data, [Write(k, 1, a.name, "text") for k, a in enumerate(added, start=1)])
    except PatchProblem as e:
        raise _unavailable(e.message) from None
    return {added[k - 1].id for k, _ in bad}, encoding


def _edit_list(session: Session, view: ScheduleView, origin: Origin,
               opt: OriginalOptions) -> tuple[FileRow, bytes, SourceSheet, EditList]:
    """원본 확인(꺼졌으면 409 export_unavailable) → 고칠 목록 → 쓸 수 없는 칸 옮김(사본은 만들지 않는다).
    원본은 연결된 줄과 덧붙일 자리 + MARGIN 줄까지만 읽는다(그 아래 수식으로 채운 열이 있어도 칸을 만들지 않는다)."""
    state, row, data = _state(session, origin, None)
    if not state.on or row is None or data is None:
        raise _unavailable(state.reason or FILE_GONE)
    added = sum(1 for a in view.activities if a.id not in origin.lines)
    try:
        source = read_source(raw_path(row.sha256), origin.kind, origin.sheet, origin.last_line + added + MARGIN)
    except ImportProblem as e:
        raise _unavailable(e.message) from None
    dropped, encoding = _unwritable_names(view, origin, opt, data)
    shown = view.model_copy(update={"activities": [a for a in view.activities if a.id not in dropped]}) if dropped else view
    edits = build_edits(shown, origin, source, opt)
    if origin.kind == "table":  # CSV: 새 값 = 파일에 적히는 글(수식처럼 보이는 글 앞의 「'」까지)
        edits = replace(edits, edits=tuple(replace(e, new=csv_patch.cell_text(e.value)) if e.value is not None else e
                                           for e in edits.edits))
    if dropped:
        edits = replace(edits, not_appended=edits.not_appended + tuple(a.id for a in view.activities if a.id in dropped),
                        notes=edits.notes + (ENCODING_NOT_APPENDED.format(encoding, len(dropped)),))
    return row, data, source, _writable(edits, origin, data)


def changed_cells(session: Session, view: ScheduleView, origin: Origin) -> int:
    """기본 옵션의 미리보기가 셀 「바뀌는 칸」 수(counts changed) — 같은 고칠 목록에서, 사본은 만들지 않는다(대화의 준비 카드)."""
    return _edit_list(session, view, origin, OriginalOptions())[3].counts()["changed"]


def _prepared(session: Session, view: ScheduleView, origin: Origin, opt: OriginalOptions, draft: bool) -> _Prepared:
    """미리보기와 파일이 함께 쓰는 한 벌: 고칠 목록(_edit_list) → 사본."""
    row, data, source, edits = _edit_list(session, view, origin, opt)
    writes = writes_of(edits, origin)
    try:
        copy = xlsx_patch.patch_xlsx(data, origin.sheet or "", writes) if origin.kind == "sheet" else \
            csv_patch.patch_csv(data, writes)
    except PatchProblem as e:
        raise _unavailable(e.message) from None
    name = _copy_name(row, origin, view, draft)
    return _Prepared(data, source, edits, name, copy, edits_token(edits, name))


def _sheets(data: bytes) -> list[tuple[str, bool]]:
    """통합 문서의 일반 시트(차트 시트는 뺀다) — (이름, 엑셀에서 숨겼나: hidden·veryHidden)."""
    wb = load_workbook(io.BytesIO(data), read_only=True)
    try:
        return [(ws.title, ws.sheet_state != "visible") for ws in wb.worksheets]
    finally:
        wb.close()


def _short(text: str) -> str:
    return text if len(text) <= MAX_TEXT else text[:MAX_TEXT - 1] + "…"


def _grid(texts: dict[tuple[int, int], str], last: int, merges, after: int,
          far: int = 0) -> tuple[int, list[dict], list, str | None]:
    """(폭, 1행부터 last 줄까지의 줄, 그 안의 병합, 생략 알림). 열은 MAX_COLS 까지, 칸 글은 MAX_TEXT 자까지.
    after = texts 밖(읽지 않은 아래)에 있던 내용 줄 수, far = texts 밖에서 본 가장 먼 열."""
    far = max([far, *(c for _, c in texts)])
    width = min(far, MAX_COLS)
    rows_cut = len({n for n, _ in texts if n > last}) + after
    rows = [{"n": n, "cells": [_short(texts.get((n, c), "")) for c in range(1, width + 1)]} for n in range(1, last + 1)]
    kept = [list(m) for m in merges if m[0] <= last and m[1] <= width]
    parts = [f"{rows_cut}줄"] * bool(rows_cut) + [f"{far - width}열"] * bool(far > width)
    return width, rows, kept, CUT_NOTE.format("·".join(parts)) if parts else None


def _other(path, data: bytes, sheet: str) -> tuple[int, list[dict], list, str | None]:
    """다른 시트 탭: 앞 OTHER_ROWS 줄 · MAX_COLS 열만 읽는다(가져오기의 검사를 지나지 않은 시트라 끝까지 훑지 않는다 — 한 줄·한 열을
    더 읽어 그 밖에 내용이 있는지만 본다. 그래서 알림은 수를 세지 않는다) + 병합(가져오기와 같은 거르개를 지나면)."""
    texts: dict[tuple[int, int], str] = {}
    more = False
    wb = load_workbook(io.BytesIO(data), read_only=True, data_only=True)
    try:
        ws = wb[sheet]
        ws.reset_dimensions()
        rows = ws.iter_rows(max_row=OTHER_ROWS + 1, max_col=MAX_COLS + 1, values_only=True)
        for n, raw in enumerate(rows, start=1):
            got = [(c, t) for c, v in enumerate(raw, start=1) if v is not None and (t := _text(v))]
            inside = [(c, t) for c, t in got if n <= OTHER_ROWS and c <= MAX_COLS]
            more = more or len(inside) < len(got)
            texts |= {(n, c): t for c, t in inside}
    finally:
        wb.close()
    styles = _read_styles(path, sheet) if _full_load(path) else None
    last = max((n for n, _ in texts), default=0)
    width, rows_out, merges, _ = _grid(texts, last, (styles or {}).get("merges", ()), 0)
    return width, rows_out, merges, OTHER_CUT_NOTE if more else None


def _data_start(origin: Origin, source: SourceSheet) -> int:
    """연결된 시트의 자료 시작 줄(화면의 「바뀐 줄만 보기」가 그 위 줄을 머리로 남긴다). 연결의 읽는 법(layout.data_start)에서 —
    기본 읽는 법([1]·2)인데 1행이 빈 파일이면 가져오기(table_from)처럼 첫 내용 줄 다음 줄. layout 의 줄 번호가 실제와 다를 수 있어
    가장 이른 작업 줄(lines)보다 크지 않게 잡는다(묶음 제목 줄은 연결에 남지 않아 볼 수 없다)."""
    heads, start = list(origin.layout.get("header_rows") or [1]), int(origin.layout.get("data_start") or 2)
    first = min((n for n, _ in source.cells), default=1)
    if (heads, start) == ([1], 2) and first != 1:
        start = first + 1
    return min([start, *origin.lines.values()])


def original_preview(session: Session, view: ScheduleView, origin: Origin, opt: OriginalOptions,
                     sheet: str | None, draft: bool = False) -> OriginalPreviewOut:
    """원본 시트(덧붙는 줄 포함 — 상한 안)와 고칠 목록. sheet 가 연결된 시트가 아니면 그 시트의 앞 줄만(고칠 것은 비움) —
    token·요약·알림은 파일 전체의 것. 초안이면 알림 맨 앞에 DRAFT_NOTE."""
    p = _prepared(session, view, origin, opt, draft)
    every = _sheets(p.data) if origin.kind == "sheet" else []
    linked = (origin.sheet or every[0][0]) if every else None
    names = [n for n, hidden in every if not hidden or n == linked]
    hidden = len(every) - len(names)
    if sheet is not None and sheet != linked and sheet not in names:
        raise ApiError(422, "export_sheets", UNKNOWN_SHEET.format(sheet))
    names_of = {a.id: a.name for a in view.activities}
    notes = [DRAFT_NOTE] * draft + list(p.edits.notes)
    tail = [HIDDEN_NOTE.format(hidden)] * bool(hidden)
    head = {"token": p.token, "file_name": p.file_name, "sheets": names, "counts": p.edits.counts(),
            "summary": p.edits.summary()}
    if sheet is not None and sheet != linked:
        try:
            width, rows, merges, cut = _other(raw_path(origin.sha256), p.data, sheet)
        except Exception as exc:  # 받은 파일은 무엇이든 될 수 있다 — 그 탭만 못 보이고 형식은 그대로
            logger.warning("원본의 다른 시트를 미리 보지 못했습니다 (%s)", type(exc).__name__)
            raise ApiError(422, "export_sheets", SHEET_UNREADABLE) from exc
        return OriginalPreviewOut(**head, notes=notes + [cut] * bool(cut) + tail, sheet=sheet, width=width, rows=rows,
                                  merges=merges, edits=[], appended=[], not_appended=[], missing=[])
    texts = {k: c.text for k, c in p.source.cells.items() if c.text}
    texts |= {(e.row, e.col): e.new for e in p.edits.edits if e.kind == "append"}
    bottom = max([origin.last_line] + [r for r, _ in p.edits.appended])
    last = min(max((n for n, _ in texts), default=0), bottom + MARGIN, MAX_ROWS)
    width, rows, merges, cut = _grid(texts, last, p.source.merges, p.source.rows_after)
    name_col = origin.columns.get("name")
    row_ids = {r: aid for aid, r in origin.lines.items()}

    def row_name(r: int) -> str:
        cell = p.source.cells.get((r, name_col)) if name_col else None
        return cell.text if cell else ""

    return OriginalPreviewOut(
        **head, notes=notes + [cut] * bool(cut) + tail, sheet=linked, width=width, rows=rows, merges=merges,
        data_start=_data_start(origin, p.source),
        edits=[{"row": e.row, "col": e.col, "field": e.field, "kind": e.kind, "old": e.old, "new": e.new,
                "activity_id": e.activity_id, "name": names_of.get(e.activity_id, ""), "note": e.note}
               for e in p.edits.edits],
        appended=[{"row": r, "activity_id": aid, "name": names_of.get(aid, "")} for r, aid in p.edits.appended],
        not_appended=[{"activity_id": aid, "name": names_of.get(aid, "")} for aid in p.edits.not_appended],
        missing=[{"row": r, "activity_id": row_ids.get(r), "name": row_name(r)} for r in p.edits.missing],
    )


def original_file(session: Session, view: ScheduleView, origin: Origin, opt: OriginalOptions,
                  token: str | None = None, draft: bool = False) -> tuple[bytes, str]:
    """(사본, 파일 이름) — 미리보기와 같은 _prepared. token 이 미리보기의 것과 다르면 409 export_stale."""
    p = _prepared(session, view, origin, opt, draft)
    if token is not None and token != p.token:
        raise ApiError(409, "export_stale", service.STALE)
    return p.copy, p.file_name


def media_type(origin: Origin, file_name: str) -> str:
    """사본의 종류 — 표 원본은 사본 이름(원본 확장자)이 .tsv 면 TSV."""
    if origin.kind == "sheet":
        return service.XLSX_TYPE
    return TSV_TYPE if file_name.lower().endswith(".tsv") else CSV_TYPE
