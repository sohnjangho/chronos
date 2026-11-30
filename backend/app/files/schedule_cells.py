"""못 읽은 칸의 LLM 해석(F1): 코드가 못 읽어 비운 날짜·기간 칸(ImportedRows.unread)만 모아 LLM 에 한 번 묻고, 답은 코드가
검증해 통과한 칸만 쓴다(출처 「LLM 해석」 — ImportedRow.interpreted · ImportedRows.solved).

- 요청 글(cells_request)은 모두 자료 블록 안: 파일 이름·표 위 줄·코드가 읽은 날짜 범위·기간 단위·칸마다 한 줄(행 번호 |
  칸 | 칸 글 | 같은 줄의 이름과 다른 칸 | 같은 열의 앞·뒤 읽힌 값). 칸 글이 지시처럼 보여도 자료다.
- 검증(apply_cells — LLM 없음, 같은 입력 = 같은 결과): 받은 칸에 대한 답만 · 날짜는 실제 날짜(1900~2199)이고 월·일(칸에
  날짜 조각이 셋 이상이면 연도도)이 칸 글의 숫자 — 영어 월 이름(Jan~December)·「N월」이 있으면 그 달이 월의 출처 · 코드가 읽은
  날짜 범위 ± CELL_SLACK_DAYS 안(읽은 날짜가 없으면 연도가 칸 글에 있는 답만) · 같은 줄 시작 ≤ 종료 · 기간은 칸 글의 수이고
  0~MAX_OD. 어긴 칸은 비운 채(Unread·알림 그대로).
- 부르기(interpret): 못 읽은 칸이 없으면 부르지 않는다. 실패·빈 답·잘린 답은 예외 없이 CELLS_FAILED 알림만.
"""

import re
from collections import Counter
from dataclasses import replace
from datetime import date, timedelta

from app.agent.generation_steps import PROMPTS, strict_object
from app.files.schedule_import import (
    GRID_CELL,
    GRID_COLS,
    GRID_FILE_NAME,
    LABELS,
    MAX_OD,
    UNIT_WORD,
    Grid,
    ImportedRow,
    ImportedRows,
    Solved,
    Unread,
    data_block,
    note_value,
)
from app.llm.client import LlmClient, LlmFailed

CELLS_LIMIT, CELLS_TIMEOUT_S, CELLS_MAX_TOKENS, CELL_SLACK_DAYS, TOP_LINES, NEIGHBOURS = 200, 45, 8000, 92, 10, 2
CELLS_FAILED = "읽지 못한 칸의 LLM 해석을 받지 못했습니다 — 비운 채 가져옵니다."
CELLS_CUT = "읽지 못한 칸이 {}개로 많아 앞 {}개만 LLM 이 해석했습니다 — 나머지는 비웠습니다."
CELLS_SCHEMA = strict_object({"cells": {"type": "array", "items": strict_object({
    "line": {"type": "integer"}, "field": {"type": "string", "enum": ["start", "finish", "od"]},
    "value": {"type": ["string", "null"]}})}})
CELLS_ASK = "아래 자료의 「못 읽은 칸」마다 칸 글이 뜻하는 값을 답한다."
FIELD_LABEL = {"start": LABELS["start_col"], "finish": LABELS["finish_col"], "od": LABELS["duration_col"]}
FIELDS = ("od", "start", "finish")  # 줄 안의 칸 차례(convert 가 읽는 차례)
_NUMBER = re.compile(r"\d{1,9}", re.ASCII)  # 칸 글의 숫자 덩어리(아주 긴 수는 쪼개 읽는다 — int 로 바꿀 수 있게)
_ISO = re.compile(r"(\d{4})-(\d{2})-(\d{2})", re.ASCII)
_WHOLE = re.compile(r"\d{1,5}", re.ASCII)  # 기간 답: 숫자만으로 된 글
_MONTH_NAME = re.compile(r"(?<![A-Za-z])(jan(?:uary)?|feb(?:ruary)?|mar(?:ch)?|apr(?:il)?|may|june?|july?|aug(?:ust)?|"
                         r"sep(?:t(?:ember)?)?|oct(?:ober)?|nov(?:ember)?|dec(?:ember)?)(?![A-Za-z])", re.IGNORECASE)
