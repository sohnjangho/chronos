"""양식 학습용 Word 읽개(보고서 양식 학습 Task 2) — 원본 docx 를 뼈대 글로.

견본 · 정답은 Task 1(tests/fixtures/reports). 지시서의 단언 가운데 정답 파일과 다른 것은 정답 파일을 따랐다(R-A1):
제목 수 19 → 26(항목 16 + 아래 단계 10) · bold_skipped 1 → 이름째 지움(R-M1 — 번호 없는 굵은 짧은 줄은 늘 제목 후보) ·
「(굵은 글) 붙임」 → 「# 붙임 현장 사진 대지」 · 3절 머리줄 5열 → 「위 · 아래」 7열(R-T1) · 굵지 않은 번호 목록은
「· 」 본문이 아니라 「(목록) 」 줄(R-H2 · R-H4 — 싣지 않은 제목 후보는 까닭과 함께 남는다).
"""

import io
import logging
import re
import signal
import time
import zipfile
from xml.etree import ElementTree
from xml.sax.saxutils import escape

import pytest

from app.files import extract
from app.programs.reports import docx_reader
from app.programs.reports.docx_reader import (
    COVER_MARK,
    LIST_MARK,
    TOC_MARK,
    DocxRead,
    DocxUnreadable,
    read_docx,
)
from tests import crafted_zips, report_samples
from tests.fixtures.reports import make_samples

HEADING = re.compile(r"^(#+) (.+)$")


def _outline(r: DocxRead) -> list[tuple[int | str | None, str]]:
    """뼈대 글의 제목 줄(# 수 = 단계) · 목록 줄(단계 없음) · 목차 줄(「목차」) · 표지 줄(「표지」)을 차례대로."""
    out: list[tuple[int | str | None, str]] = []
    for ln in r.skeleton.splitlines():
        if m := HEADING.match(ln):
            out.append((len(m.group(1)), m.group(2)))
        for mark, kind in ((LIST_MARK, None), (TOC_MARK, "목차"), (COVER_MARK, "표지")):
            if ln.startswith(mark) and not ln.startswith(mark + "|"):  # 「(표지) | … |」 는 표지 표의 열 줄
                out.append((kind, ln.removeprefix(mark)))
    return out


def _answer_outline(e: dict) -> list[tuple[int | None, str]]:
    return [(x["level"], x["heading"]) for x in sorted(e["sections"] + e["dropped"], key=lambda x: x["order"])]


def _section_columns(r: DocxRead) -> list[list[str]]:
    """1단계 제목마다 다음 제목 · 목록 줄 앞에 처음 나오는 표의 열(R-T2) — 본문 줄은 건너뛴다."""
    lines, out = r.skeleton.splitlines(), []
    for i, ln in enumerate(lines):
        if not ln.startswith("# "):
            continue
        nxt = next((x for x in lines[i + 1:] if not x.startswith(("· ", "(줄 "))), "")
        out.append([c.strip() for c in nxt.strip("|").split("|")] if nxt.startswith("| ") else [])
    return out


# ── 견본과 정답 ─────────────────────────────────────────────────────────────
@pytest.mark.parametrize("name", ["monthly", "monthly_resaved"])
def test_headings_come_out_once_in_document_order(name):
    r = read_docx(report_samples.path(name))
    e = report_samples.expected("monthly")
    assert r.title == e["title"] and r.styled is True
    tops = [ln.removeprefix("# ") for ln in r.skeleton.splitlines() if ln.startswith("# ")]
    assert tops == [s["heading"] for s in e["sections"]]  # 「1. 금월 공정 총평」 … 「15. 발주처 요청사항」 · 「붙임 …」 — 목차 줄은 없다
    assert "## 3.1 토목 공사" in r.skeleton and "## 10.2 품질" in r.skeleton


@pytest.mark.parametrize("name", ["monthly", "quarterly", "monthly_resaved"])
def test_reader_agrees_with_the_answer_key(name):
    """정답의 sections + dropped 를 차례대로 — 단계(R-H3c) · 목록(R-H2) · 문서 제목 · 절마다 자기 표의 열(R-T1 · R-T2) · 수."""
    r, e = read_docx(report_samples.path(name)), report_samples.expected(name)
    assert r.title == e["title"]
    assert _outline(r) == _answer_outline(e)
    assert _section_columns(r) == [s["columns"] for s in e["sections"]]
    assert {k: r.counts[k] for k in e["counts"]} == e["counts"]
    assert r.counts["headings"] == len(e["sections"]) + sum(d["why"] == "sub" for d in e["dropped"])
    assert r.counts["lists"] == sum(d["why"] == "list" for d in e["dropped"])
    for nc in e["not_candidates"]:  # 제목 후보가 아닌 줄은 제목 · 목록 줄이 되지 않는다
        assert all(nc["text"] not in text for _, text in _outline(r)), nc["text"]


def test_tables_give_the_right_column_row():
    sk = read_docx(report_samples.path("monthly")).skeleton
    assert ("| 공종 | 비중 | 계획(%) · 금월 | 계획(%) · 누계 | 실적(%) · 금월 | 실적(%) · 누계 | 편차 |\n(줄 8개)"
            in sk)  # 머리 두 줄 · 세로 병합 → 「위 · 아래」(R-T1), 줄 수는 머리 밖
    assert "| 구분 | 작업 | 착수일 | 완료일 | 비고 |" in sk  # 본문에 세로 병합
    assert "| 작업 | 귀책 | 준공 영향 | 조치 |" in sk  # 표 안의 표가 있는 표
    assert sk.count("\n| ") == 6  # 절 안의 표 여섯, 안쪽 표의 머리줄은 없다
    # R-A2(지시서의 「표지 표 · 결재란은 없다」를 바꿈): 표지 표 둘도 열 줄이 남되 「(표지) 」 표시로 — 절의 표가 아니다
    cover = [ln for ln in sk.splitlines() if ln.startswith(COVER_MARK)]  # 표지 표는 머리 행 표시가 없어 지금의 두 줄 머리 규칙대로
    assert len(cover) == 2 and cover[0].startswith("(표지) | 프로젝트명 · 발주처 | ") and cover[1] == "(표지) | 결재 | 담당 | 검토 | 승인 |"
    assert "| 단계 | 일자 |" not in sk


def test_what_is_not_read_is_counted_and_said():
    r = read_docx(report_samples.path("monthly"))
    assert r.counts == {"headings": 26, "lists": 4, "tables": 8, "cover_tables": 2, "nested_tables": 1, "textboxes": 1,
                        "images": 1, "toc_lines": 0, "cover_lines": 0, "styled_in_tables": 0}
    assert r.notes == (
        "첫 제목 앞의 표 2개(표지 · 결재란)는 항목으로 삼지 않았습니다",
        "표 안의 표 1개는 바깥 칸의 글로만 읽었습니다",
        "글상자 1개는 본문 글로 읽었습니다",
        "그림 1개와 머리글·바닥글은 읽지 않았습니다",
        "자동 목차와 지운 글(변경 내용 추적)은 읽지 않았습니다",
        "번호 목록으로 본 줄 4개는 제목으로 보지 않았습니다 — 아래 목록의 「싣지 않음」에 있습니다",
    )
    # R-X4: 머리글 · 바닥글에만 있는 글이 뼈대에 없다(읽개가 header*.xml · footer*.xml 을 열면 깨진다)
    assert make_samples.HEADER_ONLY_TEXT not in r.skeleton and make_samples.FOOTER_ONLY_TEXT not in r.skeleton
    head = r.skeleton.split("\n# 1. 금월 공정 총평\n")[0].splitlines()  # 첫 절 앞에는 표지 표 둘(R-A2)만 — 가상 안내 · 목차 없음
    assert [ln[:7] for ln in head] == ["(표지) | ", "(줄 2개)", "(표지) | ", "(줄 2개)"]
    # 회사 이름은 이제 표지 표의 열 줄에는 있다(R-A2) — 1절 안(본문 앞 두 줄)에는 없다
    assert make_samples.COMPANY not in r.skeleton.split("\n# 1. 금월 공정 총평\n")[1].split("\n# ")[0]
    assert "# 붙임 현장 사진 대지" in r.skeleton.splitlines()  # 스타일에서 물려받은 굵기
    assert r.skeleton.count("특기사항 글상자의 글") == 1  # Choice 쪽만 — 두 번 나오지 않는다
    assert "지운 글" not in r.skeleton
    assert "(목록) 1. 기초 타설 완료함" in r.skeleton.splitlines()  # 굵지 않은 번호 목록 — 절이 되지 않고 까닭과 남는다


