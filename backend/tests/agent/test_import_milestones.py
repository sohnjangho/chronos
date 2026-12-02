"""선행 칸 없는 공정표의 마일스톤이 일정과 이어진다(전체 흐름 r1 결함 1·2, 고침 A).

자료: 전체 흐름 시험의 공정표 그림 27줄(2027-03-02 ~ 11-12 · 14 「골조 완료」·27 「준공」만 기간 0 · 선행 칸 없음)을
판독한 값으로 옮겼다. 달력은 건설 분야 기본(주 6일 · 대한민국 공휴일). LLM 은 부르지 않는다(빈 칸이 없다 — 제안은
r1 의 답 꼴을 손으로 넣는다).
"""

from dataclasses import replace
from datetime import date

from app.agent.generation import generate
from app.agent.import_proposals import settle_proposals
from app.agent.review import Edits, accept_relations, apply_review
from app.files.schedule_import import ImportedRow, ImportedRows, calendar_of, settle
from app.harness.conditions import Condition
from app.programs.milestones import service
from app.store.schedules import run
from tests import milestone_kit as kit
from tests import schedules

CAL = calendar_of("construction")
D = date.fromisoformat
# (no, 이름, WBS, 기간(일 — 그림의 칸), 착수, 완료)
FIGURE = [
    (1, "측량 및 착공 준비", "G1", 4, "2027-03-02", "2027-03-05"),
    (2, "가설울타리 설치", "G1", 4, "2027-03-02", "2027-03-05"),
    (3, "가설사무실·창고 설치", "G1", 7, "2027-03-04", "2027-03-12"),
    (4, "지장물 조사 및 이설", "G1", 10, "2027-03-08", "2027-03-19"),
    (5, "흙막이 공사(CIP)", "G1", 25, "2027-03-15", "2027-04-16"),
    (6, "터파기 및 잔토 반출", "G1", 25, "2027-03-29", "2027-04-30"),
    (7, "버림콘크리트", "G2", 4, "2027-05-03", "2027-05-07"),
    (8, "기초 철근·거푸집", "G2", 9, "2027-05-10", "2027-05-21"),
    (9, "기초 콘크리트 타설", "G2", 2, "2027-05-24", "2027-05-25"),
    (10, "지하1층 골조", "G2", 22, "2027-05-26", "2027-06-25"),
    (11, "1층 골조", "G2", 15, "2027-06-28", "2027-07-16"),
    (12, "2~3층 골조", "G2", 24, "2027-07-19", "2027-08-20"),
    (13, "4층·옥탑 골조", "G2", 15, "2027-08-23", "2027-09-10"),
    (14, "골조 완료", "G2", 0, "2027-09-10", "2027-09-10"),
    (15, "조적 및 미장", "G3", 36, "2027-08-02", "2027-09-24"),
    (16, "방수공사", "G3", 19, "2027-09-01", "2027-09-30"),
    (17, "창호 및 유리 설치", "G3", 21, "2027-09-06", "2027-10-08"),
    (18, "내부 마감(천장·벽체)", "G3", 20, "2027-09-13", "2027-10-15"),
    (19, "외벽 석재 및 도장", "G3", 23, "2027-09-27", "2027-10-29"),
    (20, "타일 및 도장", "G3", 15, "2027-10-18", "2027-11-05"),
    (21, "기계설비 배관", "G4", 66, "2027-06-14", "2027-09-17"),
    (22, "전기·통신 배선", "G4", 71, "2027-06-14", "2027-09-24"),
    (23, "승강기 설치", "G4", 35, "2027-09-06", "2027-10-29"),
    (24, "소방설비 및 시운전", "G4", 54, "2027-08-02", "2027-10-22"),
    (25, "외부 포장·조경", "G5", 15, "2027-10-18", "2027-11-05"),
    (26, "준공 청소 및 사용승인", "G5", 5, "2027-11-08", "2027-11-12"),
    (27, "준공", "G5", 0, "2027-11-12", "2027-11-12"),
]
GROUPS = [("G1", "가설 및 토공사"), ("G2", "기초 및 골조공사"), ("G3", "마감공사"), ("G4", "설비 및 전기공사"),
          ("G5", "부대 및 준공")]
