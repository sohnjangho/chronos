"""마일스톤 추적 읽기 API: GET /api/schedules/{id}/milestones — 줄·요약·한 문장·묶음·지연 분석을 서버 한 함수가 낸다.

마일스톤 위젯 Task 2: 서버 글의 기대값을 실무 용어(계획의 용어 표)로 바꿨다 — 수·상태·차례는 그대로.

자료는 tests/milestone_kit.py(주 5일, 2027-03-01 시작, 일정 이름 「시험 일정」).
"""

from dataclasses import replace
from datetime import date

from app.core.calendar import WorkCalendar
from app.core.model import Activity, CalendarSpec, Relation, Schedule
from app.core.progress import Bar
from app.programs.milestones.promises import Promise
from app.programs.milestones.rows import line
from app.programs.milestones.sentence import EMPTY, MANY, summary
from app.store.activity import feature_name
from app.store.schedules import create_schedule
from tests import milestone_kit as kit
from tests import schedules


def get(client, admin, sid) -> dict:
    r = client.get(f"/api/schedules/{sid}/milestones", headers=admin)
    assert r.status_code == 200, r.json()
    return r.json()


def progress(client, admin, sid) -> dict:
    r = client.get(f"/api/schedules/{sid}/progress", headers=admin)
    assert r.status_code == 200, r.json()
    return r.json()


def by_id(got: dict) -> dict[str, dict]:
    return {r["id"]: r for r in got["rows"]}


def test_rows_match_the_progress_window(client, session, admin):  # 설계 2절 「숫자가 다르면 실패」
    sid = kit.late(session)
    got = get(client, admin, sid)
    prog = {m["id"]: m for m in progress(client, admin, sid)["milestones"]}
    for r in got["rows"]:
        assert (r["forecast"], r["plan"]) == (prog[r["id"]]["actual_or_forecast"], prog[r["id"]]["plan"])
    assert by_id(got)["M1"]["delta"] == prog["M1"]["delta"] == 3


def test_late_schedule(client, session, admin):
    got = get(client, admin, kit.late(session))
    assert [(r["id"], r["kind"], r["status_text"], r["glyph"]) for r in got["rows"]] == [
        ("M1", "plan", "지연 전망 · 3일", "▲"), ("M2", "milestone_by", "지연 전망 · 2일", "▲"),
        ("M3", "finish_by", "여유 부족 · 7일", "◐")]
    m2, m3 = by_id(got)["M2"], by_id(got)["M3"]
    assert (m2["promise"], m2["forecast"], m2["delta"], m2["days_left"], m2["violated"], m2["kind_label"]) == (
        "2027-03-22", "2027-03-24", 2, 19, True, "마일스톤 기한")
    assert (by_id(got)["M3"]["kind_label"], by_id(got)["M1"]["kind_label"], by_id(got)["M1"]["days_left"]) == (
        "완료 기한", "Plan", None)  # 분야의 기한 낱말 · 기한 없는 줄은 잔여일 없음(설계 4절)
    assert (m3["promise"], m3["delta"], m3["days_left"], m3["violated"]) == ("2027-04-09", -7, 37, False)
    s = got["summary"]
    assert (s["basis"], s["total"], s["remaining"], s["keeping"], s["late"], s["tight"], s["tone"]) == (
        "promise", 2, 2, 1, 1, 1, "late")
    assert s["headline"] == "남은 기한 마일스톤 2개 중 1개 기한 내 전망"
    # preflight 2: 지연 기록이 없는 이 시험의 사유는 Plan 대비, 기한 줄 지연은 M2 하나라 「· 외 n개」가 없다
    assert s["detail"] == "▲ 골조 완료: 기한(3월 22일)보다 2일 지연 전망 — 골조 공사 종료가 Plan 보다 3일 늦음"
    assert s["focus_id"] == "M2"  # 한 문장이 말하는 줄(Plan 줄 M1 이 더 늦어도 기한 마일스톤 가운데서 고른다)
    assert got["counts"] == {"all": 3, "late": 2, "tight": 1, "ok": 0, "done": 0} and got["many"] is False
    assert (got["data_date"], got["version"], got["span"]) == ("2027-03-03", 2, {"start": "2027-03-01", "finish": "2027-04-09"})
    assert (got["name"], got["data_date_assumed"]) == ("시험 일정", False)
    assert got["groups"] == [{"code": "1", "name": "기초", "total": 1, "late": 1, "tight": 0},
                             {"code": "2", "name": "골조", "total": 1, "late": 1, "tight": 0},
                             {"code": "3", "name": "마감", "total": 1, "late": 0, "tight": 1}]
    assert [r["group"] for r in got["rows"]] == ["1", "2", "3"]
    # M2 는 후행 M3 까지 여유 5일 — 크리티컬 아님
    assert (m2["plan"], m2["critical"], m2["reason"], m2["reason_full"]) == (
        "2027-03-19", False, "골조 공사 종료가 Plan 보다 3일 늦음", "골조 공사 종료가 Plan 보다 3일 늦음")


