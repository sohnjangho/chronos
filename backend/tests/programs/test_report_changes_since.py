"""⑪ 지난 보고 이후 달라진 것(changes_since): 비교판과 같은 함수(scenarios.compare.compare)로 지난 보고서의 버전
(첫 보고는 Plan)과 지금 일정을 견준다. 지난 보고서(R-29) = 같은 일정 · 같은 주기에서 이 보고서보다 기간 시작이 앞선 것
가운데 기간 시작이 가장 늦은 것(같으면 created_at, id 가 나중) — 양식 · 상태 · 만든 사람은 보지 않는다. 날짜 없는 옛 줄은
R-27 차례로 끌어낸 범위로, 끌어낼 수 없으면 만든 시각으로 견준다. 모든 상태 글이 견준 보고서를 이름으로 말한다."""

import re
from dataclasses import replace
from datetime import date, datetime
from pathlib import Path

import pytest
from sqlalchemy import event

from app.errors import ApiError
from app.programs.reports import generator, learn_outline, period
from app.programs.reports.bindings import READ_FAILED, changes_since
from app.programs.reports.schemas import StyleMemory
from app.programs.scenarios import compare
from app.store.tables import ReportRow
from tests import milestone_kit, report_kit

SEC = {"id": "s1", "heading": "지난 보고 이후", "block_kind": "table", "data_binding": "changes_since"}
LATE_CONDS = [milestone_kit.cond("finish_by", "2027-04-09"), milestone_kit.cond("milestone_by", "2027-03-22", "M2")]
ROWS_TS = Path(__file__).resolve().parents[3] / "frontend/src/shared/compare/rows.ts"


@pytest.fixture(autouse=True)
def fake_llm(monkeypatch):
    monkeypatch.setenv("CHRONOS_FAKE_LLM", "1")


def _expected_rows(cmp: dict) -> list[list[str]]:
    """비교판 줄 → 표 줄: 같음이 아닌 줄, 종료 차이의 크기 순(같으면 받은 차례). 날짜는 양식 꼴, 차이는 비교판 글."""
    word = {"pushed": "밀림", "pulled": "당겨짐", "duration": "기간만 바뀜", "added": "새로 생김", "removed": "빠짐"}
    day = lambda c: c["finish"].replace("-", ".") if c else "—"
    delta = lambda n: "—" if n is None else "0" if n == 0 else f"+{n}일" if n > 0 else f"−{-n}일"
    changed = sorted((r for r in cmp["rows"] if r["change"] != "same"), key=lambda r: abs(r["finish_delta"] or 0), reverse=True)
    return [[r["name"], day(r["base"]), day(r["other"]), delta(r["finish_delta"]), word[r["change"]]] for r in changed]


async def test_first_report_compares_with_the_plan(session):
    assert learn_outline.infer_binding("4. 전월 대비 변경 사항") == ("table", "changes_since")
    sid = milestone_kit.late(session)
    cmp = compare.compare(session, sid, "plan", "current")
    blk = await report_kit.one(session, sid, "changes_since")
    t = blk.tables[0]
    # 지시서의 「({finish_delta:+d}일)」 — 양수는 비교판 글(deltaText)과 같다(+3일)
    # R-30: 수에 마일스톤이 들어가므로 「작업·마일스톤」(다른 블록의 「작업」은 마일스톤을 뺀다)
    assert blk.lead == (f"첫 보고 — Plan 과 견줍니다 · 작업·마일스톤 {cmp['changed_count']}개가 달라졌습니다 — "
                        f"완료일 2027.03.26 → 2027.03.31({cmp['finish_delta']:+d}일)")
    assert len(t.rows) + t.more == cmp["changed_count"] and t.columns[1] == "Plan 종료"
    assert t.columns == ["작업·마일스톤", "Plan 종료", "지금 종료", "차이(근무일)", "구분"]
    # 표 칸은 글이라 지시서의 abs(r[3]) 대신 비교판 줄에서 기대 줄 전체를 만들어 견준다(크기 순 · 같은 크기는 받은 차례)
    assert t.rows == _expected_rows(cmp)
    assert t.note == f"크리티컬 {cmp['base']['critical_count']} → {cmp['other']['critical_count']}개 · 조건 위반 {cmp['base']['violations']} → {cmp['other']['violations']}개"
    report_kit.golden("changes_since", blk)


