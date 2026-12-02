"""보고 기간(설계 3.2): 기본값은 기준일이 든 달력 달 · 분기, 빈 쪽만 기본값, 끝 < 시작이면 만들지 않는다.
기간은 reports 표의 period_start · period_end(ISO 글, 없을 수 있음)에 남고 생성기의 맥락(Ctx.period)까지 간다.
옛 DB 에는 add_missing_columns 가 두 칸을 더하고, 두 칸이 빈 옛 보고서는 전처럼 열린다."""

import sqlite3
from contextlib import closing
from datetime import date, datetime

import pytest
from sqlalchemy import Column, MetaData, Table, create_engine, insert, inspect, select
from sqlalchemy.orm import Session

from app.errors import ApiError
from app.programs.reports import bindings, period
from app.programs.reports.period import Period
from app.store.tables import Base, ReportRow
from app.store.upgrade import add_missing_columns
from tests import milestone_kit, report_kit

NEW = {"period_start", "period_end"}


@pytest.fixture(autouse=True)
def fake_llm(monkeypatch):
    monkeypatch.setenv("CHRONOS_FAKE_LLM", "1")


@pytest.mark.parametrize("day, cadence, want", [
    (date(2027, 3, 25), "monthly", (date(2027, 3, 1), date(2027, 3, 31))),
    (date(2028, 2, 10), "monthly", (date(2028, 2, 1), date(2028, 2, 29))),
    (date(2027, 5, 10), "quarterly", (date(2027, 4, 1), date(2027, 6, 30))),
    (date(2027, 12, 31), "quarterly", (date(2027, 10, 1), date(2027, 12, 31))),
])
def test_default_range(day, cadence, want):
    assert period.default_range(day, cadence) == want


def test_resolve_and_text():
    p = period.resolve(date(2027, 3, 3), "monthly", None, None)
    assert (p.start, p.end, p.cut) == (date(2027, 3, 1), date(2027, 3, 31), date(2027, 3, 3))
    assert period.text(p, "YYYY.MM.DD") == "2027.03.01~2027.03.31(기준일 2027.03.03 까지)"
    assert period.resolve(date(2027, 3, 3), "monthly", date(2027, 2, 4), None).start == date(2027, 2, 4)
    with pytest.raises(ApiError) as e:
        period.resolve(date(2027, 3, 3), "monthly", date(2027, 3, 20), date(2027, 3, 10))
    assert (e.value.status_code, e.value.code) == (422, "invalid_period")
    assert e.value.message == "보고 기간의 끝이 시작보다 앞입니다."


def test_text_without_the_cut_and_in_other_formats():
    after = period.resolve(date(2027, 4, 2), "monthly", date(2027, 3, 1), date(2027, 3, 31))
    assert after.cut == date(2027, 3, 31) and period.text(after, "YYYY.MM.DD") == "2027.03.01~2027.03.31"  # 기준일이 끝 뒤 → 괄호 없음
    same = period.resolve(date(2027, 3, 31), "monthly", None, None)
    assert period.text(same, "YYYY.MM.DD") == "2027.03.01~2027.03.31"  # 기준일 = 끝 → 실적이 기간 끝까지 있다(괄호 없음)
    p = period.resolve(date(2027, 3, 3), "monthly", None, None)
    assert period.text(p, "MM.DD") == "03.01~03.31(기준일 03.03 까지)"
    assert period.text(p, "YYYY-MM-DD") == "2027-03-01~2027-03-31(기준일 2027-03-03 까지)"
    one_day = period.resolve(date(2027, 3, 3), "monthly", date(2027, 3, 10), date(2027, 3, 10))  # 시작 = 끝 은 받는다
    assert (one_day.start, one_day.end, one_day.cut) == (date(2027, 3, 10), date(2027, 3, 10), date(2027, 3, 3))
    with pytest.raises(ApiError):  # 시작만 준 것이 기본 끝보다 뒤 → 끝이 시작보다 앞
        period.resolve(date(2027, 3, 3), "monthly", date(2027, 4, 5), None)


