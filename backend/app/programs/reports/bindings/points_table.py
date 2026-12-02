"""④ 관리 포인트 — 관리 포인트 창과 같은 읽기(points.service.view)의 줄 · 기준 · 바뀜 · 위험 줄. 새 계산 없음."""

from app.programs.points import service as points_service
from app.programs.reports import bindings
from app.programs.reports.bindings.context import Ctx
from app.programs.reports.schemas import ReportBlock, TemplateSection

CAP = 15
COLUMNS = ["작업", "시작", "종료", "여유(일)", "구분", "바뀜", "위험 메모"]
NEW = "새로 생김"


def build(sec: TemplateSection, ctx: Ctx) -> ReportBlock:
    v = points_service.view(ctx.session, ctx.schedule_id)
    basis, points, diff = v["basis"], v["points"], v["diff"] or {}
    head = {"id": sec.id, "heading": sec.heading, "block_kind": sec.block_kind, "data_binding": sec.data_binding}
    if not points:
        return ReportBlock(**head, text=f"앞으로 {basis['window_weeks']}주 안에 관리 포인트가 없습니다")
    added = {p["activity_id"] for p in diff.get("added", [])} | set(diff.get("became_critical", []))  # 카드의 「새 포인트」
    tightened = {i: (before, now) for i, before, now in diff.get("tightened", [])}
    lead = f"앞으로 {basis['window_weeks']}주 안의 주공정·여유 {basis['tf_days']}일 이하 작업 {len(points)}개"
    if added or tightened:
        lead += f" · 새로 생김 {len(added)} · 여유 줄어듦 {len(tightened)}"
    memo: dict[str, str] = {}
    for r in v["risks"]:  # 그 작업의 첫 「찾은」 줄만 — 찾지 못함 · 건너뜀 줄(status none · skipped)은 메모가 아니다
        if r.get("status") == "ok" and r.get("line") and r["activity_id"] not in memo:
            memo[r["activity_id"]] = r["line"]
    rows = [[p["name"], ctx.day(p["es"]), ctx.day(p["ef"]), p["tf"], "주공정" if p["critical"] else "주공정 직전",
             NEW if p["activity_id"] in added else "여유 {}→{}".format(*tightened[p["activity_id"]]) if p["activity_id"] in tightened else "",
             memo.get(p["activity_id"], "")] for p in points]
    return ReportBlock(**head, lead=lead, tables=[bindings.table(COLUMNS, rows, cap=CAP)])
