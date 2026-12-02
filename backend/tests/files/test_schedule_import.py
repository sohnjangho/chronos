"""공정표 가져오기의 코드 쪽(app.files.schedule_import, Task 53): 표 전체 읽기·기간/선행/날짜 읽기·행 → 액티비티.

LLM 은 부르지 않는다(판단은 tests/tools/test_import_tool.py). 자료는 모두 가상.
"""

import hashlib
import importlib
import io
import zipfile
from datetime import UTC, date, datetime

import pytest
from openpyxl import Workbook
from openpyxl.styles import PatternFill

from app.core.model import Activity, CalendarSpec, Relation, Schedule
from app.files import extract
from app.files.schedule_import import (
    GROUP_SKIP,
    NO_NAME_SKIP,
    ROW_LIMIT,
    ImportProblem,
    Layout,
    Plan,
    Timeline,
    Unread,
    card,
    convert,
    day,
    duration,
    method_of,
    plan_from,
    predecessors,
    read_grid,
    read_table,
    table_from,
)
from app.store.files import raw_path
from app.store.schedules import run
from app.store.tables import FileRow
from tests import crafted_zips
from tests.import_files import (
    LAYOUTS,
    PLANS,
    REAL_LAYOUT,
    REAL_PLAN,
    put_data,
    put_fixture,
    truth,
)


def put(session, admin_user, data: bytes, name: str, kind: str, **fields) -> int:
    sha = hashlib.sha256(data).hexdigest()
    path = raw_path(sha)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(data)
    row = FileRow(sha256=sha, name=name, ext=name.rsplit(".", 1)[-1], kind=kind, size=len(data),
                  status="extracted", uploaded_by=admin_user.id, **fields)
    session.add(row)
    session.commit()
    return row.id


def csv_bytes(header: str, n: int) -> bytes:
    lines = [header, *(f"A{i},작업 {i},{i % 5 + 1}," for i in range(1, n + 1))]
    return "\n".join(lines).encode()


def two_sheets() -> bytes:
    wb = Workbook()
    ws = wb.active
    ws.title = "공정표"
    ws.append(["ID", "작업", "기간"])
    ws.append(["A1", "가설 울타리", 5.0])  # 엑셀 숫자 5.0 은 5
    memo = wb.create_sheet("메모")
    memo.append(["항목", "내용"])
    memo.append(["현장", "5층 사무동 신축(가상)"])
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


def test_reads_every_row_not_just_the_first_200(session, admin_user):
    fid = put(session, admin_user, csv_bytes("ID,작업,기간,선행", 250), "긴_공정표.csv", "table")
    table = read_table(session, fid, None)
    assert table.header == ["ID", "작업", "기간", "선행"]
    assert len(table.rows) == 250 and table.rows[-1][0] == 251  # (파일 행 번호, 칸) — 머리가 1행
    assert (table.sheet, table.sheets) == (None, [])


def test_more_than_the_row_limit_is_refused_with_guidance(session, admin_user):
    fid = put(session, admin_user, csv_bytes("ID,작업,기간,선행", ROW_LIMIT + 1), "아주_긴_공정표.csv", "table")
    with pytest.raises(ImportProblem, match="2,000"):
        read_table(session, fid, None)


def test_sheet_by_name_and_unknown_sheet(session, admin_user):
    fid = put(session, admin_user, two_sheets(), "공정표.xlsx", "sheet")
    first = read_table(session, fid, None)
    assert (first.sheet, first.sheets, first.rows) == ("공정표", ["공정표", "메모"], [(2, ["A1", "가설 울타리", "5"])])
    assert read_table(session, fid, "메모").header == ["항목", "내용"]
    with pytest.raises(ImportProblem, match=r"없는 시트입니다: 일정 \(시트: 공정표, 메모\)"):
        read_table(session, fid, "일정")


def test_only_readable_table_files(session, admin_user):
    pdf = put(session, admin_user, b"%PDF-1.4 x", "시방서.pdf", "pdf")
    gone = put(session, admin_user, b"ID,x\n1,y\n", "지운.csv", "table", deleted_at=datetime.now(UTC))
    with pytest.raises(ImportProblem, match="표 파일"):
        read_table(session, pdf, None)
    with pytest.raises(ImportProblem, match="지워진 파일입니다"):
        read_table(session, gone, None)
    with pytest.raises(ImportProblem, match="파일을 찾을 수 없습니다"):
        read_table(session, 999, None)


