"""① 마일스톤 추적 — 공정률 창의 마일스톤 추적 위젯 · PDF · 엑셀과 같은 읽기 한 함수(ctx.milestones() = milestones.service.read)의
한 문장과 줄을 그대로. 새 계산 없음 — 고르고 자르고 글로 바꾸기만. 글(상태 · 종류 · 두 차이 · 사유 · 한 문장)은 서버 글 그대로이고,
표 칸 이름은 엑셀 책의 MILESTONE_HEAD 에서 이름으로 고른다(R-19 — 차례가 아니다). 이름이 없어지면 그 블록이 실패 한 줄이 된다.
줄은 서버 차례(지연 전망 → 여유 부족 → 기한 내 → 완료), 넘치면 완료 줄부터 뺀다(cut). summary 의 수는 줄이지 않는다."""

from app.programs.export.book_milestones import MILESTONE_HEAD
from app.programs.milestones.schemas import MilestonesOut, RowOut
from app.programs.reports import schemas
from app.programs.reports.bindings.context import Ctx
from app.programs.reports.schemas import ReportBlock, ReportTable, TemplateSection

CAP = 20
NONE = "—"
# 엑셀 책의 칸 이름(열쇠) — 표에 싣는 여덟 칸(설계 3.3 ①: 잔여일 · 크리티컬 · 기한 종류 칸은 A4 폭 때문에 뺌, 기한 종류는 이름 아래 작은 글)
STATUS, NAME, DEADLINE, FORECAST, DEADLINE_DELTA = "상태", "마일스톤", "기한", "실적·예측", "기한 대비(근무일)"
PLAN, PLAN_DELTA, REASON = "Plan", "Plan 대비(근무일)", "사유"
# 칸 차례 · 머리 묶음은 공정률 창의 위젯과 그 PDF 그대로(실행 확인 7): 실적·예측은 묶음 밖 앞, 기한 대비 · Plan 대비 각 2칸
PICKED = (STATUS, NAME, FORECAST, DEADLINE, DEADLINE_DELTA, PLAN, PLAN_DELTA, REASON)
DELTA = "차이"  # 두 차이 칸의 이름 — 위젯 · PDF 의 칸 이름(frontend shared/milestones/format.ts COL.delta, 시험이 견준다)
GLYPH = {DEADLINE_DELTA: "◇", PLAN_DELTA: "─"}  # 묶음 머리의 모양 글자(format.ts BASIS_GLYPH)
UNIT = "차이 · 여유는 근무일"  # 표 아래 한 줄 — 칸 이름 「차이」에 단위가 없다(R-43 ③, 위젯은 범례로 말한다)


def cut(rows: list[RowOut], cap: int) -> tuple[list[RowOut], int]:
    """cap 줄 안으로: 넘치면 완료 줄부터(뒤에서부터) 빼고, 그래도 넘치면 뒤를 자른다. 차례는 서버 차례 그대로. (남은 줄, 뺀 수)."""
    over = len(rows) - cap
    dropped: set[int] = set()
    for i in range(len(rows) - 1, -1, -1):
        if len(dropped) >= over:
            break
        if rows[i].done:
            dropped.add(i)
    kept = [r for i, r in enumerate(rows) if i not in dropped][:cap]
    return kept, len(rows) - len(kept)


def shown(out: MilestonesOut) -> tuple[list[RowOut], int]:
    """① 표에 싣는 줄과 뺀 수 — ⑤ 가 「표 참조」를 쓸지 볼 때도 이 함수(같은 상한 · 같은 자르기, R-36)."""
    if out.summary.basis == "none":
        return [], 0
    return cut(out.rows, CAP)


def _cell(text: str) -> str:
    """칸 한도(schemas.MAX_CELL_CHARS)에서 자른다(R-17) — 긴 글 하나가 블록 전체를 실패 줄로 만들지 않게."""
    limit = schemas.MAX_CELL_CHARS
    return text if len(text) <= limit else text[: limit - 1] + "…"


def column_names() -> list[str]:
    """MILESTONE_HEAD 에서 이름으로 고른다(없어지면 ValueError — 그 블록만 실패 한 줄). 두 차이 칸의 이름은 위젯의 「차이」."""
    names = [MILESTONE_HEAD[MILESTONE_HEAD.index(name)] for name in PICKED]
    return [DELTA if name in GLYPH else name for name in names]


def _groups() -> list[dict]:
    """[묶음 밖 3칸(상태 · 마일스톤 · 실적·예측) · ◇ 기한 대비 2칸 · ─ Plan 대비 2칸 · 묶음 밖 1칸(사유)] — 위젯 · PDF 의 묶음 머리."""
    return [{"label": "", "span": 3}, *({"label": f"{GLYPH[k]} {k.split('(')[0]}", "span": 2} for k in GLYPH),
            {"label": "", "span": 1}]


def _row(r: RowOut, ctx: Ctx) -> list[str]:
    cells = [f"{r.glyph} {r.status_text}", f"{r.name}\n{r.kind_label}", ctx.day(r.forecast), ctx.day(r.deadline),
             r.deadline_delta_text or NONE, ctx.day(r.plan), r.plan_delta_text or NONE, r.reason]
    return [_cell(c) for c in cells]


def build(sec: TemplateSection, ctx: Ctx) -> ReportBlock:
    out = ctx.milestones()
    s = out.summary
    head = {"id": sec.id, "heading": sec.heading, "block_kind": sec.block_kind, "data_binding": sec.data_binding}
    if s.basis == "none":
        return ReportBlock(**head, text=s.headline)
    columns = column_names()
    kept, more = shown(out)
    table = ReportTable(columns=columns, groups=_groups(), rows=[_row(r, ctx) for r in kept], more=more, note=UNIT)
    lead = " · ".join(x for x in (s.headline, s.detail) if x)  # 한 문장 · 자세한 글(전체 검토 M-3)
    return ReportBlock(**head, lead=lead, tables=[table])