# Task 28(R-37): 「변경사항 · 변동사항 · 변경내역」을 뺐다(설계 변경 · 계약 변경 · 인력 변동까지 가져갔다) — 견줌을 말하는 꼴만 남는다.
# 「공정 변동 사항」 · 「변경 내역」은 초안에서 직접 입력이고 LLM 이 정한다
@pytest.mark.parametrize("heading", ["5. 전월 대비 변경 사항", "전회 대비 현황", "지난 보고 이후", "무엇이 달라진 점"])
def test_learning_words(heading):
    assert learn_outline.infer_binding(heading) == ("table", "changes_since")


@pytest.mark.parametrize("heading", ["공정 변동 사항", "변경 내역", "설계 변경 사항"])
def test_change_words_without_a_comparison_stay_manual_in_the_draft(heading):
    assert learn_outline.infer_binding(heading) == ("manual", "manual_input")


def _template(client, admin, sid: int) -> int:
    r = client.post("/api/reports/templates", headers=admin,
                    json={"schedule_id": sid, "cadence": "monthly", "name": "달라진 것 양식", "sections": [SEC]})
    assert r.status_code == 200, r.text
    return r.json()["id"]


def _make(client, headers, sid: int, tid: int, label: str = "2027년 3월") -> dict:
    """label = 기간 이름표 — 기본 꼴이면 기간도 그 달(R-27). 기준일은 늘 2027-03-03."""
    r = client.post(f"/api/schedules/{sid}/reports", headers=headers,
                    json={"cadence": "monthly", "template_id": tid, "period_label": label})
    assert r.status_code == 200, r.text
    return r.json()


def _again(client, headers, sid: int, rid: int) -> dict:
    r = client.post(f"/api/schedules/{sid}/reports/{rid}/regenerate", headers=headers, json={})
    assert r.status_code == 200, r.text
    return r.json()


def _blk(report: dict) -> dict:
    (b,) = report["blocks"]
    return b


def lead_of(report: dict) -> str:
    return _blk(report)["lead"]


def text_of(report: dict) -> str:
    return _blk(report)["text"]


def _v3(session, sid: int) -> None:
    """버전 3: 마감 공사 C 를 5일 → 7일(C · 준공 M3 가 2근무일 밀린다)."""
    now = milestone_kit.slipped(milestone_kit.base())
    acts = tuple(replace(a, od=7) if a.id == "C" else a for a in now.activities)
    milestone_kit.save_now(session, sid, replace(now, activities=acts), LATE_CONDS)


