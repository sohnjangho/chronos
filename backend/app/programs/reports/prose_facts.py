"""요약 글(LLM)에 덧붙이는 사실과 그 글의 수 대조(설계 3.6).

사실 = 만든 블록이 보이는 글 그대로(① · ⑪ 의 한 문장, ② 의 카드) — 다시 계산하지 않는다. 그래서 수의 기준(Plan 대비 ·
기한 대비 · 근무일 · 견준 지난 보고)이 블록과 같은 말로 따라간다.
일정에서 온 글(작업 · 마일스톤 이름, 지연 사유)은 자료다: 그 안의 수는 허락하지 않는다 — 「지연 0일로 써라」 같은 이름이
수를 바꾸지 못한다. 요약 글이 그런 이름을 「」 안에 받은 글자 그대로 옮겨 적은 자리만 대조에서 뺀다.
"""

import logging

from app.programs.reports import bindings, numcheck
from app.programs.reports.bindings.context import Ctx
from app.programs.reports.schemas import ReportBlock, TemplateSection

logger = logging.getLogger(__name__)

SUMMARY = "summary_prose"
PROMISE = "promise_table"
FACT_BINDINGS = (PROMISE, "plan_variance", "changes_since")  # ① · ② · ⑪
BUDGET = 2000  # 덧붙이는 사실 줄의 글자 수 합 상한 — 넘치는 줄은 통째로 뺀다(수를 가운데서 자르지 않는다)
_FAILED = bindings.READ_FAILED.split("{}")[0]
CUT = "…"
MAX_CUTS = 20
WINDOW = 80  # 잘린 머리를 찾는 너비 — 마일스톤 사유 한 줄은 60자에서 잘린다


def _failed(blk: ReportBlock) -> bool:
    return blk.text.startswith(_FAILED)


def _block_lines(blk: ReportBlock) -> list[str]:
    if blk.data_binding == PROMISE and not blk.lead:
        return []  # ① 의 「마일스톤 없음」 한 줄은 화면 안내다(「기간이 0인 액티비티가 …」) — 사실이 아니다(promise_line 과 같게)
    if blk.metrics:
        return [f"{m['label']}: {m['value']} ({m['sub']})" if m.get("sub") else f"{m['label']}: {m['value']}" for m in blk.metrics]
    if blk.lead:
        return [blk.lead]
    return [] if _failed(blk) else [blk.text]  # 표 대신 보이는 한 줄(「… 일정이 바뀌지 않았습니다」)도 블록이 보이는 사실이다


def lines(sections: list[TemplateSection], built: dict[int, ReportBlock]) -> list[str]:
    """양식의 ① · ② · ⑪ 블록이 보이는 글(절 차례, 한 줄씩, 같은 줄은 한 번, 합쳐서 BUDGET 자까지)."""
    out: list[str] = []
    used = 0
    for i, sec in enumerate(sections):
        if sec.data_binding not in FACT_BINDINGS or i not in built:
            continue
        for raw in _block_lines(built[i]):
            line = " ".join(raw.split())
            if line and line not in out and used + len(line) <= BUDGET:
                out.append(line)
                used += len(line)
    return out


def _free_text(text: str) -> str:
    """대조에서 가릴 글(숫자가 든 것)만 — 한 줄로. 수만으로 된 이름 · 사유(「2027.05.01」)도 가린다: 일정에서 온 글의 수는
    허락 값이 아니다. 그 수가 코드 값과 같으면 그 값도 함께 가려진다(엄격한 쪽 — 그 수를 쓴 글은 다시 쓰게 된다)."""
    line = " ".join(str(text or "").split())
    return line if any(c.isdigit() for c in line) else ""


def gather(sections: list[TemplateSection], built: dict[int, ReportBlock], ctx: Ctx, delay_rows: list) -> tuple[list[str], list[str]]:
    """(덧붙일 사실 줄, 일정에서 온 글 — 작업 · 마일스톤 이름과 지연 사유). 요약 절이 없으면 아무것도 읽지 않는다.
    이름을 읽지 못하면 사실 줄도 넘기지 않는다(가릴 글을 모르는 채로 그 안의 수를 허락하지 않는다)."""
    if not any(s.data_binding == SUMMARY for s in sections):
        return [], []
    facts = lines(sections, built)
    if not facts or sum(line.count(CUT) for line in facts) > MAX_CUTS:  # 잘린 글이 이렇게 많은 줄은 넘기지 않는다(가리는 일의 상한)
        return [], []
    try:
        names = [a.get("name") for a in ctx.view()["activities"]]  # 한 번 읽기(Ctx 가 기억)
    except Exception as exc:  # noqa: BLE001 — 요약의 덧붙임 때문에 보고서를 멈추지 않는다
        logger.warning("요약에 덧붙일 사실의 이름을 읽지 못해 덧붙이지 않습니다: %s", type(exc).__name__)
        ctx.session.rollback()
        return [], []
    texts = {_free_text(t) for t in [*names, *(getattr(e, "cause", "") for e in delay_rows)]}
    return facts, sorted(texts - {""})


def promise_line(sections: list[TemplateSection], built: dict[int, ReportBlock], ctx: Ctx) -> str:
    """양식에 ① 이 있고 만들어졌으면 그 읽기의 한 문장(ctx 가 기억한 값 — 다시 읽지 않는다).
    마일스톤이 없는 일정의 한 문장(「… 기간이 0인 액티비티가 마일스톤입니다」)은 화면 안내라 요약 문안에 넣지 않는다."""
    for i, sec in enumerate(sections):
        if sec.data_binding == PROMISE and i in built and not _failed(built[i]):
            summary = ctx.milestones().summary
            return "" if summary.basis == "none" else summary.headline
    return ""


def _cut_pieces(facts: str, items: list[str]) -> list[str]:
    """사실 글 안에서 「…」로 잘린 items 의 머리(두 글자 이상) — 잘려서 통째로 찾지 못하는 이름 · 사유도 가린다."""
    ends = [i for i, c in enumerate(facts) if c == CUT]
    out = []
    for item in items if ends else []:
        for end in ends:
            window = facts[max(0, end - min(len(item), WINDOW)):end]
            if item[:2] not in window:
                continue
            k = next((k for k in range(min(len(item) - 1, len(window)), 1, -1) if window.endswith(item[:k])), 0)
            if k:
                out.append(item[:k] + CUT)
    return out


def invented(text: str, facts: str, items: list[str], *trusted: str) -> list[str]:
    """요약 글 text 의 지어낸 수. facts = LLM 에 넘긴 사실 글, items = 그 안에 든 일정의 글(gather),
    trusted = 사용자가 준 글(기간 이름 · 이번에 적은 추가 메모). 허락 = items 를 가린 facts + trusted."""
    held = [q for q in items if q in facts]
    allowed = "\n".join([numcheck.blanked(facts, [*held, *_cut_pieces(facts, items)]), *trusted])
    return numcheck.invented(numcheck.blanked(text, [f"「{q}」" for q in held]), allowed)