def _spy_ctx(monkeypatch) -> list:
    """생성기가 만든 맥락(Ctx)의 기간을 모은다 — build_all 은 생성기가 모듈째 부른다."""
    seen, real = [], bindings.build_all

    def spy(sections, ctx):
        seen.append(ctx.period)
        return real(sections, ctx)
    monkeypatch.setattr(bindings, "build_all", spy)
    return seen


def test_generate_stores_the_period_and_refuses_a_backward_one(client, session, admin, monkeypatch):
    sid = milestone_kit.late(session)
    seen = _spy_ctx(monkeypatch)
    r = client.post(f"/api/schedules/{sid}/reports", headers=admin, json={"cadence": "monthly"}).json()
    assert (r["period_start"], r["period_end"], r["period_label"]) == ("2027-03-01", "2027-03-31", "2027년 3월")
    assert seen == [Period(date(2027, 3, 1), date(2027, 3, 31), milestone_kit.DATA_DATE)]  # 생성기의 맥락까지 간다
    bad = client.post(f"/api/schedules/{sid}/reports", headers=admin,
                      json={"cadence": "monthly", "period_start": "2027-03-20", "period_end": "2027-03-10"})
    assert bad.status_code == 422 and len(client.get(f"/api/schedules/{sid}/reports", headers=admin).json()["items"]) == 1
    assert bad.json() == {"code": "invalid_period", "message": "보고 기간의 끝이 시작보다 앞입니다.", "detail": None}
    assert len(seen) == 1  # 거절된 요청은 생성기에 들어가지 않는다


def test_generate_takes_the_given_dates_and_lists_them(client, session, admin):
    sid = milestone_kit.late(session)
    r = client.post(f"/api/schedules/{sid}/reports", headers=admin,
                    json={"cadence": "quarterly", "period_start": "2027-02-04"}).json()   # 빈 끝은 기본값(분기 끝)
    assert (r["period_start"], r["period_end"], r["period_label"]) == ("2027-02-04", "2027-03-31", "2027년 1분기")
    item = client.get(f"/api/schedules/{sid}/reports", headers=admin).json()["items"][0]
    assert (item["period_start"], item["period_end"]) == ("2027-02-04", "2027-03-31")


@pytest.mark.parametrize("value", ["2027-02-30", "3월 1일", ""])
def test_a_date_that_does_not_parse_is_the_usual_request_error(client, session, admin, value):
    sid = milestone_kit.late(session)
    bad = client.post(f"/api/schedules/{sid}/reports", headers=admin, json={"cadence": "monthly", "period_end": value})
    assert bad.status_code == 422 and bad.json()["code"] == "invalid_request"
    assert bad.json()["message"] == "요청 형식이 올바르지 않습니다."
    assert client.get(f"/api/schedules/{sid}/reports", headers=admin).json()["items"] == []


def _old_row(session, sid: int, **over) -> int:
    row = ReportRow(**{"schedule_id": sid, "template_id": None, "template_name": "기본", "cadence": "monthly",
                       "period_label": "2027년 3월", "title": "옛 보고서", "data_date": "2027.03.03", "schedule_version": 1,
                       "created_by": "가상 작성자", "style_json": {},
                       "blocks_json": [{"id": "s1", "heading": "1. 글", "block_kind": "manual",
                                        "data_binding": "manual_input", "text": "옛 글"}], **over})
    session.add(row)
    session.commit()
    return row.id