def test_second_report_compares_with_the_first_and_same_version_is_one_line(client, session, admin):
    # R-29 로 지난 보고는 기간 차례 — 지시서의 「A · B 를 같은 달로」는 이제 서로 지난 보고가 아니라 달을 나눴다:
    # ① 2월 보고 A(v2) ② 3월 보고 B → 같은 버전 ③ milestone_kit.save_now 로 v3 ④ 4월 보고 C
    sid = milestone_kit.late(session)
    tid = _template(client, admin, sid)
    a = _make(client, admin, sid, tid, "2027년 2월")
    assert a["schedule_version"] == 2 and lead_of(a).startswith("첫 보고 — Plan 과 견줍니다 · ")
    b = _make(client, admin, sid, tid)
    assert text_of(b) == "지난 보고(2027년 2월 · v2) 이후 일정이 바뀌지 않았습니다"  # 무엇과 견줬는지 이름으로(R-29)
    assert (lead_of(b), _blk(b)["tables"]) == ("", [])
    assert _blk(_again(client, admin, sid, b["id"])) == _blk(b)  # 다시 만들어도 같은 블록(지난 보고서 = A 그대로)
    _v3(session, sid)
    c = _make(client, admin, sid, tid, "2027년 4월")
    cmp = compare.compare(session, sid, "v:2", "current")
    assert lead_of(c) == (f"지난 보고(2027년 3월 · v2) 이후 작업·마일스톤 {cmp['changed_count']}개가 달라졌습니다 — "
                          "완료일 2027.03.31 → 2027.04.02(+2일)")
    assert _blk(c)["tables"][0]["columns"][1] == "지난 보고 때 종료" and _blk(c)["tables"][0]["rows"] == _expected_rows(cmp)
    assert _blk(_again(client, admin, sid, c["id"])) == _blk(c)  # 다른 것이 바뀌지 않았으면 다시 만들어도 같다(자기와 비교하지 않는다)
    again = _again(client, admin, sid, a["id"])
    assert lead_of(again).startswith("첫 보고 — ")            # 2월 앞에는 보고가 없다 — 나중에 만든 3월 · 4월은 지난 보고가 아니다


def test_month_made_late_takes_its_own_previous(client, session, admin):
    """2월 보고를 먼저 만들고 1월 보고를 늦게 만들면: 1월의 지난 보고는 12월(없음 → Plan), 2월은 다시 만들면 1월."""
    sid = milestone_kit.late(session)
    tid = _template(client, admin, sid)
    feb = _make(client, admin, sid, tid, "2027년 2월")
    jan = _make(client, admin, sid, tid, "2027년 1월")
    assert lead_of(feb).startswith("첫 보고 — ") and lead_of(jan).startswith("첫 보고 — ")
    assert text_of(_again(client, admin, sid, feb["id"])) == "지난 보고(2027년 1월 · v2) 이후 일정이 바뀌지 않았습니다"
    assert lead_of(_again(client, admin, sid, jan["id"])).startswith("첫 보고 — ")


def test_two_reports_of_the_same_month_are_not_each_others_previous(client, session, admin):
    """같은 달을 새로 다시 만든 것(시험 초안 · 진짜 보고)은 지난 보고가 아니다 — 둘 다 그 앞 달과(없으면 Plan) 견준다."""
    sid = milestone_kit.late(session)
    tid = _template(client, admin, sid)
    _make(client, admin, sid, tid, "2027년 2월")
    draft, real = _make(client, admin, sid, tid), _make(client, admin, sid, tid)
    for r in (draft, real, _again(client, admin, sid, draft["id"]), _again(client, admin, sid, real["id"])):
        assert text_of(r) == "지난 보고(2027년 2월 · v2) 이후 일정이 바뀌지 않았습니다"


def test_deleted_previous_then_regenerate_names_the_one_before(client, session, admin):
    sid = milestone_kit.late(session)
    tid = _template(client, admin, sid)
    _make(client, admin, sid, tid, "2027년 1월")
    feb = _make(client, admin, sid, tid, "2027년 2월")
    mar = _make(client, admin, sid, tid)
    assert text_of(mar) == "지난 보고(2027년 2월 · v2) 이후 일정이 바뀌지 않았습니다"
    assert client.delete(f"/api/schedules/{sid}/reports/{feb['id']}", headers=admin).status_code == 204
    assert text_of(_again(client, admin, sid, mar["id"])) == "지난 보고(2027년 1월 · v2) 이후 일정이 바뀌지 않았습니다"


