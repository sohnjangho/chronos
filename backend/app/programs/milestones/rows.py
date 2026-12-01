"""마일스톤 줄 셈: 약속 대비(근무일, 공정률 창과 같은 셈) · 상태 · 글 · 남은 날 · 차례.

상태: 끝났으면 done · 약속일이 없으면 planned · 약속 대비 > 0 이면 late · 약속(기준 계획이 아닌 것)이고
여유(= −약속 대비) ≤ 7근무일이면 tight · 그 밖 ok. 「빠듯함」은 약속(날짜 조건)에만 쓴다(controller 판정 R1).
끝난 기준 계획 줄의 약속 대비 0 은 「계획대로」, 「약속대로」는 약속 줄에만(R3).
시작 못 박기(start_on)는 SNET 이라 예상일이 약속보다 이를 수 없다 — 「빠듯함」을 쓰지 않고, 못 박은 날이 쉬는 날이면
점검(harness.checks._start_on)처럼 다음 근무일과 견준다(약속일 글은 조건의 날짜 그대로, 최종 검토 판정 B-I2).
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
    days_left: int | None  # (promise.date − data_date).days. 끝났거나 약속일이 없으면 None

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
    """일수를 셀 때 견주는 약속일: start_on 이면 점검처럼 다음 근무일, 그 밖은 약속일 그대로(B-I2). 「왜」도 이 날을 쓴다."""
    return cal.next_workday(p.date) if p.kind == "start_on" and p.date is not None else p.date


def line(b: Bar, p: Promise, cal: WorkCalendar, data_date: date) -> Line:
    delta = forecast_delta(cal, b, compared_day(p, cal))
    done = b.actual_finish is not None
    days_left = None if done or p.date is None else (p.date - data_date).days
    return Line(b, p, delta, _status(b, p, delta), days_left)


def status_text(l: Line) -> str:
    if l.status == "done":
        if l.delta is None:
            return "끝남"
        if l.delta == 0:
            return "끝남 · 계획대로" if l.promise.kind == "plan" else "끝남 · 약속대로"  # R3
        return f"끝남 · {l.delta}일 늦게" if l.delta > 0 else f"끝남 · {-l.delta}일 일찍"
    if l.status == "late":
        return f"늦을 전망 · {l.delta}일"
    if l.status == "tight":
        return f"빠듯함 · 여유 {-l.delta}일"
    return "지킬 전망" if l.status == "ok" else "예정"


def _key(l: Line) -> tuple:
    """late 는 많이 늦는 것, tight 는 여유가 적은 것(둘 다 −delta 오름), ok 는 약속일, planned·done 은 예상일 순."""
    if l.status in ("late", "tight"):
        return (_RANK[l.status], -l.delta)
    if l.status == "ok":
        return (_RANK[l.status], l.promise.date)
    return (_RANK[l.status], l.bar.finish)


def ordered(lines: list[Line]) -> list[Line]:
    """late → tight → ok → planned → done. 같으면 받은 차례(일정의 차례) 그대로(안정 정렬)."""
    return sorted(lines, key=_key)
