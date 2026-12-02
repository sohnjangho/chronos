"""연결 자료 만들개의 틀. 새 연결 자료 하나 = `bindings/<id>.py` 의 `build(sec, ctx) -> ReportBlock` + BUILDERS 한 줄.

만들개는 Ctx 가 읽어 둔 값을 고르고 자르고 글로 바꾸기만 한다(새 계산 없음). 블록마다 따로 잡는다 — 하나가 실패하면
그 블록만 「자료를 읽지 못했습니다 — {까닭}」 한 줄이 되고 나머지는 만들어진다. 생성기는 이것을 commit 뒤 · LLM 앞에서 부른다.
"""

import logging
from collections.abc import Callable

from pydantic import ValidationError

from app.errors import ApiError
from app.programs.reports.bindings.context import Ctx
from app.programs.reports.schemas import ReportBlock, ReportTable, TemplateSection
from app.store.visuals import TableError

logger = logging.getLogger(__name__)

Builder = Callable[[TemplateSection, Ctx], ReportBlock]
BUILDERS: dict[str, Builder] = {}  # 연결 자료 Task 가 한 줄씩 더한다
READ_FAILED = "자료를 읽지 못했습니다 — {}"
UNKNOWN_REASON = "알 수 없는 오류"
OVER_LIMIT_REASON = "만든 블록이 보고서의 크기 한도를 넘었거나 모양이 맞지 않습니다"
MORE = "외 {}개"
REASON_CHARS = 200  # 까닭은 한 줄 — 서버 오류 글이 길면 자른다


def table(columns: list[str], rows: list[list], cap: int, **fields) -> ReportTable:
    """rows 를 앞에서 cap 줄까지 싣고, 넘친 줄 수를 more 에. fields = ReportTable 의 나머지 칸(caption · groups · note …)."""
    return ReportTable(columns=columns, rows=rows[:cap], more=max(len(rows) - cap, 0), **fields)


def _reason(exc: Exception) -> str:
    """화면에 보일 까닭: 서버의 한국어 오류 글(한 줄로)만. 그 밖의 예외 글은 싣지 않는다(경로 · 값 · 스택이 샐 수 있다)."""
    if isinstance(exc, (ApiError, TableError)):
        line = " ".join(exc.message.split())
        return line if len(line) <= REASON_CHARS else line[: REASON_CHARS - 1] + "…"
    if isinstance(exc, ValidationError):
        return OVER_LIMIT_REASON
    return UNKNOWN_REASON


def build(sec: TemplateSection, ctx: Ctx) -> ReportBlock:
    """절 하나의 블록. 결과는 보고서 한도(schemas)로 다시 검사한다 — 만든 뒤 바꾼 칸도 걸러진다.
    실패하면 그 만들개가 세션에 남긴 것을 되돌리고(rollback) 실패 블록을 돌려준다. 예외를 밖으로 내지 않는다."""
    try:
        made = BUILDERS[sec.data_binding](sec, ctx)
        return ReportBlock.model_validate(made.model_dump())
    except Exception as exc:  # 블록 하나의 실패가 보고서 전체를 멈추지 않는다
        logger.warning("연결 자료 %s(절 %s)를 만들지 못했습니다: %s", sec.data_binding, sec.id, type(exc).__name__,
                       exc_info=not isinstance(exc, (ApiError, TableError)))
        ctx.session.rollback()
        return ReportBlock(id=sec.id, heading=sec.heading, block_kind=sec.block_kind, data_binding=sec.data_binding,
                           text=READ_FAILED.format(_reason(exc)))


def build_all(sections: list[TemplateSection], ctx: Ctx) -> dict[str, ReportBlock]:
    """절 id → 블록. BUILDERS 에 있는 절만(양식에 없는 연결 자료는 읽지 않는다).
    블록마다 commit 한다 — 뒤 블록의 실패(rollback)가 앞 블록의 쓰기를 지우지 않게."""
    built: dict[str, ReportBlock] = {}
    for sec in sections:
        if sec.data_binding in BUILDERS:
            built[sec.id] = build(sec, ctx)
            ctx.session.commit()
    return built