def test_report_does_not_depend_on_who_presses_the_button(client, session, admin, user):
    """R-20: 지난 보고서는 만든 사람을 보지 않고, 누가 다시 만들어도 같은 블록이다."""
    sid = milestone_kit.late(session)
    tid = _template(client, admin, sid)
    _make(client, user, sid, tid, "2027년 2월")  # 일반 사용자가 만든 A
    _v3(session, sid)
    b = _make(client, admin, sid, tid)         # 관리자가 만든 B — 지난 보고는 A(v2)
    assert lead_of(b).startswith("지난 보고(2027년 2월 · v2) 이후 작업·마일스톤 ")
    assert _blk(_again(client, user, sid, b["id"])) == _blk(b)


def _row(session, sid: int, created_at: datetime, *, cadence: str = "monthly", version: int = 1, **over) -> int:
    row = ReportRow(**{"schedule_id": sid, "template_id": None, "template_name": "기본", "cadence": cadence,
                       "period_label": "2027년 3월", "title": "보고서", "data_date": "2027.03.03", "schedule_version": version,
                       "created_by": "가상 작성자", "style_json": {}, "blocks_json": [], "created_at": created_at, **over})
    session.add(row)
    session.commit()
    return row.id


def test_other_cadence_and_other_schedule_are_not_previous(session):
    # 분기 보고서 하나 · 다른 일정의 월간 하나만 있을 때
    sid, other = milestone_kit.late(session), milestone_kit.quiet(session)
    _row(session, sid, datetime(2027, 3, 1), cadence="quarterly")
    _row(session, other, datetime(2027, 3, 2))
    assert period.previous_report(session, sid, "monthly") is None
    assert period.previous_report(session, sid, "quarterly").cadence == "quarterly"


# R-29 가 「만든 차례」(옛 시험 test_previous_is_the_latest_made_before_this_one 이 못 박던 것)를 「기간 시작 차례」로 좁혔다
def test_previous_is_the_latest_period_start_before_this_one(session):
    """기간 시작이 이 보고서보다 앞선 것 가운데 가장 늦은 것(같으면 created_at, id 가 나중). 만든 차례 · 상태 · 양식 ·
    만든 사람은 보지 않고, 기간 시작이 같은 것(다시 쓴 것)은 지난 보고가 아니다."""
    sid = milestone_kit.late(session)
    jan = _row(session, sid, datetime(2027, 3, 20), period_start="2027-01-01", period_end="2027-01-31", status="final",
               template_name="다른 양식", created_by="다른 사람")
    feb = _row(session, sid, datetime(2027, 3, 10), period_start="2027-02-01", period_end="2027-02-28")  # 1월보다 먼저 만듦
    feb2 = _row(session, sid, datetime(2027, 3, 10), period_start="2027-02-01", period_end="2027-02-28")  # 같은 시각 · id 가 뒤
    mar = _row(session, sid, datetime(2027, 3, 1), period_start="2027-03-01", period_end="2027-03-31")
    prev = lambda start, rid=None: getattr(period.previous_report(session, sid, "monthly", start=start, report_id=rid), "id", None)
    assert prev(date(2027, 3, 1)) == feb2                    # 2월 둘 가운데 (created_at, id) 가 나중인 것
    assert prev(date(2027, 3, 1), mar) == feb2               # 다시 만들기도 같은 답(자기는 뺀다)
    assert prev(date(2027, 2, 1), feb) == jan                # 같은 2월의 feb2 는 지난 보고가 아니다 · 늦게 만든 1월이 지난 보고
    assert prev(date(2027, 1, 1), jan) is None               # 1월 앞에는 없다 → 첫 보고
    assert prev(date(2027, 4, 1)) == mar


