"""양식 학습용 Word 읽개(보고서 양식 학습 Task 2) — 원본 docx 를 뼈대 글로.

견본 · 정답은 Task 1(tests/fixtures/reports). 지시서의 단언 가운데 정답 파일과 다른 것은 정답 파일을 따랐다(R-A1):
제목 수 19 → 26(항목 16 + 아래 단계 10) · bold_skipped 1 → 0(R-H1: 번호 없는 굵은 짧은 줄은 늘 제목 후보, R-H3a 1단계) ·
「(굵은 글) 붙임」 → 「# 붙임 현장 사진 대지」 · 3절 머리줄 5열 → 「위 · 아래」 7열(R-T1) · 굵지 않은 번호 목록은
「· 」 본문이 아니라 「(목록) 」 줄(R-H2 · R-H4 — 싣지 않은 제목 후보는 까닭과 함께 남는다).
"""

import io
import re
import zipfile
from xml.sax.saxutils import escape

import pytest

from app.files import extract
from app.programs.reports.docx_reader import (
    BOLD_MARK,
    LIST_MARK,
    DocxRead,
    DocxUnreadable,
    read_docx,
)
from tests import report_samples
from tests.fixtures.reports import make_samples

HEADING = re.compile(r"^(#+) (.+)$")


def _outline(r: DocxRead) -> list[tuple[int | None, str]]:
    """뼈대 글의 제목 줄(# 수 = 단계)과 목록 줄(단계 없음)을 차례대로."""
    out = []
    for ln in r.skeleton.splitlines():
        if m := HEADING.match(ln):
            out.append((len(m.group(1)), m.group(2)))
        elif ln.startswith(LIST_MARK):
            out.append((None, ln.removeprefix(LIST_MARK)))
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
    assert sk.count("\n| ") == 6  # 표지 표 · 결재란은 없다, 안쪽 표의 머리줄도 없다
    assert "| 단계 | 일자 |" not in sk and "프로젝트명" not in sk


def test_what_is_not_read_is_counted_and_said():
    r = read_docx(report_samples.path("monthly"))
    assert r.counts == {"headings": 26, "lists": 4, "tables": 8, "cover_tables": 2, "nested_tables": 1, "textboxes": 1,
                        "images": 1, "bold_skipped": 0}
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
    assert r.skeleton.startswith("# 1. 금월 공정 총평\n")  # 표지(회사 이름 · 가상 안내)와 목차는 앞에 끼지 않는다
    assert make_samples.COMPANY not in r.skeleton.split("\n# ")[0]
    assert "# 붙임 현장 사진 대지" in r.skeleton.splitlines() and BOLD_MARK not in r.skeleton  # 스타일에서 물려받은 굵기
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
    assert "# Ⅲ. SPI 추이" in r.skeleton and "# 특기사항" in r.skeleton and BOLD_MARK not in r.skeleton
    assert "## 1. 상반기" in r.skeleton and "(목록) 1. 지하 골조 완료함" in r.skeleton
    assert r.title == "한빛 물류센터 신축공사 분기 공정 보고서" and r.title not in r.skeleton  # 설계 4.1 — 항목이 아니다


# ── 작은 docx ──────────────────────────────────────────────────────────────
def test_tables_only_document(tmp_path):  # Review Focus 1
    r = read_docx(report_samples.tiny_docx(tmp_path, tables=2))
    assert r.counts["headings"] == 0 and r.counts["cover_tables"] == 2 and "# " not in r.skeleton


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
