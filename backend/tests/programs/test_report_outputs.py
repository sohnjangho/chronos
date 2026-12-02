"""세 출력 시험 ⓐ — 고정 자료 블록(frontend/src/shared/reports/__fixtures__/blocks/*.json)이 HTML(화면 미리보기 · PDF)과
Word document.xml 에 모두 보이는가, 그리고 새 칸(lead · tables · 묶음 머리 · 외 n개 · note · 줄 주소)의 정확한 조각.

글은 모두 저장된 자료(뒤에는 LLM · 사용자 문서)에서 온다 — HTML 은 html.escape, Word 는 XML escape, 주소는 http(s) 만 링크.
"""

import html
import io
import json
import xml.etree.ElementTree as ET
import zipfile
from xml.sax.saxutils import escape as xml_escape

import pytest

from app.programs.reports import docx_reader, export, export_blocks
from app.programs.reports.bindings import MORE
from app.programs.reports.schemas import ReportBlock
from tests import report_kit

FILES = sorted(report_kit.BLOCKS.glob("*.json"))
FRAME = json.loads((report_kit.BLOCKS / "_frame.json").read_text(encoding="utf-8"))

W_SHD = '<w:shd w:val="clear" w:color="auto" w:fill="F3F5F8"/>'
W_MAR = '<w:tcMar><w:top w:w="70" w:type="dxa"/><w:left w:w="100" w:type="dxa"/><w:bottom w:w="70" w:type="dxa"/><w:right w:w="100" w:type="dxa"/></w:tcMar>'


def w_p(text: str, *, size: int = 21, color: str = "182132", after: int = 80, bold: bool = False, keep: bool = False) -> str:
    """기대값을 적는 도우미 — Word 문단 하나(글은 이미 escape 한 것)."""
    ppr = ("<w:keepNext/>" if keep else "") + f'<w:spacing w:after="{after}"/>'
    rpr = ("<w:b/>" if bold else "") + f'<w:color w:val="{color}"/><w:sz w:val="{size}"/><w:szCs w:val="{size}"/>'
    return f'<w:p><w:pPr>{ppr}</w:pPr><w:r><w:rPr>{rpr}</w:rPr><w:t xml:space="preserve">{text}</w:t></w:r></w:p>'


def texts_of(blk: dict) -> list[str]:
    """그 블록에서 종이에 보여야 하는 글: lead · caption · (줄이 있을 때) groups.label · columns · 첫 줄의 칸(「\\n」 로 나눔) ·
    MORE.format(more) · note · metrics 의 label · value · (tables · 옛 표의 줄 · kpi 카드가 없을 때) text 의 줄."""
    out = [blk.get("lead") or ""]
    for t in blk.get("tables") or []:
        out += [t.get("caption") or "", t.get("note") or ""]
        if t.get("rows"):  # 줄이 없으면 표 대신 note(또는 빈 글) — 묶음 머리 · 열 머리는 그리지 않는다
            out += [*(str(g.get("label") or "") for g in t.get("groups") or []), *(t.get("columns") or [])]
            out += [part for cell in t["rows"][0] for part in str(cell).split("\n")]
        if isinstance(t.get("more"), int) and not isinstance(t["more"], bool) and t["more"] > 0:
            out.append(MORE.format(t["more"]))
    metrics = blk.get("metrics") or []
    out += [str(m.get(k, "")) for m in metrics for k in ("label", "value")]
    if not blk.get("tables") and not (blk.get("table") or {}).get("rows") and not (blk.get("block_kind") == "kpi" and metrics):
        out += [ln.strip() for ln in str(blk.get("text") or "").splitlines()]
    return [t for t in out if t]


def _page_body(blk: dict) -> tuple[str, str]:
    """(HTML 의 블록 부분, Word 의 블록 부분) — 머리(제목 · 프로젝트 이름 등)의 글로 거짓 통과하지 않게 블록 제목부터 본다."""
    page, word = report_kit.html([blk]), report_kit.document_xml([blk])
    ET.fromstring(word)  # Word XML 은 늘 바른 꼴
    return page[page.index("<h2>") :], word[word.index(xml_escape(blk["heading"])) :]


