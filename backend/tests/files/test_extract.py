"""종류 고르기·글 뽑기·조각 나누기(app.files, Task 47)."""

import csv
import io
import zipfile
from pathlib import Path

import pytest
from openpyxl import Workbook

from app.files.chunk import Chunk, chunks
from app.files.extract import (
    BROKEN,
    ENCRYPTED,
    MAX_XML_BYTES,
    SCANNED,
    TOO_BIG_INSIDE,
    ExtractError,
    extract,
    read_xml,
)
from app.files.kinds import kind_of, refusal
from tests import crafted_zips

FIXTURES = Path(__file__).parent.parent / "fixtures" / "files"


def test_kind_of():
    assert kind_of("사진.JPG", b"\xff\xd8\xff") == "image"
    assert [kind_of(n, b"") for n in ["a.csv", "a.tsv", "a.xlsx", "a.pdf", "a.docx", "a.hwpx", "a.md", "a.txt"]] == [
        "table", "table", "sheet", "pdf", "doc", "doc", "text", "text",
    ]
    assert kind_of("a.hwp", b"") is None and kind_of("a.zip", b"PK") is None and kind_of("noext", b"") is None
    assert kind_of("사진.png", b"MZ\x90\x00") is None and kind_of("a.pdf", b"#!/bin/sh") is None  # 실행 파일
    assert kind_of("세대.txt", b"MZ\xec\x84\xb8") == "text" and kind_of("a.md", b"#!x") == "text"  # 글은 막지 않는다


def test_refusal_messages():
    assert "PDF 로 저장해 주세요" in refusal("시방서.hwp")
    assert "xlsx 로 저장해 주세요" in refusal("공정표.xls")
    assert refusal("a.exe")  # 모르는 확장자도 안내 글이 있다


def test_pdf_pages_and_locators():
    got = extract(FIXTURES / "spec.pdf", "pdf")
    assert got.pages == 2 and not got.scanned
    assert [loc for loc, _ in got.text_parts] == ["1쪽", "2쪽"] and "C24" in got.text_parts[0][1]


def test_scanned_pdf():
    got = extract(FIXTURES / "scanned.pdf", "pdf")
    assert got.scanned and got.pages == 3
    assert SCANNED == "스캔 문서라 글을 읽을 수 없습니다(OCR 미지원)"


def test_encrypted_files_raise_polite_error():
    for name, kind in [("locked.pdf", "pdf"), ("locked.xlsx", "sheet")]:
        with pytest.raises(ExtractError) as e:
            extract(FIXTURES / name, kind)
        assert e.value.reason == ENCRYPTED == "암호가 걸린 파일이라 읽을 수 없습니다"


def test_broken_file_raises_polite_error(tmp_path):
    path = tmp_path / "broken.pdf"
    path.write_bytes(b"%PDF-1.7 nonsense")
    with pytest.raises(ExtractError) as e:
        extract(path, "pdf")
    assert e.value.reason == "파일이 손상되었거나 형식이 맞지 않아 읽을 수 없습니다"


def test_csv_first_200_rows_with_header_in_each_block(tmp_path):
    buf = io.StringIO()
    w = csv.writer(buf, delimiter="\t")
    w.writerow(["ID", "작업"])
    for i in range(1, 301):
        w.writerow([f"A{i}", f"작업 {i}"])
    path = tmp_path / "big.tsv"
    path.write_text(buf.getvalue(), encoding="utf-8")
    got = extract(path, "table")
    text = "\n".join(t for _, t in got.text_parts)
    assert "A199 | 작업 199" in text and "A200 " not in text  # 머리 1행 + 199행 = 앞 200행
    assert got.text_parts[0][0] == "행 1–20" and got.text_parts[1][1].startswith("ID | 작업\n")


def test_cp949_csv_and_text():
    assert "골조" in extract(FIXTURES / "schedule_cp949.csv", "table").text_parts[0][1]
    assert "김하늘" in extract(FIXTURES / "notes.txt", "text").text_parts[0][1]


