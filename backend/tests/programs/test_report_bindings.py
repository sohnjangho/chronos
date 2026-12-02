"""연결 자료 만들개의 틀(Task 4): 맥락(Ctx)은 자료마다 한 번만 읽고, 블록 하나의 실패는 그 블록 한 줄로.

만들개는 시험 안에서 가짜(`t_…` — 등록부에 없는 id, `report_kit.sec(..., raw=True)`)로 BUILDERS 에 넣는다.
읽기 함수는 모듈 속성을 바꿔치기해 센다(Ctx 가 `progress_service.progress(...)` 꼴로 부르므로 듣는다).
"""

import json

import pytest

from app.core.cpm import ScheduleError
from app.errors import ApiError
from app.programs.milestones import service as milestones_service
from app.programs.milestones.schemas import MilestonesOut
from app.programs.progress import service as progress_service
from app.programs.reports import bindings, generator
from app.programs.reports.schemas import ReportBlock, StyleMemory
from app.store import delays as delays_store
from app.store.schedules import NotFound
from app.store.tables import ReportTemplate
from app.store.visuals import TableError
from tests import milestone_kit, report_kit


def count_calls(monkeypatch, module, name: str):
    """module.name 을 부른 수를 세는 감싸개로 바꾼다. 부른 수를 돌려주는 함수."""
    real = getattr(module, name)
    calls: list[int] = []

    def counted(*a, **k):
        calls.append(1)
        return real(*a, **k)

    monkeypatch.setattr(module, name, counted)
    return lambda: len(calls)


def ok_block(s, c, lead: str = "됨") -> ReportBlock:
    return ReportBlock(id=s.id, heading=s.heading, block_kind="table", data_binding=s.data_binding, lead=lead)


async def test_one_broken_builder_does_not_stop_the_report(session, monkeypatch):
    sid = milestone_kit.late(session)
    monkeypatch.setitem(bindings.BUILDERS, "t_ok", lambda s, c: ok_block(s, c))

    def boom(s, c):
        raise ApiError(422, "schedule_invalid", "일정을 계산할 수 없습니다.")

    monkeypatch.setitem(bindings.BUILDERS, "t_bad", boom)
    monkeypatch.setitem(bindings.BUILDERS, "t_bug", lambda s, c: 1 / 0)
    secs = [report_kit.sec("t_bad", id="a", raw=True), report_kit.sec("t_ok", id="b", raw=True), report_kit.sec("t_bug", id="c", raw=True),
            report_kit.sec("wbs_table", id="d")]
    _, _, _, blocks = await generator.generate_report_blocks(session, sid, "monthly", "2027년 3월", secs, StyleMemory())
    assert [b.text for b in blocks[:3]] == ["자료를 읽지 못했습니다 — 일정을 계산할 수 없습니다.", "", "자료를 읽지 못했습니다 — 알 수 없는 오류"]
    assert blocks[1].lead == "됨" and blocks[3].table["rows"]  # 옛 갈래도 그 뒤에 그대로 돈다
    assert [b.id for b in blocks] == ["a", "b", "c", "d"]  # 양식 차례 그대로
    failed = blocks[0]  # 실패 블록의 모양(preflight A13)
    assert (failed.heading, failed.block_kind, failed.data_binding, failed.lead, failed.tables) == ("시험 항목", "table", "t_bad", "", [])
    # 전체 검토 I-6 · R-42 ⑥: 실패 여부는 글자가 아니라 블록의 칸(failed)으로 — 화면이 그 블록에 「읽지 못함」을 단다.
    # 실패하지 않은 블록에는 칸이 아예 실리지 않는다(저장 꼴 · 고정 자료 그대로, 옛 블록은 칸 없이 읽힌다)
    assert [b.failed for b in blocks] == [True, False, True, False]
    assert blocks[0].model_dump()["failed"] is True and "failed" not in blocks[1].model_dump()
    old = ReportBlock.model_validate({"id": "x", "heading": "옛", "block_kind": "table", "data_binding": "wbs_table", "text": ""})
    assert old.failed is False and "failed" not in old.model_dump(mode="json")