@pytest.mark.parametrize("path", FILES, ids=lambda p: p.stem)
def test_every_fixture_block_shows_in_html_and_word(path):
    blk = json.loads(path.read_text(encoding="utf-8"))
    ReportBlock.model_validate(blk)  # 고정 자료는 서버가 만드는 모양 그대로
    page, word = _page_body(blk)
    assert texts_of(blk)
    for t in texts_of(blk):
        assert html.escape(t) in page and xml_escape(t) in word, t


def test_only_http_links_become_anchors():
    page, word = report_kit.html([FRAME]), report_kit.document_xml([FRAME])
    assert 'href="https://example.com/a"' in page and 'href="javascript:' not in page and "javascript:alert(1)" not in page
    assert export_blocks.safe_href("javascript:alert(1)") is None and export_blocks.safe_href("data:text/html,x") is None
    assert "▲ 늦음 (https://example.com/a)" in word and "javascript:" not in word  # Word 는 제목 뒤 괄호 글(A23 — http(s) 만)
    assert "<td>● 지킴</td>" in page  # 주소가 막힌 줄의 제목은 글만


@pytest.mark.parametrize(
    ("url", "out"),
    [
        ("http://example.com/x", "http://example.com/x"),
        ("https://example.com/x?a=1&b=2", "https://example.com/x?a=1&b=2"),
        ("HTTPS://example.com/X", "HTTPS://example.com/X"),
        ("  https://example.com/  ", "https://example.com/"),
        ("javascript:alert(1)", None),
        (" JavaScript:alert(1)", None),
        ("data:text/html,x", None),
        ("vbscript:x", None),
        ("//example.com/x", None),
        ("ftp://example.com/x", None),
        ("example.com", None),
        ("", None),
    ],
)
def test_safe_href(url, out):
    assert export_blocks.safe_href(url) == out


def test_group_header_spans_in_both_outputs():
    assert 'colspan="3"' in report_kit.html([FRAME]) and '<w:gridSpan w:val="3"/>' in report_kit.document_xml([FRAME])


def test_lead_only_block_adds_no_empty_line():
    blk = {"id": "x", "heading": "조건 점검", "block_kind": "table", "data_binding": "condition_check", "lead": "조건 3개 — 지킴 3 · 어김 0 · 점검하지 않음 0"}
    page, word = report_kit.html([blk]), report_kit.document_xml([blk])
    assert "해당 자료가 없습니다" not in page and "해당 자료가 없습니다" not in word
    assert '<p class="lead">조건 3개 — 지킴 3 · 어김 0 · 점검하지 않음 0</p>' in page
    assert w_p("조건 3개 — 지킴 3 · 어김 0 · 점검하지 않음 0", keep=True) in word


# ── 정확한 조각 ──


FRAME_HTML = (
    '<div class="keep"><p class="lead">견본 한 문장</p>'
    '<p class="tcap">첫 표</p><table><thead>'
    '<tr><th class="grp"></th><th class="grp" colspan="3">기한 기준</th></tr>'
    "<tr><th>상태</th><th>마일스톤</th><th>기한</th><th>예상</th></tr></thead><tbody>"
    '<tr><td><a href="https://example.com/a">▲ 늦음</a></td><td>골조 완료<span class="sub">기한 조건</span></td><td class="num">2027.03.22</td><td class="num">2027.03.24</td></tr>'
    '<tr><td>● 지킴</td><td>준공</td><td class="num">2027.04.09</td><td class="num">2027.03.31</td></tr>'
    '</tbody></table><p class="more">외 3개</p>'
    '<p class="tcap">둘째 표</p><p class="muted">자료가 없습니다</p></div>'
)


def test_frame_html_fragment():
    assert export_blocks.html_lead(FRAME) == '<p class="lead">견본 한 문장</p>'
    assert export_blocks.html_body(FRAME) == FRAME_HTML
    assert f"<h2>틀 견본</h2>\n{FRAME_HTML}\n</div>" in report_kit.html([FRAME])  # 블록 고리의 한 조각


