"""옛 보고서 · 옛 양식이 지금 내는 출력을 고정한다(뒤 Task 가 「옛 것이 그대로」를 이것으로 증명한다).

고정 입력: frontend/src/shared/reports/__fixtures__/old_report.json (새 칸이 없는 블록 17개(연결 자료 10가지 · 자동 문안 · 빈 표 · 빈 직접 입력 · 점 없는/14개/13개 차트 · 학습 양식 모양 표) · 양식 10절).
고정 출력: tests/fixtures/reports/old_report.body.html (<body> ~ </body>) · old_report.style.css(<style> 한 덩이 = PDF 인쇄 모양) · old_report.document.xml (word/document.xml).
시계 · 무작위 · LLM 이 닿지 않는다: 출력에 시각이 없고(ReportRow 의 created_at 은 그리지 않는다), Word 는 zip 바이트가
아니라 document.xml 만 비교한다(zip 항목의 시각을 피한다).
다시 쓰기: CHRONOS_WRITE_GOLDEN=1 로 돌리면 고정 자료를 쓰고 시험은 일부러 실패한다(켜 둔 채로 통과하지 못한다).
"""

import io
import json
import os
import zipfile
from pathlib import Path
from types import SimpleNamespace

import pytest
from pydantic import ValidationError

from app.programs.reports import export
from app.programs.reports.schemas import ReportBlock, ReportTable, TemplateSection
from app.store.tables import ReportRow, ReportTemplate

ROOT = Path(__file__).resolve().parents[3]
OLD = json.loads((ROOT / "frontend/src/shared/reports/__fixtures__/old_report.json").read_text(encoding="utf-8"))
FIX = Path(__file__).resolve().parents[1] / "fixtures" / "reports"
WRITE = os.environ.get("CHRONOS_WRITE_GOLDEN") == "1"


def _row() -> SimpleNamespace:
    """ReportRow 꼴(export 가 읽는 칸만)."""
    return SimpleNamespace(**OLD["report"], blocks_json=OLD["blocks"])


def body_of(html: str) -> str:
    return html[html.index("<body>") : html.index("</body>") + len("</body>")]


def style_of(html: str) -> str:
    """PDF 는 이 HTML 을 브라우저가 인쇄한 것 — 인쇄 모양(@page · @media print · KPI 격자 · 표 쪽 나눔)은 <style> 에 있다."""
    return html[html.index("<style>") : html.index("</style>") + len("</style>")] + "\n"


def document_xml(docx: bytes) -> str:
    with zipfile.ZipFile(io.BytesIO(docx)) as z:
        return z.read("word/document.xml").decode("utf-8")


def _assert_golden(pairs: dict[str, str]) -> None:
    if WRITE:
        for name, actual in pairs.items():
            (FIX / name).write_text(actual, encoding="utf-8")
        pytest.fail("CHRONOS_WRITE_GOLDEN=1 — 고정 자료를 다시 썼다. 환경 변수를 끄고 git diff 로 확인한 뒤 다시 돌린다.")
    for name, actual in pairs.items():
        assert actual == (FIX / name).read_text(encoding="utf-8"), name


def test_old_blocks_render_the_same_html_and_word():
    assert OLD["blocks"][2]["data_binding"] == "wbs_table"  # 블록 차례: 0 prose · 1 kpi · 2 WBS 표 · 3 지연 표(줄 없음) · 4 S-커브 · 5 SPI · 6 manual · 7~16 나머지 연결 자료와 가장자리 경로
    _assert_golden(
        {
            "old_report.body.html": body_of(export.render_html(_row(), "가상 현장")),
            "old_report.style.css": style_of(export.render_html(_row(), "가상 현장")),
            "old_report.document.xml": document_xml(export.render_docx(_row(), "가상 현장")),
        }
    )


def test_old_blocks_render_the_same_after_a_round_trip_through_the_model():
    """Task 3 검토 · Task 5: 저장 · 읽기를 거친 옛 블록(새 칸의 기본값 lead "" · tables [] · width "full" 이 붙은 것)도 옛 출력 그대로.
    고정 자료를 다시 쓰지 않고 읽기만 한다."""
    blocks = [ReportBlock.model_validate(b).model_dump() for b in OLD["blocks"]]
    assert all(b["lead"] == "" and b["tables"] == [] and b["width"] == "full" for b in blocks)
    row = SimpleNamespace(**OLD["report"], blocks_json=blocks)
    assert body_of(export.render_html(row, "가상 현장")) == (FIX / "old_report.body.html").read_text(encoding="utf-8")
    assert document_xml(export.render_docx(row, "가상 현장")) == (FIX / "old_report.document.xml").read_text(encoding="utf-8")


