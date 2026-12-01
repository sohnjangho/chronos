"""원본 양식 내보내기의 계산 쪽(설계 6절): 가져왔던 원본 표 파일을 읽고(SourceSheet), 지금 일정과 견주어
「고칠 목록」(EditList — 어느 칸을 이전 값에서 새 값으로 · 덧붙는 줄 · 일정에서 찾지 못한 줄 · 알림)을 만든다.

- 원본 파일은 읽기만 한다. LLM 을 부르지 않는다. 날짜·기간은 일정 보기 자료(ScheduleView)의 값 그대로(다시 계산하지 않는다).
- 줄은 연결(Origin.lines — 작업 id ↔ 원본 줄 번호)로만 찾는다(머리줄 위치를 layout 에서 다시 세지 않는다).
- 미리보기와 파일이 같은 목록에서 나온다 — 파일 요청 때 다시 만든 목록이 다르면 edits_token 이 달라진다(409).
"""

import hashlib
import json
import logging
import re
from collections import Counter
from dataclasses import dataclass
from datetime import date, timedelta
from itertools import permutations
from pathlib import Path
from typing import Literal

from openpyxl import load_workbook
from openpyxl.cell.cell import ILLEGAL_CHARACTERS_RE
from pydantic import BaseModel, ConfigDict

from app.files import extract
from app.files.schedule_cells import CELL_SLACK_DAYS, month_first
from app.files.schedule_import import (
    MONTH_DAYS,
    ImportProblem,
    Origin,
    _csv,
    _xlsx,
    day,
    duration,
)
from app.programs.schedule.schemas import ActivityView, ScheduleView

logger = logging.getLogger(__name__)

FORMULA = "수식 — 엑셀이 다시 계산"
FORMULA_HINT = "수식 칸의 값은 엑셀이 다시 계산합니다 — ChronOS 가 계산한 값과 다를 수 있습니다."
KEPT = "그대로 둠 — {}일을 {} 단위로 나눌 수 없습니다"            # 근무일 수 · 주 | 월
ISO_NOTE = "{}행 {}: 날짜 꼴을 알 수 없어 YYYY-MM-DD 로 적었습니다"  # 줄 · 시작 | 종료
MISSING = "일정에서 찾지 못함 — 그대로 둠"
NOT_APPENDED = "표 아래에 다른 내용이 있어 덧붙이지 못한 작업 {}개"
BARS_KEPT = "색칠 막대는 원본 그대로입니다 — 날짜 칸만 고칩니다."
DURATION_KEPT = "그대로 둠 — 기간 글 '{}'을 읽을 수 없습니다"  # 원본 칸 글
MERGES_UNREAD = "병합 칸을 읽지 못해 덧붙이지 않았습니다 — 작업 {}개"
# 연도 없는 꼴(M/D · M월 D일)의 칸: 새 날짜의 해가 그 칸이 원래 뜻한 해와 다를 때(최종 검토 B-I2)
YEAR_HIDDEN = "연도가 없는 꼴이라 {}년임이 칸에 드러나지 않습니다"  # 칸의 알림 · 새 날짜의 해
YEAR_CHANGED = "바뀜(연도) — " + YEAR_HIDDEN  # 글은 같고 해만 바뀐 칸(적지 않는다)
YEAR_NOTE = "{} — " + YEAR_HIDDEN  # 알림 줄: 같은 해의 칸을 묶는다(「5행 시작 · 9행 종료」)

Field = Literal["id", "name", "start", "finish", "duration"]
DATE_LABEL = {"start": "시작", "finish": "종료"}
UNIT_LABEL = {"week": "주", "month": "월"}
# 글 날짜의 뼈대: 수 둘·셋과 그 사이 구분 글자(- . / 년 월, 앞뒤 빈칸), 끝 글자(. 일). 뜻(연·월·일)은 date_shape 가 정한다.
_SHAPE = re.compile(r"(\d{1,4})(\s*(?:[-./]|년|월)\s*)(\d{1,2})(?:(\s*(?:[-./]|월)\s*)(\d{1,4}))?(\s*(?:\.|일))?", re.ASCII)
_NUMBER = re.compile(r"\d+(?:\.0+)?", re.ASCII)  # 기간 글의 수(뒷말은 그대로 둔다)