def test_frame_word_fragment():
    assert export_blocks.docx_lead(FRAME) == [w_p("견본 한 문장", keep=True)]
    assert export_blocks.docx_lead({**FRAME, "lead": ""}) == []
    parts = export_blocks.docx_tables(FRAME)
    assert parts[0] == w_p("첫 표", size=19, color="1B2845", after=40, bold=True, keep=True)
    assert parts[2:] == [
        w_p("외 3개", size=19, color="566175"),
        w_p("둘째 표", size=19, color="1B2845", after=40, bold=True, keep=True),
        w_p("자료가 없습니다", color="566175"),
    ]
    tbl = parts[1]
    assert tbl.startswith('<w:tbl><w:tblPr><w:tblW w:w="9600" w:type="dxa"/><w:tblBorders>')
    assert "<w:tblGrid>" + '<w:gridCol w:w="2400"/>' * 4 + "</w:tblGrid>" in tbl
    head = w_p("기한 기준", size=19, after=0, bold=True)
    assert f'<w:tr><w:tc><w:tcPr>{W_SHD}{W_MAR}</w:tcPr>{w_p("", size=19, after=0, bold=True)}</w:tc><w:tc><w:tcPr><w:gridSpan w:val="3"/>{W_SHD}{W_MAR}</w:tcPr>{head}</w:tc></w:tr>' in tbl
    link_cell = f'<w:tc><w:tcPr>{W_MAR}</w:tcPr>{w_p("▲ 늦음 (https://example.com/a)", size=19, after=0)}</w:tc>'
    two_line = f'<w:tc><w:tcPr>{W_MAR}</w:tcPr>{w_p("골조 완료", size=19, after=0)}{w_p("기한 조건", size=16, color="566175", after=0)}</w:tc>'
    assert f"<w:tr>{link_cell}{two_line}" in tbl
    assert f'<w:tc><w:tcPr>{W_MAR}</w:tcPr>{w_p("● 지킴", size=19, after=0)}</w:tc>' in tbl  # 막힌 주소는 싣지 않는다
    root = ET.fromstring(f'<w:body xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main">{tbl}</w:body>')
    w = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
    assert [len(tr.findall(f"{w}tc")) for tr in root.iter(f"{w}tr")] == [2, 4, 4, 4]  # 묶음 머리 · 열 머리 · 줄 둘


# ── escape ──

NASTY = {
    "id": "e", "heading": "이스케이프 <h1>", "block_kind": "table", "data_binding": "manual_input",
    "lead": '<script>alert("x")</script> & \'q\'',
    "tables": [{
        "caption": "A&B <i>", "columns": ['"열"'], "groups": [{"label": "<b>묶음</b>", "span": 1}],
        "rows": [['<img src=x onerror=alert(1)>\n& "작은"'], ["안전"]], "more": 0, "note": "<u>메모</u>",
        "row_links": ['https://e.com/?a=1&b="x"', "javascript:alert(1)"],
    }],
}  # fmt: skip


def test_html_escapes_everything_from_data():
    assert export_blocks.html_body(NASTY) == (
        '<div class="keep"><p class="lead">&lt;script&gt;alert(&quot;x&quot;)&lt;/script&gt; &amp; &#x27;q&#x27;</p>'
        '<p class="tcap">A&amp;B &lt;i&gt;</p><table><thead><tr><th class="grp">&lt;b&gt;묶음&lt;/b&gt;</th></tr>'
        "<tr><th>&quot;열&quot;</th></tr></thead><tbody>"
        '<tr><td><a href="https://e.com/?a=1&amp;b=&quot;x&quot;">&lt;img src=x onerror=alert(1)&gt;</a><span class="sub">&amp; &quot;작은&quot;</span></td></tr>'
        "<tr><td>안전</td></tr></tbody></table>"
        '<p class="note">&lt;u&gt;메모&lt;/u&gt;</p></div>'
    )
    page = report_kit.html([NASTY])
    assert "<script>" not in page and "<img" not in page and "javascript:" not in page and "<u>" not in page