def test_durations_are_whole_workdays():
    assert [duration(t) for t in ["5", "5.0", "5일", "5 일", "5d", "10 days", "0"]] == [5, 5, 5, 5, 5, 10, 0]
    for bad in ["2주", "2.5", "-1", "약 3일", "99999"]:
        with pytest.raises(ValueError):
            duration(bad)


def test_predecessors_follow_the_table_grammar():
    ids = {"A1010", "A1040", "a1", "A1"}
    assert predecessors("A1010, A1040 SS+15", ids) == [
        {"pred": "A1010", "type": "FS", "lag": 0}, {"pred": "A1040", "type": "SS", "lag": 15},
    ]
    assert predecessors("a1 ff-2", ids) == [{"pred": "a1", "type": "FF", "lag": -2}]  # 종류는 소문자도 받는다
    assert predecessors("", ids) == []
    for text, message in [
        ("A1+3", "관계 종류가 빠졌습니다: A1+3 (예: A1 SS+3)"),
        ("Z9", "없는 액티비티입니다: Z9"),
        ("A1 XX", "선행 형식이 맞지 않습니다: A1 XX"),
        ("A1 SS+999", "선행 간격이 너무 큽니다: A1 SS+999"),
    ]:
        with pytest.raises(ValueError, match=message.replace("(", r"\(").replace(")", r"\)").replace("+", r"\+")):
            predecessors(text, ids)


def test_dates_in_common_forms():
    for text in ["2027-03-02", "2027.3.2", "2027/03/02", "2027년 3월 2일", "2027-03-02 00:00:00"]:
        assert day(text) == date(2027, 3, 2)
    for bad in ["3월 2일", "2027-13-01", "내일"]:
        with pytest.raises(ValueError):
            day(bad)


def table_of(session, admin_user, text: str):
    return read_table(session, put(session, admin_user, text.encode(), "공정.csv", "table"), None)


CSV = "ID,작업,WBS,기간,선행\nS,착공,1.1,0,\nA,울타리,1.2.1,5,S\nB,터파기,,,A\n"
PLAN = Plan(id_col="ID", name_col="작업", wbs_col="WBS", duration_col="기간", pred_col="선행")


def test_convert_keeps_file_values_and_marks_blanks(session, admin_user):
    rows = convert(table_of(session, admin_user, CSV), PLAN)
    got = [(r.line, r.id, r.name, r.wbs, r.od, r.preds) for r in rows.rows]
    assert got == [
        (2, "S", "착공", "1.1", 0, ()),
        (3, "A", "울타리", "1.2.1", 5, ({"pred": "S", "type": "FS", "lag": 0},)),
        (4, "B", "터파기", "0", None, ({"pred": "A", "type": "FS", "lag": 0},)),  # 빈 기간 = None(추정할 칸)
    ]
    assert rows.blanks == 1
    # WBS 코드는 앞부분으로 나무를 만든다. WBS 가 빈 행은 맨 위 「0」(파일 이름)
    assert [(n["code"], n["parent"]) for n in rows.wbs] == [("1", None), ("1.1", "1"), ("1.2", "1"), ("1.2.1", "1.2"),
                                                            ("0", None)]


def test_without_id_or_predecessor_columns(session, admin_user):
    plan = Plan(name_col="작업", duration_col="기간")
    rows = convert(table_of(session, admin_user, CSV), plan)
    assert [(r.id, r.preds) for r in rows.rows] == [("1", None), ("2", None), ("3", None)]  # 선행 열 없음 = 추정
    assert rows.blanks == 3 and [n["code"] for n in rows.wbs] == ["0"]


@pytest.mark.parametrize("text, unit, n", [("3주", "week", 3), ("2 weeks", "week", 2), ("2개월", "month", 2),
                                           ("5d", "day", 5), ("4", "week", 4), ("1 wk", "week", 1), ("3m", "month", 3),
                                           ("6 근무일", "day", 6), ("2달", "month", 2), ("1주일", "week", 1)])
def test_duration_units(text, unit, n):
    assert duration(text, unit) == n


def test_duration_unit_mismatch():
    pytest.raises(ValueError, duration, "2주", "day")
    pytest.raises(ValueError, duration, "5일", "week")
    pytest.raises(ValueError, duration, "3 weeks", "month")


def test_date_orders():
    assert day("03/02/2027", "mdy") == date(2027, 3, 2) and day("03/02/2027", "dmy") == date(2027, 2, 3)
    assert day("3.2.2027", "mdy") == date(2027, 3, 2) and day("2027-03-02", "dmy") == date(2027, 3, 2)  # 연도가 앞이면 하나뿐
    pytest.raises(ValueError, day, "03/02/27", "mdy")  # 두 자리 연도는 읽지 않는다
    pytest.raises(ValueError, day, "13/02/2027", "mdy")
    pytest.raises(ValueError, day, "03/02/2027")  # ymd(기본)는 지금 그대로


