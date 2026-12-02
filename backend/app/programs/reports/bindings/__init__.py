"""연결 자료 만들개의 틀. 새 연결 자료 하나 = `bindings/<id>.py` 의 `build(sec, ctx) -> ReportBlock` + BUILDERS 한 줄.

만들개는 Ctx 가 읽어 둔 값을 고르고 자르고 글로 바꾸기만 한다(새 계산 없음). 블록마다 따로 잡는다 — 하나가 실패하면
그 블록만 「자료를 읽지 못했습니다 — {까닭}」 한 줄이 되고 나머지는 만들어진다. 생성기는 이것을 commit 뒤 · LLM 앞에서 부른다.
"""

import logging
from collections.abc import Callable

from pydantic import ValidationError

from app.core.cpm import ScheduleError
from app.errors import ApiError
from app.programs.reports.bindings import (
    changes_since,
    condition_check,
    critical_path,
    delay_analysis,
    evidence_list,
    period_actuals,
    plan_variance,
    points_table,
    promise_table,
    resource_load,
    risk_level,
    visual_tables,
    weather_notes,
)
from app.programs.reports.bindings.context import Ctx
from app.programs.reports.schemas import ReportBlock, ReportTable, TemplateSection
from app.store.messages import SCHEDULE_ERROR_MESSAGES, schedule_error_message
from app.store.schedules import NotFound
from app.store.visuals import TableError

logger = logging.getLogger(__name__)

Builder = Callable[[TemplateSection, Ctx], ReportBlock]
BUILDERS: dict[str, Builder] = {}  # 연결 자료 Task 가 한 줄씩 더한다
READ_FAILED = "자료를 읽지 못했습니다 — {}"
UNKNOWN_REASON = "알 수 없는 오류"
OVER_LIMIT_REASON = "만든 블록이 보고서의 크기 한도를 넘었거나 모양이 맞지 않습니다"
NOT_FOUND_REASON = "일정을 찾을 수 없습니다."  # 일정 API(read_schedule 등)가 NotFound 에 쓰는 글
_BLOCK_MODELS = (ReportBlock.__name__, ReportTable.__name__)  # 이 모델의 검사 실패만 「한도」 — 자료 읽기의 검사 실패는 아니다
MORE = "외 {}개"
REASON_CHARS = 200  # 까닭은 한 줄 — 서버 오류 글이 길면 자른다


def table(columns: list[str], rows: list[list], cap: int, **fields) -> ReportTable:
    """rows 를 앞에서 cap 줄까지 싣고, 넘친 줄 수를 more 에. fields = ReportTable 의 나머지 칸(caption · groups · note …)."""
    return ReportTable(columns=columns, rows=rows[:cap], more=max(len(rows) - cap, 0), **fields)


def _one_line(message: str) -> str:
    line = " ".join(message.split())
    return line if len(line) <= REASON_CHARS else line[: REASON_CHARS - 1] + "…"


def _reason(exc: Exception) -> str:
    """화면에 보일 까닭: 서버의 한국어 오류 글(한 줄로)만. 예외의 str() · detail 은 싣지 않는다(경로 · 값 · 스택이 샐 수 있다)."""
    if isinstance(exc, (ApiError, TableError)):
        return _one_line(exc.message)
    if isinstance(exc, ScheduleError):  # 지연 묶음 읽기 등이 날것으로 던진다 — 일정 API 와 같은 글
        return _one_line(schedule_error_message(exc)) if exc.code in SCHEDULE_ERROR_MESSAGES else UNKNOWN_REASON
    if isinstance(exc, NotFound):
        return NOT_FOUND_REASON
    if isinstance(exc, ValidationError) and exc.title in _BLOCK_MODELS:  # 만든 블록 · 표가 한도를 넘음
        return OVER_LIMIT_REASON
    return UNKNOWN_REASON


def build(sec: TemplateSection, ctx: Ctx) -> ReportBlock:
    """절 하나의 블록. 결과는 보고서 한도(schemas)로 다시 검사한다 — 만든 뒤 바꾼 칸도 걸러진다.
    성공하면 그 만들개(와 그 안에서 처음 읽힌 자료)가 세션에 남긴 것을 commit 한다 — commit 때 나는 실패(제약 위반 ·
    database is locked)도 이 블록의 실패다. 실패하면 되돌리고(rollback) 실패 블록을 돌려준다. 예외를 밖으로 내지 않는다.
    뒤 블록의 실패가 앞 블록의 쓰기를 지우지 않는 것도 이 블록마다의 commit 덕이다."""
    try:
        made = BUILDERS[sec.data_binding](sec, ctx)
        blk = ReportBlock.model_validate(made.model_dump())
        ctx.session.commit()
        return blk
    except Exception as exc:  # 블록 하나의 실패가 보고서 전체를 멈추지 않는다
        logger.warning("연결 자료 %s(절 %s)를 만들지 못했습니다: %s", sec.data_binding, sec.id, type(exc).__name__,
                       exc_info=not isinstance(exc, (ApiError, TableError)))
        ctx.session.rollback()
        return ReportBlock(id=sec.id, heading=sec.heading, block_kind=sec.block_kind, data_binding=sec.data_binding,
                           text=READ_FAILED.format(_reason(exc)), failed=True)


def build_all(sections: list[TemplateSection], ctx: Ctx) -> dict[int, ReportBlock]:
    """절 차례(sections 안의 번호) → 블록. BUILDERS 에 있는 절만(양식에 없는 연결 자료는 읽지 않는다).
    절 id 가 아니라 차례로 짝짓는다 — 양식의 절 id 가 유일하다는 보장이 없다.
    만들기 전에 양식의 ① 절 제목을 ctx 에 넣는다 — ⑤ 가 ① 보다 앞에 있어도 ① 을 가리킬지 안다(R-36)."""
    ctx.promise_heading = next((sec.heading for sec in sections if sec.data_binding == "promise_table"), None)
    return {i: build(sec, ctx) for i, sec in enumerate(sections) if sec.data_binding in BUILDERS}


BUILDERS["plan_variance"] = plan_variance.build
BUILDERS["risk_level"] = risk_level.build
BUILDERS["condition_check"] = condition_check.build
BUILDERS["points_table"] = points_table.build
BUILDERS["changes_since"] = changes_since.build
BUILDERS["period_actuals"] = period_actuals.build
BUILDERS["delay_analysis"] = delay_analysis.build
BUILDERS["critical_path"] = critical_path.build
BUILDERS["resource_load"] = resource_load.build
BUILDERS["visual_tables"] = visual_tables.build
BUILDERS["evidence_list"] = evidence_list.build
BUILDERS["weather_notes"] = weather_notes.build
BUILDERS["promise_table"] = promise_table.build