def test_old_report_has_no_period_until_regenerated(client, session, admin, monkeypatch):  # period_start=None 인 ReportRow
    sid = milestone_kit.late(session)
    rid = _old_row(session, sid)
    got = client.get(f"/api/schedules/{sid}/reports/{rid}", headers=admin).json()
    assert (got["period_start"], got["period_end"]) == (None, None)
    assert [b["text"] for b in got["blocks"]] == ["옛 글"]  # 옛 보고서는 전처럼 열린다
    seen = _spy_ctx(monkeypatch)
    again = client.post(f"/api/schedules/{sid}/reports/{rid}/regenerate", headers=admin, json={}).json()
    assert (again["period_start"], again["period_end"]) == ("2027-03-01", "2027-03-31")  # 이름표 「2027년 3월」의 범위로 채운다(R-27 ①)
    assert seen == [Period(date(2027, 3, 1), date(2027, 3, 31), milestone_kit.DATA_DATE)]
    session.expire_all()
    assert (session.get(ReportRow, rid).period_start, session.get(ReportRow, rid).period_end) == ("2027-03-01", "2027-03-31")


def test_regenerate_keeps_the_stored_period(client, session, admin, monkeypatch):
    """[다시 만들기] 확인 글(Task 12 · R-22)이 「제목·기간은 그대로입니다」라고 말한다 — 저장된 시작 · 끝을 그대로 쓴다."""
    sid = milestone_kit.late(session)
    made = client.post(f"/api/schedules/{sid}/reports", headers=admin,
                       json={"cadence": "monthly", "period_start": "2027-02-04", "period_end": "2027-03-03",
                             "title": "2월 4일부터"}).json()
    seen = _spy_ctx(monkeypatch)
    again = client.post(f"/api/schedules/{sid}/reports/{made['id']}/regenerate", headers=admin, json={"use_builtin": True})
    assert again.status_code == 200, again.text
    keep = ("title", "period_label", "period_start", "period_end")
    assert {k: again.json()[k] for k in keep} == {k: made[k] for k in keep}
    assert (made["period_start"], made["period_end"]) == ("2027-02-04", "2027-03-03")
    assert seen == [Period(date(2027, 2, 4), date(2027, 3, 3), milestone_kit.DATA_DATE)]


@pytest.mark.parametrize("over, want", [
    # ① 이름표가 기본 꼴 → 그 달 · 분기(지금 기준일 03-03 의 달이 아니다)
    ({"period_label": "2027년 2월", "data_date": "2027.02.26"}, ("2027-02-01", "2027-02-28")),
    ({"period_label": "2027년 2월", "data_date": "02.26", "style_json": {"date_format": "MM.DD"}}, ("2027-02-01", "2027-02-28")),
    ({"period_label": "2026년 4분기", "data_date": "2027.03.03"}, ("2026-10-01", "2026-12-31")),
    # ② 이름표를 고친 글 → 덮어쓰기 전의 기준일 글을 그 줄의 날짜 꼴로 되읽은 날의 기본 범위
    ({"period_label": "2월 공정 보고", "data_date": "2027.02.26"}, ("2027-02-01", "2027-02-28")),
    ({"period_label": "연말 점검", "cadence": "quarterly", "data_date": "2026-11-20",
      "style_json": {"date_format": "YYYY-MM-DD"}}, ("2026-10-01", "2026-12-31")),
    # ③ 둘 다 안 되면(해 없는 MM.DD · 깨진 글) 지금 기준일
    ({"period_label": "2월 공정 보고", "data_date": "02.26", "style_json": {"date_format": "MM.DD"}}, ("2027-03-01", "2027-03-31")),
    ({"period_label": "2월 공정 보고", "data_date": "2027.02.30"}, ("2027-03-01", "2027-03-31")),
])
def test_old_report_period_follows_its_own_label_or_data_date(client, session, admin, over, want):
    """R-27: 기간이 빈 옛 보고서는 이름표와 맞는 기간을 얻는다 — 이름표 · 제목은 그대로, 기준일만 지금 것."""
    sid = milestone_kit.late(session)
    rid = _old_row(session, sid, **over)
    # 전체 검토 Minor(지금): 날짜 없는 줄의 기간은 한 함수(period.row_range)로 — 다시 만들기 · 지난 보고 고르기(row_start)가 같은 답
    span = period.row_range(session.get(ReportRow, rid))
    assert period.row_start(session.get(ReportRow, rid)) == (span[0] if span else None)
    again = client.post(f"/api/schedules/{sid}/reports/{rid}/regenerate", headers=admin, json={})
    assert again.status_code == 200, again.text
    got = again.json()
    assert (got["period_start"], got["period_end"]) == want
    assert span is None or tuple(d.isoformat() for d in span) == want
    assert (got["period_label"], got["title"]) == (over["period_label"], "옛 보고서")


