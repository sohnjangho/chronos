"""원본 양식 — CSV 원본에서 그 칸만 바꿔 쓰기(csv_patch): 같은 구분 글자·인코딩·BOM·줄바꿈, 다른 바이트는 그대로."""

import codecs
import csv
import hashlib
import io

import pytest

from app.files.csv_patch import patch_csv
from app.files.xlsx_patch import Write
from tests.export_kit import EXPORT

SRC = (EXPORT / "form.csv").read_bytes()  # CP949 · CRLF · 쉼표 · 9행 이름 칸은 따옴표("기초 거푸집, 타설")


def _rows(data: bytes, encoding: str = "cp949", delimiter: str = ",") -> list[list[str]]:
    return list(csv.reader(io.StringIO(data.decode(encoding)), delimiter=delimiter))


def test_only_those_fields_change():
    out = patch_csv(SRC, [Write(5, 4, "2027-03-09", "text"), Write(9, 6, "7일", "text"), Write(9, 5, "2027-04-01", "text")])
    a, b = SRC.split(b"\r\n"), out.split(b"\r\n")
    assert len(a) == len(b) and b[-1] == b""
    assert [n for n, (x, y) in enumerate(zip(a, b, strict=True), start=1) if x != y] == [5, 9]
    assert b[8].decode("cp949") == a[8].decode("cp949").replace("2027-03-23,4일", "2027-04-01,7일")
    assert '"기초 거푸집, 타설"' in b[8].decode("cp949")
    ra, rb = _rows(SRC), _rows(out)
    assert rb[4][3] == "2027-03-09" and ra[4][:3] + ra[4][4:] == rb[4][:3] + rb[4][4:]


def test_quoting_and_formula_guard():
    out = patch_csv(SRC, [Write(4, 8, "가, 나", "text"), Write(5, 8, "=1+1", "text"), Write(6, 8, "-3", "text"),
                          Write(7, 8, 'a"b', "text"), Write(8, 8, "@x", "text"), Write(9, 3, "새 이름", "text"),
                          Write(10, 8, "줄\n바꿈", "text"), Write(11, 6, 12, "number")])
    lines = out.decode("cp949").split("\r\n")
    assert lines[3].endswith(',"가, 나"') and lines[4].endswith(",'=1+1") and lines[5].endswith(",-3")
    assert lines[6].endswith(',"a""b"') and lines[7].endswith(",'@x")
    assert ',"새 이름",' in lines[8]  # 원래 따옴표 칸이면 따옴표로
    rows = _rows(out)
    assert [r[7] for r in rows[3:10]] == ["가, 나", "'=1+1", "-3", 'a"b', "'@x", "", "줄\n바꿈"]
    assert rows[10][5] == "12" and len(rows) == 11


def test_appended_lines_use_the_files_newline_and_delimiter():
    out = patch_csv(SRC, [Write(12, 1, "9", "text"), Write(12, 3, "새 작업", "text"), Write(12, 4, "2027-04-01", "text"),
                          Write(13, 3, "또, 새 작업", "text"), Write(13, 6, 3, "number")])
    assert out.startswith(SRC)
    assert out[len(SRC):].decode("cp949") == '9,,새 작업,2027-04-01\r\n,,"또, 새 작업",,,3\r\n'


def test_a_missing_column_is_made_at_the_end_of_its_line():
    src = "a,b\r\nc\r\n".encode("cp949")
    assert patch_csv(src, [Write(2, 4, "d", "text")]) == b"a,b\r\nc,,,d\r\n"
    assert patch_csv(b"a,b", [Write(3, 2, "x", "text")]) == b"a,b\r\n\r\n,x\r\n"  # 줄바꿈이 없는 파일은 CRLF


def test_utf8_bom_and_tsv():
    src = codecs.BOM_UTF8 + "번호\t이름\t시작\n1\t터파기\t2027-03-02\n2\t\"버림\t콘크리트\"\t2027-03-11\n".encode()
    out = patch_csv(src, [Write(3, 3, "2027-03-12", "text"), Write(4, 2, "새", "text")])
    assert out == codecs.BOM_UTF8 + "번호\t이름\t시작\n1\t터파기\t2027-03-02\n2\t\"버림\t콘크리트\"\t2027-03-12\n\t새\n".encode()
    plain = b"a,b\n1,2\n"
    assert patch_csv(plain, [Write(2, 2, "가", "text")]) == "a,b\n1,가\n".encode()  # BOM 없는 UTF-8 은 그대로 BOM 없이


def test_record_numbers_match_the_csv_reader():
    """따옴표 안 줄바꿈은 한 기록 — 줄 번호는 csv.reader 가 세는 번호(빈 줄도 한 기록)."""
    src = b'a,"x\r\ny",b\r\n\r\nc,d\r\n'
    assert [r for r in csv.reader(io.StringIO(src.decode()))][2] == ["c", "d"]
    assert patch_csv(src, [Write(3, 2, "D", "text"), Write(2, 1, "e", "text")]) == b'a,"x\r\ny",b\r\ne\r\nc,D\r\n'


@pytest.mark.parametrize("text", ['a,"b""c",d\r\n', '"x"y,z\n', "\n\na\n", ",\r\n,,\r\n", 'a,"여러\n줄",b\nc', 'p,"q,r"'])
def test_every_field_is_found_where_the_csv_reader_finds_it(text):
    """칸마다 하나씩 바꿔 다시 읽으면 csv.reader 로 읽은 원본에서 그 칸만 다르다."""
    grid = list(csv.reader(io.StringIO(text)))
    for r, row in enumerate(grid, start=1):
        for c in range(1, len(row) + 1):
            got = list(csv.reader(io.StringIO(patch_csv(text.encode(), [Write(r, c, "Z", "text")]).decode())))
            want = [list(x) for x in grid]
            want[r - 1][c - 1] = "Z"
            assert got == want, (text, r, c)


def test_a_text_the_encoding_cannot_hold_is_refused():
    from app.files.xlsx_patch import PatchProblem
    with pytest.raises(PatchProblem):
        patch_csv(SRC, [Write(4, 3, "\U0001F600", "text")])  # CP949 에 없는 글자


def test_input_bytes_are_not_touched():
    before = hashlib.sha256(SRC).hexdigest()
    patch_csv(SRC, [Write(5, 4, "2027-03-09", "text")])
    assert hashlib.sha256(SRC).hexdigest() == before == hashlib.sha256((EXPORT / "form.csv").read_bytes()).hexdigest()


@pytest.mark.parametrize("encoding", ["utf-8", "cp949"])
def test_a_lone_surrogate_is_dropped(encoding):
    """짝 없는 대리 글자(JSON 으로 들어올 수 있다)는 지우고 쓴다 — 500 이 나지 않는다."""
    src = "번호,이름\r\n1,2\r\n".encode(encoding)  # 한글이 있어야 CP949 로 알아본다
    assert patch_csv(src, [Write(2, 2, "가\ud800나", "text")]).decode(encoding) == "번호,이름\r\n1,가나\r\n"
