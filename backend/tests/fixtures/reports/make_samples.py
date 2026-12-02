"""양식 학습 견본 Word 둘과 정답(보고서 양식 학습 Task 1). 표준 라이브러리만 쓴다(zipfile + XML 글).

다시 만들려면: cd backend && .venv/bin/python tests/fixtures/reports/make_samples.py
  → 이 폴더에 monthly_sample.docx · quarterly_sample.docx · *.expected.json 을 쓴다.
  monthly_sample_resaved.docx 는 LibreOffice 로 다시 저장한 사본이다(만드는 법은 아래 RESAVE).

한 명세(MONTHLY · QUARTERLY 의 blocks)에서 docx 와 정답을 함께 만든다. 정답의 제목 줄마다 「어느 규칙으로
항목 / 싣지 않음(아래 단계 · 목록)인가」를 적는다(R-H1~H5). 회사 · 현장 · 사람 · 수치는 모두 가상이다.
zip 은 압축하지 않고(ZIP_STORED) 항목 시각을 고정해 어느 기계에서나 같은 바이트가 나온다.
"""

import io
import json
import struct
import zipfile
import zlib
from pathlib import Path
from typing import Literal
from xml.sax.saxutils import escape

HERE = Path(__file__).parent
STAMP = (2027, 3, 31, 0, 0, 0)
RESAVE = "soffice --headless --convert-to 'docx:MS Word 2007 XML' --outdir <폴더> monthly_sample.docx"

# 뒤 작업(Task 2)의 시험이 견본 안에서 찾는 글(R-X3)
COMPANY = "㈜가람건설"
FICTION = "모두 가상입니다"
DELETED_TEXT = "지운 글: 레미콘 수급 차질로 기초 타설을 1주 순연할 예정임(보고 철회)"   # w:del 안에만 있다
TEXTBOX_TEXT = "특기사항 글상자의 글 — 3월 누계 무재해 31일 달성, 동절기 보온 양생 점검 결과 지적 0건"  # Choice · Fallback 두 곳
HEADER_ONLY_TEXT = "문서번호 GR-HB-2703"           # 머리글에만 있다(본문 · 바닥글에 없다)
FOOTER_ONLY_TEXT = "대외비 — 발주처 보고용"           # 바닥글에만 있다
TINY_BODY = "본문 한 줄입니다."                       # tiny() 가 제목마다 붙이는 본문

NS = ('xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main" '
      'xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships" '
      'xmlns:wp="http://schemas.openxmlformats.org/drawingml/2006/wordprocessingDrawing" '
      'xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main" '
      'xmlns:pic="http://schemas.openxmlformats.org/drawingml/2006/picture" '
      'xmlns:wps="http://schemas.microsoft.com/office/word/2010/wordprocessingShape" '
      'xmlns:mc="http://schemas.openxmlformats.org/markup-compatibility/2006" '
      'xmlns:v="urn:schemas-microsoft-com:vml" xmlns:o="urn:schemas-microsoft-com:office:office"')
W_NS = 'xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"'
HEAD = '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n'
BORDERS = "".join(f'<w:{s} w:val="single" w:sz="4" w:space="0" w:color="808080"/>'
                  for s in ("top", "left", "bottom", "right", "insideH", "insideV"))
SHADE = '<w:shd w:val="clear" w:color="auto" w:fill="DCE6F2"/>'

# ── 정답의 규칙 글(R-H1~H5) ──────────────────────────────────────────────
SUB_REASON = "아래 단계라 접음 — 양식 항목은 1단계 제목만(R-H3b)"   # 싣지 않음(아래 단계)의 까닭 — 두 정답이 같은 말
LEVEL_RULE = ("level(R-H3c · R-H3e): 제목 스타일 문단은 그 스타일의 단계. 그 밖은 번호 꼴이 문서에서 처음 나온 차례 — "
              "새 꼴은 그때까지 본 제목 스타일 단계와 꼴 단계 가운데 가장 깊은 것 + 1(아무것도 없었으면 1). 자동 번호 문단의 "
              "꼴은 numbering 의 lvlText 로 센다(「%1.」 = 「N.」, 「%1.%2」 = 「N.N」) — 자동 번호 「N.」과 손 번호 「N.」은 같은 "
              "꼴. 글머리 꼴(ㅇ ○ • ◦ ▪ · – *)은 굵을 때만 후보다. 번호 없는 굵은 한 줄은 1단계(R-H3a)이고 이 셈에서 빠진다. "
              "목록(R-H2) · 목차(R-H6: 「목차 · 차례 · Contents」 머리와 그 뒤 문서 뒤쪽에 같은 글(끝의 점줄 · 쪽 번호만 뗌)로 "
              "다시 나오는 줄) · 표지(R-H7 · R-H7a: 첫 번호 꼴(글머리 꼴 제외) · 제목 스타일 제목 앞의 번호 없는 굵은 줄 가운데 "
              "바로 아래에 본문이 없는 것) 줄은 단계가 없다(null)이고 꼴 차례 셈에도 넣지 않는다. 이 단계는 초안이다(R-A2).")
R_STYLE1 = "R-H1(가) 제목 스타일 「heading 1」 → 1단계(R-H3c) → 항목"
R_STYLE2 = "R-H1(가) 제목 스타일 「heading 2」 → 2단계(R-H3c) → " + SUB_REASON
R_HAND1 = "R-H1(나)② 「{form}」 꼴 · 문단 전체 굵음(글 조각) → {why} → 1단계(R-H3c) → 항목"
R_HAND_SUB = "R-H1(나)② 「{form}」 꼴 · {bold} → 제목 후보 → {level}단계(R-H3c: 꼴이 처음 나온 차례) → " + SUB_REASON
R_BOLD1 = "R-H1(나)① 번호 없는 짧은 줄 · 문단 전체 굵음({how}) → 제목 후보 → 번호 없는 굵은 한 줄은 1단계(R-H3a) → 항목"
R_LIST = "R-H1(나)② 「{form}」 꼴 · 굵지 않음 · 같은 꼴 {n}줄이 본문·표 없이 잇달아 나옴 → 목록(R-H2) — 싣지 않음"
NOT_CANDIDATE = {  # 제목처럼 보이지만 제목 후보가 아닌 줄의 까닭(R-H1) — outline 에 남기지 않는다(R-H4)
    "period": "마침표로 끝남(R-H1 나)", "da": "「다」로 끝남(R-H1 나)", "too_long": "40자 넘음(R-H1 나)",
    "dash_not_bold": "「-」 꼴은 굵을 때만 후보(R-H1 나②)", "in_table": "표 안(R-H1 나)",
    "textbox": "글상자 글은 본문 줄(설계 4.3)",
}


# ── XML 조각 ─────────────────────────────────────────────────────────────
def _run(text: str, *, bold: bool = False, size: int | None = None, color: str | None = None) -> str:
    props = ("<w:b/>" if bold else "") + (f'<w:color w:val="{color}"/>' if color else "") + \
        (f'<w:sz w:val="{size}"/>' if size else "")
    rpr = f"<w:rPr>{props}</w:rPr>" if props else ""
    return f'<w:r>{rpr}<w:t xml:space="preserve">{escape(text)}</w:t></w:r>'


def _p(text: str = "", *, style: str | None = None, bold: bool = False, size: int | None = None,
       color: str | None = None, align: str | None = None, indent: int | None = None, before: int | None = None,
       keep: bool = False, inner: str = "") -> str:
    ppr = (f'<w:pStyle w:val="{style}"/>' if style else "") + ("<w:keepNext/>" if keep else "") + \
        (f'<w:spacing w:before="{before}" w:after="120"/>' if before is not None else "") + \
        (f'<w:ind w:left="{indent}"/>' if indent is not None else "") + (f'<w:jc w:val="{align}"/>' if align else "")
    runs = (_run(text, bold=bold, size=size, color=color) if text else "") + inner
    return f"<w:p>{f'<w:pPr>{ppr}</w:pPr>' if ppr else ''}{runs}</w:p>"


def _cell(c: str | dict, width: int, header: bool) -> str:
    """c: 글 또는 {"t": 글, "span": 가로 병합 수, "vm": "restart"|"continue", "head": 머리 칸, "inner": 안쪽 표 XML}."""
    c = {"t": c} if isinstance(c, str) else c
    header = header or c.get("head", False)
    span = c.get("span", 1)
    tcpr = f'<w:tcW w:w="{width}" w:type="dxa"/>' + (f'<w:gridSpan w:val="{span}"/>' if span > 1 else "") + \
        ({"restart": '<w:vMerge w:val="restart"/>', "continue": "<w:vMerge/>"}.get(c.get("vm"), "")) + \
        (SHADE if header else "") + '<w:vAlign w:val="center"/>'
    body = _p(c["t"], bold=header, align="center" if header else None) if c["t"] or "inner" not in c else ""
    if "inner" in c:
        body += c["inner"] + "<w:p/>"  # 표 안의 표 뒤에 빈 문단(Word 가 「복구」 없이 열게)
    return f"<w:tc><w:tcPr>{tcpr}</w:tcPr>{body or '<w:p/>'}</w:tc>"


