"""내보내기의 여덟째 대상 「마일스톤」(마일스톤 설계 6절): 켜짐/꺼짐 · 엑셀 책(「마일스톤」·「요약」).

책은 마일스톤 읽기 한 함수(milestones.service.read)의 값을 옮기기만 한다 — 칸 값이 읽기 API 의 값과 같은지 본다.
자료는 tests/milestone_kit.py(주 5일, 2027-03-01 시작, 일정 이름 「시험 일정」).
"""

import re
from dataclasses import replace
from datetime import date
from pathlib import Path
from urllib.parse import unquote

from app.programs.export.book_milestones import MILESTONE_HEAD
from app.programs.export.original import DRAFT_ONLY, MILESTONES_ONLY
from app.programs.milestones.sentence import EMPTY
from tests import milestone_kit as kit
from tests import schedules
from tests.programs.test_draft_review_api import make_draft
from tests.programs.test_export_api import _features, _same_cells, _stale, _workbook

FORMATS = ["xlsx", "pdf", "original", "docx"]


# Fix round 1: 「요약」 끝의 읽는 법 — 화면의 말(「+n일 초과」 · 「여유 n일」 · 「+n일 지연」 · 「n일 앞섬」)과 같은 뜻
# 사진 r2(R-39): 0 의 뜻도 화면의 말로(기한 대비 0 = 「당일」 · 완료 줄의 「기한 당일」, Plan 대비 0 = 「완료 · Plan 대로」)
READING = {
    "기한 대비(근무일)": "+ = 기한 초과(늦음), − = 여유, 0 = 기한 당일",
    "Plan 대비(근무일)": "+ = 지연, − = 앞섬, 0 = Plan 대로",
    "잔여일(달력일)": "달력일 기준",
}


def url(sid: int, end: str) -> str:
    return f"/api/schedules/{sid}/export/{'book/' if end in ('preview', 'file') else ''}{end}"


def preview(client, admin, sid: int, body: dict) -> dict:
    r = client.post(url(sid, "preview"), json=body, headers=admin)
    assert r.status_code == 200, r.text
    return r.json()


def milestones(client, admin, sid: int) -> dict:
    r = client.get(f"/api/schedules/{sid}/milestones", headers=admin)
    assert r.status_code == 200, r.text
    return r.json()


def api_row(api: dict, rid: str) -> dict:
    [row] = [r for r in api["rows"] if r["id"] == rid]
    return row


def facts(p: dict) -> dict:
    """「요약」 시트의 항목 | 값 → {항목: 값}."""
    [s] = [s for s in p["sheets"] if s["name"] == "요약"]
    return {r[0]["v"]: r[1]["v"] for r in s["rows"][1:]}


def cell(p: dict, sheet: str, key: str):
    assert sheet == "요약"
    return facts(p)[key]


def _target(body: dict) -> dict:
    return body["targets"][-1]


def test_options_list_the_eighth_target(client, session, admin):
    t = client.get(f"/api/schedules/{kit.late(session)}/export/options", headers=admin).json()["targets"]
    assert len(t) == 8 and (t[-1]["target"], t[-1]["label"], t[-1]["group"]) == ("milestones", "마일스톤", "진행·보고")
    f = t[-1]["formats"]
    assert f["xlsx"]["on"] and f["pdf"]["on"] and (f["original"], f["docx"]) == ({"on": False, "reason": MILESTONES_ONLY},) * 2


def test_draft_route_turns_it_off(client, session, admin):
    """초안의 길에서는 다른 대상처럼 네 형식 모두 꺼진다(DRAFT_ONLY)."""
    d = make_draft(session)
    body = client.get(f"/api/drafts/{d}/export/options", headers=admin).json()
    t = _target(body)
    assert t["target"] == "milestones"
    assert t["formats"] == {f: {"on": False, "reason": DRAFT_ONLY} for f in FORMATS}


