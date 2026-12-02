"""양식 학습의 절 목록 초안(learn_outline) — 견본 셋과 정답 · 뼈대 표시 · 글 길의 규칙(설계 4.1 · 4.2, 판정 R-A2 [T3])."""

import signal
import time

import pytest

from app.files import chunk
from app.programs.reports import learn_outline
from app.programs.reports.docx_reader import read_docx
from app.programs.reports.learn_outline import (
    build_outline,
    coverage_of,
    infer_binding,
    norm_title,
)
from app.programs.reports.learner import _heuristic_learn
from app.programs.reports.schemas import LearnOutlineItem
from app.programs.reports.templates_builtin import builtin_template
from app.store import files as files_store
from tests import report_samples

SUB = "아래 단계 — 큰 제목만 항목으로 삼고 그 절의 본문으로 접었습니다"
LIST = "목록 — 번호 목록으로 보아 제목으로 삼지 않았습니다"
TOC = "목차 — 목차 줄이라 항목으로 삼지 않았습니다"
COVER = "표지 — 첫 제목 앞의 굵은 줄이라 항목으로 삼지 않았습니다"


@pytest.fixture
def admin_user(session):
    return report_samples.admin_of(session)


def _docx_outline(name: str):
    r = read_docx(report_samples.path(name))
    return build_outline(r.skeleton, title=r.title, docx=True)


@pytest.mark.parametrize("name", ["monthly", "quarterly", "monthly_resaved"])
def test_samples_agree_with_the_answer_key(name):
    o, e = _docx_outline(name), report_samples.expected(name)
    assert o.title == e["title"]
    assert [(s.heading, s.data_binding) for s in o.sections] == [(x["heading"], x["binding"]) for x in e["sections"]]
    assert {s.heading: s.table_columns for s in o.sections if s.table_columns} == \
        {x["heading"]: x["columns"] for x in e["sections"] if x["binding"] != "manual_input" and x["columns"]}
    # 원본의 모든 제목 후보가 원본 차례로 — 항목은 1단계, 아래 단계는 「#」 수, 목록은 표시로(R-A2 · R-H3b)
    lines = sorted(e["sections"] + e["dropped"], key=lambda x: x["order"])
    assert [(i.order, i.heading) for i in o.items] == [(x["order"], x["heading"]) for x in lines]
    assert [(i.heading, i.level, i.mark) for i in o.items if i.status == "dropped" and i.mark == "heading"] == \
        [(d["heading"], d["level"], "heading") for d in e["dropped"] if d["why"] == "sub"]
    assert [i.heading for i in o.items if i.mark == "list"] == [d["heading"] for d in e["dropped"] if d["why"] == "list"]
    assert {i.reason for i in o.items if i.mark == "list"} <= {LIST} and all(i.decided_by == "rule" for i in o.items)
    assert (o.tables_total, o.tables_with_columns) == (e["coverage"]["tables_total"], e["coverage"]["tables_with_columns"])


def test_unmatched_section_with_a_table_is_manual_and_keeps_the_columns_as_a_note():
    o = _docx_outline("monthly")
    # 견본의 표 있는 절은 「자원 투입 현황」(Task 24 의 낱말 「자원」)까지 모두 연결 자료가 생겼다 — 표가 있는데 못 맞춘 절의 예는
    # 낱말이 걸리지 않는 「2. 현황」 골격으로(R-11)
    sk = build_outline("# 2. 현황\n| 구분 | 계획 |\n(줄 3개)", docx=True)
    sec = sk.sections[0]
    assert (sec.block_kind, sec.data_binding, sec.table_columns) == ("manual", "manual_input", [])
    assert sec.section_prompt == "원본 표 열: 구분 · 계획"
    item = next(i for i in sk.items if i.heading == sec.heading)
    assert (item.status, item.section_id, item.table_columns) == ("manual", sec.id, ["구분", "계획"])
    assert item.reason == "맞는 연결 자료가 없습니다 — 원본 표 열을 항목 지시에 남겼습니다"
    # 「12. 기상 현황」은 Task 27 의 낱말 「기상」으로 이어졌다 — 못 맞춘 절의 예는 어느 낱말도 걸리지 않는 「15. 발주처 요청사항」으로(R-11)
    assert next(i for i in o.items if i.heading == "15. 발주처 요청사항").reason == "맞는 연결 자료가 없습니다"