def _table(rows: list[list], widths: list[int], *, header_rows: int = 1, align: str | None = None) -> str:
    grid = "".join(f'<w:gridCol w:w="{w}"/>' for w in widths)
    trs = []
    for n, row in enumerate(rows):
        col, tcs = 0, []
        for c in row:
            span = c.get("span", 1) if isinstance(c, dict) else 1
            tcs.append(_cell(c, sum(widths[col:col + span]), n < header_rows))
            col += span
        trpr = "<w:trPr><w:tblHeader/></w:trPr>" if n < header_rows else ""
        trs.append(f"<w:tr>{trpr}{''.join(tcs)}</w:tr>")
    jc = f'<w:jc w:val="{align}"/>' if align else ""
    return (f'<w:tbl><w:tblPr><w:tblStyle w:val="TableGrid"/><w:tblW w:w="{sum(widths)}" w:type="dxa"/>{jc}'
            f'<w:tblBorders>{BORDERS}</w:tblBorders><w:tblLayout w:type="fixed"/></w:tblPr>'
            f"<w:tblGrid>{grid}</w:tblGrid>{''.join(trs)}</w:tbl>")


def _image_paragraph() -> str:
    cx, cy = 5760000, 2880000
    return ('<w:p><w:pPr><w:jc w:val="center"/></w:pPr><w:r><w:drawing>'
            f'<wp:inline distT="0" distB="0" distL="0" distR="0"><wp:extent cx="{cx}" cy="{cy}"/>'
            '<wp:docPr id="1" name="그림 1"/><a:graphic><a:graphicData '
            'uri="http://schemas.openxmlformats.org/drawingml/2006/picture"><pic:pic><pic:nvPicPr>'
            '<pic:cNvPr id="1" name="image1.png"/><pic:cNvPicPr/></pic:nvPicPr><pic:blipFill>'
            '<a:blip r:embed="rId5"/><a:stretch><a:fillRect/></a:stretch></pic:blipFill><pic:spPr>'
            f'<a:xfrm><a:off x="0" y="0"/><a:ext cx="{cx}" cy="{cy}"/></a:xfrm>'
            '<a:prstGeom prst="rect"><a:avLst/></a:prstGeom></pic:spPr></pic:pic></a:graphicData></a:graphic>'
            "</wp:inline></w:drawing></w:r></w:p>")


def _textbox_paragraph(text: str) -> str:
    cx, cy = 5760000, 540000
    inside = f"<w:txbxContent>{_p(text, size=19)}</w:txbxContent>"
    choice = ('<mc:Choice Requires="wps"><w:drawing><wp:anchor distT="45720" distB="45720" distL="114300" '
              'distR="114300" simplePos="0" relativeHeight="251659264" behindDoc="0" locked="0" layoutInCell="1" '
              'allowOverlap="1"><wp:simplePos x="0" y="0"/><wp:positionH relativeFrom="column"><wp:posOffset>0'
              '</wp:posOffset></wp:positionH><wp:positionV relativeFrom="paragraph"><wp:posOffset>0</wp:posOffset>'
              f'</wp:positionV><wp:extent cx="{cx}" cy="{cy}"/><wp:effectExtent l="0" t="0" r="0" b="0"/>'
              '<wp:wrapTopAndBottom/><wp:docPr id="2" name="글상자 1"/><wp:cNvGraphicFramePr/><a:graphic>'
              '<a:graphicData uri="http://schemas.microsoft.com/office/word/2010/wordprocessingShape"><wps:wsp>'
              f'<wps:cNvSpPr txBox="1"/><wps:spPr><a:xfrm><a:off x="0" y="0"/><a:ext cx="{cx}" cy="{cy}"/></a:xfrm>'
              '<a:prstGeom prst="rect"><a:avLst/></a:prstGeom><a:solidFill><a:srgbClr val="FFF8E1"/></a:solidFill>'
              '<a:ln w="9525"><a:solidFill><a:srgbClr val="C58B00"/></a:solidFill></a:ln></wps:spPr>'
              f'<wps:txbx>{inside}</wps:txbx><wps:bodyPr rot="0" vert="horz" wrap="square" lIns="91440" '
              'tIns="45720" rIns="91440" bIns="45720" anchor="t"/></wps:wsp></a:graphicData></a:graphic>'
              "</wp:anchor></w:drawing></mc:Choice>")
    fallback = ('<mc:Fallback><w:pict><v:shape id="글상자1" o:spid="_x0000_s1026" '
                'style="position:absolute;margin-left:0;margin-top:0;width:453.5pt;height:42.5pt;z-index:251659264" '
                f'fillcolor="#fff8e1" strokecolor="#c58b00"><v:textbox>{inside}</v:textbox></v:shape></w:pict>'
                "</mc:Fallback>")
    return f"<w:p><w:r><mc:AlternateContent>{choice}{fallback}</mc:AlternateContent></w:r></w:p>"


def _deleted_paragraph(text: str) -> str:
    mark = '<w:del w:id="901" w:author="이한빛" w:date="2027-03-30T09:00:00Z"/>'
    return (f"<w:p><w:pPr><w:rPr>{mark}</w:rPr></w:pPr>"
            '<w:del w:id="902" w:author="이한빛" w:date="2027-03-30T09:00:00Z">'
            f'<w:r><w:delText xml:space="preserve">{escape(text)}</w:delText></w:r></w:del></w:p>')


def _toc(titles: list[str]) -> str:
    tab = '<w:tabs><w:tab w:val="right" w:leader="dot" w:pos="9630"/></w:tabs>'
    rows = []
    for n, title in enumerate(titles):
        start = ('<w:r><w:fldChar w:fldCharType="begin"/></w:r><w:r><w:instrText xml:space="preserve"> TOC \\o "1-1" '
                 '\\h \\z \\u </w:instrText></w:r><w:r><w:fldChar w:fldCharType="separate"/></w:r>') if n == 0 else ""
        end = '<w:r><w:fldChar w:fldCharType="end"/></w:r>' if n == len(titles) - 1 else ""
        rows.append(f'<w:p><w:pPr><w:pStyle w:val="TOC1"/>{tab}</w:pPr>{start}{_run(title)}<w:r><w:tab/></w:r>'
                    f"{_run(str(3 + n // 2))}{end}</w:p>")
    return ('<w:sdt><w:sdtPr><w:docPartObj><w:docPartGallery w:val="Table of Contents"/><w:docPartUnique/>'
            f'</w:docPartObj></w:sdtPr><w:sdtContent>{_p("목  차", style="TOCHeading")}{"".join(rows)}'
            "</w:sdtContent></w:sdt>")


PAGE_BREAK = '<w:p><w:r><w:br w:type="page"/></w:r></w:p>'


# ── 명세 블록: {"xml", "line"(제목 후보), "columns"(표), "cover", "nested", "textbox", "image", "nc"} ──────────
def body(*texts: str) -> list[dict]:
    return [{"xml": _p(t, indent=200)} for t in texts]


def h1(text: str, binding: str, later: str) -> dict:
    return {"xml": _p(text, style="Heading1"), "line": {
        "heading": text, "source": "style", "level": 1, "form": "N.", "bold": "style", "rule": R_STYLE1,
        "binding": binding, "binding_later": later}}


def h2(text: str) -> dict:
    return {"xml": _p(text, style="Heading2"), "line": {
        "heading": text, "source": "style", "level": 2, "form": "N.N", "bold": "style", "rule": R_STYLE2, "why": "sub"}}


def hand(text: str, form: str, binding: str, later: str, why: str) -> dict:
    """손으로 쓴 번호 + 굵은 글(본문 스타일) — 1단계 항목."""
    return {"xml": _p(text, bold=True, size=28, color="1F3864", before=360, keep=True), "line": {
        "heading": text, "source": "hand", "level": 1, "form": form, "bold": "run",
        "rule": R_HAND1.format(form=form, why=why), "binding": binding, "binding_later": later}}


def hand_sub(text: str, form: str, level: int, *, bold: bool) -> dict:
    """손 번호 · 기호 제목(아래 단계) — 뒤에 본문이 딸린다."""
    how = "굵음(R-H2 목록 가르기 대상 아님)" if bold else "굵지 않음 · 뒤에 본문이 딸림(R-H2: 목록 아님)"
    rule = R_HAND_SUB.format(form=form, bold=how, level=level)
    return {"xml": _p(text, bold=bold, indent=100, before=160, keep=True), "line": {
        "heading": text, "source": "hand", "level": level, "form": form, "bold": "run" if bold else "none",
        "rule": rule, "why": "sub"}}


def bold_line(text: str, *, by_style: bool, binding: str = "manual_input") -> dict:
    """번호 없는 굵은 한 줄 — by_style 이면 굵기를 스타일 「강조 문단」(a3)에서 물려받는다(글 조각에 w:b 없음)."""
    xml = _p(text, style="a3") if by_style else _p(text, bold=True, size=26, before=360, keep=True)
    how = "스타일 「강조 문단」에서 물려받음 — 글 조각에 w:b 없음" if by_style else "글 조각"
    return {"xml": xml, "line": {
        "heading": text, "source": "bold", "level": 1, "form": None, "bold": "style" if by_style else "run",
        "rule": R_BOLD1.format(how=how), "binding": binding, "binding_later": binding}}