async def test_failed_builder_keeps_earlier_writes(session, monkeypatch):
    """만들개 하나의 실패(rollback)가 지연 묶음 읽기(refresh)의 쓰기도, 앞 만들개의 쓰기도 지우지 않는다(A8)."""
    sid = milestone_kit.late(session)
    real_report = delays_store.report

    def report_that_writes(s, schedule_id):  # 낡은 분석을 다시 하는 refresh 처럼 commit 전에 쓴다
        s.add(ReportTemplate(schedule_id=schedule_id, cadence="monthly", name="읽기 중 쓴 것", is_default=False,
                             sections_json=[], style_json={}, created_by="시험"))
        return real_report(s, schedule_id)

    def writer(s, c):
        c.session.add(ReportTemplate(schedule_id=sid, cadence="monthly", name="만들개가 쓴 것", is_default=False,
                                     sections_json=[], style_json={}, created_by="시험"))
        return ok_block(s, c)

    def boom(s, c):
        c.session.add(ReportTemplate(schedule_id=sid, cadence="monthly", name="실패한 만들개가 쓴 것", is_default=False,
                                     sections_json=[], style_json={}, created_by="시험"))
        raise TableError("그릴 자료가 없습니다.")

    monkeypatch.setattr(delays_store, "report", report_that_writes)
    monkeypatch.setitem(bindings.BUILDERS, "t_write", writer)
    monkeypatch.setitem(bindings.BUILDERS, "t_bad", boom)
    # 실패 → 씀 → 실패: 첫 실패는 commit 앞에서 불렀다면 읽기 중 쓴 것을, 둘째 실패는 블록마다 commit 하지 않으면 앞 만들개의 쓰기를 지운다
    secs = [report_kit.sec("t_bad", id="x", raw=True), report_kit.sec("t_write", id="w", raw=True), report_kit.sec("t_bad", id="y", raw=True),
            report_kit.sec("delay_table", id="d")]
    _, _, _, blocks = await generator.generate_report_blocks(session, sid, "monthly", "2027년 3월", secs, StyleMemory())
    failed = "자료를 읽지 못했습니다 — 그릴 자료가 없습니다."
    assert [b.text for b in blocks[:3]] == [failed, "", failed]
    assert blocks[3].data_binding == "delay_table"  # 뒤 블록도 세션을 쓸 수 있다
    session.expire_all()
    names = [t.name for t in session.query(ReportTemplate).filter_by(schedule_id=sid)]
    assert sorted(names) == ["만들개가 쓴 것", "읽기 중 쓴 것"]  # 실패한 만들개가 쓴 것은 되돌려졌다


def test_ctx_reads_each_source_once(session, monkeypatch):
    calls = count_calls(monkeypatch, progress_service, "progress")
    c = report_kit.ctx(session, milestone_kit.late(session))
    c.progress()
    c.progress()
    assert calls() == 1


def test_ctx_reads_nothing_until_asked_and_every_source_once(session, monkeypatch):
    sid = milestone_kit.late(session)
    counts = {
        "progress": count_calls(monkeypatch, progress_service, "progress"),
        "read_schedule": count_calls(monkeypatch, progress_service, "read_schedule"),
        "milestones": count_calls(monkeypatch, milestones_service, "read"),
        "delays": count_calls(monkeypatch, delays_store, "report"),
    }
    c = report_kit.ctx(session, sid)
    assert {k: n() for k, n in counts.items()} == dict.fromkeys(counts, 0)  # 생성자에서 읽지 않는다(A9)
    for _ in range(2):
        c.milestones()
        c.delays()
        c.view()
        c.calendar()
    # progress 안에서 부르는 read_schedule 은 진행 모듈 안의 일이라 세지 않게 progress 는 마지막에
    assert counts["read_schedule"]() == 1  # view · calendar 가 한 번 읽기를 나눠 쓴다
    c.progress()
    c.progress()
    assert (counts["progress"](), counts["milestones"](), counts["delays"]()) == (1, 1, 1)
    assert c.view()["version"] == c.progress().version
    assert c.calendar().workdays_between(milestone_kit.START, milestone_kit.DATA_DATE) == 2  # 주 5일 달력(3/2 · 3/3)
    assert c.day("2027-03-05") == "2027.03.05"


