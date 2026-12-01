"""루프의 문: 모델이 부른 도구를 실행하기 전에 코드가 보는 것(지시문만으로는 보장하지 못하는 순서).

초안 저장 요청: 초안이 생기면 에이전트는 멈추고, `out.submit_change(draft_id)` 는 사용자가 결과 카드의 [이대로 저장 요청]이나
초안 검토 창의 [저장 요청]을 눌러 보낸 정해진 글(SAVE_BUTTON)로 온 턴에서만 실행한다. 요청에 「저장까지 해줘」가 있어도,
저장해 둔 스킬·워크플로우의 도구 순서에 submit 이 있어도 같다. 파일에서 가져온 초안(schedule.import)도 같다 — 가져오기는
초안을 만들고 결과 카드에서 멈추며 도구 안에서 submit 을 부르지 않는다. 일정 고침(changes)은 그대로다.

일정 생성: `generate.run` 은 이 대화에서 「꼭 넣을 작업·꼭 지킬 날짜」 두 질문(app.agent.must_ask — 주 근무일 질문이 함께 붙는다)이 나간 다음 턴부터 실행한다.
승인 거부 뒤 다시 짜기 턴과 초안을 바탕으로 다시 만드는 호출(base_draft_id)은 다시 묻지 않는다. 맞춰 달라고 하기 단추 글
(FIT_BUTTON)로 온 턴의 generate.run 에는 루프가 그 글의 초안 id 를 base_draft_id 로 채운다(모델이 빼거나 다른 값을 넣어도 —
loop.record_calls) — 그래서 맞춰 달라는 요청이 두 질문 문에 걸려 되돌아가지 않는다.

기준일: `schedule.record_actual` 의 data_date 가 일정의 지금 기준일과 다르면, 이번 턴의 사용자 글에 기준일을 가리키는 말
(DATA_DATE_WORDS)이 있을 때만 실행한다 — 실적 날짜가 기준일보다 뒤라는 거절을 받고 에이전트가 기준일을 스스로 옮기지 않게.
일정에 기준일이 아직 없으면(처음 정하는 것) 보지 않는다. 스케줄표에서 직접 고치는 길(API)은 이 문을 지나지 않는다.

단추 글(저장 요청 · 맞춰 달라고 하기)과 두 질문 카드의 답 글(CARD_ANSWER)은 사용자가 쓴 요청이 아니다 — 승인 건의 「요청」
글을 고를 때 건너뛴다(is_not_a_request).
"""

import re
from datetime import date

from app.agent import must_ask
from app.agent.must_ask import GENERATE_NEEDS_ASK, GENERATE_SAME_TURN

# 결과 카드 [이대로 저장 요청]·초안 검토 창 [저장 요청]이 대화로 보내는 글(초안 id 포함)
SAVE_BUTTON = re.compile(r"초안\(#(\d+)\)을 이대로 저장 요청해 줘\.?")
# 초안 검토 창 [에이전트에게 맞춰 달라고 하기]가 대화로 보내는 글(초안 id 포함) — 지시문(prompts/system.md)이 할 일을 알린다
FIT_BUTTON = re.compile(r"초안\(#(\d+)\)의 지킬 수 없는 날짜와 남은 위반을 맞춰 줘\.?")
# 질문 카드(MiniQuestionsCard.answerText)가 대화로 보내는 답 글의 첫 줄(뒤에 「- 질문: 답」 줄들이 온다)
CARD_ANSWER = re.compile(re.escape(must_ask.CARD_HEAD) + r"(?:\n|$)")
# 모델에게 돌려주는 글. 단추가 없는 카드(예전 카드)면 모델이 검토 창을 열어 줄 길도 알린다.
# 200자를 넘기지 않는다 — 개발 콘솔이 단계 오류 글을 200자로 자른 뒤 이 글과 견준다(devconsole.service._ERROR_LIMIT)
SAVE_NEEDS_BUTTON = ("초안은 사용자가 [초안 검토]에서 확인하거나 [이대로 저장 요청]을 눌러야 저장을 요청할 수 있습니다. "
                     "이 호출은 실행하지 않았습니다. 초안 결과를 짧게 알리고 턴을 끝내세요. 카드에 단추가 없으면 그 전에 "
                     '`ui__open_window(program "draft-review", params {id, session})` 로 초안 검토 창을 열어 줍니다.')