def numbered_list(form: str, *lines: str) -> list[dict]:
    """굵지 않은 번호 목록(본문 속) — 셋 이상 잇달아 나와 목록(R-H2)."""
    rule = R_LIST.format(form=form, n=len(lines))
    return [{"xml": _p(t, indent=400), "line": {
        "heading": t, "source": "hand", "level": None, "form": form, "bold": "none", "rule": rule, "why": "list"}}
        for t in lines]


def not_heading(text: str, why: str, *, bold: bool = False) -> dict:
    return {"xml": _p(text, bold=bold, indent=200), "nc": {"text": text, "why": why, "rule": NOT_CANDIDATE[why]}}


def table(rows: list[list], widths: list[int], columns: list[str], *, nested: int = 0, **kw) -> dict:
    return {"xml": _table(rows, widths, **kw), "columns": columns, "nested": nested}


def cover(rows: list[list], widths: list[int], **kw) -> dict:
    return {"xml": _table(rows, widths, **kw), "cover": True}


def raw(xml: str, **flags) -> dict:
    return {"xml": xml, **flags}


# ── 월간 견본 ────────────────────────────────────────────────────────────
def _vm(t: str) -> dict:
    return {"t": t, "vm": "restart"}


def _h(t: str) -> dict:
    return {"t": t, "head": True}


CONT = {"t": "", "vm": "continue"}
_SECTION_TITLES = ["금월 공정 총평", "주요 공정 지표", "공종별 진도 현황", "금월 추진 실적", "전월 대비 변경 사항",
                   "주요 이정표 및 준공 전망", "주공정 현황", "월간 공정률 S-커브", "지연 분석 및 만회 대책",
                   "계약 조건 준수", "자원 투입 현황", "기상 현황", "익월 주요 예정 작업"]
_NESTED = _table([["단계", "일자"], ["거푸집 2개 조 추가 투입", "2027.04.05"], ["램프 슬래브 타설", "2027.04.23"],
                  ["램프 골조 완료", "2027.04.30"]], [1500, 1000])


def _monthly_front() -> list[dict]:
    return [
        raw(_p("한빛 물류센터 신축공사 월간 공정 보고서", style="Title")),
        {**cover([[_h("프로젝트명"), {"t": "한빛 물류센터 신축공사(지하 1층 · 지상 4층, 연면적 48,600㎡)", "span": 3}],
                  [_h("발주처"), "한빛물류㈜", _h("시공사"), COMPANY],
                  [_h("보고월"), "2027년 3월", _h("작성일"), "2027.03.31"],
                  [_h("작성자"), {"t": f"김가람({COMPANY} 공무팀)", "span": 3}]],
                 [1700, 3100, 1700, 3130], header_rows=0),
         "nc": {"text": "프로젝트명", "why": "in_table", "rule": NOT_CANDIDATE["in_table"]}},
        raw(_p("")),
        cover([[_vm("결재"), "담당", "검토", "승인"], [CONT, "김가람", "이한빛", "박서진"],
               [CONT, "03.31", "03.31", "03.31"]], [700, 1100, 1100, 1100], header_rows=1, align="right"),
        raw(_p(f"※ 이 보고서의 회사·현장·사람·수치는 시험용으로 지어낸 것이며 {FICTION}.", size=18, before=240)),
        raw(PAGE_BREAK),
        raw(_toc(_SECTION_TITLES)),
        raw(PAGE_BREAK),
    ]


def _monthly_1_to_4() -> list[dict]:
    pct = [["공종", "비중"], ["가설 공사", "4.0", "2.1", "38.0", "2.3", "39.2", "+1.2"],
           ["토목 공사", "18.0", "9.5", "71.0", "10.2", "73.4", "+2.4"],
           ["골조 공사", "34.0", "11.8", "28.5", "12.6", "30.1", "+1.6"],
           ["방수 공사", "5.0", "8.0", "22.0", "8.5", "23.0", "+1.0"],
           ["기계 설비", "14.0", "3.2", "6.5", "3.0", "6.1", "-0.4"],
           ["전기 설비", "12.0", "2.8", "5.9", "2.9", "6.0", "+0.1"],
           ["마감 공사", "13.0", "0.0", "0.0", "0.0", "0.0", "0.0"],
           ["합계", "100.0", "6.8", "31.5", "7.4", "32.7", "+1.2"]]
    two_row = [[_vm("공종"), _vm("비중"), {"t": "계획(%)", "span": 2}, {"t": "실적(%)", "span": 2}, _vm("편차")],
               [CONT, CONT, "금월", "누계", "금월", "누계", CONT]] + pct[1:]
    actuals = [["구분", "작업", "착수일", "완료일", "비고"],
               [_vm("토목"), "지하 외벽 되메우기", "2027.03.02", "2027.03.12", "완료"],
               [CONT, "우수 맨홀 · 관로 설치", "2027.03.08", "2027.03.19", "완료"],
               [CONT, "램프 구간 터파기", "2027.03.22", "—", "진행 60%"],
               [_vm("건축"), "지상 1층 기둥 · 벽체 타설", "2027.03.03", "2027.03.16", "완료"],
               [CONT, "지상 1층 슬래브 타설", "2027.03.17", "2027.03.26", "완료(4일 단축)"],
               [CONT, "지상 2층 거푸집 설치", "2027.03.27", "—", "진행 40%"],
               [_vm("설비"), "지하층 소화 배관 매립", "2027.03.10", "2027.03.30", "완료"],
               [CONT, "수변전실 접지 공사", "2027.03.24", "—", "진행 70%"],
               [_vm("가설"), "가설 울타리 동측 이설", "2027.03.04", "2027.03.09", "발주처 요청"],
               [CONT, "타워크레인 2호기 마스트 상승", "2027.03.25", "2027.03.25", "완료"],
               [_vm("전기"), "지하층 전선관 매립", "2027.03.02", "2027.03.27", "완료"],
               [CONT, "임시 수전 설비 증설", "2027.03.18", "2027.03.20", "완료"]]
    return [
        h1("금월 공정 총평", "summary_prose", "summary_prose"),
        *body("- 3월 누계 공정률은 실적 32.7%로 계획 31.5% 대비 1.2%p 앞섰으며, 지상 1층 골조와 지하 외벽 방수를 "
              "예정보다 4일 먼저 마쳐 전월(+0.6%p)보다 앞선 폭이 넓어졌음"),
        raw(_deleted_paragraph(DELETED_TEXT)),
        *body("- 금월 공정률은 계획 6.8% 대비 실적 7.4%로, 동절기 보온 양생 기간을 줄인 조치와 철근 선가공 물량을 "
              "늘린 효과가 컸음. 지하 골조는 2027.02.22 에 모두 마쳤고 3월은 지상 골조에 인력을 모았음",
              "- 다만 램프 구간 구조 변경 설계가 3월 4주에야 확정되어 램프 골조는 계획보다 6일 늦게 착수함 — 램프는 "
              "주공정이 아니며 여유가 12일 남아 준공에는 영향이 없음",
              "- 안전 · 품질 · 환경 분야는 무재해 31일을 이어 갔고, 콘크리트 압축 강도 시험 18회 모두 기준 강도를 "
              "넘었으며 비산 먼지 민원은 없었음"),
        not_heading("※ 준공 예정일 2027.11.30 준수 가능함.", "period", bold=True),
        *body("- 4월에는 지상 2~3층 골조와 램프 골조를 함께 진행하므로 타워크레인 사용 시간을 공종별로 나누어 쓰고, "
              "형틀목공을 2개 조 더 투입할 계획임"),
        *body("- 금월 주요 회의: 공정 회의 4회(매주 화요일) · 발주처 정례 회의 1회(03.17) · 감리단 합동 점검 1회(03.24)를 "
              "열었고, 회의에서 나온 요청 11건 가운데 9건을 처리했으며 2건(도크 위치 · 시운전 기간)은 검토 중임",
              "- 3월 기성 검사는 2027.03.29 에 받았고, 검사 결과 지적 사항 없이 청구액 전액이 인정되어 4월 10일 지급 "
              "예정임. 누계 기성률은 32.1%로 공정률과 0.6%p 차이가 남",
              "- 협력 업체 동향: 골조 협력 업체는 인원을 계획보다 5% 더 투입하고 있으며, 설비 협력 업체는 장비 반입 지연으로 "
              "인원을 일시 줄였다가 4월 2주부터 다시 늘릴 예정임"),
        *body("- 환경 관리: 세륜 시설 가동 31일, 비산 먼지 측정 4회 모두 기준 이내, 소음 측정 2회 모두 주간 기준(65dB) "
              "이내였으며, 인근 주민 민원은 3월 중 한 건도 없었음",
              "- 다음 달 핵심 과제는 ① 지상 2~3층 골조를 층당 14일로 지키는 것 ② 램프 골조를 4월 안에 마치는 것 ③ 외장 "
              "패널 도면 승인을 받는 것 세 가지이며, 주간 공정 회의에서 매주 진척을 점검함"),
        h1("주요 공정 지표", "kpi_summary", "kpi_summary"),
        *body("- 누계 공정률: 계획 31.5% · 실적 32.7% · 편차 +1.2%p(전월 편차 +0.6%p 대비 넓어짐)",
              "- 공정 성과 지수(SPI) 1.04, 원가 성과 지수(CPI) 0.99 — 공정은 앞서고 원가는 계획 수준을 유지함",
              "- 금월 투입 인원 연 4,120인 · 장비 연 386대로 계획 대비 인원 103% · 장비 97% 수준임",
              "- 금월 기성 청구액 31억 2천만 원(누계 148억 6천만 원, 계약 금액 대비 32.1%)"),
        not_heading("1) 공정률은 계약 내역 금액 가중치로 산정한다", "da"),
        *body("- 지표 산정 기준일은 2027.03.31 이며, 공정률은 내역 금액 가중, 투입 인원은 출역 일보 합계, 장비는 "
              "장비 일보의 가동 대수를 기준으로 함"),
        *body("- 공종별 SPI: 토목 1.07 · 골조 1.06 · 방수 1.05 · 기계 설비 0.94 · 전기 설비 1.02 — 기계 설비만 1.0 아래이며 "
              "장비 반입 일정이 회복되는 4월 말에는 0.98 수준으로 오를 것으로 봄",
              "- 품질 지표: 검측 합격률 97.6%(42건 중 41건 1차 합격), 재시공 0건, 자재 반입 검수 불합격 1건(단열재 두께) — "
              "불합격 자재는 즉시 반출하고 같은 날 대체품을 반입함",
              "- 안전 지표: 무재해 31일 · 안전 교육 이수 인원 연 1,180명 · 아차 사고 보고 7건 — 아차 사고는 모두 자재 낙하 "
              "위험 건으로, 인양 작업 구간 출입 통제를 강화함"),
        not_heading("주요 지표의 세부 산출 근거는 공무팀 공정 관리 대장(2027년 3월분)과 출역 일보 묶음에 따로 정리되어 있음",
                    "too_long", bold=True),
        h1("공종별 진도 현황", "wbs_table", "wbs_table"),
        *body("- 공종별 진도는 내역 금액 비중으로 가중한 값이며, 편차는 누계 실적에서 누계 계획을 뺀 값임(단위 %p)"),
        table(two_row, [1700, 1000, 1150, 1150, 1150, 1150, 1100], header_rows=2,
              columns=["공종", "비중", "계획(%) · 금월", "계획(%) · 누계", "실적(%) · 금월", "실적(%) · 누계", "편차"]),
        *body("- 토목 · 골조 · 방수가 계획보다 앞서 전체를 끌어올렸고, 기계 설비는 지하층 장비 반입이 늦어 0.4%p "
              "뒤처졌음. 마감 공사는 6월 착수 예정이라 아직 실적이 없음"),
        h2("토목 공사"),
        *body("- 지하 외벽 되메우기와 우수 관로 설치를 마쳐 토목 누계 73.4%(계획 71.0%)에 이르렀음. 남은 것은 램프 "
              "구간 터파기와 외부 포장 기층이며, 램프 터파기는 60%까지 진행함",
              "- 되메우기 다짐 시험은 12회 모두 상대 다짐도 95% 이상으로 합격했고, 우수 관로 수밀 시험도 이상 없음"),
        *body("- 4월에는 램프 구간 터파기를 마치고 흙막이 해체와 되메우기를 이어 가며, 외부 포장 기층은 골조 완료 뒤 "
              "7월에 착수할 예정임. 토목 잔여 물량은 계약 물량의 약 26.6%임"),
        h2("건축 공사"),
        *body("- 지상 1층 기둥 · 벽체 · 슬래브 타설을 마치고 지상 2층 거푸집을 40% 설치함. 슬래브 타설은 펌프카 2대를 "
              "동시에 써서 계획보다 4일 줄였음",
              "- 지하 외벽 방수는 2027.03.09 에 마쳤고, 지상층 외벽 방수는 골조가 끝나는 6월부터 이어서 진행함"),
        *body("- 지상 2층부터는 시스템 거푸집을 써서 층당 골조 기간을 16일에서 14일로 줄일 계획이며, 3월에 시스템 거푸집 "
              "시험 설치를 마치고 감리단 검측도 받았음",
              "- 철근은 공장 선가공 비율을 60%에서 80%로 높여 현장 가공 인원을 줄였고, 선가공 철근의 반입은 타설 3일 전까지로 "
              "맞추어 야적 공간 부족을 막고 있음"),
        h1("금월 추진 실적", "period_actuals", "period_actuals"),
        *body("- 3월 한 달 동안 착수하거나 마친 주요 작업을 공종별로 정리함(진행 중인 작업은 진척률을 비고에 적음)"),
        table(actuals, [1100, 3000, 1500, 1500, 2530], columns=["구분", "작업", "착수일", "완료일", "비고"]),
        *body("- 완료 작업 6건, 진행 중 작업 3건이며 진행 중인 3건은 모두 4월 2주 안에 마칠 예정임. 슬래브 타설 단축분 "
              "4일은 지상 2층 거푸집 설치에 그대로 넘겨 씀"),
        *body("- 공종별 완료 건수는 토목 2 · 건축 2 · 설비 1 · 가설 2 · 전기 2 이며, 모든 완료 작업은 감리단 검측과 "
              "발주처 확인을 거쳐 기성 물량에 반영했음",
              "- 진행 중인 램프 터파기 · 2층 거푸집 · 수변전실 접지는 4월 1~2주에 마칠 예정이고, 이 세 작업의 완료 여부는 "
              "4월 보고의 「금월 추진 실적」 첫 줄에 적을 예정임"),
    ]


