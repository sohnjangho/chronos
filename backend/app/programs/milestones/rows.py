"""마일스톤 줄 셈: 기한 대비(근무일, 공정률 창과 같은 셈) · 상태 · 글 · 잔여일 · 차례.

상태: 완료면 done · 견줄 날(기한, 없으면 Plan)이 없으면 planned · 대비 > 0 이면 late · 기한(Plan 이 아닌 것)이고
여유(= −기한 대비) ≤ 7근무일이면 tight · 그 밖 ok. 「여유 부족」은 기한(날짜 조건)에만 쓴다(controller 판정 R1).
완료한 Plan 줄의 대비 0 은 「Plan 대로」, 「기한 당일」은 기한 줄에만(R3).
시작 지정일(start_on)은 SNET 이라 예측이 기한보다 이를 수 없다 — 「여유 부족」을 쓰지 않고, 지정일이 쉬는 날이면
점검(harness.checks._start_on)처럼 다음 근무일과 견준다(기한 글은 조건의 날짜 그대로, 최종 검토 판정 B-I2).
"""

from dataclasses import dataclass
from datetime import date
from typing import Literal

from app.core.calendar import WorkCalendar
from app.core.progress import Bar
from app.programs.milestones.promises import Promise
from app.programs.progress.service import forecast_delta

Status = Literal["late", "tight", "ok", "done", "planned"]
TIGHT_DAYS = 7
GLYPH = {"late": "▲", "tight": "◐", "ok": "●", "done": "✓", "planned": "○"}
_RANK = {"late": 0, "tight": 1, "ok": 2, "planned": 3, "done": 4}


@dataclass(frozen=True)
class Line:
    bar: Bar
    promise: Promise
    delta: int | None  # forecast_delta(cal, bar, promise.date) — start_on 은 promise.date 의 다음 근무일과
    status: Status
    days_left: int | None  # (기한 − data_date).days. 완료했거나 기한 없는 줄(Plan)이면 None — 설계 4절
    plan_delta: int | None  # forecast_delta(cal, bar, bar.plan_finish) — 공정률 API milestones[].delta 와 같은 값

    @property
    def done(self) -> bool:
        return self.bar.actual_finish is not None


def _status(b: Bar, p: Promise, delta: int | None) -> Status:
    if b.actual_finish is not None:
        return "done"
    if delta is None:
        return "planned"
    if delta > 0:
        return "late"
    if p.kind not in ("plan", "start_on") and -delta <= TIGHT_DAYS:
        return "tight"
    return "ok"


def compared_day(p: Promise, cal: WorkCalendar) -> date | None:
    """일수를 셀 때 견주는 날: start_on 이면 점검처럼 다음 근무일, 그 밖은 기한(없으면 Plan) 그대로(B-I2). 지연 분석도 이 날을 쓴다."""
    return cal.next_workday(p.date) if p.kind == "start_on" and p.date is not None else p.date


def line(b: Bar, p: Promise, cal: WorkCalendar, data_date: date) -> Line:
    delta = forecast_delta(cal, b, compared_day(p, cal))
    done = b.actual_finish is not None
    days_left = None if done or p.kind == "plan" or p.date is None else (p.date - data_date).days
    return Line(b, p, delta, _status(b, p, delta), days_left, forecast_delta(cal, b, b.plan_finish))


def deadline_delta_text(delta: int | None) -> str | None:
    """기한 대비 차이 글: 늦으면 「+n일 초과」, 이르면 「여유 n일」, 같으면 「당일」. 값이 없으면 None."""
    if delta is None:
        return None
    if delta > 0:
        return f"+{delta}일 초과"
    return f"여유 {-delta}일" if delta < 0 else "당일"


def plan_delta_text(delta: int | None) -> str | None:
    """Plan 대비 차이 글: 늦으면 「+n일 지연」, 이르면 「n일 앞섬」, 같으면 「0일」. 값이 없으면 None."""
    if delta is None:
        return None
    if delta > 0:
        return f"+{delta}일 지연"
    return f"{-delta}일 앞섬" if delta < 0 else "0일"


def status_text(l: Line) -> str:
    if l.status == "done":
        if l.delta is None:
            return "완료"
        if l.delta == 0:
            return "완료 · Plan 대로" if l.promise.kind == "plan" else "완료 · 기한 당일"  # R3
        return f"완료 · {l.delta}일 지연" if l.delta > 0 else f"완료 · {-l.delta}일 앞섬"
    if l.status == "late":
        return f"지연 전망 · {l.delta}일"
    if l.status == "tight":
        return f"여유 부족 · {-l.delta}일"
    if l.status == "ok":
        return "계획 내" if l.promise.kind == "plan" else "기한 내"
    return "Plan 없음"


def _key(l: Line) -> tuple:
    """late 는 많이 늦는 것, tight 는 여유가 적은 것(둘 다 −delta 오름), ok 는 기한(없으면 Plan), planned·done 은 예측 순."""
    if l.status in ("late", "tight"):
        return (_RANK[l.status], -l.delta)
    if l.status == "ok":
        return (_RANK[l.status], l.promise.date)
    return (_RANK[l.status], l.bar.finish)


def ordered(lines: list[Line]) -> list[Line]:
    """late → tight → ok → planned → done. 같으면 받은 차례(일정의 차례) 그대로(안정 정렬)."""
    return sorted(lines, key=_key)
