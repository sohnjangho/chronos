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


def test_resaved_copy_really_differs_in_xml():
    """다시 저장한 사본은 같은 문서지만 XML 이 다르다 — 스타일 id · 문단 스타일 명시 · 글 조각 나눔(Task 2 의 시험 거리)."""
    z = zipfile.ZipFile(report_samples.path("monthly_resaved"))
    styles, xml = z.read("word/styles.xml").decode(), z.read("word/document.xml").decode()
    assert 'w:styleId="a3"' not in styles and re.search(r'w:styleId="(\w+)"[^>]*><w:name w:val="강조 문단"/>', styles)
    assert '<w:pStyle w:val="Normal"/>' in xml and "14. 안전·품질 특기사항" not in xml  # 「14. 」「안전」「·」… 로 나뉨
    assert z.read("word/document.xml") != zipfile.ZipFile(report_samples.path("monthly")).read("word/document.xml")


def test_expected_answers_add_up():
    """R-H1~H5 로 다시 센 수: 월간 항목 16(제목 스타일 13 · 손 번호 2 · 스타일에서 굵기를 물려받은 굵은 글 1),
    싣지 않음 14(아래 단계 10 · 목록 4). 분기 항목 6, 싣지 않음 5(아래 단계 2 · 목록 3).
    월간의 자료와 이은 항목 10 · 직접 입력 6(Task 10 의 「계약조건」 이 「10. 계약 조건 준수」를 condition_check 로,
    Task 16 의 「전월대비」·「변경사항」이 「5. 전월 대비 변경 사항」을 changes_since 로,
    Task 17 의 「추진실적」이 「4. 금월 추진 실적」을 period_actuals 로)."""
    e = report_samples.expected("monthly")
    assert len(e["sections"]) == 16 and len(e["dropped"]) == 14
    # 낱말 「계약조건」(Task 10)이 견본의 「10. 계약 조건 준수」를 condition_check 로 이어 bound 7 → 8 · manual 9 → 8(R-11)
    # 낱말 「전월대비」·「변경사항」(Task 16)이 견본의 「5. 전월 대비 변경 사항」을 changes_since 로 이어 bound 8 → 9 · manual 8 → 7(R-11)
    # 낱말 「추진실적」(Task 17)이 견본의 「4. 금월 추진 실적」을 period_actuals 로 이어 bound 9 → 10 · manual 7 → 6(R-11)
    # 낱말 「주공정」(Task 23)이 견본의 「7. 주공정 현황」을 critical_path 로 이어 bound 10 → 11 · manual 6 → 5(R-11)
    # 낱말 「자원」(Task 24)이 견본의 「11. 자원 투입 현황」을 resource_load 로 이어 bound 11 → 12 · manual 5 → 4(R-11)
    # 낱말 「기상」(Task 27)이 견본의 「12. 기상 현황」을 weather_notes 로 이어 bound 12 → 13 · manual 4 → 3(R-11)
    assert sum(s["binding"] != "manual_input" for s in e["sections"]) == 13
    assert [s["source"] for s in e["sections"]] == ["style"] * 13 + ["hand", "hand", "bold"]
    assert [d["why"] for d in e["dropped"]].count("sub") == 10 and [d["why"] for d in e["dropped"]].count("list") == 4
    assert e["coverage"] == {"source": "docx", "headings_total": 16, "captured": 16, "bound": 13, "manual": 3,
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


# ── 정답을 문서에서 다시 세기(시험 도우미 — 제품의 읽개가 아니다. 읽개는 Task 2 가 만든다) ──────────────────
# R-H1 · R-H1a(후보 · 글머리 꼴 · 「※」 는 후보 아님) · R-H2(목록) · R-H3a(번호 없는 굵은 줄 = 1단계) · R-H3b(항목은 1단계만) ·
# R-H3c · R-H3e(단계 = 스타일 단계, 없으면 꼴이 처음 나온 차례 — 새 꼴은 그때까지 본 스타일 단계와 꼴 단계 가운데 가장 깊은
# 것 + 1, 없었으면 1, 번호 없는 굵은 줄은 셈에서 빠짐 · 자동 번호 「N.」과 손 번호 「N.」은 같은 꼴) · R-H6(목차 머리와
# 뒤쪽에 다시 나오는 줄) · R-H7 · R-H7a(첫 번호 · 스타일 제목 앞의, 본문이 딸리지 않은 번호 없는 굵은 줄 = 표지) · R-T1(머리 줄 「위 · 아래」) · R-T2(자기 절의 표만).
FORMS = [("N.", r"\d+\. "), ("N)", r"\d+\) "), ("(N)", r"\(\d+\) "), ("①", r"[①-⑳] ?"), ("가.", r"[가-힣]\. "),
         ("가)", r"[가-힣]\) "), ("Ⅰ.", r"[Ⅰ-Ⅻ]+\. "), ("I.", r"[IVX]+\. "), ("제N장", r"제\d+장"), ("제N절", r"제\d+절"),
         ("□", r"□ "), ("■", r"■ "), ("○", r"○ "), ("●", r"● "), ("◇", r"◇ "), ("◆", r"◆ "), ("▶", r"▶ "), ("-", r"- "),
         ("ㅇ", r"ㅇ"), ("•", r"•"), ("◦", r"◦"), ("▪", r"▪"), ("·", r"·"), ("–", r"–"), ("*", r"\*")]  # R-H1a
SUB_WHY = "sub"
BULLETS = set("ㅇ○•◦▪·–*")  # R-H1a 글머리 — 굵을 때만 후보(N-3), R-H7 의 「첫 번호 꼴」에 들지 않음


def _form(text: str) -> str | None:
    return next((name for name, pat in FORMS if re.match(pat, text)), None)


def _on(el: ElementTree.Element | None) -> bool:
    return el is not None and el.get(f"{W}val", "true") not in ("false", "0")


def _styles_of(z: zipfile.ZipFile) -> dict[str, dict]:
    """스타일 id → {name, bold, level(제목 단계), num(numId, ilvl)} — basedOn 은 한 단계만 따라간다."""
    root, out = ElementTree.fromstring(z.read("word/styles.xml")), {}
    for st in root.iter(f"{W}style"):
        name = st.find(f"{W}name").get(f"{W}val").lower().replace(" ", "")
        heading = re.fullmatch(r"(?:heading|제목)([1-3])", name)
        num = st.find(f"{W}pPr/{W}numPr")
        out[st.get(f"{W}styleId")] = {
            "name": name, "bold": _on(st.find(f"{W}rPr/{W}b")), "level": int(heading.group(1)) if heading else None,
            "based": (st.find(f"{W}basedOn").get(f"{W}val") if st.find(f"{W}basedOn") is not None else None),
            "num": None if num is None else (num.find(f"{W}numId").get(f"{W}val"), num.find(f"{W}ilvl").get(f"{W}val"))}
    for st in out.values():
        st["bold"] = st["bold"] or bool(st["based"] and out.get(st["based"], {}).get("bold"))
    return out


def _auto_forms(z: zipfile.ZipFile) -> dict[tuple[str, str], str]:
    """(numId, ilvl) → 자동 번호의 꼴 이름(lvlText 「%1.」 → 「N.」 · 「%1.%2」 → 「N.N」) — R-H3c."""
    if "word/numbering.xml" not in z.namelist():
        return {}
    root = ElementTree.fromstring(z.read("word/numbering.xml"))
    abstract = {a.get(f"{W}abstractNumId"): a for a in root.iter(f"{W}abstractNum")}
    out = {}
    for num in root.iter(f"{W}num"):
        a = abstract[num.find(f"{W}abstractNumId").get(f"{W}val")]
        for lvl in a.iter(f"{W}lvl"):
            if lvl.find(f"{W}numFmt").get(f"{W}val") == "decimal":
                out[(num.get(f"{W}numId"), lvl.get(f"{W}ilvl"))] = re.sub(r"%\d", "N", lvl.find(f"{W}lvlText").get(f"{W}val"))
    return out


def _paragraph(p: ElementTree.Element, styles: dict) -> dict:
    """문단 하나: 글(글상자 밖) · 스타일 · 굵기(run | style | none) · 그림 · 글상자."""
    inner = {id(e) for tx in p.iter(f"{W}txbxContent") for e in tx.iter()}
    runs = [r for r in p.iter(f"{W}r") if id(r) not in inner and r.find(f"{W}t") is not None]
    text = "".join(t.text or "" for r in runs for t in r.findall(f"{W}t")).strip()
    sid = p.find(f"{W}pPr/{W}pStyle")
    style = styles.get(sid.get(f"{W}val") if sid is not None else "", {})
    bold = "run" if runs and all(_on(r.find(f"{W}rPr/{W}b")) for r in runs) else "style" if style.get("bold") else "none"
    pics = sum(1 for d in p.iter(f"{W}drawing") if id(d) not in inner and d.find(".//{*}pic") is not None)
    boxes = sum(1 for c in p.iter("{http://schemas.openxmlformats.org/markup-compatibility/2006}Choice")
                if c.find(f".//{W}txbxContent") is not None)
    return {"text": text, "style": style, "bold": bold, "pics": pics, "boxes": boxes}


def _columns(tbl: ElementTree.Element) -> list[str]:
    """머리 줄(tblHeader) 의 열 이름 — 여러 줄이면 「위 · 아래」, 세로 병합 칸은 위 칸 글 하나(R-T1)."""
    rows = [tr for tr in tbl.findall(f"{W}tr") if tr.find(f"{W}trPr/{W}tblHeader") is not None] or tbl.findall(f"{W}tr")[:1]
    grid: list[list[str]] = []
    for tr in rows:
        cells = []
        for tc in tr.findall(f"{W}tc"):
            span = tc.find(f"{W}tcPr/{W}gridSpan")
            cells += [_text(tc).strip()] * (1 if span is None else int(span.get(f"{W}val")))
        grid.append(cells)
    return [" · ".join(dict.fromkeys(row[i] for row in grid if row[i])) for i in range(len(grid[0]))]


def _why_not(text: str, bold: str, form: str | None) -> str | None:
    """제목 후보가 아니면 까닭(R-H1 나), 후보면 None. 굵지도 번호도 없는 줄은 「후보 아님」이지만 까닭을 따로 두지 않는다."""
    if form == "-" and bold == "none":
        return "dash_not_bold"
    if form in BULLETS and bold == "none":
        return "bullet_not_bold"
    if bold == "none" and form is None:
        return "plain"
    if len(text) > 40:
        return "too_long"
    return "period" if text.endswith(".") else "da" if text.endswith("다") else "note" if text.startswith("※") else None


def _toc_key(text: str) -> str:
    """끝의 점줄 · 쪽 번호만 뗀다 — 앞 꼴은 남긴다(N-1)."""
    end = len(text.rstrip())  # 뒤에서부터 한 번 훑음(읽개의 N-6 과 같은 셈)
    while end and text[end - 1].isdigit():
        end -= 1
    while end and (text[end - 1].isspace() or text[end - 1] in ".·…‥_-"):
        end -= 1
    return "".join(text[:end].split()).lower()


def _mark_toc(seq: list[dict]) -> None:
    """R-H6: 「목차 · 차례 · Contents」 후보 뒤로 이어지는 후보 가운데 글이 뒤쪽 후보로 다시 나오는 것은 목차(표 · 다시 나오지 않는
    후보에서 끝)."""
    for i, x in enumerate(seq):
        if "text" not in x or re.sub(r"\s", "", x["text"]).lower() not in ("목차", "차례", "contents"):
            continue
        x["toc"] = True
        for j in range(i + 1, len(seq)):
            if "body" in seq[j]:
                continue
            key = _toc_key(seq[j]["text"]) if "text" in seq[j] else ""
            if not key or key not in [_toc_key(y["text"]) for y in seq[j + 1:] if "text" in y]:
                break
            seq[j]["toc"] = True


def _mark_cover(seq: list[dict]) -> None:
    """R-H7 · R-H7a: 첫 번호 꼴 · 제목 스타일 제목 앞의 번호 없는 굵은 줄 가운데 바로 아래가 본문이 아닌 것(후보 · 표 · 끝)은
    표지(그런 제목이 없으면 쓰지 않음)."""
    first = next((i for i, x in enumerate(seq) if "text" in x and not (x.get("toc") or x.get("list"))
                  and (x["source"] == "style" or (x["form"] and x["form"] not in BULLETS))), None)
    for i in range(0 if first is None else first):
        x = seq[i]
        if "text" in x and "toc" not in x and x["source"] == "bold" and "body" not in (seq[i + 1:i + 2] or [{}])[0]:
            x["cover"] = True


def _recount(path) -> dict:
    z = zipfile.ZipFile(path)
    styles, auto = _styles_of(z), _auto_forms(z)
    body = ElementTree.fromstring(z.read("word/document.xml")).find(f"{W}body")
    seq, counts, title, nested = [], {"tables": 0, "cover_tables": 0, "textboxes": 0, "images": 0}, None, 0
    for el in body:
        if el.tag == f"{W}tbl":
            counts["tables"] += 1
            nested += sum(1 for tc in el.iter(f"{W}tc") for _ in tc.findall(f".//{W}tbl"))
            seq.append({"table": _columns(el)})
        elif el.tag == f"{W}p":
            info = _paragraph(el, styles)
            counts["images"] += info["pics"]
            counts["textboxes"] += info["boxes"]
            if not info["text"]:
                continue
            st = info["style"]
            if st.get("name") == "title" and title is None:
                title = info["text"]
                continue
            if st.get("level"):
                form = auto.get(st["num"]) if st.get("num") else None
                seq.append({"text": info["text"], "source": "style", "bold": "style", "form": form, "slevel": st["level"]})
                continue
            form = _form(info["text"])
            why = _why_not(info["text"], info["bold"], form)
            if why:
                seq.append({"body": info["text"], "why": why})
            else:
                seq.append({"text": info["text"], "source": "hand" if form else "bold", "bold": info["bold"], "form": form})
    counts["nested_tables"] = nested
    _mark_toc(seq)  # R-H6(견본에는 없다 — 규칙을 같은 말로 적어 둔다)
    if title is None:  # 설계 4.1: 제목 스타일이 없으면 첫 번호 · 스타일 제목 앞의 번호 없는 후보 가운데 「보고서」로 끝나는
        cands = [i for i, x in enumerate(seq) if "text" in x and "toc" not in x]  # 첫 줄(그런 제목이 없으면 첫 후보만)
        first = next((k for k, i in enumerate(cands) if seq[i]["source"] == "style"
                      or (seq[i]["form"] and seq[i]["form"] not in BULLETS)), None)
        pool = cands[:1] if first is None else cands[:first]
        hit = next((i for i in pool if seq[i]["form"] is None and re.search(r"(보고서|보고|report)$", seq[i]["text"], re.IGNORECASE)),
                   None)
        if hit is not None:
            title = seq.pop(hit)["text"]
    for i, x in enumerate(seq):  # R-H2: 굵지 않은 번호 줄이 같은 꼴로 셋 이상 잇달아 나오면 목록
        if "text" in x and x["source"] == "hand" and x["bold"] == "none" and "list" not in x and "toc" not in x:
            j = i
            while j < len(seq) and "text" in seq[j] and seq[j]["source"] == "hand" and seq[j]["bold"] == "none" \
                    and seq[j]["form"] == x["form"] and "toc" not in seq[j]:
                j += 1
            if j - i >= 3:
                for k in range(i, j):
                    seq[k]["list"] = True
    _mark_cover(seq)  # R-H7(견본에는 없다)
    rank: dict[str, int] = {}
    lines, top, sub, deepest = [], 0, 0, 0
    for i, x in enumerate(seq):
        if "text" not in x:
            continue
        if x.get("list") or x.get("toc") or x.get("cover"):
            level = None
        elif x["source"] == "style":
            level = x["slevel"]
            if x["form"]:
                rank.setdefault(x["form"], level)
            deepest = max(deepest, level)
        elif x["form"] is None:
            level = 1  # R-H3a — 꼴 차례 셈에 들지 않는다(R-H3d ①)
        else:
            if x["form"] not in rank:  # R-H3c · R-H3e
                rank[x["form"]] = deepest + 1
            level = rank[x["form"]]
            deepest = max(deepest, level)
        heading = x["text"]
        if x["source"] == "style":
            top, sub = (top + 1, 0) if level == 1 else (top, sub + 1)
            heading = f"{top}. {heading}" if level == 1 else f"{top}.{sub} {heading}"
        nxt = next((y for y in seq[i + 1:] if "text" in y or "table" in y), {}) if level == 1 else {}
        lines.append({"heading": heading, "source": x["source"], "level": level, "form": x["form"], "bold": x["bold"],
                      "why": next((k for k in ("list", "toc", "cover") if x.get(k)), None) if level is None
                      else None if level == 1 else SUB_WHY,  # R-H3b
                      "columns": nxt.get("table", [])})  # R-T2: 다음 제목 후보 앞의 표만
    first = next(i for i, x in enumerate(seq) if "text" in x and not (x.get("toc") or x.get("cover")))
    counts["cover_tables"] = sum("table" in x for x in seq[:first])
    items = [x for x in lines if x["why"] is None]
    return {"title": title, "lines": lines, "counts": counts, "not_candidates": {x["body"]: x["why"] for x in seq if "body" in x},
            "tables_total": sum("table" in x for x in seq[first:]), "items": items}


def _compare(path, e: dict) -> None:
    """정답(e)을 문서(path)에서 다시 센 값과 줄마다 견준다."""
    got = _recount(path)
    assert got["title"] == e["title"]
    want = sorted(e["sections"] + e["dropped"], key=lambda x: x["order"])
    keys = ("heading", "source", "level", "form", "bold")
    assert [tuple(x[k] for k in keys) + (x.get("why"),) for x in got["lines"]] == \
        [tuple(x[k] for k in keys) + (x.get("why"),) for x in want]
    assert [x["columns"] for x in got["items"]] == [x["columns"] for x in e["sections"]]
    assert got["counts"] == e["counts"]
    for nc in e["not_candidates"]:
        if nc["why"] not in ("in_table", "textbox"):
            assert got["not_candidates"].get(nc["text"]) == nc["why"], nc["text"]
    cov = e["coverage"]
    assert (cov["headings_total"], cov["captured"], cov["dropped"], cov["tables_total"], cov["tables_with_columns"]) == (
        len(got["items"]), len(got["items"]), len(got["lines"]) - len(got["items"]), got["tables_total"],
        sum(bool(x["columns"]) for x in got["items"]))


def test_answer_key_matches_a_recount_of_the_document():
    """정답의 source · bold · form · level · why · 표 열 · counts · coverage 를 문서 XML 에서 다시 세어 견준다
    (「□ 한파 대응」의 굵기를 빼거나 목록 줄 하나를 끊으면 깨진다)."""
    for name in ("monthly", "quarterly", "monthly_resaved"):
        _compare(report_samples.path(name), report_samples.expected(name))


def test_reasons_say_one_rule_for_sub_levels_and_auto_numbering():
    """R-H3b: 아래 단계로 접은 줄의 까닭은 두 정답에서 같은 한 마디. R-H3c: 손 번호 「14.」「15.」의 까닭에 자동 번호와 같은 꼴."""
    subs = [d["rule"] for n in ("monthly", "quarterly") for d in report_samples.expected(n)["dropped"] if d["why"] == "sub"]
    assert len(subs) == 12 and all(r.endswith(make_samples.SUB_REASON) for r in subs)
    hands = [s for s in report_samples.expected("monthly")["sections"] if s["source"] == "hand"]
    assert [s["heading"][:3] for s in hands] == ["14.", "15."] and all("R-H3c" in s["rule"] and "lvlText" in s["rule"]
                                                                       for s in hands)
    for n in ("monthly", "quarterly"):
        assert "R-H3c" in report_samples.expected(n)["level_rule"]
