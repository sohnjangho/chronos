"""⑥ 지연 분석과 만회안 효과 — 지연 기록 창과 같은 묶음(store.delays.report — ctx.delays())의 사건별 몫 · 합 · 열린 지연을 넣은
준공과, 비교판 요약 표와 같은 함수(scenarios.compare.summary)의 안마다 당김 효과(accel · accel_reason). 새 계산 없음 —
고르고 자르고 글로 바꾸기만. 글은 지연 기록 창(책임 · 상태 · 표 칸)과 비교판 요약 표(준공 반영 · 다음 결정 줄)의 말.

비용: compare.summary 한 번(ctx.once — 같은 양식에 ⑥ 절이 여럿이어도 한 번, 오류도 기억). 그 안에서 CPM + 자원 맞춤이
지금 일정 1 · Plan 1 · 열린(open · submitted) 복사본마다 1, 만약에 복사본(source agent)은 당김 효과(copy_accel)로 2 더 돈다.
지연이 하나도 없으면 부르지 않는다. 읽기만 한다(쓰지 않는다).
"""

from app.errors import ApiError
from app.programs.reports import bindings, schemas
from app.programs.reports.bindings.context import Ctx
from app.programs.reports.fmt import signed_number
from app.programs.reports.schemas import ReportBlock, TemplateSection
from app.programs.scenarios import compare
from app.store.visuals import STATUS_LABELS

CAP_DELAYS = 12
CAP_PLANS = 5  # 받은 차례(새것부터)의 앞 5개
NONE = "—"
EMPTY = "기록된 지연이 없습니다"
NO_PLANS = "만회안이 없습니다"
PLANS_BROKEN = "안을 계산할 수 없어 싣지 못했습니다"
NOT_ANALYZED = "분석 전"
# 지연 기록 창(frontend programs/delays/format.ts RESPONSIBILITIES)의 글과 차례 — 시험이 그 파일과 견준다
RESP = {"owner": "발주처", "force": "불가항력", "ours": "우리", "undecided": "미정"}
PLAN_STATUS = {"open": "검토 중", "submitted": "승인 대기"}  # 비교판 요약 표 「승인 대기」
STALE = " · 기준 일정이 바뀌었습니다"  # 비교판 요약 표의 낡음 배지(열린 복사본에만)
DELAY_COLUMNS = ["작업", "사건(원인)", "지연(근무일)", "여유 흡수(근무일)", "준공 영향(근무일)", "책임", "상태"]
PLAN_COLUMNS = ["안", "당긴 일수(근무일)", "준공 반영(근무일)", "예상 준공", "다음 결정 줄", "상태"]
OPEN_BASIS = "열린 지연의 몫은 지금 일정(v{})에 넣어 본 값"
REFLECTED_BASIS = "반영된 지연의 몫은 반영 전 마지막 분석 값"


def _cell(text: str) -> str:
    """칸 한도(schemas.MAX_CELL_CHARS)에서 자른다(R-17) — 긴 다음 결정 줄 하나가 블록 전체를 실패 줄로 만들지 않게."""
    limit = schemas.MAX_CELL_CHARS
    return text if len(text) <= limit else text[: limit - 1] + "…"


def _status(e: dict) -> str:
    """지연 기록 창의 상태 글: 열림 / 반영됨 v{n}."""
    label = STATUS_LABELS.get(e["status"], e["status"])
    return f"{label} v{e['reflected_version']}" if e["status"] == "reflected" and e["reflected_version"] else label


def _delay_rows(events: list[dict]) -> list[list[str]]:
    """준공 영향 큰 순(같으면 받은 차례) → 일정에 넣지 못한 사건(창처럼 몫 「—」) → 분석 전(맨 뒤)."""
    def share(e: dict) -> tuple[str, str]:
        i = e["impact"]
        if i is None:
            return NONE, NOT_ANALYZED
        return (str(i["absorbed"]), signed_number(i["finish_delta"])) if i["applied"] else (NONE, NONE)

    applied = sorted((e for e in events if e["impact"] and e["impact"]["applied"]),
                     key=lambda e: e["impact"]["finish_delta"], reverse=True)
    skipped = [e for e in events if e["impact"] and not e["impact"]["applied"]]
    unknown = [e for e in events if e["impact"] is None]
    return [[e["activity_name"], e["cause"], str(e["days"]), *share(e), RESP.get(e["responsibility"], e["responsibility"]),
             _status(e)] for e in (*applied, *skipped, *unknown)]


