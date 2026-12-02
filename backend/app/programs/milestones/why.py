"""지연 분석: 마일스톤의 선행 작업 경로 · 일정에 반영된 지연 사건 · 사유 한 줄. 자료에서 뽑은 사실만 적는다.

- 경로: 선행 가운데 지금 종료가 가장 늦은 것을 따라 거슬러 오른다(같으면 크리티컬 → id 순). 날짜는 자원
  맞추기·시작 지정일이 정했을 수도 있어 「정하는」 작업이라 하지 않는다.
- 지연: 반영된(reflected) 것만 사유로 쓴다. 열린(open) 것은 예측에 없으므로 건수와 이름만.
- 사유 한 줄: 가장 큰 반영 지연 → 없으면 종료가 Plan 보다 가장 늦은 작업 → 없으면 빈 글. 원인을 짐작하지 않는다.
"""

from dataclasses import dataclass
from datetime import date

from app.core.calendar import WorkCalendar
from app.core.progress import Bar
from app.programs.milestones.rows import Line, compared_day

CHAIN_MAX, DELAYS_MAX, REASON_MAX = 6, 5, 60
NO_DELAYS = "반영된 지연 사건이 없습니다"  # 화면이 쓰는 글 — 응답에는 싣지 않는다(delays 가 빈 목록)
PLAN_LATE = "Plan 이 기한보다 {}일 늦게 잡혀 있습니다"


@dataclass(frozen=True)
class DelayFact:
    activity_id: str
    days: int
    cause: str
    day: date
    status: str  # "reflected" | "open"


def chain(target: str, bars: dict[str, Bar], relations: list[dict], critical: set[str]) -> list[str]:
    """target 에 이르는 사슬(가까운 것부터, target 은 빼고). 이미 지난 id 를 만나면 멈춘다."""
    seen, out, now = {target}, [], target
    while preds := [r["pred"] for r in relations if r["succ"] == now]:
        now = min(preds, key=lambda p: (-bars[p].finish.toordinal(), p not in critical, p))
        if now in seen:
            break
        seen.add(now)
        out.append(now)
    return out


def _shown(ids: list[str], bars: dict[str, Bar]) -> list[str]:
    """끝나지 않은 작업 모두 + 가장 가까운 끝난 작업 하나(사슬 차례), CHAIN_MAX 개까지."""
    out, done_seen = [], False
    for i in ids:
        if bars[i].actual_finish is None:
            out.append(i)
        elif not done_seen:
            out.append(i)
            done_seen = True
    return out[:CHAIN_MAX]


def _plan_note(l: Line, cal: WorkCalendar) -> str | None:
    p, plan = l.promise, l.bar.plan_finish
    if p.kind == "plan" or p.date is None or plan is None:
        return None
    gap = cal.workdays_between(compared_day(p, cal), plan, l.bar.tags)  # 표의 기한 대비와 같은 날(재검토 N1)
    return PLAN_LATE.format(gap) if gap > 0 else None


def why(l: Line, bars: dict[str, Bar], relations: list[dict], names: dict[str, str], critical: set[str],
        delays: list[DelayFact], cal: WorkCalendar, violated: bool) -> dict:
    """한 마일스톤 줄의 지연 분석(WhyOut 모양). 지연은 사슬 전체에서 고른다 — 보이는 사슬만이 아니다."""
    ids = chain(l.bar.id, bars, relations, critical)
    on = set(ids)
    reflected = sorted((f for f in delays if f.status == "reflected" and f.activity_id in on),
                       key=lambda f: (-f.days, -f.day.toordinal()))
    opened = {f.activity_id for f in delays if f.status == "open" and f.activity_id in on}
    return {
        "promise": l.promise.date,
        "forecast": l.bar.finish,
        "delta": l.delta,
        "plan": l.bar.plan_finish,
        "violated": violated,
        "plan_note": _plan_note(l, cal),
        "chain": [
            {"id": i, "name": names[i], "start": bars[i].start, "finish": bars[i].finish,
             "done": bars[i].actual_finish is not None, "critical": i in critical}
            for i in _shown(ids, bars)
        ],
        "delays": [
            {"activity_id": f.activity_id, "name": names[f.activity_id], "days": f.days, "cause": f.cause, "date": f.day}
            for f in reflected[:DELAYS_MAX]
        ],
        "open_count": sum(1 for f in delays if f.status == "open" and f.activity_id in on),
        "open_names": [names[i] for i in ids if i in opened],
        "_chain_ids": ids,  # 안쪽 칸: 사슬 전체(사유 한 줄이 쓴다). 응답(WhyOut)에는 싣지 않는다
    }


def _md(d: date) -> str:
    return f"{d.month}/{d.day}"


def _done_reason(l: Line) -> str:
    when = _md(l.bar.finish)
    if l.delta is None:
        return f"완료({when})"
    if l.delta == 0:
        return f"Plan 대로 완료({when})" if l.promise.kind == "plan" else f"기한 당일 완료({when})"
    word = "Plan " if l.promise.kind == "plan" else "기한"  # controller 판정(fix round 1)
    return f"{word}보다 {l.delta}일 늦게 완료({when})" if l.delta > 0 else f"{word}보다 {-l.delta}일 앞서 완료({when})"


def reason(l: Line, w: dict, bars: dict[str, Bar], names: dict[str, str], cal: WorkCalendar) -> str:
    """사유 한 줄(자르지 않은 글). 완료 전 줄의 Plan 대비는 w["_chain_ids"](사슬 전체)에서 고른다."""
    if l.done:
        return _done_reason(l)
    if w["delays"]:
        d = w["delays"][0]
        return f"{d['name']} {d['days']}일 지연({d['cause']})" if d["cause"] else f"{d['name']} {d['days']}일 지연"
    best, gap = None, 0
    for i in w["_chain_ids"]:
        b = bars[i]
        if b.plan_finish is None:
            continue
        g = cal.workdays_between(b.plan_finish, b.finish, b.tags)
        if g > gap:
            best, gap = i, g
    return f"{names[best]} 종료가 Plan 보다 {gap}일 늦음" if best else ""


def cut(text: str, limit: int = REASON_MAX) -> str:
    """limit 자를 넘으면 앞 limit−1 자 + 「…」."""
    return text if len(text) <= limit else text[: limit - 1] + "…"
