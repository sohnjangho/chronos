"""판독 길(설계 2): 공정표 사진·PDF 를 LLM 이 행으로 읽고(판독), 코드가 그 답을 검사해 가져온 행(ImportedRows)으로 만든다.

- 사진: 「그림 읽기」(vision) 배정에 그림 한 장을 대화 첨부와 같은 조각(image_turn.image_part — 크기·원본 검사도 그것)으로
  보낸다. 그림 조각이 되지 않으면(크거나 원본 없음) 부르지 않는다.
- PDF: files.extract 가 뽑은 글을 쪽마다 [n쪽] 머리를 달아 한 번에 「긴 문서」(longdoc) 배정으로 보낸다(자료 블록으로
  감싼다). 스캔본(글 없음)은 부르지 않고 사진으로 안내한다 — 쪽을 그림으로 바꾸려면 새 라이브러리가 든다.
- 답은 믿지 않는다(파일 내용이자 모델 출력): 날짜 꼴·범위, 종료 ≥ 시작, 기간 범위, 선행이 가리키는 id, 고리, 이름 빈 줄,
  READ_LIMIT 줄을 코드가 본다. 어긴 칸만 비우고 notes 에 「k번째 줄」로 남긴다(k = 답의 차례 = ImportedRow.line).
  못 읽은 시작·종료·기간 답은 unread 에도 남긴다(해석은 부르지 않는다 — 대조 수에만 쓴다).
- 모든 행은 출처 「판독」(read_by "llm")이다. 날짜를 약속(제약)으로 보지는 않지만(snet·fnlt false), 선행 없는 날짜 작업의
  시작은 표 파일과 같은 규칙으로 고정한다(settle — 가져온 직후의 날짜가 판독한 날짜와 같게).
- LLM 이 쓴 글(까닭·메모·알림에 넣는 값)은 한 줄로 접고 길이를 줄인다. 파일의 종류(그림인가 PDF 인가)는 부르는 도구가 가른다.
"""

import asyncio
import re
from dataclasses import dataclass, replace
from datetime import date

from app.agent import image_turn
from app.agent.generation_steps import HARD_TIMEOUT_S, PROMPTS, strict_object
from app.files import extract
from app.files.schedule_import import (
    GROUP_NAME,
    ID_LIMIT,
    MAX_OD,
    NAME_LIMIT,
    ROOT,
    UNREAD,
    Field3,
    ImportedRow,
    ImportedRows,
    ImportProblem,
    Unread,
    _cycle,
    _wbs_nodes,
    data_block,
    predecessors,
)
from app.llm.client import LlmClient
from app.store import files
from app.store.tables import FileRow

READ_LIMIT, READ_MAX_TOKENS, PDF_TEXT_LIMIT = 150, 16000, 60_000
TOO_MANY_READ = "판독한 작업이 150개를 넘습니다. 표 파일(xlsx·csv)로 올려 주세요."
CUT_READ = "끝까지 읽지 못했습니다(답이 길이 제한에 걸림). 표 파일(xlsx·csv)로 올려 주세요."
SCANNED_GUIDE = "스캔한 PDF 라 글을 읽을 수 없습니다. 공정표가 있는 쪽을 사진(png·jpg)으로 찍어 올려 주세요."
PDF_TOO_LONG = "PDF 의 글이 너무 깁니다. 공정표가 있는 쪽만 남겨 올려 주세요."
PICTURE_UNSENT = "그림을 읽을 수 없습니다(크기가 크거나 원본이 없습니다). 줄여서 다시 올려 주세요."
NO_NAME = "이름 없는 줄"  # skipped 의 까닭
NO_ROWS = "가져올 행이 없습니다."
PICTURE_METHOD, PDF_METHOD = "사진에서 읽음", "PDF 에서 읽음"  # 카드는 이 글 앞에 「판독」 배지를 붙인다
READ_ROOT = "판독한 일정"  # WBS 가 없는 줄이 들어가는 맨 위 묶음의 이름(표 파일은 파일 이름 — 판독은 그림 파일 이름이 뜻이 없다)
PICTURE_ASK = "붙인 그림의 공정표를 행 목록으로 옮겨 적는다."
PDF_ASK = "PDF 에서 뽑은 글(쪽마다 [n쪽])의 공정표를 행 목록으로 옮겨 적는다."
NOTES_KEPT, NOTE_CHARS = 10, 200  # LLM 의 notes 에서 잇는 수 · 한 줄 글자 수(reason 도)
MEMO = "판독 메모: "  # LLM 의 notes 를 알림에 실을 때의 머리말(도구 결과에는 이 줄을 더 줄여 싣는다 — schedule.import)
PAGES_NOTE = "PDF {}쪽 가운데 앞 {}쪽만 읽었습니다."  # 쪽 한도(extract.MAX_PAGES)를 넘는 PDF
SHOWN = 30  # 알림에 적는 이름·값의 글자 수(넘으면 「…」)
_ISO_DAY = re.compile(r"(\d{4})-(\d{2})-(\d{2})", re.ASCII)