def _basis(rep: dict) -> str:
    """지연별 몫이 무엇에 대해 잰 값인지(R-29): 열린 지연 = 지금 일정, 반영된 지연 = 반영 전 마지막 분석."""
    parts = []
    if any(e["status"] == "open" for e in rep["events"]):
        parts.append(OPEN_BASIS.format(rep["version"]))
    if any(e["status"] == "reflected" and e["impact"] for e in rep["events"]):
        parts.append(REFLECTED_BASIS)
    return " · ".join(parts) + "입니다" if parts else ""


def _lead(rep: dict, ctx: Ctx) -> str:
    t = rep["totals"]
    by = " · ".join(f"{label} {t['by_responsibility'][key]}" for key, label in RESP.items())
    lead = (f"기록된 지연 {len(rep['events'])}건이 준공을 {t['finish_impact']}일 밀었고 {t['absorbed']}일은 여유로 흡수 — "
            f"책임별: {by}일 · 열린 지연 {t['open_count']}건")
    if t["open_count"]:
        lead += f" · 열린 지연을 지금 일정(v{rep['version']})에 넣으면 준공 {ctx.day(rep['finish']['with_open'])}"
    return lead


def _plan_row(s: dict, ctx: Ctx) -> list[str]:
    """비교판 요약 표의 한 줄 — 준공 반영 「n일 중 m일」 · 다음 결정 줄 「 → 」(SummaryTable 과 같은 꼴)."""
    a = s["accel"]
    stale = STALE if s["stale"] and s["status"] == "open" else ""
    chain = " → ".join(c["name"] or c["activity_id"] for c in a["next_chain"]) if a else ""
    return [_cell(f"{s['label']}\nv{s['version']}에서 뜬 안{stale}"),
            str(a["pulled_days"]) if a else NONE,
            f"{a['pulled_days']}일 중 {a['finish_gain']}일" if a else _cell(s["accel_reason"]),
            ctx.day(s["finish"]),
            _cell(chain) if chain else NONE,
            PLAN_STATUS.get(s["status"], s["status"])]


def _plans(ctx: Ctx) -> schemas.ReportTable:
    try:  # 같은 양식에 ⑥ 절이 여럿이어도 한 번 — 오류도 기억돼 절마다 같은 글
        sides = ctx.once("compare_summary", lambda: compare.summary(ctx.session, ctx.schedule_id))["sides"]
    except ApiError as exc:  # 계산이 안 되는 안이 하나라도 있으면 요약 전체가 422 — 이 표만 비운다
        if exc.status_code != 422:
            raise
        return bindings.table(PLAN_COLUMNS, [], cap=CAP_PLANS, caption="만회안 효과", note=PLANS_BROKEN)
    rows = [_plan_row(s, ctx) for s in sides if s["ref"].startswith("s:") and (s["accel"] or s["accel_reason"])]
    return bindings.table(PLAN_COLUMNS, rows, cap=CAP_PLANS, caption="만회안 효과", note="" if rows else NO_PLANS)


def build(sec: TemplateSection, ctx: Ctx) -> ReportBlock:
    head = {"id": sec.id, "heading": sec.heading, "block_kind": sec.block_kind, "data_binding": sec.data_binding}
    rep = ctx.delays()
    if not rep["events"]:
        return ReportBlock(**head, text=EMPTY)
    delays = bindings.table(DELAY_COLUMNS, _delay_rows(rep["events"]), cap=CAP_DELAYS, caption="지연별 영향",
                            note=_basis(rep))
    return ReportBlock(**head, lead=_lead(rep, ctx), tables=[delays, _plans(ctx)])
