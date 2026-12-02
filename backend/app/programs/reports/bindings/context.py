"""보고서 하나를 만드는 동안의 맥락 — 자료마다 처음 필요할 때 한 번만 읽고 생성기 · 만들개가 나눠 쓴다.

다른 모듈은 모듈째 들여 `progress_service.progress(...)` 꼴로 부른다(시험이 모듈 속성을 바꿔치기한다).
생성자에서는 아무것도 읽지 않는다. 읽다가 난 오류도 기억해 다시 던진다 — 실패한 자료도 두 번 읽지 않는다.
"""

from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import date
from typing import Any

from sqlalchemy.orm import Session

from app.core.calendar import WorkCalendar
from app.core.model import Schedule
from app.errors import ApiError
from app.programs.conditions import service as conditions_service
from app.programs.conditions.schemas import ConditionsOut
from app.programs.milestones import service as milestones_service
from app.programs.milestones.schemas import MilestonesOut
from app.programs.progress import service as progress_service
from app.programs.progress.schemas import ProgressOut
from app.programs.reports import period as periods
from app.programs.reports.fmt import format_date
from app.programs.reports.period import Period
from app.programs.reports.schemas import Cadence, StyleMemory
from app.store import delays as delays_store
from app.store.tables import ReportRow, User

NO_USER = "보고서를 만든 사람을 알 수 없어 조건을 읽지 못했습니다"


@dataclass
class Ctx:
    session: Session
    schedule_id: int
    cadence: Cadence
    style: StyleMemory
    user: User | None = None
    period: Period | None = None  # 보고 기간(생성 · 다시 만들기가 넘긴다). 생성기를 직접 부르는 길은 None
    report_id: int | None = None  # [다시 만들기]의 보고서 — 지난 보고서를 고를 때 자기를 뺀다. 새로 만들 때는 None
    promise_heading: str | None = None  # 양식의 ① 마일스톤 추적 절 제목(build_all 이 절을 만들기 전에 넣는다) — 없으면 None(R-36)
    _read: dict[str, tuple[bool, Any]] = field(default_factory=dict, init=False, repr=False)

    def _once(self, key: str, read: Callable[[], Any]) -> Any:
        if key not in self._read:
            try:
                self._read[key] = (True, read())
            except Exception as exc:  # noqa: BLE001 — 기억했다가 부른 쪽마다 같은 오류로 다시 던진다
                self._read[key] = (False, exc)
        ok, value = self._read[key]
        if not ok:
            raise value
        return value

    def progress(self) -> ProgressOut:
        return self._once("progress", lambda: progress_service.progress(self.session, self.schedule_id, "month"))

    def _schedule(self) -> tuple[dict, Schedule, list[dict]]:
        return self._once("schedule", lambda: progress_service.read_schedule(self.session, self.schedule_id))

    def view(self) -> dict:
        return self._schedule()[0]

    def calendar(self) -> WorkCalendar:
        """view() 와 같은 한 번 읽기의 일정(조건을 넣은 것)의 달력."""
        return WorkCalendar(self._schedule()[1].calendar)

    def milestones(self) -> MilestonesOut:
        return self._once("milestones", lambda: milestones_service.read(self.session, self.schedule_id))

    def conditions(self) -> ConditionsOut:
        """조건 창과 같은 읽기. 사용자가 없으면 그 블록만 실패한다(생성 · 다시 만들기 · 도구 길은 늘 사용자를 넘긴다)."""
        def read() -> ConditionsOut:
            if self.user is None:
                raise ApiError(422, "no_user", NO_USER)
            return conditions_service.get_conditions(self.session, self.schedule_id, self.user)
        return self._once("conditions", read)

    def previous(self) -> ReportRow | None:
        """지난 보고서(period.previous_report — 같은 일정 · 같은 주기에서 이 보고서보다 기간 시작이 앞선 것, R-29.
        누가 만들었는지는 보지 않는다)."""
        return self._once("previous", lambda: periods.previous_report(
            self.session, self.schedule_id, self.cadence, start=self.period.start if self.period else None,
            report_id=self.report_id))

    def once(self, key: str, read: Callable[[], Any]) -> Any:
        """만들개가 쓰는 한 번 읽기(같은 양식에 같은 연결 자료 절이 여럿일 때 — 오류도 기억)."""
        return self._once(key, read)

    def delays(self) -> dict:
        return self._once("delays", lambda: delays_store.report(self.session, self.schedule_id))

    def day(self, d: date | str | None) -> str:
        return format_date(d, self.style.date_format)
