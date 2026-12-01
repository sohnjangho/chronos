"""요약 수와 한 문장(코드가 만든다, LLM 아님).

세는 줄: 조건 약속(기준 계획이 아닌 것)이 하나라도 있으면 그것들만(basis "promise"), 없으면 모든 줄("plan" —
이때만 기준 계획과 견준다), 줄이 없으면 "none". focus_id 는 한 문장·「왜」 상자가 말하는 줄이다: 센 줄 가운데
가장 많이 늦는 것 → 없으면 가장 빠듯한 것 → 없으면 None(preflight 판정 P9 — 화면·책은 다시 고르지 않는다).
"""

from datetime import date

from app.programs.milestones.rows import Line

MANY = 11
EMPTY = "이 일정에는 마일스톤이 없습니다 — 기간 0 인 작업이 마일스톤입니다"
PLAN_WORD = "기준 계획"  # 약속이 없을 때(basis "plan") 「약속」 대신 쓰는 낱말 — 엑셀 「요약」 이름표도 쓴다
PLAN_HEADLINE = "약속한 날(기한 조건)이 없습니다 — 마일스톤 {}개를 " + PLAN_WORD + "과 견줍니다"  # controller 판정 R2


def josa(name: str) -> str:
    """마지막 글자가 받침 있는 한글이면 「이」, 그 밖은 「가」."""
    last = name[-1:]
    return "이" if last and "가" <= last <= "힣" and (ord(last) - ord("가")) % 28 else "가"


def _day(d: date) -> str:
    return f"{d.month}월 {d.day}일"


def _focus(late: list[Line], tight: list[Line]) -> Line | None:
    """가장 많이 늦는 것(같으면 앞 줄) → 없으면 가장 빠듯한 것(여유가 가장 적은 것) → None."""
    if late:
        return max(late, key=lambda l: l.delta)
    return max(tight, key=lambda l: l.delta) if tight else None


def _detail(top: Line, late: int, names: dict[str, str], reasons: dict[str, str], word: str) -> str:
    name = names[top.bar.id]
    text = f"▲ {name}{josa(name)} {word}({_day(top.promise.date)})보다 {top.delta}일 늦을 전망"
    if reasons.get(top.bar.id):
        text += f" — {reasons[top.bar.id]}"
    return text + (f" · 외 {late - 1}개" if late >= 2 else "")


def _headline(n: int, remaining: int, late: int, tight: int, done_late: int) -> str:
    if late:
        return f"남은 약속 {remaining}개 중 {remaining - late}개 지킬 전망"
    if remaining:
        return f"남은 약속 {remaining}개 모두 지킬 전망" + (f" · 빠듯함 {tight}개" if tight else "")
    return f"약속 {n}개를 모두 마쳤습니다" + (f" · {done_late}개는 늦게 끝남" if done_late else "")


def _tone(late: int, tight: int, remaining: int, n: int) -> str:
    if late:
        return "late"
    if tight:
        return "tight"
    if remaining:
        return "ok"
    return "done" if n else "none"


def summary(lines: list[Line], names: dict[str, str], reasons: dict[str, str]) -> dict:
    """SummaryOut 모양. lines = 표의 차례로 놓인 모든 줄, reasons = 줄 id → 자른 까닭."""
    promised = [l for l in lines if l.promise.kind != "plan"]
    basis = "promise" if promised else "plan" if lines else "none"
    counted = promised or lines
    late = [l for l in counted if l.status == "late"]
    tight = [l for l in counted if l.status == "tight"]
    finished = [l for l in counted if l.done]
    n, remaining = len(counted), len(counted) - len(finished)
    done_late = sum(l.delta is not None and l.delta > 0 for l in finished)
    focus = _focus(late, tight)
    word = "약속" if basis == "promise" else PLAN_WORD
    if basis == "none":
        headline = EMPTY
    elif basis == "plan":
        headline = PLAN_HEADLINE.format(n)
    else:
        headline = _headline(n, remaining, len(late), len(tight), done_late)
    return {
        "basis": basis,
        "total": n,
        "remaining": remaining,
        "keeping": remaining - len(late),
        "late": len(late),
        "tight": len(tight),
        "done": len(finished),
        "done_late": done_late,
        "tone": _tone(len(late), len(tight), remaining, n),
        "headline": headline,
        "detail": _detail(focus, len(late), names, reasons, word) if late else None,
        "focus_id": focus.bar.id if focus else None,
    }
