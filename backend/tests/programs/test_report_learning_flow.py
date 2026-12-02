"""견본 Word → 학습 → 저장 → 생성 → HTML · Word 내보내기까지 서버 수로 확인(양식 학습 Task 5).

수 · 제목 · 열 이름은 모두 정답 파일(report_samples.expected)에서 읽는다(판정 R-A1). conftest 는 가짜 LLM 을 켜지 않고 LLM 연결도
없으므로 규칙만의 길은 coverage.llm == "failed"(판정 R-X1) 이고, 에이전트 길은 대본 LLM(test_report_learner.scripted)을 쓴다.
"""

import io
import json
import os
import zipfile
from datetime import date
from pathlib import Path
from xml.etree import ElementTree
from xml.sax.saxutils import escape

import pytest
from sqlalchemy import select

from app.llm import fake as llm_fake
from app.programs.reports import bindings
from app.programs.reports.bindings import delay_analysis, period_actuals
from app.store.tables import ReportTemplate
from tests import milestone_kit, report_samples, schedules
from tests.programs.test_report_learner import (
    DOWN,
    UP,
    _agree,
    _answer,
    _cid,
    _sec,
    scripted,
)


@pytest.fixture(autouse=True)
def _no_fake_llm_from_the_shell(monkeypatch):
    """T5 minor: 셸에 CHRONOS_FAKE_LLM=1 이 있어도 이 시험의 「연결 없음 → failed」 단언이 깨지지 않게."""
    monkeypatch.delenv("CHRONOS_FAKE_LLM", raising=False)


def _schedule(session) -> int:
    sid = schedules.store(session, schedules.sample())
    session.commit()
    return sid


def _upload(client, admin, name: str) -> int:
    res = client.post("/api/files", headers=admin, files=[("files", (f"{name}_sample.docx",
                      report_samples.path(name).read_bytes(), "application/octet-stream"))])
    assert res.status_code == 200, res.text
    return res.json()["items"][0]["file_id"]


def _learn(client, admin, sid, fid) -> dict:
    res = client.post("/api/reports/templates/learn", headers=admin, json={"file_id": fid, "schedule_id": sid})
    assert res.status_code == 200, res.text
    return res.json()


def _save_and_generate(client, admin, sid, fid, learned) -> tuple[dict, dict]:
    res = client.post("/api/reports/templates", headers=admin, json={
        "schedule_id": sid, "cadence": learned["suggested_cadence"], "name": learned["suggested_name"], "is_default": True,
        "source_file_id": fid, "source_file_name": learned["source_file_name"], "sections": learned["sections"],
        "style": learned["style"]})
    assert res.status_code in (200, 201), res.text
    tpl = res.json()
    res = client.post(f"/api/schedules/{sid}/reports", headers=admin, json={"cadence": tpl["cadence"], "template_id": tpl["id"]})
    assert res.status_code in (200, 201), res.text
    return tpl, res.json()


def _exports(client, admin, sid, rep) -> tuple[str, bytes]:
    html = client.get(f"/api/schedules/{sid}/reports/{rep['id']}/export?format=html", headers=admin)
    docx = client.get(f"/api/schedules/{sid}/reports/{rep['id']}/export?format=docx", headers=admin)
    assert html.status_code == 200 and docx.status_code == 200
    return html.text, docx.content


W = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
FAILED = "자료를 읽지 못했습니다"


def _paragraphs(docx: bytes) -> list[str]:
    """python-docx 는 이 저장소의 의존성이 아니다 — 표준 라이브러리로 열어 문단 글을 읽는다."""
    root = ElementTree.fromstring(zipfile.ZipFile(io.BytesIO(docx)).read("word/document.xml"))
    return ["".join(t.text or "" for t in p.iter(f"{W}t")) for p in root.iter(f"{W}p")]


def _in_order(text: str, headings: list[str]) -> bool:
    at = 0
    for h in headings:
        at = text.find(h, at)
        if at < 0:
            return False
        at += len(h)
    return True


def _check_exports(html: str, docx: bytes, headings: list[str]) -> None:
    doc_xml = zipfile.ZipFile(io.BytesIO(docx)).read("word/document.xml").decode()
    ElementTree.fromstring(doc_xml)
    for h in headings:
        assert h in html and h.replace("&", "&amp;") in doc_xml
    paras = _paragraphs(docx)
    got = [h for h in headings if any(h in p for p in paras)]
    assert got == headings and _in_order("\n".join(paras), headings)  # Word 가 열리고 절 제목이 차례대로 있다
    assert _in_order(html, headings)