def test_old_report_row_opens(client, session, admin, sid):
    r = OLD["report"]
    row = ReportRow(schedule_id=sid, template_id=None, status="draft", blocks_json=OLD["blocks"], style_json={}, **r)
    session.add(row)
    session.commit()
    rid = row.id
    got = client.get(f"/api/schedules/{sid}/reports/{rid}", headers=admin).json()
    assert [b["heading"] for b in got["blocks"]] == [b["heading"] for b in OLD["blocks"]]
    for old, new in zip(OLD["blocks"], got["blocks"], strict=True):
        assert all(new[k] == v for k, v in old.items())  # 옛 칸은 값까지 그대로(새 칸은 더해져도 된다)
    exported = client.get(f"/api/schedules/{sid}/reports/{rid}/export?format=html", headers=admin)
    assert exported.status_code == 200
    assert [h for h in (f"<h2>{b['heading']}</h2>" for b in OLD["blocks"]) if h in exported.text] == [f"<h2>{b['heading']}</h2>" for b in OLD["blocks"]]


def test_old_template_row_opens_and_generates(client, session, admin, sid, monkeypatch):
    monkeypatch.setenv("CHRONOS_FAKE_LLM", "1")  # 실제 LLM 을 부르지 않는다
    tpl = ReportTemplate(
        schedule_id=sid, cadence="monthly", name="옛 양식", is_default=False, sections_json=OLD["sections"], style_json=OLD["style"], created_by="가상 작성자"
    )
    session.add(tpl)
    session.commit()
    tid = tpl.id

    listed = client.get(f"/api/reports/templates?schedule_id={sid}", headers=admin)
    assert listed.status_code == 200
    body = listed.json()
    mine = next(t for t in body["current_project"] if t["id"] == tid)
    assert (mine["name"], mine["cadence"], mine["is_default"]) == ("옛 양식", "monthly", False)
    assert all(mine["style"][k] == v for k, v in OLD["style"].items())  # 옛 칸은 값까지 그대로
    assert len(mine["sections"]) == len(OLD["sections"])
    for old, new in zip(OLD["sections"], mine["sections"], strict=True):
        assert all(new[k] == v for k, v in old.items())  # 옛 칸은 값까지 그대로
    assert {"monthly", "quarterly"} <= {b["builtin_key"] for b in body["builtins"]}

    made = client.post(f"/api/schedules/{sid}/reports", headers=admin, json={"cadence": "monthly", "template_id": tid})
    assert made.status_code == 200, made.text
    assert [b["heading"] for b in made.json()["blocks"]] == [s["heading"] for s in OLD["sections"]]


# ── Task 3: 새 칸(width · lead · tables)과 느슨한 읽기 ──


def test_new_fields_default_and_old_json_reads_unchanged():
    blk = ReportBlock.model_validate(OLD["blocks"][2])
    assert (blk.width, blk.lead, blk.tables) == ("full", "", [])
    assert blk.table == OLD["blocks"][2]["table"]
    dumped = blk.model_dump()
    assert all(dumped[k] == v for k, v in OLD["blocks"][2].items())  # 옛 칸은 값까지 그대로
    assert TemplateSection.model_validate(OLD["sections"][0]).width == "full"
    assert ReportTable().model_dump() == {"caption": "", "columns": [], "groups": [], "rows": [], "more": 0, "note": "", "row_links": []}


def _gone_sections() -> list[dict]:
    sections = [dict(s) for s in OLD["sections"]]
    sections[1] = {"id": "sx", "heading": "되돌려진 항목", "block_kind": "table", "data_binding": "gone_binding", "table_columns": ["가", "나"], "section_prompt": ""}
    return sections


def test_unknown_binding_in_a_stored_template_reads_as_manual(client, session, admin, sid, caplog):
    tpl = ReportTemplate(
        schedule_id=sid, cadence="monthly", name="되돌린 양식", is_default=False, sections_json=_gone_sections(), style_json=OLD["style"], created_by="가상 작성자"
    )
    session.add(tpl)
    session.commit()
    tid = tpl.id
    with caplog.at_level("WARNING"):
        listed = client.get(f"/api/reports/templates?schedule_id={sid}", headers=admin)
    assert listed.status_code == 200
    mine = next(t for t in listed.json()["current_project"] if t["id"] == tid)
    assert mine["sections"][1] == {
        "id": "sx", "heading": "되돌려진 항목", "block_kind": "manual", "data_binding": "manual_input",
        "table_columns": ["가", "나"], "section_prompt": "", "width": "full",
    }  # fmt: skip
    assert mine["sections"][0] == {**OLD["sections"][0], "width": "full"}  # 나머지 절은 그대로
    assert len([r for r in caplog.records if "gone_binding" in r.getMessage()]) == 1  # 말없이 바꾸지 않는다 — 양식 하나에 한 번
    session.expire_all()
    assert session.get(ReportTemplate, tid).sections_json[1]["data_binding"] == "gone_binding"  # 읽기는 저장을 바꾸지 않는다


@pytest.mark.parametrize("bad", [["x"], 7, None, {"a": 1}])
def test_non_string_stored_binding_reads_as_manual(client, session, admin, sid, bad):
    secs = _gone_sections()
    secs[1] = {**secs[1], "data_binding": bad}
    session.add(ReportTemplate(schedule_id=sid, cadence="monthly", name="깨진 양식", is_default=False, sections_json=secs, style_json=OLD["style"], created_by="가"))
    session.commit()
    listed = client.get(f"/api/reports/templates?schedule_id={sid}", headers=admin)
    assert listed.status_code == 200
    mine = next(t for t in listed.json()["current_project"] if t["name"] == "깨진 양식")
    assert (mine["sections"][1]["data_binding"], mine["sections"][1]["block_kind"]) == ("manual_input", "manual")