def test_why_chains_run_through_tasks_and_hide_the_inner_chain(client, session, admin):
    """지연 분석의 사슬은 마일스톤이 아닌 작업(A·B·C)을 지난다 — 이름·막대를 모든 활동에서 찾는다(Task 2 걱정).
    why() 의 안쪽 칸 _chain_ids 는 응답에 나오지 않는다."""
    sid = kit.late(session)
    got = get(client, admin, sid)
    m3 = by_id(got)["M3"]["why"]
    assert [c["id"] for c in m3["chain"]] == ["C", "B", "A"]
    assert m3["chain"][0] == {"id": "C", "name": "마감 공사", "start": "2027-03-25", "finish": "2027-03-31",
                              "done": False, "critical": True}
    assert (m3["promise"], m3["forecast"], m3["delta"], m3["plan"], m3["violated"], m3["plan_note"]) == (
        "2027-04-09", "2027-03-31", -7, "2027-03-26", False, None)
    raw = client.get(f"/api/schedules/{sid}/milestones", headers=admin).text
    assert "_chain_ids" not in raw


def test_delay_records_become_the_reason_and_open_ones_do_not(client, session, admin):
    sid = kit.late(session)
    kit.delay(session, sid, "A", 3, "비로 타설 중지", date(2027, 3, 3))
    kit.delay(session, sid, "B", 2, "자재", date(2027, 3, 15), "open")
    got = get(client, admin, sid)
    m2 = by_id(got)["M2"]
    assert m2["reason"] == "기초 공사 3일 지연(비로 타설 중지)"
    w = m2["why"]
    assert w["delays"] == [{"activity_id": "A", "name": "기초 공사", "days": 3, "cause": "비로 타설 중지", "date": "2027-03-03"}]
    assert (w["open_count"], w["open_names"]) == (1, ["골조 공사"])
    assert [c["id"] for c in w["chain"]] == ["B", "A"]
    # preflight 2: 지연 사유는 이 시험(반영 지연 A)에서 본다 — 기한 줄 지연이 하나라 「· 외 n개」 없음
    assert got["summary"]["detail"] == "▲ 골조 완료: 기한(3월 22일)보다 2일 지연 전망 — 기초 공사 3일 지연(비로 타설 중지)"


# preflight 판정 P3: quiet 은 M1 에도 기한(3/22)을 두어 정말 조용하다 — 그래서 남은 기한 마일스톤은 2개가 아니라 3개
def test_quiet_schedule(client, session, admin):
    got = get(client, admin, kit.quiet(session))
    s = got["summary"]
    assert (s["headline"], s["detail"], s["tone"], s["focus_id"]) == ("남은 기한 마일스톤 3개 모두 기한 내 전망", None, "ok", None)
    assert [r["status"] for r in got["rows"]] == ["ok", "ok", "ok"]
    assert all(r["glyph"] == "●" and not r["violated"] for r in got["rows"])
    assert (got["counts"]["late"], got["counts"]["tight"]) == (0, 0)