def test_old_rows_without_dates_use_the_derived_range(session):
    """날짜 없는 옛 줄: 이름표(기본 꼴) → 저장된 기준일(그 줄의 날짜 꼴) → 끌어낼 수 없으면 만든 시각(R-27 차례)."""
    sid = milestone_kit.late(session)
    by_label = _row(session, sid, datetime(2027, 1, 5), period_label="2027년 1월")
    by_day = _row(session, sid, datetime(2027, 1, 6), period_label="2월 보고", data_date="2027.02.20")
    unknown = _row(session, sid, datetime(2027, 1, 7), period_label="옛 보고", data_date="02.25", style_json={"date_format": "MM.DD"})
    prev = lambda start, rid=None: getattr(period.previous_report(session, sid, "monthly", start=start, report_id=rid), "id", None)
    assert prev(date(2027, 3, 1)) == by_day                  # 기간을 아는 줄이 먼저 — 2월(기준일) > 1월(이름표)
    assert prev(date(2027, 2, 1)) == by_label                # 2월 보고서의 지난 보고 = 이름표로 1월인 줄
    assert prev(date(2027, 1, 1)) == unknown                 # 기간을 모르는 줄은 만든 시각이 앞서면(새 보고서는 늘) 후보
    assert prev(date(2027, 1, 1), unknown) is None           # 그 줄 자신을 다시 만들면 — 앞선 줄들은 기간이 1월 · 2월이라 아님
    assert prev(None, unknown) == by_day                     # 이 보고서의 기간도 모르면 만든 시각으로 — 그 가운데 기간이 가장 늦은 것


def test_ctx_reads_the_previous_report_once(session, monkeypatch):
    calls, real = [], period.previous_report
    monkeypatch.setattr(period, "previous_report", lambda *a, **k: calls.append((a[1:], k)) or real(*a, **k))
    sid = milestone_kit.late(session)
    c = report_kit.ctx(session, sid, report_id=7, period=period.Period(date(2027, 3, 1), date(2027, 3, 31), date(2027, 3, 3)))
    assert c.previous() is None and c.previous() is None
    assert calls == [((sid, "monthly"), {"start": date(2027, 3, 1), "report_id": 7})]


async def test_uncomputable_previous_version(session, monkeypatch):
    # 지난 보고서가 v1 을 가리키고 compare 가 ApiError(422) 를 던지게 한다
    sid = milestone_kit.late(session)
    _row(session, sid, datetime(2027, 3, 1), version=1)

    def broken(session, schedule_id, base_ref, other_ref):
        raise ApiError(422, "schedule_invalid", "선후 관계가 고리를 이룹니다.")
    monkeypatch.setattr(compare, "compare", broken)
    blk = await report_kit.one(session, sid, "changes_since")
    assert blk.text == "지난 보고 때의 일정(v1)을 계산할 수 없어 견주지 못했습니다" and blk.tables == []


async def test_first_report_without_a_computable_plan(session, monkeypatch):
    seen = []

    def broken(session, schedule_id, base_ref, other_ref):
        seen.append(base_ref)
        raise ApiError(422, "schedule_invalid", "선후 관계가 고리를 이룹니다.")
    monkeypatch.setattr(compare, "compare", broken)
    blk = await report_kit.one(session, milestone_kit.late(session), "changes_since")
    assert (blk.text, blk.lead, blk.tables, seen) == ("첫 보고 — 견줄 Plan 이 없습니다", "", [], ["plan"])


async def test_other_errors_are_the_usual_failure_line(session, monkeypatch):
    def gone(*a):
        raise ApiError(404, "not_found", "일정을 찾을 수 없습니다.")
    monkeypatch.setattr(compare, "compare", gone)
    blk = await report_kit.one(session, milestone_kit.late(session), "changes_since")
    assert blk.text == READ_FAILED.format("일정을 찾을 수 없습니다.")


def _side(finish: str, critical: int, violations: int) -> dict:
    return {"finish": finish, "critical_count": critical, "violations": violations, "version": 1}


def _fake_row(name: str, change: str, delta: int | None, base: str | None = "2027-03-10", other: str | None = "2027-03-12") -> dict:
    return {"name": name, "change": change, "finish_delta": delta, "start_delta": None,
            "base": {"finish": base} if base else None, "other": {"finish": other} if other else None}


