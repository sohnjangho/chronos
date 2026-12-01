"""양식 학습 견본 Word 둘과 정답(보고서 양식 학습 Task 1). 견본은 tests/fixtures/reports/make_samples.py 가 만든다."""

import re
import zipfile
from xml.etree import ElementTree

from app.files import jobs
from app.files.extract import extract
from tests import report_samples
from tests.fixtures.reports import make_samples

W = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"


def _body(name: str) -> ElementTree.Element:
    xml = zipfile.ZipFile(report_samples.path(name)).read("word/document.xml")
    return ElementTree.fromstring(xml).find(f"{W}body")


def _text(p: ElementTree.Element) -> str:
    return "".join(t.text or "" for t in p.iter(f"{W}t"))


def _top_paragraphs(name: str) -> list[ElementTree.Element]:
    """본문 바로 아래 문단(표 · 목차 · 글상자 밖) — 원본 차례."""
    return [el for el in _body(name) if el.tag == f"{W}p"]


def _style_of(p: ElementTree.Element) -> str | None:
    s = p.find(f"{W}pPr/{W}pStyle")
    return None if s is None else s.get(f"{W}val")


def _run_bold(p: ElementTree.Element) -> bool:
    runs = [r for r in p.findall(f"{W}r") if r.find(f"{W}t") is not None]
    return bool(runs) and all(r.find(f"{W}rPr/{W}b") is not None for r in runs)


def _no_auto_number(heading: str) -> str:
    """정답의 「1. 금월 공정 총평」 · 「3.1 토목 공사」 → 글에 든 「금월 공정 총평」 · 「토목 공사」(자동 번호는 글에 없다)."""
    return re.sub(r"^\d+(\.\d+)?\.? ", "", heading)


def test_samples_are_reproducible():
    for name in ("monthly", "quarterly"):
        assert make_samples.build(name) == report_samples.path(name).read_bytes()
        assert make_samples.expected(name) == report_samples.expected(name)
    assert report_samples.expected("monthly_resaved") == report_samples.expected("monthly")


def test_monthly_has_the_hard_parts():
    z = zipfile.ZipFile(report_samples.path("monthly"))
    names = set(z.namelist())
    assert {"word/document.xml", "word/styles.xml", "word/numbering.xml", "word/header1.xml", "word/footer1.xml",
            "word/media/image1.png"} <= names
    xml = z.read("word/document.xml").decode()
    ElementTree.fromstring(xml)  # 바른 XML
    for mark in ("w:gridSpan", "w:vMerge", "w:txbxContent", "mc:AlternateContent", "w:sdt", "w:del", "w:drawing"):
        assert mark in xml
    assert re.search(r"<w:tc>(?:(?!</w:tc>).)*<w:tbl>", xml, re.DOTALL)  # 표 안의 표
    assert "1. 금월 공정 총평" not in xml and "금월 공정 총평" in xml  # 자동 번호 — 글(목차 포함)에 숫자가 없다
    assert "14. 안전·품질 특기사항" in xml  # 손으로 쓴 번호


def test_monthly_is_long_and_still_extracts():
    text = extract(report_samples.path("monthly"), "doc").text_parts[0][1]
    assert len(text) > 10_000 and "㈜가람건설" in text and "모두 가상입니다" in text


def test_resaved_copy_is_a_word_file_with_the_same_sections():
    text = extract(report_samples.path("monthly_resaved"), "doc").text_parts[0][1]
    assert all(_no_auto_number(s["heading"]) in text for s in report_samples.expected("monthly")["sections"])


def test_expected_answers_add_up():
    """R-H1~H5 로 다시 센 수: 월간 항목 16(제목 스타일 13 · 손 번호 2 · 스타일에서 굵기를 물려받은 굵은 글 1),
    싣지 않음 14(아래 단계 10 · 목록 4). 분기 항목 6, 싣지 않음 5(아래 단계 2 · 목록 3)."""
    e = report_samples.expected("monthly")
    assert len(e["sections"]) == 16 and len(e["dropped"]) == 14
    assert sum(s["binding"] != "manual_input" for s in e["sections"]) == 7
    assert [s["source"] for s in e["sections"]] == ["style"] * 13 + ["hand", "hand", "bold"]
    assert [d["why"] for d in e["dropped"]].count("sub") == 10 and [d["why"] for d in e["dropped"]].count("list") == 4
    assert e["coverage"] == {"source": "docx", "headings_total": 16, "captured": 16, "bound": 7, "manual": 9,
                             "dropped": 14, "tables_total": 6, "tables_with_columns": 6, "order_kept": True}
    assert e["counts"] == {"tables": 8, "cover_tables": 2, "nested_tables": 1, "textboxes": 1, "images": 1}
    q = report_samples.expected("quarterly")
    assert [s["binding"] for s in q["sections"]] == ["summary_prose", "kpi_summary", "spi_trend", "milestone_table",
                                                     "scenario_compare", "manual_input"]
    assert [d["why"] for d in q["dropped"]] == ["list"] * 3 + ["sub"] * 2
    assert q["coverage"]["dropped"] == 5 and q["coverage"]["tables_total"] == 1