def test_attached_predecessors():
    ids = {"A1000", "A1010", "A1020", "PROFS"}
    assert predecessors("A1010SS+2d; A1020, PROFS", ids, "attached") == [
        {"pred": "A1010", "type": "SS", "lag": 2}, {"pred": "A1020", "type": "FS", "lag": 0},
        {"pred": "PROFS", "type": "FS", "lag": 0}]
    assert predecessors("A1000FS; A1020ff-3일", ids, "attached") == [
        {"pred": "A1000", "type": "FS", "lag": 0}, {"pred": "A1020", "type": "FF", "lag": -3}]
    for text in ("Z9FS", "A1000XX", "A1000SS+999d"):
        pytest.raises(ValueError, predecessors, text, ids, "attached")


UNREADABLE = (  # 5행 기간 「2주」(단위 day) · 6행 선행 「ZZ」 · 7행 시작일 「3월 2일」
    "ID,작업,기간,선행,시작\n"
    "A,울타리,5,,2027-03-02\nB,터파기,3,A,2027-03-09\nC,버림,2,B,2027-03-12\n"
    "D,철근,2주,C,2027-03-15\nE,거푸집,4,ZZ,2027-03-20\nF,타설,1,E,3월 2일\n"
)


def test_unreadable_cell_blanks_only_that_cell(session, admin_user):
    plan = Plan(id_col="ID", name_col="작업", duration_col="기간", pred_col="선행", start_col="시작")
    rows = convert(table_of(session, admin_user, UNREADABLE), plan)
    assert len(rows.rows) == 6
    assert rows.rows[3].od is None and rows.rows[3].start == date(2027, 3, 15)  # 기간만 비웠다(추정할 칸)
    assert rows.rows[4].preds == () and rows.rows[4].od == 4  # 선행만 비웠다
    assert rows.rows[5].start is None and rows.rows[5].preds == ({"pred": "E", "type": "FS", "lag": 0},)
    assert rows.notes == ("5행 기간 '2주' — 읽지 못해 비웠습니다", "6행 선행: 없는 액티비티입니다: ZZ — 비웠습니다",
                          "7행 시작일 '3월 2일' — 읽지 못해 비웠습니다")
    assert rows.blanks == 1
    # 못 읽은 기간·날짜 칸은 그 알림 줄과 함께 Unread 로(선행 칸은 남기지 않는다 — LLM 해석의 대상이 아니다)
    assert rows.unread == (Unread(5, "od", "2주", rows.notes[0]), Unread(7, "start", "3월 2일", rows.notes[2]))


def test_finish_before_start_blanks_the_finish(session, admin_user):
    text = "ID,작업,기간,시작,종료\nA,울타리,5,2027-03-10,2027-03-02\nB,터파기,3,2027-03-02,2027-03-04\n"
    plan = Plan(id_col="ID", name_col="작업", duration_col="기간", start_col="시작", finish_col="종료")
    rows = convert(table_of(session, admin_user, text), plan)
    assert [(r.start, r.finish) for r in rows.rows] == [(date(2027, 3, 10), None),
                                                        (date(2027, 3, 2), date(2027, 3, 4))]
    assert rows.notes == ("2행 종료일이 시작일보다 앞서 종료일을 비웠습니다",)
    assert rows.unread == ()  # 읽은 뒤 「종료 < 시작」으로 비운 칸은 못 읽은 칸이 아니다


def test_duplicate_ids_and_cycles_still_refuse(session, admin_user):
    dup = "ID,작업,기간,선행\nA,울타리,1,\nB,터파기,2주,ZZ\nA,중복,1,\n"
    with pytest.raises(ImportProblem, match="4행 ID 가 겹칩니다: A"):
        convert(table_of(session, admin_user, dup), PLAN)
    looped = "ID,작업,기간,선행\nA,울타리,1,B\nB,터파기,2,A\nC,방수,2주,\n"
    with pytest.raises(ImportProblem, match="고리를 이룹니다: A, B"):
        convert(table_of(session, admin_user, looped), PLAN)


def fixture_rows(session, name: str):
    """시험 파일 name 을 정답 양식(LAYOUTS)으로 읽고 정답 열 대응(PLANS)으로 바꾼다."""
    table = table_from(read_grid(session, put_fixture(session, f"{name}.xlsx"), None), LAYOUTS[name])
    return table, convert(table, PLANS[name])


