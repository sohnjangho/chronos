"""가져오기 시험 파일 다섯을 이 폴더에 만든다(양식 불문 가져오기). 다시 만들려면:
cd backend && .venv/bin/python tests/fixtures/import/make.py

날짜는 손으로 적지 않는다: 건설 분야 기본 달력(주 6일·KR 공휴일)으로 core.cpm.compute 를 돌려 얻은 값을 쓴다 —
그래서 가져온 직후 계산 날짜가 원본과 같다. 착공 2027-03-02. 자료는 모두 가상(5층 사무동 신축 · 가상건설).
"""

import struct
import sys
import zlib
from datetime import date, datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[3]))  # 앱 패키지(app)를 찾게 한다

from openpyxl import Workbook
from openpyxl.styles import PatternFill

from app.core.cpm import compute
from app.core.model import Activity, CalendarSpec, Relation, Schedule, WbsNode
from app.domains.loader import resolve_pack
from app.harness.assemble import holidays_of

HERE = Path(__file__).parent
START = date(2027, 3, 2)
WEEK_ONE = date(2027, 3, 1)  # ③ 간트 눈금의 첫 칸(「3월 1주」)의 첫날 — 칸마다 7일
BAR = PatternFill("solid", fgColor="4472C4")
WHITE = PatternFill("solid", fgColor="FFFFFF")

# (id, 이름, 기간, [(선행, 종류, 간격)])
TITLED = [
    ("1", "가설 울타리 설치", 5, []),
    ("2", "터파기", 8, []),
    ("3", "버림 콘크리트", 2, [("2", "FS", 0)]),
    ("4", "기초 철근 배근", 6, [("2", "FS", 0), ("3", "SS", 1)]),
    ("5", "방수 자재 반입", 3, []),
    ("6", "기초 거푸집·타설", 4, [("1", "FS", 0), ("4", "FS", 0)]),
    ("7", "지하 외벽 방수", 5, [("6", "FS", 0)]),
    ("8", "되메우기", 4, [("5", "FS", 0), ("7", "SS", 2)]),
]
TWO_ROW = [  # 선행은 날짜 계산에만 쓴다(파일에는 선행 열이 없다)
    ("1-1", "측량·규준틀", 4, []),
    ("1-2", "터파기", 6, [("1-1", "FS", 0)]),
    ("1-3", "잡석 다짐", 3, [("1-2", "FS", 0)]),
    ("2-1", "기초 타설", 5, [("1-3", "FS", 0)]),
    ("2-2", "지하 1층 골조", 8, [("2-1", "FS", 0)]),
    ("2-3", "지상 1층 골조", 6, [("2-2", "FS", 0)]),
]
TWO_ROW_GROUPS = {"1-1": "1. 토목", "2-1": "2. 골조"}
GANTT = [  # 5번(8행)은 색이 없다 — 날짜 없는 작업
    ("1", "가설 공사", 14, []),
    ("2", "토공사", 12, [("1", "FS", 0)]),
    ("3", "기초 공사", 15, [("2", "FS", 0)]),
    ("4", "지하 골조", 18, [("3", "FS", 0)]),
    ("5", "자재 반입", 6, [("1", "FS", 0)]),
    ("6", "1층 골조", 10, [("4", "SS", 12)]),
]
P6 = [
    ("A1000", "착공 준비", 5, [], "1.1"),
    ("A1010", "가설 공사", 8, [("A1000", "FS", 0)], "1.1"),
    ("A1020", "터파기", 10, [("A1000", "FS", 0)], "1.1"),
    ("A1030", "흙막이", 6, [("A1010", "SS", 2), ("A1020", "FS", 0)], "1.2"),
    ("A1040", "기초 철근", 7, [("A1030", "FS", 0)], "1.2"),
    ("A1050", "기초 타설", 3, [("A1040", "FS", 0)], "1.2"),
    ("A1060", "지하 방수", 5, [("A1050", "FS", 0)], "1.2"),
    ("A1070", "되메우기", 4, [("A1060", "FS", 0)], "1.2"),
]


def dates(rows) -> dict[str, tuple[date, date]]:
    """(id → (시작, 종료)): 건설 기본 달력으로 CPM 을 돌린 이른 날짜."""
    cal = resolve_pack("construction").default_calendar
    schedule = Schedule(
        start=START,
        calendar=CalendarSpec(cal.days_per_week, holidays_of(cal.holidays)),
        wbs=(WbsNode("0", "5층 사무동 신축", None),),
        activities=tuple(Activity(r[0], r[1], "task", "0", r[2]) for r in rows),
        relations=tuple(Relation(p, r[0], t, lag) for r in rows for p, t, lag in r[3]),
    )
    result = compute(schedule)
    return {i: (row.es, row.ef) for i, row in result.rows.items()}


def at(d: date) -> datetime:
    return datetime.combine(d, datetime.min.time())


def save(wb: Workbook, name: str) -> None:
    wb.save(HERE / name)