def test_every_answer_line_is_a_paragraph_of_the_document():
    for name in ("monthly", "quarterly"):
        e = report_samples.expected(name)
        texts = [_text(p) for p in _top_paragraphs(name)]
        for s in e["sections"]:
            want = _no_auto_number(s["heading"]) if s["source"] == "style" else s["heading"]
            assert texts.count(want) == 1, s["heading"]
        for d in e["dropped"]:
            want = _no_auto_number(d["heading"]) if d["source"] == "style" else d["heading"]
            assert texts.count(want) == 1, d["heading"]
        xml = zipfile.ZipFile(report_samples.path(name)).read("word/document.xml").decode()
        for n in e["not_candidates"]:
            assert n["text"] in xml, n["text"]
        assert e["title"] in texts


def test_sections_come_in_document_order():
    for name in ("monthly", "quarterly"):
        e = report_samples.expected(name)
        texts = [_text(p) for p in _top_paragraphs(name)]
        lines = sorted(e["sections"] + e["dropped"], key=lambda x: x["order"])
        found = [texts.index(_no_auto_number(x["heading"]) if x["source"] == "style" else x["heading"]) for x in lines]
        assert found == sorted(found) and [x["order"] for x in lines] == list(range(1, len(lines) + 1))


def test_heading_rule_cases_are_really_there():
    """R-H1 ①(스타일에서 물려받은 굵기) · ②(굵지 않은 손 번호 + 뒤에 본문) · R-H2(굵지 않은 번호 줄 넷이 잇달아)."""
    paras = _top_paragraphs("monthly")
    texts = [_text(p) for p in paras]
    styles = zipfile.ZipFile(report_samples.path("monthly")).read("word/styles.xml").decode()
    attached = paras[texts.index("붙임 현장 사진 대지")]
    assert not _run_bold(attached) and re.search(r'w:styleId="a3".*?<w:b/>.*?</w:style>', styles, re.DOTALL)
    assert _style_of(attached) == "a3"
    first = texts.index("1. 기초 타설 완료함")
    assert [re.match(r"\d\. ", t) is not None for t in texts[first:first + 5]] == [True] * 4 + [False]
    assert not any(_run_bold(p) for p in paras[first:first + 4])
    for line in ("가. 골조 주공정", "나. 마감 주공정", "제3장 공사 기간"):
        i = texts.index(line)
        assert not _run_bold(paras[i]) and _style_of(paras[i]) is None and len(texts[i + 1]) > 40  # 뒤에 본문


def test_two_row_header_has_vertical_merges():
    """R-T1: 「공종 · 비중 · 편차」는 머리 두 줄에 세로 병합, 「계획(%) · 실적(%)」은 위 줄 가로 병합."""
    body = _body("monthly")
    tables = [el for el in body if el.tag == f"{W}tbl"]
    progress = next(t for t in tables if "공종" in _text(t.find(f"{W}tr")))
    top, bottom = progress.findall(f"{W}tr")[:2]

    def cells(row):
        out = []
        for tc in row.findall(f"{W}tc"):
            span = tc.find(f"{W}tcPr/{W}gridSpan")
            merge = tc.find(f"{W}tcPr/{W}vMerge")
            out.append((_text(tc), 1 if span is None else int(span.get(f"{W}val")),
                        None if merge is None else merge.get(f"{W}val", "continue")))
        return out

    assert cells(top) == [("공종", 1, "restart"), ("비중", 1, "restart"), ("계획(%)", 2, None), ("실적(%)", 2, None),
                          ("편차", 1, "restart")]
    assert cells(bottom) == [("", 1, "continue"), ("", 1, "continue"), ("금월", 1, None), ("누계", 1, None),
                             ("금월", 1, None), ("누계", 1, None), ("", 1, "continue")]
    section = next(s for s in report_samples.expected("monthly")["sections"] if s["heading"] == "3. 공종별 진도 현황")
    assert section["columns"] == ["공종", "비중", "계획(%) · 금월", "계획(%) · 누계", "실적(%) · 금월", "실적(%) · 누계", "편차"]