def made_dates(rows_name: str) -> dict:
    """make.py 가 파일에 쓴 날짜(id → (시작, 종료))."""
    make = importlib.import_module("tests.fixtures.import.make")
    return make.dates(getattr(make, rows_name))


def test_group_rows_become_wbs(session, admin_user):
    _, rows = fixture_rows(session, "two_row_header")
    assert [r.id for r in rows.rows] == ["1-1", "1-2", "1-3", "2-1", "2-2", "2-3"]
    assert [r.wbs for r in rows.rows] == ["G1"] * 3 + ["G2"] * 3
    assert rows.wbs == ({"code": "G1", "name": "1. 토목", "parent": None}, {"code": "G2", "name": "2. 골조", "parent": None})
    assert ("묶음 제목 줄", 2) in rows.skipped and "묶음 제목으로 본 줄: 3, 7" in rows.notes
    made = made_dates("TWO_ROW")
    assert {r.id: (r.start, r.finish) for r in rows.rows} == made  # 날짜는 월/일/연 글로 읽었다
    assert {r.read_by for r in rows.rows} == {"file"} and rows.method == "표에서 읽음 · 머리줄 1~2행"


def test_group_rows_are_ignored_when_every_row_would_be_a_group(session, admin_user):
    def read(text: str):
        return table_from(read_grid(session, put_data(session, text.encode(), "묶음.csv"), None), Layout(group_rows=True))
    names_only = convert(read("작업\n터파기\n기초\n방수\n"), Plan(name_col="작업"))  # 기간·날짜 열이 없다: 가리지 않는다
    assert [r.name for r in names_only.rows] == ["터파기", "기초", "방수"] and names_only.notes == ()
    every = convert(read("작업,기간\n터파기,\n기초,\n"), Plan(name_col="작업", duration_col="기간"))
    assert [r.name for r in every.rows] == ["터파기", "기초"] and {r.wbs for r in every.rows} == {"0"}
    assert every.notes == ("묶음 제목 줄을 가려낼 수 없어 모든 줄을 작업으로 읽었습니다.",) and every.skipped == ()


def coloured_gantt() -> bytes:
    """날짜 눈금 간트(C~E열, E 는 날짜가 아님) + 묶음 제목 줄. 4행은 날짜를 못 읽는 E 칸만 칠했다."""
    bar = PatternFill("solid", fgColor="4472C4")
    wb = Workbook()
    ws = wb.active
    ws.title = "공정표"
    for values in (["번호", "작업명", datetime(2027, 3, 1), datetime(2027, 3, 8), "?"], [None, "1. 토목"],
                   [1, "터파기"], [2, "되메우기"], [None, "2. 골조"], [3, "기초 타설"]):
        ws.append(values)
    for r, cols in {3: [3, 4], 4: [5], 6: [4]}.items():
        for c in cols:
            ws.cell(r, c).fill = bar
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


def test_coloured_row_with_unread_ticks_stays_a_task(session, admin_user):
    layout = Layout(group_rows=True, timeline=Timeline(first_col="C", last_col="E", date_row=1, unit="week"))
    table = table_from(read_grid(session, put_data(session, coloured_gantt(), "간트.xlsx"), None), layout)
    rows = convert(table, Plan(id_col="번호", name_col="작업명"))
    assert [(r.line, r.name, r.wbs) for r in rows.rows] == [(3, "터파기", "G1"), (4, "되메우기", "G1"), (6, "기초 타설", "G2")]
    assert (rows.rows[1].start, rows.rows[1].finish) == (None, None)  # 색은 있는데 눈금 날짜를 못 읽었다 — 날짜 없는 작업
    assert (rows.rows[0].start, rows.rows[0].finish) == (date(2027, 3, 1), date(2027, 3, 14))
    assert "눈금 날짜를 읽지 못한 작업 1개는 날짜 없이 가져옵니다." in rows.notes
    assert [n["name"] for n in rows.wbs] == ["1. 토목", "2. 골조"]  # 색 없는 제목 줄은 지금처럼 WBS
    assert ("묶음 제목 줄", 2) in rows.skipped and "묶음 제목으로 본 줄: 2, 5" in rows.notes


def test_group_title_lines_are_listed_up_to_twenty(session, admin_user):
    lines = ["작업,기간"] + [f"묶음 {k},\n작업 {k},3" for k in range(1, 23)]
    table = table_from(read_grid(session, put_data(session, "\n".join(lines).encode(), "묶음.csv"), None),
                       Layout(group_rows=True))
    rows = convert(table, Plan(name_col="작업", duration_col="기간"))
    shown = ", ".join(str(n) for n in range(2, 42, 2))
    assert len(rows.rows) == 22 and f"묶음 제목으로 본 줄: {shown} … 외 2줄" in rows.notes


