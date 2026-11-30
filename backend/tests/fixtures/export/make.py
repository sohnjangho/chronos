"""원본 양식 내보내기 시험 파일(form.xlsx · form_footer.xlsx · form_1904.xlsx · form.csv)을 이 폴더에 만든다. 다시 만들려면:
cd backend && .venv/bin/python tests/fixtures/export/make.py

날짜는 손으로 적지 않는다: tests/fixtures/import/make.py 처럼 건설 분야 기본 달력(주 6일·KR 공휴일)으로
core.cpm.compute 를 돌려 얻은 값을 쓴다 — 그래서 같은 작업의 일정(tests/export_kit.linked)과 날짜가 같다.
착공 2027-03-02. 자료는 모두 가상(5층 사무동 신축 · 가상건설).
"""

import csv
import io
import sys
from datetime import date, datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[3]))  # 앱 패키지(app)를 찾게 한다

from openpyxl import Workbook
from openpyxl.chart import BarChart, Reference
from openpyxl.utils.datetime import CALENDAR_MAC_1904

from app.core.cpm import compute
from app.core.model import Activity, CalendarSpec, Relation, Schedule, WbsNode
from app.domains.loader import resolve_pack
from app.harness.assemble import holidays_of

HERE = Path(__file__).parent
START = date(2027, 3, 2)
SHEET = "전체공정"
HEAD = ["No", "공종", "세부 작업", "착수", "완료", "일수", "담당", "비고"]
FIRST = 4  # 첫 작업 줄
# (No, 공종, 세부 작업, 일수, [(선행, 종류, 간격)], 담당)
FORM = [
    ("1", "가설공사", "가설 울타리 설치", 5, [], "가설팀"),
    ("2", "토공사", "터파기", 8, [], "토공팀"),
    ("3", "기초공사", "버림 콘크리트", 2, [("2", "FS", 0)], "골조팀"),
    ("4", "기초공사", "기초 철근 배근", 6, [("2", "FS", 0), ("3", "SS", 1)], "골조팀"),
    ("5", "방수공사", "방수 자재 반입", 3, [], "자재팀"),
    ("6", "기초공사", "기초 거푸집, 타설", 4, [("1", "FS", 0), ("4", "FS", 0)], "골조팀"),  # CSV 에서 따옴표가 붙는 이름
    ("7", "방수공사", "지하 외벽 방수", 5, [("6", "FS", 0)], "방수팀"),
    ("8", "토공사", "되메우기", 4, [("5", "FS", 0), ("7", "SS", 2)], "토공팀"),
]


def schedule() -> Schedule:
    """FORM 의 일정(건설 기본 달력) — 시험 파일의 날짜와 시험 일정(export_kit)이 같은 계산에서 나온다."""
    cal = resolve_pack("construction").default_calendar
    return Schedule(
        start=START,
        calendar=CalendarSpec(cal.days_per_week, holidays_of(cal.holidays)),
        wbs=(WbsNode("0", "5층 사무동 신축", None),),
        activities=tuple(Activity(r[0], r[2], "task", "0", r[3]) for r in FORM),
        relations=tuple(Relation(p, r[0], t, lag) for r in FORM for p, t, lag in r[4]),
    )


def dates() -> dict[str, tuple[date, date]]:
    """(No → (착수, 완료)): 건설 기본 달력으로 CPM 을 돌린 이른 날짜."""
    return {i: (row.es, row.ef) for i, row in compute(schedule()).rows.items()}


def at(d: date) -> datetime:
    return datetime.combine(d, datetime.min.time())


def form(footer: bool = False, epoch=None) -> Workbook:
    """표지 · 전체공정(제목 병합 · 작성 글 · 머리 · 작업 8줄 · 빈 줄 둘) · 공종별 집계(막대 차트 · SUM 한 칸)."""
    got = dates()
    wb = Workbook()
    if epoch is not None:
        wb.epoch = epoch
    cover = wb.active
    cover.title = "표지"
    cover["B3"], cover["B5"], cover["B6"] = "5층 사무동 신축공사", "전체 공정표", "가상건설 공무팀"
    ws = wb.create_sheet(SHEET)
    ws["A1"] = "5층 사무동 신축공사 전체공정표"
    ws.merge_cells("A1:H1")
    ws["A2"] = "작성: 가상건설 공무팀 · 2027.02.20"
    for col, text in enumerate(HEAD, start=1):
        ws.cell(3, col, text)
    for k, (i, trade, name, od, _, crew) in enumerate(FORM, start=FIRST):
        es, ef = got[i]
        ws.cell(k, 1, int(i))
        ws.cell(k, 2, trade)
        ws.cell(k, 3, name)
        if k <= 9:  # 착수: 4~9행 날짜 칸, 10~11행 글
            ws.cell(k, 4, at(es)).number_format = "yyyy.mm.dd"
        else:
            ws.cell(k, 4, es.strftime("%Y.%m.%d"))
        if k <= 7:  # 완료: 4~7행 날짜 칸, 8~9행 수식, 10~11행 글
            ws.cell(k, 5, at(ef)).number_format = "yyyy.mm.dd"
        elif k <= 9:
            ws.cell(k, 5, f"=D{k}+F{k}-1").number_format = "yyyy.mm.dd"
        else:
            ws.cell(k, 5, ef.strftime("%Y.%m.%d"))
        ws.cell(k, 6, od)
        ws.cell(k, 7, crew)
    if footer:
        ws["A12"], ws["F12"] = "합계", f"=SUM(F{FIRST}:F11)"
        ws["F14"] = "결재"
        ws.merge_cells("F14:H15")
    ws.page_setup.orientation = "landscape"
    ws.page_setup.paperSize = ws.PAPERSIZE_A3
    summary = wb.create_sheet("공종별 집계")
    summary.append(["공종", "작업 수"])
    trades = sorted({r[1] for r in FORM})
    for t in trades:
        summary.append([t, sum(r[1] == t for r in FORM)])
    summary.cell(len(trades) + 2, 1, "합계")
    summary.cell(len(trades) + 2, 2, f"=SUM(B2:B{len(trades) + 1})")
    chart = BarChart()
    chart.add_data(Reference(summary, min_col=2, min_row=1, max_row=len(trades) + 1), titles_from_data=True)
    chart.set_categories(Reference(summary, min_col=1, min_row=2, max_row=len(trades) + 1))
    summary.add_chart(chart, "D2")
    return wb


def form_csv() -> bytes:
    """같은 표를 CP949 · CRLF · 쉼표로: 날짜는 글 2027-03-22, 일수는 「5일」(이름 한 칸은 쉼표가 있어 따옴표)."""
    got = dates()
    out = io.StringIO()
    w = csv.writer(out, lineterminator="\r\n")
    w.writerow(["5층 사무동 신축공사 전체공정표"] + [""] * 7)
    w.writerow(["작성: 가상건설 공무팀"] + [""] * 7)
    w.writerow(HEAD)
    for i, trade, name, od, _, crew in FORM:
        es, ef = got[i]
        w.writerow([i, trade, name, es.isoformat(), ef.isoformat(), f"{od}일", crew, ""])
    return out.getvalue().encode("cp949")


def main() -> None:
    form().save(HERE / "form.xlsx")
    form(footer=True).save(HERE / "form_footer.xlsx")
    form(epoch=CALENDAR_MAC_1904).save(HERE / "form_1904.xlsx")
    (HERE / "form.csv").write_bytes(form_csv())


if __name__ == "__main__":
    main()