def test_xlsx_values_per_sheet(tmp_path):
    wb = Workbook()
    ws = wb.active
    ws.title = "공정표"
    for i in range(250):
        ws.append([f"A{i}", i])
    wb.create_sheet("자원").append(["타워크레인", 1])
    path = tmp_path / "s.xlsx"
    wb.save(path)
    got = extract(path, "sheet")
    assert got.pages == 2
    sheets = {loc.split(" ")[0] for loc, _ in got.text_parts}
    assert sheets == {"공정표", "자원"}
    text = "\n".join(t for _, t in got.text_parts)
    assert "A199 | 199" in text and "A200" not in text and "타워크레인 | 1" in text


def test_docx_and_hwpx_text():
    assert "골조 공사는 다음 주 월요일 시작." in extract(FIXTURES / "minutes.docx", "doc").text_parts[0][1]
    assert "타설 후 7일 양생한다." in extract(FIXTURES / "spec.hwpx", "doc").text_parts[0][1]


def test_zip_member_too_large_is_refused(tmp_path):
    path = tmp_path / "bomb.docx"
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("word/document.xml", "<a>" + " " * (60 * 1024 * 1024) + "</a>")
    with pytest.raises(ExtractError):
        extract(path, "doc")


def test_image_has_no_text():
    got = extract(FIXTURES / "dot.png", "image")
    assert got.text_parts == [] and not got.scanned


def test_chunks_split_long_part_with_overlap():
    body = "가" * 1000 + "\n" + "나" * 500
    got = chunks([("1쪽", body), ("2쪽", "짧은 쪽")], size=800, overlap=100)
    assert [c.seq for c in got] == list(range(len(got)))
    assert all(len(c.text) <= 800 for c in got)
    assert [c.locator for c in got][-1] == "2쪽" and got[-1].text == "짧은 쪽"
    first, second = got[0], got[1]
    assert first.text[-100:] == second.text[:100]  # 겹침 100자


def test_chunks_prefer_line_break():
    body = "\n".join(f"줄 {i:03d} " + "x" * 40 for i in range(40))
    got = chunks([("본문", body)], size=800, overlap=100)
    assert got[0].text.endswith("\n")


def test_chunks_skip_blank_parts():
    assert chunks([("1쪽", "   "), ("2쪽", "글")]) == [Chunk(0, "2쪽", "글")]


# ── Fix round 1 ─────────────────────────────────────────────────────