def test_word_escapes_everything_from_data():
    word = report_kit.document_xml([NASTY])
    ET.fromstring(word)
    assert w_p("&lt;script&gt;alert(\"x\")&lt;/script&gt; &amp; 'q'", keep=True) in word
    assert w_p("A&amp;B &lt;i&gt;", size=19, color="1B2845", after=40, bold=True, keep=True) in word
    assert w_p('&lt;img src=x onerror=alert(1)&gt; (https://e.com/?a=1&amp;b="x")', size=19, after=0) in word
    assert w_p('&amp; "작은"', size=16, color="566175", after=0) in word
    assert w_p("&lt;u&gt;메모&lt;/u&gt;", size=19, color="566175") in word
    assert w_p("&lt;b&gt;묶음&lt;/b&gt;", size=19, after=0, bold=True) in word
    assert "javascript:" not in word and "<script>" not in word


def test_html_escapes_the_empty_table_text_prose_lines_and_cards():
    """escape 가 빠지면 실패해야 하는 나머지 세 곳: 줄 없는 표의 글 · 새 갈래 글 블록의 줄 · 새 갈래 kpi 카드."""
    empty = {**NASTY, "lead": "", "tables": [{"caption": "", "columns": ["가"], "rows": [], "note": "<b>안이 없음</b> & \"끝\""}]}
    assert export_blocks.html_body(empty) == '<div class="keep"><p class="muted">&lt;b&gt;안이 없음&lt;/b&gt; &amp; &quot;끝&quot;</p></div>'
    prose = {"id": "p", "heading": "요약", "block_kind": "prose", "data_binding": "summary_prose", "lead": "한 줄", "text": "<i>첫 줄</i>\n\n'둘째' & 줄"}
    assert export_blocks.html_body(prose) == (
        '<div class="keep"><p class="lead">한 줄</p><p>&lt;i&gt;첫 줄&lt;/i&gt;</p><br /><p>&#x27;둘째&#x27; &amp; 줄</p></div>'
    )
    kpi = {"id": "k", "heading": "위험", "block_kind": "kpi", "data_binding": "kpi_summary", "lead": "등급",
           "metrics": [{"label": "<b>지연</b>", "value": "1 & 2", "sub": '"참고"<br>'}]}
    assert export_blocks.html_body(kpi) == (
        '<div class="keep"><p class="lead">등급</p><div class="kpi-grid"><div class="kpi"><div class="kpi-l">&lt;b&gt;지연&lt;/b&gt;</div>'
        '<div class="kpi-v">1 &amp; 2</div><div class="kpi-s">&quot;참고&quot;&lt;br&gt;</div></div></div></div>'
    )


def test_control_characters_do_not_break_word():
    blk = {**NASTY, "lead": "앞\x01뒤\x0b끝", "tables": [{"columns": ["가"], "rows": [["칸\x02글"]]}]}
    word = report_kit.document_xml([blk])
    ET.fromstring(word)
    assert w_p("앞뒤끝", keep=True) in word and w_p("칸글", size=19, after=0) in word


BAD = "a￾b￿c\ud800d\udfffe"  # XML 1.0 에 없는 글자(U+FFFE · U+FFFF)와 외톨이 대리 문자


def test_xml_illegal_characters_are_removed_in_new_and_old_word_paths():
    new = {**NASTY, "heading": f"제목{BAD}", "lead": BAD, "tables": [{"caption": BAD, "columns": [BAD], "rows": [[BAD]], "note": BAD}]}
    old = {"id": "o", "heading": f"옛{BAD}", "block_kind": "table", "data_binding": "wbs_table", "table": {"columns": [BAD], "rows": [[BAD]]}}
    docx = export.render_docx(report_kit.row([new, old], title=f"표제{BAD}"), report_kit.PROJECT)  # 인코딩에서 멈추지 않는다
    word = report_kit.document_xml([new, old])
    ET.fromstring(word)
    assert "abcde" in word and w_p("abcde", keep=True) in word and "옛abcde" in word
    assert "표제abcde".encode() in zipfile.ZipFile(io.BytesIO(docx)).read("word/document.xml")
    assert export_blocks._w_text(BAD) == "abcde"