# 판정 R2 → 마일스톤 위젯 Task 2: 「기준 계획과 견줍니다」 → 「Plan 과 비교합니다」(Review Focus 2 — 조건 없는 일정)
def test_no_conditions_counts_against_the_plan(client, session, admin):
    got = get(client, admin, kit.store(session, kit.base(), []))
    s = got["summary"]
    assert (s["basis"], s["total"], s["late"], s["tight"], s["tone"]) == ("plan", 3, 3, 0, "late")
    assert s["headline"] == "기한이 걸린 마일스톤이 없습니다 — 마일스톤 3개를 Plan 과 비교합니다"
    assert s["detail"] == "▲ 기초 완료: Plan(3월 5일)보다 3일 지연 전망 — 기초 공사 종료가 Plan 보다 3일 늦음 · 외 2개"
    assert s["focus_id"] == "M1"
    assert {r["kind_label"] for r in got["rows"]} == {"Plan"}


def test_no_milestones(client, session, admin):
    got = get(client, admin, kit.store(session, schedules.sample(), [], slip=False))
    assert (got["rows"], got["groups"], got["many"]) == ([], [], False)
    s = got["summary"]
    assert (s["basis"], s["total"], s["tone"], s["headline"], s["detail"], s["focus_id"]) == (
        "none", 0, "none", EMPTY, None, None)
    assert got["counts"] == {"all": 0, "late": 0, "tight": 0, "ok": 0, "done": 0}
    assert got["span"] == {"start": "2027-03-01", "finish": "2027-03-05"}


def test_many(client, session, admin):
    got = get(client, admin, kit.many(session))
    rows, groups = got["rows"], got["groups"]
    assert (len(rows), got["many"], len(groups), MANY) == (19, True, 5, 11)
    assert [g["name"] for g in groups] == ["토공", "기초", "지하", "골조", "외장"]
    assert sum(g["total"] for g in groups) == 19
    s = got["summary"]
    assert (s["basis"], s["total"], s["late"], s["tight"], s["remaining"]) == ("promise", 6, 2, 1, 6)
    assert s["focus_id"] == "K13"
    for g in groups:
        mine = [r for r in rows if r["group"] == g["code"]]
        assert (g["late"], g["tight"]) == (sum(r["status"] == "late" for r in mine), sum(r["status"] == "tight" for r in mine))
    # preflight 판정 P4: 밀림은 골조·외장만 — 위험한 묶음 한둘, 위험 없는 묶음 둘 이상
    risky = [g["name"] for g in groups if g["late"] + g["tight"] > 0]
    assert risky == ["골조", "외장"]
    assert len(groups) - len(risky) >= 2
    assert {r["id"]: r["status"] for r in rows if r["kind"] != "plan"} == {
        "K02": "ok", "K07": "ok", "K13": "late", "K14": "late", "K15": "tight", "K19": "ok"}


def test_weekend_actual_is_on_time_here_but_flagged(client, session, admin):
    """Review Focus 1: 기한 3/5(금), 실적 종료 3/6(토) — 근무일로는 0(기한 당일), 점검은 위반으로 본다."""
    conditions = [kit.cond("milestone_by", "2027-03-05", "M1")]
    plan = kit.base()
    sid = kit.store(session, plan, conditions, slip=False)
    acts = tuple(
        replace(a, actual_start=date(2027, 3, 1), actual_finish=date(2027, 3, 5), progress=1.0) if a.id == "A"
        else replace(a, actual_finish=date(2027, 3, 6)) if a.id == "M1" else a
        for a in plan.activities)
    kit.save_now(session, sid, replace(plan, data_date=date(2027, 3, 8), activities=acts), conditions)
    r = client.get(f"/api/schedules/{sid}/milestones", headers=admin)
    m1 = by_id(r.json())["M1"]
    assert (m1["status_text"], m1["delta"], m1["violated"], m1["forecast"]) == ("완료 · 기한 당일", 0, True, "2027-03-06")
    assert "늦습니다" not in r.text


