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


MINUS = "−"  # U+2212 — 공정률 창(frontend shared/progress/format.ts)과 같은 빼기 부호


def signed_days(n: int) -> str:
    """근무일 차이 → 「+1일」 · 「−2일」 · 「0일」. 공정률 창의 days() 와 같은 꼴(시험이 같은 고정 자료로 묶는다)."""
    return f"{'+' if n > 0 else MINUS if n < 0 else ''}{abs(n)}일"
