"""⑥ 지연 분석과 만회안 효과 — 지연 기록 창과 같은 묶음(store.delays.report — ctx.delays())의 사건별 몫 · 합 · 열린 지연을 넣은
준공과, 비교판 요약 표와 같은 함수(scenarios.compare.summary)의 안마다 당김 효과(accel · accel_reason). 새 계산 없음 —
고르고 자르고 글로 바꾸기만. 글은 지연 기록 창(책임 · 상태 · 표 칸)과 비교판 요약 표(준공 반영 · 다음 결정 줄)의 말.

비용: 열린(open · submitted) 복사본 줄을 SELECT 하나로 읽고(ctx.once), 그 수 k 가 MAX_OPEN_PLANS 이하일 때만
compare.summary 를 한 번(ctx.once — 같은 양식에 ⑥ 절이 여럿이어도 한 번, 오류도 기억) 부른다. 그 한 번에 자원 맞춤
(2 + k + 2 · 만약에 복사본 수)번 · CPM (2 + k)번(안마다 하네스 점검)이 돈다 — 안 = 지금 일정 · Plan · 열린 복사본 k(지연 반영안
포함), 만약에 복사본(source agent)은 당김 효과(copy_accel)의 넣기 전 · 뒤 맞춤 2번이 더. 지연이 하나도 없으면 둘 다 읽지 않는다.
읽기만 한다(쓰지 않는다).
"""

from app.errors import ApiError
from app.programs.reports import bindings, columns, schemas
from app.programs.reports.bindings.context import Ctx
from app.programs.reports.fmt import signed_number
from app.programs.reports.schemas import ReportBlock, TemplateSection
from app.programs.scenarios import compare
from app.store import scenarios
from app.store.visuals import STATUS_LABELS

CAP_DELAYS = 12
CAP_PLANS = 5  # 받은 차례(새것부터)의 앞 5개
MAX_OPEN_PLANS = 10  # 열린 안이 이보다 많으면 비교판 요약을 부르지 않는다(안마다 CPM · 자원 맞춤 — 생성이 그만큼 느려진다)
NONE = "—"
EMPTY = "기록된 지연이 없습니다"
NO_PLANS = "만회안이 없습니다"
PLANS_BROKEN = "안을 계산할 수 없어 싣지 못했습니다"
TOO_MANY = "열린 안이 {}개라 이 보고서에서는 견주지 않았습니다 — 비교판에서 보십시오"
NOT_ANALYZED = "분석 전"
# 지연 기록 창(frontend programs/delays/format.ts RESPONSIBILITIES)의 차례와 글 — 시험이 그 파일과 견준다. 하나만 다르다:
# 창의 「우리」는 수행사 자기 도구의 화면 글이라, 발주처가 읽는 보고서에서는 「수행사」(옛 delay_table 은 「수행사/우리」 —
# 프로젝트 칸 「발주처·수행사」와 같은 말, 일반 일정 용어 12-03)
RESP = {"owner": "발주처", "force": "불가항력", "ours": "수행사", "undecided": "미정"}
PLAN_STATUS = {"open": "검토 중", "submitted": "승인 대기"}  # 비교판 요약 표 「승인 대기」
STALE = " · 기준 일정이 바뀌었습니다"  # 비교판 요약 표의 낡음 배지(열린 복사본에만)
# 안이 뜬 일정(R-29): 만회안(make_shortening)은 기본으로 열린 지연을 넣은 일정에서 뜨고 그 사건을 delay_event_ids 에 적는다
BASE_PLAIN = "v{}에서 뜬 안"
BASE_DELAYED = "v{}에 열린 지연 {}건을 넣고 뜬 안"
DELAY_COLUMNS = ["작업", "사건(원인)", "지연(근무일)", "여유 흡수(근무일)", "완료일 영향(근무일)", "책임", "상태"]
PLAN_COLUMNS = ["안", "당긴 일수(근무일)", "완료일 반영(근무일)", "예상 완료일", "다음 결정 줄", "상태"]
OPEN_BASIS = "열린 지연의 몫은 지금 일정(v{})에 넣어 본 값"
REFLECTED_BASIS = "반영된 지연의 몫은 반영 전 마지막 분석 값"
OPEN_LEAD = "열린 지연 {}건을 지금 일정(v{})에 넣으면 완료일이 {}일 밀립니다"
NO_OPEN = "열린 지연은 없습니다"
REFLECTED_LEAD = "반영됨 {}건은 지금 일정에 들어 있습니다"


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


def _share(events: list[dict]) -> tuple[int, int, str]:
    """(준공 영향 합, 여유 흡수 합, 책임별 글) — 사건별 몫(표의 칸)을 더하기만. 준공 영향은 민 근무일만(당긴 것은 0 — 창의 합과 같은 규칙)."""
    by = dict.fromkeys(RESP, 0)
    for e in events:
        by[e["responsibility"]] = by.get(e["responsibility"], 0) + max(0, e["impact"]["finish_delta"])
    shown = " · ".join(f"{label} {by[key]}" for key, label in RESP.items())
    return sum(by.values()), sum(e["impact"]["absorbed"] for e in events), f"책임별 근무일: {shown}"


