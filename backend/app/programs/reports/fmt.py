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


MINUS = "−"  # U+2212 — 진도율 창(frontend shared/progress/format.ts)과 같은 빼기 부호


def signed_number(n: int) -> str:
    """근무일 차이의 수만 → 「+1」 · 「−2」 · 「0」. 공정률 창의 signed(n, 0)(마일스톤 표 「차이」 칸)와 같은 꼴."""
    return f"{'+' if n > 0 else MINUS if n < 0 else ''}{abs(n)}"


def plain_number(n: int) -> str:
    """부호 없는 값(여유 · 기간 같은 수) → 「−2」 · 「0」 · 「5」. 양수에 「+」를 붙이지 않고 빼기는 보고서의 U+2212."""
    return f"{MINUS}{-n}" if n < 0 else str(n)


def signed_days(n: int) -> str:
    """근무일 차이 → 「+1일」 · 「−2일」 · 「0일」. 공정률 창의 days() 와 같은 꼴(시험이 같은 고정 자료로 묶는다)."""
    return f"{signed_number(n)}일"


def deadline_margin(n: int, deadline_label: str) -> tuple[str, str]:
    """기한까지의 근무일 여유 → (이름, 값). 공정률 창(KpiRow floatText)의 말 그대로 부호 없이: 0 이상은 「{기한 낱말}까지 여유」,
    음수는 「기한 초과」(시험이 같은 고정 자료로 묶는다). deadline_label 은 분야의 기한 낱말(일정 보기 display.deadline_label)."""
    return (f"{deadline_label}까지 여유" if n >= 0 else "기한 초과"), f"{abs(n)}일"