def test_impossible_date_is_blanked(session, admin_user):
    text = "ID,작업,기간,시작\nA,울타리,5,13/25/2027\nB,터파기,3,03/02/2027\n"
    table = table_from(read_grid(session, put_data(session, text.encode(), "날짜.csv"), None), Layout(date_order="mdy"))
    rows = convert(table, Plan(id_col="ID", name_col="작업", duration_col="기간", start_col="시작"))
    assert [r.start for r in rows.rows] == [None, date(2027, 3, 2)]
    assert rows.notes == ("2행 시작일 '13/25/2027' — 읽지 못해 비웠습니다",)


def test_self_predecessor_is_refused_as_a_cycle(session, admin_user):
    with pytest.raises(ImportProblem, match="고리를 이룹니다: A"):
        convert(table_of(session, admin_user, "ID,작업,기간,선행\nA,울타리,1,A\nB,터파기,2,\n"), PLAN)


def test_rows_without_name_and_id_are_counted(session, admin_user):
    rows = convert(table_of(session, admin_user, "ID,작업,기간\nA,울타리,5\n,,3\nB,터파기,2\n"), PLAN)
    assert [r.id for r in rows.rows] == ["A", "B"] and rows.skipped == (("이름·ID 가 없는 줄", 1),)


def test_rows_dated_from_an_anchor_are_marked_read_by_llm(session, admin_user):
    table, rows = fixture_rows(session, "gantt_bars")
    assert [(r.line, r.read_by) for r in rows.rows] == [(4, "llm"), (5, "llm"), (6, "llm"), (7, "llm"), (8, "file"),
                                                        (9, "llm")]
    assert (rows.rows[0].start, rows.rows[0].finish) == (date(2027, 3, 1), date(2027, 3, 21))
    assert (rows.rows[4].start, rows.rows[4].finish) == (None, None)  # 색 없는 줄 — 날짜 없음
    assert (rows.span_unit, rows.duration_unit) == ("week", "day")
    assert rows.method == "표에서 읽음 · 머리줄 2~3행 · 막대 색칠 간트" and rows.notes[:len(table.notes)] == table.notes


def test_p6_file_is_read(session, admin_user):
    _, rows = fixture_rows(session, "p6_export")
    assert len(rows.rows) == 8 and rows.rows[0].od == 5 and rows.notes == ()
    assert rows.rows[3].preds == ({"pred": "A1010", "type": "SS", "lag": 2}, {"pred": "A1020", "type": "FS", "lag": 0})
    assert rows.rows[1].preds == ({"pred": "A1000", "type": "FS", "lag": 0},)
    assert {r.id: (r.start, r.finish) for r in rows.rows} == made_dates("P6")  # 일/월/연 글
    assert [r.wbs for r in rows.rows[:4]] == ["1.1", "1.1", "1.1", "1.2"] and rows.method == "표에서 읽음 · 머리줄 1행"


def test_titled_file_keeps_skipped_rows_and_method(session, admin_user):
    table, rows = fixture_rows(session, "titled")
    assert rows.skipped == (("B열이 빈 줄", 1),) == table.skipped and method_of(table) == "표에서 읽음 · 머리줄 4행"
    assert {r.id: (r.start, r.finish) for r in rows.rows} == made_dates("TITLED")
    assert rows.rows[3].preds == ({"pred": "2", "type": "FS", "lag": 0}, {"pred": "3", "type": "SS", "lag": 1})


def test_cycles_in_the_file_are_refused(session, admin_user):
    looped = "ID,작업,기간,선행\nA,울타리,1,B\nB,터파기,2,A\nC,방수,1,\n"
    with pytest.raises(ImportProblem, match="고리를 이룹니다: A, B"):
        convert(table_of(session, admin_user, looped), PLAN)


def test_without_a_name_column_nothing_is_imported(session, admin_user):
    with pytest.raises(ImportProblem, match="작업 이름 열"):
        convert(table_of(session, admin_user, CSV), Plan(id_col="ID"))


def test_agent_column_names_must_be_in_the_header(session, admin_user):
    table = table_of(session, admin_user, CSV)
    got = plan_from({"id_col": "ID", "name_col": "작업명", "duration_col": "기간", "blanks": "ask", "extra": 1}, table)
    assert (got.id_col, got.name_col, got.duration_col, got.blanks) == ("ID", None, "기간", "ask")  # 없는 열은 null
    with pytest.raises(ImportProblem, match="표를 판단하지 못했습니다"):
        plan_from({"blanks": "maybe"}, table)


