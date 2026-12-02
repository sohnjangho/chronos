"""격자 읽기(app.files.schedule_import.read_grid): 파일 행 번호·병합 칸·칸 색. LLM 은 부르지 않는다. 자료는 모두 가상."""

import io
import os
import re
import signal
import subprocess
import sys
import threading
import time
import zipfile

import pytest
from openpyxl import Workbook
from openpyxl.formatting.rule import CellIsRule
from openpyxl.styles import PatternFill

from app.files import schedule_import
from app.files.schedule_import import (
    BIG_NO_STYLE,
    CF_NOTE,
    ImportProblem,
    col_letter,
    col_number,
    read_grid,
)
from tests.import_files import FIXTURES, put_data, put_fixture


def test_lines_keep_file_row_numbers(session, admin_user):
    g = read_grid(session, put_fixture(session, "titled.xlsx"), None)
    assert [n for n, _ in g.lines][:4] == [1, 2, 4, 5] and g.lines[2][1][:2] == ["번호", "작업명"]
    assert (g.sheet, g.sheets, g.name) == ("공정표", ["공정표"], "titled.xlsx")
    assert g.lines[-1] == (13, ["※ 우천 시 순연"])
    assert g.merges == ((1, 1, 1, 6),) and g.notes == ()


def test_merges(session, admin_user):
    g = read_grid(session, put_fixture(session, "two_row_header.xlsx"), None)
    assert (1, 1, 2, 1) in g.merges and (1, 3, 1, 4) in g.merges and (1, 2, 2, 2) in g.merges
    assert list(g.merges) == sorted(g.merges)
    assert g.fills == {}


def test_fills_are_coloured_columns_only(session, admin_user):
    g = read_grid(session, put_fixture(session, "gantt_bars.xlsx"), None)
    assert g.fills[4] == (3, 4, 5)
    assert 8 not in g.fills
    assert g.fills[9] == (12, 13, 14) and 11 not in g.fills[9]  # K9 는 흰색 채움
    assert set(g.fills) == {4, 5, 6, 7, 9}
    assert (2, 3, 2, 6) in g.merges and (1, 1, 1, 14) in g.merges


def test_csv_has_no_merges_or_fills(session, admin_user):
    g = read_grid(session, put_data(session, "ID,작업\n\nA1,터파기\n".encode(), "plan.csv"), None)
    assert (g.merges, g.fills, g.notes, g.sheet, g.sheets) == ((), {}, (), None, [])
    assert g.lines == [(1, ["ID", "작업"]), (3, ["A1", "터파기"])]


def test_big_workbook_reads_values_without_styles(session, admin_user, monkeypatch):
    fid = put_fixture(session, "gantt_bars.xlsx")
    usual = read_grid(session, fid, None)
    monkeypatch.setattr(schedule_import, "FULL_LOAD_LIMIT", 0)
    g = read_grid(session, fid, None)
    assert g.merges == () and g.fills == {} and BIG_NO_STYLE in g.notes and g.lines == usual.lines


def test_conditional_format_is_noted(session, admin_user):
    wb = Workbook()
    ws = wb.active
    ws.append(["ID", "작업", "기간"])
    ws.append(["A1", "터파기", 5])
    ws.conditional_formatting.add("C2:C9", CellIsRule(operator="greaterThan", formula=["3"],
                                                      fill=PatternFill("solid", fgColor="FF0000")))
    buf = io.BytesIO()
    wb.save(buf)
    g = read_grid(session, put_data(session, buf.getvalue(), "cf.xlsx"), None)
    assert CF_NOTE in g.notes and g.fills == {}


def edited(source: str | bytes, old: bytes, new: bytes) -> bytes:
    """시험 파일 이름(또는 xlsx 바이트) source 의 시트 XML 에서 old 를 new 로 바꾼 xlsx 바이트."""
    src = zipfile.ZipFile(FIXTURES / source if isinstance(source, str) else io.BytesIO(source))
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as out:
        for info in src.infolist():
            data = src.read(info)
            if info.filename == "xl/worksheets/sheet1.xml":
                assert old in data
                data = data.replace(old, new)
            out.writestr(info, data)
    return buf.getvalue()