@dataclass(frozen=True)
class RawCell:
    kind: Literal["text", "number", "date", "formula", "other"]
    text: str  # 화면에 보일 글(수식 칸은 저장돼 있던 값)


@dataclass(frozen=True)
class SourceSheet:
    cells: dict[tuple[int, int], RawCell]  # (줄, 열) — 빈 칸은 없다
    merges: tuple[tuple[int, int, int, int], ...]  # (첫 행, 첫 열, 끝 행, 끝 열) 1부터
    width: int
    last_row: int
    merges_read: bool = True  # 병합을 읽었는가(큰 파일·차례 대기 초과·자식 실패면 False — 덧붙이지 않는다)
    rows_after: int = 0  # max_row 로 읽었을 때 그 아래에 있던 내용 줄 수(칸에는 넣지 않는다)


def _kind(cell) -> str:
    if cell.data_type == "f":
        return "formula"
    if cell.is_date:
        return "date"
    return {"n": "number", "s": "text"}.get(cell.data_type, "other")


def _kinds(path: Path, sheet: str | None, max_row: int | None = None) -> dict[tuple[int, int], str]:
    """칸의 종류(data_only=False 로 연다 — 수식 칸이 수식으로 보인다). 값이 없는 칸은 뺀다. max_row 아래는 훑지 않는다."""
    with path.open("rb") as f:
        wb = load_workbook(f, read_only=True, data_only=False)
        try:
            ws = wb[sheet or wb.sheetnames[0]]
            ws.reset_dimensions()
            return {(n, c): _kind(cell) for n, row in enumerate(ws.iter_rows(max_row=max_row), start=1)
                    for c, cell in enumerate(row, start=1) if cell.value is not None}
        finally:
            wb.close()


def read_source(path: Path, kind: Literal["sheet", "table"], sheet: str | None, max_row: int | None = None) -> SourceSheet:
    """원본 표 파일 → 칸(종류·보일 글)·병합. 엑셀은 두 번 연다: 보일 글·병합은 가져오기가 읽던 길(_xlsx —
    read_grid 와 같은 검사·병합 읽기), 칸의 종류는 수식이 보이게 따로. CSV 는 모든 칸이 글. 못 읽으면 ImportProblem.
    max_row 를 주면 그 줄까지만 칸에 넣는다(수식 칸의 종류도 그 줄까지만 훑는다) — 그 아래 내용 줄 수는 rows_after."""
    try:
        if kind == "table":
            lines, merges, read, kinds = _csv(path), (), True, {}
        else:
            _, _, lines, styles = _xlsx(path, sheet)
            merges, read, kinds = tuple(styles.get("merges", ())), "merges" in styles, _kinds(path, sheet, max_row)
    except extract.ExtractError as e:
        raise ImportProblem(e.reason) from None
    except ImportProblem:
        raise
    except Exception as exc:  # 받은 파일은 무엇이든 될 수 있다: 라이브러리 오류는 「손상」으로 본다
        logger.warning("원본 표를 읽지 못했습니다: kind=%s (%s)", kind, type(exc).__name__)
        raise ImportProblem(extract.BROKEN) from exc
    after = 0 if max_row is None else sum(1 for n, _ in lines if n > max_row)
    lines = lines if max_row is None else [(n, row) for n, row in lines if n <= max_row]
    texts = {(n, c): t for n, row in lines for c, t in enumerate(row, start=1) if t}
    cells = {k: RawCell(kinds.get(k, "text"), t) for k, t in texts.items()}
    cells.update({k: RawCell("formula", texts.get(k, "")) for k, v in kinds.items() if v == "formula"})
    cells = dict(sorted(cells.items()))
    return SourceSheet(cells, merges, max((c for _, c in cells), default=0), max((n for n, _ in cells), default=0), read,
                       after)


