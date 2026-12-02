"""글에서 수·날짜를 뽑아 허락 글과 대조한다(설계 3.6) — 코드가 계산하고 LLM 은 글만 쓴다. 지어낸 수는 사실로 싣지 않는다.

글자 대조다: 허락 글에 같은 글자로 있는 수만 지나간다. 반올림(「약 43%」) · 자릿수 줄임(「45%」 ← 「45.0%」) · 다른 날짜 꼴
(「3월 31일」 ← 「2027.03.31」)은 지어낸 수로 잡힌다(설계 8절 — 틀린 수가 남는 것보다 낫다).
같게 보는 것: 자릿수 쉼표(「1,200」 = 「1200」) · 부호(「−2」 = 「-2」 = 「2」) · 뒤의 단위(「%」 · 「일」 · 「개」) · 「3월31일」 = 「3월 31일」.
세지 않는 것: 1 부터 차례로 세는 줄 머리 번호(「1. 」 · 「2) 」). 못 보는 것: 한글 수 낱말(「이틀」 · 「절반」)과 수가 붙은 대상
(허락 글의 「3」은 「3일」로도 「3개」로도 지나간다).
"""

import re
from collections.abc import Iterable

# 왼쪽부터 한 패턴: 날짜(한 덩어리) | 「M월 D일」 | 수(소수 · 자릿수 쉼표). 겹친 되풀이가 없어 긴 글에도 선형이다
_TOKEN = re.compile(r"\d{4}[.\-/]\d{1,2}[.\-/]\d{1,2}|\d{1,2}월\s?\d{1,2}일|\d+(?:[.,]\d+)*")
_MARK = re.compile(r"[ \t]*(\d{1,2})[.)][ \t]")  # 줄 머리 번호
RETRY = "다음 수·날짜는 [공정 수치]에 없다: {}. 이 수를 쓰지 말고 [공정 수치]의 값만으로 다시 써라."
INVENTED = "지어낸 수가 있어 반영하지 않았습니다: {}"


def _norm(token: str) -> str:
    if "월" in token:
        return " ".join(token.replace("월", "월 ").split())
    return token.replace(",", "")


def numbers_in(text: str) -> list[str]:
    """나온 차례의 수·날짜(같은 것은 한 번). 자릿수 쉼표는 뺀다(「1,200」 → 「1200」). 부호 · 단위는 뽑지 않는다."""
    return list(dict.fromkeys(_norm(m.group()) for m in _TOKEN.finditer(text)))


def _unnumbered(text: str) -> str:
    """1 부터 차례로 세는 줄 머리 번호를 뗀다 — 차례가 맞지 않는 줄 머리의 수는 그대로 둔다(수로 본다)."""
    out, n = [], 1
    for line in text.splitlines():
        m = _MARK.match(line)
        if m and int(m.group(1)) == n:
            line, n = line[m.end():], n + 1
        out.append(line)
    return "\n".join(out)


def invented(text: str, allowed: str) -> list[str]:
    """text 의 수·날짜 가운데 allowed 에 같은 글자로 없는 것(나온 차례)."""
    ok = set(numbers_in(allowed))
    return [n for n in numbers_in(_unnumbered(text)) if n not in ok]


def blanked(text: str, items: Iterable[str]) -> str:
    """text 에서 items 의 글을 통째로 지운다(긴 것부터, 숫자에 붙어 있는 자리는 빼고) — 그 안의 수를 대조에서 뺄 때 쓴다."""
    for item in sorted({i for i in items if i}, key=len, reverse=True):
        text = re.sub(rf"(?<!\d){re.escape(item)}(?!\d)", " ", text)
    return text