def test_lone_surrogates_do_not_break_the_html_response():
    new = {**NASTY, "lead": BAD}
    old = {"id": "o", "heading": f"옛{BAD}", "block_kind": "prose", "data_binding": "summary_prose", "text": BAD}
    page = export.render_html(report_kit.row([new, old], title=f"표제{BAD}"), report_kit.PROJECT)
    page.encode("utf-8")  # 응답 인코딩이 예외를 내지 않는다
    assert '<p class="lead">a￾b￿cde</p>' in page and "<h2>옛a￾b￿cde</h2>" in page


# ── 외 n개 · 빈 표 · 표 아래 한 줄 ──


def test_more_line_is_the_same_in_html_and_word():
    blk = {**FRAME, "lead": "", "tables": [{"columns": ["가"], "rows": [["하나"]], "more": 5}]}
    page, word = report_kit.html([blk]), report_kit.document_xml([blk])
    assert '<p class="more">외 5개</p>' in page and w_p("외 5개", size=19, color="566175") in word
    assert "외 0개" not in report_kit.html([FRAME]) and "외 0개" not in report_kit.document_xml([FRAME])


def test_table_without_rows_shows_its_note_or_the_empty_text():
    empty = {**FRAME, "lead": "", "tables": [{"caption": "빈 표", "columns": ["가", "나"], "rows": []}]}
    page, word = report_kit.html([empty]), report_kit.document_xml([empty])
    assert '<p class="tcap">빈 표</p><p class="muted">해당 자료가 없습니다.</p>' in page and "<table>" not in page[page.index("<h2>") :]
    assert w_p("해당 자료가 없습니다.", color="566175") in word and "<w:tbl>" not in word
    noted = {**empty, "tables": [{**empty["tables"][0], "note": "만회안이 없습니다"}]}
    assert '<p class="muted">만회안이 없습니다</p>' in report_kit.html([noted])
    assert "해당 자료가 없습니다" not in report_kit.html([noted]) and "해당 자료가 없습니다" not in report_kit.document_xml([noted])


def test_note_under_a_table_with_rows():
    blk = {**FRAME, "lead": "", "tables": [{"columns": ["가"], "rows": [["하나"]], "note": "크리티컬 3 → 4개"}]}
    assert export_blocks.html_tables(blk) == (
        '<table><thead><tr><th>가</th></tr></thead><tbody><tr><td>하나</td></tr></tbody></table><p class="note">크리티컬 3 → 4개</p>'
    )
    assert w_p("크리티컬 3 → 4개", size=19, color="566175") in report_kit.document_xml([blk])


def test_more_then_note_in_both_outputs():
    """표 아래 차례는 「외 n개」 → note(지시서 · HTML · Word · 화면 같다)."""
    blk = {**FRAME, "lead": "", "tables": [{"columns": ["가"], "rows": [["하나"]], "more": 4, "note": "크리티컬 3 → 4개"}]}
    assert export_blocks.html_tables(blk) == (
        '<table><thead><tr><th>가</th></tr></thead><tbody><tr><td>하나</td></tr></tbody></table>'
        '<p class="more">외 4개</p><p class="note">크리티컬 3 → 4개</p>'
    )
    parts = export_blocks.docx_tables(blk)
    assert parts[1:] == [w_p("외 4개", size=19, color="566175"), w_p("크리티컬 3 → 4개", size=19, color="566175")]
    assert parts[0].startswith("<w:tbl>") and parts[0].endswith("</w:tbl>") and len(parts) == 3


@pytest.mark.parametrize("more", [True, False, None, "3", 0, -2, 2.0])
def test_more_prints_only_for_a_positive_integer(more):
    blk = {**FRAME, "lead": "", "tables": [{"columns": ["가"], "rows": [["하나"]], "more": more}]}
    page, word = report_kit.html([blk]), report_kit.document_xml([blk])
    assert 'class="more"' not in page and "외 " not in page[page.index("<h2>") :] and "외 " not in word


def test_none_row_does_not_break_either_output():
    blk = {**FRAME, "lead": "", "tables": [{"columns": ["가", "나"], "rows": [None, ["둘", None]]}]}
    assert "<tbody><tr><td></td></tr><tr><td>둘</td><td></td></tr></tbody>" in export_blocks.html_tables(blk)
    ET.fromstring(report_kit.document_xml([blk]))