@dataclass(frozen=True)
class Edit:
    row: int
    col: int
    field: Field
    kind: Literal["change", "append", "formula", "kept"]
    old: str  # 원본의 글
    new: str  # 새 글(formula·kept 는 "")
    value: date | int | str | None  # 파일에 쓸 값(formula·kept 는 None)
    write: Literal["date", "number", "text"] | None
    activity_id: str
    note: str = ""
    hidden_year: int | None = None  # 연도 없는 꼴로 쓰는 칸인데 새 날짜의 해가 그 칸의 원래 해와 다르면 새 해(알림 줄로 묶는다)


@dataclass(frozen=True)
class EditList:
    sheet: str | None
    edits: tuple[Edit, ...]  # 줄·열 차례
    appended: tuple[tuple[int, str], ...]  # (줄, 작업 id)
    not_appended: tuple[str, ...]  # 작업 id
    missing: tuple[int, ...]  # 일정에서 찾지 못한 줄
    notes: tuple[str, ...]

    def counts(self) -> dict[str, int]:
        kinds = Counter(e.kind for e in self.edits)
        return {"changed": kinds["change"], "appended": len(self.appended), "missing": len(self.missing),
                "formula": kinds["formula"], "kept": kinds["kept"], "not_appended": len(self.not_appended)}

    def summary(self) -> str:
        c = self.counts()
        return (f"날짜·기간 칸 {c['changed']}개 바뀜 · 끝에 덧붙는 작업 {c['appended']}개 · "
                f"일정에서 찾지 못한 줄 {c['missing']}개")


class OriginalOptions(BaseModel):
    model_config = ConfigDict(extra="forbid")

    use_plan: bool = False  # 시작·종료를 계획(Plan) 값으로
    append: bool = True  # 일정에만 있는 작업을 표 아래에 덧붙인다


def edits_token(edits: EditList, file_name: str) -> str:
    """고칠 목록 전체 + 파일 이름의 sha256 앞 24자 — 미리보기 뒤 일정이 바뀌면 파일 요청 때 다시 만든 것과 달라진다."""
    whole = {"file_name": file_name, "sheet": edits.sheet, "appended": edits.appended,
             "not_appended": edits.not_appended, "missing": edits.missing, "notes": edits.notes,
             "edits": [[e.row, e.col, e.field, e.kind, e.old, e.new,
                        e.value.isoformat() if isinstance(e.value, date) else e.value, e.write, e.activity_id, e.note]
                       for e in edits.edits]}
    raw = json.dumps(whole, ensure_ascii=False, separators=(",", ":"), sort_keys=True)
    return hashlib.sha256(raw.encode()).hexdigest()[:24]


@dataclass(frozen=True)
class _Kept:
    note: str


def _in_unit(od: int | None, unit: str, per_week: int) -> int | _Kept | None:
    """근무일 → 원본 단위(주 = 주 근무일 수, 월 = MONTH_DAYS). 나누어떨어지지 않으면 _Kept."""
    if od is None or unit == "day":
        return od
    size = per_week if unit == "week" else MONTH_DAYS.get(per_week)
    if not size or od % size:
        return _Kept(KEPT.format(od, UNIT_LABEL[unit]))
    return od // size


def _wanted(a: ActivityView, opt: OriginalOptions, origin: Origin, per_week: int) -> dict[str, object]:
    """작업 하나의 새 값: 시작·종료(None = 건드리지 않음) · 기간(원본 단위 — _Kept 면 그대로 둠)."""
    start, finish = (a.plan_start, a.plan_finish) if opt.use_plan else (a.es, a.ef)
    od: int | None = a.od
    if origin.duration_unit == "day" and origin.layout.get("duration_basis") == "calendar":  # 기간 칸이 달력일인 표
        od = 0 if a.kind != "task" else (None if start is None or finish is None else (finish - start).days + 1)
    return {"id": a.id, "name": a.name, "start": start, "finish": finish,
            "duration": _in_unit(od, origin.duration_unit, per_week)}


def _read(text: str, field: str, order: str, unit: str) -> date | int | None:
    """원본 글 → 날짜·기간. 못 읽으면 None."""
    try:
        return day(text, order) if field in DATE_LABEL else duration(text, unit)
    except ValueError:
        return None