def _zip_with(path, members: dict[str, int]) -> None:
    """이름 → 풀었을 때 크기(공백). 1MB 씩 써서 메모리를 아낀다."""
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as z:
        for name, size in members.items():
            with z.open(name, "w") as f:
                for _ in range(size // (1024 * 1024)):
                    f.write(b" " * (1024 * 1024))


@pytest.mark.parametrize("member, size", [
    ("xl/sharedStrings.xml", 31 * 1024 * 1024),  # 통째로 읽는 부분
    ("xl/worksheets/sheet1.xml", 201 * 1024 * 1024),  # 흘려 읽는 시트도 상한이 있다
])
def test_xlsx_zip_bomb_is_refused_before_openpyxl(tmp_path, monkeypatch, member, size):
    import app.files.extract as ex

    monkeypatch.setattr(ex, "load_workbook", lambda *a, **k: pytest.fail("openpyxl 을 불렀다"))
    path = tmp_path / "bomb.xlsx"
    _zip_with(path, {member: size})
    with pytest.raises(ExtractError) as e:
        extract(path, "sheet")
    assert e.value.reason == ex.TOO_BIG_INSIDE


def test_trailing_empty_cells_are_dropped(tmp_path):
    path = tmp_path / "a.csv"
    path.write_text("ID,작업,,,\nA1,골조,,,\n", encoding="utf-8")
    assert extract(path, "table").text_parts[0][1] == "ID | 작업\nA1 | 골조"
    wb = Workbook()
    wb.active.append(["A1", "골조"])
    wb.active["F1"].number_format = "0.00"  # 서식만 있는 빈 칸
    wb.active["F1"].value = None
    wb.active["G2"] = None
    book = tmp_path / "a.xlsx"
    wb.save(book)
    assert extract(book, "sheet").text_parts[0][1] == "A1 | 골조"


# ── 둘째 고침(재검토 1-2): DTD(엔티티 확장) 거절 · zip 안 XML 은 상한까지만 풀어 읽는다 ─────────────────────
# 엔티티는 한 단계짜리 작은 것 하나뿐(겹치거나 불어나는 엔티티는 만들지 않는다). 입력은 몇 백 바이트.
DTD_DOC = ('<?xml version="1.0" encoding="{enc}"?><!DOCTYPE w:document [<!ENTITY e "가">]>'
           '<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"><w:body>'
           "<w:p><w:r><w:t>&e;</w:t></w:r></w:p></w:body></w:document>")


def dtd_bytes(codec: str) -> bytes:
    """같은 DTD 문서를 utf-8 · utf-8-sig(BOM) · utf-16(BOM, LE) · utf-16-be(BOM 없음) 로."""
    return DTD_DOC.format(enc="UTF-16" if codec.startswith("utf-16") else "UTF-8").encode(codec)


@pytest.mark.parametrize("codec", ["utf-8", "utf-8-sig", "utf-16", "utf-16-be"])
def test_docx_with_a_dtd_is_refused_before_parsing(tmp_path, codec):
    path = tmp_path / "dtd.docx"
    with zipfile.ZipFile(path, "w") as z:
        z.writestr("word/document.xml", dtd_bytes(codec))
    with pytest.raises(ExtractError) as e:
        extract(path, "doc")
    assert e.value.reason == BROKEN


def test_zip_members_are_read_with_a_bounded_size(tmp_path, monkeypatch):
    """선언 크기를 믿지 않는다: 풀기는 늘 `상한 + 1` 바이트까지(read(n)) — 넘으면 「너무 큼」."""
    path = tmp_path / "a.docx"
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("word/document.xml", '<w:document xmlns:w="w"><w:body><w:p><w:r><w:t>본문</w:t></w:r></w:p></w:body></w:document>')
    sizes: list[object] = []
    real = zipfile.ZipExtFile.read
    monkeypatch.setattr(zipfile.ZipExtFile, "read", lambda self, n=-1: sizes.append(n) or real(self, n))
    assert extract(path, "doc").text_parts == [("본문", "본문")]
    assert sizes and all(isinstance(n, int) and 0 < n <= MAX_XML_BYTES + 1 for n in sizes)
    with zipfile.ZipFile(path) as z, pytest.raises(ExtractError) as e:
        read_xml(z, "word/document.xml", 10)
    assert e.value.reason == TOO_BIG_INSIDE


# ── 받은 꾸러미 막기(업로드 보강): 압축 방식 · xlsx 의 DTD · 항목 수와 선언 크기 합 ─────────────────────────────
# 입력은 몇 백 바이트 ~ 몇 KB 의 손수 만든 zip(tests/crafted_zips). 엔티티는 한 단계짜리 하나, 항목 수 상한은 작게 바꿔 본다.


def _small_book() -> bytes:
    wb = Workbook()
    wb.active.title = "공정표"
    wb.active.append(["A1", "골조"])
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


def _docx(method: int = zipfile.ZIP_DEFLATED) -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", method) as z:
        z.writestr("word/document.xml", '<w:document xmlns:w="w"><w:body><w:p><w:r><w:t>본문</w:t></w:r></w:p></w:body></w:document>')
    return buf.getvalue()


def _opened(monkeypatch) -> list[str]:
    """꾸러미 항목을 연(풀기 시작한) 이름들."""
    names: list[str] = []
    real = zipfile.ZipFile.open
    monkeypatch.setattr(zipfile.ZipFile, "open", lambda self, name, *a, **k: names.append(str(getattr(name, "filename", name)))
                        or real(self, name, *a, **k))
    return names


@pytest.mark.parametrize("method", [zipfile.ZIP_BZIP2, zipfile.ZIP_LZMA])
@pytest.mark.parametrize("kind", ["doc", "sheet"])
def test_members_not_stored_or_deflated_are_refused_before_unzipping(tmp_path, monkeypatch, kind, method):
    """bzip2 · LZMA 는 한 번의 풀기가 묶이지 않는다 — 진짜 OOXML · HWPX 는 stored · deflate 만 쓴다: 풀기 전에 「손상」."""
    data = _docx(method) if kind == "doc" else crafted_zips.rebuilt(_small_book(), {"xl/worksheets/sheet1.xml": method})
    path = tmp_path / ("a.docx" if kind == "doc" else "a.xlsx")
    path.write_bytes(data)
    opened = _opened(monkeypatch)
    with crafted_zips.within(), pytest.raises(ExtractError) as e:
        extract(path, kind)
    assert e.value.reason == BROKEN and opened == []


@pytest.mark.parametrize("method", [zipfile.ZIP_BZIP2, zipfile.ZIP_LZMA])
def test_read_xml_refuses_other_compression_methods_unread(monkeypatch, method):
    data = _docx(method)
    opened = _opened(monkeypatch)  # 쓰기(writestr)도 open 을 부르므로 꾸러미를 만든 뒤에 센다
    with zipfile.ZipFile(io.BytesIO(data)) as z, crafted_zips.within(), pytest.raises(ExtractError) as e:
        read_xml(z, "word/document.xml", MAX_XML_BYTES)
    assert e.value.reason == BROKEN and opened == []


@pytest.mark.parametrize("name", ["[Content_Types].xml", "_rels/.rels", "xl/workbook.xml", "xl/_rels/workbook.xml.rels",
                                  "xl/styles.xml", "xl/worksheets/sheet1.xml", "docProps/core.xml"])
def test_workbook_part_declaring_a_dtd_is_refused_before_openpyxl(tmp_path, monkeypatch, name):
    import app.files.extract as ex

    book = _small_book()
    path = tmp_path / "dtd.xlsx"
    path.write_bytes(crafted_zips.rebuilt(book, change={name: crafted_zips.with_dtd(crafted_zips.part(book, name))}))
    monkeypatch.setattr(ex, "load_workbook", lambda *a, **k: pytest.fail("openpyxl 을 불렀다"))
    with crafted_zips.within(), pytest.raises(ExtractError) as e:
        extract(path, "sheet")
    assert e.value.reason == BROKEN


@pytest.mark.parametrize("codec", ["utf-16", "utf-16-be"])
def test_utf16_workbook_part_with_a_dtd_is_refused(tmp_path, codec):
    book = _small_book()
    xml = crafted_zips.with_dtd(crafted_zips.part(book, "xl/workbook.xml")).decode("utf-8")
    xml = xml.replace("encoding='UTF-8'", "encoding='UTF-16'").replace('encoding="UTF-8"', 'encoding="UTF-16"')
    path = tmp_path / "dtd16.xlsx"
    path.write_bytes(crafted_zips.rebuilt(book, change={"xl/workbook.xml": xml.encode(codec)}))
    with crafted_zips.within(), pytest.raises(ExtractError) as e:
        extract(path, "sheet")
    assert e.value.reason == BROKEN


def test_dtd_after_a_long_comment_in_the_prolog_is_still_found(tmp_path):
    """머리말(뿌리 원소 앞)을 끝까지 본다 — 첫 조각 뒤에 숨긴 DTD 도 잡는다(주석 3KB, 작다)."""
    book = _small_book()
    xml = crafted_zips.with_dtd(crafted_zips.part(book, "xl/workbook.xml"), prolog=b"<!--" + b"x" * 3000 + b"-->")
    path = tmp_path / "late.xlsx"
    path.write_bytes(crafted_zips.rebuilt(book, change={"xl/workbook.xml": xml}))
    with crafted_zips.within(), pytest.raises(ExtractError) as e:
        extract(path, "sheet")
    assert e.value.reason == BROKEN


def test_doctype_written_as_cell_text_is_not_a_dtd(tmp_path):
    """칸 글의 「<!DOCTYPE html>」은 XML 에서 &lt; 로 적힌다 — 진짜 파일은 그대로 읽힌다."""
    wb = Workbook()
    wb.active.append(["<!DOCTYPE html>", "<!ENTITY x>"])
    path = tmp_path / "text.xlsx"
    wb.save(path)
    assert extract(path, "sheet").text_parts[0][1] == "<!DOCTYPE html> | <!ENTITY x>"


def test_dtd_scan_reads_only_small_heads(monkeypatch):
    """xlsx 의 DTD 검사는 부분 파일마다 머리(뿌리 원소의 시작까지)만 작은 조각으로 읽는다 — 시트를 통째로 풀지 않는다."""
    import app.files.extract as ex

    sizes: list[object] = []
    real = zipfile.ZipExtFile.read
    monkeypatch.setattr(zipfile.ZipExtFile, "read", lambda self, n=-1: sizes.append(n) or real(self, n))
    with zipfile.ZipFile(FIXTURES / "plan.xlsx") as z:
        ex.check_workbook(z)
        members = len(z.infolist())
    assert sizes and all(isinstance(n, int) and 0 < n <= ex.SCAN_CHUNK for n in sizes)
    assert len(sizes) <= 2 * members  # 진짜 부분 파일은 첫 조각에서 뿌리 원소가 열린다


@pytest.mark.parametrize("kind", ["doc", "sheet"])
def test_too_many_members_are_refused_before_any_is_read(tmp_path, monkeypatch, kind):
    import app.files.extract as ex

    data = _docx() if kind == "doc" else _small_book()
    data = crafted_zips.rebuilt(data, extra={"a.txt": b"a", "b.txt": b"b"})
    path = tmp_path / ("a.docx" if kind == "doc" else "a.xlsx")
    path.write_bytes(data)
    with zipfile.ZipFile(path) as z:
        count = len(z.infolist())
    monkeypatch.setattr(ex, "MAX_MEMBERS", count)
    extract(path, kind)  # 상한과 같으면 지나간다
    monkeypatch.setattr(ex, "MAX_MEMBERS", count - 1)
    opened = _opened(monkeypatch)
    with crafted_zips.within(), pytest.raises(ExtractError) as e:
        extract(path, kind)
    assert e.value.reason == TOO_BIG_INSIDE and opened == []


@pytest.mark.parametrize("name", ["a.docx", "a.pptx"])
def test_huge_declared_size_of_an_unread_member_is_accepted(tmp_path, name):
    """읽지 않는 그림 항목의 선언 크기는 막을 것이 없다 — 3GiB 로 적힌 그림(실제 4바이트)이 든 문서도 그대로 읽힌다."""
    data = _docx() if name == "a.docx" else _slides()
    path = tmp_path / name
    path.write_bytes(crafted_zips.declared(crafted_zips.rebuilt(data, extra={"media/a.png": b"\x89PNG"}), "media/a.png", 3 << 30))
    with crafted_zips.within():
        got = extract(path, "doc")
    assert got.text_parts and "본문" in got.text_parts[0][1]


def _slides() -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("ppt/slides/slide1.xml", '<p:sld xmlns:p="p" xmlns:a="a"><a:p><a:r><a:t>본문</a:t></a:r></a:p></p:sld>')
    return buf.getvalue()


@pytest.mark.parametrize("encoding", ["euc-kr", "cp949", "x-nope"])
def test_part_with_an_encoding_expat_cannot_read_passes(tmp_path, encoding):
    """expat 이 못 읽는 encoding 선언(여러 바이트 코드표 → ValueError, 모르는 이름 → LookupError)은 DTD 보다 앞에서 정해진다 —
    openpyxl 이 읽지 않는 부분이면 해가 없고, 읽으면 똑같이 실패한다. 예전처럼 받는다(날 예외도, 「손상」도 아님)."""
    import app.files.extract as ex

    data = crafted_zips.rebuilt(_small_book(), extra={"customXml/item1.xml": f'<?xml version="1.0" encoding="{encoding}"?><a/>'.encode()})
    with zipfile.ZipFile(io.BytesIO(data)) as z, crafted_zips.within():
        ex.check_workbook(z)
    path = tmp_path / "custom.xlsx"
    path.write_bytes(data)
    assert extract(path, "sheet").text_parts[0][1] == "A1 | 골조"


def test_app_bounds_one_unzip_step_of_whole_member_reads():
    """앱(app.main — 웹 서버 · chronos serve · 시험의 앱)이 뜨면 통째 읽기(z.read · openpyxl)도 한 번의 풀기가 ZIP_READ_STEP 이하."""
    import app.files.extract as ex
    import app.main  # noqa: F401 — 불러오는 것이 앱 시작

    assert ex.ZIP_READ_STEP == 4 << 20 and zipfile.ZipExtFile.MAX_N == ex.ZIP_READ_STEP


def _decompress_sizes(monkeypatch) -> list[int]:
    """deflate 한 번의 풀기마다 나온 바이트 수."""
    sizes: list[int] = []
    real = zipfile._get_decompressor

    class Recording:
        def __init__(self, inner):
            self.inner = inner

        def decompress(self, data, max_length=0):
            out = self.inner.decompress(data, max_length)
            sizes.append(len(out))
            return out

        def __getattr__(self, name):
            return getattr(self.inner, name)

    monkeypatch.setattr(zipfile, "_get_decompressor", lambda t: Recording(real(t)))
    return sizes


@pytest.mark.parametrize("method", [zipfile.ZIP_STORED, zipfile.ZIP_DEFLATED])
def test_whole_reads_in_small_steps_give_identical_bytes(monkeypatch, method):
    """MAX_N 을 몇 바이트로 줄여도 통째 읽기의 결과는 같다(이어 붙이기) — 진짜 시험 파일의 모든 항목도."""
    body = "".join(f"<r>{i} 공정</r>" for i in range(300)).encode()
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", method) as z:
        z.writestr("a.xml", body)
    packages = [buf.getvalue()] + [(FIXTURES / n).read_bytes() for n in ("plan.xlsx", "minutes.docx", "spec.hwpx")]
    whole = [{i.filename: zipfile.ZipFile(io.BytesIO(p)).read(i) for i in zipfile.ZipFile(io.BytesIO(p)).infolist()}
             for p in packages]
    monkeypatch.setattr(zipfile.ZipExtFile, "MAX_N", 7)
    for p, before in zip(packages, whole, strict=True):
        with zipfile.ZipFile(io.BytesIO(p)) as z:
            assert {i.filename: z.read(i) for i in z.infolist()} == before
    assert whole[0]["a.xml"] == body


@pytest.mark.parametrize("forged_crc", [True, False])
def test_member_longer_than_declared_is_cut_without_unzipping_it_all(monkeypatch, forged_crc):
    """선언 크기를 작게 속인 항목: 통째 읽기는 MAX_N 단계로 풀다가 선언 크기에서 멈춘다 — CRC 를 맞췄으면 앞부분만, 아니면 BadZipFile.
    (내용 20KB · 압축 몇 백 바이트 — 작다)"""
    import zlib

    real = "".join(f"<r n='{i}'>공정</r>" for i in range(1000)).encode()
    head = real[:983]
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("a.xml", real)
    data = crafted_zips.declared(buf.getvalue(), "a.xml", len(head), zlib.crc32(head) if forged_crc else None)
    monkeypatch.setattr(zipfile.ZipExtFile, "MAX_N", 512)
    sizes = _decompress_sizes(monkeypatch)
    with zipfile.ZipFile(io.BytesIO(data)) as z, crafted_zips.within():
        if forged_crc:
            assert z.read("a.xml") == head
        else:
            with pytest.raises(zipfile.BadZipFile):
                z.read("a.xml")
    assert sizes and max(sizes) <= max(512, zipfile.ZipExtFile.MIN_READ_SIZE) and sum(sizes) < len(real)


def test_every_fixture_package_passes_the_archive_checks():
    """진짜 시험 파일(docx · hwpx · xlsx — 업로드 · 가져오기 · 내보내기 · 보고서)은 모두 새 검사를 지난다."""
    import app.files.extract as ex

    root = Path(__file__).parent.parent / "fixtures"
    found = sorted(p for p in root.rglob("*") if p.suffix in (".docx", ".hwpx", ".pptx", ".xlsx") and p.name != "locked.xlsx")
    assert len(found) >= 14
    for p in found:
        with zipfile.ZipFile(p) as z:
            (ex.check_workbook if p.suffix == ".xlsx" else ex.check_archive)(z)