def test_group_spans_that_do_not_add_up_still_fit_the_columns():
    blk = {**FRAME, "lead": "", "tables": [{"columns": ["가", "나", "다"], "groups": [{"label": "넘침", "span": 5}, {"label": "버림", "span": 1}], "rows": [["1", "2", "3"]]}]}
    assert '<tr><th class="grp" colspan="3">넘침</th></tr>' in export_blocks.html_tables(blk)
    short = {**blk, "tables": [{**blk["tables"][0], "groups": [{"label": "앞", "span": "x"}]}]}
    assert '<tr><th class="grp">앞</th><th class="grp" colspan="2"></th></tr>' in export_blocks.html_tables(short)
    for b in (blk, short):
        word = report_kit.document_xml([b])
        ET.fromstring(word)
        assert word.count('<w:gridSpan w:val="') == 1


# ── kpi 의 글(ⓓ, R-14 · A3) · lead 와 카드 ──


def test_kpi_text_without_cards_shows_on_the_old_path_too():
    blk = {"id": "k", "heading": "계획 이행률과 편차", "block_kind": "kpi", "data_binding": "kpi_summary", "text": "Plan 이 없어 견줄 수 없습니다 & <끝>"}
    page, word = report_kit.html([blk]), report_kit.document_xml([blk])
    assert '<div class="keep"><p class="muted">Plan 이 없어 견줄 수 없습니다 &amp; &lt;끝&gt;</p></div>' in page
    assert w_p("Plan 이 없어 견줄 수 없습니다 &amp; &lt;끝&gt;", color="566175") in word
    assert '<div class="kpi-grid"></div>' not in page


def test_kpi_lead_and_cards():
    blk = {"id": "k", "heading": "위험 등급", "block_kind": "kpi", "data_binding": "kpi_summary", "lead": "등급: 주의 ◐",
           "metrics": [{"label": "열린 지연", "value": "2", "sub": ""}], "text": "그리지 않는 글"}
    assert export_blocks.html_body(blk) == (
        '<div class="keep"><p class="lead">등급: 주의 ◐</p><div class="kpi-grid"><div class="kpi"><div class="kpi-l">열린 지연</div>'
        '<div class="kpi-v">2</div><div class="kpi-s"></div></div></div></div>'
    )
    word = report_kit.document_xml([blk])
    assert w_p("등급: 주의 ◐", keep=True) in word and w_p("열린 지연", size=19, after=0) in word and "그리지 않는 글" not in word


def test_blocks_without_new_fields_take_the_old_path():
    assert not export_blocks.is_new({"block_kind": "table", "lead": "", "tables": [], "text": "글"})
    assert not export_blocks.is_new({"block_kind": "kpi", "metrics": [], "text": "  "})
    assert not export_blocks.is_new({"block_kind": "chart", "lead": "차트 위 한 줄"})  # 차트는 옛 갈래가 lead 만 더한다
    chart = {"id": "c", "heading": "S-커브", "block_kind": "chart", "data_binding": "s_curve_month", "lead": "차트 위 한 줄", "chart": {"kind": "s_curve_month", "points": []}}
    assert '<h2>S-커브</h2>\n<p class="lead">차트 위 한 줄</p>\n<p class="muted">' in report_kit.html([chart])
    assert w_p("차트 위 한 줄", keep=True) in report_kit.document_xml([chart])


# ── 인쇄 · Word 열기 ──