_MONTH_KO = re.compile(r"(\d{1,2})\s*월", re.ASCII)
_MONTHS = {m: k for k, m in enumerate(("jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec"),
                                      start=1)}


def top_lines(grid: Grid, data_start: int) -> list[str]:
    """자료 시작 앞 줄(제목·머리) 가운데 앞 TOP_LINES 줄 — 「행 번호 | 칸 | 칸」(줄마다 GRID_COLS 칸, 칸은 GRID_CELL 자)."""
    return [f"{n} | " + " | ".join(note_value(c, GRID_CELL) for c in cells[:GRID_COLS])
            for n, cells in grid.lines if n < data_start][:TOP_LINES]


def _text(value: date | int) -> str:
    return value.isoformat() if isinstance(value, date) else str(value)


def _read_dates(rows: ImportedRows) -> list[date]:
    """코드가 읽은 시작·종료 날짜(LLM 이 해석한 칸은 빼고)."""
    return [d for r in rows.rows for f in ("start", "finish") if f not in r.interpreted and (d := getattr(r, f))]


def _shown(r: ImportedRow, field: str, lost: dict[tuple[int, str], Unread]) -> str:
    """같은 줄의 다른 칸: 못 읽은 칸은 그 글, 읽은 값은 ISO·수, 빈 칸은 「빈 칸」."""
    if (u := lost.get((r.line, field))) is not None:
        return f"'{note_value(u.text, GRID_CELL)}'(못 읽음)"
    value = getattr(r, field)
    return "빈 칸" if value is None else _text(value)


def _neighbours(rows: list[ImportedRow], at: int, field: str) -> tuple[str, str]:
    """같은 열의 앞·뒤로 가장 가까운 읽힌 값 NEIGHBOURS 개씩(「8행 2027-03-02」), 없으면 「없음」."""
    def read(r: ImportedRow) -> str | None:
        value = getattr(r, field)
        if value is None or field in r.interpreted:
            return None
        return f"{r.line}행 {_text(value)}"
    before = [s for r in reversed(rows[:at]) if (s := read(r))][:NEIGHBOURS][::-1]
    after = [s for r in rows[at + 1:] if (s := read(r))][:NEIGHBOURS]
    return ", ".join(before) or "없음", ", ".join(after) or "없음"


def cells_request(rows: ImportedRows, top: list[str]) -> str:
    """data_block 으로 감싼 요청 글(앞 CELLS_LIMIT 칸): 파일 이름 · 표 위 줄 · 코드가 읽은 날짜의 범위 · 기간 단위 · 칸마다
    한 줄(행 번호 | 칸 | 칸 글 | 같은 줄 | 같은 열의 앞 값 | 뒤 값)."""
    dates, order = _read_dates(rows), list(rows.rows)
    at = {r.line: k for k, r in enumerate(order)}
    lost = {(u.line, u.field): u for u in rows.unread}
    unit = {"day": "일", **UNIT_WORD}[rows.duration_unit]
    basis = "달력일(휴일 포함)" if rows.duration_basis == "calendar" else "근무일"
    out = [f"파일: {note_value(rows.title, GRID_FILE_NAME)}", "표 위 줄(행 번호 | 칸 | 칸):", *(top or ["없음"]),
           f"코드가 읽은 날짜의 범위: {min(dates).isoformat()} ~ {max(dates).isoformat()}" if dates
           else "코드가 읽은 날짜의 범위: 없음",
           f"기간 단위: {unit}" + (f" · {basis}" if rows.duration_unit == "day" else ""),
           "못 읽은 칸(행 번호 | 칸 | 칸 글 | 같은 줄 | 같은 열의 앞 값 | 같은 열의 뒤 값):"]
    for u in rows.unread[:CELLS_LIMIT]:
        r = order[at[u.line]]
        same = " · ".join([f"이름 {note_value(r.name, GRID_CELL)}",
                           *(f"{FIELD_LABEL[f]} {_shown(r, f, lost)}" for f in FIELDS if f != u.field)])
        before, after = _neighbours(order, at[u.line], u.field)
        out.append(f"{u.line} | {u.field} | {note_value(u.text, GRID_CELL)} | {same} | 앞 {before} | 뒤 {after}")
    return f"{CELLS_ASK}\n{data_block('\n'.join(out))}"


