"""원본 양식 내보내기의 쓰기 쪽 — CSV·TSV 원본(설계 6절): 같은 구분 글자·인코딩(BOM 포함)·줄바꿈으로 **그 칸만** 바꿔 쓴다.

- 인코딩·구분 글자는 가져오기와 같은 규칙(extract._decode 차례: UTF-8(BOM 있든 없든) → CP949 · 첫 줄에 탭이 쉼표보다 많으면 탭).
- 따옴표를 아는 작은 상태 기계로 칸마다 글자 구간을 얻는다. 기록 번호는 csv.reader 가 세는 번호와 같다
  (따옴표 안 줄바꿈은 한 기록 · 빈 줄도 한 기록). 바꾸는 기록 밖의 글자는 그대로다.
- 수식처럼 보이는 글(= + - @ 탭 CR 로 시작, 수는 뺀다)은 앞에 ' 를 붙인다(shared/schedule/csv.ts 의 safe 와 같은 규칙).
"""

import codecs
import re
from collections.abc import Sequence
from datetime import date

from app.files import extract
from app.files.xlsx_patch import PatchProblem, Write

CANNOT_ENCODE = "원본 파일의 글자 인코딩({})으로 적을 수 없는 글자가 있어 원본 양식으로 내보낼 수 없습니다."

_NUMBER = re.compile(r"-?\d+(\.\d+)?")
_FORMULA_LIKE = re.compile(r"[=+\-@\t\r]")
_SURROGATE = re.compile("[\ud800-\udfff]")  # 짝 없는 대리 글자 — 어떤 인코딩으로도 적을 수 없어 지운다


def _encoding(data: bytes) -> tuple[str, bool, str]:
    """(인코딩, UTF-8 BOM 이 있었나, 글) — extract._decode 와 같은 차례."""
    bom = data.startswith(codecs.BOM_UTF8)
    for encoding in ("utf-8", "cp949"):
        try:
            return encoding, bom, data[len(codecs.BOM_UTF8) if bom else 0:].decode(encoding)
        except UnicodeDecodeError:
            if bom:
                break
    raise PatchProblem(extract.UNKNOWN_ENCODING)


def _records(text: str, delimiter: str) -> list[tuple[int, int, int, list[tuple[int, int, bool]]]]:
    """기록마다 (내용 시작, 내용 끝, 줄바꿈 끝, 칸들[(시작, 끝, 따옴표 칸)]) — csv.reader(기본 방언)와 같은 나눔."""
    out = []
    i, n = 0, len(text)
    while i < n:
        start, fields = i, []
        while True:  # 칸 하나
            f0, quoted = i, i < n and text[i] == '"'
            if quoted:
                i += 1
                while i < n:
                    if text[i] == '"':
                        if i + 1 < n and text[i + 1] == '"':
                            i += 2
                            continue
                        i += 1
                        break
                    i += 1
            while i < n and text[i] != delimiter and text[i] != "\n" and not text.startswith("\r\n", i):
                i += 1  # 따옴표 뒤에 남은 글자도 csv.reader 처럼 그 칸에 든다
            fields.append((f0, i, quoted))
            if i < n and text[i] == delimiter:
                i += 1
                continue
            break
        end = i
        i += 2 if text.startswith("\r\n", i) else (1 if i < n else 0)
        if fields == [(start, start, False)]:
            fields = []  # 빈 줄 — csv.reader 는 칸 없는 기록을 낸다
        out.append((start, end, i, fields))
    return out


def cell_text(value: object) -> str:
    """칸에 적히는 글(따옴표 싸기 전): 수식처럼 보이는 글은 앞에 「'」 — 미리보기의 새 값도 이 글이다."""
    text = _SURROGATE.sub("", value.isoformat() if isinstance(value, date) else str(value))
    return f"'{text}" if _FORMULA_LIKE.match(text) and not _NUMBER.fullmatch(text) else text


def _field(w: Write, delimiter: str, was_quoted: bool) -> str:
    text = cell_text(w.value)
    if was_quoted or any(ch in text for ch in (delimiter, '"', "\r", "\n")):
        return '"' + text.replace('"', '""') + '"'
    return text


def _line(text: str, fields: list[tuple[int, int, bool]], writes: dict[int, Write], delimiter: str) -> str:
    """한 기록의 새 글: 바꾸지 않는 칸은 원래 글자 그대로, 없는 열은 구분 글자를 채워 만든다."""
    raw = [text[a:b] for a, b, _ in fields]
    quoted = [q for _, _, q in fields]
    for col, w in sorted(writes.items()):
        while len(raw) < col:
            raw.append("")
            quoted.append(False)
        raw[col - 1] = _field(w, delimiter, quoted[col - 1])
    return delimiter.join(raw)


def unencodable(data: bytes, writes: Sequence[Write]) -> tuple[set[tuple[int, int]], str]:
    """(writes 가운데 원본 인코딩으로 적을 수 없는 칸 — patch_csv 가 CANNOT_ENCODE 로 거부할 칸, 인코딩 이름 「UTF-8」·「CP949」).
    인코딩을 알 수 없으면 PatchProblem."""
    encoding = _encoding(data)[0]
    out = set()
    for w in writes:
        try:
            _field(w, ",", False).encode(encoding)
        except UnicodeEncodeError:
            out.add((w.row, w.col))
    return out, encoding.upper()


def patch_csv(data: bytes, writes: Sequence[Write]) -> bytes:
    """CSV 원본(바이트) + 적을 칸 → 그 칸만 바꾼 사본(같은 인코딩·BOM·구분 글자·줄바꿈). 덧붙는 줄은 끝에 더한다."""
    encoding, bom, text = _encoding(data)
    first = text.split("\n", 1)[0]
    delimiter = "\t" if first.count("\t") > first.count(",") else ","
    nl = "\r\n" if "\n" not in text or text[text.index("\n") - 1:text.index("\n")] == "\r" else "\n"
    by_row: dict[int, dict[int, Write]] = {}
    for w in writes:
        by_row.setdefault(w.row, {})[w.col] = w  # 같은 칸이 둘이면 뒤의 것
    records = _records(text, delimiter)
    out, pos = [], 0
    for num, (start, end, _, fields) in enumerate(records, start=1):
        if num in by_row:
            out += [text[pos:start], _line(text, fields, by_row[num], delimiter)]
            pos = end
    out.append(text[pos:])
    extra = [num for num in sorted(by_row) if num > len(records)]
    if extra:
        if text and not text.endswith(("\n", "\r")):
            out.append(nl)
        for num in range(len(records) + 1, extra[-1] + 1):
            out.append(_line("", [], by_row.get(num, {}), delimiter) + nl)
    try:
        body = "".join(out).encode(encoding)
    except UnicodeEncodeError:
        raise PatchProblem(CANNOT_ENCODE.format(encoding.upper())) from None
    return (codecs.BOM_UTF8 if bom else b"") + body
