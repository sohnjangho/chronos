"""⑤ 조건 점검 — 조건 창과 같은 읽기(ctx.conditions() = conditions.service.get_conditions)의 수와 줄. 새 계산 없음.

줄은 겹(base → domain → mine → input) 차례로 어김 줄 먼저, 그다음 점검하지 않음 줄. 글은 창의 글(text · message) 그대로.
날짜 조건 줄을 ① 표로 가리키는 글로 바꾸는 것은 ① 이 등록된 뒤(Task 7, rulings R-7) — 그 전에는 점검 글 그대로.
"""

from app.programs.reports import bindings
from app.programs.reports.bindings.context import Ctx
from app.programs.reports.schemas import ReportBlock, TemplateSection

CAP = 12
EMPTY = "이 일정에는 조건이 없습니다"
COLUMNS = ["구분", "조건", "내용"]
STATES = (("violated", "어김"), ("uncheckable", "점검하지 않음"))  # 어긴 것 먼저


def build(sec: TemplateSection, ctx: Ctx) -> ReportBlock:
    out = ctx.conditions()
    s = out.summary
    head = {"id": sec.id, "heading": sec.heading, "block_kind": sec.block_kind, "data_binding": sec.data_binding}
    if s.passed + s.violated + s.uncheckable == 0:
        return ReportBlock(**head, text=EMPTY)
    lead = f"조건 {s.passed + s.violated + s.uncheckable}개 — 지킴 {s.passed} · 어김 {s.violated} · 점검하지 않음 {s.uncheckable}"
    layers = (out.layers.base, out.layers.domain, out.layers.mine, out.layers.input)
    rows = [[word, c.text, c.message or ""] for state, word in STATES for layer in layers for c in layer if c.state == state]
    tables = [bindings.table(COLUMNS, rows, cap=CAP)] if rows else []
    return ReportBlock(**head, lead=lead, tables=tables)