def _numbers(text: str) -> Counter:
    return Counter(int(n) for n in _NUMBER.findall(text))


def _take(tokens: Counter, *candidates: int) -> bool:
    """candidates 가운데 tokens 에 있는 첫 수를 하나 쓴다(같은 숫자 덩어리를 두 번 쓰지 않는다)."""
    for c in candidates:
        if tokens[c] > 0:
            tokens[c] -= 1
            return True
    return False


def _day_answer(text: str, value: object, span: tuple[date, date] | None) -> date | None:
    """날짜 답 검증: YYYY-MM-DD 실제 날짜(1900~2199) · 월(월 이름이 있으면 그 달)·일이 칸 글의 숫자 · 날짜 조각이 셋 이상이면
    연도(연도 또는 연도 % 100)도 · 읽은 날짜 범위 ± CELL_SLACK_DAYS 안(범위가 없으면 연도가 칸 글에 있어야). 아니면 None."""
    m = _ISO.fullmatch(value) if isinstance(value, str) else None
    if m is None:
        return None
    try:
        got = date(int(m[1]), int(m[2]), int(m[3]))
    except ValueError:
        return None
    tokens = _numbers(text)
    named = {_MONTHS[w[:3].lower()] for w in _MONTH_NAME.findall(text)}
    korean = {int(n) for n in _MONTH_KO.findall(text)}
    parts = sum(tokens.values()) + bool(named)  # 날짜 조각 수(영어 월 이름은 숫자가 아닌 조각 하나)
    if named or korean:
        if got.month not in named | korean or (got.month not in named and not _take(tokens, got.month)):
            return None
    elif not _take(tokens, got.month):
        return None
    if not 1900 <= got.year <= 2199 or not _take(tokens, got.day):
        return None
    with_year = parts >= 3
    if with_year and not _take(tokens, got.year, got.year % 100):
        return None
    if span is None:
        return got if with_year else None
    first, last = span
    return got if first - timedelta(days=CELL_SLACK_DAYS) <= got <= last + timedelta(days=CELL_SLACK_DAYS) else None


def _od_answer(text: str, value: object) -> int | None:
    """기간 답 검증: 숫자만으로 된 글 · 0~MAX_OD · 그 수가 칸 글의 숫자. 아니면 None."""
    if not isinstance(value, str) or not _WHOLE.fullmatch(value):
        return None
    n = int(value)
    return n if n <= MAX_OD and _numbers(text)[n] > 0 else None