def test_book_cells_are_the_api_values(client, session, admin):
    sid = kit.late(session)
    p = preview(client, admin, sid, {"target": "milestones"})
    api = milestones(client, admin, sid)
    assert [s["name"] for s in p["sheets"]] == ["마일스톤", "요약"] and p["all_sheets"] == ["마일스톤", "요약"]
    assert [c["v"] for c in p["sheets"][0]["rows"][0]] == list(MILESTONE_HEAD)
    assert [r[1]["v"] for r in p["sheets"][0]["rows"][1:]] == [r["name"] for r in api["rows"]]  # 줄은 API 의 차례
    row = p["sheets"][0]["rows"][2]  # M2
    # preflight 표 2 T5: M2 는 후행 M3 까지 여유 5일 — 크리티컬 아님(조건식 대신 값으로 못 박는다)
    assert api_row(api, "M2")["critical"] is False
    # 마일스톤 위젯 Task 2: 상태·종류 글을 새 말로, 「기한」 · 「기한 대비」 칸은 deadline · deadline_delta(기한 줄은 같은 값)
    # Task 10(R-30): 11칸 차례 = 화면 가 꼴 · PDF — 실적·예측 · 기한 · 기한 대비 · Plan · Plan 대비 · 잔여일
    assert [c["v"] for c in row] == ["▲ 지연 전망 · 2일", "골조 완료", "마일스톤 기한", "2027-03-24", "2027-03-22", 2,
                                     "2027-03-19", 3, 19, "", api_row(api, "M2")["reason_full"]]
    assert [c["k"] for c in row[3:9]] == ["date", "date", "number", "date", "number", "number"]
    assert row[7]["v"] == api_row(api, "M2")["plan_delta"]
    assert cell(p, "요약", "요약 문장") == api["summary"]["headline"]
    s = api["summary"]
    # 마일스톤 위젯 Task 2: 「요약」 이름표를 새 말로(용어 표 64)
    assert facts(p) == {
        "일정": "시험 일정", "버전": 2, "기준일": "2027-03-03", "요약 문장": s["headline"], "주요 위험": s["detail"],
        "기한 마일스톤": s["total"], "남은 기한 마일스톤": s["remaining"], "기한 내 전망": s["keeping"],
        "지연 전망(기한 마일스톤)": s["late"], "여유 부족(기한 마일스톤)": s["tight"], "완료(기한 마일스톤)": s["done"], **READING,
    }
    assert "_chain_ids" not in str(p)
    # 최종 검토 B-Minor: 크리티컬 칸 ● 는 모든 줄에서 API 의 critical 값과 같다
    assert [r[9]["v"] for r in p["sheets"][0]["rows"][1:]] == ["●" if r["critical"] else "" for r in api["rows"]]


# 최종 검토 B-(2): 기한이 없는 일정(basis "plan")의 「요약」 이름표는 한 문장과 같은 낱말 — Task 2 에서 「Plan 마일스톤」
def test_plan_basis_summary_says_plan_not_promise(client, session, admin):
    sid = kit.store(session, kit.base(), [])
    p = preview(client, admin, sid, {"target": "milestones"})
    s = milestones(client, admin, sid)["summary"]
    assert s["basis"] == "plan"
    f = facts(p)
    assert (f["Plan 마일스톤"], f["남은 Plan 마일스톤"], f["계획 내 전망"]) == (s["total"], s["remaining"], s["keeping"]) == (3, 3, 0)
    assert "기한 마일스톤" not in f and "남은 기한 마일스톤" not in f and "기한 내 전망" not in f


def test_plan_row_and_a_quiet_summary(client, session, admin):
    """Plan 줄(M1)의 칸은 API 의 값 그대로(기한 칸 = API 의 deadline — 비어 있음) · detail 이 없으면 「주요 위험」 줄이 없다."""
    sid = kit.late(session)
    p = preview(client, admin, sid, {"target": "milestones"})
    m1 = api_row(milestones(client, admin, sid), "M1")
    # Task 2: 기한 없는 줄의 「기한」 칸은 빈칸(설계 4절), 종류는 「Plan」
    assert [c["v"] for c in p["sheets"][0]["rows"][1][:5]] == [f"{m1['glyph']} {m1['status_text']}", "기초 완료", "Plan", m1["forecast"], m1["deadline"]]
    q = preview(client, admin, kit.quiet(session), {"target": "milestones"})
    assert "주요 위험" not in facts(q) and facts(q)["요약 문장"] == "남은 기한 마일스톤 3개 모두 기한 내 전망"


def test_sheet_head_and_blank_deadline_cells(client, session, admin):
    """마일스톤 위젯 Task 10(R-30): 11칸 · 화면 가 꼴과 같은 차례, 기한 없는 줄(M1)의 기한 · 기한 대비 · 잔여일 칸은 빈칸 · Plan 대비는 수."""
    sid = kit.late(session)
    p = preview(client, admin, sid, {"target": "milestones"})
    rows = p["sheets"][0]["rows"]
    assert tuple(c["v"] for c in rows[0]) == MILESTONE_HEAD == (
        "상태", "마일스톤", "기한 종류", "실적·예측", "기한", "기한 대비(근무일)", "Plan", "Plan 대비(근무일)", "잔여일(달력일)",
        "크리티컬", "사유")
    assert len(rows[0]) == 11
    m1 = rows[1]
    assert m1[1]["v"] == "기초 완료"
    assert [m1[i]["v"] for i in (4, 5, 8)] == [None, None, None]
    assert (m1[3]["v"], m1[6]["v"], m1[7]["v"]) == ("2027-03-10", "2027-03-05", 3)  # Plan 대비는 수 칸(수 서식은 시트 규칙 그대로)