def test_figure_only_section_is_followed_right_away_by_a_table_section():
    """R-T2: 8절(그림만) 바로 다음이 9절 제목, 그 바로 다음이 표 — 8절이 9절의 표를 잡으면 안 된다."""
    body = list(_body("monthly"))
    i = next(n for n, el in enumerate(body) if el.tag == f"{W}p" and _text(el) == "월간 공정률 S-커브")
    after = body[i + 1:i + 4]
    assert after[0].find(f".//{W}drawing") is not None and _text(after[0]) == ""
    assert _text(after[1]) == "지연 분석 및 만회 대책" and after[2].tag == f"{W}tbl"
    sections = {s["heading"]: s["columns"] for s in report_samples.expected("monthly")["sections"]}
    assert sections["8. 월간 공정률 S-커브"] == [] and sections["9. 지연 분석 및 만회 대책"] == ["작업", "귀책", "준공 영향", "조치"]


def test_strings_later_tasks_look_for():
    """R-X3: Task 2 의 시험이 찾는 글 — 지운 글은 w:del 안에만, 글상자 글은 Choice · Fallback 두 곳, 머리글 · 바닥글의 글은 본문에 없다."""
    z = zipfile.ZipFile(report_samples.path("monthly"))
    xml = z.read("word/document.xml").decode()
    assert xml.count(make_samples.DELETED_TEXT) == 1 and xml.count("지운 글") == 1
    assert re.search(r"<w:del [^>]*>(?:(?!</w:del>).)*" + re.escape(make_samples.DELETED_TEXT), xml, re.DOTALL)
    assert xml.count(make_samples.TEXTBOX_TEXT) == 2 and xml.count("특기사항 글상자의 글") == 2
    assert make_samples.HEADER_ONLY_TEXT in z.read("word/header1.xml").decode() and make_samples.HEADER_ONLY_TEXT not in xml
    assert make_samples.FOOTER_ONLY_TEXT in z.read("word/footer1.xml").decode() and make_samples.FOOTER_ONLY_TEXT not in xml
    assert report_samples.expected("monthly")["strings"] == {
        "deleted": make_samples.DELETED_TEXT, "textbox": make_samples.TEXTBOX_TEXT,
        "header_only": make_samples.HEADER_ONLY_TEXT, "footer_only": make_samples.FOOTER_ONLY_TEXT,
        "company": "㈜가람건설", "fiction": "모두 가상입니다"}


def test_tiny_docx_for_other_tests(tmp_path):
    p = report_samples.tiny_docx(tmp_path, tables=2)
    z = zipfile.ZipFile(p)
    xml = z.read("word/document.xml").decode()
    assert xml.count("<w:tbl>") == 2 and "Heading1" not in xml and p.name == "tiny.docx"
    p = report_samples.tiny_docx(tmp_path, name="ko.docx", style_names={"Heading1": "제목 1", "Title": "제목"},
                                 headings=["Executive Summary", "Schedule Risk"], title="Monthly Progress Report")
    z = zipfile.ZipFile(p)
    styles, xml = z.read("word/styles.xml").decode(), z.read("word/document.xml").decode()
    assert '<w:name w:val="제목 1"/>' in styles and '<w:name w:val="제목"/>' in styles
    assert xml.count('<w:pStyle w:val="Heading1"/>') == 2 and '<w:pStyle w:val="Title"/>' in xml and "w:numPr" not in xml
    text = extract(p, "doc").text_parts[0][1]
    assert text.splitlines()[:3] == ["Monthly Progress Report", "Executive Summary", make_samples.TINY_BODY]
    assert make_samples.tiny(headings=["가"]) == make_samples.tiny(headings=["가"])


def test_summary_line():
    assert report_samples.summary(report_samples.expected("monthly")) == "절 16/16 · 표 열 6/6 · 순서 일치 · 싣지 않음 14"
    assert report_samples.expected("monthly")["summary"] == "절 16/16 · 표 열 6/6 · 순서 일치 · 싣지 않음 14"
    learned = {"coverage": {**report_samples.expected("quarterly")["coverage"], "captured": 5, "order_kept": False}}
    assert report_samples.summary(learned) == "절 5/6 · 표 열 1/1 · 순서 다름 · 싣지 않음 5"


def test_upload_and_admin(session, monkeypatch):
    monkeypatch.setattr(jobs, "_queue", [])
    monkeypatch.setattr(jobs, "_waiting", set())
    monkeypatch.setattr(jobs, "_cursors", {})
    admin = report_samples.admin_of(session)
    row = report_samples.upload(session, admin, "monthly")
    assert admin.login_id == "admin" and (row.name, row.kind, row.status) == ("monthly_sample.docx", "doc", "extracted")