@pytest.mark.parametrize("name", ["monthly", "monthly_resaved", "quarterly"])
def test_sample_learns_saves_generates_and_exports(client, session, admin, name):
    e = report_samples.expected(name)
    c = e["coverage"]
    heads = [x["heading"] for x in e["sections"]]
    sid = _schedule(session)
    fid = _upload(client, admin, name)
    learned = _learn(client, admin, sid, fid)
    cov = learned["coverage"]
    # 판정 R-X1: 이 시험 환경에는 LLM 연결이 없다 — 실제 값은 failed(규칙만)
    assert cov == {**c, "llm": "failed", "source": "docx"}
    assert cov["headings_total"] == cov["captured"] == len(heads) and cov["order_kept"] is True
    assert cov["tables_with_columns"] == cov["tables_total"]
    assert [s["heading"] for s in learned["sections"]] == heads
    assert learned["suggested_name"] == e["title"] and learned["saved_template"] is None
    assert report_samples.summary(learned) == e["summary"]
    # outline: 정답의 후보(절 + 싣지 않음)를 한 번씩, 싣지 않음에는 까닭이 있다
    key = {x["order"]: x["heading"] for x in e["sections"] + e["dropped"]}
    out = learned["outline"]
    assert [(i["order"], i["heading"]) for i in out] == sorted(key.items())
    assert {i["order"] for i in out if i["status"] != "dropped"} == {x["order"] for x in e["sections"]}
    assert all(i["reason"] for i in out if i["status"] == "dropped") and cov["dropped"] == len(e["dropped"])
    assert not session.scalars(select(ReportTemplate)).all()  # 학습만으로는 저장되지 않는다

    tpl, rep = _save_and_generate(client, admin, sid, fid, learned)
    assert [b["heading"] for b in rep["blocks"]] == heads == [s["heading"] for s in tpl["sections"]]
    for b, x in zip(rep["blocks"], e["sections"], strict=True):
        assert b["data_binding"] == x["binding"]
        if x["binding"] == "manual_input":
            assert b["text"] == "" and b["table"] is None  # 못 맞춘 절은 빈 칸 — 틀린 자료가 들어가지 않는다
    html, docx = _exports(client, admin, sid, rep)
    _check_exports(html, docx, heads)
    # 고침 1(M1): 내보낸 HTML · Word 어디에도 실패 줄이 없다 — 이은 절은 그 블록의 lead 또는 그 블록 자신의 빈 글이 실린다
    doc_xml = zipfile.ZipFile(io.BytesIO(docx)).read("word/document.xml").decode()
    assert FAILED not in html and FAILED not in doc_xml
    for b in rep["blocks"]:
        if b["data_binding"] in bindings.BUILDERS:
            shown = b["lead"] or b["text"]
            assert shown and not shown.startswith(FAILED), b["heading"]
            assert escape(shown) in html and escape(shown) in doc_xml, b["heading"]
    if outdir := os.environ.get("REPORT_FLOW_OUT"):
        (Path(outdir) / f"{name}.docx").write_bytes(docx)  # Task 9 가 열어 본다
    print(report_samples.summary(learned))