def test_rows_order_words_and_missing_sides(session, monkeypatch):
    rows = [_fake_row("같은 작업", "same", 0), _fake_row("당긴 작업", "pulled", -2), _fake_row("새 작업", "added", None, base=None),
            _fake_row("뺀 작업", "removed", None, other=None), _fake_row("밀린 작업", "pushed", 5),
            _fake_row("기간 작업", "duration", 0), _fake_row("또 당긴 작업", "pulled", 2)]
    fake = {"rows": rows, "changed_count": 6, "finish_delta": -3, "base": _side("2027-04-02", 4, 1), "other": _side("2027-03-29", 5, 0)}
    monkeypatch.setattr(compare, "compare", lambda *a: fake)
    blk = changes_since.build(report_kit.sec("changes_since"), report_kit.ctx(session, milestone_kit.late(session)))
    assert blk.tables[0].rows == [
        ["밀린 작업", "2027.03.10", "2027.03.12", "+5일", "밀림"],
        ["당긴 작업", "2027.03.10", "2027.03.12", "−2일", "당겨짐"],
        ["또 당긴 작업", "2027.03.10", "2027.03.12", "+2일", "당겨짐"],   # 크기가 같으면 받은 차례
        ["새 작업", "—", "2027.03.12", "—", "새로 생김"],
        ["뺀 작업", "2027.03.10", "—", "—", "빠짐"],
        ["기간 작업", "2027.03.10", "2027.03.12", "0", "기간만 바뀜"],
    ]
    assert blk.lead == "첫 보고 — Plan 과 견줍니다 · 작업·마일스톤 6개가 달라졌습니다 — 완료일 2027.04.02 → 2027.03.29(−3일)"
    assert blk.tables[0].note == "크리티컬 4 → 5개 · 조건 위반 1 → 0개"


def test_rows_over_fifteen_are_cut_and_counted_but_the_lead_is_not(session, monkeypatch):
    rows = [_fake_row(f"작업 {i}", "pushed", 20 - i) for i in range(18)]
    fake = {"rows": rows, "changed_count": 18, "finish_delta": 1, "base": _side("2027-04-02", 4, 1), "other": _side("2027-04-05", 4, 1)}
    monkeypatch.setattr(compare, "compare", lambda *a: fake)
    blk = changes_since.build(report_kit.sec("changes_since"), report_kit.ctx(session, milestone_kit.late(session)))
    t = blk.tables[0]
    assert (len(t.rows), t.more, t.rows[0][0], t.rows[-1][0]) == (15, 3, "작업 0", "작업 14")
    assert " 작업·마일스톤 18개가 달라졌습니다 — " in blk.lead


def test_block_agrees_with_the_compare_screen(client, session, admin):
    """비교판 창(GET /compare?base=v:2&other=current)과 같은 수 · 같은 줄 — 같은 함수를 부른다."""
    sid = milestone_kit.late(session)
    _row(session, sid, datetime(2027, 3, 1), version=2)
    _v3(session, sid)
    api = client.get(f"/api/schedules/{sid}/compare", headers=admin, params={"base": "v:2", "other": "current"}).json()
    blk = changes_since.build(report_kit.sec("changes_since"), report_kit.ctx(session, sid))
    assert api["changed_count"] == 2 and f"이후 작업·마일스톤 {api['changed_count']}개가 달라졌습니다" in blk.lead
    assert blk.tables[0].rows == _expected_rows(api)
    assert blk.tables[0].note == (f"크리티컬 {api['base']['critical_count']} → {api['other']['critical_count']}개 · "
                                  f"조건 위반 {api['base']['violations']} → {api['other']['violations']}개")