_NULL_STR = {"type": ["string", "null"]}
READ_SCHEMA = strict_object({
    "duration_basis": {"type": "string", "enum": ["work", "calendar"]},
    "is_schedule": {"type": "boolean"}, "reason": {"type": "string"},
    "notes": {"type": "array", "items": {"type": "string"}},
    "rows": {"type": "array", "items": strict_object({
        "id": _NULL_STR, "name": {"type": "string"}, "wbs": _NULL_STR, "duration_days": {"type": ["integer", "null"]},
        "start": _NULL_STR, "finish": _NULL_STR, "preds": _NULL_STR, "unreadable": {"type": "boolean"},
    })},
})


@dataclass(frozen=True)
class Reading:
    is_schedule: bool
    reason: str
    rows: ImportedRows | None  # 공정표가 아니면 None


def _one_line(text: str) -> str:
    """줄바꿈·겹친 빈칸을 한 칸으로 접는다(표 파일의 칸 글과 같게)."""
    return " ".join(text.split())


def _short(text: str, limit: int = SHOWN) -> str:
    text = _one_line(text)
    return text if len(text) <= limit else text[:limit] + "…"


def _iso(value: object) -> date | None:
    """YYYY-MM-DD 이고 실제 날짜이며 1900~2199 면 date, 아니면 None."""
    m = _ISO_DAY.fullmatch(value.strip()) if isinstance(value, str) else None
    if m is None:
        return None
    try:
        got = date(int(m[1]), int(m[2]), int(m[3]))
    except ValueError:
        return None
    return got if 1900 <= got.year <= 2199 else None


def _day(value: object, k: int, label: str, notes: list[str]) -> date | None:
    """날짜 칸: null·빈 글이면 None, 읽지 못하면 비우고 알림."""
    if value is None or value == "":
        return None
    if (got := _iso(value)) is None:
        notes.append(f"{k}번째 줄 {label} '{_short(str(value))}' — 읽지 못해 비웠습니다")
    return got


def _od(value: object, k: int, notes: list[str]) -> int | None:
    """기간 칸: 0~MAX_OD 정수(근무일). null 이면 None, 그 밖은 비우고 알림."""
    if value is None:
        return None
    if isinstance(value, int) and not isinstance(value, bool) and 0 <= value <= MAX_OD:
        return value
    notes.append(f"{k}번째 줄 기간 '{_short(str(value))}' — 읽지 못해 비웠습니다")
    return None


def _noted(read, value: object, k: int, label: str, notes: list[str], field: Field3, unread: list[Unread]):
    """read(_day·_od)로 칸 하나를 읽는다 — 읽지 못해 알림을 남겼으면 Unread(line=k, 칸 글, 그 알림 줄)도 남긴다."""
    before = len(notes)
    got = read(value, k, label, notes)
    if len(notes) > before:
        unread.append(Unread(k, field, str(value), notes[-1]))
    return got


def _preds(value: object, k: int, ids: set[str], notes: list[str]) -> tuple[dict, ...] | None:
    """선행 칸: null 이면 None(모름 — 추정 길), 읽으면 그 목록, 읽지 못하면 ()(선행 없음)과 알림."""
    if value is None:
        return None
    if not isinstance(value, str):
        notes.append(f"{k}번째 줄 선행: 선행 형식이 맞지 않습니다: {_short(str(value))} — 비웠습니다")
        return ()
    try:
        return tuple(predecessors(value, ids))
    except ValueError as e:  # 글은 「까닭: 읽은 값」 — 값(LLM 이 쓴 글)만 줄인다
        why, _, raw = str(e).partition(": ")
        notes.append(f"{k}번째 줄 선행: {why}: {_short(raw)} — 비웠습니다")
        return ()