_SHORT_ORDERS = tuple(permutations(("Y2", "M", "D")))  # 두 자리 수 셋인 꼴의 가능한 차례(가져오기 검증도 연의 자리를 묻지 않는다)
_LOCALE_DOT = re.compile(r"\.\s")  # 「2027. 3. 2.」 꼴(점 뒤 빈칸)


def _skeleton(text: str) -> tuple[list[str], list[str]] | None:
    """글 → (수들, 칸 사이 글자와 끝 글자). 뼈대가 아니면 None."""
    m = _SHAPE.fullmatch(text.strip())
    if m is None:
        return None
    return [g for g in (m[1], m[3], m[5]) if g is not None], [g for g in (m[2], m[4]) if g is not None] + [m[6] or ""]


def _shape_key(nums: list[str], seps: list[str]) -> tuple:
    """「같은 꼴」의 열쇠: 구분 글자와 네 자리 수의 자리."""
    return tuple(seps), tuple(len(n) == 4 for n in nums)


def pad_hints(texts: list[str]) -> dict[tuple, bool | None]:
    """한 열의 글 칸들 → 꼴마다 0 채움(「03」 꼴만 있으면 True, 「3」 꼴만 있으면 False, 섞였거나 없으면 None).
    네 자리 연도가 아닌 수 칸을 본다(두 자리 연도 「0x」는 2000년대 첫 10년뿐이라 무시해도 된다)."""
    seen: dict[tuple, set[bool]] = {}
    for text in texts:
        if (sk := _skeleton(text)) is None:
            continue
        got = seen.setdefault(_shape_key(*sk), set())
        for n in sk[0]:
            if len(n) == 1:
                got.add(False)
            elif len(n) == 2 and n[0] == "0":
                got.add(True)
    return {k: next(iter(v)) if len(v) == 1 else None for k, v in seen.items()}


def _padded(parts: list[str], hint: bool | None, default: bool) -> list[bool]:
    """월·일 칸마다 0 채움: 「03」이면 채움, 「3」이면 안 채움, 두 자리 10 이상(모름)은 같은 칸의 다른 수 →
    같은 열의 같은 꼴(hint) → default 차례로 따른다 — 같은 날짜를 그리면 원래 글 그대로다."""
    known = [True if len(p) == 2 and p[0] == "0" else False if len(p) == 1 else None for p in parts]
    fallback = next((k for k in known if k is not None), default if hint is None else hint)
    return [fallback if k is None else k for k in known]


@dataclass(frozen=True)
class DateShape:
    """글 날짜의 꼴: 수 칸의 뜻(Y4·Y2·M·D)과 0 채움, 그 사이 글자. year 가 None 이면 연도 없는 꼴(M/D · M월 D일)."""

    roles: tuple[str, ...]
    pads: tuple[bool, ...]  # 칸마다 0 채움(연도 칸은 늘 자릿수대로)
    seps: tuple[str, ...]  # 칸 사이 글자(칸 수 - 1)와 끝 글자
    year: int | None
    month: int
    day: int

    def render(self, d: date) -> str:
        """d 를 이 꼴로 그린 글(연도 없는 꼴은 연도를 적지 않는다)."""
        nums = {"Y4": f"{d.year:04d}", "Y2": f"{d.year % 100:02d}",
                "M": f"{d.month:02d}" if self.pads[self.roles.index("M")] else str(d.month),
                "D": f"{d.day:02d}" if self.pads[self.roles.index("D")] else str(d.day)}
        return "".join(nums[r] + sep for r, sep in zip(self.roles, self.seps, strict=True))


def _value(roles: tuple[str, ...], nums: list[str], loose: bool = False) -> date | None:
    """그 차례로 읽은 날짜(연도 없는 꼴은 윤년 2000 — 2월 29일까지 받는다). 자릿수가 맞지 않거나 없는 날짜면 None.
    loose = 한 자리 수도 두 자리 연도로 본다(가져오기 검증은 「9」를 2009 로 받는다 — 차례가 갈리는지 셀 때만)."""
    if any((len(n) not in (1, 2) if loose and r == "Y2" else len(n) != {"Y4": 4, "Y2": 2}.get(r, len(n)))
           or (r in ("M", "D") and len(n) > 2) for r, n in zip(roles, nums, strict=True)):
        return None
    got = dict(zip(roles, (int(n) for n in nums), strict=True))
    try:
        return date(got["Y4"] if "Y4" in got else 2000 + got.get("Y2", 0), got["M"], got["D"])
    except ValueError:
        return None


