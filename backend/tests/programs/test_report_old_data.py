"""옛 보고서 · 옛 양식이 지금 내는 출력을 고정한다(뒤 Task 가 「옛 것이 그대로」를 이것으로 증명한다).

고정 입력: frontend/src/shared/reports/__fixtures__/old_report.json (새 칸이 없는 블록 7개 · 기본 월간 양식).
고정 출력: tests/fixtures/reports/old_report.body.html (<body> ~ </body>) · old_report.document.xml (word/document.xml).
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

from app.programs.reports import export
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
    assert OLD["blocks"][2]["data_binding"] == "wbs_table"  # 블록 차례: 0 prose · 1 kpi · 2 WBS 표 · 3 지연 표(줄 없음) · 4 S-커브 · 5 SPI · 6 manual
    _assert_golden(
        {
            "old_report.body.html": body_of(export.render_html(_row(), "가상 현장")),
            "old_report.document.xml": document_xml(export.render_docx(_row(), "가상 현장")),
        }
    )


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
        schedule_id=sid, cadence="monthly", name="옛 양식", is_default=False, sections_json=OLD["sections"], style_json={}, created_by="가상 작성자"
    )
    session.add(tpl)
    session.commit()
    tid = tpl.id

    listed = client.get(f"/api/reports/templates?schedule_id={sid}", headers=admin)
    assert listed.status_code == 200
    body = listed.json()
    mine = next(t for t in body["current_project"] if t["id"] == tid)
    assert len(mine["sections"]) == len(OLD["sections"])
    for old, new in zip(OLD["sections"], mine["sections"], strict=True):
        assert all(new[k] == v for k, v in old.items())  # 옛 칸은 값까지 그대로
    assert {"monthly", "quarterly"} <= {b["builtin_key"] for b in body["builtins"]}

    made = client.post(f"/api/schedules/{sid}/reports", headers=admin, json={"cadence": "monthly", "template_id": tid})
    assert made.status_code == 200, made.text
    assert [b["heading"] for b in made.json()["blocks"]] == [s["heading"] for s in OLD["sections"]]