# 실행 확인 7(abc-fix 8a): 좁은 칸에서 날짜가 「2027.03.2 / 2」로 끊겼다 — 날짜 · 수 칸은 줄바꿈하지 않는다(PDF 는 class 「num」,
# Word 는 그 칸의 w:noWrap). 글 칸(이름 · 상태 · 「+2일 초과」처럼 낱말이 든 칸)은 전처럼 접힌다. 옛 블록의 옛 표는 그대로.
@pytest.mark.parametrize("cell, num", [
    ("2027.03.22", True), ("03.22", True), ("2027-03-22", True), ("2027.03.04~2027.03.31", True), ("34.6%", True),
    ("−6.9%p", True), ("+2", True), ("-11.2", True), ("1,200", True), ("7일", True), ("0", True), ("−3.2℃", True),
    ("+2일 초과", False), ("여유 7일", False), ("골조 완료", False), ("—", False), ("", False), ("v3", False), ("2027.03.22\n실적", True),
])
def test_date_and_number_cells_do_not_wrap(cell, num):
    assert export_blocks.is_num(cell) is num
    tbl = {"columns": ["가"], "rows": [[cell]]}
    assert ('<td class="num">' in export_blocks._html_table(tbl)) is num
    assert (f"<w:noWrap/>{W_MAR}</w:tcPr>" in export_blocks._w_table(tbl)) is num  # OOXML 의 tcPr 차례: noWrap 은 tcMar 앞


def test_number_cells_rule_is_in_the_print_style_and_old_tables_are_untouched():
    page = report_kit.html([FRAME])
    style = page[page.index("<style>") : page.index("</style>")]
    assert ".keep td.num { white-space: nowrap; overflow-wrap: normal; }" in style
    old = {"id": "o", "heading": "옛 표", "block_kind": "table", "data_binding": "wbs_table", "text": "",
           "table": {"columns": ["날"], "rows": [["2027.03.22"]]}}
    assert "<td>2027.03.22</td>" in report_kit.html([old]) and "<w:noWrap/>" not in report_kit.document_xml([old])


def test_print_rules_keep_the_chunk_and_wrap_long_cells():
    page = report_kit.html([FRAME])
    style = page[page.index("<style>") : page.index("</style>")]
    for rule in (".keep { break-inside: avoid; page-break-inside: avoid; }", ".keep td, .keep th { overflow-wrap: anywhere; }"):
        assert rule in style
    assert "table { border-collapse: collapse; width: 100%;" in style  # 표는 종이 폭을 넘지 않는다(옛 규칙 그대로)


def test_word_with_new_tables_opens_with_the_docx_reader(tmp_path):
    path = tmp_path / "frame.docx"
    path.write_bytes(export.render_docx(report_kit.row([FRAME, NASTY]), report_kit.PROJECT))
    read = docx_reader.read_docx(path)
    assert "| 상태 | 기한 기준 · 마일스톤 | 기한 기준 · 기한 | 기한 기준 · 예상 |" in read.skeleton  # 가로 병합이 열 셋에 걸쳐 읽힌다
    assert read.counts["tables"] == 2


# 실행 확인 8(abc-fix 11): PDF · Word 머리에 보고 기간 범위(화면 머리 줄과 같은 꼴), 날짜 없는 옛 보고서는 이름표만.
# Word 의 블록 제목 문단은 다음 문단과 붙는다(keepNext) — 제목이 쪽 끝에 혼자 남지 않게.
def test_head_shows_the_period_range_like_the_screen():
    blk = {"id": "p", "heading": "1. 글", "block_kind": "manual", "data_binding": "manual_input", "text": "글"}
    dated = report_kit.row([blk], period_start="2027-03-04", period_end="2027-03-31")
    assert "기간: 2027년 3월(2027.03.04~2027.03.31) ·" in export.render_html(dated, report_kit.PROJECT)
    with zipfile.ZipFile(io.BytesIO(export.render_docx(dated, report_kit.PROJECT))) as z:
        assert "기간: 2027년 3월(2027.03.04~2027.03.31) |" in z.read("word/document.xml").decode("utf-8")
    assert "기간: 2027년 3월 ·" in report_kit.html([blk]) and "기간: 2027년 3월 |" in report_kit.document_xml([blk])  # 날짜 없는 옛 줄


def test_word_block_headings_keep_with_the_next_paragraph():
    blk = {"id": "p", "heading": "5. 마일스톤 추적", "block_kind": "manual", "data_binding": "manual_input", "text": "글"}
    xml = report_kit.document_xml([blk])
    assert '<w:p><w:pPr><w:keepNext/><w:spacing w:after="80"/></w:pPr><w:r><w:rPr><w:sz w:val="25"/>' in xml
    assert xml.count("<w:keepNext/>") == 1  # 제목만(본문 문단은 아니다)