def test_section_with_only_a_picture_does_not_take_the_next_sections_table():  # R-T2
    o = _docx_outline("monthly")
    curve = next(s for s in o.sections if "S-커브" in s.heading)
    assert (curve.data_binding, curve.table_columns) == ("s_curve_month", [])
    o = build_outline("1. 그림 절\n그림\n2. 표 절\n| 가 | 나 |\n3. 끝 절\n글\n4. 맺음\n글\n")
    assert [s.table_columns or s.section_prompt for s in o.sections] == ["", "원본 표 열: 가 · 나", "", ""]


def test_document_title_line_is_not_a_section():
    o = build_outline("# ○○ 물류센터 월간 공정보고서\n\n## 1. 금월 공정 총평\n글\n\n## 2. 발주처 요청사항\n글\n")
    assert o.title == "○○ 물류센터 월간 공정보고서" and [s.heading for s in o.sections] == ["1. 금월 공정 총평", "2. 발주처 요청사항"]
    assert [i.heading for i in o.items] == ["1. 금월 공정 총평", "2. 발주처 요청사항"]
    o = build_outline("월간 공정 보고서\n1. 총평\n글\n2. 지연 현황\n글\n")            # 번호 없는 첫 줄은 제목 줄이 아니라 본문 — 항목 둘 그대로
    assert o.title is None and len(o.sections) == 2
    assert build_outline("[월간 공정 보고]\n1. 총평\n글\n").title == "월간 공정 보고"


def test_quarterly_lists_and_sub_levels():
    # 계획의 단언(「하위 제목 …」 × 2)을 판정 R-A2 [T3] · R-A1 로 고침 — 목록 셋도 싣지 않은 후보로 남는다
    o = _docx_outline("quarterly")
    assert o.title == report_samples.expected("quarterly")["title"]
    assert [i.reason for i in o.items if i.status == "dropped"] == [LIST] * 3 + [SUB] * 2


def test_three_or_fewer_top_headings_go_one_level_down():
    o = build_outline("# 1. 개황\n## 1.1 총평\n## 1.2 주요 지표\n# 2. 세부\n## 2.1 공종별 진도\n")
    assert [s.heading for s in o.sections] == ["1. 개황", "1.1 총평", "1.2 주요 지표", "2. 세부", "2.1 공종별 진도"]
    assert [i.level for i in o.items] == [1, 2, 2, 1, 2]


def test_docx_skeleton_marks_are_read_as_they_are():  # R-A2 [T3] — 단계 · 제목 · 내려가기를 다시 정하지 않는다
    o = build_outline("# 1. 개황\n## 1.1 총평\n# 2. 세부\n", docx=True)
    assert o.title is None and [s.heading for s in o.sections] == ["1. 개황", "2. 세부"]
    assert [(i.heading, i.reason) for i in o.items if i.status == "dropped"] == [("1.1 총평", SUB)]
    sk = (
        "(표지) 가람건설 주식회사\n(표지) | 결재 | 담당 | 검토 |\n(줄 1개)\n(목차) 목 차\n(목차) 1. 배경\n"
        "# 1. 배경\n· 본문\n## 1.1 세부\n| 가 | 나 |\n(줄 2개)\n(목록) 1. 가\n(목록) 2. 나\n(목록) 3. 다\n"
        "# 2. 현황\n| 구분 | 계획 |\n(줄 3개)"
    )
    o = build_outline(sk, docx=True)
    assert [(i.heading, i.mark, i.level, i.status, i.reason) for i in o.items] == [
        ("가람건설 주식회사", "cover", 1, "dropped", COVER),
        ("목 차", "toc", 1, "dropped", TOC),
        ("1. 배경", "toc", 1, "dropped", TOC),
        ("1. 배경", "heading", 1, "manual", "맞는 연결 자료가 없습니다"),
        ("1.1 세부", "heading", 2, "dropped", SUB),
        ("1. 가", "list", 3, "dropped", LIST),
        ("2. 나", "list", 3, "dropped", LIST),
        ("3. 다", "list", 3, "dropped", LIST),
        ("2. 현황", "heading", 1, "manual", "맞는 연결 자료가 없습니다 — 원본 표 열을 항목 지시에 남겼습니다"),
    ]
    by = {(i.mark, i.heading): i.table_columns for i in o.items}
    assert by[("cover", "가람건설 주식회사")] == ["결재", "담당", "검토"]   # 표지 줄의 표 — 항목의 표가 아니다
    assert by[("heading", "1.1 세부")] == ["가", "나"]                     # 싣지 않은 후보도 자기 표를 가진다
    assert by[("heading", "1. 배경")] == []                                # 아래 단계의 표를 잡지 않는다(R-T2)
    assert (o.tables_total, o.tables_with_columns) == (1, 1)