def test_ctx_remembers_a_failed_read(session, monkeypatch):
    """읽다가 난 오류도 한 번만 — 같은 자료를 쓰는 블록 둘이 같은 까닭으로 실패한다."""
    calls: list[int] = []

    def broken(*a):
        calls.append(1)
        raise ApiError(422, "schedule_invalid", "일정을 계산할 수 없습니다.")

    monkeypatch.setattr(milestones_service, "read", broken)
    c = report_kit.ctx(session, milestone_kit.late(session))
    for _ in range(2):
        with pytest.raises(ApiError):
            c.milestones()
    assert calls == [1]


async def test_generation_reads_each_source_once(session, monkeypatch):
    """옛 갈래(공정률 · 지연 묶음)와 새 만들개가 같은 Ctx 를 나눠 쓴다 — 보고서 하나에 한 번."""
    sid = milestone_kit.late(session)
    progress_n = count_calls(monkeypatch, progress_service, "progress")
    delays_n = count_calls(monkeypatch, delays_store, "report")

    def both(s, c):
        c.progress()
        c.delays()
        return ok_block(s, c)

    monkeypatch.setitem(bindings.BUILDERS, "t_both", both)
    monkeypatch.setitem(bindings.BUILDERS, "t_both2", both)
    secs = [report_kit.sec("t_both", id="a", raw=True), report_kit.sec("t_both2", id="b", raw=True),
            report_kit.sec("wbs_table", id="c"), report_kit.sec("delay_table", id="d")]
    await generator.generate_report_blocks(session, sid, "monthly", "2027년 3월", secs, StyleMemory())
    assert (progress_n(), delays_n()) == (1, 1)


async def test_sections_without_a_new_binding_read_nothing_new(session, monkeypatch):
    """양식에 없는 연결 자료의 함수는 부르지 않는다. (preflight A10: 1/0 으로 바꾸면 build() 가 잡아 늘 통과하므로
    부른 것을 쌓아 단언한다. 같은 가짜가 양식에 있으면 부르는 것을 함께 봐서 이 시험이 실패할 수 있음을 보인다.)"""
    sid = milestone_kit.late(session)
    called: list[int] = []
    monkeypatch.setattr(milestones_service, "read", lambda *a: called.append(1))
    monkeypatch.setitem(bindings.BUILDERS, "t_ms", lambda s, c: (c.milestones(), ok_block(s, c))[1])
    blk = await report_kit.one(session, sid, "wbs_table")
    assert blk.table["rows"] and called == []
    await report_kit.one(session, sid, "t_ms", sec={"raw": True})
    assert called == [1]


def test_table_cuts_rows_and_counts_the_rest():
    t = bindings.table(["가"], [[i] for i in range(5)], cap=3)
    assert (len(t.rows), t.more) == (3, 2) and bindings.table(["가"], [[1]], cap=3).more == 0
    assert t.rows == [["0"], ["1"], ["2"]]  # 칸은 글
    noted = bindings.table(["가"], [], cap=3, caption="표", note="자료가 없습니다")
    assert (noted.caption, noted.note, noted.rows, noted.more) == ("표", "자료가 없습니다", [], 0)
    assert bindings.MORE.format(2) == "외 2개"


def lead_set_after(s, c) -> ReportBlock:
    blk = ok_block(s, c)
    blk.lead = "가" * 2001  # 만든 뒤에 바꾼 칸은 pydantic 이 검사하지 않는다
    return blk


def thirteen_tables(s, c) -> ReportBlock:
    return ok_block(s, c).model_copy(update={"tables": [bindings.table(["가"], [], cap=1)] * 13})


OVER = "만든 블록이 보고서의 크기 한도를 넘었거나 모양이 맞지 않습니다"


@pytest.mark.parametrize(
    ("make", "reason"),
    [
        (lambda s, c: ok_block(s, c, lead="가" * 2001), OVER),
        (lead_set_after, OVER),
        (thirteen_tables, OVER),
        (lambda s, c: bindings.table(["가"] * 25, [], cap=1), OVER),
        (lambda s, c: "블록이 아님", "알 수 없는 오류"),
    ],
    ids=["lead-made-too-long", "lead-set-too-long-after", "thirteen-tables", "too-many-columns", "not-a-block"],
)
def test_block_over_the_bounds_becomes_the_failure_text(session, monkeypatch, make, reason):
    """만들개의 결과는 Task 3 의 한도(lead 2,000자 · 표 12개 · 열 24 · 칸 2,000자 …)로 다시 검사한다 — 넘으면 저장되지 않고 실패 글."""
    monkeypatch.setitem(bindings.BUILDERS, "t_big", make)
    c = report_kit.ctx(session, milestone_kit.late(session))
    blk = bindings.build(report_kit.sec("t_big", raw=True), c)
    assert blk.text == f"자료를 읽지 못했습니다 — {reason}"
    assert ReportBlock.model_validate(blk.model_dump()) == blk


