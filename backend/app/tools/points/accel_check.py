"""points.accel_check — 「〔작업〕을 n일 당기면?」 당긴 일수 가운데 준공에 반영되는 일수와 다음에 약속을 정하는 줄(읽기).

기준은 만회안(shorten.make)과 같다: 지금 버전에 열린 지연 사건을 넣고(store.delays.delayed_base) 저장 조건을 넣은 일정.
계산은 core.accel(엔진 값만). 경고 비율은 설정 accel_warn_ratio, 관리 포인트 표시는 설정 points_tf_days·points_window_weeks.
열린 지연을 넣었으면 그것을 뺀 일정(지금 버전 + 저장 조건)으로 한 번 더 계산해, 당긴 일수·반영 일수가 다를 때만
before_delays_line 「열린 지연을 빼고 보면 n일 중 m일」을 붙인다(같은 당김이 지연 전에는 얼마나 먹혔는지).
사건: card {kind: "accel_check", …}(출력과 같음). 일정은 바뀌지 않는다.
"""

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy.orm import Session

from app.agent.events import AgentEvent
from app.core.accel import (
    AccelRefused,
    AccelResult,
    accel_effect,
    chain_items,
    pull_request,
)
from app.harness.assemble import prepare_stored
from app.store.delays import delayed_base
from app.store.schedules import load
from app.store.settings import accel_warn_ratio, points_config
from app.tools.context import ToolContext, ToolError, explained_schedule_errors
from app.tools.registry import tool

WARN_LINE = "당긴 {n}일 중 {m}일만 완료일에 반영됩니다"
BEFORE_DELAYS_LINE = "열린 지연을 빼고 보면 {n}일 중 {m}일"
SUMMARY_LINE = "{name} {n}일 당김 → 완료일 {m}일 당겨짐"


class ChainItem(BaseModel):
    activity_id: str
    name: str
    point: bool  # 관리 포인트인가


class AccelCheckIn(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    activity_id: str = Field(min_length=1, max_length=50, description="당길 액티비티 id(schedule__find 로 찾은 것)")
    days: int = Field(ge=1, le=365, description="당길 근무일 수(그 작업 기간을 이만큼 줄인다, 최소 1일까지)")


class AccelCheckOut(BaseModel):
    kind: Literal["accel_check"] = "accel_check"
    schedule_id: int
    activity_id: str
    name: str
    od_before: int
    od_after: int
    pulled_days: int  # 당긴 일수
    reached_days: int  # 그 가운데 완료일에 반영된 근무일
    ratio: float
    warn: bool  # 반영 비율이 accel_warn_ratio 보다 낮음
    warn_line: str | None  # 「당긴 n일 중 m일만 완료일에 반영됩니다」(경고일 때만)
    summary_line: str  # 「〔작업〕 n일 당김 → 완료일 m일 당겨짐」
    finish_before: str
    finish_after: str
    next_chain: list[ChainItem]  # 다음에 약속을 정하는 줄(위상 순)
    same_chain: bool  # 당긴 뒤에도 같은 줄이 약속을 정한다
    # 열린 지연을 뺀 일정에서 같은 당김의 (당긴 일수, 반영 일수)가 다를 때만 「열린 지연을 빼고 보면 n일 중 m일」
    before_delays_line: str | None = None


def warn_line(result: AccelResult) -> str | None:
    if not result.warn or result.pulled_days <= 0:
        return None
    return WARN_LINE.format(n=result.pulled_days, m=result.finish_gain)


def check(session: Session, schedule_id: int, activity_id: str, days: int) -> AccelCheckOut:
    """도구와 「관리 포인트」 창의 당김 API(programs.points_board)가 함께 쓰는 계산(읽기). NotFound·ScheduleError·
    AccelRefused 는 그대로 — 부른 쪽이 도구 오류·API 오류로 바꾼다."""
    db = delayed_base(session, schedule_id)
    ready = prepare_stored(db.schedule, db.conditions)
    moves = pull_request(ready, activity_id, days)
    cfg = points_config(session)
    ratio = accel_warn_ratio(session)
    result = accel_effect(ready, moves, warn_ratio=ratio, tf_days=cfg.tf_days, window_weeks=cfg.window_weeks)
    before_line = None
    if db.event_ids:
        plain, conditions, _ = load(session, schedule_id)
        clean = prepare_stored(plain, conditions)
        was = accel_effect(clean, pull_request(clean, activity_id, days), warn_ratio=ratio, tf_days=cfg.tf_days,
                           window_weeks=cfg.window_weeks)
        if (was.pulled_days, was.finish_gain) != (result.pulled_days, result.finish_gain):
            before_line = BEFORE_DELAYS_LINE.format(n=was.pulled_days, m=was.finish_gain)
    a = next(a for a in ready.activities if a.id == activity_id)
    return AccelCheckOut(
        schedule_id=schedule_id, activity_id=a.id, name=a.name, od_before=a.od, od_after=moves[0].od,
        pulled_days=result.pulled_days, reached_days=result.finish_gain, ratio=result.ratio, warn=result.warn,
        warn_line=warn_line(result),
        summary_line=SUMMARY_LINE.format(name=a.name, n=result.pulled_days, m=result.finish_gain),
        finish_before=result.finish_before.isoformat(), finish_after=result.finish_after.isoformat(),
        next_chain=chain_items(ready, result), same_chain=result.same_chain, before_delays_line=before_line,
    )


@tool(
    "points.accel_check",
    "작업을 당기면 완료일이 실제로 당겨지는지 본다: {activity_id, days}. 그 작업 기간을 days 만큼 줄여(최소 1일, 실적 있는 "
    "작업은 안 됨) 당긴 일수 가운데 완료일에 반영되는 일수와, 당긴 뒤 약속을 정하는 다음 줄(관리 포인트 표시)을 코드가 "
    "계산한다. 일정은 바뀌지 않는다.",
)
def accel_check(args: AccelCheckIn, ctx: ToolContext) -> AccelCheckOut:
    schedule_id = ctx.require_schedule_id()
    with explained_schedule_errors():
        try:
            out = check(ctx.session, schedule_id, args.activity_id, args.days)
        except AccelRefused as e:
            raise ToolError(str(e)) from None
    ctx.emit(AgentEvent("card", out.model_dump(mode="json")))
    return out