CAL = WorkCalendar(CalendarSpec(days_per_week=5))
DD = date(2027, 3, 3)
NAMES = {"M1": "기초 완료", "M2": "골조 완료", "M3": "준공"}


def _ms(i: str, now: date, done: bool = False) -> Bar:
    return Bar(id=i, kind="finish_ms", wbs="1", weight=0.0, plan_start=now, plan_finish=now, start=now, finish=now,
               actual_start=now if done else None, actual_finish=now if done else None, progress=1.0 if done else 0.0)


def _promise(i: str, kind: str, promised: date, now: date, done: bool = False):
    return line(_ms(i, now, done), Promise(kind, promised, None if kind == "plan" else f"in.{kind}.{i}"), CAL, DD)


# 판정 R1: 여유 부족은 기한(날짜 조건)에만 — 손으로 만든 줄은 기한 종류로 둔다. Task 2: 기대 글을 새 꼴로(용어 표 31~36)
def test_summary_sentences():
    m3 = _promise("M3", "finish_by", date(2027, 4, 9), date(2027, 4, 16))  # +5
    m2 = _promise("M2", "milestone_by", date(2027, 3, 22), date(2027, 3, 24))  # +2
    m1 = _promise("M1", "milestone_by", date(2027, 3, 22), date(2027, 3, 10))  # −8 기한 내
    s = summary([m3, m2, m1], NAMES, {"M3": "마감 공사 5일 지연(비)", "M2": "골조"})
    assert s["detail"] == "▲ 준공: 기한(4월 9일)보다 5일 지연 전망 — 마감 공사 5일 지연(비) · 외 1개"
    assert (s["headline"], s["tone"], s["focus_id"], s["keeping"]) == ("남은 기한 마일스톤 3개 중 1개 기한 내 전망", "late", "M3", 1)
    assert summary([m3], NAMES, {"M3": ""})["detail"] == "▲ 준공: 기한(4월 9일)보다 5일 지연 전망"
    assert summary([m2, m1], NAMES, {})["headline"] == "남은 기한 마일스톤 2개 중 1개 기한 내 전망"

    tight = _promise("M3", "finish_by", date(2027, 4, 9), date(2027, 3, 31))  # −7
    s = summary([m1, tight, _promise("M2", "milestone_by", date(2027, 4, 30), date(2027, 3, 24))], NAMES, {})
    assert (s["headline"], s["detail"], s["tone"], s["focus_id"]) == (
        "남은 기한 마일스톤 3개 모두 기한 내 전망 · 여유 부족 1개", None, "tight", "M3")
    assert summary([m1, tight], NAMES, {})["headline"] == "남은 기한 마일스톤 2개 모두 기한 내 전망 · 여유 부족 1개"

    done = [_promise("M1", "milestone_by", date(2027, 3, 5), date(2027, 3, 3), True),
            _promise("M2", "milestone_by", date(2027, 3, 19), date(2027, 3, 24), True),
            _promise("M3", "finish_by", date(2027, 4, 9), date(2027, 4, 9), True)]
    s = summary(done, NAMES, {})
    assert (s["headline"], s["tone"], s["remaining"], s["done"], s["done_late"], s["focus_id"]) == (
        "기한 마일스톤 3개 모두 완료 · 1개는 기한 초과 완료", "done", 0, 3, 1, None)
    s = summary(done[1:], NAMES, {})
    assert s["headline"] == "기한 마일스톤 2개 모두 완료 · 1개는 기한 초과 완료"

    plan_only = [_promise("M1", "plan", date(2027, 3, 5), date(2027, 3, 5))]
    s = summary(plan_only, NAMES, {})
    assert (s["basis"], s["headline"], s["detail"], s["tone"]) == (
        "plan", "기한이 걸린 마일스톤이 없습니다 — 마일스톤 1개를 Plan 과 비교합니다", None, "ok")
    s = summary([], NAMES, {})
    assert (s["basis"], s["headline"], s["tone"], s["total"]) == ("none", EMPTY, "none", 0)
    assert EMPTY == "이 일정에는 마일스톤이 없습니다 — 기간이 0인 액티비티가 마일스톤입니다"