def test_long_text_has_no_duplicates(session, admin_user):                               # Review Focus 3 — 조사가 재현한 결함
    text = "\n".join(f"{i}. 항목 {i} 제목\n" + "가나다라 " * 60 for i in range(1, 13))       # 800자 조각 넷 이상
    row = files_store.save_upload(session, text.encode(), "긴_보고서.txt", admin_user)
    pieces = files_store.chunks_of(session, row.id)
    joined = chunk.join((c.locator, c.text) for c in pieces)
    assert len(pieces) >= 4 and joined == text                                           # 안전망 없이도 겹침이 없다
    o = build_outline(joined)
    assert [s.heading for s in o.sections] == [f"{i}. 항목 {i} 제목" for i in range(1, 13)]
    assert all(i.status != "dropped" for i in o.items)


def test_more_than_24_sections():                                                        # Review Focus 3
    o = build_outline("\n".join(f"{i}. 절 {i}\n글" for i in range(1, 41)))
    assert len(o.sections) == 24 and [i.reason for i in o.items[24:]] == ["항목 수 상한 24개를 넘어 싣지 않았습니다"] * 16


def test_same_title_twice():                                                             # Review Focus 4
    o = build_outline("1. 기타 사항\n글\n2. 지연 현황\n글\n3. 기타 사항\n글\n")
    assert [s.id for s in o.sections] == ["s1", "s2", "s3"]
    o = build_outline("1. 기타 사항\n1. 기타 사항\n글\n")
    assert len(o.sections) == 1 and o.items[1].reason == "같은 제목이 바로 앞에 있어 한 번만 넣었습니다"
    assert norm_title("## 3. 기타  사항") == norm_title("Ⅳ. 기타사항") == norm_title("(2) 기타 사항") == "기타사항"


def test_english_headings_bind():                                                        # Review Focus 5
    o = build_outline("# Executive Summary\ntext\n# Schedule Risk\ntext\n# Milestone Status\ntext\n# Site Photos\ntext\n")
    assert [s.data_binding for s in o.sections] == ["summary_prose", "delay_table", "milestone_table", "manual_input"]


def test_hand_number_levels_follow_the_kinds_that_appear():
    o = build_outline("Ⅰ. 개요\n1. 배경\n(1) 범위\nⅡ. 현황\n1. 공정\nⅢ. 계획\nⅣ. 기타\n")
    assert [(i.heading, i.level) for i in o.items] == [
        ("Ⅰ. 개요", 1), ("1. 배경", 2), ("(1) 범위", 3), ("Ⅱ. 현황", 1), ("1. 공정", 2), ("Ⅲ. 계획", 1), ("Ⅳ. 기타", 1)]
    assert [s.heading for s in o.sections] == ["Ⅰ. 개요", "Ⅱ. 현황", "Ⅲ. 계획", "Ⅳ. 기타"]


def test_a_table_does_not_send_an_unmatched_heading_to_wbs():
    # 「12. 기상 현황」은 Task 27 의 낱말 「기상」으로 이어졌다 — 못 맞춘 제목의 예는 「15. 발주처 요청사항」으로(R-11)
    assert infer_binding("15. 발주처 요청사항") == ("manual", "manual_input")
    assert infer_binding("3. 공종별 진도 현황") == ("table", "wbs_table")


def test_coverage_counts():
    # 계획의 (15, 15, 7, 8, 5) 를 정답 파일(R-A1)의 수로 고침
    o = _docx_outline("monthly")
    c = coverage_of(o, o.sections, "docx", "skipped")
    # 낱말 「계약조건」(Task 10)이 견본의 「10. 계약 조건 준수」를 condition_check 로 이어 bound 7 → 8 · manual 9 → 8(R-11)
    # 낱말 「전월대비」·「변경사항」(Task 16)이 견본의 「5. 전월 대비 변경 사항」을 changes_since 로 이어 bound 8 → 9 · manual 8 → 7(R-11)
    # 낱말 「추진실적」(Task 17)이 견본의 「4. 금월 추진 실적」을 period_actuals 로 이어 bound 9 → 10 · manual 7 → 6(R-11)
    # 낱말 「주공정」(Task 23)이 견본의 「7. 주공정 현황」을 critical_path 로 이어 bound 10 → 11 · manual 6 → 5(R-11)
    # 낱말 「자원」(Task 24)이 견본의 「11. 자원 투입 현황」을 resource_load 로 이어 bound 11 → 12 · manual 5 → 4(R-11)
    # 낱말 「기상」(Task 27)이 견본의 「12. 기상 현황」을 weather_notes 로 이어 bound 12 → 13 · manual 4 → 3(R-11)
    assert (c.headings_total, c.captured, c.bound, c.manual, c.dropped, c.order_kept) == (16, 16, 13, 3, 14, True)
    assert report_samples.summary({"coverage": c.model_dump()}) == report_samples.expected("monthly")["summary"]
    assert (c.source, c.llm) == ("docx", "skipped")
    c = coverage_of(o, list(reversed(o.sections)), "docx", "used")
    assert c.order_kept is False