# r1 에서 남은 제안 23개(후행 3~13·15~26) + 「4층·옥탑 골조 → 골조 완료」 FF(r1 에서 버려진 것으로 본 답). 준공 쪽은 없다.
R1 = [("2", "3", "SS"), ("1", "4", "FS"), ("4", "5", "SS"), ("5", "6", "SS"), ("6", "7", "FS"), ("7", "8", "FS"),
      ("8", "9", "FS"), ("9", "10", "FS"), ("10", "11", "FS"), ("11", "12", "FS"), ("12", "13", "FS"),
      ("12", "15", "SS"), ("15", "16", "SS"), ("15", "17", "SS"), ("14", "18", "FS"), ("15", "19", "FS"),
      ("18", "20", "FS"), ("10", "21", "SS"), ("10", "22", "SS"), ("13", "23", "SS"), ("12", "24", "SS"),
      ("19", "25", "SS"), ("20", "26", "FS"), ("13", "14", "FF")]


def figure(*extra: ImportedRow, end: str = "2027-11-12", drop: tuple[int, ...] = ()) -> ImportedRows:
    """그림을 판독한 행(선행 칸 없음 = preds None). 줄은 파일 차례. end 는 27 「준공」의 날짜, drop 은 뺄 줄 no."""
    rows = tuple(ImportedRow(no, str(no), name, wbs, od, None, D(end if no == 27 else s), D(end if no == 27 else f),
                             read_by="llm") for no, name, wbs, od, s, f in FIGURE if no not in drop)
    return ImportedRows("공정표_그림.png", (*rows, *extra),
                        tuple({"code": c, "name": n, "parent": None} for c, n in GROUPS))


def kinds(rows: ImportedRows) -> dict[str, str]:
    return {a["id"]: a["kind"] for a in settle(rows, CAL).merge(None).parsed["activities"]}


def test_zero_rows_of_a_file_without_preds_are_finish_milestones_unless_on_the_first_day():
    got = kinds(figure())
    assert (got["14"], got["27"]) == ("finish_ms", "finish_ms")
    assert {k for k, v in got.items() if v == "task"} == {str(no) for no, *_ in FIGURE} - {"14", "27"}
    first = ImportedRow(28, "28", "착공", "G1", 0, None, D("2027-03-02"), D("2027-03-02"), read_by="llm")
    assert kinds(figure(first))["28"] == "start_ms"  # 일정의 가장 이른 시작일에 있는 기간 0 줄


def test_zero_row_with_an_empty_preds_cell_stays_a_start_milestone():
    """선행 칸이 있는 표에서 「선행 없음」(빈 칸 = ())은 지금 규칙 그대로 start_ms."""
    rows = ImportedRows("표.csv", (
        ImportedRow(2, "A", "터파기", "0", 5, (), D("2027-03-02"), D("2027-03-08")),
        ImportedRow(3, "M", "기초 완료", "0", 0, (), D("2027-03-08"), D("2027-03-08")),
    ), ({"code": "0", "name": "표", "parent": None},))
    assert kinds(rows) == {"A": "task", "M": "start_ms"}


async def _draft(ctx, llm, rows: ImportedRows):
    """settle → generate(빈 칸 없음 — LLM 을 부르지 않는다) → (초안 일정, 조건, 시작을 고정한 작업)."""
    settled = settle(rows, CAL)
    r = await generate(ctx, llm, domain="construction", level="L2", request="", fixed=settled,
                       facts=[{"label": "착공일", "value": "2027-03-02", "source": "파일"}])
    assert r.schedule is not None, r.reason
    return r.schedule, [c.to_dict() for c in r.conditions], settled.meta()["held"]


def _raw(pairs) -> dict:
    return {"relations": [{"pred": p, "succ": s, "type": t, "reason": "앞 공정 뒤"} for p, s, t in pairs],
            "activities": []}