def test_merge_bomb_reads_values_only(session, admin_user, tmp_path):
    """병합 범위가 시트 전체(A1:XFD1048576)인 작은 파일 — 통째로 열면 칸마다 MergedCell 을 만들어 멈춘다."""
    data = edited("two_row_header.xlsx", b'<mergeCell ref="C1:D1" />', b'<mergeCell ref="A1:XFD1048576" />')
    (path := tmp_path / "bomb.xlsx").write_bytes(data)
    begin = time.monotonic()
    assert schedule_import._full_load(path) is False
    g = read_grid(session, put_data(session, data, "bomb.xlsx"), None)
    assert time.monotonic() - begin < 1
    assert g.merges == () and g.fills == {} and BIG_NO_STYLE in g.notes
    assert g.lines[0] == (1, ["ID", "작업명", "계획"]) and len(g.lines) == 10


def test_unreadable_merge_ref_reads_values_only(tmp_path):
    data = edited("two_row_header.xlsx", b'<mergeCell ref="C1:D1" />', b'<mergeCell ref="C1:??" />')
    (path := tmp_path / "odd.xlsx").write_bytes(data)
    assert schedule_import._full_load(path) is False


def test_plain_merges_still_load_fully(tmp_path):
    (path := tmp_path / "gantt.xlsx").write_bytes((FIXTURES / "gantt_bars.xlsx").read_bytes())
    assert schedule_import._full_load(path) is True


def test_huge_dimension_reads_values_only(session, admin_user, tmp_path):
    data = edited("two_row_header.xlsx", b'<dimension ref="A1:D10" />', b'<dimension ref="A1:XFD1048576" />')
    (path := tmp_path / "wide.xlsx").write_bytes(data)
    assert schedule_import._full_load(path) is False
    g = read_grid(session, put_data(session, data, "wide.xlsx"), None)
    assert g.merges == () and BIG_NO_STYLE in g.notes and len(g.lines) == 10


FAR_ROW = b'<row r="1048576"><c r="XFD1048576" t="inlineStr"><is><t>x</t></is></c></row></sheetData>'


def test_far_cell_behind_small_dimension_reads_values_only(session, admin_user, tmp_path):
    """dimension 은 「A1」인데 먼 칸 XFD1048576 이 하나 — 적힌 dimension 을 믿지 않고 실제 칸 좌표를 본다."""
    data = edited(edited("two_row_header.xlsx", b'<dimension ref="A1:D10" />', b'<dimension ref="A1" />'),
                  b"</row></sheetData>", b"</row>" + FAR_ROW)
    (path := tmp_path / "far.xlsx").write_bytes(data)
    begin = time.monotonic()
    assert schedule_import._full_load(path) is False
    g = read_grid(session, put_data(session, data, "far.xlsx"), None)
    assert time.monotonic() - begin < 1
    assert g.merges == () and g.fills == {} and BIG_NO_STYLE in g.notes


def test_far_row_without_cell_refs_reads_values_only(tmp_path):
    """칸에 r 이 없어도 행 번호(<row r>)로 범위를 본다."""
    data = edited("two_row_header.xlsx", b"</row></sheetData>",
                  b'</row><row r="1048576"><c t="inlineStr"><is><t>x</t></is></c><c/><c/><c/></row></sheetData>')
    (path := tmp_path / "far_row.xlsx").write_bytes(data)
    assert schedule_import._full_load(path) is False


def test_guard_does_not_stall_on_unclosed_tags(tmp_path):
    """닫는 > 없는 「<c 」 30만 번(zip 은 몇 KB) — 가드 정규식이 태그 밖으로 넘어가면 제곱 시간이 된다."""
    data = edited("two_row_header.xlsx", b"</sheetData>", b"<c " * 300_000 + b"</sheetData>")
    (path := tmp_path / "unclosed.xlsx").write_bytes(data)
    begin = time.monotonic()
    schedule_import._full_load(path)
    assert time.monotonic() - begin < 1


@pytest.fixture
def children(monkeypatch) -> list[subprocess.Popen]:
    """read_grid 가 띄운 자식 프로세스들."""
    made: list[subprocess.Popen] = []

    class Spy(subprocess.Popen):
        def __init__(self, *args, **kwargs):
            super().__init__(*args, **kwargs)
            made.append(self)

    monkeypatch.setattr(schedule_import.subprocess, "Popen", Spy)
    return made


