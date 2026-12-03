"""공정률 책·비교 책·초안 책. 값은 다시 계산하지 않고 공정률 API(ProgressOut)·비교 API(compare)·초안 보기 자료의 값을 옮긴다."""

from dataclasses import replace
from datetime import date

from app.core.progress import half_up
from app.programs.export.book import (
    FILL,
    Book,
    BookOptions,
    Cell,
    Sheet,
    Target,
    day,
    file_name,
    number,
    safe_file_name,
    text,
)
from app.programs.export.book_gantt import gantt_book
from app.programs.progress.schemas import ProgressOut
from app.programs.schedule.schemas import ScheduleView

HEAD = {"bold": True, "fill": FILL["head"]}
UNIT_LABEL = {"week": "주", "month": "월"}
WEIGHT_MODE_LABEL = {"duration": "기간 비례", "manual": "직접 입력"}  # 화면 progress/format.ts 와 같은 글
# 화면 compare/rows.ts 의 CHANGE_LABEL 과 같은 글
CHANGE_LABEL = {"pulled": "당겨짐", "pushed": "밀림", "same": "같음", "added": "새로 생김", "removed": "빠짐", "duration": "기간만 바뀜"}
PROGRESS_HEAD = ("기간", "계획 누계(%)", "실적 누계(%)", "차이(%p)")
COMPARE_HEAD = ("ID", "작업", "기준 시작", "기준 종료", "견줄 시작", "견줄 종료", "시작 차이(일)", "종료 차이(일)", "바뀜",
                "크리티컬 바뀜")
CHANGED_LINE = "날짜나 크리티컬이 달라진 작업"  # 화면 「달라진 것만」(날짜만 봄)과 줄 집합이 달라서 시트 첫 줄에 밝힌다
ASSUMED = "{} (오늘로 가정)"  # 일정에 Data Date 가 없어 진도율 API 가 오늘로 센 기준일(화면 「오늘로 가정」)
NEWER = "더 새 초안이 있습니다"


def _name(opt: BookOptions, schedule: str, version: int | None, target: Target, when: date) -> str:
    if opt.file_name:
        name = safe_file_name(opt.file_name)
        return name if name.lower().endswith(".xlsx") else f"{name}.xlsx"
    return file_name(schedule, version, target, when)


def _pick(sheets: list[Sheet], opt: BookOptions) -> tuple[Sheet, ...]:
    return tuple(s for s in sheets if opt.sheets is None or s.name in opt.sheets)


def _label_width(label: str) -> float:
    """엑셀 글자 폭 어림: 한글 · 기호(ASCII 밖)는 2, ASCII 는 1."""
    return float(sum(2 if ord(ch) > 0x7F else 1 for ch in label))


def _facts(facts: list[tuple[str, Cell]]) -> Sheet:
    rows = ((text("항목", **HEAD), text("값", **HEAD)), *[(text(k), v) for k, v in facts])
    # 첫 칸은 18, 그보다 긴 이름표(「여유 부족(기한 마일스톤)」 등)가 있으면 그 폭 + 2(잘리지 않게)
    return Sheet("요약", (max(18.0, *(_label_width(k) + 2 for k, _ in facts)), 28.0), rows)


def progress_book(out: ProgressOut, name: str, *, today: date, opt: BookOptions) -> Book:
    """「공정률」(S-커브의 점마다 날짜·계획 누계·실적 누계·차이) + 「요약」. 차이 = 실적 − 계획(실적이 없으면 빈 칸).
    파일 이름의 날짜는 공정률의 기준일(없으면 공정률 API 가 오늘로 가정한 날 — today 와 같다)."""
    body = [
        (day(p.date), number(p.plan_cum), number(p.actual_cum),
         number(None if p.actual_cum is None else half_up(p.actual_cum - p.plan_cum, 1)))
        for p in out.curve
    ]  # fmt: skip
    rate = Sheet("진도율", (12.0, 13.0, 13.0, 10.0), (tuple(text(h, **HEAD) for h in PROGRESS_HEAD), *body))
    summary = _facts([
        ("일정 이름", text(name)), ("버전", number(out.version)), ("기준일", text(ASSUMED.format(out.data_date.isoformat())) if out.data_date_assumed else day(out.data_date)),
        ("단위", text(UNIT_LABEL[out.unit])), ("가중치 방식", text(WEIGHT_MODE_LABEL.get(out.weight_mode, out.weight_mode))),
        ("계획(%)", number(out.plan_now)), ("실적(%)", number(out.actual_now)), ("차이(%p)", number(out.gap)),
    ])  # fmt: skip
    return Book(_name(opt, name, out.version, "progress", out.data_date), _pick([rate, summary], opt), all_sheets=(rate.name, summary.name))


