"""④ 관리 포인트 — 관리 포인트 창과 같은 읽기(points.service.view)의 줄 · 기준 · 바뀜 · 위험 줄. 새 계산 없음."""

from app.points import card
from app.programs.points import service as points_service
from app.programs.reports import bindings
from app.programs.reports.bindings.context import Ctx
from app.programs.reports.schemas import ReportBlock, TemplateSection

CAP = 15
COLUMNS = ["작업", "시작", "종료", "여유(일)", "구분", "바뀜", "위험 메모"]
NEW = "새로 생김"


def _changed(activity_id: str, added: set[str], tightened: dict[str, tuple[int, int]]) -> str:
    if activity_id in added:
        return NEW
    if activity_id in tightened:
        before, now = tightened[activity_id]
        return f"여유 {before}→{now}"
    return ""


def build(sec: TemplateSection, ctx: Ctx) -> ReportBlock:
    v = points_service.view(ctx.session, ctx.schedule_id)
    basis, points, diff = v["basis"], v["points"], v["diff"] or {}
    head = {"id": sec.id, "heading": sec.heading, "block_kind": sec.block_kind, "data_binding": sec.data_binding}
    if not points:
        return ReportBlock(**head, text=f"앞으로 {basis['window_weeks']}주 안에 관리 포인트가 없습니다")
    # 카드와 같은 함수의 「새 포인트」·「여유 줄어듦」 — 수는 카드가 points_max_new 로 자르기 전 전체(화면 카드는 「외 n」)
    added, tight_ids = card.changed_ids((p["activity_id"] for p in diff.get("added", [])), diff.get("became_critical", []),
                                        (t[0] for t in diff.get("tightened", [])), {p["activity_id"] for p in points})
    tightened = {i: (before, now) for i, before, now in diff.get("tightened", []) if i in tight_ids}
    lead = f"앞으로 {basis['window_weeks']}주 안의 크리티컬·여유 {basis['tf_days']}일 이하 작업 {len(points)}개"
    if added or tightened:
        lead += f" · 새로 생김 {len(added)} · 여유 줄어듦 {len(tightened)}"
    memo: dict[str, str] = {}
    for r in v["risks"]:  # 그 작업의 첫 「찾은」 줄만 — 찾지 못함 · 건너뜀 줄(status none · skipped)은 메모가 아니다
        if r.get("status") == "ok" and r.get("line") and r["activity_id"] not in memo:
            memo[r["activity_id"]] = r["line"]
    rows = [[p["name"], ctx.day(p["es"]), ctx.day(p["ef"]), str(p["tf"]), "크리티컬" if p["critical"] else "크리티컬 직전",
             _changed(p["activity_id"], added, tightened), memo.get(p["activity_id"], "")] for p in points]
    return ReportBlock(**head, lead=lead, tables=[bindings.table(COLUMNS, rows, cap=CAP)])