def gone(p: subprocess.Popen) -> bool:
    """자식이 끝났고 거둬졌다(남은 프로세스 없음)."""
    try:
        os.kill(p.pid, 0)
    except ProcessLookupError:
        return p.returncode is not None
    return False


HYPERLINK_BOMB = b'</mergeCells><hyperlinks><hyperlink ref="A1:XFD1048576" display="x" /></hyperlinks>'
SLEEPER = "import time; time.sleep(30)"  # 끝나지 않는 자식(시간 한도 시험)


def test_hyperlink_bomb_is_caught_by_the_guard_without_a_child(session, admin_user, tmp_path, children):
    """hyperlink 가 시트 전체인 작은 파일 — 통째로 열면 범위를 칸마다 펼쳐 메모리가 찬다. 앞 가드가 병합처럼 면적을 세어
    자식을 띄우지 않고 값만 읽는다."""
    data = edited("two_row_header.xlsx", b"</mergeCells>", HYPERLINK_BOMB)
    (path := tmp_path / "link.xlsx").write_bytes(data)
    begin = time.monotonic()
    assert schedule_import._full_load(path) is False
    g = read_grid(session, put_data(session, data, "link.xlsx"), None)
    assert time.monotonic() - begin < 1
    assert g.merges == () and g.fills == {} and BIG_NO_STYLE in g.notes and len(g.lines) == 10
    assert children == []


def test_small_hyperlinks_still_load_fully(tmp_path):
    data = edited("two_row_header.xlsx", b"</mergeCells>",
                  b'</mergeCells><hyperlinks><hyperlink ref="A1" display="x" /><hyperlink ref="B2:C3" display="y" />'
                  b"</hyperlinks>")
    (path := tmp_path / "links.xlsx").write_bytes(data)
    assert schedule_import._full_load(path) is True


def test_slow_child_times_out_to_values_only(session, admin_user, monkeypatch, children):
    """가드가 보지 않는 꼴로 오래 걸리는 통째 열기 — 자식 프로세스를 시간 한도에서 죽이고 값만 읽는다."""
    monkeypatch.setattr(schedule_import, "STYLE_READ_SECONDS", 1.5)
    monkeypatch.setattr(schedule_import, "_child_args", lambda path, sheet: [sys.executable, "-c", SLEEPER])
    begin = time.monotonic()
    g = read_grid(session, put_fixture(session, "two_row_header.xlsx"), None)
    assert time.monotonic() - begin < 4
    assert g.merges == () and g.fills == {} and BIG_NO_STYLE in g.notes and len(g.lines) == 10
    assert len(children) == 1 and gone(children[0])


def test_style_reads_run_one_at_a_time_and_the_waiter_gives_up_within_the_limit(tmp_path, monkeypatch):
    """색 읽기는 한 번에 하나만: 첫 읽기가 도는 동안 온 둘째는 기다리고(자식이 겹쳐 돌지 않는다), 기다린 시간까지 한도 안에
    값만 읽는 길로 끝난다."""
    monkeypatch.setattr(schedule_import, "STYLE_READ_SECONDS", 1.5)
    monkeypatch.setattr(schedule_import, "_child_args", lambda path, sheet: [sys.executable, "-c", SLEEPER])
    children: list[subprocess.Popen] = []
    overlapped: list[bool] = []

    class Spy(subprocess.Popen):
        def __init__(self, *args, **kwargs):
            overlapped.append(any(p.poll() is None for p in children))  # 띄우는 순간 앞의 자식이 아직 도는가
            super().__init__(*args, **kwargs)
            children.append(self)

    monkeypatch.setattr(schedule_import.subprocess, "Popen", Spy)
    (path := tmp_path / "gantt.xlsx").write_bytes((FIXTURES / "gantt_bars.xlsx").read_bytes())
    took: list[float] = []

    def one() -> None:
        begin = time.monotonic()
        assert schedule_import._read_styles(path, "공정표") is None
        took.append(time.monotonic() - begin)

    first = threading.Thread(target=one)
    first.start()
    while not children and first.is_alive():  # 첫 읽기가 자식을 띄울 때까지
        time.sleep(0.01)
    one()  # 둘째: 첫 읽기가 끝나기를 기다린다
    first.join()
    assert children and all(gone(p) for p in children) and not any(overlapped)  # 겹쳐 돌지 않았다
    assert len(took) == 2 and max(took) < 1.5 + 1  # 둘 다 한도 안에(여유 1초)