@pytest.mark.parametrize("body, want", [
    ({"period_label": "2027년 2월"}, ("2027-02-01", "2027-02-28", "2027년 2월")),            # 이름표만 → 그 달(M-1)
    ({"period_label": "2027년 1분기"}, ("2027-01-01", "2027-03-31", "2027년 1분기")),
    ({"period_label": "2월 보고"}, ("2027-03-01", "2027-03-31", "2월 보고")),                # 기본 꼴이 아니면 지금 기준일
    ({"period_label": "2027년 2월", "period_start": "2027-02-10"}, ("2027-02-10", "2027-02-28", "2027년 2월")),  # 빈 쪽만 이름표에서
    ({"period_label": "2027년 2월", "period_start": "2027-03-05", "period_end": "2027-03-20"},
     ("2027-03-05", "2027-03-20", "2027년 2월")),                                              # 준 날짜가 늘 이긴다
])
def test_generate_with_a_label_takes_the_label_range(client, session, admin, body, want):
    sid = milestone_kit.late(session)
    r = client.post(f"/api/schedules/{sid}/reports", headers=admin, json={"cadence": "monthly", **body})
    assert r.status_code == 200, r.text
    assert (r.json()["period_start"], r.json()["period_end"], r.json()["period_label"]) == want


@pytest.mark.parametrize("label, want", [
    ("2027년 2월", (date(2027, 2, 1), date(2027, 2, 28))),
    ("2028년 2월", (date(2028, 2, 1), date(2028, 2, 29))),
    ("2027년 12월", (date(2027, 12, 1), date(2027, 12, 31))),
    ("2027년 1분기", (date(2027, 1, 1), date(2027, 3, 31))),
    ("2027년 4분기", (date(2027, 10, 1), date(2027, 12, 31))),
    *[(bad, None) for bad in ("2027년 13월", "2027년 0월", "2027년 02월", "2027년 5분기", "2027년 0분기", "2027년 2월 보고",
                              " 2027년 2월", "27년 2월", "2027년2월", "2027년 2 월", "0000년 2월", "２０２７년 2월", "")],
])
def test_label_range(label, want):
    assert period.label_range(label) == want


@pytest.mark.parametrize("text, fmt, want", [
    ("2027.02.26", "YYYY.MM.DD", date(2027, 2, 26)),
    ("2027-02-26", "YYYY-MM-DD", date(2027, 2, 26)),
    ("02.26", "MM.DD", None),
    ("2027.02.30", "YYYY.MM.DD", None),
    ("2027-02-26", "YYYY.MM.DD", None),
    ("2027.02.26", "YYYY-MM-DD", None),
    ("—", "YYYY.MM.DD", None),
])
def test_read_day(text, fmt, want):
    assert period.read_day(text, fmt) == want


def test_patch_leaves_the_period(client, session, admin):   # M-4
    sid = milestone_kit.late(session)
    made = client.post(f"/api/schedules/{sid}/reports", headers=admin,
                       json={"cadence": "monthly", "period_start": "2027-02-04", "period_end": "2027-03-03"}).json()
    r = client.patch(f"/api/schedules/{sid}/reports/{made['id']}", headers=admin,
                     json={"title": "새 제목", "period_label": "새 이름표", "status": "final"})
    assert r.status_code == 200, r.text
    assert (r.json()["title"], r.json()["period_start"], r.json()["period_end"]) == ("새 제목", "2027-02-04", "2027-03-03")