def _monthly_5_to_9() -> list[dict]:
    milestones = [["마일스톤", "계획일", "전망", "비고"], ["착공", "2026.09.01", "2026.09.01(완료)", "—"],
                  ["지하 골조 완료", "2027.02.26", "2027.02.22(완료)", "4일 앞당김"],
                  ["지상 골조 완료", "2027.06.30", "2027.06.26", "4일 여유"],
                  ["외장 공사 완료", "2027.09.15", "2027.09.15", "—"], ["수전(受電)", "2027.09.30", "2027.09.30", "한전 협의 중"],
                  ["사용 승인", "2027.11.15", "2027.11.12", "—"], ["준공", "2027.11.30", "2027.11.26", "4일 여유"]]
    delays = [["작업", "귀책", "준공 영향", "조치"],
              ["램프 구간 골조", "발주처(구조 설계 변경)", "없음(여유 12일)",
               {"t": "", "inner": _p("설계 확정(03.24) 뒤 인원 보강 — 아래 일정으로 만회", size=18) + _NESTED}],
              ["기계실 장비 반입", "시공사(자재 납기)", "없음(여유 20일)", "납품처를 바꾸어 04.12 반입으로 협의 완료"],
              ["외부 비계 설치", "기상(강풍 3일)", "없음", "작업 순서를 바꾸어 내부 공종을 먼저 진행"]]
    return [
        h1("전월 대비 변경 사항", "changes_since", "changes_since"),
        *body("- 2월 보고(2027.02.28) 이후 달라진 사항을 공종 차례로 적음"),
        *numbered_list("N.", "1. 기초 타설 완료함", "2. 골조 착수함", "3. 지하 외벽 방수 완료함", "4. 가설 울타리 동측 이설함"),
        *body("- 위 넷 가운데 가설 울타리 이설은 발주처 요청(동측 진입로 확장)에 따른 것으로, 이설 비용은 설계 변경으로 "
              "정산하기로 협의함",
              "- 전월 보고에서 「검토 중」이던 램프 구조 변경은 2027.03.24 에 확정되었고, 바뀐 도면을 받아 4월 1주부터 "
              "램프 거푸집 제작에 들어감"),
        *body("- 기초 타설 완료로 지하층 전체의 구조체 공사가 끝났고, 지하층은 4월부터 설비 · 전기 공종이 본격적으로 들어가는 "
              "구간으로 바뀌었음. 지하층 작업 구역은 공종별로 나누어 동선이 겹치지 않게 함",
              "- 골조 착수에 맞추어 타워크레인 2호기의 마스트를 올렸고(03.25), 인양 계획서를 바꾸어 감리단 승인을 받았음 — "
              "1호기는 골조, 2호기는 자재 양중을 주로 맡음",
              "- 지하 외벽 방수는 시트 방수에 보호재를 덧대는 방식으로 바꾸어 되메우기 때 손상을 줄였으며, 이 변경은 "
              "같은 단가 안에서 처리되어 계약 금액에는 변동이 없음"),
        h1("주요 이정표 및 준공 전망", "milestone_table", "milestone_table"),
        *body("- 지하 골조 완료가 4일 앞당겨져 뒤따르는 이정표의 전망도 함께 당겨졌음. 준공 전망은 2027.11.26 으로 "
              "계약 준공일보다 4일 여유가 있음"),
        table(milestones, [2600, 1800, 2400, 2830], columns=["마일스톤", "계획일", "전망", "비고"]),
        *body("- 수전 일정은 한전 협의 결과에 따라 달라질 수 있어 4월 보고에서 다시 확인하기로 함"),
        *body("- 사용 승인 전망 2027.11.12 는 소방 완공 검사(10월 말)와 승강기 검사(11월 초)를 예정대로 받는다는 전제이며, "
              "두 검사의 신청 서류는 9월 중에 미리 준비하기로 함",
              "- 준공 전망을 당길 여지는 외장 공사(9월)에 있으나, 외장 패널 제작 기간이 고정되어 있어 지금은 여유 4일을 "
              "지키는 것을 목표로 함"),
        h1("주공정 현황", "critical_path", "critical_path"),
        *body("- 현재 주공정은 「지상 골조 → 외벽 방수 → 외장 공사 → 사용 승인」 순으로 이어지며, 총 여유는 4일임"),
        hand_sub("가. 골조 주공정", "가.", 3, bold=False),
        *body("- 지상 2층 거푸집이 40% 설치되어 4월 2주에 2층 슬래브를 타설할 예정이며, 층당 골조 기간을 14일로 "
              "지키면 지상 골조 완료는 2027.06.26 이 됨",
              "- 층당 기간이 하루 늘 때마다 준공 여유가 하루씩 줄어드므로, 타워크레인 사용 시간을 골조 우선으로 배정함"),
        *body("- 2층 슬래브 타설 뒤 양생 5일을 지켜야 3층 거푸집을 올릴 수 있으므로, 양생 기간에는 2층 벽체 철근과 설비 "
              "슬리브 설치를 겹쳐 진행해 층당 기간을 맞춤"),
        *body("- 주공정 여유 4일은 지하 골조를 앞당겨 얻은 것이며, 4월 이후 골조 층당 기간이 계획(14일)보다 길어지면 "
              "가장 먼저 줄어드는 값이므로 공정 회의에서 첫 항목으로 다룸"),
        hand_sub("나. 마감 주공정", "가.", 3, bold=False),
        *body("- 외벽 방수와 외장 패널 설치가 골조 완료 직후부터 이어지며, 외장 패널 제작 도면 승인이 4월 말까지 나와야 "
              "제작 기간 10주를 지킬 수 있음"),
        *body("- 외장 패널 제작사는 두 곳을 후보로 두고 4월 1주에 견본 시공을 받을 예정이며, 견본 승인이 늦어지면 마감 "
              "주공정의 여유 4일이 줄어드는 만큼 주간 공정 회의에서 따로 관리함"),
        h1("월간 공정률 S-커브", "s_curve_month", "s_curve_month"),
        raw(_image_paragraph(), image=1),
        h1("지연 분석 및 만회 대책", "delay_analysis", "delay_analysis"),
        table(delays, [1900, 2000, 1800, 3930], columns=["작업", "귀책", "준공 영향", "조치"], nested=1),
        *body("- 세 건 모두 주공정이 아니어서 준공에는 영향이 없으나, 램프 골조는 여유가 12일뿐이라 4월 진척을 매주 "
              "점검하기로 함",
              "- 귀책이 발주처인 램프 설계 변경 6일은 공기 연장 청구 대상이 아니며(준공 영향 없음), 추가 투입 비용만 "
              "설계 변경으로 정산 협의함"),
        *body("- 기계실 장비는 납품처를 바꾸면서 사양(냉동기 용량 · 소음 기준)이 같은지 감리단과 발주처 확인을 받았고, "
              "반입이 04.12 로 정해져 설비 공정은 4월 말에 계획 수준을 되찾을 전망임",
              "- 강풍으로 미뤄진 외부 비계 설치는 내부 공종을 먼저 진행해 인력 공백을 막았고, 4월 1주 안에 남은 구간 "
              "설치를 마칠 예정이라 외장 공사 착수일에는 영향이 없음"),
        *body("- 이번 달 새로 생긴 지연은 위 세 건뿐이며, 전월에 보고했던 「지하 2구역 배수 불량」은 3월 1주에 배수로를 "
              "다시 만들어 해소되었으므로 표에서 뺐음"),
    ]