def _short_roles(nums: list[str], order: str, near: date) -> tuple[str, ...] | None:
    """두 자리 수 셋(「03/10/27」·「27.03.10」·「27/02/01」): 먼저 표의 월·일 앞뒤(month_first — 가져오기 검증과 같은 뜻)로
    차례를 거르고, 남은 것 가운데 날짜로 성립하고 해가 새 날짜(near) 해와 1년 안인 것이 하나면 그것. 아니면 None(꼴 모름).
    셀 때는 한 자리 연도도 넣는다(가져오기가 받을 수 있는 뜻) — 그 하나가 두 자리 연도 차례일 때만 읽는다."""
    fit = [r for r in _SHORT_ORDERS if (r.index("M") < r.index("D")) == month_first(order)
           and (d := _value(r, nums, loose=True)) is not None and abs(d.year - near.year) <= 1]
    return fit[0] if len(fit) == 1 and _value(fit[0], nums) is not None else None


def _roles(nums: list[str], seps: list[str], order: str, near: date) -> tuple[str, ...] | None:
    """수 칸의 뜻. 「년 월」 글자가 있으면 그것을, 네 자리 수가 있으면 그 자리를, 연도 없는 꼴은 표의 날짜 차례(order)를,
    두 자리 수 셋은 새 날짜(near)에 맞는 차례 하나(_short_roles)를 따른다."""
    korean = any("월" in p or "년" in p for p in seps)
    if korean:
        if len(nums) == 2 and "월" in seps[0] and "일" in seps[1]:
            return ("M", "D")
        if len(nums) == 3 and "년" in seps[0] and "월" in seps[1] and "일" in seps[2]:
            return ("Y4" if len(nums[0]) == 4 else "Y2", "M", "D")
        return None
    if "일" in seps[-1]:
        return None
    if len(nums) == 2:
        return ("M", "D") if month_first(order) else ("D", "M")
    if len(nums[0]) == 4:
        return ("Y4", "M", "D")
    if len(nums[2]) == 4:
        return {"mdy": ("M", "D", "Y4"), "dmy": ("D", "M", "Y4")}.get(order)
    return _short_roles(nums, order, near)


def date_shape(text: str, order: str, near: date, hints: dict | None = None) -> DateShape | None:
    """글 날짜 → 꼴과 값(「3/6」 · 「27.03.10」 · 「2027. 3. 2.」 · 「3월 6일」 · 「2027년 3월 2일」 · 「03/02/2027」 …).
    near = 그 칸에 쓸 새 날짜(두 자리 연도 꼴의 차례를 가른다), hints = 그 열의 pad_hints. 꼴을 모르거나 없는 날짜면 None."""
    if (sk := _skeleton(text)) is None:
        return None
    nums, seps = sk
    roles = _roles(nums, seps, order, near)
    if roles is None or (got := _value(roles, nums)) is None:
        return None
    year = got.year if any(r[0] == "Y" for r in roles) else None
    korean = "월" in "".join(seps)
    default = not (year is None or korean or any(_LOCALE_DOT.match(p) for p in seps))  # 모를 때: 연도 없는 꼴·「년 월 일」·「2027. 3. 2.」는 안 채움
    pads = _padded([nums[roles.index("M")], nums[roles.index("D")]], (hints or {}).get(_shape_key(nums, seps)), default)
    return DateShape(roles, tuple(pads[0] if r == "M" else pads[1] if r == "D" else True for r in roles),
                     tuple(seps), year, got.month, got.day)