def test_difference_columns_carry_their_sign_and_a_reading_guide(client, session, admin, tmp_path):
    """Fix round 1: 두 차이 칸은 부호가 늘 보이는 서식, 부호의 뜻은 「요약」에. 값은 서버 필드 그대로(M2 +2/+3 늦음 · M3 −7 여유)."""
    sid = kit.late(session)
    p = preview(client, admin, sid, {"target": "milestones"})
    api = milestones(client, admin, sid)
    assert [(api_row(api, i)["deadline_delta"], api_row(api, i)["plan_delta"]) for i in ("M1", "M2", "M3")] == [
        (None, 3), (2, 3), (-7, 3)]
    assert [(r[5]["v"], r[7]["v"]) for r in p["sheets"][0]["rows"][1:]] == [(None, 3), (2, 3), (-7, 3)]
    wb = _workbook(client.post(url(sid, "file"), json={"target": "milestones", "token": p["token"]}, headers=admin))
    for r in wb["마일스톤"].iter_rows(min_row=2):
        assert r[5].number_format == r[7].number_format == "+0;-0;0"
        assert r[8].number_format == "General"
    assert {k: facts(p)[k] for k in READING} == READING


def test_head_words_match_the_screen():
    """R-30: 칸 이름 글자와 차례는 화면(format.ts 의 COL · shape.ts 의 ALL)과 같다 — 단위 꼬리표(근무일 · 달력일)만 엑셀이 더한다."""
    root = Path(__file__).parents[3] / "frontend/src"
    src = (root / "shared/milestones/format.ts").read_text(encoding="utf-8")
    col = dict(re.findall(r"(\w+): '([^']+)'", src[src.index("export const COL"):src.index("as const")]))
    shape = (root / "programs/progress/milestones/shape.ts").read_text(encoding="utf-8")
    m = re.search(r"const ALL[^=]*=\s*\[([^\]]+)\]", shape)
    assert m, "shape.ts 에서 ALL 배열을 못 찾음"
    keys = re.findall(r"'(\w+)'", m.group(1))
    assert len(keys) == 11, f"화면 가 꼴 칸이 11개가 아님: {keys}"
    want = [col[k] for k in keys]
    got = [h.split("(")[0] for h in MILESTONE_HEAD]
    assert got == want, f"엑셀 머리 {got} 가 화면(차례·낱말) {want} 와 다름"
    assert len(set(MILESTONE_HEAD)) == 11


def test_summary_labels(client, session, admin):
    """「요약」 이름표(용어 표 64): 기한 마일스톤이 있으면 「기한 …」, 하나도 없으면 「Plan 마일스톤 · 남은 Plan 마일스톤 · 계획 내 전망」."""
    labels = list(facts(preview(client, admin, kit.late(session), {"target": "milestones"})))
    # 사진 r2(R-45): 「요약」의 세 수는 기한 마일스톤만 센 수(summary)다 — 화면 칩(「▲ 지연 전망 n」 · 표의 줄 수 counts)과 다른 수라
    # 같은 이름표를 쓰지 않는다. 이름표 뒤에 센 범위를 붙인다(용어 표 64 의 낱말로)
    assert labels == ["일정", "버전", "기준일", "요약 문장", "주요 위험", "기한 마일스톤", "남은 기한 마일스톤", "기한 내 전망",
                      "지연 전망(기한 마일스톤)", "여유 부족(기한 마일스톤)", "완료(기한 마일스톤)", *READING]
    plan = list(facts(preview(client, admin, kit.store(session, kit.base(), []), {"target": "milestones"})))
    assert plan[5:11] == ["Plan 마일스톤", "남은 Plan 마일스톤", "계획 내 전망", "지연 전망(Plan 마일스톤)", "여유 부족(Plan 마일스톤)", "완료(Plan 마일스톤)"]


def test_summary_counts_are_not_the_screen_chip_counts_under_the_same_label(client, session, admin):
    """사진 r2(R-45): late 일정은 화면 칩 「▲ 지연 전망」이 Plan 줄까지 센 2(counts), 「요약」은 기한 마일스톤만 센 1(summary) —
    두 수가 다르면 「요약」에는 맨 「지연 전망」 이름표가 없다."""
    sid = kit.late(session)
    api = milestones(client, admin, sid)
    assert api["counts"]["late"] != api["summary"]["late"]
    f = facts(preview(client, admin, sid, {"target": "milestones"}))
    assert "지연 전망" not in f and f["지연 전망(기한 마일스톤)"] == api["summary"]["late"]


def test_file_equals_the_preview_and_the_name(client, session, admin):
    sid = kit.late(session)
    p = preview(client, admin, sid, {"target": "milestones"})
    r = client.post(url(sid, "file"), json={"target": "milestones", "token": p["token"]}, headers=admin)
    wb = _workbook(r)
    assert wb.sheetnames == ["마일스톤", "요약"]
    assert _same_cells(p, wb) > 40
    name = "시험 일정_v2_마일스톤_2027-03-03.xlsx"
    assert p["file_name"] == name and unquote(r.headers["content-disposition"].split("''", 1)[1]) == name