def _iso(cell: dict | None, key: str) -> Cell:
    return day(date.fromisoformat(cell[key]) if cell else None)


def _critical_change(base: dict | None, other: dict | None) -> str:
    if base is None or other is None or base["critical"] == other["critical"]:
        return ""
    return "크리티컬이 됨" if other["critical"] else "크리티컬에서 빠짐"


def compare_book(out: dict, name: str, version: int, *, today: date, opt: BookOptions) -> Book:
    """「달라진 작업」(날짜가 달라졌거나(change 가 same 아님) 크리티컬이 바뀐 줄, 비교 API 의 차례 — 첫 줄이 그 뜻) +
    「요약」(두 안의 이름·완료일·완료일 차이). 시작·종료 차이는 비교 API 의 값(기준 쪽 달력의 근무일, other − base,
    한쪽에만 있으면 빈 칸)."""
    body = [
        (text(r["activity_id"]), text(r["name"]), _iso(r["base"], "start"), _iso(r["base"], "finish"),
         _iso(r["other"], "start"), _iso(r["other"], "finish"), number(r["start_delta"]), number(r["finish_delta"]),
         text(CHANGE_LABEL.get(r["change"], r["change"])), text(_critical_change(r["base"], r["other"])))
        for r in out["rows"] if r["change"] != "same" or _critical_change(r["base"], r["other"])
    ]  # fmt: skip
    rows = Sheet("달라진 작업", (10.0, 30.0, 11.0, 11.0, 11.0, 11.0, 9.0, 9.0, 11.0, 14.0),
                 ((text(CHANGED_LINE, bold=True),), tuple(text(h, **HEAD) for h in COMPARE_HEAD), *body), 2)
    base, other = out["base"], out["other"]
    summary = _facts([
        ("기준 안", text(base["label"])), ("기준 완료일", day(date.fromisoformat(base["finish"]))),
        ("견줄 안", text(other["label"])), ("견줄 완료일", day(date.fromisoformat(other["finish"]))),
        ("완료일 차이(근무일)", number(out["finish_delta"])),
    ])  # fmt: skip
    return Book(_name(opt, name, version, "compare", today), _pick([rows, summary], opt), all_sheets=(rows.name, summary.name))


def _with_newer(s: Sheet) -> Sheet:
    """「요약」의 stamp 줄 다음에 NEWER 한 줄."""
    return replace(s, rows=(s.rows[0], (text(NEWER, bold=True),), *s.rows[1:]), head_rows=s.head_rows + 1)


def draft_book(view: ScheduleView, opt: BookOptions, stamp: str, *, today: date, newer: bool = False) -> Book:
    """간트 책과 같되 모든 시트의 첫 줄이 stamp(초안 · 저장 전 · 만든 때). 파일 이름은 버전 없이 「{초안 이름}_초안_{날짜}」.
    newer(같은 대화에 더 새 초안이 있음)면 「요약」과 책 알림에 NEWER 한 줄 — 막지는 않는다."""
    book = gantt_book(view, opt, today=today, stamp=stamp)
    if not opt.file_name:
        book = replace(book, file_name=file_name(view.name, None, "draft", view.data_date or today))
    if newer:
        sheets = tuple(_with_newer(s) if s.name == "요약" else s for s in book.sheets)
        book = replace(book, sheets=sheets, notes=(*book.notes, NEWER))
    return book