def test_table_columns_survive_into_the_generated_report(client, session, admin):
    e = report_samples.expected("monthly")
    sid = milestone_kit.late(session)  # 고침 1(M6): A 가 3/1 에 실제로 착수한 일정 — ⑭ 의 표가 반드시 있다(없으면 아래 단언이 실패)
    session.commit()
    milestone_kit.delay(session, sid, "B", 2, "자재 반입 지연", date(2027, 3, 11), status="open")  # ⑥ 의 표 1 이 있게(Task 28)
    fid = _upload(client, admin, "monthly")
    learned = _learn(client, admin, sid, fid)
    _, rep = _save_and_generate(client, admin, sid, fid, learned)
    # 새 연결 자료의 표는 `table` 이 아니라 `tables` 에 있다 — 있으면 첫 표의 열을 읽는다(preflight B3)
    cols = {b["heading"]: (b["tables"][0]["columns"] if b["tables"] else b["table"]["columns"])
            for b in rep["blocks"] if b["tables"] or b["table"]}
    # Task 28: ⑥ delay_analysis(「9. 지연 분석 및 만회 대책」)와 ⑭ period_actuals 가 학습한 열을 따른다(설계 4.2 의 낱말표).
    # 다만 견본 「4. 금월 추진 실적」의 열(구분 · 작업 · 착수일 · 완료일 · 비고)은 ⑭ 의 기본 열 여섯 가운데 둘만 맞아(절반 미만) 기본 열
    # 그대로다 — 틀린 칸보다 낫다(fit_columns 의 규칙). 그래서 ⑭ 는 기대에서 빼고 아래에서 따로 본다
    # ⑨ resource_load(Task 24 가 「11. 자원 투입 현황」에 이음)는 설계상 학습한 열을 따르지 않는다 — 열은 그림 창의 표 그대로
    # 실행 확인 4(abc-fix 7): ⑥ 「9. 지연 분석 및 만회 대책」의 열(작업 · 귀책 · 준공 영향 · 조치)은 「조치」가 상태가 아니라 셋만 맞아
    # (7 가운데) 기본 열로 돌아간다 — 기대에서 빼고 아래에서 따로 본다
    want = {x["heading"]: x["columns"] for x in e["sections"]
            if x["columns"] and x["binding"] not in ("manual_input", "period_actuals", "resource_load", "delay_analysis")}
    assert want, "정답에 표 열이 있는 이은 절이 있어야 한다"
    actuals = next(b for b in rep["blocks"] if b["heading"] == "4. 금월 추진 실적")
    assert actuals["data_binding"] == "period_actuals" and not actuals["text"].startswith("자료를 읽지 못했습니다")
    assert actuals["tables"] and actuals["tables"][0]["rows"] and actuals["tables"][0]["columns"] == period_actuals.COLUMNS
    # 고침 1(M3): 열을 따르지 못한 절은 학습 결과의 알림에 글로 남는다(⑭ 는 뜻이 안 맞아서)
    assert ("「4. 금월 추진 실적」의 원본 표 열(구분 · 작업 · 착수일 · 완료일 · 비고)은 따르지 못해 「기간 안의 실적」의 기본 열로 만듭니다"
            in learned["notes"])
    assert not [n for n in learned["notes"] if "11. 자원 투입 현황" in n]  # 고침 2: 열 고정 자료(⑨)는 알리지 않는다
    assert not [n for n in learned["notes"] if "3. 공종별 진도 현황" in n]  # 따른 절은 알리지 않는다
    assert ("「9. 지연 분석 및 만회 대책」의 원본 표 열(작업 · 귀책 · 준공 영향 · 조치)은 따르지 못해 「지연 분석과 만회안 효과」의 기본 열로 만듭니다"
            in learned["notes"])
    delays = next(b for b in rep["blocks"] if b["heading"] == "9. 지연 분석 및 만회 대책")
    assert delays["data_binding"] == "delay_analysis" and not delays["text"].startswith("자료를 읽지 못했습니다")
    assert delays["tables"][0]["columns"] == delay_analysis.DELAY_COLUMNS
    for h, columns in want.items():
        assert cols[h] == columns, h


def test_agent_choice_reaches_template_report_and_exports(client, session, admin, monkeypatch):
    e = report_samples.expected("monthly")
    promoted, removed = "3.1 토목 공사", "15. 발주처 요청사항"
    answer = _agree("monthly")
    answer = [s for s in answer if s["candidate"] != _cid("monthly", removed)]
    answer.insert(3, _sec(_cid("monthly", promoted), "wbs_table", reason="토목은 따로 보고한다"))
    scripted(monkeypatch, session, _answer(answer, name=e["title"], tone=e["tone"],
             not_sections=[{"candidate": _cid("monthly", removed), "reason": "매달 바뀌는 요청이다"}]))
    sid = _schedule(session)
    fid = _upload(client, admin, "monthly")
    learned = _learn(client, admin, sid, fid)
    heads = [x["heading"] for x in e["sections"] if x["heading"] != removed]
    heads.insert(heads.index("3. 공종별 진도 현황") + 1, promoted)
    assert learned["coverage"]["llm"] == "used" and [s["heading"] for s in learned["sections"]] == heads
    by = {i["heading"]: i for i in learned["outline"]}
    assert (by[promoted]["status"], by[promoted]["decided_by"]) == ("bound", "agent") and UP in by[promoted]["reason"]
    assert (by[removed]["status"], by[removed]["decided_by"]) == ("dropped", "agent") and DOWN in by[removed]["reason"]
    assert [i["heading"] for i in learned["outline"] if i["decided_by"] == "agent"] == [promoted, removed]
    assert not session.scalars(select(ReportTemplate)).all()

    monkeypatch.setattr(llm_fake, "enabled", lambda: True)  # 생성의 요약 글은 코드 문안 — 대본은 학습에만 쓴다
    tpl, rep = _save_and_generate(client, admin, sid, fid, learned)
    assert [s["heading"] for s in tpl["sections"]] == heads and [b["heading"] for b in rep["blocks"]] == heads
    assert next(b for b in rep["blocks"] if b["heading"] == promoted)["data_binding"] == "wbs_table"
    html, docx = _exports(client, admin, sid, rep)
    _check_exports(html, docx, heads)
    assert removed not in html and removed not in zipfile.ZipFile(io.BytesIO(docx)).read("word/document.xml").decode()
    json.dumps(rep)  # 직렬화 가능