def _monthly_10_to_end() -> list[dict]:
    resources = [["자원", "계획", "투입", "과부족"], ["형틀목공(인·일)", "1,250", "1,310", "+60"],
                 ["철근공(인·일)", "980", "1,020", "+40"], ["콘크리트공(인·일)", "410", "395", "-15"],
                 ["설비공(인·일)", "620", "560", "-60"], ["타워크레인(대·일)", "52", "52", "0"],
                 ["펌프카(대·일)", "18", "21", "+3"], ["굴착기(대·일)", "40", "36", "-4"],
                 ["전기공(인·일)", "540", "560", "+20"], ["방수공(인·일)", "160", "170", "+10"],
                 ["신호수 · 유도원(인·일)", "130", "130", "0"], ["덤프트럭(대·일)", "64", "58", "-6"],
                 ["고소 작업대(대·일)", "26", "26", "0"]]
    lookahead = [["작업", "착수 예정", "완료 예정", "선행 조건"],
                 ["지상 2층 슬래브 타설", "2027.04.08", "2027.04.14", "2층 거푸집 · 철근 검측"],
                 ["램프 골조", "2027.04.05", "2027.04.30", "바뀐 램프 도면 반영"],
                 ["기계실 장비 반입", "2027.04.12", "2027.04.16", "반입구 개구부 확보"],
                 ["지상 3층 거푸집 설치", "2027.04.15", "2027.04.24", "2층 슬래브 양생 5일"],
                 ["외장 패널 제작 도면 승인", "2027.04.01", "2027.04.30", "발주처 검토 회신"],
                 ["램프 흙막이 해체 · 되메우기", "2027.04.19", "2027.04.28", "램프 외벽 타설"],
                 ["지상층 소방 배관 착수", "2027.04.20", "2027.05.31", "2층 슬래브 완료"],
                 ["외부 비계 잔여 구간 설치", "2027.04.01", "2027.04.07", "강풍 예보 확인"]]
    return [
        h1("계약 조건 준수", "condition_check", "condition_check"),
        *body("- 공사 계약서와 특기 시방서의 주요 조항을 공기 · 품질 둘로 나누어 이번 달 준수 여부를 점검함"),
        h2("공기"),
        hand_sub("제3장 공사 기간", "제N장", 4, bold=False),
        *body("- 계약 준공일 2027.11.30 · 중간 이정표(지하 골조 완료 2027.02.26)를 모두 지키고 있으며, 지하 골조는 "
              "4일 먼저 마쳤음",
              "- 지체 상금 조항(일 0.05%)에 해당하는 지연은 없으며, 공기 연장 청구 사유도 이번 달에는 없음"),
        *body("- 발주처 귀책인 램프 설계 변경과 가설 울타리 이설 요청은 계약서 제3장 제14조(공기 연장)의 요건을 검토했으나 "
              "준공 영향이 없어 공기 연장은 청구하지 않고 비용 정산만 협의하기로 함"),
        h2("품질"),
        hand_sub("제5장 품질 관리", "제N장", 4, bold=False),
        *body("- 콘크리트 압축 강도 시험 18회 · 철근 인장 시험 6회 모두 합격했고, 품질 관리 계획서의 검측 요청 "
              "42건을 모두 감리단 확인 뒤 다음 공정으로 넘어갔음"),
        *body("- 특기 시방서의 동절기 콘크리트 기준(적산 온도 관리 · 보온 양생 5일)을 3월 초 4일 동안 적용했고, 관리 "
              "기록과 공시체 강도 결과를 감리단에 제출해 확인을 받았음",
              "- 품질 시험 계획 대비 실제 시험 횟수는 100%(계획 24회 · 실시 24회)이며, 외부 시험 기관 의뢰 시험 6건도 모두 "
              "기준을 만족함"),
        h1("자원 투입 현황", "resource_load", "resource_load"),
        *body("- 출역 일보와 장비 일보를 합산함. 형틀목공 · 철근공은 골조 단축을 위해 계획보다 더 투입했고, 설비공은 "
              "장비 반입이 늦어 계획보다 적게 투입했음"),
        table(resources, [3000, 2000, 2000, 2630], columns=["자원", "계획", "투입", "과부족"]),
        *body("- 4월에는 램프 골조와 지상 3층 골조가 겹쳐 형틀목공 2개 조(12명)를 더 투입할 계획이며, 설비공은 장비 "
              "반입(04.12) 뒤 계획 수준으로 돌아갈 예정임"),
        *body("- 장비 가운데 펌프카는 슬래브 동시 타설로 계획보다 3대·일 더 썼고, 굴착기 · 덤프트럭은 램프 설계 변경으로 "
              "터파기가 늦어져 계획보다 적게 썼음 — 4월에 램프 터파기를 마치면 계획 수준으로 돌아감"),
        h1("기상 현황", "weather_notes", "weather_notes"),
        *body("- 3월 강수일 6일 가운데 작업 불능일은 2일(03.14 · 03.21)이며, 강풍으로 타워크레인을 세운 날이 3일 있었음"),
        hand_sub("□ 강우 및 작업불능일", "□", 5, bold=True),
        *body("- 작업 불능일 2일은 실내 공종(지하층 설비 배관)으로 돌려 인력 공백을 줄였고, 강우 뒤 터파기 구간 배수에 "
              "양수기 3대를 추가로 돌렸음",
              "- 3월 누계 작업 불능일은 계획에 넣어 둔 우천 일수(월 3일) 안이라 공정 영향은 없음"),
        hand_sub("□ 한파 대응", "□", 5, bold=True),
        *body("- 3월 초 최저 기온이 영하로 내려간 4일 동안 슬래브 보온 양생(열풍기 · 보온 덮개)을 하였고, 적산 온도 "
              "관리 기록을 감리단에 제출함"),
        *body("- 4월에는 일교차가 커지는 시기라 타설 시간대를 오전으로 당기고, 강우 예보가 있는 날은 슬래브 타설을 피하도록 "
              "레미콘 배차를 하루 전에 확정하기로 함"),
        *body("- 기상청 중기 예보로는 4월 강수일이 평년(8일)과 비슷할 것으로 보여, 우천 대비 실내 작업 목록(설비 배관 · "
              "전선관 · 방수 보호재)을 미리 정해 두었음"),
        *body("- 3월 일별 기상 기록(기온 · 강수량 · 풍속)은 공무팀 기상 일지에 있으며, 작업 불능일 판정은 계약서의 "
              "기준(강수 10mm 이상 또는 순간 풍속 10m/s 이상)을 따랐음"),
        not_heading("- 한파 특보 발령 없음", "dash_not_bold"),
        h1("익월 주요 예정 작업", "lookahead_3w", "lookahead_3w"),
        *body("- 4월에 착수하거나 마칠 주요 작업과 그 선행 조건을 정리함(선행 조건이 풀리지 않으면 착수일이 늦어짐)"),
        table(lookahead, [2900, 1700, 1700, 3330], columns=["작업", "착수 예정", "완료 예정", "선행 조건"]),
        *body("- 선행 조건 가운데 외장 패널 도면 승인은 발주처 회신이 필요하므로, 4월 2주 공정 회의에서 회신 일정을 "
              "다시 요청할 예정임"),
        *body("- 4월 예정 작업이 계획대로 끝나면 4월 말 누계 공정률은 계획 38.7% 대비 실적 39.8% 안팎으로 전망하며, 램프 "
              "골조가 늦어지더라도 주공정에는 영향이 없어 준공 전망은 그대로임",
              "- 익월 작업 가운데 선행 조건이 가장 불확실한 것은 외장 패널 도면 승인이며, 4월 2주까지 회신이 없으면 "
              "발주처와 따로 협의해 승인 일정을 확정할 예정임"),
        hand("14. 안전·품질 특기사항", "N.", "manual_input", "manual_input", "「N.」 꼴은 heading 1 의 자동 번호(numbering lvlText 「%1.」)와 같은 꼴"),
        raw(_textbox_paragraph(TEXTBOX_TEXT), textbox=1, nc={
            "text": TEXTBOX_TEXT, "why": "textbox", "rule": NOT_CANDIDATE["textbox"]}),
        *body("- 3월 정기 안전 점검(03.18)에서 지적 사항 5건이 나와 모두 시정을 마쳤고, 추락 방지망 보강과 개구부 덮개 "
              "고정 상태를 다시 점검함",
              "- 품질 분야는 지상 1층 기둥 피복 두께 부족 1건을 타설 전에 바로잡았으며, 같은 일이 되풀이되지 않게 "
              "간격재 규격을 통일함"),
        *body("- 4월에는 고소 작업이 늘어나므로 추락 방지 특별 교육(04.03)을 하고, 작업 발판 · 안전 난간 설치 상태를 매일 "
              "작업 전에 확인하는 점검표를 운영할 예정임"),
        *body("- 품질 분야 4월 중점: 시스템 거푸집 첫 적용 층(2층)의 수직도 · 수평도 검측을 강화하고, 슬래브 타설 전 "
              "설비 슬리브 위치를 설비 · 전기 담당이 함께 확인하는 합동 검측을 도입함"),
        hand("15. 발주처 요청사항", "N.", "manual_input", "manual_input", "「N.」 꼴은 heading 1 의 자동 번호(numbering lvlText 「%1.」)와 같은 꼴"),
        *body("- 발주처는 물류 동선 검토를 위해 1층 하역장 도크 위치 변경안을 4월 15일까지 검토해 달라고 요청함",
              "- 또한 준공 전 시운전 기간을 2주에서 3주로 늘릴 수 있는지 공정 영향 검토를 요청하여, 4월 보고에 "
              "검토 결과를 싣기로 함"),
        *body("- 그 밖에 발주처는 현장 사진을 주 1회 공유해 달라고 요청하여, 3월 4주부터 매주 금요일에 공정 사진 묶음을 "
              "공유 폴더에 올리고 있음"),
        *body("- 발주처 요청 처리 현황: 3월 접수 5건 중 완료 3건(울타리 이설 · 사진 공유 · 출입 동선 표지), 검토 중 2건"
              "(도크 위치 · 시운전 기간) — 검토 중인 2건은 4월 보고에 결과를 실음"),
        *body("- 도크 위치 변경안은 구조 영향(1층 보 · 기둥 위치)과 외장 패널 분할에 걸쳐 있어, 구조 설계사 검토를 거쳐 "
              "4월 15일까지 공사비 · 공기 영향을 함께 회신할 예정임",
              "- 시운전 기간 연장(2주 → 3주)은 사용 승인 뒤 준공 전까지의 기간을 쓰는 안과 설비 공정을 1주 당기는 안을 "
              "함께 검토하고 있으며, 두 안 모두 준공일 변경 없이 가능한지 4월 보고에서 밝힘"),
        bold_line("붙임 현장 사진 대지", by_style=True),
        *body("- 현장 사진 8매(지하 외벽 방수 · 지상 1층 슬래브 타설 · 램프 터파기 · 가설 울타리 이설 전후)는 별도 "
              "사진 대지로 첨부함"),
        *body("- 사진 1: 지하 외벽 방수 완료(2027.03.09) — 시트 방수 위 보호재 설치 상태, 동측 외벽 전경",
              "- 사진 2: 지상 1층 슬래브 타설(2027.03.26) — 펌프카 2대 동시 타설, 타설 순서는 서측에서 동측으로",
              "- 사진 3: 램프 구간 터파기(2027.03.29) — 흙막이 벽체와 버팀보 설치 상태, 진척 60%",
              "- 사진 4 · 5: 가설 울타리 동측 이설 전후(2027.03.04 · 03.09) — 진입로 확장 구간 폭 6m 확보",
              "- 사진 6: 타워크레인 2호기 마스트 상승(2027.03.25) — 상승 뒤 정격 하중 시험 완료",
              "- 사진 7 · 8: 동절기 보온 양생(2027.03.03 · 03.05) — 열풍기 배치와 보온 덮개 설치, 적산 온도 측정 위치"),
    ]