def _ids(kept: list[tuple[int, dict]], notes: list[str]) -> list[str]:
    """줄마다 id: 답의 id(앞뒤 빈칸 뺌, ID_LIMIT 자까지 — 넘으면 자르고 알린다), 없으면 R{k}, 앞 줄과 겹치면 뒤의 것을
    R{k} 로 바꾸고 알린다."""
    out: list[str] = []
    seen: set[str] = set()
    for k, item in kept:
        given = item.get("id").strip() if isinstance(item.get("id"), str) else ""
        if len(given) > ID_LIMIT:
            given = given[:ID_LIMIT]
            notes.append(f"{k}번째 줄 ID 가 {ID_LIMIT}자를 넘어 줄였습니다")
        got = given if given and given not in seen else f"R{k}"
        n = 1
        while got in seen:  # 답이 「R{k}」를 앞 줄 id 로 썼다
            n += 1
            got = f"R{k}-{n}"
        if given and given != got:
            notes.append(f"{k}번째 줄 ID 가 앞 줄과 겹쳐({_short(given)}) {got} 로 바꿨습니다")
        seen.add(got)
        out.append(got)
    return out


def _looped(rows: list[ImportedRow]) -> set[str]:
    """선행 고리에 든 줄의 id. _cycle 은 고리 뒤에 달린 줄도 내므로, 그 가운데 고리 안의 누구의 선행도 아닌 줄을 거듭 뺀다."""
    stuck = set(_cycle(rows))
    inside = {r.id: {p["pred"] for p in r.preds or ()} & stuck for r in rows if r.id in stuck}
    while tails := [i for i in inside if not any(i in preds for preds in inside.values())]:
        for i in tails:
            del inside[i]
    return set(inside)


def rows_from_reading(title: str, method: str, parsed: object) -> ImportedRows:
    """판독 답 → 가져온 행(출처 「판독」). 이름이 빈 줄은 버리고 skipped 에 센다. 어긴 칸은 그 칸만 비우고 notes 에
    「k번째 줄」로 남긴다. 답의 모양이 틀리면 UNREAD, 남은 줄이 0 이거나 READ_LIMIT 를 넘으면 ImportProblem."""
    items = parsed.get("rows") if isinstance(parsed, dict) else None
    if not isinstance(items, list):
        raise ImportProblem(UNREAD)
    kept = [(k, item) for k, item in enumerate(items, start=1)
            if isinstance(item, dict) and isinstance(item.get("name"), str) and item["name"].strip()]
    if not kept:
        raise ImportProblem(NO_ROWS)
    if len(kept) > READ_LIMIT:
        raise ImportProblem(TOO_MANY_READ)
    notes: list[str] = []
    unread: list[Unread] = []
    ids = _ids(kept, notes)
    known, groups, out = set(ids), {}, []
    for (k, item), i in zip(kept, ids, strict=True):
        name = _one_line(item["name"])
        if len(name) > NAME_LIMIT:
            name = name[:NAME_LIMIT]
            notes.append(f"{k}번째 줄 작업 이름이 {NAME_LIMIT}자를 넘어 줄였습니다")
        start = _noted(_day, item.get("start"), k, "시작일", notes, "start", unread)
        finish = _noted(_day, item.get("finish"), k, "종료일", notes, "finish", unread)
        if start and finish and finish < start:
            notes.append(f"{k}번째 줄 종료일이 시작일보다 앞서 종료일을 비웠습니다")
            finish = None
        od = _noted(lambda v, k, _, notes: _od(v, k, notes), item.get("duration_days"), k, "기간", notes, "od", unread)
        preds = _preds(item.get("preds"), k, known, notes)
        group = _one_line(item["wbs"])[:GROUP_NAME] if isinstance(item.get("wbs"), str) else ""
        wbs = groups.setdefault(group, f"G{len(groups) + 1}") if group else ROOT
        if item.get("unreadable") is True:
            notes.append(f"{k}번째 줄 「{_short(name)}」 — 읽기 어려웠다고 표시됨")
        out.append(ImportedRow(k, i, name, wbs, od, preds, start, finish, read_by="llm"))
    if looped := _looped(out):
        notes += [f"{r.line}번째 줄 선행이 고리를 이뤄 비웠습니다" for r in out if r.id in looped]
        out = [replace(r, preds=()) if r.id in looped else r for r in out]
    told = parsed.get("notes") if isinstance(parsed.get("notes"), list) else []
    notes += [f"{MEMO}{_one_line(n)[:NOTE_CHARS]}" for n in [n for n in told if isinstance(n, str)][:NOTES_KEPT]]
    skipped = ((NO_NAME, len(items) - len(kept)),) if len(kept) < len(items) else ()
    titles = {code: group for group, code in groups.items()}
    return ImportedRows(title, tuple(out), _wbs_nodes([r.wbs for r in out], READ_ROOT, titles), snet=False, fnlt=False,
                        notes=tuple(notes), skipped=skipped, method=method,
                        duration_basis="calendar" if parsed.get("duration_basis") == "calendar" else "work",
                        unread=tuple(unread))


