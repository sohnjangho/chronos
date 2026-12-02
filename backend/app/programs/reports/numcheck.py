"""글에서 수·날짜를 뽑아 허락 글과 대조한다(설계 3.6) — 코드가 계산하고 LLM 은 글만 쓴다. 지어낸 수는 사실로 싣지 않는다.

글자 대조다: 허락 글에 같은 글자로 있는 수만 지나간다. 반올림(「약 43%」) · 자릿수 줄임(「45%」 ← 「45.0%」)은 지어낸 수로
잡힌다(설계 8절 — 틀린 수가 남는 것보다 낫다).
같게 보는 것: 자릿수 쉼표(「1,200」 = 「1200」) · 부호(「−2」 = 「-2」 = 「2」) · 뒤의 단위(「%」 · 「일」 · 「개」).
날짜: 「2027.03.31」은 한 덩어리로 글자 그대로. 「3월 31일」 · 「3/31」 · 「3월」도 한 덩어리(작은 수로 쪼개 보지 않는다) —
허락 글에 그 달(· 날)의 날짜가 있어야 지나간다. 허락된 날짜의 해(「2027」)는 수로도 지나간다(「2027년 3월 25일」). 「1/4분기」는 날짜가 아니라 분기다 — 허락 글에 그 분기의 이름표
(「1분기」 · 「1/4분기」)가 있어야 지나간다.
한글 수 낱말: 수량은 아라비아 숫자로 써야 한다. 닫힌 목록(하루~열흘 · 보름 · 절반 · 「두 배」 · 「세 개」 꼴)이 수량으로
쓰이면 지어낸 수다(허락 글에 같은 낱말이 있을 때만 지나간다). 목록 밖의 수 낱말(「삼십 퍼센트」)은 보지 못한다.
관용 표현은 수량이 아니다: 「한 건도 없다」 · 「하루도」(하나도 없다는 말) · 「다시 한 번」 · 「한 번 더」 · 「한번」.
세지 않는 것: 1 부터 차례로 세는 줄 머리 번호(「1. 」 · 「2) 」). 보이지 않는 서식 글자(유니코드 Cf)는 지우고 본다.
못 보는 것: 수가 붙은 대상 · 방향 · 기준(허락 글의 「3」은 「3일」로도 「3개」로도, 「늦음」으로도 「앞섬」으로도 지나간다).
"""

import re
import unicodedata
from collections.abc import Iterable

# 왼쪽부터 한 패턴: 날짜(한 덩어리) | 「M월 (D일)」 | 「M/D」 | 수(소수 · 자릿수 쉼표). 겹친 되풀이가 없어 긴 글에도 선형이다
_TOKEN = re.compile(
    r"(?P<full>\d{4}[.\-/]\d{1,2}[.\-/]\d{1,2})"
    r"|(?P<m>\d{1,2})월(?:\s?(?P<d>\d{1,2})일)?"
    r"|(?<!\d)(?P<q>[1-4])/4분기"
    r"|(?P<sm>\d{1,2})/(?P<sd>\d{1,2})(?!\d)"
    r"|\d+(?:[.,]\d+)*"
)
_QUARTER = re.compile(r"(?<!\d)([1-4])분기")  # 허락 글의 분기 이름표(「2027년 1분기」)
_MARK = re.compile(r"[ \t]*(\d{1,2})[.)][ \t]")  # 줄 머리 번호
# 한글 수 낱말(닫힌 목록). 앞에 한글이 붙어 있으면 다른 낱말이다(「초하루」 · 「대보름」 · 「완료한 건」 · 「모두 건전」).
_NATIVE = "(?:열|스물|서른|마흔|쉰)?(?:한|두|세|네|다섯|여섯|일곱|여덟|아홉)|두세|서너|두어|열|스무|서른|마흔|쉰"
_COUNTER = "개|건|곳|명|일|주|달|번|차례|층|배|퍼센트"
# 세는 말 뒤: 한글이 아니거나 조사의 첫 글자 — 더 긴 낱말의 머리가 아니어야 한다(「한 건물」 · 「한 주요 공정」 · 「두 배관」)
_AFTER = "(?:(?![가-힣])|(?=[가이은는을를의에로도만씩째간쯤중과와뿐마부까밖임입였월나라]))"
_WORD = re.compile(
    "(?<![가-힣])(?:"
    "(?P<w>하루(?!하루|빨리|아침|살이|바삐|속히|도)|이틀|사흘|나흘|닷새|엿새|이레|여드레|아흐레|열흘|보름(?![달날])|절반|반절)"
    f"|(?P<n>{_NATIVE})(?P<sp>[ \\t]?)(?P<c>{_COUNTER}){_AFTER}"
    "|(?P<n2>석|넉)[ \\t]?달"
    ")"
)
RETRY = "다음 수·날짜는 [공정 수치]에 없다: {}. 이 수를 쓰지 말고 [공정 수치]의 값만으로 다시 써라."
INVENTED = "지어낸 수가 있어 반영하지 않았습니다: {}"