def _written(row: int, field: str, template: RawCell | None, new: object, order: str,
             unit: str, hints: dict) -> tuple[str, str, object, str]:
    """(쓰는 꼴, 새 글, 파일에 쓸 값, 알림) — 꼴은 template(바꿀 칸, 덧붙이면 마지막 자료 줄의 같은 열)을 따른다."""
    kind = template.kind if template else None
    if field in DATE_LABEL:
        if kind in ("date", "formula"):
            return "date", new.isoformat(), new, ""
        shape = date_shape(template.text, order, new, hints) if kind == "text" else None
        if shape is not None:
            shaped = shape.render(new)
            return "text", shaped, shaped, ""
        iso = new.isoformat()
        return "text", iso, iso, ISO_NOTE.format(row, DATE_LABEL[field])
    if field == "duration":
        if kind == "text" and _read(template.text, field, order, unit) is not None:  # 읽히는 글일 때만 수를 바꾼다
            m = _NUMBER.search(template.text)
            got = f"{template.text[:m.start()]}{new}{template.text[m.end():]}"
            return "text", got, got, ""
        return "number", str(new), new, ""
    if field == "id" and kind == "number" and str(new).isascii() and str(new).isdigit():
        return "number", str(new), int(str(new)), ""
    clean = ILLEGAL_CHARACTERS_RE.sub("", str(new))  # xlsx 에 쓸 수 없는 제어 글자는 뺀다(미리보기와 파일이 같은 값)
    return "text", clean, clean, ""


def _year_of(shape: DateShape, span: tuple[date, date] | None) -> int | None:
    """연도 없는 칸이 원래 뜻한 해: 표에서 연도까지 읽히는 날짜의 범위 ± CELL_SLACK_DAYS 안에 그 월·일이 드는 해가 하나뿐이면
    그 해(가져오기가 그 칸의 해석을 받아 준 범위와 같은 뜻). 범위가 없거나 드는 해가 둘 이상이면 None(모름 — 다른 해로 본다)."""
    if span is None:
        return None
    first, last = span[0] - timedelta(days=CELL_SLACK_DAYS), span[1] + timedelta(days=CELL_SLACK_DAYS)
    fit = []
    for year in range(first.year, last.year + 1):
        try:
            d = date(year, shape.month, shape.day)
        except ValueError:  # 2월 29일
            continue
        if first <= d <= last:
            fit.append(year)
    return fit[0] if len(fit) == 1 else None


def _original_year(shape: DateShape, field: str, span: tuple[date, date] | None, other: date | None) -> int | None:
    """연도 없는 칸의 원래 해: 표의 날짜 범위로 하나뿐이면 그 해(_year_of), 아니면 같은 줄의 연도 있는 다른 날짜 칸(other — 시작이면 종료,
    종료면 시작)에 가장 가까운 해(시작 ≤ 종료가 되는 것). 그래도 모르면 None."""
    if (year := _year_of(shape, span)) is not None or other is None:
        return year
    fit = []
    for y in (other.year - 1, other.year, other.year + 1):
        try:
            d = date(y, shape.month, shape.day)
        except ValueError:  # 2월 29일
            continue
        if (d <= other) if field == "start" else (d >= other):
            fit.append((abs((d - other).days), y))
    return min(fit)[1] if fit else None


def _hidden_year(raw: RawCell | None, field: str, new: object, order: str, hints: dict,
                 span: tuple[date, date] | None, other: date | None = None) -> int | None:
    """raw 가 연도 없는 꼴의 글 날짜이고 그 칸의 원래 해(_original_year)를 알며 새 날짜의 해와 다르면 새 해. 아니면 None
    (원래 해를 모르면 「다른 해」로 보지 않는다)."""
    if field not in DATE_LABEL or raw is None or raw.kind != "text":
        return None
    shape = date_shape(raw.text, order, new, hints)
    if shape is None or shape.year is not None:
        return None
    was = _original_year(shape, field, span, other)
    return new.year if was is not None and was != new.year else None


def _other_day(source: SourceSheet, origin: Origin, row: int, field: str) -> date | None:
    """같은 줄의 다른 날짜 칸(시작이면 종료, 종료면 시작)이 연도까지 읽히면 그 날짜."""
    twin = {"start": "finish", "finish": "start"}.get(field)
    col = origin.columns.get(twin) if twin else None
    cell = source.cells.get((row, col)) if col else None
    got = _read(cell.text, twin, origin.layout.get("date_order", "ymd"), "day") if cell else None
    return got if isinstance(got, date) else None