def test_body_lines_are_two_per_heading_and_marked():
    lines = read_docx(report_samples.path("monthly")).skeleton.splitlines()
    first = lines.index("# 1. 금월 공정 총평")
    assert lines[first + 1].startswith("· ") and lines[first + 2].startswith("· ") and lines[first + 3].startswith("#")
    assert all(len(ln) <= 202 for ln in lines if ln.startswith("· "))


def test_no_heading_styles_falls_back_to_bold_and_numbers():
    r = read_docx(report_samples.path("quarterly"))
    assert r.styled is False and r.notes[0] == "제목 스타일이 없어 굵은 글과 번호로 제목을 짐작했습니다"
    assert "# Ⅲ. SPI 추이" in r.skeleton and "# 특기사항" in r.skeleton
    assert "## 1. 상반기" in r.skeleton and "(목록) 1. 지하 골조 완료함" in r.skeleton
    assert r.title == "한빛 물류센터 신축공사 분기 공정 보고서" and r.title not in r.skeleton  # 설계 4.1 — 항목이 아니다


# ── 작은 docx ──────────────────────────────────────────────────────────────
def test_tables_only_document(tmp_path):  # Review Focus 1
    r = read_docx(report_samples.tiny_docx(tmp_path, tables=2))
    assert r.counts["headings"] == 0 and r.counts["cover_tables"] == 2 and "# " not in r.skeleton
    assert r.skeleton.splitlines() == ["(표지) | 항목 | 내용 |", "(줄 1개)"] * 2  # R-A2: 모든 표의 열 줄이 남는다


def test_korean_style_names_and_english_headings(tmp_path):  # Review Focus 5
    r = read_docx(report_samples.tiny_docx(tmp_path, style_names={"Heading1": "제목 1", "Title": "제목"},
                                           headings=["Executive Summary", "Schedule Risk"],
                                           title="Monthly Progress Report"))
    assert r.title == "Monthly Progress Report" and r.styled is True
    assert [ln for ln in r.skeleton.splitlines() if ln.startswith("# ")] == ["# Executive Summary", "# Schedule Risk"]
    assert f"· {make_samples.TINY_BODY}" in r.skeleton