def test_assumed_data_date_says_so(client, session, admin):
    """일정에 Data Date 가 없으면 기준일 칸은 「… (오늘로 가정)」 글(공정률 책과 같은 꼴) — 날짜는 읽기 API 의 것."""
    sid = kit.store(session, kit.base(), [], slip=False)
    p = preview(client, admin, sid, {"target": "milestones"})
    api = milestones(client, admin, sid)
    assert api["data_date_assumed"] is True
    assert facts(p)["기준일"] == f"{api['data_date']} (오늘로 가정)"


def test_stale_token_is_refused(client, session, admin):  # Review Focus 4
    sid = kit.late(session)
    p = preview(client, admin, sid, {"target": "milestones"})
    kit.delay(session, sid, "A", 3, "비로 타설 중지", date(2027, 3, 3))  # 반영된 지연 한 줄 → 사유 칸이 바뀐다
    assert _stale(client.post(url(sid, "file"), json={"target": "milestones", "token": p["token"]}, headers=admin))
    again = preview(client, admin, sid, {"target": "milestones"})["token"]
    assert again != p["token"]
    assert client.post(url(sid, "file"), json={"target": "milestones", "token": again}, headers=admin).status_code == 200


def test_formula_like_names_stay_text(client, session, admin):  # Review Focus 3
    acts = tuple(replace(a, name={"M2": "=1+1", "A": "+82 현장"}.get(a.id, a.name)) for a in kit.base().activities)
    sid = kit.store(session, replace(kit.base(), activities=acts),
                    [kit.cond("finish_by", "2027-04-09"), kit.cond("milestone_by", "2027-03-22", "M2")])
    kit.delay(session, sid, "A", 3, "=1+1", date(2027, 3, 3))
    p = preview(client, admin, sid, {"target": "milestones"})
    wb = _workbook(client.post(url(sid, "file"), json={"target": "milestones", "token": p["token"]}, headers=admin))
    row = next(r for r in wb["마일스톤"].iter_rows(min_row=2) if r[1].value == "=1+1")
    assert (row[1].data_type, row[1].value) == ("s", "=1+1")
    # 마일스톤 위젯 Task 2(용어 표 37): 사유 속 사건은 괄호 안 — 「… 3일 지연(=1+1)」
    assert row[10].data_type == "s" and row[10].value.startswith("+82 현장") and row[10].value.endswith("(=1+1)")


def test_download_and_print_are_logged(client, session, admin):
    sid = kit.late(session)
    assert client.post(url(sid, "file"), json={"target": "milestones"}, headers=admin).status_code == 200
    assert client.post(url(sid, "printed"), json={"target": "milestones"}, headers=admin).status_code == 204
    assert [r.feature for r in _features(session)] == ["내보내기 · 마일스톤 · 엑셀", "내보내기 · 마일스톤 · 인쇄용 PDF"]


def test_schedule_without_milestones_gives_a_head_only_sheet(client, session, admin):
    sid = kit.store(session, schedules.sample(), [], slip=False)
    p = preview(client, admin, sid, {"target": "milestones"})
    assert p["sheets"][0]["total_rows"] == 1
    assert cell(p, "요약", "요약 문장") == EMPTY
    assert client.post(url(sid, "file"), json={"target": "milestones", "token": p["token"]}, headers=admin).status_code == 200


def test_sheet_choice_and_file_name_option(client, session, admin):
    """다른 대상과 같은 옵션: 시트 고르기(모르는 이름 422) · 파일 이름."""
    sid = kit.late(session)
    p = preview(client, admin, sid, {"target": "milestones", "options": {"sheets": ["요약"], "file_name": "현황"}})
    assert [s["name"] for s in p["sheets"]] == ["요약"] and p["file_name"] == "현황.xlsx"
    r = client.post(url(sid, "preview"), json={"target": "milestones", "options": {"sheets": ["zzz"]}}, headers=admin)
    assert r.status_code == 422 and r.json()["code"] == "export_sheets"


def test_summary_label_column_fits_the_longest_label(client, session, admin):
    """검토 m-7: 「요약」 첫 칸 폭(엑셀 글자 폭 — 한글 · 기호 2, ASCII 1)이 가장 긴 이름표 「여유 부족(기한 마일스톤)」보다 좁아 잘렸다."""
    p = preview(client, admin, kit.late(session), {"target": "milestones"})
    [s] = [s for s in p["sheets"] if s["name"] == "요약"]
    need = max(sum(2 if ord(ch) > 0x7F else 1 for ch in str(r[0]["v"])) for r in s["rows"])
    assert s["widths"][0] >= need >= 24