def _unchanged(raw: RawCell | None, field: str, new: object, order: str, unit: str, hints: dict,
               span: tuple[date, date] | None = None, other: date | None = None) -> bool:
    """원본 칸이 이미 새 값인가. 꼴을 읽은 글 날짜는 「새 날짜를 그 꼴로 그린 글 == 원래 글」 — 연도 없는 꼴은 해까지 같을 때만
    (그 칸의 원래 해는 표의 날짜 범위 span 으로 정한다 — 모르면 바뀐 것으로 본다)."""
    if raw is None:
        return False
    if field in DATE_LABEL and raw.kind == "text" and (shape := date_shape(raw.text, order, new, hints)) is not None:
        return shape.render(new) == raw.text.strip() and _hidden_year(raw, field, new, order, hints, span, other) is None
    return _read(raw.text, field, order, unit) == new


def _table_span(source: SourceSheet, origin: Origin) -> tuple[date, date] | None:
    """원본의 시작·종료 열에서 연도까지 읽히는 날짜(날짜 칸·연도 있는 글)의 범위. 없으면 None."""
    order = origin.layout.get("date_order", "ymd")
    cols = {col: f for f in DATE_LABEL if (col := origin.columns.get(f)) is not None}
    got = [d for (_, k), c in source.cells.items() if k in cols and c.kind in ("date", "text")
           and isinstance(d := _read(c.text, cols[k], order, "day"), date)]
    return (min(got), max(got)) if got else None


def _row_edits(row: int, a: ActivityView, values: dict, origin: Origin, source: SourceSheet,
               pads: dict[int, dict], span: tuple[date, date] | None = None) -> list[Edit]:
    """연결된 줄 하나의 시작·종료·기간 칸. 수식 칸은 그 줄에 바뀌는 칸이 있거나 저장된 값이 새 값과 다를 때만 알린다."""
    order, unit = origin.layout.get("date_order", "ymd"), origin.duration_unit
    out: list[Edit] = []
    formulas: list[tuple[Edit, bool]] = []  # (수식 칸, 저장된 값이 새 값과 다름)
    for field in ("start", "finish", "duration"):
        col, new = origin.columns.get(field), values[field]
        if col is None or new is None:
            continue
        raw = source.cells.get((row, col))
        old = raw.text if raw else ""
        other = _other_day(source, origin, row, field)  # 연도 없는 칸의 원래 해를 표 범위로 모를 때
        if raw and raw.kind == "formula":
            got = None if isinstance(new, _Kept) else _read(old, field, order, unit)
            formulas.append((Edit(row, col, field, "formula", old, "", None, None, a.id, FORMULA), got not in (None, new)))
        elif field == "duration" and raw and raw.kind == "text" and _read(old, field, order, unit) is None:
            out.append(Edit(row, col, field, "kept", old, "", None, None, a.id, DURATION_KEPT.format(old)))
        elif isinstance(new, _Kept):
            out.append(Edit(row, col, field, "kept", old, "", None, None, a.id, new.note))
        elif not _unchanged(raw, field, new, order, unit, pads.get(col, {}), span, other):
            write, text, value, note = _written(row, field, raw, new, order, unit, pads.get(col, {}))
            if (year := _hidden_year(raw, field, new, order, pads.get(col, {}), span, other)) is not None:
                same = text == old.strip()  # 해만 바뀐 칸: 글이 그대로라 적지 않는다(목록·알림에는 든다)
                write, value, note = (None, None, YEAR_CHANGED.format(year)) if same else (write, value,
                                                                                         YEAR_HIDDEN.format(year))
            out.append(Edit(row, col, field, "change", old, text, value, write, a.id, note, year))
    return out + [f for f, differs in formulas if out or differs]


def _free(source: SourceSheet, rows: range) -> bool:
    """rows 가 모두 칸이 없고 병합에도 걸리지 않는 줄인가."""
    taken = {n for n, _ in source.cells}
    return not any(r in taken or any(r1 <= r <= r2 for r1, _, r2, _ in source.merges) for r in rows)