# 마일스톤 위젯 Task 2: test_josa 를 뺐다 — 한 문장이 「{이름}:」 꼴이라 josa() 를 지웠다(용어 표 35)
def test_detail_uses_a_colon_not_a_particle():
    m3 = _promise("M3", "finish_by", date(2027, 4, 9), date(2027, 4, 16))
    m2 = _promise("M2", "milestone_by", date(2027, 3, 22), date(2027, 3, 24))
    assert summary([m3], NAMES, {})["detail"].startswith("▲ 준공: 기한(")
    assert summary([m2], NAMES, {})["detail"].startswith("▲ 골조 완료: 기한(")


def test_login_missing_and_broken(client, session, admin, sid):
    assert client.get(f"/api/schedules/{sid}/milestones").status_code == 401
    r = client.get("/api/schedules/999/milestones", headers=admin)
    assert (r.status_code, r.json()["code"]) == (404, "not_found")
    kit.save_now(session, sid, replace(schedules.sample(), relations=(Relation("A", "B"), Relation("B", "A"))), [])
    r = client.get(f"/api/schedules/{sid}/milestones", headers=admin)
    assert (r.status_code, r.json()["code"]) == (422, "schedule_invalid")


def test_reading_is_logged_as_milestones():
    assert feature_name("GET", "/api/schedules/{schedule_id}/milestones") == "마일스톤 보기"


def test_rows_without_a_group_go_last(client, session, admin):
    """WBS 에 없는 코드의 마일스톤은 끝의 「묶음 없음」(code "")으로 모인다."""
    plan = kit.base()
    acts = tuple(replace(a, wbs="9") if a.id == "M1" else a for a in plan.activities)
    got = get(client, admin, kit.store(session, replace(plan, activities=acts), []))
    assert [(g["code"], g["name"], g["total"]) for g in got["groups"]] == [("2", "골조", 1), ("3", "마감", 1), ("", "묶음 없음", 1)]
    assert by_id(got)["M1"]["group"] == ""


def _with_groundbreaking() -> Schedule:
    """kit.base() 앞에 착공 마일스톤 S0(start_ms, 기초 묶음) → A."""
    plan = kit.base()
    return replace(plan, activities=(Activity("S0", "착공", "start_ms", "1", 0), *plan.activities),
                   relations=(Relation("S0", "A"), *plan.relations))


# 최종 검토 B-I2 판정: 시작 지정일(start_on)은 SNET 이라 예측이 기한보다 이를 수 없다 — 「여유 부족」을 쓰지 않는다
def test_start_on_alone_is_not_tight(client, session, admin):
    sid = kit.store(session, _with_groundbreaking(), [kit.cond("start_on", "2027-03-01", "S0")], slip=False)
    got = get(client, admin, sid)
    s0 = by_id(got)["S0"]
    assert (s0["kind"], s0["delta"], s0["status"], s0["status_text"], s0["violated"]) == (
        "start_on", 0, "ok", "기한 내", False)
    s = got["summary"]
    assert (s["basis"], s["total"], s["tight"], s["late"], s["tone"], s["focus_id"]) == ("promise", 1, 0, 0, "ok", None)
    assert s["headline"] == "남은 기한 마일스톤 1개 모두 기한 내 전망"
    assert by_id(got)["S0"]["kind_label"] == "시작 지정일"


