"""보고 기간(설계 3.2) — 시작 · 끝 · 기준일. 기본값은 기준일이 든 달력 달 · 분기(이름표 default_period_label 과 같은 규칙).

실적은 기준일까지만 있으므로 자료를 거를 때의 끝은 `cut` = min(끝, 기준일)이다. 날짜는 모두 코드가 정한다.
⑪ 은 기간이 아니라 지난 보고서(previous_report)를 쓴다. ⑭ 의 진도 변화는 기간 시작 때의 버전(start_version)과 견준다.
"""

import calendar
import re
from dataclasses import dataclass
from datetime import date

from sqlalchemy import and_, or_, select
from sqlalchemy.orm import Session, aliased

from app.errors import ApiError
from app.programs.reports.fmt import format_date
from app.programs.reports.schemas import Cadence
from app.store.tables import ReportRow, ScheduleVersion

BACKWARD = "보고 기간의 끝이 시작보다 앞입니다."
# 기본 이름표(generator.default_period_label)의 꼴 그대로만 — 앞자리 0 · 앞뒤 공백 · 덧붙인 글은 맞지 않는다
_LABEL = re.compile(r"([1-9][0-9]{3})년 (?:([1-9]|1[0-2])월|([1-4])분기)")
_DOTTED = re.compile(r"([0-9]{4})\.([0-9]{2})\.([0-9]{2})")


@dataclass(frozen=True)
class Period:
    start: date
    end: date
    data_date: date

    @property
    def cut(self) -> date:
        """실적은 기준일까지만 있다 — 기간 안의 자료를 거를 때의 끝."""
        return min(self.end, self.data_date)


def default_range(data_date: date, cadence: Cadence) -> tuple[date, date]:
    """월간 = 기준일이 든 달의 1일~말일, 분기 = 그 분기의 첫날~끝날."""
    if cadence == "quarterly":
        first = (data_date.month - 1) // 3 * 3 + 1
        last = first + 2
        return date(data_date.year, first, 1), date(data_date.year, last, calendar.monthrange(data_date.year, last)[1])
    return data_date.replace(day=1), data_date.replace(day=calendar.monthrange(data_date.year, data_date.month)[1])


def label_range(label: str) -> tuple[date, date] | None:
    """기본 꼴 이름표(「2027년 2월」 · 「2027년 1분기」)의 달 · 분기 범위. 그 꼴이 아니면 None(R-27 ①)."""
    m = _LABEL.fullmatch(label)
    if m is None:
        return None
    year = int(m[1])
    if m[2]:
        return default_range(date(year, int(m[2]), 1), "monthly")
    return default_range(date(year, (int(m[3]) - 1) * 3 + 1, 1), "quarterly")


def read_day(text: str, fmt: str) -> date | None:
    """fmt.format_date 가 쓴 기준일 글을 되읽는다. 해가 없는 「MM.DD」 · 꼴이 다른 글 · 없는 날은 None(R-27 ②)."""
    if fmt == "MM.DD":
        return None
    m = re.fullmatch(r"([0-9]{4})-([0-9]{2})-([0-9]{2})", text) if fmt == "YYYY-MM-DD" else _DOTTED.fullmatch(text)
    if m is None:
        return None
    try:
        return date(int(m[1]), int(m[2]), int(m[3]))
    except ValueError:
        return None


def resolve(
    data_date: date, cadence: Cadence, start: date | None, end: date | None, default: tuple[date, date] | None = None
) -> Period:
    """빈 쪽은 기본값(default, 없으면 기준일의 달 · 분기)으로 채운다. 끝이 시작보다 앞이면 만들지 않는다(422)."""
    first, last = default or default_range(data_date, cadence)
    p = Period(start or first, end or last, data_date)
    if p.end < p.start:
        raise ApiError(422, "invalid_period", BACKWARD)
    return p


def previous_report(session: Session, schedule_id: int, cadence: Cadence, *, report_id: int | None = None) -> ReportRow | None:
    """지난 보고서(설계 3.2) — 같은 일정 · 같은 주기에서 가장 나중에 만든((created_at, id) 차례) 것. 양식 · 상태 · 기간 ·
    만든 사람은 보지 않는다. report_id 를 주면([다시 만들기]) 그 보고서와 그보다 나중에 만든 것을 빼고 고른다."""
    stmt = select(ReportRow).where(ReportRow.schedule_id == schedule_id, ReportRow.cadence == cadence)
    if report_id is not None:
        me = aliased(ReportRow)
        at = select(me.created_at).where(me.id == report_id).scalar_subquery()
        stmt = stmt.where(or_(ReportRow.created_at < at, and_(ReportRow.created_at == at, ReportRow.id < report_id)))
    return session.scalars(stmt.order_by(ReportRow.created_at.desc(), ReportRow.id.desc()).limit(1)).first()


def start_version(session: Session, schedule_id: int, start: date) -> int | None:
    """기간 시작 때의 버전(설계 3.2) — 저장된 Data Date(snapshot_json.data_date)가 start 보다 앞인 버전 가운데 가장 큰 번호.
    버전의 created_at(실제 시각)은 쓰지 않는다. 스냅숏 전체를 풀지 않고 번호와 그 칸만 읽는다. 없으면 None."""
    rows = session.execute(select(ScheduleVersion.n, ScheduleVersion.snapshot_json["data_date"].as_string())
                           .where(ScheduleVersion.schedule_id == schedule_id)).all()
    return max((n for n, day in rows if day and date.fromisoformat(day) < start), default=None)


def text(p: Period, fmt: str) -> str:
    """「2027.03.01~2027.03.31(기준일 2027.03.03 까지)」 — 기준일이 끝보다 앞일 때만 괄호(실적이 끝까지 없다)."""
    span = f"{format_date(p.start, fmt)}~{format_date(p.end, fmt)}"
    return f"{span}(기준일 {format_date(p.data_date, fmt)} 까지)" if p.data_date < p.end else span
