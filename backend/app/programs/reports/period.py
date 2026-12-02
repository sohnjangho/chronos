"""보고 기간(설계 3.2) — 시작 · 끝 · 기준일. 기본값은 기준일이 든 달력 달 · 분기(이름표 default_period_label 과 같은 규칙).

실적은 기준일까지만 있으므로 자료를 거를 때의 끝은 `cut` = min(끝, 기준일)이다. 날짜는 모두 코드가 정한다.
⑪ 은 기간이 아니라 지난 보고서(previous_report)를 쓴다. ⑭ 의 진도 변화는 기간 시작 때의 버전(start_version)과 견준다.
"""

import calendar
import re
from dataclasses import dataclass
from datetime import date, datetime

from sqlalchemy import select
from sqlalchemy.orm import Session, defer

from app.errors import ApiError
from app.programs.reports.fmt import format_date
from app.programs.reports.schemas import Cadence, StyleMemory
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


def row_range(row: ReportRow) -> tuple[date, date] | None:
    """날짜가 빈 옛 줄의 기간(R-27) — 이름표가 기본 꼴이면 그 범위, 아니면 (덮어쓰기 전의) 기준일 글을 그 줄의 날짜 꼴로
    되읽은 날의 달 · 분기. 둘 다 안 되면 None. 다시 만들기(service)와 지난 보고 고르기(row_start)가 이 한 함수를 쓴다."""
    span = label_range(row.period_label)
    if span is None:
        day = read_day(row.data_date, StyleMemory.model_validate(row.style_json or {}).date_format)
        span = default_range(day, row.cadence) if day else None  # type: ignore[arg-type]
    return span


def row_start(row: ReportRow) -> date | None:
    """보고서 줄의 기간 시작 — 저장된 날짜, 없으면(옛 줄) row_range. 끌어낼 수 없으면 None."""
    if row.period_start:
        return date.fromisoformat(row.period_start)
    span = row_range(row)
    return span[0] if span else None


def _made(row: ReportRow) -> tuple[datetime, int]:
    """(만든 시각, id) — 저장 꼴(UTC, 시간대 없음)으로 맞춰 견준다."""
    at = row.created_at
    return (at.replace(tzinfo=None) if at.tzinfo else at), row.id


def previous_report(session: Session, schedule_id: int, cadence: Cadence, *, start: date | None = None,
                    report_id: int | None = None) -> ReportRow | None:
    """지난 보고서(R-29, 설계 3.2 를 좁힘) — 같은 일정 · 같은 주기에서 기간 시작이 start(이 보고서의 기간 시작)보다 앞선 것
    가운데 기간 시작이 가장 늦은 것(같으면 (created_at, id) 가 나중인 것). 기간 시작이 같은 것(다시 쓴 것 · 시험 초안)은
    지난 보고가 아니다. 양식 · 상태 · 만든 사람은 보지 않는다. 줄의 기간을 끌어낼 수 없거나 start 가 없으면 만든 차례로
    견준다(이 보고서보다 먼저 만든 것 — 새 보고서면 있는 것 모두). 그런 줄은 기간을 아는 줄보다 뒤에 고른다.
    report_id = [다시 만들기]의 자기 — 뺀다(그 밖은 첫 생성과 같은 답)."""
    # 블록(blocks_json)은 읽지 않는다 — 고르기와 ⑪ 이 쓰는 칸은 기간 · 이름표 · 기준일 · 버전 · 만든 시각뿐
    rows = list(session.scalars(select(ReportRow).options(defer(ReportRow.blocks_json))
                                .where(ReportRow.schedule_id == schedule_id, ReportRow.cadence == cadence)))
    me = next((r for r in rows if r.id == report_id), None)

    def before(r: ReportRow, s: date | None) -> bool:
        if s is not None and start is not None:
            return s < start
        return me is None or _made(r) < _made(me)

    found = [(s or date.min, _made(r), r) for r in rows if r.id != report_id and before(r, s := row_start(r))]
    return max(found, key=lambda x: x[:2])[2] if found else None


def _data_dates(session: Session, schedule_id: int) -> list[tuple[int, date]]:
    """(버전 번호, 저장된 Data Date) — SELECT 하나로 번호와 snapshot_json.data_date 칸만(스냅숏 전체를 풀지 않는다).
    Data Date 가 없는 버전(Plan 등)은 뺀다. 버전의 created_at(실제 시각)은 쓰지 않는다."""
    rows = session.execute(select(ScheduleVersion.n, ScheduleVersion.snapshot_json["data_date"].as_string())
                           .where(ScheduleVersion.schedule_id == schedule_id)).all()
    return [(n, date.fromisoformat(day)) for n, day in rows if day]


def start_version(session: Session, schedule_id: int, start: date) -> int | None:
    """기간 시작 때의 버전(설계 3.2) — 저장된 Data Date 가 start 보다 앞인 버전 가운데 가장 큰 번호. 없으면 None.
    날짜 조건을 채우는 것 가운데서는 번호로만 고른다(같은 날 두 번 저장 · Data Date 를 되돌린 나중 버전도 번호가 이긴다)."""
    return max((n for n, day in _data_dates(session, schedule_id) if day < start), default=None)


def end_version(session: Session, schedule_id: int, cut: date) -> int | None:
    """기간 끝(cut) 때의 버전(R-31) — 저장된 Data Date 가 cut 이하인 버전 가운데 가장 큰 번호. 없으면 None.
    고르는 규칙은 start_version 과 같다(번호)."""
    return max((n for n, day in _data_dates(session, schedule_id) if day <= cut), default=None)


def text(p: Period, fmt: str) -> str:
    """「2027.03.01~2027.03.31(기준일 2027.03.03 까지)」 — 기준일이 끝보다 앞일 때만 괄호(실적이 끝까지 없다)."""
    span = f"{format_date(p.start, fmt)}~{format_date(p.end, fmt)}"
    return f"{span}(기준일 {format_date(p.data_date, fmt)} 까지)" if p.data_date < p.end else span