def apply_cells(rows: ImportedRows, answers: object) -> ImportedRows:
    """답 [{line, field, value}] 을 검증해 통과한 칸만 넣는다(LLM 없음 · 같은 입력 = 같은 결과). 통과한 칸: 행의 값을 넣고
    interpreted 에 칸 이름, unread 에서 빼고 그 note 줄을 notes 에서 빼고 solved 에 더한다(파일 차례). 넣은 뒤 그 줄의
    시작 > 종료면 그 줄에서 이번에 해석한 칸을 모두 버린다."""
    lost = {(u.line, u.field): u for u in rows.unread}
    first: dict[tuple[int, str], object] = {}
    for a in answers if isinstance(answers, list) else []:
        if not isinstance(a, dict) or type(a.get("line")) is not int:
            continue
        key = (a["line"], a.get("field"))
        if key in lost and key not in first:  # 코드가 읽은 칸·없는 줄은 버린다 · 같은 칸의 답이 둘이면 첫 답
            first[key] = a.get("value")
    dates = _read_dates(rows)
    span = (min(dates), max(dates)) if dates else None
    good: dict[tuple[int, str], date | int] = {}
    for key, value in first.items():
        text = lost[key].text
        got = _od_answer(text, value) if key[1] == "od" else _day_answer(text, value, span)
        if got is not None:
            good[key] = got
    out = []
    for r in rows.rows:
        mine = [f for f in FIELDS if (r.line, f) in good]
        if not mine:
            out.append(r)
            continue
        filled = replace(r, **{f: good[(r.line, f)] for f in mine})
        if filled.start and filled.finish and filled.start > filled.finish:
            for f in mine:
                del good[(r.line, f)]
            out.append(r)
            continue
        out.append(replace(filled, interpreted=(*r.interpreted,
                                                *(u.field for u in rows.unread if u.line == r.line and u.field in mine))))
    done = [u for u in rows.unread if (u.line, u.field) in good]
    notes = list(rows.notes)
    for u in done:
        if u.note in notes:
            notes.remove(u.note)
    solved = tuple(Solved(u.line, u.field, u.text, _text(good[(u.line, u.field)])) for u in done)
    return replace(rows, rows=tuple(out), notes=tuple(notes), solved=rows.solved + solved,
                   unread=tuple(u for u in rows.unread if (u.line, u.field) not in good))


def solved_lines(rows: ImportedRows) -> list[str]:
    """해석한 칸마다 한 줄: 「9행 종료일 '27.03.10' → 2027-03-10」 · 기간은 「… → 5일」(칸 글은 note_value)."""
    unit = {"day": "일", **UNIT_WORD}[rows.duration_unit]
    return [f"{c.line}행 {FIELD_LABEL[c.field]} '{note_value(c.text)}' → {c.value}{unit if c.field == 'od' else ''}"
            for c in rows.solved]


async def interpret(llm: LlmClient, rows: ImportedRows, top: list[str], *, chat_session_id: int | None) -> ImportedRows:
    """못 읽은 칸을 LLM 에 한 번 묻고(앞 CELLS_LIMIT 칸 — 답도 그 칸만 받는다) 검증해 넣는다. 못 읽은 칸이 없으면 부르지
    않고 그대로. 부르기 실패·JSON 객체가 아닌 답·잘린 답이면 notes 에 CELLS_FAILED 를 더해 돌려준다(예외를 올리지 않는다)."""
    if not rows.unread:
        return rows
    system = (PROMPTS / "import_cells.md").read_text(encoding="utf-8")
    messages = [{"role": "system", "content": system}, {"role": "user", "content": cells_request(rows, top)}]
    try:
        reply = await llm.chat("normal", messages, json_schema=CELLS_SCHEMA, max_tokens=CELLS_MAX_TOKENS,
                               timeout_s=CELLS_TIMEOUT_S, chat_session_id=chat_session_id)
    except LlmFailed:
        return replace(rows, notes=(*rows.notes, CELLS_FAILED))
    if not isinstance(reply.parsed, dict) or reply.finish_reason == "length":
        return replace(rows, notes=(*rows.notes, CELLS_FAILED))
    asked = {(u.line, u.field) for u in rows.unread[:CELLS_LIMIT]}
    cells = reply.parsed.get("cells")
    got = apply_cells(rows, [a for a in cells if isinstance(a, dict) and type(a.get("line")) is int
                             and (a["line"], a.get("field")) in asked] if isinstance(cells, list) else [])
    if len(rows.unread) > CELLS_LIMIT:
        got = replace(got, notes=(*got.notes, CELLS_CUT.format(len(rows.unread), CELLS_LIMIT)))
    return got