async def test_imported_milestones_follow_their_predecessors(ctx, llm, session):
    schedule, conditions, held = await _draft(ctx, llm, figure())
    base = run(schedule, conditions)
    out = settle_proposals(schedule, conditions, held, False, _raw(R1))
    by_succ: dict[str, list[tuple]] = {}
    for x in out.relations:
        by_succ.setdefault(x.succ, []).append((x.pred, x.type, x.lag))
    assert by_succ["14"] == [("13", "FF", 0)]  # 골조 완료는 4층·옥탑 골조 뒤에
    tails = {"3", "16", "17", "21", "22", "23", "24", "25", "26"}  # 후행이 없는 작업
    # 판정(controller): 가장 늦게 끝나는 작업(26, 11-12)에만 원본 날짜에서 센 간격(0), 나머지는 FS 0 — 여유가 남는다
    assert sorted(by_succ["27"], key=lambda x: int(x[0])) == [(p, "FS", 0) for p in sorted(tails, key=int)]
    net = [x for x in out.relations if x.succ == "27"]
    assert all(x.reason == "끝 마일스톤을 마지막 작업들에 이음" and x.release for x in net)
    assert out.discarded == 0

    accepted = accept_relations(schedule, out.relations)
    after = run(accepted, conditions)
    assert {i: (r.es, r.ef) for i, r in after.rows.items()} == {i: (r.es, r.ef) for i, r in base.rows.items()}
    assert (after.rows["14"].ef, after.rows["27"].ef) == (D("2027-09-10"), D("2027-11-12"))  # 원본 날짜 그대로
    llm_only = run(accept_relations(schedule, [x for x in out.relations if x.succ != "27"]), conditions)
    critical = {i for i, r in after.rows.items() if r.critical}
    assert len(critical) <= sum(r.critical for r in llm_only.rows.values()) + 1 < len(after.rows)  # 27줄 전부가 아니다
    assert after.rows["3"].tf > 5
    office = replace(accepted, activities=tuple(replace(a, od=a.od + 5) if a.id == "3" else a
                                                 for a in accepted.activities))
    assert run(office, conditions).rows["27"].ef == D("2027-11-12")  # 가설사무실을 여유 안에서 늦춰도 준공 그대로

    promised = [*conditions, kit.cond("finish_by", "2027-11-30")]
    sid = schedules.store(session, accepted, promised)
    late = replace(accepted, activities=tuple(replace(a, od=a.od + 25) if a.id == "13" else a
                                               for a in accepted.activities))
    moved = run(late, promised)
    assert moved.rows["14"].ef == moved.rows["13"].ef > D("2027-09-10")
    assert moved.rows["27"].ef > D("2027-11-30")
    kit.save_now(session, sid, late, promised)
    rows = {r.id: r for r in service.read(session, sid).rows}
    assert rows["14"].forecast == moved.rows["14"].ef and rows["27"].forecast == moved.rows["27"].ef
    assert (rows["27"].kind, rows["27"].status) == ("finish_by", "late")
    assert rows["27"].status_text.startswith("지연 전망")  # 마일스톤 위젯 Task 2: 상태 글 새 말(용어 표 23, preflight 3)


async def test_an_end_milestone_drawn_before_the_last_task_moves_after_it_and_says_so(ctx, llm):
    """그림의 준공(11-10)이 마지막 작업(26, 11-12 끝)보다 앞이면 음수 간격을 만들지 않고 FS 0 — 까닭 글이 밝힌다."""
    schedule, conditions, held = await _draft(ctx, llm, figure(end="2027-11-10"))
    out = settle_proposals(schedule, conditions, held, False, _raw(R1))
    net = {x.pred: x for x in out.relations if x.succ == "27"}
    assert {(x.type, x.lag) for x in net.values()} == {("FS", 0)} and len(net) == 9
    assert net["26"].reason == "원본에서는 「준공」 날짜가 2027-11-10였으나 마지막 작업이 2027-11-12에 끝나 그 뒤로 놓입니다"
    assert {x.reason for p, x in net.items() if p != "26"} == {"끝 마일스톤을 마지막 작업들에 이음"}
    base = run(schedule, conditions)
    after = run(accept_relations(schedule, out.relations), conditions)
    assert after.rows["27"].ef == D("2027-11-12")
    assert {i for i, r in after.rows.items() if (r.es, r.ef) != (base.rows[i].es, base.rows[i].ef)} == {"27"}