MONTHLY: dict = {
    "name": "monthly", "title": "한빛 물류센터 신축공사 월간 공정 보고서", "title_rule": "스타일 「Title」 문단(설계 4.1)",
    "cadence": "monthly", "tone": "개조식 (~함 · ~완료)", "date_format": "YYYY.MM.DD",
    "strings": {"deleted": DELETED_TEXT, "textbox": TEXTBOX_TEXT, "header_only": HEADER_ONLY_TEXT,
                "footer_only": FOOTER_ONLY_TEXT, "company": COMPANY, "fiction": FICTION},
    "blocks": _monthly_front() + _monthly_1_to_4() + _monthly_5_to_9() + _monthly_10_to_end(),
    "header": True, "image": True, "numbering": True,
}


# ── 분기 견본(제목 스타일이 하나도 없다) ─────────────────────────────────────
def _quarterly_blocks() -> list[dict]:
    roman = "「Ⅰ.」 꼴이 문서에서 처음 나온 꼴"  # 1단계
    scenarios = [["안", "예상 준공", "차이", "상태"], ["A안(현행 유지)", "2027.11.26", "-4일", "권장"],
                 ["B안(램프 야간 작업)", "2027.11.21", "-9일", "검토"], ["C안(마감 선행 착수)", "2027.11.19", "-11일", "보류"]]
    return [
        raw(_p("한빛 물류센터 신축공사 분기 공정 보고서", bold=True, size=32, align="center")),
        *body(f"- 보고 기간 2027.01.01 ~ 2027.03.31 · 시공 {COMPANY} · 발주 한빛물류㈜ · 작성 김가람(공무팀)"),
        raw(_p(f"※ 이 보고서의 회사·현장·사람·수치는 시험용으로 지어낸 것이며 {FICTION}.", size=18)),
        hand("Ⅰ. 분기 경영 요약", "Ⅰ.", "summary_prose", "summary_prose", roman),
        *body("- 1분기 누계 공정률은 실적 32.7%로 계획 31.5% 대비 1.2%p 앞서며, 지하 골조를 4일 먼저 마쳐 준공 전망이 "
              "2027.11.26 으로 당겨졌음",
              "- 원가는 계획 수준(CPI 0.99)이며, 램프 구조 변경 설계가 늦게 확정된 것 말고는 큰 위험 요인이 없음"),
        hand("Ⅱ. 분기 핵심 성과", "Ⅰ.", "kpi_summary", "kpi_summary", roman),
        *body("- 분기 동안 마친 큰 작업은 아래 셋이며, 모두 계획일보다 먼저 끝났음"),
        *numbered_list("N.", "1. 지하 골조 완료함", "2. 지하 외벽 방수 완료함", "3. 지상 1층 골조 완료함"),
        *body("- 세 작업을 앞당긴 덕에 분기 공정률 편차가 1월 +0.2%p 에서 3월 +1.2%p 로 넓어졌음"),
        hand("Ⅲ. SPI 추이", "Ⅰ.", "spi_trend", "spi_trend", roman),
        *body("- 공정 성과 지수(SPI)는 1월 0.98 · 2월 1.01 · 3월 1.04 로 분기 동안 꾸준히 올랐으며, 3월 들어 처음으로 "
              "1.03 을 넘었음"),
        not_heading("※ 수치는 2027.03.31 기준임.", "period", bold=True),
        hand("Ⅳ. 주요 이정표", "Ⅰ.", "milestone_table", "milestone_table", roman),
        *body("- 올해 남은 이정표를 상반기와 하반기로 나누어 전망을 적음"),
        hand_sub("1. 상반기", "N.", 2, bold=True),
        *body("- 지상 골조 완료 2027.06.26 전망(계획 06.30) — 램프 골조를 4월 안에 마치는 것이 전제 조건임"),
        hand_sub("2. 하반기", "N.", 2, bold=True),
        *body("- 외장 공사 완료 09.15 · 수전 09.30 · 사용 승인 11.12 · 준공 11.26 전망으로, 계약 준공일보다 4일 여유가 있음"),
        hand("Ⅴ. 만회 시나리오 비교", "Ⅰ.", "scenario_compare", "scenario_compare", roman),
        *body("- 램프 지연이 커질 때를 대비해 만회안 셋을 비교함(예상 준공은 공정 모델로 계산한 값)"),
        table(scenarios, [3000, 2200, 1600, 2830], columns=["안", "예상 준공", "차이", "상태"]),
        *body("- 지금은 A안(현행 유지)으로도 계약 준공을 지킬 수 있어 A안을 권장하며, 램프 여유가 5일 아래로 줄면 B안을 "
              "다시 검토함"),
        bold_line("특기사항", by_style=False),
        *body("- 분기 동안 무재해를 이어 갔으며, 발주처 요청인 하역장 도크 위치 변경 검토를 2분기 첫 달에 마칠 예정임"),
    ]