ELEC = (  # 협력사 전기설비 공정표(가상). EL-130 만 담당자원 빈 칸, EL-120 은 기간도 빈 칸
    "작업ID,작업명,WBS,기간(일),선행작업,담당자원\n"
    "EL-100,간선 포설,1.1,5,,전기팀 A\n"
    'EL-110,분전반 설치,1.1,3,EL-100,"전기팀 A, 전기팀 B"\n'
    "EL-120,케이블 트레이,1.2,,EL-100,전기팀 B / 장비팀\n"
    "EL-130,조명 기구 설치,1.2,2,EL-110,\n"
)
ELEC_PLAN = Plan(id_col="작업ID", name_col="작업명", wbs_col="WBS", duration_col="기간(일)", pred_col="선행작업",
                 resource_col="담당자원")


def test_resource_column_is_read_and_a_blank_cell_is_none(session, admin_user):
    table = table_of(session, admin_user, ELEC)
    rows = convert(table, ELEC_PLAN)
    assert [(r.id, r.resources) for r in rows.rows] == [
        ("EL-100", ("전기팀 A",)), ("EL-110", ("전기팀 A", "전기팀 B")), ("EL-120", ("전기팀 B", "장비팀")),
        ("EL-130", None),  # 열은 있는데 빈 칸 = 「미지정」 가정으로 남길 칸
    ]
    assert rows.blanks == 1  # 담당자원 빈 칸은 추정(LLM)할 칸이 아니다 — 빈 칸 행은 기간이 빈 EL-120 뿐
    without = convert(table, ELEC_PLAN.model_copy(update={"resource_col": None}))
    assert {r.resources for r in without.rows} == {()}  # 자원 열이 없는 표


def test_card_counts_blank_resource_cells(session, admin_user):
    got = card(table_of(session, admin_user, ELEC), ELEC_PLAN)
    assert got["missing"] == ["기간 빈 칸 1개", "담당자원 빈 칸 1개"]
    assert got["columns"]["resource_col"] == "담당자원" and "담당자원" in got["columns_found"]
    assert got["blank_rows"] == 1


def test_file_resources_go_on_the_schedule_without_moving_dates(session, admin_user):
    rows = convert(table_of(session, admin_user, ELEC), ELEC_PLAN)
    bare = Schedule(start=date(2027, 3, 1), calendar=CalendarSpec(5), wbs=(),
                    activities=tuple(Activity(r.id, r.name, "task", r.wbs, r.od or 4) for r in rows.rows),
                    relations=(Relation("EL-100", "EL-110"), Relation("EL-100", "EL-120"), Relation("EL-110", "EL-130")))
    s = rows.constrain(bare)
    names = {r.id: r.name for r in s.resources}
    assert [r.name for r in s.resources] == ["전기팀 A", "전기팀 B", "장비팀"]  # 파일에 나온 차례, 중복 없이
    assert {a.id: tuple(names[i] for i in a.resources) for a in s.activities} == {
        "EL-100": ("전기팀 A",), "EL-110": ("전기팀 A", "전기팀 B"), "EL-120": ("전기팀 B", "장비팀"), "EL-130": ()}
    # 용량은 파일에 없다 — 그 자원을 쓰는 행 수로 두어 겹쳐도 넘치지 않는다: 자원 맞춤이 날짜를 옮기지 않는다
    assert {r.name: r.capacity for r in s.resources} == {"전기팀 A": 2, "전기팀 B": 2, "장비팀": 1}
    dates = {i: (row.es, row.ef) for i, row in run(s).rows.items()}
    assert dates == {i: (row.es, row.ef) for i, row in run(bare).rows.items()}


def test_blank_resource_cells_are_recorded_as_estimates(session, admin_user):
    rows = convert(table_of(session, admin_user, ELEC), ELEC_PLAN)
    bare = Schedule(start=date(2027, 3, 1), calendar=CalendarSpec(5), wbs=(),
                    activities=tuple(Activity(r.id, r.name, "task", r.wbs, r.od or 4) for r in rows.rows),
                    relations=(Relation("EL-100", "EL-110"), Relation("EL-100", "EL-120"), Relation("EL-110", "EL-130")))
    assert rows.estimates(rows.constrain(bare)) == [
        {"label": "EL-120 케이블 트레이", "value": "기간 4일", "source": "추정"},
        {"label": "EL-130 조명 기구 설치", "value": "담당자원 미지정(파일 빈칸)", "source": "추정"},
    ]


