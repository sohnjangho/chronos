"""엑셀 내보내기의 「책」(시트 → 줄 → 칸: 값·종류·칠·굵기·열 너비).

미리보기와 파일이 같은 책을 쓴다 — 미리보기는 preview(), 파일은 같은 책을 그대로 적는다(설계 4절).
"""

import hashlib
import json
import re
from dataclasses import dataclass
from datetime import date
from typing import Literal

from openpyxl.cell.cell import ILLEGAL_CHARACTERS_RE
from pydantic import BaseModel, ConfigDict

Target = Literal["gantt", "table", "cpm", "progress", "report", "compare", "draft", "milestones"]
Format = Literal["xlsx", "pdf", "original", "docx"]
TARGET_LABEL = {"gantt": "간트", "table": "스케줄표", "cpm": "CPM 네트워크", "progress": "진도율", "report": "보고서", "compare": "비교", "draft": "초안",
                "milestones": "마일스톤"}
FORMAT_LABEL = {"xlsx": "엑셀", "pdf": "인쇄용 PDF", "original": "원본 양식", "docx": "Word"}
PREVIEW_ROWS, MAX_BAR_COLS = 50, 400
FILL = {"head": "DCE3EE", "group": "EEF1F6", "critical": "E5484D", "float": "5B8DEF", "data_date": "FFE8B3"}  # RRGGBB
BUMPED = "막대 칸이 400개를 넘어 {} 단위로 바꿨습니다."  # {} = 주 | 월
CUT = "막대 칸이 400개를 넘어 {}까지만 그렸습니다."  # {} = 끝 달(2061년 4월) — 월 단위로도 넘을 때(33년 넘음)

DEFAULT_NAME = "내보내기"
_UNSAFE = re.compile(r'[\\/:*?"<>|\x00-\x1f\x7f]')


@dataclass(frozen=True)
class Cell:
    value: str | int | float | date | None = None
    kind: Literal["text", "number", "date", "blank"] = "blank"
    fill: str | None = None
    bold: bool = False
    fmt: str | None = None  # 수 칸의 엑셀 서식(없으면 General)


@dataclass(frozen=True)
class Sheet:
    name: str
    widths: tuple[float, ...]  # 열 너비(엑셀 단위)
    rows: tuple[tuple[Cell, ...], ...]  # 머리줄 포함
    head_rows: int = 1


@dataclass(frozen=True)
class Book:
    file_name: str
    sheets: tuple[Sheet, ...]
    notes: tuple[str, ...] = ()
    all_sheets: tuple[str, ...] = ()  # 이 대상이 낼 수 있는 모든 시트 이름(시트 고르기 전) — 화면의 시트 고르기


def text(v: object, **style) -> Cell:
    """글 칸. 수·날짜처럼 보이거나 = + - @ 로 시작해도 글이다(수식으로 쓰지 않는다).
    xlsx 에 쓸 수 없는 제어 글자는 여기서 뺀다 — 미리보기와 파일이 같은 값을 갖는다."""
    return Cell("" if v is None else ILLEGAL_CHARACTERS_RE.sub("", str(v)), "text", **style)


def number(v: float | None, **style) -> Cell:  # int 도 받는다(PYI041)
    return Cell(**style) if v is None else Cell(v, "number", **style)


def day(v: date | None, **style) -> Cell:
    return Cell(**style) if v is None else Cell(v, "date", **style)


def _cell_json(c: Cell) -> dict:
    v = c.value.isoformat() if isinstance(c.value, date) else c.value
    return {"v": v, "k": c.kind, "fill": c.fill, "bold": c.bold}


def preview(book: Book) -> dict:
    """미리보기 JSON: 시트마다 앞 PREVIEW_ROWS 줄(머리줄 포함)과 전체 줄 수. 날짜는 ISO 글. all_sheets 는 고르기 전의 모든 시트 이름."""
    return {
        "file_name": book.file_name,
        "notes": list(book.notes),
        "all_sheets": list(book.all_sheets),
        "sheets": [
            {
                "name": s.name,
                "widths": list(s.widths),
                "head_rows": s.head_rows,
                "total_rows": len(s.rows),
                "rows": [[_cell_json(c) for c in r] for r in s.rows[:PREVIEW_ROWS]],
            }
            for s in book.sheets
        ],
    }


def book_token(book: Book) -> str:
    """책 전체(파일 이름·알림·시트마다 이름·열 너비·머리줄 수·모든 칸)의 sha256 앞 24자.
    미리보기가 준 것과 파일 요청 때 다시 만든 것이 다르면 본 것과 다른 파일이다(409)."""
    whole = {
        "file_name": book.file_name,
        "notes": list(book.notes),
        "sheets": [[s.name, list(s.widths), s.head_rows, [[_cell_json(c) for c in r] for r in s.rows]] for s in book.sheets],
    }
    raw = json.dumps(whole, ensure_ascii=False, separators=(",", ":"), sort_keys=True)
    return hashlib.sha256(raw.encode()).hexdigest()[:24]


def safe_file_name(name: str) -> str:
    """경로·금지 글자(\\ / : * ? " < > |)와 제어 글자를 빼고 앞뒤 빈칸·점을 뗀다. 비면 「내보내기」."""
    return _UNSAFE.sub("", name).strip(" .") or DEFAULT_NAME


def file_name(schedule: str, version: int | None, target: Target, day: date, ext: str = "xlsx") -> str:
    """「{일정}_v{버전}_{대상}_{YYYY-MM-DD}.xlsx」. 버전이 없으면 그 조각을 뺀다."""
    parts = [safe_file_name(schedule), *([f"v{version}"] if version is not None else []), TARGET_LABEL[target], day.isoformat()]
    return f"{'_'.join(parts)}.{ext}"


class BookOptions(BaseModel):
    model_config = ConfigDict(extra="forbid")

    sheets: list[str] | None = None  # 넣을 시트 이름(None = 모두)
    bar_unit: Literal["day", "week", "month"] = "week"
    use_plan: bool = False  # 시작·종료를 계획(Plan) 값으로
    columns: list[str] | None = None  # 스케줄표: 화면에서 보이는 칸의 열쇠(차례 그대로)
    file_name: str | None = None