QUARTERLY: dict = {
    "name": "quarterly", "title": "한빛 물류센터 신축공사 분기 공정 보고서",
    "title_rule": "첫 제목 줄 · 번호 없음 · 「보고서」로 끝남(설계 4.1)",
    "cadence": "quarterly", "tone": "개조식 (~함 · ~완료)", "date_format": "YYYY.MM.DD",
    "strings": {"company": COMPANY, "fiction": FICTION},
    "blocks": _quarterly_blocks(), "header": False, "image": False, "numbering": False,
}
SPECS = {"monthly": MONTHLY, "quarterly": QUARTERLY}


# ── 그 밖의 부품: 스타일 · 번호 · 머리글 · 바닥글 · 그림 ─────────────────────────────
def _styles(names: dict[str, str], *, numbered: bool, headings: bool = True) -> str:
    """headings=False 면 제목 · 목차 스타일을 정의하지 않는다(제목 스타일이 하나도 없는 문서)."""
    num1 = '<w:numPr><w:ilvl w:val="0"/><w:numId w:val="1"/></w:numPr>' if numbered else ""
    num2 = '<w:numPr><w:ilvl w:val="1"/><w:numId w:val="1"/></w:numPr>' if numbered else ""
    lvl1 = '<w:outlineLvl w:val="0"/>' if numbered else ""
    lvl2 = '<w:outlineLvl w:val="1"/>' if numbered else ""

    def style(sid: str, ppr: str, rpr: str, *, extra: str = "") -> str:
        based = "" if sid == "Normal" else '<w:basedOn w:val="Normal"/>'
        return (f'<w:style w:type="paragraph" w:styleId="{sid}"{extra}><w:name w:val="{names.get(sid, sid)}"/>'
                f"{based}<w:qFormat/><w:pPr>{ppr}</w:pPr><w:rPr>{rpr}</w:rPr></w:style>")

    table_style = (f'<w:style w:type="table" w:styleId="TableGrid"><w:name w:val="{names.get("TableGrid")}"/>'
                   f"<w:tblPr><w:tblBorders>{BORDERS}</w:tblBorders></w:tblPr></w:style>")
    return (HEAD + f"<w:styles {W_NS}><w:docDefaults><w:rPrDefault><w:rPr>"
            '<w:rFonts w:ascii="Malgun Gothic" w:eastAsia="맑은 고딕" w:hAnsi="Malgun Gothic" w:cs="Malgun Gothic"/>'
            '<w:sz w:val="20"/><w:lang w:val="ko-KR" w:eastAsia="ko-KR"/></w:rPr></w:rPrDefault><w:pPrDefault><w:pPr>'
            '<w:spacing w:after="100" w:line="300" w:lineRule="auto"/></w:pPr></w:pPrDefault></w:docDefaults>'
            + style("Normal", "", "", extra=' w:default="1"')
            + (style("Title", '<w:spacing w:before="1200" w:after="600"/><w:jc w:val="center"/>',
                    '<w:b/><w:sz w:val="40"/>')
            + style("Heading1", f'<w:keepNext/>{num1}<w:spacing w:before="360" w:after="120"/>{lvl1}',
                    '<w:b/><w:color w:val="1F3864"/><w:sz w:val="28"/>')
            + style("Heading2", f'<w:keepNext/>{num2}<w:spacing w:before="200" w:after="80"/>{lvl2}',
                    '<w:b/><w:sz w:val="24"/>')
            + style("TOC1", '<w:spacing w:after="60"/>', "")
            + style("TOCHeading", '<w:spacing w:after="240"/><w:jc w:val="center"/>', '<w:b/><w:sz w:val="32"/>')
            + style("a3", '<w:keepNext/><w:spacing w:before="360" w:after="120"/>', '<w:b/><w:sz w:val="28"/>',
                    extra=' w:customStyle="1"') if headings else "")
            + table_style + "</w:styles>")


STYLE_NAMES = {"Normal": "Normal", "Title": "Title", "Heading1": "heading 1", "Heading2": "heading 2",
               "TOC1": "toc 1", "TOCHeading": "TOC Heading", "a3": "강조 문단", "TableGrid": "Table Grid"}

NUMBERING = (HEAD + f"<w:numbering {W_NS}><w:abstractNum w:abstractNumId=\"0\"><w:multiLevelType w:val=\"multilevel\"/>"
             '<w:lvl w:ilvl="0"><w:start w:val="1"/><w:numFmt w:val="decimal"/><w:pStyle w:val="Heading1"/>'
             '<w:lvlText w:val="%1."/><w:lvlJc w:val="left"/><w:pPr><w:ind w:left="425" w:hanging="425"/></w:pPr></w:lvl>'
             '<w:lvl w:ilvl="1"><w:start w:val="1"/><w:numFmt w:val="decimal"/><w:pStyle w:val="Heading2"/>'
             '<w:lvlText w:val="%1.%2"/><w:lvlJc w:val="left"/><w:pPr><w:ind w:left="567" w:hanging="567"/></w:pPr>'
             '</w:lvl></w:abstractNum><w:num w:numId="1"><w:abstractNumId w:val="0"/></w:num></w:numbering>')

HEADER = (HEAD + f'<w:hdr {W_NS}><w:p><w:pPr><w:pBdr><w:bottom w:val="single" w:sz="4" w:space="1" w:color="808080"/>'
          '</w:pBdr><w:tabs><w:tab w:val="right" w:pos="9630"/></w:tabs></w:pPr>'
          + _run(f"{COMPANY} · 한빛 물류센터 신축공사 현장", size=16) + "<w:r><w:tab/></w:r>"
          + _run(HEADER_ONLY_TEXT, size=16) + "</w:p></w:hdr>")
FOOTER = (HEAD + f'<w:ftr {W_NS}><w:p><w:pPr><w:jc w:val="center"/></w:pPr>{_run("- ", size=16)}'
          f'<w:fldSimple w:instr=" PAGE ">{_run("1", size=16)}</w:fldSimple>{_run(" -", size=16)}</w:p>'
          f'<w:p><w:pPr><w:jc w:val="right"/></w:pPr>{_run(FOOTER_ONLY_TEXT, size=14, color="808080")}</w:p></w:ftr>')


def _zlib_stored(data: bytes) -> bytes:
    """압축하지 않은 zlib 흐름(stored 블록) — zlib 판에 상관없이 같은 바이트."""
    out = b"\x78\x01"
    for i in range(0, len(data), 65535):
        part = data[i:i + 65535]
        out += bytes([1 if i + 65535 >= len(data) else 0]) + struct.pack("<HH", len(part), len(part) ^ 0xFFFF) + part
    return out + struct.pack(">I", zlib.adler32(data))