def test_full_width_digits_are_refused():
    """M4: 화면 문법과 같이 ASCII 숫자만 — 전각 숫자(「SS+１５」「５」)는 읽지 않는다."""
    with pytest.raises(ValueError, match="선행 형식이 맞지 않습니다"):
        predecessors("A1 SS+１５", {"A1"})
    with pytest.raises(ValueError):
        duration("５")
    with pytest.raises(ValueError):
        day("２０２７-03-02")


def real_rows(session, layout: Layout = REAL_LAYOUT):
    """실측 양식(real_form.xlsx)을 실측에서 LLM 이 낸 양식·열 대응으로 읽는다."""
    return convert(table_from(read_grid(session, put_fixture(session, "real_form.xlsx"), None), layout), REAL_PLAN)


def test_skipped_title_lines_become_wbs_even_when_the_layout_missed_them(session):
    rows = real_rows(session)
    assert len(rows.rows) == 25 and [n["name"] for n in rows.wbs] == truth("real_form")["groups"]
    assert [r.wbs for r in rows.rows[:7]] == ["G1"] * 6 + ["G2"]
    assert dict(rows.skipped) == {"B열이 빈 줄": 1, GROUP_SKIP: 5}
    texts = dict(rows.skip_texts)
    assert texts[GROUP_SKIP] == ("1. 가설 및 토공사", "2. 기초 및 골조공사", "3. 마감공사")
    assert texts["B열이 빈 줄"][0].startswith("※ 기간은 달력일")


def test_trailing_single_cell_line_stays_skipped(session):
    """Review Focus 4 — titled.xlsx 13행 「※ 우천 시 순연」 뒤에는 작업이 없다: 묶음 제목이 아니다."""
    rows = convert(table_from(read_grid(session, put_fixture(session, "titled.xlsx"), None), LAYOUTS["titled"]),
                   PLANS["titled"])
    assert rows.skipped == (("B열이 빈 줄", 1),) and dict(rows.skip_texts) == {"B열이 빈 줄": ("※ 우천 시 순연",)}
    assert len(rows.wbs) == 1


def skip_b(session, admin_user, text: str):
    return table_from(read_grid(session, put(session, admin_user, text.encode(), "공정.csv", "table"), None),
                      Layout(skip_if_blank_col="B"))


def test_skipped_lines_are_not_promoted_when_the_table_has_a_wbs_column(session, admin_user):
    """Review Focus 4 — WBS 열이 있으면 작업 사이의 한 칸짜리 줄도 건너뛴 그대로."""
    table = skip_b(session, admin_user, "ID,작업,WBS,기간\nA,울타리,1.1,5\n가설 공사,,,\nB,터파기,1.2,3\n")
    rows = convert(table, Plan(id_col="ID", name_col="작업", wbs_col="WBS", duration_col="기간"))
    assert [r.wbs for r in rows.rows] == ["1.1", "1.2"] and rows.skipped == (("B열이 빈 줄", 1),)
    assert dict(rows.skip_texts) == {"B열이 빈 줄": ("가설 공사",)}


def test_skipped_line_with_two_text_cells_is_not_a_title(session, admin_user):
    table = skip_b(session, admin_user, "ID,작업,기간\nA,울타리,5\n소계,,12\nB,터파기,3\n")
    rows = convert(table, Plan(id_col="ID", name_col="작업", duration_col="기간"))
    assert {r.wbs for r in rows.rows} == {"0"} and rows.skipped == (("B열이 빈 줄", 1),)
    assert dict(rows.skip_texts) == {"B열이 빈 줄": ("소계",)}


def test_skipped_line_whose_only_cell_is_a_date_column_is_not_a_title(session, admin_user):
    table = skip_b(session, admin_user, "ID,작업,시작\nA,울타리,2027-03-02\n,,2027-03-05\nB,터파기,2027-03-06\n")
    rows = convert(table, Plan(id_col="ID", name_col="작업", start_col="시작"))
    assert {r.wbs for r in rows.rows} == {"0"} and rows.skipped == (("B열이 빈 줄", 1),)
    assert dict(rows.skip_texts) == {"B열이 빈 줄": ("2027-03-05",)}


