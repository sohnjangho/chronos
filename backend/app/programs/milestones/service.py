"""마일스톤 추적 읽기 한 함수: 화면·내보내기·에이전트 도구가 이 결과를 그대로 쓴다(다시 계산하지 않는다).

조립만 한다 — 기한·줄 셈은 promises·rows, 지연 분석·사유는 why, 요약·한 문장은 sentence.
날짜는 공정률 창과 같은 일정 자료(read_schedule · bars_of), 조건 위반은 점검(harness.checks.check)에서 「위반인가」만
가져온다(위반 글은 일수를 다르게 세므로 옮기지 않는다). 점검에 넣는 일정은 보기 자료와 같은 버전의 저장 모양이다.
"""

from datetime import date

from sqlalchemy.orm import Session

from app.agent import context
from app.core.calendar import WorkCalendar
from app.harness.assemble import assemble_all
from app.harness.checks import CheckReport, check
from app.harness.conditions import read_conditions
from app.programs.milestones.promises import DEADLINE_WORD, kind_label, promises
from app.programs.milestones.rows import (
    GLYPH,
    Line,
    deadline_delta_text,
    line,
    ordered,
    plan_delta_text,
    status_text,
)
from app.programs.milestones.schemas import MilestonesOut
from app.programs.milestones.sentence import MANY, summary
from app.programs.milestones.why import DelayFact, cut, reason, why
from app.programs.progress.service import bars_of, read_schedule, root_of
from app.store import delays
from app.store.schedules import load

NO_GROUP = "묶음 없음"


def _violated(l: Line, report: CheckReport) -> bool:
    """그 줄의 날짜 조건에 위반이 있고 그 위반의 대상에 이 마일스톤이 드는가."""
    cid = l.promise.condition_id
    return cid is not None and any(v.condition_id == cid and l.bar.id in v.activity_ids for v in report.violations)


def _groups(rows: list[dict], wbs: list[dict]) -> list[dict]:
    """맨 위 WBS 묶음을 일정의 차례로(마일스톤이 있는 것만), 묶음을 찾지 못한 줄이 있으면 끝에 「묶음 없음」."""
    heads = [(n["code"], n["name"]) for n in wbs if n["parent"] is None]
    out = []
    for code, name in [*heads, ("", NO_GROUP)]:
        mine = [r for r in rows if r["group"] == code]
        if mine:
            out.append({"code": code, "name": name, "total": len(mine),
                        "late": sum(r["status"] == "late" for r in mine),
                        "tight": sum(r["status"] == "tight" for r in mine)})
    return out


def _counts(rows: list[dict]) -> dict:
    return {"all": len(rows), **{k: sum(r["status"] == k for r in rows) for k in ("late", "tight", "ok", "done")}}


def _span(view: dict, lines: list[Line]) -> dict:
    """모든 작업의 시작과 줄의 기한·예측·Plan 가운데 가장 이른 날 ~ 준공과 그것들 가운데 가장 늦은 날."""
    days: list[date] = [a["es"] for a in view["activities"]]
    days += [d for l in lines for d in (l.promise.date, l.bar.finish, l.bar.plan_finish) if d is not None]
    return {"start": min(days, default=view["finish"]), "finish": max([view["finish"], *days])}


def read(session: Session, schedule_id: int) -> MilestonesOut:
    """없는 일정 404 · 계산할 수 없는 일정 422(read_schedule 그대로)."""
    view, ready, stored = read_schedule(session, schedule_id)
    schedule = load(session, schedule_id, view["version"])[0]  # 점검용 저장 모양 — 보기 자료와 같은 버전
    cal = WorkCalendar(ready.calendar)
    data_date = view["data_date"] or context.today()
    conditions = assemble_all(read_conditions(stored)[0])
    report = check(schedule, conditions)
    bars = bars_of(view)
    by_id = {b.id: b for b in bars}
    names = {a["id"]: a["name"] for a in view["activities"]}  # 사슬·지연은 마일스톤 아닌 작업도 지난다 — 모든 활동
    critical = {a["id"] for a in view["activities"] if a["critical"]}
    parents = {n["code"]: n["parent"] for n in view["wbs"]}
    facts = [DelayFact(r.activity_id, r.days, r.cause, r.start_date, r.status) for r in delays.listed(session, schedule_id)]
    deadline_label = view["display"].get("deadline_label") or DEADLINE_WORD
    lines = ordered([line(by_id[i], p, cal, data_date) for i, p in promises(bars, view["relations"], conditions).items()])
    rows = []
    for l in lines:
        b, violated = l.bar, _violated(l, report)
        has_deadline = l.promise.kind != "plan"
        w = why(l, by_id, view["relations"], names, critical, facts, cal, violated)
        full = reason(l, w, by_id, names, cal)  # why() 결과 그대로(안쪽 칸 _chain_ids 를 쓴다)
        rows.append({
            "id": b.id, "name": names[b.id], "group": root_of(b.wbs, parents) or "",
            "kind": l.promise.kind, "kind_label": kind_label(l.promise.kind, deadline_label),
            "promise": l.promise.date, "forecast": b.finish, "done": l.done, "delta": l.delta,
            "days_left": l.days_left, "plan": b.plan_finish, "critical": b.id in critical,
            "status": l.status, "status_text": status_text(l), "glyph": GLYPH[l.status], "violated": violated,
            "reason": cut(full), "reason_full": full,
            "why": {k: v for k, v in w.items() if not k.startswith("_")},  # 안쪽 칸은 응답에 싣지 않는다
            "deadline": l.promise.date if has_deadline else None,
            "deadline_delta": l.delta if has_deadline else None,
            "deadline_delta_text": deadline_delta_text(l.delta) if has_deadline else None,
            "plan_delta": l.plan_delta, "plan_delta_text": plan_delta_text(l.plan_delta),
        })
    return MilestonesOut.model_validate({
        "schedule_id": schedule_id,
        "name": view["name"],
        "version": view["version"],
        "data_date": data_date,
        "data_date_assumed": view["data_date"] is None,
        "span": _span(view, lines),
        "many": len(rows) >= MANY,
        "summary": summary(lines, names, {r["id"]: r["reason"] for r in rows}),
        "counts": _counts(rows),
        "groups": _groups(rows, view["wbs"]),
        "rows": rows,
        "deadline_label": deadline_label,
    })