def test_change_words_are_the_compare_screens():
    """구분 글은 비교판 화면의 CHANGE_LABEL(frontend shared/compare/rows.ts) 그대로 — 그 파일을 읽어 견준다."""
    body = re.search(r"CHANGE_LABEL[^{]*\{(.*?)\};", ROWS_TS.read_text(encoding="utf-8"), re.DOTALL)[1]
    screen = dict(re.findall(r"(\w+): '([^']*)'", body))
    assert changes_since.CHANGE == {k: v for k, v in screen.items() if k != "same"}


@pytest.mark.parametrize("n, text", [(-3, "−3일"), (2, "+2일"), (0, "0"), (None, "—")])  # rows.test.ts 의 deltaText 경우 그대로
def test_delta_text_is_the_compare_screens(n, text):
    assert changes_since.delta_text(n) == text


def test_reading_an_old_version_writes_nothing(session):
    sid = milestone_kit.late(session)
    _row(session, sid, datetime(2027, 3, 1), version=1)
    c = report_kit.ctx(session, sid)
    c.progress()  # 생성기가 먼저 읽는 것 — 이 블록이 더 읽는 것만 본다
    writes = []

    def spy(conn, cursor, statement, *a):
        if statement.lstrip().split()[0].upper() in {"INSERT", "UPDATE", "DELETE", "REPLACE"}:
            writes.append(statement)
    engine = session.get_bind()
    event.listen(engine, "before_cursor_execute", spy)
    try:
        blk = changes_since.build(report_kit.sec("changes_since"), c)
    finally:
        event.remove(engine, "before_cursor_execute", spy)
    assert blk.lead.startswith("지난 보고(2027년 3월 · v1) 이후 작업·마일스톤 ") and writes == []
    assert not (session.new or session.dirty or session.deleted)


async def test_template_without_the_binding_reads_nothing_new(session, monkeypatch):
    calls = []
    monkeypatch.setattr(compare, "compare", lambda *a, **k: calls.append("compare"))
    monkeypatch.setattr(period, "previous_report", lambda *a, **k: calls.append("previous"))
    await report_kit.one(session, milestone_kit.late(session), "plan_variance", kind="kpi")
    assert calls == []


async def test_two_sections_compare_once(session, monkeypatch):
    """R-30: 한 양식에 ⑪ 절이 둘이어도 compare 는 한 번(맥락이 기억) — 두 블록은 같은 값."""
    calls, real = [], compare.compare
    monkeypatch.setattr(compare, "compare", lambda *a: calls.append(a[2:]) or real(*a))
    sid = milestone_kit.late(session)
    secs = [report_kit.sec("changes_since", id="s1"), report_kit.sec("changes_since", id="s2", heading="변동 사항")]
    _, _, _, blocks = await generator.generate_report_blocks(session, sid, "monthly", "2027년 3월", secs, StyleMemory())
    assert calls == [("plan", "current")]
    assert blocks[0].lead == blocks[1].lead and blocks[0].tables == blocks[1].tables and blocks[0].lead


def test_new_version_without_changed_rows(session):
    """M-2: 버전은 다르지만 바뀐 줄이 없음(같은 내용으로 저장) — 0개 · 차이는 비교판의 0 꼴 「(0)」 · 줄 없는 표에 note 만."""
    sid = milestone_kit.late(session)
    _row(session, sid, datetime(2027, 3, 1), version=2)
    milestone_kit.save_now(session, sid, milestone_kit.slipped(milestone_kit.base()), LATE_CONDS)  # v3 = v2 와 같은 내용
    cmp = compare.compare(session, sid, "v:2", "current")
    blk = changes_since.build(report_kit.sec("changes_since"), report_kit.ctx(session, sid))
    assert cmp["changed_count"] == 0 and cmp["other"]["version"] == 3
    assert blk.lead == "지난 보고(2027년 3월 · v2) 이후 작업·마일스톤 0개가 달라졌습니다 — 완료일 2027.03.31 → 2027.03.31(0)"
    assert (blk.tables[0].rows, blk.tables[0].more) == ([], 0) and blk.tables[0].note.startswith("크리티컬 ")
