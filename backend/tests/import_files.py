"""가져오기 시험 파일(tests/fixtures/import/) 을 시험 DB 에 넣는다 — 파일 한 줄 + 원본(뒤 작업 줄 없이)."""

import hashlib
import json
from datetime import date
from pathlib import Path

from sqlalchemy import select

from app.files.schedule_import import Layout, Plan, Timeline
from app.store.files import raw_path
from app.store.tables import FileRow, User
from app.tools.generate import import_schedule as import_tool

FIXTURES = Path(__file__).parent / "fixtures" / "import"
KINDS = {"xlsx": "sheet", "png": "image", "csv": "table", "pdf": "pdf"}
LAYOUTS = {  # 시험 파일 넷의 정답 양식(표 읽는 법) — 파일 이름에서 .xlsx 를 뗀 이름
    "titled": Layout(header_rows=[4], data_start=5, skip_if_blank_col="B"),
    "two_row_header": Layout(header_rows=[1, 2], data_start=3, group_rows=True, date_order="mdy"),
    "gantt_bars": Layout(header_rows=[2, 3], data_start=4,
                         timeline=Timeline(first_col="C", last_col="N", date_row=3, unit="week",
                                           anchor_date=date(2027, 3, 1))),
    "p6_export": Layout(date_order="dmy", pred_style="attached"),
}
PLANS = {  # 시험 파일 넷의 정답 열 대응(LAYOUTS 로 읽은 머리의 열 이름)
    "titled": Plan(id_col="번호", name_col="작업명", duration_col="기간(일)", start_col="시작일", finish_col="종료일",
                   pred_col="선행"),
    "two_row_header": Plan(id_col="ID", name_col="작업명", start_col="계획 시작", finish_col="계획 종료"),
    "gantt_bars": Plan(id_col="번호", name_col="작업명"),
    "p6_export": Plan(id_col="Activity ID", name_col="Activity Name", duration_col="Original Duration",
                      start_col="Start", finish_col="Finish", pred_col="Predecessors", wbs_col="WBS Code"),
}
# 실측 시험 파일(real_form.xlsx — 실무 양식): 실측에서 LLM 이 낸 그대로(묶음 못 봄 · ymd · 근무일)
REAL_LAYOUT = Layout(header_rows=[5, 6], data_start=7, skip_if_blank_col="B")
REAL_PLAN = Plan(id_col="No", name_col="작업명", duration_col="기간(일)", start_col="일  정 착수",
                 finish_col="일  정 완료")  # 「일」과 「정」 사이 빈칸 둘


def truth(name: str) -> dict:
    """실측 시험 파일의 정답(fixtures/import/{name}.json) — "real_form" | "real_photo"."""
    return json.loads((FIXTURES / f"{name}.json").read_text(encoding="utf-8"))


def real_photo_rows() -> list[dict]:
    """정답_사진을 판독 답 rows 로: id=str(no), duration_days=정답의 달력일, start·finish ISO, wbs·preds None,
    unreadable False."""
    return [{"id": str(t["no"]), "name": t["name"], "wbs": None, "duration_days": t["duration_days"],
             "start": t["start"], "finish": t["end"], "preds": None, "unreadable": False}
            for t in truth("real_photo")["tasks"]]


def _photo_row(i: str, name: str, od: int, start: str, finish: str, preds: str | None) -> dict:
    return {"id": i, "name": name, "wbs": None, "duration_days": od, "start": start, "finish": finish, "preds": preds,
            "unreadable": False}


PHOTO_ROWS = [  # ⑤ 사진(①을 그린 그림)을 판독한 답의 rows — ①의 작업 8개(빈 선행 칸은 null)
    _photo_row("1", "가설 울타리 설치", 5, "2027-03-02", "2027-03-06", None),
    _photo_row("2", "터파기", 8, "2027-03-02", "2027-03-10", None),
    _photo_row("3", "버림 콘크리트", 2, "2027-03-11", "2027-03-12", "2"),
    _photo_row("4", "기초 철근 배근", 6, "2027-03-12", "2027-03-18", "2, 3 SS+1"),
    _photo_row("5", "방수 자재 반입", 3, "2027-03-02", "2027-03-04", None),
    _photo_row("6", "기초 거푸집·타설", 4, "2027-03-19", "2027-03-23", "1, 4"),
    _photo_row("7", "지하 외벽 방수", 5, "2027-03-24", "2027-03-29", "6"),
    _photo_row("8", "되메우기", 4, "2027-03-26", "2027-03-30", "5, 7 SS+2"),
]


def proposals(relations: list[dict] = (), activities: list[dict] = ()) -> dict:
    """가져온 뒤 「제안」 호출의 답(가짜 LLM 응답 본문)."""
    from tests.gen_doubles import reply
    return reply({"relations": list(relations), "activities": list(activities)})


def no_proposals() -> dict:
    """제안 없음 — 가져오기까지 가는 시험의 대본 끝에 넣는다(가져온 뒤 LLM 을 한 번 더 부른다)."""
    return proposals()


def answer_domain_week(monkeypatch) -> None:
    """가져오기의 주 근무일 질문(고침 D′)에 사용자가 분야 기본값으로 답한 것처럼 둔다 — 질문 카드를 내지 않고, 확인·가져오기
    두 단계의 달력이 분야 기본 달력이며 「답하지 않음」 알림이 없다(주 근무일을 보지 않는 시험의 원래 기대를 지킨다)."""
    monkeypatch.setattr(import_tool, "_week", lambda ctx, row, rows, domain: (import_tool._calendar(domain), "", True))
    monkeypatch.setattr(import_tool, "_import_calendar",
                        lambda ctx, row, rows, domain, stored: (import_tool._calendar(domain), []))


def put_data(session, data: bytes, name: str) -> int:
    """data 를 name 으로 올린 것처럼 넣고 파일 id 를 돌려준다(종류는 확장자로: xlsx sheet · png image · csv table · pdf pdf)."""
    sha = hashlib.sha256(data).hexdigest()
    path = raw_path(sha)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(data)
    admin = session.scalars(select(User).where(User.login_id == "admin")).one()
    ext = name.rsplit(".", 1)[-1]
    row = FileRow(sha256=sha, name=name, ext=ext, kind=KINDS[ext], size=len(data),
                  status="extracted", uploaded_by=admin.id)
    session.add(row)
    session.commit()
    return row.id


def put_fixture(session, name: str) -> int:
    """시험 파일 name(tests/fixtures/import/) 을 넣는다."""
    return put_data(session, (FIXTURES / name).read_bytes(), name)
