"""간트 책·스케줄표 책. 날짜·여유·크리티컬은 다시 계산하지 않고 일정 보기 자료(ScheduleView)의 값을 그대로 옮긴다."""

import math
import re
from datetime import date, timedelta

from app.files.schedule_import import pred_text
from app.programs.export.book import (
    BUMPED,
    CUT,
    FILL,
    MAX_BAR_COLS,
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
from app.programs.export.rows import ordered
from app.programs.schedule.schemas import ActivityView, ScheduleView, WbsOut

# 화면 frontend/src/shared/schedule/columns.tsx 의 COLUMNS 와 같은 열쇠·같은 머리 글·같은 차례
TABLE_COLUMNS: dict[str, str] = {
    "id": "ID", "name": "이름", "kind": "유형", "wbs": "WBS", "weight": "가중치(%)", "od": "OD", "rd": "RD",
    "plan_start": "Plan 시작", "plan_finish": "Plan 종료", "actual_start": "Actual 시작", "actual_finish": "Actual 종료",
    "progress": "진도(%)", "status": "상태", "tf": "TF", "ff": "FF", "preds": "선행",
    "constraint": "제약", "es": "ES", "ef": "EF", "resources": "주요 자원",
}  # fmt: skip
_SCREEN_PX = {
    "id": 96, "name": 220, "kind": 108, "wbs": 108, "weight": 76, "od": 52, "rd": 52, "plan_start": 96,
    "plan_finish": 96, "actual_start": 96, "actual_finish": 96, "progress": 64, "status": 100, "tf": 48, "ff": 48,
    "preds": 160, "constraint": 140, "es": 96, "ef": 96, "resources": 140,
}  # fmt: skip
_OPTIONAL = ("constraint", "es", "ef", "resources")  # 화면 열 고르기에서 처음에는 꺼진 칸
_EXTRA = {"resources": ["resources"], "constraint": ["constraint"], "es_ef": ["es", "ef"]}  # 분야의 덧붙일 칸 → 표 칸
UNKNOWN_COLUMNS = "모르는 칸은 뺐습니다: {}"

KIND_LABEL = {"task": "작업", "start_ms": "시작 마일스톤", "finish_ms": "종료 마일스톤"}
_STATUS_LABEL = {"on_plan": "계획 내", "done": "완료", "new": "Plan 없음"}
_LATE_EARLY = {"late": "지연", "early": "앞섬"}
_KNOWN_STATUS = re.compile(r"on_plan|done|new|late \+\d+|early -\d+")

GANTT_HEAD = ("WBS", "ID", "작업명", "기간", "시작", "종료", "여유", "크리티컬", "진척(%)", "실적 시작", "실적 종료")
_GANTT_WIDTHS = (10.0, 10.0, 30.0, 7.0, 11.0, 11.0, 6.0, 8.0, 8.0, 11.0, 11.0)
_BAR_WIDTH = {"day": 4.5, "week": 5.0, "month": 5.0}
_UNITS = ("day", "week", "month")
_UNIT_LABEL = {"week": "주", "month": "월"}

HEAD = {"bold": True, "fill": FILL["head"]}
GROUP = {"bold": True, "fill": FILL["group"]}

Span = tuple[date | None, date | None]


def _pct(ratio: float) -> float:
    """0~1 → 퍼센트(소수 한 자리, 화면 percent() 처럼 반올림)."""
    return math.floor(ratio * 1000 + 0.5) / 10


def _dot(d: date | None) -> str:
    return d.isoformat().replace("-", ".") if d else ""


def status_text(status: str) -> str:
    """서버 status → 화면 배지 글(format.ts statusBadge: 「지연 3일」·「앞섬 2일」·「계획 내」, 부호 없음 — 낱말이 방향을 말한다). 모르는 값은 그대로."""
    if not _KNOWN_STATUS.fullmatch(status):
        return status
    key, _, days = status.partition(" ")
    return f"{_LATE_EARLY[key]} {days.lstrip('+-')}일" if days else _STATUS_LABEL[key]


def _wbs_label(w: WbsOut) -> str:
    return f"{w.code} {w.name}" if w.name else w.code


def _span(a: ActivityView, use_plan: bool) -> Span:
    return (a.plan_start, a.plan_finish) if use_plan else (a.es, a.ef)


def _outer(spans: list[Span]) -> Span:
    starts = [s for s, _ in spans if s]
    finishes = [f for _, f in spans if f]
    return (min(starts, default=None), max(finishes, default=None))


def _with_stamp(rows: list[tuple[Cell, ...]], stamp: str | None) -> tuple[tuple[tuple[Cell, ...], ...], int]:
    return (((text(stamp, bold=True),), *rows), 2) if stamp else (tuple(rows), 1)


def _book_name(view: ScheduleView, opt: BookOptions, target: Target, today: date) -> str:
    if opt.file_name:
        name = safe_file_name(opt.file_name)
        return name if name.lower().endswith(".xlsx") else f"{name}.xlsx"
    return file_name(view.name, view.version, target, view.data_date or today)


def _pick(sheets: list[Sheet], opt: BookOptions) -> tuple[Sheet, ...]:
    return tuple(s for s in sheets if opt.sheets is None or s.name in opt.sheets)


# ---- 막대 칸 ----


def _bar_columns(first: date, last: date, unit: str) -> list[tuple[date, date, str]]:
    """(칸 첫날, 칸 끝날, 머리 글). 일 「3/2」 · 주(그 주 월요일) 「3/1」 · 월 「27.3」."""
    cols = []
    if unit == "day":
        d = first
        while d <= last:
            cols.append((d, d, f"{d.month}/{d.day}"))
            d += timedelta(days=1)
    elif unit == "week":
        d = first - timedelta(days=first.weekday())
        while d <= last:
            cols.append((d, d + timedelta(days=6), f"{d.month}/{d.day}"))
            d += timedelta(days=7)
    else:
        y, m = first.year, first.month
        while (y, m) <= (last.year, last.month):
            nxt = date(y + m // 12, m % 12 + 1, 1)
            cols.append((date(y, m, 1), nxt - timedelta(days=1), f"{y % 100:02d}.{m}"))
            y, m = nxt.year, nxt.month
    return cols


def _bars(first: date, last: date, unit: str) -> tuple[list[tuple[date, date, str]], str, list[str]]:
    """칸이 MAX_BAR_COLS 를 넘으면 한 단계씩 큰 단위로 바꾼다. 월로도 넘으면 앞에서부터 MAX_BAR_COLS 칸까지만. (칸, 쓴 단위, 알림)."""
    i = _UNITS.index(unit)
    cols = _bar_columns(first, last, unit)
    while len(cols) > MAX_BAR_COLS and i < len(_UNITS) - 1:
        i += 1
        cols = _bar_columns(first, last, _UNITS[i])
    used = _UNITS[i]
    notes = [BUMPED.format(_UNIT_LABEL[used])] if used != unit else []
    if len(cols) > MAX_BAR_COLS:
        cols = cols[:MAX_BAR_COLS]
        end = cols[-1][0]
        notes.append(CUT.format(f"{end.year}년 {end.month}월"))
    return cols, used, notes


# ---- 간트 ----


def _activity_cells(a: ActivityView, span: Span) -> list[Cell]:
    return [
        text(a.wbs), text(a.id), text(a.name), number(a.od), day(span[0]), day(span[1]), number(a.tf),
        text("●" if a.critical else ""), number(_pct(a.progress)), day(a.actual_start), day(a.actual_finish),
    ]  # fmt: skip


def _group_cells(w: WbsOut, span: Span) -> list[Cell]:
    blank = Cell(**GROUP)
    return [text(w.code, **GROUP), blank, text(w.name, **GROUP), blank, day(span[0], **GROUP), day(span[1], **GROUP),
            *[blank] * 5]  # fmt: skip


def _subtree_spans(rows: list, use_plan: bool) -> dict[str, Span]:
    """묶음 코드 → 그 아래(하위 묶음 포함) 작업들의 가장 이른 시작 ~ 가장 늦은 종료."""
    out = {}
    for i, (kind, depth, w) in enumerate(rows):
        if kind != "group":
            continue
        spans = []
        for k, d, x in rows[i + 1 :]:
            if k == "group" and d <= depth:
                break
            if k == "activity":
                spans.append(_span(x, use_plan))
        out[w.code] = _outer(spans)
    return out


def _schedule_sheet(view: ScheduleView, opt: BookOptions, stamp: str | None) -> tuple[Sheet, list[str]]:
    rows = ordered(view)
    spans = {a.id: _span(a, opt.use_plan) for a in view.activities}
    groups = _subtree_spans(rows, opt.use_plan)
    first, last = _outer(list(spans.values()))
    first = first or view.finish
    last = max(last or view.finish, view.finish)
    cols, unit, notes = _bars(min(first, last), last, opt.bar_unit)
    dd = view.data_date
    head = [text(h, **HEAD) for h in (*GANTT_HEAD, *(c[2] for c in cols))]
    body = []
    for kind, _depth, x in rows:
        if kind == "group":
            left, s, f, bar = _group_cells(x, groups[x.code]), None, None, None
        else:
            (s, f), bar = spans[x.id], FILL["critical" if x.critical else "float"]
            left = _activity_cells(x, (s, f))
        right = []
        for cs, ce, _ in cols:
            if s and f and cs <= f and ce >= s:
                right.append(Cell(fill=bar))
            else:
                right.append(Cell(fill=FILL["data_date"] if dd and cs <= dd <= ce else None))
        body.append(tuple(left + right))
    out, head_rows = _with_stamp([tuple(head), *body], stamp)
    widths = (*_GANTT_WIDTHS, *[_BAR_WIDTH[unit]] * len(cols))
    return Sheet("일정", widths, out, head_rows), notes


def _relations_sheet(view: ScheduleView, stamp: str | None) -> Sheet:
    head = tuple(text(h, **HEAD) for h in ("선행", "후행", "종류", "간격"))
    body = [(text(r.pred), text(r.succ), text(r.type), number(r.lag)) for r in view.relations]
    out, head_rows = _with_stamp([head, *body], stamp)
    return Sheet("선후 관계", (12.0, 12.0, 8.0, 8.0), out, head_rows)


def _summary_sheet(view: ScheduleView, opt: BookOptions, stamp: str | None) -> Sheet:
    rows = ordered(view)
    groups = _subtree_spans(rows, opt.use_plan)
    facts = [
        ("일정 이름", text(view.name)),
        ("버전", text("초안") if stamp else number(view.version)),  # 초안은 버전이 없다
        ("기준일", day(view.data_date)),
        ("완료일", day(view.finish)),
        ("작업 수", number(len(view.activities))),
        ("크리티컬 수", number(view.summary.critical_count)),
    ]
    body = [
        (text("항목", **HEAD), text("값", **HEAD)),
        *[(text(k), v) for k, v in facts],
        (),
        tuple(text(h, **HEAD) for h in ("묶음", "시작", "종료")),
        *[(text(_wbs_label(w)), day(groups[w.code][0]), day(groups[w.code][1])) for k, d, w in rows if k == "group" and d == 0],
    ]  # fmt: skip
    out, head_rows = _with_stamp(body, stamp)
    return Sheet("요약", (16.0, 24.0, 12.0), out, head_rows)


def gantt_book(view: ScheduleView, opt: BookOptions, *, today: date, stamp: str | None = None) -> Book:
    """「일정」(표 + 막대 칸) · 「선후 관계」 · 「요약」. stamp(초안)가 있으면 모든 시트의 첫 줄이 그 글."""
    schedule, notes = _schedule_sheet(view, opt, stamp)
    sheets = [schedule, _relations_sheet(view, stamp), _summary_sheet(view, opt, stamp)]
    target: Target = "draft" if stamp else "gantt"
    return Book(_book_name(view, opt, target, today), _pick(sheets, opt), tuple(notes), tuple(s.name for s in sheets))


# ---- 스케줄표 ----


def _default_columns(view: ScheduleView) -> list[str]:
    """화면 기본 칸 + 그 분야의 덧붙일 칸(화면 COLUMNS 차례)."""
    extra = {k for e in view.display.extra_columns for k in _EXTRA.get(e, [])}
    return [k for k in TABLE_COLUMNS if k not in _OPTIONAL or k in extra]


def _table_texts(view: ScheduleView) -> tuple[dict[str, str], dict[str, str], dict[str, str]]:
    preds: dict[str, list[dict]] = {}
    for r in view.relations:
        preds.setdefault(r.succ, []).append({"pred": r.pred, "type": r.type, "lag": r.lag})
    return (
        {k: pred_text(v) for k, v in preds.items()},
        {w.code: _wbs_label(w) for w in view.wbs},
        {r.id: r.name for r in view.resources},
    )


def _table_cell(key: str, a: ActivityView, texts: tuple[dict[str, str], ...]) -> Cell:
    preds, wbs, res = texts
    if key in ("plan_start", "plan_finish", "actual_start", "actual_finish", "es", "ef"):
        return day(getattr(a, key))
    if key in ("od", "rd", "tf", "ff"):
        return number(getattr(a, key))
    if key in ("weight", "progress"):
        return number(_pct(getattr(a, key)))
    match key:
        case "kind":
            return text(KIND_LABEL.get(a.kind, a.kind))
        case "wbs":
            return text(wbs.get(a.wbs, a.wbs))
        case "status":
            return text(status_text(a.status))
        case "preds":
            return text(preds.get(a.id, ""))
        case "constraint":
            return text(f"{a.constraint.type} {_dot(a.constraint.date)}" if a.constraint else "")
        case "resources":
            return text(", ".join(res.get(r, r) for r in a.resources))
    return text(getattr(a, key))  # id · name


def table_book(view: ScheduleView, opt: BookOptions, *, today: date) -> Book:
    """「일정」은 보이는 칸 × 작업 줄(지금의 CSV 내보내기와 같은 줄·차례, 막대 칸 없음) + 「선후 관계」 + 「요약」."""
    asked = opt.columns if opt.columns is not None else _default_columns(view)
    keys = [k for k in asked if k in TABLE_COLUMNS]
    unknown = [k for k in asked if k not in TABLE_COLUMNS]
    texts = _table_texts(view)
    head = tuple(text(TABLE_COLUMNS[k], **HEAD) for k in keys)
    body = [tuple(_table_cell(k, a, texts) for k in keys) for kind, _, a in ordered(view) if kind == "activity"]
    widths = tuple(round(_SCREEN_PX[k] / 7, 1) for k in keys)
    sheets = [Sheet("일정", widths, (head, *body)), _relations_sheet(view, None), _summary_sheet(view, opt, None)]
    notes = (UNKNOWN_COLUMNS.format(", ".join(unknown)),) if unknown else ()
    return Book(_book_name(view, opt, "table", today), _pick(sheets, opt), notes, tuple(s.name for s in sheets))