def titled() -> None:
    """① 제목 두 줄 + 빈 줄 + 머리줄(4행) + 작업 8개 + 끝의 주석."""
    got = dates(TITLED)
    wb = Workbook()
    ws = wb.active
    ws.title = "공정표"
    ws["A1"] = "5층 사무동 신축공사 공정표"
    ws.merge_cells("A1:F1")
    ws["A2"] = "작성: 가상건설 공무팀"
    for col, text in enumerate(["번호", "작업명", "기간(일)", "시작일", "종료일", "선행"], start=1):
        ws.cell(4, col, text)
    for k, (i, name, od, preds) in enumerate(TITLED, start=5):
        es, ef = got[i]
        text = ", ".join(p if (t, lag) == ("FS", 0) else f"{p} {t}{lag:+d}" for p, t, lag in preds)
        for col, value in enumerate([int(i), name, od, at(es), at(ef), text or None], start=1):
            ws.cell(k, col, value)
    ws.cell(13, 1, "※ 우천 시 순연")
    save(wb, "titled.xlsx")


def two_row_header() -> None:
    """② 머리 두 줄(병합) · 묶음 제목 줄 · 날짜는 글 월/일/연 · 기간·선행 열 없음."""
    got = dates(TWO_ROW)
    wb = Workbook()
    ws = wb.active
    ws.title = "공정표"
    ws["A1"], ws["B1"], ws["C1"], ws["C2"], ws["D2"] = "ID", "작업명", "계획", "시작", "종료"
    for cells in ("A1:A2", "B1:B2", "C1:D1"):
        ws.merge_cells(cells)
    k = 3
    for i, name, _, _ in TWO_ROW:
        if i in TWO_ROW_GROUPS:
            ws.cell(k, 2, TWO_ROW_GROUPS[i])
            k += 1
        es, ef = got[i]
        for col, value in enumerate([i, name, es.strftime("%m/%d/%Y"), ef.strftime("%m/%d/%Y")], start=1):
            ws.cell(k, col, value)
        k += 1
    save(wb, "two_row_header.xlsx")


def week(d: date) -> int:
    """눈금 칸 번호(0 = 「3월 1주」 = C열)."""
    return (d - WEEK_ONE).days // 7


def gantt_bars() -> None:
    """③ 제목 · 월+주 두 줄 머리(눈금이 날짜 칸이 아님) · 행마다 색칠 막대(8행은 색 없음, 9행에 흰 칸 하나)."""
    got = dates(GANTT)
    wb = Workbook()
    ws = wb.active
    ws.title = "공정표"
    ws["A1"] = "2027년 5층 사무동 신축공사 공정표"
    ws.merge_cells("A1:N1")
    ws["A2"], ws["B2"] = "번호", "작업명"
    ws.merge_cells("A2:A3")
    ws.merge_cells("B2:B3")
    for m, month in enumerate(["3월", "4월", "5월"]):
        first = 3 + 4 * m
        ws.cell(2, first, month)
        ws.merge_cells(start_row=2, start_column=first, end_row=2, end_column=first + 3)
        for w in range(4):
            ws.cell(3, first + w, f"{w + 1}주")
    for k, (i, name, _, _) in enumerate(GANTT, start=4):
        ws.cell(k, 1, int(i))
        ws.cell(k, 2, name)
        if k == 8:
            continue
        es, ef = got[i]
        first, last = 3 + week(es), 3 + week(ef)
        assert 2 <= last - first + 1 <= 4 and last <= 14, (i, es, ef)
        for col in range(first, last + 1):
            ws.cell(k, col).fill = BAR
        if k == 9:
            ws.cell(k, last + 1 if last < 14 else first - 1).fill = WHITE
    save(wb, "gantt_bars.xlsx")


def p6_pred(k: int, pred: str, kind: str, lag: int) -> str:
    """P6 꼴 선행 한 개: 간격이 있으면 「A1010SS+2d」, 첫 것은 「A1000FS」, 그 뒤의 FS 는 ID 만(「A1020」)."""
    if lag:
        return f"{pred}{kind}{lag:+d}d"
    return f"{pred}{kind}" if k == 0 or kind != "FS" else pred


def p6_export() -> None:
    """④ P6 내보내기 꼴: 영어 머리 · 기간 「5d」 · 날짜 글 일/월/연 · 선행 「A1000FS」「A1010SS+2d; A1020」."""
    got = dates(P6)
    wb = Workbook()
    ws = wb.active
    ws.title = "TASK"
    ws.append(["Activity ID", "Activity Name", "Original Duration", "Start", "Finish", "Predecessors", "WBS Code"])
    for i, name, od, preds, wbs in P6:
        es, ef = got[i]
        text = "; ".join(p6_pred(k, *pred) for k, pred in enumerate(preds))
        ws.append([i, name, f"{od}d", es.strftime("%d/%m/%Y"), ef.strftime("%d/%m/%Y"), text or None, wbs])
    save(wb, "p6_export.xlsx")


def photo_png() -> bytes:
    """⑤ 자리만 둔 작은 그림(4×4 회색). 진짜 공정표 사진은 Task 12 에서 바꾼다."""
    def part(kind: bytes, body: bytes) -> bytes:
        return struct.pack(">I", len(body)) + kind + body + struct.pack(">I", zlib.crc32(kind + body))
    ihdr = struct.pack(">IIBBBBB", 4, 4, 8, 2, 0, 0, 0)
    raw = b"".join(b"\x00" + b"\xc0\xc0\xc0" * 4 for _ in range(4))
    return b"\x89PNG\r\n\x1a\n" + part(b"IHDR", ihdr) + part(b"IDAT", zlib.compress(raw)) + part(b"IEND", b"")


def main() -> None:
    titled()
    two_row_header()
    gantt_bars()
    p6_export()
    (HERE / "photo_schedule.png").write_bytes(photo_png())


if __name__ == "__main__":
    main()