def test_child_ends_itself_when_the_parent_never_kills_it():
    """자식은 스스로 끝나는 시간 한도를 건다(부모가 죽어 아무도 죽여 주지 않을 때)."""
    if not hasattr(signal, "alarm"):
        pytest.skip("signal.alarm 이 없는 플랫폼")
    script = ("import time\nfrom app.files import sheet_styles as s\ns.SELF_LIMIT_SECONDS = 1\n"
              "s.read = lambda path, sheet: time.sleep(30)\ns.main(['x', 'p', 's'])")
    begin = time.monotonic()
    done = subprocess.run([sys.executable, "-c", script], cwd=schedule_import._BACKEND, capture_output=True, timeout=20,
                          check=False)
    assert done.returncode == -signal.SIGALRM and time.monotonic() - begin < 10


def test_child_bounds_one_unzip_step_of_whole_member_reads():
    """자식(통째 열기 — openpyxl 이 drawing · chart 까지 z.read 로 읽는다)도 한 번의 풀기를 4MiB 로 묶는다(새 인터프리터에서 확인)."""
    script = ("import zipfile\nfrom app.files import sheet_styles as s\n"
              "s.read = lambda path, sheet: (print(zipfile.ZipExtFile.MAX_N), {})[1]\ns.main(['x', 'p', 's'])")
    done = subprocess.run([sys.executable, "-c", script], cwd=schedule_import._BACKEND, capture_output=True, timeout=20,
                          check=False)
    assert done.returncode == 0 and done.stdout.decode().split("\n")[0] == str(4 << 20)


def sheet_xml(rows: bytes, dimension: bytes) -> bytes:
    """「ID·작업명 / A1·가설」 두 줄짜리 xlsx 의 시트 XML 에 dimension 을 바꿔 적고 rows 를 덧붙인 xlsx 바이트."""
    wb = Workbook()
    ws = wb.active
    ws.append(["ID", "작업명"])
    ws.append(["A1", "가설"])
    buf = io.BytesIO()
    wb.save(buf)
    src, out = zipfile.ZipFile(io.BytesIO(buf.getvalue())), io.BytesIO()
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as z:
        for info in src.infolist():
            data = src.read(info)
            if info.filename == "xl/worksheets/sheet1.xml":
                data, n = re.subn(rb'<dimension ref="[^"]*"', b'<dimension ref="' + dimension + b'"', data)
                assert n == 1 and b"</sheetData>" in data
                data = data.replace(b"</sheetData>", rows + b"</sheetData>")
            z.writestr(info, data)
    return out.getvalue()


def far_row(n: int, col: str = "XFD") -> bytes:
    return f'<row r="{n}"><c r="{col}{n}" t="inlineStr"><is><t>x</t></is></c></row>'.encode()


@pytest.mark.parametrize("far", [30_000, 1_048_576])
def test_written_dimension_is_not_trusted_for_values(tmp_path, far):
    """dimension 을 시트 전체(A1:XFD1048576)로 적고 먼 행에 칸 하나 — 적힌 대로 믿으면 빈 행마다 16,384칸을 돈다."""
    (path := tmp_path / "far.xlsx").write_bytes(sheet_xml(far_row(far), b"A1:XFD1048576"))
    begin = time.monotonic()
    _, _, lines, _ = schedule_import._xlsx(path, None)
    assert time.monotonic() - begin < 1
    assert [n for n, _ in lines] == [1, 2, far] and lines[:2] == [(1, ["ID", "작업명"]), (2, ["A1", "가설"])]
    assert len(lines[2][1]) == 16384 and lines[2][1][-1] == "x"