def test_outline_item_defaults():
    item = LearnOutlineItem(order=1, level=9, heading="가", status="dropped")
    assert (item.decided_by, item.mark, item.table_columns, item.reason) == ("rule", "heading", [], "")
    with pytest.raises(ValueError):
        LearnOutlineItem(order=1, level=10, heading="가", status="dropped")


def test_heuristic_learn_names_the_template_after_the_document_title():
    md = "# ○○ 물류센터 월간 공정보고서\n\n## 1. 금월 공정 총평\n글\n\n## 2. 발주처 요청사항\n글\n"
    name, _, sections, _, _ = _heuristic_learn(md, "견본.md", None, None)
    assert name == "○○ 물류센터 월간 공정보고서" and [s.heading for s in sections] == ["1. 금월 공정 총평", "2. 발주처 요청사항"]
    assert _heuristic_learn(md, "견본.md", None, "내 양식")[0] == "내 양식"
    assert _heuristic_learn("1. 총평\n글\n", "견본.md", None, None)[0] == "견본 (월간 양식)"
    assert _heuristic_learn("본문만 있습니다\n", "견본.md", None, None)[2] == builtin_template("monthly").sections  # 항목 0 → 기본 양식


# ── Fix round 1(task-3-review.md) ─────────────────────────────────────────────
def test_norm_title_walks_leading_numbers_once(monkeypatch):  # I-1 — 앞 번호를 떼며 글을 다시 자르지 않는다
    seen: list[str] = []
    real = learn_outline._LEAD

    class Spy:
        def match(self, text, pos=0):
            seen.append(text)
            return real.match(text, pos)

    monkeypatch.setattr(learn_outline, "_LEAD", Spy())
    heading = "1. " * 3000 + "가"  # 약 9KB

    def stop(*_):
        raise TimeoutError("제목 정리가 5초를 넘었습니다")

    old = signal.signal(signal.SIGALRM, stop)
    signal.alarm(5)
    try:
        started = time.perf_counter()
        got = norm_title(heading)
        took = time.perf_counter() - started
    finally:
        signal.alarm(0)
        signal.signal(signal.SIGALRM, old)
    assert got == "가" and took < 1
    assert len(seen) == 3001 and all(t is seen[0] for t in seen)  # 같은 글에서 자리만 옮긴다(복사 0)


def test_docx_without_level_one_takes_the_shallowest_level():  # I-2 판정 — 후보가 있는데 항목 0 이 되지 않는다
    o = build_outline("## 1. 개요\n· 글\n## 2. 현황\n| 구분 | 계획 |\n(줄 2개)\n### 가. 세부\n· 글\n", docx=True)
    assert [(s.heading, s.data_binding) for s in o.sections] == [("1. 개요", "summary_prose"), ("2. 현황", "manual_input")]
    assert [(i.heading, i.reason) for i in o.items if i.status == "dropped"] == [("가. 세부", SUB)]


def test_docx_lines_split_only_on_newlines():  # M-1 — 읽개는 「\n」으로만 잇는다
    o = build_outline("# 1. 가\u2028나\n· 글\n# 2. 다\x85라\n", docx=True)
    assert [s.heading for s in o.sections] == ["1. 가\u2028나", "2. 다\x85라"]


def test_cover_text_line_starting_with_a_bar_stays():  # M-2 — 표 줄은 「(표지) | 」 로만 가린다
    o = build_outline("(표지) |가람| 보고\n(표지) | 결재 | 담당 |\n(줄 1개)\n# 1. 요약\n", docx=True)
    assert [(i.heading, i.mark, i.table_columns) for i in o.items] == [
        ("|가람| 보고", "cover", ["결재", "담당"]), ("1. 요약", "heading", [])]


def test_number_only_headings_are_not_the_same_title():  # M-3 — 정리한 글이 빈 제목끼리는 같다고 보지 않는다
    o = build_outline("# Ⅰ.\n· 글\n# Ⅱ.\n· 글\n", docx=True)
    assert [s.heading for s in o.sections] == ["Ⅰ.", "Ⅱ."]