async def test_a_middle_milestone_is_not_taken_for_the_end_one(ctx, llm):
    """검토 I1: 준공 줄이 없고 중간 마일스톤(14 골조 완료, 09-10)만 있는데 LLM 이 그 줄에 앞뒤를 주지 않았다 — 원본 날짜가
    가장 늦게 끝나는 작업(26, 11-08~11-12)의 시작일보다 앞이니 끝 마일스톤이 아니다: 안전망을 더하지 않는다."""
    schedule, conditions, held = await _draft(ctx, llm, figure(drop=(27,)))
    out = settle_proposals(schedule, conditions, held, False,
                           _raw([x for x in R1 if "14" not in x[:2]]))
    assert [x for x in out.relations if x.succ == "14"] == []


async def test_no_safety_net_when_the_llm_already_linked_the_end_milestone(ctx, llm):
    schedule, conditions, held = await _draft(ctx, llm, figure())
    out = settle_proposals(schedule, conditions, held, False, _raw([*R1, ("26", "27", "FS")]))
    assert [(x.pred, x.type, x.lag, x.reason) for x in out.relations if x.succ == "27"] == [("26", "FS", 0, "앞 공정 뒤")]


async def test_turning_every_proposal_off_keeps_the_milestone_start_pins(ctx, llm):
    schedule, conditions, held = await _draft(ctx, llm, figure())
    out = settle_proposals(schedule, conditions, held, False, _raw(R1))
    off = Edits(relations_off=[x.id for x in out.relations])
    got = apply_review(schedule, [Condition.from_dict(c) for c in conditions], off, out).schedule
    pins = {a.id: a.constraint for a in got.activities}
    assert (pins["14"].type, pins["14"].date, pins["27"].type, pins["27"].date) == (
        "SNET", D("2027-09-10"), "SNET", D("2027-11-12"))
    assert got.relations == schedule.relations


def contract() -> ImportedRows:
    """계약(기간 0, 02-15) · 착공(기간 0, 첫 작업과 같은 날 03-02) · 터파기 03-02~03-09 · 준공(기간 0, 03-09). 선행 칸 없음."""
    rows = [(1, "계약", 0, "2027-02-15", "2027-02-15"), (2, "착공", 0, "2027-03-02", "2027-03-02"),
            (3, "터파기", 7, "2027-03-02", "2027-03-09"), (4, "준공", 0, "2027-03-09", "2027-03-09")]
    return ImportedRows("공정표_그림.png", tuple(ImportedRow(no, str(no), name, "G1", od, None, D(a), D(b), read_by="llm")
                                              for no, name, od, a, b in rows), ({"code": "G1", "name": "공사", "parent": None},))


async def test_zero_rows_up_to_the_first_task_start_are_start_milestones(ctx, llm):
    """검토 I2: 「가장 이른 시작일」은 기간 있는 줄에서 센다 — 계약·착공은 start_ms, 준공만 finish_ms. 착공 → 터파기(같은 날
    시작) 제안은 남는다(착공이 finish_ms 면 간격 −1 로 버려졌다)."""
    assert kinds(contract()) == {"1": "start_ms", "2": "start_ms", "3": "task", "4": "finish_ms"}
    schedule, conditions, held = await _draft(ctx, llm, contract())
    out = settle_proposals(schedule, conditions, held, False, _raw([("2", "3", "FS")]))
    assert [(x.pred, x.succ, x.type, x.lag) for x in out.relations if x.succ == "3"] == [("2", "3", "FS", 0)]
    assert out.discarded == 0


def test_a_file_of_only_zero_rows_keeps_start_milestones():
    rows = ImportedRows("표.png", tuple(ImportedRow(k, str(k), f"점 {k}", "0", 0, None, D(day), D(day), read_by="llm")
                                      for k, day in ((1, "2027-03-02"), (2, "2027-04-01"))),
                        ({"code": "0", "name": "표", "parent": None},))
    assert kinds(rows) == {"1": "start_ms", "2": "start_ms"}
