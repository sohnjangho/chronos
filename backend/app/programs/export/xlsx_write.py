"""책 → xlsx 바이트. 미리보기와 같은 책을 칸 그대로 적는다(값·종류·칠·굵기·열 너비·틀 고정)."""

import io

from openpyxl import Workbook
from openpyxl.cell import WriteOnlyCell
from openpyxl.styles import Font, PatternFill
from openpyxl.utils import get_column_letter

from app.programs.export.book import Book, Cell

DATE_FORMAT = "yyyy-mm-dd"
_BOLD = Font(bold=True)


def _cell(ws, c: Cell):
    out = WriteOnlyCell(ws, value=c.value)
    if c.kind == "text":
        out.data_type = "s"  # = + - @ 로 시작해도 수식이 아닌 글로
    elif c.kind == "date":
        out.number_format = DATE_FORMAT
    if c.fmt:
        out.number_format = c.fmt
    if c.fill:
        out.fill = PatternFill(fill_type="solid", fgColor=c.fill)
    if c.bold:
        out.font = _BOLD
    return out


def write_xlsx(book: Book) -> bytes:
    wb = Workbook(write_only=True)
    for sheet in book.sheets:
        ws = wb.create_sheet(sheet.name)
        for i, w in enumerate(sheet.widths, start=1):
            ws.column_dimensions[get_column_letter(i)].width = w
        ws.freeze_panes = f"A{sheet.head_rows + 1}"
        for row in sheet.rows:
            ws.append([_cell(ws, c) for c in row])
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()