def test_title_in_the_number_column_is_a_group_when_group_rows_is_true(session):
    """(나) — 양식이 묶음 줄을 보았으면 이름 칸이 빈 줄이라도 번호 열에 적힌 한 칸이 제목이다. 뒤에 작업이 없는 끝의
    주석 줄(39행 「※ 기간은 달력일…」)은 제목이 아니라 건너뛴 줄."""
    rows = real_rows(session, REAL_LAYOUT.model_copy(update={"skip_if_blank_col": None, "group_rows": True}))
    assert len(rows.rows) == 25 and [n["name"] for n in rows.wbs] == truth("real_form")["groups"]
    assert dict(rows.skipped) == {NO_NAME_SKIP: 1, GROUP_SKIP: 5}
    texts = dict(rows.skip_texts)
    assert texts[GROUP_SKIP] == ("1. 가설 및 토공사", "2. 기초 및 골조공사", "3. 마감공사")
    assert len(texts[NO_NAME_SKIP]) == 1 and texts[NO_NAME_SKIP][0].startswith("※ 기간은 달력일")
    assert "묶음 제목으로 본 줄: 7, 14, 22, 30, 34" in rows.notes


def test_skip_reason_disappears_when_every_skipped_line_is_a_title(session, admin_user):
    table = skip_b(session, admin_user, "ID,작업,기간\n가설,,\nA,울타리,5\n골조,,\nB,터파기,3\n")
    rows = convert(table, Plan(id_col="ID", name_col="작업", duration_col="기간"))
    assert [r.wbs for r in rows.rows] == ["G1", "G2"] and rows.skipped == ((GROUP_SKIP, 2),)
    assert rows.skip_texts == ((GROUP_SKIP, ("가설", "골조")),)


def test_name_titles_and_skipped_titles_are_numbered_in_line_order(session, admin_user):
    """(가)와 (다)가 한 표에: 2·6행은 건너뛴 줄에서, 4행은 이름 칸의 제목 — 줄 차례로 G1·G2·G3."""
    text = "ID,작업,기간\n토목,,\nA,울타리,5\n,골조,\nB,터파기,3\n마감,,\nC,도장,2\n"
    table = table_from(read_grid(session, put(session, admin_user, text.encode(), "공정.csv", "table"), None),
                       Layout(skip_if_blank_col="B", group_rows=True))
    rows = convert(table, Plan(id_col="ID", name_col="작업", duration_col="기간"))
    assert [(r.id, r.wbs) for r in rows.rows] == [("A", "G1"), ("B", "G2"), ("C", "G3")]
    assert [n["name"] for n in rows.wbs] == ["토목", "골조", "마감"] and rows.skipped == ((GROUP_SKIP, 3),)
    assert "묶음 제목으로 본 줄: 2, 4, 6" in rows.notes


def test_two_row_header_groups_are_unchanged(session, admin_user):
    """(가) — 이름 칸에 적힌 묶음 제목은 지금 그대로."""
    _, rows = fixture_rows(session, "two_row_header")
    assert [r.wbs for r in rows.rows] == ["G1"] * 3 + ["G2"] * 3 and rows.skipped == ((GROUP_SKIP, 2),)
    assert dict(rows.skip_texts) == {GROUP_SKIP: ("1. 토목", "2. 골조")}


# ── 받은 꾸러미 막기(업로드 보강): 가져오기의 표 읽기도 같은 검사를 지난다 — 까닭 있는 ImportProblem(500 아님) ─────────


@pytest.mark.parametrize("crafted, reason", [
    (lambda book: crafted_zips.rebuilt(book, {"xl/worksheets/sheet1.xml": zipfile.ZIP_BZIP2}), extract.BROKEN),
    (lambda book: crafted_zips.rebuilt(book, {"xl/styles.xml": zipfile.ZIP_LZMA}), extract.BROKEN),
    (lambda book: crafted_zips.rebuilt(book, change={"xl/workbook.xml": crafted_zips.with_dtd(
        crafted_zips.part(book, "xl/workbook.xml"))}), extract.BROKEN),
    (lambda book: crafted_zips.rebuilt(book, extra={f"x{i}.txt": b"x" for i in range(3)}), extract.TOO_BIG_INSIDE),
])
def test_crafted_workbooks_are_refused_with_the_usual_reason(session, admin_user, monkeypatch, crafted, reason):
    book = two_sheets()
    with zipfile.ZipFile(io.BytesIO(book)) as z:
        monkeypatch.setattr(extract, "MAX_MEMBERS", len(z.infolist()) + 2)  # 항목 셋을 더한 꾸러미만 넘는다
    fid = put(session, admin_user, crafted(book), "공정표.xlsx", "sheet")
    with crafted_zips.within(), pytest.raises(ImportProblem) as e:
        read_grid(session, fid, None)
    assert str(e.value) == reason