def test_failure_text_is_short_and_safe(session, monkeypatch):
    """까닭은 서버의 한국어 오류 글(한 줄로, 길면 자름)이고, 그 밖의 예외는 글을 싣지 않는다(경로 · 값 · 스택 없음)."""
    def leaky(s, c):
        raise RuntimeError("/Users/someone/app/secret.py token=abc123")

    def long_api(s, c):
        raise ApiError(422, "x", "첫 줄\n둘째 줄 " + "가" * 500)

    monkeypatch.setitem(bindings.BUILDERS, "t_leaky", leaky)
    monkeypatch.setitem(bindings.BUILDERS, "t_long", long_api)
    c = report_kit.ctx(session, milestone_kit.late(session))
    assert bindings.build(report_kit.sec("t_leaky", raw=True), c).text == "자료를 읽지 못했습니다 — 알 수 없는 오류"
    text = bindings.build(report_kit.sec("t_long", raw=True), c).text
    assert text.startswith("자료를 읽지 못했습니다 — 첫 줄 둘째 줄 가") and "\n" not in text and len(text) <= 220


async def test_write_that_fails_at_commit_becomes_the_failure_text(session, monkeypatch):
    """만들개(또는 그 안에서 처음 읽힌 자료)의 쓰기가 commit 때에야 실패해도(제약 위반 · database is locked) 그 블록만 실패 글(검토 M-1)."""
    sid = milestone_kit.late(session)

    def writer(s, c):
        c.session.add(ReportTemplate(schedule_id=sid, cadence="monthly", name="앞 만들개가 쓴 것", is_default=False,
                                     sections_json=[], style_json={}, created_by="시험"))
        return ok_block(s, c)

    def bad_write(s, c):  # name 은 NOT NULL — add 만으로는 flush 되지 않고 commit 때 IntegrityError
        c.session.add(ReportTemplate(schedule_id=sid, cadence="monthly", name=None, is_default=False,
                                     sections_json=[], style_json={}, created_by="시험"))
        return ok_block(s, c)

    monkeypatch.setitem(bindings.BUILDERS, "t_write", writer)
    monkeypatch.setitem(bindings.BUILDERS, "t_bad_write", bad_write)
    secs = [report_kit.sec("t_write", id="a", raw=True), report_kit.sec("t_bad_write", id="b", raw=True), report_kit.sec("wbs_table", id="c")]
    _, _, _, blocks = await generator.generate_report_blocks(session, sid, "monthly", "2027년 3월", secs, StyleMemory())
    assert [b.text for b in blocks[:2]] == ["", "자료를 읽지 못했습니다 — 알 수 없는 오류"]
    assert blocks[1].lead == "" and blocks[2].table["rows"]
    session.expire_all()
    assert [t.name for t in session.query(ReportTemplate).filter_by(schedule_id=sid)] == ["앞 만들개가 쓴 것"]


@pytest.mark.parametrize(
    ("exc", "reason"),
    [
        (ScheduleError("cycle", {"path": ["/Users/someone/secret"]}), "선후 관계가 고리를 이룹니다."),
        (ScheduleError("no_workdays", {}), "일할 수 있는 날이 없는 달력입니다."),
        (NotFound("/Users/someone/app.db 일정 99"), "일정을 찾을 수 없습니다."),
    ],
    ids=["cycle", "no-workdays", "not-found"],
)
def test_schedule_errors_show_the_server_message(session, monkeypatch, exc, reason):
    """지연 묶음 읽기(delays.report)는 ScheduleError · NotFound 를 날것으로 던진다 — 까닭은 서버의 한국어 글(검토 M-2).
    예외의 str() · detail 은 싣지 않는다."""
    def raw(*a):
        raise exc

    monkeypatch.setattr(delays_store, "report", raw)
    monkeypatch.setitem(bindings.BUILDERS, "t_delays", lambda s, c: (c.delays(), ok_block(s, c))[1])
    c = report_kit.ctx(session, milestone_kit.late(session))
    assert bindings.build(report_kit.sec("t_delays", raw=True), c).text == f"자료를 읽지 못했습니다 — {reason}"