def _cfb_encrypted(tmp_path, monkeypatch):
    p = tmp_path / "locked.docx"
    p.write_bytes(b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1" + b"\0" * 64 + "EncryptionInfo".encode("utf-16-le"))
    return p


def _old_word(tmp_path, monkeypatch):
    p = tmp_path / "old.doc"
    p.write_bytes(b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1" + b"\0" * 64 + "WordDocument".encode("utf-16-le"))
    return p


def _not_a_zip(tmp_path, monkeypatch):
    p = tmp_path / "x.docx"
    p.write_bytes("그냥 글입니다".encode())
    return p


def _zip_without_document(tmp_path, monkeypatch):
    p = tmp_path / "x.docx"
    with zipfile.ZipFile(p, "w") as z:
        z.writestr("Contents/section0.xml", "<a/>")  # hwpx 처럼 생긴 zip
    return p


def _broken_document_xml(tmp_path, monkeypatch):
    return _repack(tmp_path, document="<w:document><w:body><w:p>")


def _missing_file(tmp_path, monkeypatch):
    return tmp_path / "없음.docx"


def _oversized(tmp_path, monkeypatch):
    monkeypatch.setattr(extract, "MAX_XML_BYTES", 1000)
    return report_samples.path("monthly")


@pytest.mark.parametrize("make,reason", [
    (_cfb_encrypted, "암호가 걸린 파일입니다"), (_old_word, "파일이 손상되었거나 Word 형식이 아닙니다"),
    (_not_a_zip, "파일이 손상되었거나 Word 형식이 아닙니다"), (_zip_without_document, "파일이 손상되었거나 Word 형식이 아닙니다"),
    (_broken_document_xml, "파일이 손상되었거나 Word 형식이 아닙니다"), (_missing_file, "파일이 손상되었거나 Word 형식이 아닙니다"),
    (_oversized, "파일 안의 글이 너무 큽니다")])
def test_unreadable_docx_raises_with_reason(tmp_path, make, reason, monkeypatch):  # Review Focus 2
    with pytest.raises(DocxUnreadable) as e:
        read_docx(make(tmp_path, monkeypatch))
    assert e.value.reason == reason and str(e.value) == reason


# ── 모르는 것을 만나도 멈추지 않는다(내일의 실제 회사 파일) ──────────────────────────
NS = make_samples.NS


def _repack(tmp_path, body: str = "", *, document: str | None = None, styles: str | None = None,
            numbering: str | None = None, drop: tuple[str, ...] = (), name: str = "x.docx"):
    """tiny() 의 꾸러미에서 document.xml(본문 body) · styles.xml · numbering.xml 을 바꾸거나 뺀 docx."""
    src = zipfile.ZipFile(io.BytesIO(make_samples.tiny(headings=["가"])))
    doc = document if document is not None else (
        make_samples.HEAD + f"<w:document {NS}><w:body>{body}<w:sectPr/></w:body></w:document>")
    out = tmp_path / name
    with zipfile.ZipFile(out, "w") as z:
        for info in src.infolist():
            if info.filename in drop:
                continue
            data = src.read(info.filename)
            if info.filename == "word/document.xml":
                data = doc.encode()
            elif info.filename == "word/styles.xml" and styles is not None:
                data = styles.encode()
            z.writestr(info.filename, data)
        if numbering is not None:
            z.writestr("word/numbering.xml", numbering)
    return out


def _p(text: str = "", *, style: str | None = None, bold: bool = False, ppr: str = "", inner: str = "") -> str:
    props = (f'<w:pStyle w:val="{style}"/>' if style else "") + ppr
    run = (f'<w:r>{"<w:rPr><w:b/></w:rPr>" if bold else ""}<w:t xml:space="preserve">{escape(text)}</w:t></w:r>'
           if text else "")
    return f"<w:p>{f'<w:pPr>{props}</w:pPr>' if props else ''}{run}{inner}</w:p>"


def _tc(text: str, tcpr: str = "", inner: str = "") -> str:
    return f"<w:tc><w:tcPr>{tcpr}</w:tcPr>{_p(text)}{inner}</w:tc>"


def _numbering(*levels: tuple[str, str]) -> str:
    lvls = "".join(f'<w:lvl w:ilvl="{i}"><w:start w:val="1"/><w:numFmt w:val="{fmt}"/><w:lvlText w:val="{text}"/></w:lvl>'
                   for i, (fmt, text) in enumerate(levels))
    return (make_samples.HEAD + f'<w:numbering {make_samples.W_NS}><w:abstractNum w:abstractNumId="7">{lvls}'
            '</w:abstractNum><w:num w:numId="3"><w:abstractNumId w:val="7"/></w:num></w:numbering>')


def _num(ilvl: int = 0, num_id: int = 3) -> str:
    return f'<w:numPr><w:ilvl w:val="{ilvl}"/><w:numId w:val="{num_id}"/></w:numPr>'


def test_unknown_styles_missing_parts_and_odd_markup_do_not_stop_the_reader(tmp_path):
    body = (_p("가상 공정 보고") + _p() + _p(inner='<w:r><w:br w:type="page"/></w:r>')
            + _p("개요", style="없는스타일", bold=True)  # 모르는 스타일 id — 굵은 짧은 줄로 읽는다
            + _p("본문 첫 줄입니다.", style="또없는스타일")
            + '<w:p><w:hyperlink r:id="rId9"><w:r><w:rPr><w:b/></w:rPr><w:t>링크 속 제목</w:t></w:r></w:hyperlink></w:p>'
            + '<w:p><w:ins w:id="1" w:author="가"><w:r><w:t>넣은 글로 된 본문입니다.</w:t></w:r></w:ins>'
              '<w:del w:id="2" w:author="가"><w:r><w:delText>지운 본문</w:delText></w:r></w:del></w:p>'
            + '<w:sdt><w:sdtPr><w:alias w:val="내용"/></w:sdtPr><w:sdtContent>' + _p("감싼 제목", bold=True)
            + "</w:sdtContent></w:sdt>"
            + _p("자동 번호 본문", ppr=_num()) + _p("<빈 꼴> & 기호", bold=True))
    r = read_docx(_repack(tmp_path, body, styles="<깨진", drop=("word/numbering.xml",)))
    assert _outline(r) == [(1, "개요"), (1, "링크 속 제목"), (1, "감싼 제목"), (1, "<빈 꼴> & 기호")]
    assert "· 넣은 글로 된 본문입니다." in r.skeleton and "지운 본문" not in r.skeleton
    assert "스타일 정보를 읽지 못해 제목 스타일 없이 읽었습니다" in r.notes
    assert "자동 번호 정보를 읽지 못해 번호 없이 읽었습니다" in r.notes
    assert "지운 글(변경 내용 추적)은 읽지 않았습니다" in r.notes and r.styled is False


def test_missing_styles_part_and_empty_body(tmp_path):
    r = read_docx(_repack(tmp_path, "", drop=("word/styles.xml",)))
    assert (r.skeleton, r.title, r.counts["headings"]) == ("", None, 0)
    r = read_docx(_repack(tmp_path, _p("하나뿐인 굵은 제목", bold=True) + _p("본문입니다."), drop=("word/styles.xml",)))
    assert r.skeleton.splitlines() == ["# 하나뿐인 굵은 제목", "· 본문입니다."]


def test_merged_and_nested_tables_and_bad_numbers(tmp_path):
    span = '<w:gridSpan w:val="2"/>'
    two_rows = ("<w:tbl><w:tr>" + _tc("구분", '<w:vMerge w:val="restart"/>') + _tc("금액", span) + "</w:tr><w:tr>"
                + _tc("", "<w:vMerge/>") + _tc("계획") + _tc("실적") + "</w:tr><w:tr>" + _tc("가") + _tc("1") + _tc("2")
                + "</w:tr></w:tbl>")  # tblHeader 없이 위 줄 가로 병합 + 아래 줄이 칸이 많음 → 두 줄 머리
    inner = "<w:tbl><w:tr>" + _tc("안 칸") + "</w:tr></w:tbl>"
    nested = ("<w:tbl><w:tr>" + _tc("이름") + _tc("메모", inner=inner) + "</w:tr><w:tr>" + _tc("갑")
              + _tc("", inner=inner.replace("안 칸", "안의 안", 1)) + "</w:tr></w:tbl>")
    odd = ("<w:tbl><w:tr><w:trPr><w:gridBefore w:val=\"x\"/></w:trPr>" + _tc("머리|칸", '<w:gridSpan w:val="이"/>')
           + "</w:tr></w:tbl><w:tbl/>" + "<w:tbl><w:tr/></w:tbl>")
    wide = "<w:tbl><w:tr>" + "".join(_tc(f"열{n}") for n in range(1, 11)) + "</w:tr></w:tbl>"
    body = _p("1. 표 모음", bold=True) + two_rows + nested + odd + wide
    r = read_docx(_repack(tmp_path, body))
    lines = r.skeleton.splitlines()
    assert lines[:3] == ["# 1. 표 모음", "| 구분 | 금액 · 계획 | 금액 · 실적 |", "(줄 1개)"]
    assert "| 이름 | 메모 |" in lines and "안 칸" not in r.skeleton and "안의 안" not in r.skeleton
    assert "| 머리/칸 |" in lines  # 이상한 병합 값은 한 칸으로, 칸 글의 「|」는 「/」로
    assert "| 열1 | 열2 | 열3 | 열4 | 열5 | 열6 | 열7 | 열8 |" in lines  # 열은 8개까지
    assert r.counts["tables"] == 6 and r.counts["nested_tables"] == 2 and r.counts["cover_tables"] == 0


def test_textboxes_both_kinds_are_read_once(tmp_path):
    box = f"<w:txbxContent>{_p('글상자 안의 글')}</w:txbxContent>"
    modern = ('<w:r><mc:AlternateContent><mc:Choice Requires="wps"><w:drawing><wps:txbx>' + box
              + "</wps:txbx></w:drawing></mc:Choice><mc:Fallback><w:pict><v:textbox>" + box
              + "</v:textbox></w:pict></mc:Fallback></mc:AlternateContent></w:r>")
    legacy = "<w:r><w:pict><v:shape><v:textbox>" + box.replace("안의 글", "안의 옛 글") + "</v:textbox></v:shape></w:pict></w:r>"
    picture = ('<w:r><w:drawing><wp:inline><a:graphic><a:graphicData><pic:pic/></a:graphicData></a:graphic>'
               "</wp:inline></w:drawing></w:r>")
    body = _p("특기사항", bold=True) + _p(inner=modern) + _p(inner=legacy) + _p(inner=picture)
    r = read_docx(_repack(tmp_path, body))
    assert r.skeleton.count("글상자 안의 글") == 1 and "· 글상자 안의 옛 글" in r.skeleton
    assert (r.counts["textboxes"], r.counts["images"]) == (2, 1)
    assert "글상자 2개는 본문 글로 읽었습니다" in r.notes and "그림 1개는 읽지 않았습니다" in r.notes


def test_auto_numbered_lists_and_headings_use_the_numbering_part(tmp_path):
    """R-H3c: 자동 번호 문단의 꼴은 numbering 의 lvlText · numFmt 로 — 자동 「1.」 셋이 굵지 않게 잇달면 목록(R-H2)."""
    numbering = _numbering(("upperRoman", "%1."), ("ganada", "%2."), ("decimal", "%3)"), ("bullet", ""))
    body = (_p("현황", style="Heading1", ppr=_num(0)) + _p("본문입니다.")
            + _p("기초 완료함", ppr=_num(2)) + _p("골조 착수함", ppr=_num(2)) + _p("방수 완료함", ppr=_num(2))
            + _p("세부 사항", ppr=_num(1)) + _p("세부 본문입니다.")
            + _p("점 목록 하나", ppr=_num(3)) + _p("계획", style="Heading1", ppr=_num(0))
            + _p("번호 뗀 제목", style="Heading1", ppr=_num(0, num_id=0)) + _p("4. 손 번호 제목", style="Heading1"))
    r = read_docx(_repack(tmp_path, body, numbering=numbering))
    assert _outline(r) == [(1, "I. 현황"), (None, "1) 기초 완료함"), (None, "2) 골조 착수함"), (None, "3) 방수 완료함"),
                           (2, "가. 세부 사항"), (1, "II. 계획"), (1, "번호 뗀 제목"), (1, "4. 손 번호 제목")]
    assert "· 점 목록 하나" in r.skeleton  # 글꼴 기호(사용자 영역 글자) 글머리는 꼴이 아니다 — 본문


def test_heading_levels_beyond_three_and_outline_levels(tmp_path):
    styles = (make_samples.HEAD + f"<w:styles {make_samples.W_NS}>"
              '<w:style w:type="paragraph" w:styleId="H4"><w:name w:val="heading 4"/><w:rPr><w:b/></w:rPr></w:style>'
              '<w:style w:type="paragraph" w:styleId="Mine"><w:name w:val="내 제목"/><w:basedOn w:val="Base"/></w:style>'
              '<w:style w:type="paragraph" w:styleId="Base"><w:name w:val="바탕 제목"/><w:basedOn w:val="Root"/></w:style>'
              '<w:style w:type="paragraph" w:styleId="Root"><w:name w:val="뿌리"/><w:pPr><w:outlineLvl w:val="0"/></w:pPr>'
              "</w:style>"
              '<w:style w:type="paragraph" w:styleId="Loop"><w:name w:val="고리"/><w:basedOn w:val="Loop"/></w:style>'
              '<w:style w:type="character" w:styleId="Strong"><w:name w:val="Strong"/><w:rPr><w:b/></w:rPr></w:style>'
              "</w:styles>")
    strong = '<w:p><w:pPr><w:pStyle w:val="Loop"/></w:pPr><w:r><w:rPr><w:rStyle w:val="Strong"/></w:rPr><w:t>글자 스타일로 굵은 줄</w:t></w:r></w:p>'
    body = (_p("큰 제목", style="Mine") + _p("본문입니다.") + _p("넷째 단계", style="H4")
            + _p("둘째 단계(문단 단계)", ppr='<w:outlineLvl w:val="1"/>') + strong
            + '<w:p><w:r><w:rPr><w:b/></w:rPr><w:t>굵은 앞</w:t></w:r><w:r><w:rPr><w:b w:val="0"/></w:rPr><w:t>굵지 않은 뒤</w:t></w:r></w:p>')
    r = read_docx(_repack(tmp_path, body, styles=styles))
    assert _outline(r) == [(1, "큰 제목"), (4, "넷째 단계"), (2, "둘째 단계(문단 단계)"), (1, "글자 스타일로 굵은 줄")]
    assert "· 굵은 앞굵지 않은 뒤" in r.skeleton and r.styled is True


def test_toc_by_style_name_or_content_control_is_skipped(tmp_path):
    styles = (make_samples.HEAD + f"<w:styles {make_samples.W_NS}>"
              '<w:style w:type="paragraph" w:styleId="C1"><w:name w:val="Contents 1"/></w:style>'
              '<w:style w:type="paragraph" w:styleId="T1"><w:name w:val="toc 1"/></w:style></w:styles>')
    body = _p("1. 개요", style="C1") + _p("2. 현황", style="T1") + _p("1. 개요", bold=True) + _p("본문입니다.")
    r = read_docx(_repack(tmp_path, body, styles=styles))
    assert _outline(r) == [(1, "1. 개요")] and "자동 목차는 읽지 않았습니다" in r.notes
    sdt = ('<w:sdt><w:sdtPr><w:docPartObj><w:docPartGallery w:val="Table of Contents"/></w:docPartObj></w:sdtPr>'
           f"<w:sdtContent>{_p('목차 속 굵은 줄', bold=True)}{_p('2. 현황', bold=True)}</w:sdtContent></w:sdt>")
    r = read_docx(_repack(tmp_path, sdt + _p("1. 개요", bold=True), name="sdt.docx"))
    assert _outline(r) == [(1, "1. 개요")] and "자동 목차는 읽지 않았습니다" in r.notes


# ── 고침 1회차(task-2-review.md I-1~I-3 · R-H8 · R-L1 · R-H3d · R-H6 · R-H7 · R-H1a · R-M1 · M-3) ─────────────
def _box(*paras: str) -> str:
    """1×1 표 — 칸 안에 문단들."""
    return f"<w:tbl><w:tr><w:tc><w:tcPr/>{''.join(paras)}</w:tc></w:tr></w:tbl>"


def test_heading_styles_inside_a_one_cell_table_are_headings(tmp_path):
    """R-H8(I-1): 1칸 표로 꾸민 제목 스타일 문단은 제목 후보 — 표지 표로 세지 않는다. 표 칸 안의 굵은 · 번호 줄은 후보가 아니다."""
    body = (_box(_p("1. 추진 배경", style="Heading1")) + _p("배경 본문입니다.")
            + _box(_p("2. 추진 내용", style="Heading1"), _p("상자 안 설명입니다.")) + _p("내용 본문입니다."))
    r = read_docx(_repack(tmp_path, body))
    assert _outline(r) == [(1, "1. 추진 배경"), (1, "2. 추진 내용")] and r.styled is True
    assert "· 상자 안 설명입니다." in r.skeleton and r.counts["cover_tables"] == 0 and r.counts["tables"] == 2
    assert not any("표지" in n for n in r.notes)
    body = (_p("개요", style="Heading1") + _box(_p("2. 추진 내용", style="Heading1"))
            + _box(_p("굵은 칸 글", bold=True), _p("3. 번호 칸 글", bold=True)))
    r = read_docx(_repack(tmp_path, body, name="b.docx"))
    assert _outline(r) == [(1, "개요"), (1, "2. 추진 내용")] and "| 굵은 칸 글 3. 번호 칸 글 |" in r.skeleton


def test_huge_auto_number_values_are_drawn_as_digits_quickly(tmp_path):
    """R-L1(I-2): 9,999 넘는 번호 값은 로마 · 글자 꼴로 그리지 않는다 — 그런 문단 100개가 1초 안(5초가 넘으면 끊는다)."""
    numbering = (make_samples.HEAD + f'<w:numbering {make_samples.W_NS}><w:abstractNum w:abstractNumId="1">'
                 '<w:lvl w:ilvl="0"><w:start w:val="2000000000"/><w:numFmt w:val="upperRoman"/><w:lvlText w:val="%1."/></w:lvl>'
                 '<w:lvl w:ilvl="1"><w:start w:val="20000000"/><w:numFmt w:val="upperLetter"/><w:lvlText w:val="%2."/></w:lvl>'
                 '</w:abstractNum><w:num w:numId="3"><w:abstractNumId w:val="1"/></w:num></w:numbering>')
    body = (_p("개요", style="Heading1") + _p("글자 꼴 문단입니다.", ppr=_num(1))
            + "".join(_p(f"항목 {n}입니다.", ppr=_num(0)) for n in range(100)))
    path = _repack(tmp_path, body, numbering=numbering)

    def stop(*_):
        raise TimeoutError("번호 그리기가 5초를 넘었습니다")

    old = signal.signal(signal.SIGALRM, stop)
    signal.alarm(5)
    try:
        started = time.perf_counter()
        r = read_docx(path)
        took = time.perf_counter() - started
    finally:
        signal.alarm(0)
        signal.signal(signal.SIGALRM, old)
    assert took < 1
    # 최종 검토 C1: start 는 이제 0~MAX_LABEL_NUMBER 로 묶이고(9,999 — 로마 · 글자 꼴로 그림) 그린 번호는 32자에서 잘린다.
    # 9,999 를 넘는 값을 숫자로 그리는 R-L1 은 카운터가 문단 수만큼 자랄 때 그대로다(아래 _number 단언).
    assert r.skeleton.splitlines() == ["# 개요", "· " + "O" * 32 + " 글자 꼴 문단입니다.", "· MMMMMMMMMCMXCIX. 항목 0입니다."]
    assert docx_reader._number(9_999, "upperRoman") == "MMMMMMMMMCMXCIX" and docx_reader._number(10_000, "upperRoman") == "10000"


def test_unnumbered_bold_lines_do_not_push_numbered_sections_down(tmp_path):
    """R-H3d ① · R-H3e(I-3): 번호 없는 굵은 줄은 꼴 단계 셈에서 빠진다. 새 꼴 = 그때까지 본 스타일 단계와 꼴 단계 가운데 가장
    깊은 것 + 1(없었으면 1). 검토 입력 — 굵은 「요약」 + 본문(R-H7a: 본문이 딸리면 절) → 「1. 개요」 「2. 현황」 — 은 셋 다 1단계."""
    body = (_p("요약", bold=True) + _p("요약 본문입니다.") + _p("1. 개요", bold=True) + _p("개요 본문입니다.")
            + _p("가. 배경", bold=True) + _p("배경 본문입니다.") + _p("참고", bold=True) + _p("참고 본문입니다.")
            + _p("2. 현황", bold=True) + _p("현황 본문입니다."))
    r = read_docx(_repack(tmp_path, body))
    assert _outline(r) == [(1, "요약"), (1, "1. 개요"), (2, "가. 배경"), (1, "참고"), (1, "2. 현황")]
    assert r.counts["cover_lines"] == 0
    body = _p("개요", style="Heading1") + _p("가. 배경", bold=True) + _p("본문입니다.") + _p("나. 범위", bold=True)
    r = read_docx(_repack(tmp_path, body, name="b.docx"))
    assert _outline(r) == [(1, "개요"), (2, "가. 배경"), (2, "나. 범위")]  # 번호 없는 Heading1 뒤 처음 나온 「가.」 는 2단계


def test_hand_typed_table_of_contents_is_not_carried(tmp_path):
    """R-H6(I-3): 「목 차」 머리와 뒤쪽에 다시 나오는 목차 줄은 「(목차)」 — 진짜 절은 1단계로 남는다."""
    toc = (_p("목 차", bold=True) + _p("1. 개요 ··········· 3") + _p("2. 현황", inner="<w:r><w:tab/><w:t>5</w:t></w:r>") + _p("3. 계획 ....... 7")
           + _p("작성: 공무팀"))
    sections = "".join(_p(t, bold=True) + _p("본문입니다.") for t in ("1. 개요", "2. 현황", "3. 계획"))
    r = read_docx(_repack(tmp_path, toc + sections))
    assert _outline(r) == [("목차", "목 차"), ("목차", "1. 개요 ··········· 3"), ("목차", "2. 현황 5"),
                           ("목차", "3. 계획 ....... 7"), (1, "1. 개요"), (1, "2. 현황"), (1, "3. 계획")]
    assert r.counts["toc_lines"] == 4 and r.counts["lists"] == 0 and "목차로 본 줄 4개는 항목으로 삼지 않았습니다" in r.notes


def test_bold_cover_lines_before_the_first_numbered_heading_are_cover(tmp_path):
    """R-H7 · R-H7a(I-3): 첫 번호 꼴 제목 앞의, 바로 아래에 본문이 없는 번호 없는 굵은 줄은 「(표지)」, 그 뒤의 결재란은 표지 표.
    번호 제목이 없는 문서는 그대로 절."""
    approval = "<w:tbl><w:tr>" + _tc("담당") + _tc("검토") + "</w:tr><w:tr>" + _tc("김") + _tc("이") + "</w:tr></w:tbl>"
    body = (_p("가람건설 주식회사", bold=True) + _p("물류센터 월간 공정 보고서", bold=True) + approval
            + _p("1. 개요", bold=True) + _p("본문입니다.") + _p("2. 현황", bold=True) + _p("본문입니다."))
    r = read_docx(_repack(tmp_path, body))
    assert _outline(r) == [("표지", "가람건설 주식회사"), (1, "1. 개요"), (1, "2. 현황")]
    assert r.title == "물류센터 월간 공정 보고서" and r.counts["cover_tables"] == 1 and r.counts["cover_lines"] == 1
    assert "첫 제목 앞의 굵은 줄 1개(표지)는 항목으로 삼지 않았습니다" in r.notes
    r = read_docx(_repack(tmp_path, _p("개요", bold=True) + _p("본문입니다.") + _p("현황", bold=True), name="b.docx"))
    assert _outline(r) == [(1, "개요"), (1, "현황")]
    # R-H7a: 회사 이름 바로 아래가 결재란 표 → 표지 줄 · 표지 표. 본문이 딸린 굵은 줄은 절.
    body = (_p("가람건설 주식회사", bold=True) + approval + _p("요약", bold=True) + _p("요약 본문입니다.")
            + _p("1. 개요", bold=True) + _p("본문입니다."))
    r = read_docx(_repack(tmp_path, body, name="c.docx"))
    assert _outline(r) == [("표지", "가람건설 주식회사"), (1, "요약"), (1, "1. 개요")]
    assert (r.counts["cover_lines"], r.counts["cover_tables"], r.title) == (1, 1, None)


def test_bullet_forms_and_notes_marks(tmp_path):
    """R-H1a · N-3: 글머리 ㅇ ○ • ◦ ▪ · – * 는 굵을 때만 후보(처음 나온 차례로 아래 단계). 굵지 않으면 본문. 「※」 줄은 굵어도
    후보가 아니다."""
    body = (_p("1. 개요", bold=True) + _p("ㅇ 주요 내용", bold=True) + _p("본문입니다.") + _p("※ 참고 사항", bold=True)
            + "".join(_p(f"{b} 점 하나") for b in "ㅇ○•◦▪·–*")
            + _p("2. 현황", bold=True) + _p("○ 세부", bold=True) + _p("본문입니다."))
    r = read_docx(_repack(tmp_path, body))
    assert _outline(r) == [(1, "1. 개요"), (2, "ㅇ 주요 내용"), (1, "2. 현황"), (3, "○ 세부")]
    assert "· ※ 참고 사항" in r.skeleton.splitlines()


def test_unbold_bullets_are_body_and_never_the_first_numbered_form(tmp_path):
    """N-3(재검토 E1 · E3): 번호 없는 굵은 줄로 절을 나눈 문서에서 굵지 않은 글머리 줄은 본문 — 절 제목이 표지가 되지 않는다."""
    body = (_p("현황", bold=True) + _p("ㅇ 기초 타설 완료") + _p("- 세부 내용입니다") + _p("ㅇ 골조 착수 예정")
            + _p("계획", bold=True) + _p("ㅇ 내달 골조 진행") + _p("공정률 45%") + _p("* 출처: 공무팀 집계"))
    r = read_docx(_repack(tmp_path, body))
    assert _outline(r) == [(1, "현황"), (1, "계획")] and r.counts["cover_lines"] == 0
    assert "· ㅇ 기초 타설 완료" in r.skeleton and "· ㅇ 내달 골조 진행" in r.skeleton
    body = _p("현황", bold=True) + _p("ㅇ 굵은 글머리", bold=True) + _p("본문입니다.")
    r = read_docx(_repack(tmp_path, body, name="b.docx"))
    assert _outline(r) == [(1, "현황"), (1, "ㅇ 굵은 글머리")]  # 굵은 글머리는 R-H7 의 「첫 번호 꼴」이 아니다 — 「현황」 은 표지가 아님


def test_toc_lines_compare_with_their_leading_form(tmp_path):
    """N-1(재검토 A2): 손으로 친 「목 차」 + Word 목차 필드 + Heading1 「1. 개요」 … Heading2 「2.1 개요」 — 앞 꼴을 남기고 견주므로
    「1. 개요」 는 목차 줄이 아니라 1단계 절, 그 표도 절의 표다."""
    field = ('<w:sdt><w:sdtPr><w:docPartObj><w:docPartGallery w:val="Table of Contents"/></w:docPartObj></w:sdtPr>'
             f"<w:sdtContent>{_p('개요 3')}{_p('현황 5')}</w:sdtContent></w:sdt>")
    table = "<w:tbl><w:tr>" + _tc("구분") + _tc("금액") + "</w:tr><w:tr>" + _tc("가") + _tc("1") + "</w:tr></w:tbl>"
    body = (_p("목 차", bold=True) + field + _p("1. 개요", style="Heading1") + _p("본문입니다.") + table
            + _p("2. 현황", style="Heading1") + _p("2.1 개요", style="Heading2") + _p("본문입니다."))
    r = read_docx(_repack(tmp_path, body))
    assert _outline(r) == [("목차", "목 차"), (1, "1. 개요"), (1, "2. 현황"), (2, "2.1 개요")]
    assert "| 구분 | 금액 |" in r.skeleton.splitlines() and r.counts["cover_tables"] == 0


def test_many_toc_heads_are_counted_in_one_pass(tmp_path, monkeypatch):
    """N-2: 「목차」 줄 200개와 끊는 줄을 엇갈려 넣은 작은 입력(약 25KB) — 목차 셈은 한 번만 걷는다(후보마다 글 한 번), 1초 안."""
    body = "".join(_p("목차", bold=True) + _p(f"끊는 줄 {n}번", bold=True) for n in range(200))
    path = _repack(tmp_path, body)
    calls = []
    real = docx_reader._toc_key
    monkeypatch.setattr(docx_reader, "_toc_key", lambda t: calls.append(1) or real(t))

    def stop(*_):
        raise TimeoutError("목차 셈이 5초를 넘었습니다")

    old = signal.signal(signal.SIGALRM, stop)
    signal.alarm(5)
    try:
        started = time.perf_counter()
        r = read_docx(path)
        took = time.perf_counter() - started
    finally:
        signal.alarm(0)
        signal.signal(signal.SIGALRM, old)
    assert took < 1 and len(calls) == 400
    assert r.counts["toc_lines"] == 200 and r.counts["headings"] == 200


def test_long_runs_of_spaces_or_dots_in_a_heading_stay_linear(tmp_path):
    """N-6: 제목 스타일 문단(길이 제한 없음) 안의 빈칸 5,000개 · 점줄 5,000자 — 목차 대조 글의 끝 떼기가 되돌아가지 않아
    1초 안(5초 SIGALRM). 입력 약 10KB."""
    body = (_p("가" + " " * 5000 + "나", style="Heading1") + _p("다" + ". " * 2500 + "라", style="Heading1")
            + _p("목차 머리 뒤 줄 ······ 12", style="Heading1"))

    def stop(*_):
        raise TimeoutError("목차 대조 글 만들기가 5초를 넘었습니다")

    old = signal.signal(signal.SIGALRM, stop)
    signal.alarm(5)
    try:
        started = time.perf_counter()
        r = read_docx(_repack(tmp_path, body))
        took = time.perf_counter() - started
    finally:
        signal.alarm(0)
        signal.signal(signal.SIGALRM, old)
    assert took < 1 and r.counts["headings"] == 3
    assert docx_reader._toc_key("1. 개요 ··········· 3") == "1.개요" and docx_reader._toc_key("2. 현황\t15 ") == "2.현황"


def test_cover_tables_keep_their_column_line(tmp_path):
    """N-4 · R-A2: 표지 줄 아래의 표(결재란 · 요약 표)도 열 줄이 뼈대에 남는다 — 「(표지) | … |」 로, 표지 줄 바로 아래."""
    body = (_p("요약", bold=True) + "<w:tbl><w:tr>" + _tc("구분") + _tc("계획") + _tc("실적") + "</w:tr></w:tbl>"
            + _p("1. 개요", bold=True) + _p("본문입니다."))
    r = read_docx(_repack(tmp_path, body))
    assert r.skeleton.splitlines()[:4] == ["(표지) 요약", "(표지) | 구분 | 계획 | 실적 |", "(줄 0개)", "# 1. 개요"]
    assert r.counts["cover_tables"] == 1


def test_heading_styles_in_bigger_tables_keep_the_table(tmp_path):
    """N-5: 1×1 이 아닌 표는 칸 안에 제목 스타일이 있어도 표로 둔다(열 줄 남김) — 알림에 그 수."""
    head = "".join(f"<w:tc><w:tcPr/>{_p(t, style='Heading2')}</w:tc>" for t in ("구분", "계획", "실적"))
    table = f"<w:tbl><w:tr>{head}</w:tr><w:tr>" + _tc("토목") + _tc("10") + _tc("12") + "</w:tr></w:tbl>"
    r = read_docx(_repack(tmp_path, _p("1. 공정 현황", style="Heading1") + table))
    assert _outline(r) == [(1, "1. 공정 현황")] and "| 구분 | 계획 | 실적 |" in r.skeleton.splitlines()
    assert r.counts["styled_in_tables"] == 3 and "표 안에 제목 스타일 3곳이 있어 표로 읽었습니다" in r.notes


def test_one_cell_box_keeps_bold_and_numbered_lines_as_body(tmp_path):
    """m-1(R-H8 둘째 문장): 상자(1×1 표) 안의 굵은 줄 · 번호 줄은 제목 후보가 아니다 — 제목 스타일 문단만."""
    body = _box(_p("1. 개요", style="Heading1"), _p("참고", bold=True), _p("가. 세부", bold=True)) + _p("본문입니다.")
    r = read_docx(_repack(tmp_path, body))
    assert _outline(r) == [(1, "1. 개요")] and r.skeleton.splitlines()[1:3] == ["· 참고", "· 가. 세부"]


def test_list_and_toc_lines_do_not_rank_forms(tmp_path):
    """m-2: 목록 · 목차 줄은 꼴 차례 셈에 들지 않는다 — 앞에 「가.」 목록 · 목차 줄이 있어도 「1.」 이 1단계, 「가.」 는 2단계."""
    body = (_p("가. 하나") + _p("나. 둘") + _p("다. 셋") + _p("1. 서론", bold=True) + _p("본문입니다.")
            + _p("가. 배경", bold=True) + _p("본문입니다."))
    r = read_docx(_repack(tmp_path, body))
    assert _outline(r) == [(None, "가. 하나"), (None, "나. 둘"), (None, "다. 셋"), (1, "1. 서론"), (2, "가. 배경")]
    body = (_p("목 차", bold=True) + _p("가. 배경 ······ 3") + _p("1. 서론", bold=True) + _p("본문입니다.")
            + _p("가. 배경", bold=True) + _p("본문입니다."))
    r = read_docx(_repack(tmp_path, body, name="b.docx"))
    assert _outline(r) == [("목차", "목 차"), ("목차", "가. 배경 ······ 3"), (1, "1. 서론"), (2, "가. 배경")]


def test_unused_names_are_gone_and_unexpected_errors_are_logged(tmp_path, monkeypatch, caplog):
    """R-M1: BOLD_MARK · bold_skipped 는 없다. M-3: 뜻밖의 오류는 「손상」으로 알리되 로그에 예외를 남긴다."""
    assert not hasattr(docx_reader, "BOLD_MARK")
    assert "bold_skipped" not in read_docx(report_samples.tiny_docx(tmp_path, headings=["가"])).counts

    def boom(*_):
        raise ValueError("읽개 결함")

    monkeypatch.setattr(docx_reader, "_decide", boom)
    with caplog.at_level(logging.WARNING, logger=docx_reader.__name__), pytest.raises(DocxUnreadable):
        read_docx(report_samples.tiny_docx(tmp_path, name="t2.docx", headings=["가"]))
    assert caplog.records[-1].exc_info and caplog.records[-1].exc_info[0] is ValueError


# ── 전체 검토 뒤 고침(final-review C1 · C2 · I2 · m1 · m2): 올린 파일의 어떤 값도 걸음 수나 글 길이를 정하지 못한다 ──────────
# 입력은 모두 수 KB~수십 KB. 한도를 실제 크기로 넘기지 않는다 — 한도 상수를 작게 바꿔(monkeypatch) 걸리는 것을 본다.
def _quick(fn, what: str):
    """fn() 을 5초 SIGALRM 아래에서 부르고 (결과, 걸린 초)."""
    def stop(*_):
        raise TimeoutError(f"{what}가 5초를 넘었습니다")

    old = signal.signal(signal.SIGALRM, stop)
    signal.alarm(5)
    try:
        started = time.perf_counter()
        got = fn()
        return got, time.perf_counter() - started
    finally:
        signal.alarm(0)
        signal.signal(signal.SIGALRM, old)


def _numbering_xml(abstract: str, num: str = '<w:num w:numId="3"><w:abstractNumId w:val="7"/></w:num>') -> str:
    return (make_samples.HEAD + f'<w:numbering {make_samples.W_NS}><w:abstractNum w:abstractNumId="7">{abstract}'
            f"</w:abstractNum>{num}</w:numbering>")


def test_long_number_text_and_start_values_draw_at_most_32_characters(tmp_path):
    """C1: lvlText 는 32자에서 자르고 start · startOverride 는 0~MAX_LABEL_NUMBER 로 묶는다 — 그린 번호는 32자를 넘지 않는다.
    numbering.xml 약 5KB(lvlText 「%1」×500 · 500자리 start · 글머리 2,000자), 문단 20개씩 · 1초 안."""
    abstract = ('<w:lvl w:ilvl="0"><w:start w:val="' + "7" * 500 + '"/><w:numFmt w:val="decimal"/>'
                '<w:lvlText w:val="' + "%1" * 500 + '"/></w:lvl>'
                '<w:lvl w:ilvl="1"><w:start w:val="1"/><w:numFmt w:val="bullet"/><w:lvlText w:val="' + "•" * 2000
                + '"/></w:lvl>')
    over = ('<w:num w:numId="3"><w:abstractNumId w:val="7"/></w:num><w:num w:numId="4"><w:abstractNumId w:val="7"/>'
            '<w:lvlOverride w:ilvl="0"><w:startOverride w:val="' + "9" * 300 + '"/></w:lvlOverride></w:num>')
    body = (_p("개요", style="Heading1") + "".join(_p(f"가 {n}", ppr=_num(0)) for n in range(20))
            + "".join(_p(f"나 {n}", ppr=_num(1)) for n in range(20)) + "".join(_p(f"다 {n}", ppr=_num(0, 4)) for n in range(20)))
    path = _repack(tmp_path, body, numbering=_numbering_xml(abstract, over))
    r, took = _quick(lambda: read_docx(path), "긴 번호 글 그리기")
    assert took < 1 and all(len(ln) <= len("· ") + 32 + len(" 가 19") for ln in r.skeleton.splitlines()[1:])
    numbering = docx_reader._Numbering(ElementTree.fromstring(_numbering_xml(abstract, over)))
    assert all(len(text) <= 32 and 0 <= start <= docx_reader.MAX_LABEL_NUMBER
               for lv in numbering.levels.values() for _, text, start in lv.values())
    assert all(0 <= v <= docx_reader.MAX_LABEL_NUMBER for _, o in numbering.nums.values() for v in o.values())
    labels = [numbering.label("3", 0) for _ in range(30)] + [numbering.label("3", 1), numbering.label("4", 0)]
    assert all(len(x) <= 32 for x in labels)


def test_table_head_rows_and_grid_cells_are_capped(tmp_path, monkeypatch):
    """C2-a: 머리 줄은 3줄까지 · 격자 칸은 GRID_COLUMNS(64)개까지 — 넘는 것은 버리고 알림. 칸 한도를 4 로 바꿔 본다."""
    monkeypatch.setattr(docx_reader, "GRID_COLUMNS", 4)
    rows = "".join("<w:tr><w:trPr><w:tblHeader/></w:trPr>" + "".join(_tc(f"r{r}c{c}") for c in range(10)) + "</w:tr>"
                   for r in range(10))
    body = _p("1. 표", style="Heading1") + f"<w:tbl>{rows}</w:tbl>"
    r, took = _quick(lambda: read_docx(_repack(tmp_path, body)), "표 머리 읽기")
    lines = r.skeleton.splitlines()
    assert took < 1 and lines[1] == "| " + " | ".join(f"r0c{c} · r1c{c} · r2c{c}" for c in range(4)) + " |"
    assert lines[2] == "(줄 7개)"
    assert any(n.startswith("머리 줄이 많거나 넓은 표 1개는") for n in r.notes)


def test_style_chain_is_capped_and_walked_once_per_style(tmp_path, monkeypatch):
    """C2-b: basedOn 사슬은 STYLE_CHAIN 걸음까지, 스타일 id 마다 한 번만 걷는다. 사슬 한도를 10 으로 바꿔 본다(스타일 40개 · 약 4KB)."""
    monkeypatch.setattr(docx_reader, "STYLE_CHAIN", 10)
    chain = "".join(f'<w:style w:type="paragraph" w:styleId="s{n}"><w:name w:val="고리{n}"/><w:basedOn w:val="s{n - 1}"/>'
                    "</w:style>" for n in range(1, 40))
    styles = (make_samples.HEAD + f"<w:styles {make_samples.W_NS}>"
              '<w:style w:type="paragraph" w:styleId="s0"><w:name w:val="뿌리"/><w:pPr><w:outlineLvl w:val="0"/></w:pPr>'
              f"</w:style>{chain}</w:styles>")
    walks = []
    real = docx_reader._Styles._chain
    monkeypatch.setattr(docx_reader._Styles, "_chain", lambda self, sid: walks.append(sid) or real(self, sid))
    body = "".join(_p(f"가까운 {n}", style="s5") + _p(f"먼 {n}입니다", style="s39") for n in range(15))
    r, took = _quick(lambda: read_docx(_repack(tmp_path, body, styles=styles)), "스타일 사슬 걷기")
    assert took < 1 and len(walks) == len(set(walks)) <= 2
    assert "# 가까운 0" in r.skeleton and "· 먼 0입니다" in r.skeleton  # s39 는 10걸음 안에 단계가 없다 — 제목 아닌 본문


def test_numbering_levels_outside_0_to_8_are_not_numbered(tmp_path):
    """C2-c: 번호 단계(ilvl)는 0~8 만 — 그 밖의 lvl · lvlOverride 는 버리고, 그런 단계를 가리키는 문단은 번호 없는 문단."""
    abstract = ''.join(f'<w:lvl w:ilvl="{i}"><w:start w:val="1"/><w:numFmt w:val="decimal"/><w:lvlText w:val="%1."/></w:lvl>'
                       for i in ("0", "9", "-1", "1000000000", "1" * 40))
    over = ('<w:num w:numId="3"><w:abstractNumId w:val="7"/>' + "".join(
        f'<w:lvlOverride w:ilvl="{i}"><w:startOverride w:val="5"/></w:lvlOverride>' for i in range(30)) + "</w:num>")
    numbering = docx_reader._Numbering(ElementTree.fromstring(_numbering_xml(abstract, over)))
    assert set(numbering.levels["7"]) == {0} and set(numbering.nums["3"][1]) == set(range(9))
    assert numbering.label("3", 1000000000) == "" and numbering.label("3", 0) == "5."
    assert all(len(c) <= 9 for c in numbering.counters.values())
    body = _p("개요", style="Heading1") + _p("큰 단계 글입니다", ppr=_num(9)) + _p("음수 단계 글입니다", ppr=_num(-1))
    r = read_docx(_repack(tmp_path, body, numbering=_numbering_xml(abstract, over), name="n.docx"))
    assert r.skeleton.splitlines() == ["# 개요", "· 큰 단계 글입니다", "· 음수 단계 글입니다"]


def test_heading_levels_stop_at_nine_and_every_candidate_reaches_the_outline(tmp_path):
    """I2: 새 꼴의 단계는 9 를 넘지 않는다 — 10단계가 될 줄도 9단계 `#########` 로 남고 절 목록 초안의 items 에 든다."""
    from app.programs.reports.learn_outline import build_outline
    from app.programs.reports.schemas import MAX_HEADING_LEVEL

    styles = (make_samples.HEAD + f"<w:styles {make_samples.W_NS}>"
              '<w:style w:type="paragraph" w:styleId="H9"><w:name w:val="heading 9"/></w:style></w:styles>')
    forms = ["가. 하나", "1) 둘", "□ 셋", "(1) 넷"]
    body = _p("아홉째", style="H9") + "".join(_p(f, bold=True) + _p("본문입니다.") for f in forms)
    r = read_docx(_repack(tmp_path, body, styles=styles))
    assert MAX_HEADING_LEVEL == 9 and _outline(r) == [(9, "아홉째")] + [(9, f) for f in forms]
    assert [i.heading for i in build_outline(r.skeleton, docx=True).items] == ["아홉째", *forms]


def test_too_many_paragraphs_stop_the_reading_with_a_note(tmp_path, monkeypatch):
    """전체 상한(m2): 문단 MAX_PARAGRAPHS 개에서 멈추고 알림. 상한을 20 으로 바꿔 30문단 입력으로 본다."""
    monkeypatch.setattr(docx_reader, "MAX_PARAGRAPHS", 20)
    body = "".join(_p(f"{n}. 절 {n}", bold=True) + _p(f"본문 {n}입니다.") for n in range(1, 16))
    r, took = _quick(lambda: read_docx(_repack(tmp_path, body)), "문단 읽기")
    assert took < 1 and r.counts["headings"] == 10 and "# 10. 절 10" in r.skeleton and "11. 절 11" not in r.skeleton
    assert "문서가 커서 앞부분만 읽었습니다(문단 20개까지)" in r.notes


def test_too_many_tables_or_rows_stop_with_a_note(tmp_path, monkeypatch):
    """전체 상한: 표 MAX_TABLES 개 · 한 표의 줄 MAX_TABLE_ROWS 개. 상한을 2 · 5 로 바꿔 본다."""
    monkeypatch.setattr(docx_reader, "MAX_TABLES", 2)
    monkeypatch.setattr(docx_reader, "MAX_TABLE_ROWS", 5)
    table = "<w:tbl>" + "".join(f"<w:tr>{_tc(f'칸{n}')}{_tc('값')}</w:tr>" for n in range(12)) + "</w:tbl>"
    body = _p("1. 표들", style="Heading1") + table * 4 + _p("2. 뒤 절", style="Heading1")
    r, took = _quick(lambda: read_docx(_repack(tmp_path, body)), "표 읽기")
    assert took < 1 and r.counts["tables"] == 2 and r.skeleton.count("(줄 4개)") == 2 and "2. 뒤 절" not in r.skeleton
    assert "문서가 커서 앞부분만 읽었습니다(표 2개까지 · 한 표의 줄 5개까지)" in r.notes


def test_heading_lines_and_title_are_cut_at_200_characters(tmp_path):
    """m1: 제목 후보 한 줄 · 문서 제목은 200자에서 자르고 「…」. 입력 약 2KB."""
    long = "가" * 300
    body = _p("제" + long, style="Title") + _p("1. " + long, style="Heading1") + _p("본문입니다.")
    r = read_docx(_repack(tmp_path, body))
    assert r.title == ("제" + long)[:200] + "…" and r.skeleton.splitlines()[0] == "# " + ("1. " + long)[:200] + "…"


def test_skeleton_stops_at_its_length_limit_with_a_note(tmp_path, monkeypatch):
    """전체 상한: 뼈대 글 SKELETON_CHARS 자에서 그 줄 앞에서 멈추고 알림. 상한을 60 으로 바꿔 본다."""
    monkeypatch.setattr(docx_reader, "SKELETON_CHARS", 60)
    body = "".join(_p(f"{n}. 절 이름 {n}", style="Heading1") + _p(f"본문 {n}입니다.") for n in range(1, 11))
    r = read_docx(_repack(tmp_path, body))
    assert 0 < len(r.skeleton) <= 60 and r.skeleton.startswith("# 1. 절 이름 1\n· 본문 1입니다.")
    assert "문서가 커서 앞부분만 읽었습니다(뼈대 글 60자까지)" in r.notes


def test_toc_tail_keeps_circled_and_superscript_digits():
    """_toc_tail 은 쪽 번호(십진 숫자)만 뗀다 — ①·² 는 글이다."""
    assert docx_reader._toc_key("가. 배경 ①") == "가.배경①" and docx_reader._toc_key("면적 m²") == "면적m²"
    assert docx_reader._toc_key("1. 개요 ····· 12") == "1.개요"


# ── 둘째 고침(final-fix-rereview 1-2 · 1-3 · 4): DTD 거절 · zip 풀기 상한 · 열 이름 60자 · 잘린 뼈대 뒤의 수 ─────────────
def _replaced(path, name: str, data: bytes):
    """path 꾸러미의 name 을 data(바이트 그대로)로 바꾼 새 꾸러미."""
    out = path.with_name("re_" + path.name)
    with zipfile.ZipFile(path) as src, zipfile.ZipFile(out, "w") as z:
        for info in src.infolist():
            z.writestr(info.filename, data if info.filename == name else src.read(info.filename))
        if name not in src.namelist():
            z.writestr(name, data)
    return out


@pytest.mark.parametrize("codec", ["utf-8", "utf-8-sig", "utf-16", "utf-16-be"])
@pytest.mark.parametrize("part", ["word/document.xml", "word/styles.xml", "word/numbering.xml"])
def test_xml_parts_that_declare_a_dtd_are_refused(tmp_path, part, codec):
    """엔티티 확장 막기: document · styles · numbering 어느 것이든 DTD 가 있으면 파싱 전에 「손상」(작은 엔티티 하나 — 불어나지 않음)."""
    root = "w:document" if part == "word/document.xml" else "w:styles"
    data = (f'<?xml version="1.0" encoding="{"UTF-16" if codec.startswith("utf-16") else "UTF-8"}"?>'
            f'<!DOCTYPE {root} [<!ENTITY e "가">]><{root} {make_samples.W_NS}><w:body>{_p("&e; 개요", style="Heading1")}'
            f"</w:body></{root}>").replace("&amp;e;", "&e;").encode(codec)
    path = _replaced(_repack(tmp_path, _p("개요", style="Heading1")), part, data)
    with pytest.raises(DocxUnreadable) as e:
        _quick(lambda: read_docx(path), "DTD 거절")
    assert e.value.reason == docx_reader.BROKEN


def test_xml_parts_are_unzipped_with_a_bounded_read(tmp_path, monkeypatch):
    """zip 목록의 선언 크기를 믿지 않는다 — 부분 파일은 read(상한 + 1) 로만 푼다(한 번의 풀기 버퍼도 그만큼)."""
    path = _repack(tmp_path, _p("개요", style="Heading1"), numbering=_numbering(("decimal", "%1.")))
    sizes: list[object] = []
    real = zipfile.ZipExtFile.read
    monkeypatch.setattr(zipfile.ZipExtFile, "read", lambda self, n=-1: sizes.append(n) or real(self, n))
    r = read_docx(path)
    assert r.skeleton == "# 개요" and len(sizes) >= 3
    assert all(isinstance(n, int) and 0 < n <= extract.MAX_XML_BYTES + 1 for n in sizes)


def test_one_column_name_is_cut_at_60_characters(tmp_path):
    long = "열" * 100
    body = _p("1. 표", style="Heading1") + "<w:tbl><w:tr>" + _tc(long) + _tc("짧은 열") + "</w:tr></w:tbl>"
    r = read_docx(_repack(tmp_path, body))
    assert r.skeleton.splitlines()[1] == "| " + "열" * 60 + "… | 짧은 열 |"


def test_counts_and_notes_follow_the_cut_skeleton(tmp_path, monkeypatch):
    """뼈대가 길이 상한에서 잘리면 수 · 판단 알림은 잘린 뒤의 뼈대 기준 — 뼈대에 없는 목록 줄을 세지 않는다."""
    monkeypatch.setattr(docx_reader, "SKELETON_CHARS", len("# 개요\n· 본문입니다."))
    body = _p("개요", style="Heading1") + _p("본문입니다.") + _p("가. 하나") + _p("나. 둘") + _p("다. 셋")
    r = read_docx(_repack(tmp_path, body))
    assert r.skeleton == "# 개요\n· 본문입니다." and r.counts["lists"] == 0 and r.counts["headings"] == 1
    assert not any("번호 목록" in n for n in r.notes) and any(n.startswith("문서가 커서 앞부분만") for n in r.notes)


# ── 받은 꾸러미 막기(업로드 보강): 압축 방식 · 항목 수 · 선언 크기 합 — DocxUnreadable(500 아님) ────────────────────


@pytest.mark.parametrize("method", [zipfile.ZIP_BZIP2, zipfile.ZIP_LZMA])
@pytest.mark.parametrize("part", ["word/document.xml", "word/styles.xml", "word/numbering.xml", "word/media/a.png"])
def test_parts_not_stored_or_deflated_are_refused(tmp_path, part, method):
    """곁 파일 · 읽지 않는 그림이라도 bzip2 · LZMA 항목이 있으면 풀기 전에 문서 전체를 「손상」으로(진짜 Word 는 쓰지 않는다)."""
    path = _repack(tmp_path, _p("개요", style="Heading1"), numbering=_numbering(("decimal", "%1.")))
    data = path.read_bytes()
    if part not in zipfile.ZipFile(path).namelist():
        data = crafted_zips.rebuilt(data, extra={part: b"\x89PNG"})
    path.write_bytes(crafted_zips.rebuilt(data, {part: method}))
    with crafted_zips.within(), pytest.raises(DocxUnreadable) as e:
        read_docx(path)
    assert e.value.reason == docx_reader.BROKEN


def test_too_many_members_is_too_big(tmp_path, monkeypatch):
    path = _repack(tmp_path, _p("개요", style="Heading1"))
    with zipfile.ZipFile(path) as z:
        count = len(z.infolist())
    assert read_docx(path).skeleton == "# 개요"
    monkeypatch.setattr(extract, "MAX_MEMBERS", count - 1)
    with crafted_zips.within(), pytest.raises(DocxUnreadable) as e:
        read_docx(path)
    assert e.value.reason == docx_reader.TOO_BIG


def test_huge_declared_size_of_a_picture_is_not_refused(tmp_path):
    """읽개는 그림을 풀지 않는다 — 선언 크기가 3GiB 로 적힌 그림(실제 4바이트)이 있어도 그대로 읽는다."""
    path = _repack(tmp_path, _p("개요", style="Heading1"))
    path.write_bytes(crafted_zips.declared(crafted_zips.rebuilt(path.read_bytes(), extra={"word/media/a.png": b"\x89PNG"}),
                                           "word/media/a.png", 3 << 30))
    with crafted_zips.within():
        assert read_docx(path).skeleton == "# 개요"
