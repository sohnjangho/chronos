"""보고서 연결 자료 만들개 시험 도우미: 절 하나짜리 양식으로 만들기 · 맥락 · 블록 고정 자료 · 내보내기(export)가 받는 꼴.

고정 자료: frontend/src/shared/reports/__fixtures__/blocks/{이름}.json — 서버가 만든 블록 그대로(서버 · 화면 시험이 함께 읽는다).
다시 쓰기: CHRONOS_WRITE_GOLDEN=1 로 돌리면 쓰고 시험은 일부러 실패한다(켜 둔 채로 통과하지 못한다 — test_report_old_data 와 같은 규칙).
"""

import io
import json
import os
import zipfile
from pathlib import Path
from types import SimpleNamespace

import pytest

from app.programs.reports import export, generator
from app.programs.reports.bindings.context import Ctx
from app.programs.reports.schemas import ReportBlock, StyleMemory, TemplateSection

ROOT = Path(__file__).resolve().parents[2]
BLOCKS = ROOT / "frontend/src/shared/reports/__fixtures__/blocks"
PROJECT = "가상 현장"


def sec(binding: str, kind: str = "table", *, raw: bool = False, **over) -> TemplateSection:
    """절 하나(id s1 · 제목 「시험 항목」). raw = model_construct — 검증을 건너뛴다(등록부에 없는 시험용 가짜 연결 자료)."""
    fields = {"id": "s1", "heading": "시험 항목", "block_kind": kind, "data_binding": binding, **over}
    return TemplateSection.model_construct(**fields) if raw else TemplateSection(**fields)


def ctx(session, sid: int, **over) -> Ctx:
    return Ctx(**{"session": session, "schedule_id": sid, "cadence": "monthly", "style": StyleMemory(), **over})


_sec = sec  # one() 의 키워드 sec 이 이 이름을 가린다


async def one(session, sid: int, binding: str, kind: str = "table", *, sec: dict | None = None, **gen) -> ReportBlock:
    """절 하나짜리 양식으로 generate_report_blocks. sec = 절의 칸(width · heading · raw …), gen = 생성기 인자(cadence · style · user …)."""
    args = {"cadence": "monthly", "period_label": "2027년 3월", "style": StyleMemory(), **gen}
    _, _, _, blocks = await generator.generate_report_blocks(session, sid, sections=[_sec(binding, kind, **(sec or {}))], **args)
    return blocks[0]


def golden(name: str, block: ReportBlock) -> None:
    """블록이 고정 자료 {name}.json 과 같아야 한다(json 값으로 견줌)."""
    path = BLOCKS / f"{name}.json"
    actual = block.model_dump(mode="json")
    if os.environ.get("CHRONOS_WRITE_GOLDEN") == "1":
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(actual, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
        pytest.fail(f"CHRONOS_WRITE_GOLDEN=1 — {path.name} 을 다시 썼다. 환경 변수를 끄고 git diff 로 확인한 뒤 다시 돌린다.")
    assert json.loads(path.read_text(encoding="utf-8")) == actual, name


def row(blocks: list[dict], **fields) -> SimpleNamespace:
    """export 가 받는 ReportRow 꼴(그리는 칸만). fields 로 칸을 바꾼다."""
    base = {"title": "가상 현장 2027년 3월 월간 보고서", "cadence": "monthly", "period_label": "2027년 3월", "data_date": "2027.03.03",
            "schedule_version": 1, "template_name": "시험 양식", "created_by": "가상 작성자"}
    return SimpleNamespace(**{**base, **fields}, blocks_json=blocks)


def html(blocks: list[dict]) -> str:
    return export.render_html(row(blocks), PROJECT)


def document_xml(blocks: list[dict]) -> str:
    with zipfile.ZipFile(io.BytesIO(export.render_docx(row(blocks), PROJECT))) as z:
        return z.read("word/document.xml").decode("utf-8")