# 뽑은 것 하나: (자리, 보이는 글, 견줄 열쇠). 열쇠 = ("s", 글) 글자 그대로 | ("md", 달, 날) | ("mo", 달) | ("q", 분기) | ("w", 낱말)
_Found = tuple[int, str, tuple]


def _visible(text: str) -> str:
    """보이지 않는 서식 글자(Cf — 폭 없는 빈칸 · 부드러운 붙임표 · 방향 표시)를 지운다. 눈에 「32」로 보이는 것은 32 로 본다."""
    return "".join(c for c in text if unicodedata.category(c) != "Cf")


def _numbers(text: str) -> list[_Found]:
    out: list[_Found] = []
    for m in _TOKEN.finditer(text):
        if m.group("full"):
            out.append((m.start(), m.group(), ("s", m.group())))
        elif m.group("m") and m.group("d"):
            out.append((m.start(), f"{m.group('m')}월 {m.group('d')}일", ("md", int(m.group("m")), int(m.group("d")))))
        elif m.group("m"):
            out.append((m.start(), f"{m.group('m')}월", ("mo", int(m.group("m")))))
        elif m.group("q"):
            out.append((m.start(), m.group(), ("q", int(m.group("q")))))
        elif m.group("sm"):
            out.append((m.start(), m.group(), ("md", int(m.group("sm")), int(m.group("sd")))))
        else:
            shown = m.group().replace(",", "")
            out.append((m.start(), shown, ("s", shown)))
    return out


def _words(text: str) -> list[_Found]:
    out: list[_Found] = []
    for m in _WORD.finditer(text):
        n, c = m.group("n"), m.group("c")
        after = text[m.end():]
        if n == "한" and (c == "일" or after.startswith("도") or (c == "번" and not m.group("sp"))):
            continue  # 「한 일」(한 것) · 「한 건도 (없다)」(하나도 없다는 말) · 「한번」(부사)은 수량이 아니다
        if n == "한" and c == "번" and (text[:m.start()].rstrip(" \t").endswith("다시") or after.lstrip(" \t").startswith("더")):
            continue  # 「다시 한 번」 · 「한 번 더」는 관용 표현이다
        if c == "번" and text[m.end():m.end() + 1] == "째":
            continue  # 「두 번째」는 차례다
        shown = m.group("w") or (f"{n} {c}" if n else f"{m.group('n2')} 달")
        out.append((m.start(), shown, ("w", shown)))
    return out


def numbers_in(text: str) -> list[str]:
    """나온 차례의 수·날짜(같은 것은 한 번). 자릿수 쉼표는 뺀다(「1,200」 → 「1200」). 부호 · 단위는 뽑지 않는다."""
    return list(dict.fromkeys(shown for _, shown, _ in _numbers(_visible(text))))


def _unnumbered(text: str) -> str:
    """1 부터 차례로 세는 줄 머리 번호를 뗀다 — 차례가 맞지 않는 줄 머리의 수는 그대로 둔다(수로 본다)."""
    out, n = [], 1
    for line in text.splitlines():
        m = _MARK.match(line)
        if m and int(m.group(1)) == n:
            line, n = line[m.end():], n + 1
        out.append(line)
    return "\n".join(out)


def _allowed_keys(allowed: str) -> set[tuple]:
    """허락 글의 열쇠. 날짜가 있으면 그 달 · 날과 해도 허락된다(「2027.03.31」 → 「3월 31일」 · 「3/31」 · 「3월」 · 「2027」)."""
    keys = {key for _, _, key in [*_numbers(allowed), *_words(allowed)]}
    for key in list(keys):
        if key[0] == "s" and _TOKEN.fullmatch(key[1]).group("full"):
            year, month, day = re.split(r"[.\-/]", key[1])
            keys.add(("md", int(month), int(day)))
            keys.add(("s", year))  # 해는 허락(「2027년 3월 25일」의 2027 — 전체 검토 M-10). 날 · 달만의 수는 아니다
    keys |= {("q", int(m.group(1))) for m in _QUARTER.finditer(allowed)}
    return keys | {("mo", key[1]) for key in keys if key[0] == "md"}


def invented(text: str, allowed: str) -> list[str]:
    """text 의 수·날짜·한글 수 낱말 가운데 allowed 에 없는 것(나온 차례, 같은 것은 한 번)."""
    ok = _allowed_keys(_visible(allowed))
    body = _unnumbered(_visible(text))
    found = sorted([*_numbers(body), *_words(body)], key=lambda f: f[0])
    return list(dict.fromkeys(shown for _, shown, key in found if key not in ok))


def blanked(text: str, items: Iterable[str]) -> str:
    """text 에서 items 의 글을 통째로 지운다(긴 것부터, 숫자에 붙어 있는 자리는 빼고) — 그 안의 수를 대조에서 뺄 때 쓴다."""
    for item in sorted({i for i in items if i}, key=len, reverse=True):
        text = re.sub(rf"(?<!\d){re.escape(item)}(?!\d)", " ", text)
    return text