def _add_gone_template(session, sid, default):
    tpl = ReportTemplate(
        schedule_id=sid, cadence="monthly", name="되돌린 양식", is_default=default, sections_json=_gone_sections(), style_json=OLD["style"], created_by="가상 작성자"
    )
    session.add(tpl)
    session.commit()
    return tpl.id


@pytest.mark.parametrize("route", ["default", "explicit"])
def test_generating_from_a_stored_template_with_unknown_binding(client, session, admin, sid, monkeypatch, route):
    monkeypatch.setenv("CHRONOS_FAKE_LLM", "1")
    tid = _add_gone_template(session, sid, default=route == "default")
    body = {"cadence": "monthly"} if route == "default" else {"cadence": "monthly", "template_id": tid}
    made = client.post(f"/api/schedules/{sid}/reports", headers=admin, json=body)
    assert made.status_code == 200, made.text
    blocks = made.json()["blocks"]
    assert (blocks[1]["heading"], blocks[1]["data_binding"], blocks[1]["block_kind"]) == ("되돌려진 항목", "manual_input", "manual")
    assert blocks[0]["data_binding"] == OLD["sections"][0]["data_binding"]


def test_patching_a_template_with_unknown_binding_is_rejected_and_keeps_storage(client, session, admin, sid):
    tid = _add_gone_template(session, sid, default=False)
    good = {"id": "s1", "heading": "하나", "block_kind": "prose", "data_binding": "summary_prose"}
    bad = {**good, "data_binding": "gone_binding"}
    r = client.patch(f"/api/reports/templates/{tid}", headers=admin, json={"sections": [good, bad]})
    assert r.status_code == 422
    assert r.json()["code"] == "invalid_request" and r.json()["detail"][0]["type"] == "literal_error"
    session.expire_all()
    assert session.get(ReportTemplate, tid).sections_json == _gone_sections()  # 저장은 그대로


def test_report_block_binding_length_is_bounded_but_any_string_within_it_is_kept():
    base = {"id": "x", "heading": "h", "block_kind": "table"}
    assert ReportBlock.model_validate({**base, "data_binding": "g" * 64}).data_binding == "g" * 64
    with pytest.raises(ValidationError):
        ReportBlock.model_validate({**base, "data_binding": "g" * 65})


def test_old_input_stays_within_the_new_bounds():
    for b in OLD["blocks"]:
        ReportBlock.model_validate(b)
    for sec in OLD["sections"]:
        TemplateSection.model_validate(sec)


def test_report_table_bounds():
    ok = ReportTable(columns=["c"] * 24, rows=[["x" * 2000] * 24] * 2000, row_links=[""] * 2000)
    assert len(ok.rows) == 2000
    assert ReportTable(rows=[[1, 2.5, True, None, "글"]]).rows == [["1", "2.5", "True", "", "글"]]  # 칸은 글로
    for bad in (
        {"columns": ["c"] * 25},
        {"rows": [["x"]] * 2001},
        {"rows": [["x"] * 25]},
        {"rows": [["x" * 2001]]},
        {"rows": [[{"a": 1}]]},
        {"rows": [[["a"]]]},
        {"row_links": [""] * 2001},
    ):
        with pytest.raises(ValidationError):
            ReportTable.model_validate(bad)
    base = {"id": "x", "heading": "h", "block_kind": "table", "data_binding": "wbs_table"}
    ReportBlock.model_validate({**base, "tables": [{}] * 12, "lead": "가" * 2000})
    with pytest.raises(ValidationError):
        ReportBlock.model_validate({**base, "tables": [{}] * 13})
    with pytest.raises(ValidationError):
        ReportBlock.model_validate({**base, "lead": "가" * 2001})


def test_unknown_binding_is_still_rejected_when_saving_a_template(client, admin, sid):
    body = {"schedule_id": sid, "cadence": "monthly", "name": "새 양식", "sections": _gone_sections()}
    assert client.post("/api/reports/templates", headers=admin, json=body).status_code == 422
    body["sections"] = [dict(s) for s in OLD["sections"]]
    assert client.post("/api/reports/templates", headers=admin, json=body).status_code == 200


def test_unknown_binding_in_a_stored_report_keeps_its_look(client, session, admin, sid):
    blocks = [dict(b) for b in OLD["blocks"]]
    blocks[2] = {**blocks[2], "data_binding": "gone_binding"}
    row = ReportRow(schedule_id=sid, template_id=None, status="draft", blocks_json=blocks, style_json={}, **OLD["report"])
    session.add(row)
    session.commit()
    blk = client.get(f"/api/schedules/{sid}/reports/{row.id}", headers=admin).json()["blocks"][2]
    assert (blk["data_binding"], blk["block_kind"]) == ("gone_binding", "table") and blk["table"]["rows"]