def s_curve_png() -> bytes:
    """월간 공정률 S-커브 그림(480×240, 정수 셈만): 계획(파랑) · 실적(빨강, 3월까지) · 보고월 세로선."""
    w, h, left, right, top, bottom = 480, 240, 30, 470, 12, 222
    plan = [0, 15, 45, 95, 160, 245, 315, 400, 495, 590, 690, 790, 880, 950, 1000]  # 2026.09 ~ 2027.11, 0.1% 단위
    actual = [0, 15, 48, 100, 168, 253, 327]
    px = [[0] * w for _ in range(h)]
    step = (right - left) // (len(plan) - 1)
    for k in range(len(plan)):
        for y in range(top, bottom + 1):
            px[y][left + k * step] = 1
    for v in range(0, 1001, 200):
        y = bottom - (bottom - top) * v // 1000
        for x in range(left, right + 1):
            px[y][x] = 2 if v == 0 else 1
    for y in range(top, bottom + 1):
        px[y][left] = 2
        if y % 6 < 3:
            px[y][left + 6 * step] = 2

    def line(values: list[int], color: int) -> None:
        prev = None
        for x in range(left, left + (len(values) - 1) * step + 1):
            k, r = divmod(x - left, step)
            v = values[k] if r == 0 else values[k] + (values[k + 1] - values[k]) * r // step
            y = bottom - (bottom - top) * v // 1000
            for yy in range(min(y, prev if prev is not None else y), max(y, prev if prev is not None else y) + 1):
                px[yy][x] = color
                px[min(yy + 1, h - 1)][x] = color
            prev = y

    line(plan, 3)
    line(actual, 4)
    raw_rows = b"".join(b"\x00" + bytes(row) for row in px)
    palette = bytes([255, 255, 255, 225, 225, 225, 90, 90, 90, 31, 78, 160, 200, 40, 40])

    def chunk(kind: bytes, data: bytes) -> bytes:
        return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data))

    return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", w, h, 8, 3, 0, 0, 0))
            + chunk(b"PLTE", palette) + chunk(b"IDAT", _zlib_stored(raw_rows)) + chunk(b"IEND", b""))


# ── 꾸러미(docx) ─────────────────────────────────────────────────────────
def _package(document: str, styles: str, *, numbering: bool = False, header: bool = False,
             image: bool = False) -> bytes:
    over = [("/word/document.xml", "wordprocessingml.document.main"), ("/word/styles.xml", "wordprocessingml.styles")]
    rels = [("rId1", "styles", "styles.xml")]
    parts = [("word/styles.xml", styles)]
    if numbering:
        over.append(("/word/numbering.xml", "wordprocessingml.numbering"))
        rels.append(("rId2", "numbering", "numbering.xml"))
        parts.append(("word/numbering.xml", NUMBERING))
    if header:
        over += [("/word/header1.xml", "wordprocessingml.header"), ("/word/footer1.xml", "wordprocessingml.footer")]
        rels += [("rId3", "header", "header1.xml"), ("rId4", "footer", "footer1.xml")]
        parts += [("word/header1.xml", HEADER), ("word/footer1.xml", FOOTER)]
    if image:
        rels.append(("rId5", "image", "media/image1.png"))
    types = (HEAD + '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
             '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
             '<Default Extension="xml" ContentType="application/xml"/><Default Extension="png" ContentType="image/png"/>'
             + "".join(f'<Override PartName="{p}" ContentType="application/vnd.openxmlformats-officedocument.{t}+xml"/>'
                       for p, t in over) + "</Types>")
    root_rels = (HEAD + '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
                 '<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/'
                 'officeDocument" Target="word/document.xml"/></Relationships>')
    doc_rels = (HEAD + '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
                + "".join(f'<Relationship Id="{i}" Type="http://schemas.openxmlformats.org/officeDocument/2006/'
                          f'relationships/{t}" Target="{target}"/>' for i, t, target in rels) + "</Relationships>")
    members = [("[Content_Types].xml", types), ("_rels/.rels", root_rels), ("word/document.xml", document),
               ("word/_rels/document.xml.rels", doc_rels), *parts]
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_STORED) as z:
        for name, text in members:
            z.writestr(_info(name), text.encode("utf-8"))
        if image:
            z.writestr(_info("word/media/image1.png"), s_curve_png())
    return buf.getvalue()


def _info(name: str) -> zipfile.ZipInfo:
    info = zipfile.ZipInfo(name, STAMP)
    info.create_system, info.external_attr = 3, 0o644 << 16
    return info


def _document(blocks_xml: str, *, header: bool) -> str:
    refs = ('<w:headerReference w:type="default" r:id="rId3"/><w:footerReference w:type="default" r:id="rId4"/>'
            if header else "")
    sect = (f'<w:sectPr>{refs}<w:pgSz w:w="11906" w:h="16838"/><w:pgMar w:top="1418" w:right="1134" w:bottom="1418" '
            'w:left="1134" w:header="567" w:footer="567" w:gutter="0"/></w:sectPr>')
    return HEAD + f"<w:document {NS}><w:body>{blocks_xml}{sect}</w:body></w:document>"


def build(name: Literal["monthly", "quarterly"]) -> bytes:
    spec = SPECS[name]
    xml = _document("".join(b["xml"] for b in spec["blocks"]), header=spec["header"])
    styles = _styles(STYLE_NAMES, numbered=spec["numbering"], headings=spec["header"])
    return _package(xml, styles, numbering=spec["numbering"],
                    header=spec["header"], image=spec["image"])


def tiny(*, title: str | None = None, headings: list[str] | tuple[str, ...] = (), tables: int = 0,
         style_names: dict[str, str] | None = None) -> bytes:
    """다른 시험이 쓰는 작은 docx(R-X3): [Title 문단] → 표 tables 개(2×2, 첫 제목 앞이라 표지 표) →
    제목마다 「Heading1」 문단 + 본문 TINY_BODY. 자동 번호 · outlineLvl · 머리글이 없다 — 제목은 스타일 이름으로만
    알아본다. style_names 는 스타일 id → 이름(기본 Title→「Title」, Heading1→「heading 1」)."""
    names = {**STYLE_NAMES, **(style_names or {})}
    parts = [_p(title, style="Title")] if title else []
    parts += [_table([["항목", "내용"], [f"표 {n}", "가상 자료"]], [2000, 4000]) for n in range(1, tables + 1)]
    for heading in headings:
        parts += [_p(heading, style="Heading1"), _p(TINY_BODY)]
    return _package(_document("".join(parts), header=False), _styles(names, numbered=False))


# ── 정답 ─────────────────────────────────────────────────────────────────
def summary_of(coverage: dict) -> str:
    """「절 15/15 · 표 열 6/6 · 순서 일치 · 싣지 않음 5」 꼴(coverage 칸: Task 3·4 의 LearnCoverage 와 같은 이름)."""
    return (f"절 {coverage['captured']}/{coverage['headings_total']} · 표 열 {coverage['tables_with_columns']}/"
            f"{coverage['tables_total']} · 순서 {'일치' if coverage['order_kept'] else '다름'} · 싣지 않음 "
            f"{coverage['dropped']}")


def _numbered(line: dict, counter: list[int]) -> str:
    """제목 스타일 줄에 자동 번호를 붙인다(뼈대 글과 같은 꼴 「1.」 · 「3.1」)."""
    if line["source"] != "style":
        return line["heading"]
    if line["level"] == 1:
        counter[0], counter[1] = counter[0] + 1, 0
        return f"{counter[0]}. {line['heading']}"
    counter[1] += 1
    return f"{counter[0]}.{counter[1]} {line['heading']}"


def expected(name: Literal["monthly", "quarterly"]) -> dict:
    spec, blocks = SPECS[name], SPECS[name]["blocks"]
    sections, dropped, counter = [], [], [0, 0]
    for i, b in enumerate(blocks):
        if "line" not in b:
            continue
        entry = {**b["line"], "order": len(sections) + len(dropped) + 1, "heading": _numbered(b["line"], counter)}
        if "why" in entry:
            dropped.append(entry)
            continue
        own = []  # R-T2: 자기 절의 표만 — 다음 제목 후보(싣지 않는 것 포함)에서 멈춘다
        for nxt in blocks[i + 1:]:
            if "line" in nxt:
                break
            if nxt.get("columns"):
                own = nxt["columns"]
                break
        sections.append({**entry, "columns": own})
    first = next(i for i, b in enumerate(blocks) if "line" in b)
    tables = [b for b in blocks if "columns" in b or b.get("cover")]
    coverage = {"source": "docx", "headings_total": len(sections), "captured": len(sections),
                "bound": sum(s["binding"] != "manual_input" for s in sections),
                "manual": sum(s["binding"] == "manual_input" for s in sections), "dropped": len(dropped),
                "tables_total": sum("columns" in b for b in blocks[first:]),
                "tables_with_columns": sum(bool(s["columns"]) for s in sections), "order_kept": True}
    return {
        "title": spec["title"], "title_rule": spec["title_rule"], "level_rule": LEVEL_RULE, "cadence": spec["cadence"],
        "sections": sections, "dropped": dropped,
        "not_candidates": [b["nc"] for b in blocks if "nc" in b],
        "counts": {"tables": len(tables), "cover_tables": sum(bool(b.get("cover")) for b in blocks[:first]),
                   "nested_tables": sum(b.get("nested", 0) for b in blocks),
                   "textboxes": sum(b.get("textbox", 0) for b in blocks), "images": sum(b.get("image", 0) for b in blocks)},
        "coverage": coverage, "summary": summary_of(coverage),
        "tone": spec["tone"], "date_format": spec["date_format"], "strings": spec["strings"],
    }


def write_all(folder: Path = HERE) -> None:
    for name in SPECS:
        (folder / f"{name}_sample.docx").write_bytes(build(name))
        text = json.dumps(expected(name), ensure_ascii=False, indent=1) + "\n"
        (folder / f"{name}_sample.expected.json").write_text(text, encoding="utf-8")


if __name__ == "__main__":
    write_all()