def _lead(rep: dict, ctx: Ctx) -> str:
    """열린 지연(아직 일정에 없음 — 넣어 본 값)과 반영된 지연(이미 지금 일정에 듦)을 나눠 말한다(R-42 ④). 두 몫을 더하지 않는다."""
    events = rep["events"]
    opened = [e for e in events if e["status"] == "open"]
    reflected = [e for e in events if e["status"] != "open"]
    parts = []
    if opened:
        m, y, by = _share([e for e in opened if e["impact"]])
        parts.append(OPEN_LEAD.format(len(opened), rep["version"], m) + f"(아직 반영 전 · 완료일 {ctx.day(rep['finish']['with_open'])}"
                     f" · 여유 흡수 {y}일 · {by})")
    else:
        parts.append(NO_OPEN)
    if reflected:
        known = [e for e in reflected if e["impact"]]
        if known:
            x, _, by = _share(known)
            rest = len(reflected) - len(known)
            tail = f"반영 전 분석의 완료일 영향 {x}일 · {by}" + (f" · 분석 없음 {rest}건" if rest else "")
        else:
            tail = "분석 없음"
        parts.append(REFLECTED_LEAD.format(len(reflected)) + f"({tail})")
    return f"기록된 지연 {len(events)}건 — " + " · ".join(parts)


def _plan_row(s: dict, delayed: int, ctx: Ctx) -> list[str]:
    """비교판 요약 표의 한 줄 — 준공 반영 「n일 중 m일」 · 다음 결정 줄 「 → 」(SummaryTable 과 같은 꼴).
    delayed = 그 안이 넣고 뜬 열린 지연 수(저장된 delay_event_ids) — 당김 효과 · 예상 준공이 그 일정과 견준 값이다."""
    a = s["accel"]
    stale = STALE if s["stale"] and s["status"] == "open" else ""
    chain = " → ".join(c["name"] or c["activity_id"] for c in a["next_chain"]) if a else ""
    base = BASE_DELAYED.format(s["version"], delayed) if delayed else BASE_PLAIN.format(s["version"])
    return [_cell(f"{s['label']}\n{base}{stale}"),
            str(a["pulled_days"]) if a else NONE,
            f"{a['pulled_days']}일 중 {a['finish_gain']}일" if a else _cell(s["accel_reason"]),
            ctx.day(s["finish"]),
            _cell(chain) if chain else NONE,
            PLAN_STATUS.get(s["status"], s["status"])]


def _plans(ctx: Ctx) -> schemas.ReportTable:
    opened = ctx.once("open_plans", lambda: scenarios.listed(ctx.session, ctx.schedule_id, compare.SUMMARY_STATUSES))
    if len(opened) > MAX_OPEN_PLANS:  # 비교판 요약이 세는 안과 같은 거름(SELECT 하나) — 넘으면 요약을 부르지 않는다
        return bindings.table(PLAN_COLUMNS, [], cap=CAP_PLANS, caption="만회안 효과", note=TOO_MANY.format(len(opened)))
    delayed = {f"s:{row.id}": len(row.delay_event_ids) for row in opened}
    try:  # 같은 양식에 ⑥ 절이 여럿이어도 한 번 — 오류도 기억돼 절마다 같은 글
        sides = ctx.once("compare_summary", lambda: compare.summary(ctx.session, ctx.schedule_id))["sides"]
    except ApiError as exc:  # 계산이 안 되는 안이 하나라도 있으면 요약 전체가 422 — 이 표만 비운다
        if exc.status_code != 422:
            raise
        return bindings.table(PLAN_COLUMNS, [], cap=CAP_PLANS, caption="만회안 효과", note=PLANS_BROKEN)
    rows = [_plan_row(s, delayed.get(s["ref"], 0), ctx) for s in sides if s["ref"].startswith("s:") and (s["accel"] or s["accel_reason"])]
    return bindings.table(PLAN_COLUMNS, rows, cap=CAP_PLANS, caption="만회안 효과", note="" if rows else NO_PLANS)


def build(sec: TemplateSection, ctx: Ctx) -> ReportBlock:
    head = {"id": sec.id, "heading": sec.heading, "block_kind": sec.block_kind, "data_binding": sec.data_binding}
    rep = ctx.delays()
    if not rep["events"]:
        return ReportBlock(**head, text=EMPTY)
    # 표 1 만 양식의 열 이름을 따라 한다(설계 4.2) — 뜻이 맞는 열만 값을 받고, 절반도 못 맞추면 기본 열 그대로
    cols, picks = columns.fit_columns("delay_analysis", sec.table_columns, DELAY_COLUMNS)
    rows = [columns.pick(r, picks) for r in _delay_rows(rep["events"])]
    delays = bindings.table(cols, rows, cap=CAP_DELAYS, caption="지연별 영향", note=_basis(rep))
    return ReportBlock(**head, lead=_lead(rep, ctx), tables=[delays, _plans(ctx)])
