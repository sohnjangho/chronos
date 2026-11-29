"""루프의 문: 모델이 부른 도구를 실행하기 전에 코드가 보는 것(지시문만으로는 보장하지 못하는 순서).

초안 저장 요청: 초안이 생기면 에이전트는 멈추고, `out.submit_change(draft_id)` 는 사용자가 결과 카드의 [이대로 저장 요청]이나
초안 검토 창의 [저장 요청]을 눌러 보낸 정해진 글(SAVE_BUTTON)로 온 턴에서만 실행한다. 요청에 「저장까지 해줘」가 있어도,
저장해 둔 스킬·워크플로우의 도구 순서에 submit 이 있어도 같다. 일정 고침(changes)과 가져오기(schedule.import 가 도구 안에서
부르는 submit — 루프를 거치지 않는다)는 그대로다.
"""

import re

# 결과 카드 [이대로 저장 요청]·초안 검토 창 [저장 요청]이 대화로 보내는 글(초안 id 포함)
SAVE_BUTTON = re.compile(r"초안\(#(\d+)\)을 이대로 저장 요청해 줘\.?")
# 모델에게 돌려주는 글
SAVE_NEEDS_BUTTON = ("초안은 사용자가 [초안 검토]에서 확인하거나 [이대로 저장 요청]을 눌러야 저장을 요청할 수 있습니다. "
                     "이 호출은 실행하지 않았습니다. 초안 결과를 짧게 알리고 턴을 끝내세요.")
# 거절한 같은 호출을 모델이 또 불러 턴을 끝낼 때 사용자에게 보이는 까닭(loop.REPEAT_STOPPED 의 「까닭」)
SAVE_STOPPED = "초안은 [초안 검토]에서 확인하거나 [이대로 저장 요청]을 눌러 저장을 요청합니다."


def save_draft_of(text: str | None) -> str | None:
    """턴을 시작한 글이 저장 단추 글이면 그 초안 id 글자, 아니면 None."""
    button = SAVE_BUTTON.fullmatch((text or "").strip())
    return button.group(1) if button else None


def save_refusal(button_draft: str | None, name: str, arguments: object) -> str | None:
    """초안 저장 요청(out.submit_change 에 draft_id)인데 그 초안의 저장 단추로 온 턴이 아니면 실행하지 않을 까닭. 아니면 None."""
    if name != "out.submit_change" or not isinstance(arguments, dict) or arguments.get("draft_id") is None:
        return None
    return None if str(arguments["draft_id"]) == button_draft else SAVE_NEEDS_BUTTON
