"""out.prepare_export — 대화에서 내보내기(설계 7절): 대상·형식을 받아 내보낼 수 있는지 보고 「내보내기 준비」 카드를 낸다.

- 켜짐/꺼짐과 까닭은 내보내기 창 ① 의 판정(export.service.options) 그대로 — 여기서 다시 만들지 않는다.
- 요약(작업 수, 원본 양식이면 바뀌는 칸 수)은 코드가 센다(창 ① 의 activities · 미리보기와 같은 고칠 목록).
- 파일을 만들거나 저장하거나 돌려주지 않는다 — 파일은 사용자가 창에서 미리보기를 보고 [내려받기]로 받는다.
  카드: AgentEvent("card", {kind: "export_ready", schedule_id, draft_id, name, version, target, format, target_label,
  format_label, ready, reason, available, activities, changed_cells, report_id}).
"""

from pydantic import BaseModel, ConfigDict

from app.agent.events import AgentEvent
from app.errors import ApiError
from app.programs.drafts import service as drafts
from app.programs.export import original, service
from app.programs.export.book import FORMAT_LABEL, TARGET_LABEL, Format, Target
from app.programs.export.schemas import OptionsOut
from app.programs.schedule.service import get_view
from app.store.tables import ScheduleDraft
from app.tools.context import (
    SCHEDULE_NOT_FOUND_MESSAGE,
    ToolContext,
    ToolError,
    explained_schedule_errors,
)
from app.tools.registry import tool

NO_TARGET_MESSAGE = "내보낼 일정이 없습니다. 일정을 먼저 골라 주세요."
NOTE = "파일은 아직 나가지 않았습니다 — 사용자가 창에서 미리보기를 보고 내려받습니다."


class PrepareExportIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    target: Target = "gantt"  # 모호하면 기본값(간트 · 엑셀)
    format: Format = "xlsx"
    schedule_id: int | None = None  # 없으면 대화의 지금 일정
    draft_id: int | None = None  # 초안을 내보낼 때
    report_id: int | None = None


class PrepareExportOut(BaseModel):
    ready: bool
    target: Target
    format: Format
    reason: str | None  # ready false 의 까닭(꺼진 까닭 그대로)
    available: list[Format]  # 그 대상에서 되는 형식
    activities: int
    changed_cells: int | None  # 원본 양식일 때
    note: str


def _draft(ctx: ToolContext, draft_id: int) -> ScheduleDraft:
    """그 초안을 볼 수 있는 사람만(초안 내보내기 API 와 같은 drafts.find — 남의 초안은 찾을 수 없다)."""
    ctx.require_editor()
    if ctx.user is None:
        raise ToolError(drafts.NOT_FOUND_MESSAGE)
    try:
        return drafts.find(ctx.session, draft_id, ctx.user)
    except ApiError as e:
        raise ToolError(e.message) from None


def _options(ctx: ToolContext, schedule_id: int | None, draft: ScheduleDraft | None) -> OptionsOut:
    try:
        return service.options(ctx.session, schedule_id=schedule_id, draft=draft)
    except ApiError as e:
        raise ToolError(SCHEDULE_NOT_FOUND_MESSAGE if e.status_code == 404 else e.message) from None


def _changed_cells(ctx: ToolContext, schedule_id: int | None, draft: ScheduleDraft | None) -> int:
    """미리보기와 같은 고칠 목록의 바뀌는 칸 수. 사본은 만들지 않는다."""
    if draft is None:
        view, (origin, _) = get_view(ctx.session, schedule_id), original.origin_of(ctx.session, schedule_id=schedule_id)
    else:
        view, (origin, _) = drafts.draft_view(ctx.session, draft), original.origin_of(ctx.session, draft=draft)
    return original.changed_cells(ctx.session, view, origin)


@tool(
    "out.prepare_export",
    "내보내기를 준비한다: 대상(target: gantt 간트 · table 스케줄표 · cpm CPM 네트워크 · progress 진도율 · report 보고서 · "
    "compare 비교 · draft 초안 · milestones 마일스톤)과 형식(format: xlsx 엑셀 · pdf 인쇄용 PDF · original 원본 양식 · docx Word)을 받아 "
    "내보낼 수 있는지 보고 「내보내기 준비」 카드를 낸다. 모호하면 인자 없이(지금 일정의 간트 · 엑셀). "
    "schedule_id 를 빼면 대화의 지금 일정, 초안은 draft_id, 보고서는 report_id. 파일을 만들지 않는다 — "
    "사용자가 카드의 [미리보기 열기]로 창에서 미리보기를 보고 내려받는다. ready=false 면 reason 과 available(되는 형식)을 그대로 전한다.",
    mutates=False,
)
def prepare_export(args: PrepareExportIn, ctx: ToolContext) -> PrepareExportOut:
    draft = _draft(ctx, args.draft_id) if args.draft_id is not None else None
    schedule_id = None if draft is not None else (args.schedule_id if args.schedule_id is not None else ctx.schedule_id)
    if draft is None and schedule_id is None:
        raise ToolError(NO_TARGET_MESSAGE)
    target: Target = "draft" if draft is not None else args.target  # 초안은 초안으로만(창 ① 과 같다)
    with explained_schedule_errors():  # 계산이 안 되는 일정·초안(ScheduleError)은 한국어 까닭으로
        opts = _options(ctx, schedule_id, draft)
    [formats] = [t.formats for t in opts.targets if t.target == target]
    state = formats[args.format]
    ready, reason = state.on, state.reason
    available = [f for f, s in formats.items() if s.on]
    changed = None
    if ready and args.format == "original":
        try:
            with explained_schedule_errors():
                changed = _changed_cells(ctx, schedule_id, draft)
        except ApiError as e:  # 미리보기도 같은 까닭으로 막힌다(원본을 그 사이 읽을 수 없게 됨)
            ready, reason, available = False, e.message, [f for f in available if f != "original"]
    out = PrepareExportOut(ready=ready, target=target, format=args.format, reason=None if ready else reason,
                           available=available, activities=opts.activities, changed_cells=changed, note=NOTE)
    ctx.emit(AgentEvent("card", {
        "kind": "export_ready", "schedule_id": opts.schedule_id, "draft_id": opts.draft_id, "name": opts.name,
        "version": opts.version, "target": target, "format": args.format, "target_label": TARGET_LABEL[target],
        "format_label": FORMAT_LABEL[args.format], "ready": out.ready, "reason": out.reason, "available": available,
        "activities": out.activities, "changed_cells": changed, "report_id": args.report_id,
    }))
    return out