async def _read(llm: LlmClient, purpose: str, content: str | list[dict], row: FileRow, method: str,
                chat_session_id: int | None, lead: tuple[str, ...] = ()) -> Reading:
    """판독 한 번(strict JSON). 잘린 답은 CUT_READ, 읽지 못한 답은 UNREAD. LLM 실패는 그대로 올라간다.
    lead(읽기 전에 정해진 알림 — 읽은 쪽 수)는 알림 맨 앞에, 공정표가 아니면 까닭 뒤에 붙인다."""
    system = (PROMPTS / "import_read.md").read_text(encoding="utf-8")
    messages = [{"role": "system", "content": system}, {"role": "user", "content": content}]
    reply = await llm.chat(purpose, messages, json_schema=READ_SCHEMA, max_tokens=READ_MAX_TOKENS,
                           timeout_s=HARD_TIMEOUT_S, chat_session_id=chat_session_id)  # 긴 JSON 답(150줄까지)
    if reply.finish_reason == "length":
        raise ImportProblem(CUT_READ)
    parsed = reply.parsed
    if not isinstance(parsed, dict) or not isinstance(parsed.get("is_schedule"), bool):
        raise ImportProblem(UNREAD)
    reason = _short(str(parsed.get("reason") or ""), NOTE_CHARS)
    if not parsed["is_schedule"]:
        return Reading(False, " ".join([reason, *(f"({n})" for n in lead)]).strip(), None)
    rows = rows_from_reading(row.name, method, parsed)
    return Reading(True, reason, replace(rows, notes=(*lead, *rows.notes)))


async def read_picture(llm: LlmClient, row: FileRow, *, chat_session_id: int | None) -> Reading:
    """그림 한 장을 판독한다(vision). 그림 조각이 되지 않으면(크거나 원본 없음) 부르지 않고 PICTURE_UNSENT."""
    part = image_turn.image_part(row)
    if part["type"] != "image_url":
        raise ImportProblem(PICTURE_UNSENT)
    return await _read(llm, "vision", [{"type": "text", "text": PICTURE_ASK}, part], row, PICTURE_METHOD,
                       chat_session_id)


async def read_pdf(llm: LlmClient, row: FileRow, *, chat_session_id: int | None) -> Reading:
    """PDF 의 글을 판독한다(longdoc, 한 번에). 스캔본은 SCANNED_GUIDE, 글이 PDF_TEXT_LIMIT 자를 넘으면 PDF_TOO_LONG —
    둘 다 부르지 않는다. 글은 자료 블록으로 감싼다(그 안의 글은 지시가 아니다). 쪽 한도(extract.MAX_PAGES)를 넘는 PDF 는
    앞쪽만 읽고 몇 쪽 가운데 몇 쪽을 읽었는지 알림에 남긴다."""
    try:
        got = await asyncio.to_thread(extract.extract, files.raw_path(row.sha256), "pdf")
    except extract.ExtractError as e:
        raise ImportProblem(e.reason) from None
    if got.scanned or not got.text_parts:
        raise ImportProblem(SCANNED_GUIDE)
    text = "\n\n".join(f"[{where}]\n{body}" for where, body in got.text_parts)
    if len(text) > PDF_TEXT_LIMIT:
        raise ImportProblem(PDF_TOO_LONG)
    lead = (PAGES_NOTE.format(got.pages, extract.MAX_PAGES),) if got.pages > extract.MAX_PAGES else ()
    return await _read(llm, "longdoc", f"{PDF_ASK}\n{data_block(text)}", row, PDF_METHOD, chat_session_id, lead)
