"""화면 간트(WBS 묶음)와 같은 줄 차례. frontend shared/schedule/rows.ts 의 wbsTree·buildRows(거르기·접기 없음)와 같다."""

from typing import Literal

from app.programs.schedule.schemas import ActivityView, ScheduleView, WbsOut

Row = tuple[Literal["group", "activity"], int, WbsOut | ActivityView]


def ordered(view: ScheduleView) -> list[Row]:
    """묶음 줄 → 그 묶음의 작업 → 아래 묶음. 둘째 값은 깊이(묶음 d, 그 작업 d+1).

    목록에 없는 WBS 를 쓰는 작업이 있으면 그 코드로 된 묶음을 끝에 더한다. 부모가 목록에 없으면 맨 위 묶음이다.
    """
    known = {w.code for w in view.wbs}
    extra = [WbsOut(code=c, name="", parent=None) for c in dict.fromkeys(a.wbs for a in view.activities) if c not in known]
    children: dict[str | None, list[WbsOut]] = {}
    for w in [*view.wbs, *extra]:
        parent = w.parent if w.parent is not None and w.parent in known else None
        children.setdefault(parent, []).append(w)
    acts: dict[str, list[ActivityView]] = {}
    for a in view.activities:
        acts.setdefault(a.wbs, []).append(a)

    def walk(w: WbsOut, depth: int) -> list[Row]:
        own: list[Row] = [("activity", depth + 1, a) for a in acts.get(w.code, [])]
        sub = [r for c in children.get(w.code, []) for r in walk(c, depth + 1)]
        return [("group", depth, w), *own, *sub]

    return [r for w in children.get(None, []) for r in walk(w, 0)]