def _appended(row: int, a: ActivityView, values: dict, origin: Origin, source: SourceSheet,
              pads: dict[int, dict], span: tuple[date, date] | None = None) -> list[Edit]:
    """덧붙이는 줄 하나: id(칸이 있으면) · 이름 · 시작 · 종료 · 기간 — 꼴은 마지막 자료 줄의 같은 열을 따른다."""
    order = origin.layout.get("date_order", "ymd")
    out = []
    for field in ("id", "name", "start", "finish", "duration"):
        col, new = origin.columns.get(field), values[field]
        if col is None or new is None:
            continue
        if isinstance(new, _Kept):
            out.append(Edit(row, col, field, "kept", "", "", None, None, a.id, new.note))
            continue
        template = source.cells.get((origin.last_line, col))
        write, text, value, note = _written(row, field, template, new, order, origin.duration_unit, pads.get(col, {}))
        year = _hidden_year(template, field, new, order, pads.get(col, {}), span,  # 그 꼴을 빌린 칸의 해와 견준다
                            _other_day(source, origin, origin.last_line, field))
        out.append(Edit(row, col, field, "append", "", text, value, write, a.id,
                        note if year is None else YEAR_HIDDEN.format(year), year))
    return out


def year_notes(edits) -> list[str]:
    """연도 없는 꼴의 해가 드러나지 않는 칸(바꾸는·덧붙이는 칸만)의 알림 — 같은 해끼리 한 줄."""
    years: dict[int, list[str]] = {}
    for e in edits:
        if e.hidden_year is not None and e.kind in ("change", "append"):
            years.setdefault(e.hidden_year, []).append(f"{e.row}행 {DATE_LABEL[e.field]}")
    return [YEAR_NOTE.format(" · ".join(cells), year) for year, cells in sorted(years.items())]


def build_edits(view: ScheduleView, origin: Origin, source: SourceSheet, opt: OriginalOptions) -> EditList:
    """지금 일정(view)과 원본(source)을 견준 고칠 목록. 연결된 줄 = origin.lines 의 작업 가운데 view 에 있는 것."""
    acts = {a.id: a for a in view.activities}
    per_week = origin.days_per_week or view.calendar.days_per_week
    pads = {col: pad_hints([c.text for (_, k), c in source.cells.items() if k == col and c.kind == "text"])
            for f in DATE_LABEL if (col := origin.columns.get(f)) is not None}  # 날짜 열마다 같은 꼴의 0 채움
    span = _table_span(source, origin)
    edits: list[Edit] = []
    for aid, row in sorted(origin.lines.items(), key=lambda kv: kv[1]):
        if (a := acts.get(aid)) is not None:
            edits += _row_edits(row, a, _wanted(a, opt, origin, per_week), origin, source, pads, span)
    added = [a for a in view.activities if a.id not in origin.lines]
    appended: list[tuple[int, str]] = []
    not_appended: tuple[str, ...] = ()
    merges_unread = bool(added) and opt.append and not source.merges_read
    if added and opt.append:
        rows = range(origin.last_line + 1, origin.last_line + 1 + len(added))
        if source.merges_read and _free(source, rows):
            for r, a in zip(rows, added, strict=True):
                appended.append((r, a.id))
                edits += _appended(r, a, _wanted(a, opt, origin, per_week), origin, source, pads, span)
        else:
            not_appended = tuple(a.id for a in added)
    edits.sort(key=lambda e: (e.row, e.col))
    notes = [e.note for e in edits if e.note and e.kind in ("change", "append") and e.hidden_year is None]  # ISO_NOTE
    notes += year_notes(edits)
    if any(e.kind == "formula" for e in edits):
        notes.append(FORMULA_HINT)
    if not_appended:
        notes.append((MERGES_UNREAD if merges_unread else NOT_APPENDED).format(len(not_appended)))
    if origin.layout.get("timeline"):
        notes.append(BARS_KEPT)
    missing = tuple(sorted(row for aid, row in origin.lines.items() if aid not in acts))
    return EditList(origin.sheet, tuple(edits), tuple(appended), not_appended, missing, tuple(notes))