async def test_generator_takes_the_period_into_ctx_and_none_stays_none(session, monkeypatch):
    """생성기를 직접 부르는 길(옛 시험)은 기간을 넘기지 않는다 — 맥락의 기간은 빈다. 넘기면 그대로 맥락에 간다."""
    sid = milestone_kit.late(session)
    seen = _spy_ctx(monkeypatch)
    await report_kit.one(session, sid, "manual_input", "manual")
    p = Period(date(2027, 3, 1), date(2027, 3, 31), date(2027, 3, 3))
    await report_kit.one(session, sid, "manual_input", "manual", period=p)
    assert seen == [None, p]


def _old_reports_table(engine) -> Table:
    """이 작업 전의 reports 표(두 칸 없음)."""
    return Table("reports", MetaData(), *(Column(c.name, c.type, primary_key=c.primary_key, nullable=c.nullable)
                                          for c in ReportRow.__table__.columns if c.name not in NEW))


OLD_ROW = {"id": 1, "schedule_id": 7, "template_id": None, "template_name": "기본", "cadence": "monthly",
           "period_label": "2027년 3월", "title": "옛 보고서", "data_date": "2027.03.03", "schedule_version": 1, "status": "draft",
           "blocks_json": [], "style_json": {}, "created_by": "가상 작성자",
           "created_at": datetime(2026, 11, 20, 10, 0), "updated_at": datetime(2026, 11, 20, 10, 0)}


def test_existing_db_gets_the_two_columns(tmp_path):
    path = tmp_path / "old.db"
    engine = create_engine(f"sqlite:///{path}")
    old = _old_reports_table(engine)
    old.create(engine)
    with engine.begin() as conn:
        conn.execute(insert(old).values(**OLD_ROW))
    assert add_missing_columns(engine, Base.metadata) == ["reports.period_start", "reports.period_end"]
    assert NEW <= {c["name"] for c in inspect(engine).get_columns("reports")}
    with Session(engine) as session:
        row = session.get(ReportRow, 1)
        assert (row.title, row.period_start, row.period_end) == ("옛 보고서", None, None)
    with closing(sqlite3.connect(path)) as db:  # 두 칸은 NULL 을 허용한다(되돌린 코드도 줄을 넣을 수 있다)
        cols = {r[1]: r for r in db.execute("PRAGMA table_info(reports)")}
        assert [(cols[c][2], cols[c][3]) for c in ("period_start", "period_end")] == [("VARCHAR(10)", 0), ("VARCHAR(10)", 0)]
    assert add_missing_columns(engine, Base.metadata) == []  # 두 번째에는 더할 것이 없다
    engine.dispose()


def test_code_before_this_task_still_works_on_a_new_db(tmp_path):
    """되돌린 코드(두 칸을 모르는 모델)가 새 DB 에 줄을 넣고 읽어도 깨지지 않는다 — 더한 것은 NULL 가능 칸뿐이다."""
    engine = create_engine(f"sqlite:///{tmp_path / 'new.db'}")
    Base.metadata.create_all(engine)
    old = _old_reports_table(engine)
    with engine.begin() as conn:
        conn.execute(insert(old).values(**OLD_ROW))
        assert conn.execute(select(old.c.title)).scalars().all() == ["옛 보고서"]
    with Session(engine) as session:
        assert session.get(ReportRow, 1).period_start is None
    engine.dispose()


def test_previous_report_does_not_read_the_blocks(client, session, admin):
    """전체 검토 Minor(I-5 와 같은 묶음): 지난 보고 고르기는 이름표 · 기간 · 버전 칸만 쓴다 — 줄마다 blocks_json 을 읽지 않는다."""
    sid = milestone_kit.late(session)
    _old_row(session, sid, period_label="2027년 2월")
    session.expire_all()
    found = period.previous_report(session, sid, "monthly", start=date(2027, 3, 1))
    assert found is not None and "blocks_json" in inspect(found).unloaded