# 문이 거절한 호출을 모델이 같은 턴에 또 불러 턴을 끝낼 때 사용자에게 보이는 말(실패가 아니다 — 도구 이름 없이 이 글만)
SAVE_STOPPED = "초안은 [초안 검토]에서 확인하거나 [이대로 저장 요청]을 눌러 저장을 요청합니다."
GENERATE_STOPPED = "일정을 만들기 전에 꼭 넣을 작업·꼭 지킬 날짜·주 근무일을 먼저 여쭙니다."
# 기준일을 가리키는 말(띄어쓰기를 빼고 소문자로 견준다)
DATA_DATE_WORDS = ("기준일", "datadate", "데이터데이트")
ACTUAL_NEEDS_WORD = ("기준일을 {now} 에서 {asked} 으로 옮기는 것은 사용자가 말했을 때만 합니다 — 「기준일 {asked}」처럼 기준일과 "
                     "날짜를 함께 말해 달라고 사용자에게 물어보세요(질문지로 묻지 말고 글로)")
ACTUAL_STOPPED = "기준일을 옮길지 먼저 여쭙니다 — 옮기려면 「기준일 날짜」를 말씀해 주세요."


def save_draft_of(text: str | None) -> str | None:
    """턴을 시작한 글이 저장 단추 글이면 그 초안 id 글자, 아니면 None."""
    button = SAVE_BUTTON.fullmatch((text or "").strip())
    return button.group(1) if button else None


def fit_draft_of(text: str | None) -> str | None:
    """턴을 시작한 글이 맞춰 달라고 하기 단추 글이면 그 초안 id 글자, 아니면 None."""
    button = FIT_BUTTON.fullmatch((text or "").strip())
    return button.group(1) if button else None


def is_button_text(text: str | None) -> bool:
    """글 전체가 정해진 단추 글(저장 요청 · 맞춰 달라고 하기)인가."""
    stripped = (text or "").strip()
    return any(button.fullmatch(stripped) for button in (SAVE_BUTTON, FIT_BUTTON))


def is_not_a_request(text: str | None) -> bool:
    """사용자가 쓴 요청이 아닌 정해진 글인가: 단추 글 또는 질문 카드의 답 글."""
    return is_button_text(text) or CARD_ANSWER.match((text or "").strip()) is not None


def save_refusal(button_draft: str | None, name: str, arguments: object) -> str | None:
    """초안 저장 요청(out.submit_change 에 draft_id)인데 그 초안의 저장 단추로 온 턴이 아니면 실행하지 않을 까닭. 아니면 None."""
    if name != "out.submit_change" or not isinstance(arguments, dict) or arguments.get("draft_id") is None:
        return None
    return None if str(arguments["draft_id"]) == button_draft else SAVE_NEEDS_BUTTON


def actual_refusal(name: str, arguments: object, current: date | None, text: str | None) -> str | None:
    """실적 입력(schedule.record_actual)의 data_date 가 일정의 지금 기준일(current)과 다른데 이번 턴의 사용자 글(text)에
    기준일을 가리키는 말이 없으면 실행하지 않을 까닭. 기준일이 아직 없거나 data_date 가 없거나 날짜가 아니면 None."""
    if name != "schedule.record_actual" or not isinstance(arguments, dict) or current is None:
        return None
    try:
        asked = date.fromisoformat(str(arguments.get("data_date")))
    except ValueError:
        return None
    said = re.sub(r"\s+", "", text or "").lower()
    if asked == current or any(w in said for w in DATA_DATE_WORDS):
        return None
    return ACTUAL_NEEDS_WORD.format(now=current.isoformat(), asked=asked.isoformat())


def refused_by_gate(tool: str, error: object) -> bool:
    """기록된 단계(도구 이름 · 오류 글)가 문(save_refusal · generate_refusal · actual_refusal)이 실행하지 않은 호출인가 —
    개발 콘솔의 신호 save_refused · generate_refused 와 같은 판정(기준일 문은 신호가 없다). 화면은 이 단계를 실패가 아닌
    「거절」로 보인다(loop 가 사건에 refused)."""
    moved = re.split(r"\{\w+\}", ACTUAL_NEEDS_WORD)
    return ((tool == "out.submit_change" and error == SAVE_NEEDS_BUTTON)
            or (tool == "generate.run" and error in (GENERATE_NEEDS_ASK, GENERATE_SAME_TURN))
            or (tool == "schedule.record_actual" and isinstance(error, str) and error.startswith(moved[0])
                and error.endswith(moved[-1])))


def generate_refusal(name: str, arguments: object, *, asked: bool, asked_this_turn: bool, exempt: bool) -> str | None:
    """일정 생성(generate.run)인데 두 질문을 아직 묻지 않았거나(asked 가 False) 이 턴에 방금 물었으면(asked_this_turn)
    실행하지 않을 까닭. exempt(승인 거부 뒤 다시 짜기 턴)이거나 초안을 바탕으로 다시 만드는 호출(base_draft_id)이면 None."""
    if name != "generate.run" or exempt:
        return None
    if isinstance(arguments, dict) and arguments.get("base_draft_id") is not None:
        return None
    if asked_this_turn:
        return GENERATE_SAME_TURN
    return None if asked else GENERATE_NEEDS_ASK