def test_validation_error_from_a_source_is_not_called_over_the_bounds(session, monkeypatch):
    """자료를 읽다가 난 ValidationError(저장 자료의 모양)는 「블록이 한도를 넘었다」가 아니다(검토 M-3)."""
    monkeypatch.setattr(milestones_service, "read", lambda *a: MilestonesOut.model_validate({}))
    monkeypatch.setitem(bindings.BUILDERS, "t_ms", lambda s, c: (c.milestones(), ok_block(s, c))[1])
    c = report_kit.ctx(session, milestone_kit.late(session))
    assert bindings.build(report_kit.sec("t_ms", raw=True), c).text == "자료를 읽지 못했습니다 — 알 수 없는 오류"


async def test_duplicate_section_ids_get_their_own_blocks(session, monkeypatch):
    """양식의 절 id 가 유일하다는 보장이 없다 — 새 블록은 절 차례로 짝짓는다(검토 M-5)."""
    sid = milestone_kit.late(session)
    monkeypatch.setitem(bindings.BUILDERS, "t_one", lambda s, c: ok_block(s, c, lead="하나"))
    monkeypatch.setitem(bindings.BUILDERS, "t_two", lambda s, c: ok_block(s, c, lead="둘"))
    secs = [report_kit.sec("t_one", id="s3", raw=True), report_kit.sec("manual_input", "manual", id="s3"),
            report_kit.sec("t_two", id="s3", raw=True)]
    _, _, _, blocks = await generator.generate_report_blocks(session, sid, "monthly", "2027년 3월", secs, StyleMemory())
    assert [(b.data_binding, b.lead) for b in blocks] == [("t_one", "하나"), ("manual_input", ""), ("t_two", "둘")]


def test_build_all_builds_only_registered_builders_in_the_template(session, monkeypatch):
    monkeypatch.setitem(bindings.BUILDERS, "t_ok", lambda s, c: ok_block(s, c))
    c = report_kit.ctx(session, milestone_kit.late(session))
    built = bindings.build_all([report_kit.sec("wbs_table", id="a"), report_kit.sec("t_ok", id="b", raw=True)], c)
    # 열쇠는 절 차례(검토 M-5 — 절 id 는 겹칠 수 있다)
    assert list(built) == [1] and built[1].lead == "됨"


def test_frame_fixture_is_a_valid_block():
    """Task 5 · 6 의 그리개 시험이 쓰는 손으로 적은 블록(preflight A1 글자 그대로)."""
    frame = json.loads((report_kit.BLOCKS / "_frame.json").read_text(encoding="utf-8"))
    blk = ReportBlock.model_validate(frame)
    first, second = blk.tables
    assert (first.more, first.groups[1], first.rows[0][1], first.row_links) == (
        3, {"label": "기한 기준", "span": 3}, "골조 완료\n기한 조건", ["https://example.com/a", "javascript:alert(1)"])
    assert (second.rows, second.note) == ([], "자료가 없습니다")
    assert "<h2>틀 견본</h2>" in report_kit.html([frame]) and "틀 견본" in report_kit.document_xml([frame])


def test_golden_compares_and_writes(tmp_path, monkeypatch):
    monkeypatch.setattr(report_kit, "BLOCKS", tmp_path)
    blk = ReportBlock(id="g", heading="고정", block_kind="table", data_binding="manual_input", lead="한 문장")
    monkeypatch.setenv("CHRONOS_WRITE_GOLDEN", "1")
    with pytest.raises(pytest.fail.Exception):
        report_kit.golden("g", blk)  # 쓰고 일부러 실패한다(켜 둔 채로 통과하지 못한다)
    monkeypatch.delenv("CHRONOS_WRITE_GOLDEN")
    report_kit.golden("g", blk)
    with pytest.raises(AssertionError):
        report_kit.golden("g", blk.model_copy(update={"lead": "다른 문장"}))