def test_rows_behind_a_too_small_dimension_are_read(tmp_path):
    """dimension 이 실제보다 작게(A1:B1) 적혀 있어도 뒤 행이 빠지지 않는다."""
    (path := tmp_path / "small.xlsx").write_bytes(sheet_xml(far_row(3, "C"), b"A1:B1"))
    _, _, lines, _ = schedule_import._xlsx(path, None)
    assert lines == [(1, ["ID", "작업명"]), (2, ["A1", "가설"]), (3, ["", "", "x"])]


def test_too_many_cells_are_refused_instead_of_read(tmp_path, monkeypatch):
    """줄마다 먼 열에 칸이 있는 표 — 칸 수 한도(CELL_LIMIT)에서 멈추고 까닭을 알린다(수천만 칸을 돌지 않는다)."""
    rows = b"".join(far_row(n) for n in range(3, 400))
    (path := tmp_path / "wide.xlsx").write_bytes(sheet_xml(rows, b"A1:B2"))
    begin = time.monotonic()
    with pytest.raises(ImportProblem) as e:
        schedule_import._xlsx(path, None)
    assert e.value.message == schedule_import.TOO_WIDE and time.monotonic() - begin < 3


def test_normal_files_read_styles_in_a_child(session, admin_user, children):
    g = read_grid(session, put_fixture(session, "gantt_bars.xlsx"), None)
    assert g.fills[4] == (3, 4, 5) and (2, 3, 2, 6) in g.merges and g.notes == ()
    assert len(children) == 1 and gone(children[0]) and children[0].returncode == 0


@pytest.mark.parametrize("name", ["gantt_bars.xlsx", "two_row_header.xlsx"])
def test_child_gets_a_minimal_environment(session, admin_user, monkeypatch, name):
    """자식 프로세스에는 앱의 비밀 열쇠·접속 설정을 넘기지 않는다(파이썬이 도는 데 필요한 것만)."""
    monkeypatch.setenv("CHRONOS_SECRET_KEY", "x" * 40)
    monkeypatch.setenv("CHRONOS_DATABASE_URL", "sqlite:///elsewhere.db")
    seen: list[dict] = []
    real = subprocess.Popen

    def spy(*args, **kwargs):
        seen.append(kwargs.get("env"))
        return real(*args, **kwargs)

    monkeypatch.setattr(schedule_import.subprocess, "Popen", spy)
    g = read_grid(session, put_fixture(session, name), None)
    assert len(seen) == 1 and seen[0] is not None
    assert set(seen[0]) <= {"PATH", "SYSTEMROOT", "LANG", "LC_ALL", "LC_CTYPE"} and not any("CHRONOS" in k for k in seen[0])
    assert g.notes == () and g.merges  # 자식이 그대로 읽었다
    assert name != "gantt_bars.xlsx" or g.fills[4] == (3, 4, 5)


def test_child_that_cannot_start_reads_values_only(session, admin_user, monkeypatch):
    monkeypatch.setattr(schedule_import, "_child_args", lambda path, sheet: ["/nonexistent/python3", "-c", "pass"])
    g = read_grid(session, put_fixture(session, "two_row_header.xlsx"), None)
    assert g.merges == () and g.fills == {} and BIG_NO_STYLE in g.notes and len(g.lines) == 10


@pytest.mark.parametrize("script", [
    "print('{bad')",
    "print('{\"merges\": [[1, 2]], \"fills\": {}, \"cf\": false}')",
    "import sys; print('{\"merges\": [], \"fills\": {}, \"cf\": false}'); sys.exit(3)",
])
def test_broken_child_reply_reads_values_only(session, admin_user, monkeypatch, script):
    monkeypatch.setattr(schedule_import, "_child_args", lambda path, sheet: [sys.executable, "-c", script])
    g = read_grid(session, put_fixture(session, "two_row_header.xlsx"), None)
    assert g.merges == () and g.fills == {} and BIG_NO_STYLE in g.notes and len(g.lines) == 10


def test_col_letters():
    assert (col_letter(28), col_number("AB"), col_number("a1")) == ("AB", 28, None)
    assert (col_letter(1), col_letter(26), col_letter(27), col_number("A"), col_number("z")) == ("A", "Z", "AA", 1, 26)
