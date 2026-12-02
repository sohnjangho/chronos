"""보고서의 날짜 글 — 생성기와 연결 자료 만들개가 함께 쓴다."""

from datetime import date


def format_date(d: date | str | None, fmt: str) -> str:
    if d is None:
        return "—"
    dt = date.fromisoformat(d) if isinstance(d, str) else d
    if fmt == "YYYY-MM-DD":
        return dt.isoformat()
    if fmt == "MM.DD":
        return f"{dt.month:02d}.{dt.day:02d}"
    return f"{dt.year}.{dt.month:02d}.{dt.day:02d}"