# 최종 검토 B-I2 판정: 시작 지정일이 쉬는 날이면 점검처럼 다음 근무일과 견준다 — 기한 글은 조건의 날짜 그대로
def test_start_on_a_saturday_counts_from_the_next_workday(client, session, admin):
    sid = kit.store(session, _with_groundbreaking(), [kit.cond("start_on", "2027-03-06", "S0")], slip=False)
    s0 = by_id(get(client, admin, sid))["S0"]
    assert (s0["promise"], s0["forecast"], s0["delta"], s0["status"], s0["violated"]) == (
        "2027-03-06", "2027-03-08", 0, "ok", False)
    assert s0["why"]["plan_note"] is None  # 재검토 N1: 지연 분석도 표·점검과 같은 날(다음 근무일)로 견준다


# 최종 검토 B-Minor: 준공 기한(finish_by) 위반은 후행 없는 종료 마일스톤(M3)에만 켜진다
def test_finish_by_violation_marks_only_the_terminal_milestone(client, session, admin):
    got = get(client, admin, kit.store(session, kit.base(), [kit.cond("finish_by", "2027-03-26")]))
    rows = by_id(got)
    assert (rows["M3"]["kind"], rows["M3"]["status"], rows["M3"]["violated"]) == ("finish_by", "late", True)
    assert (rows["M1"]["violated"], rows["M2"]["violated"]) == (False, False)


# 새 칸(설계 4절): 기한 줄만 deadline* 을 갖고, Plan 대비는 모든 줄에 — 옛 칸 promise·delta 는 그대로(Review Focus 2)
def test_rows_without_a_deadline(client, session, admin):
    r = by_id(get(client, admin, kit.late(session)))
    assert [r["M1"][k] for k in ("deadline", "deadline_delta", "deadline_delta_text")] == [None, None, None]
    assert (r["M1"]["plan_delta"], r["M1"]["plan_delta_text"]) == (3, "+3일 지연")
    assert (r["M2"]["deadline"], r["M2"]["deadline_delta"], r["M2"]["deadline_delta_text"]) == ("2027-03-22", 2, "+2일 초과")
    assert (r["M3"]["deadline_delta_text"], r["M3"]["plan_delta_text"]) == ("여유 7일", "+3일 지연")
    assert (r["M1"]["promise"], r["M1"]["delta"]) == ("2027-03-05", 3)  # 옛 칸: 기한 없는 줄은 Plan 과 견준 값 그대로


def test_plan_delta_matches_the_progress_window(client, session, admin):
    sid = kit.late(session)
    prog = {m["id"]: m["delta"] for m in progress(client, admin, sid)["milestones"]}
    got = {r["id"]: r["plan_delta"] for r in get(client, admin, sid)["rows"]}
    assert got == {i: prog[i] for i in got} == {"M1": 3, "M2": 3, "M3": 3}


def test_deadline_label_is_the_schedule_views_word(client, session, admin):
    sid = kit.late(session)
    view = client.get(f"/api/schedules/{sid}", headers=admin).json()
    assert get(client, admin, sid)["deadline_label"] == view["display"]["deadline_label"] == "완료 기한"
    # 판정 R-7: 분야 묶음이 없으면 「완료 기한」
    other = create_schedule(session, name="모르는 분야", domain="shipbuilding", level="L3", schedule=schedules.sample(),
                            conditions=[], by_kind="agent", by_name="에이전트", note="처음 만듦")
    assert get(client, admin, other)["deadline_label"] == "완료 기한"


def test_start_on_keeps_the_condition_date_as_deadline(client, session, admin):
    sid = kit.store(session, _with_groundbreaking(), [kit.cond("start_on", "2027-03-06", "S0")], slip=False)
    s0 = by_id(get(client, admin, sid))["S0"]
    assert (s0["deadline"], s0["deadline_delta"], s0["delta"], s0["deadline_delta_text"]) == ("2027-03-06", 0, 0, "당일")
