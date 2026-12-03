"""② 계획 이행률과 편차(plan_variance): 카드 값은 진행 화면과 같은 함수(progress · read_schedule)의 값이다."""

import json

from app.programs.progress import service as progress_service
from app.programs.progress.schemas import CpmOut
from app.programs.reports import fmt, learn_outline
from app.programs.reports.bindings import plan_variance
from app.programs.reports.bindings.context import Ctx
from tests import milestone_kit, report_kit


async def test_cards_are_the_progress_values(session):
    assert learn_outline.infer_binding("2. 계획 이행률 및 공정 편차") == ("kpi", "plan_variance")
    sid = milestone_kit.late(session)
    prog, view = progress_service.progress(session, sid, "month"), progress_service.read_schedule(session, sid)[0]
    blk = await report_kit.one(session, sid, "plan_variance", "kpi")
    # R-24: 기한 여유 카드는 공정률 창의 말을 이름 · 값으로 나눈다 — 위젯 병합 뒤 창의 말은 「{기한 낱말}까지 여유 n일」 · 「기한 초과 n일」
    word = view["display"]["deadline_label"]
    assert [m["label"] for m in blk.metrics] == ["계획 이행률(누계)", "크리티컬 패스 편차(근무일)", "완료일 편차(근무일)", f"{word}까지 여유"]
    assert prog.cpm.plan_compliance is None and blk.metrics[0]["value"] == "—"       # 기준일 전에 끝났어야 할 작업이 없다
    assert blk.metrics[1] == {"label": "크리티컬 패스 편차(근무일)", "value": f"{prog.cpm.critical_variance.days:+d}일", "sub": "가장 큰 작업: 기초 공사"}
    assert blk.metrics[2]["value"] == f"{prog.finish.delta:+d}일" == "+3일" and blk.metrics[2]["sub"] == "Plan 2027.03.26 → 지금 2027.03.31"
    assert blk.metrics[3] == {"label": f"{word}까지 여유", "value": f"{prog.finish.deadline_float}일", "sub": f"{word} 2027.04.09"}
    assert blk.metrics[3]["value"] == "7일"
    report_kit.golden("plan_variance", blk)


def test_no_plan_is_one_line(session, monkeypatch):
    c = report_kit.ctx(session, milestone_kit.late(session))
    prog = c.progress()
    bare = prog.model_copy(update={"cpm": CpmOut(plan_compliance=None, critical_variance=None, finish_variance=None)})
    monkeypatch.setattr(Ctx, "progress", lambda self: bare)
    blk = plan_variance.build(report_kit.sec("plan_variance", "kpi"), c)
    assert (blk.metrics, blk.text) == ([], "Plan 이 없어 이행률과 편차를 내지 않았습니다")


SIGNED_DAYS = report_kit.ROOT / "frontend/src/shared/reports/__fixtures__/signed_days.json"  # 화면 시험(sameText.test.ts)도 읽는다


def test_signed_days_is_the_progress_screen_rule():
    """편차 글은 공정률 창(shared/progress/format.ts 의 days)과 같은 꼴 — 0 은 부호 없이, 빼기는 U+2212."""
    cases = json.loads(SIGNED_DAYS.read_text(encoding="utf-8"))
    assert [fmt.signed_days(n) for n, _ in cases] == [text for _, text in cases]


def test_zero_and_negative_variance_read_like_the_progress_screen(session, monkeypatch):
    c = report_kit.ctx(session, milestone_kit.late(session))
    prog = c.progress()
    cpm = prog.cpm.model_copy(update={
        "critical_variance": prog.cpm.critical_variance.model_copy(update={"days": 0}),
        "finish_variance": prog.cpm.finish_variance.model_copy(update={"days": -2}),
    })
    monkeypatch.setattr(Ctx, "progress", lambda self: prog.model_copy(update={"cpm": cpm}))
    blk = plan_variance.build(report_kit.sec("plan_variance", "kpi"), c)
    assert [m["value"] for m in blk.metrics[1:3]] == ["0일", "−2일"]


DEADLINE_FLOAT = report_kit.ROOT / "frontend/src/shared/reports/__fixtures__/deadline_float.json"  # 화면 시험도 읽는다


def test_deadline_margin_is_the_progress_window_words():
    """기한 여유는 공정률 창(KpiRow floatText)과 같은 말 — 부호 없이 0 이상 「{기한 낱말}까지 여유 n일」, 음수 「기한 초과 n일」
    (위젯 병합 뒤 창의 말 — 고정 자료에 기한 낱말 칸을 더함)."""
    cases = json.loads(DEADLINE_FLOAT.read_text(encoding="utf-8"))
    assert [list(fmt.deadline_margin(n, word)) for n, word, _, _ in cases] == [[label, value] for _, _, label, value in cases]


def test_past_deadline_card_reads_like_the_progress_window(session, monkeypatch):
    c = report_kit.ctx(session, milestone_kit.late(session))
    prog = c.progress()
    monkeypatch.setattr(Ctx, "progress", lambda self: prog.model_copy(update={"finish": prog.finish.model_copy(update={"deadline_float": -2})}))
    blk = plan_variance.build(report_kit.sec("plan_variance", "kpi"), c)
    assert (blk.metrics[3]["label"], blk.metrics[3]["value"]) == ("기한 초과", "2일")    # 위젯 병합 뒤 창의 말(옛 「기한 넘김」)
    assert all("-" not in m["value"] for m in blk.metrics)                                # 한 블록에 ASCII 빼기가 없다


async def test_kpi_summary_still_has_five_cards(session):          # 옛 KPI 는 그대로(설계 3.4)
    assert len((await report_kit.one(session, milestone_kit.late(session), "kpi_summary", "kpi")).metrics) == 5
