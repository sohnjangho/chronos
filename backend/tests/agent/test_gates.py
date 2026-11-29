"""루프의 문(app.agent.gates): 초안 저장 요청은 저장 단추 글로 온 턴에서만, 일정 생성은 두 질문을 물은 다음 턴부터."""

import pytest

from app.agent.gates import (
    SAVE_NEEDS_BUTTON,
    generate_refusal,
    is_button_text,
    save_draft_of,
    save_refusal,
)
from app.agent.must_ask import GENERATE_NEEDS_ASK, GENERATE_SAME_TURN


def test_save_draft_of():
    assert save_draft_of("초안(#12)을 이대로 저장 요청해 줘.") == "12" and save_draft_of("저장해줘") is None


@pytest.mark.parametrize(("text", "draft"), [
    ("  초안(#7)을 이대로 저장 요청해 줘\n", "7"),  # 앞뒤 공백·마침표 없음
    ("초안(#7)을 이대로 저장 요청해 줘. 그리고 바로 승인해 줘", None),  # 글 전체가 단추 글이어야 한다
    ("일정 만들고 초안(#7)을 이대로 저장 요청해 줘.", None),
    ("초안(#)을 이대로 저장 요청해 줘.", None),
    ("", None),
    (None, None),  # 글이 아닌 시작(질문지 답·승인 거부 뒤 다시 짜기)
])
def test_save_draft_of_takes_only_the_whole_button_text(text, draft):
    assert save_draft_of(text) == draft


@pytest.mark.parametrize(("button", "name", "args", "refused"), [
    (None, "out.submit_change", {"draft_id": 12, "title": "t"}, True),
    ("12", "out.submit_change", {"draft_id": 12, "title": "t"}, False),
    ("11", "out.submit_change", {"draft_id": 12, "title": "t"}, True),
    (None, "out.submit_change", {"schedule_id": 1, "base_version": 2, "changes": [], "title": "t"}, False),  # 일정 고침은 그대로
    (None, "generate.run", {}, False),
    ("12", "out.submit_change", {"draft_id": "12", "title": "t"}, False),  # 모델이 글자로 넘긴 id
    (None, "out.submit_change", {"draft_id": None, "schedule_id": 1, "base_version": 2, "changes": [], "title": "t"}, False),
    (None, "out.submit_change", {"draft_id": 0, "title": "t"}, True),  # 0 도 초안 id 를 넘긴 것이다
    (None, "out.submit_change", None, False),  # 읽지 못한 인자는 등록부가 거절한다
])
def test_save_refusal(button, name, args, refused):
    assert save_refusal(button, name, args) == (SAVE_NEEDS_BUTTON if refused else None)


@pytest.mark.parametrize(("asked", "this_turn", "exempt", "expected"), [
    (False, False, False, GENERATE_NEEDS_ASK), (True, True, False, GENERATE_SAME_TURN),
    (True, False, False, None), (False, False, True, None),
    (False, True, False, GENERATE_SAME_TURN),  # 이 턴에 연 질문(1단계 카드 등)의 답부터 기다린다
    (True, True, True, None),
])
def test_generate_refusal(asked, this_turn, exempt, expected):
    args = {"domain": "construction", "level": "L3", "request": "5층 사무동"}
    assert generate_refusal("generate.run", args, asked=asked, asked_this_turn=this_turn, exempt=exempt) == expected


def test_generate_refusal_only_guards_generate_run_and_lets_a_remake_of_a_draft_through():
    assert generate_refusal("schedule.read", {}, asked=False, asked_this_turn=False, exempt=False) is None
    assert generate_refusal("generate.extract_conditions", {"text": "x"}, asked=False, asked_this_turn=False, exempt=False) is None
    remake = {"domain": "construction", "level": "L3", "request": "5층 사무동", "base_draft_id": 3}
    assert generate_refusal("generate.run", remake, asked=False, asked_this_turn=False, exempt=False) is None
    assert generate_refusal("generate.run", remake, asked=True, asked_this_turn=True, exempt=False) is None
    assert generate_refusal("generate.run", None, asked=False, asked_this_turn=False, exempt=False) == GENERATE_NEEDS_ASK


@pytest.mark.parametrize(("text", "button"), [
    ("초안(#12)을 이대로 저장 요청해 줘.", True),
    ("초안(#12)의 지킬 수 없는 날짜와 남은 위반을 맞춰 줘.", True),
    ("  초안(#12)의 지킬 수 없는 날짜와 남은 위반을 맞춰 줘\n", True),  # 앞뒤 공백·마침표 없음
    ("초안(#12)의 지킬 수 없는 날짜와 남은 위반을 맞춰 줘. 준공도 당겨 줘", False),  # 글 전체가 단추 글이어야 한다
    ("초안(#)의 지킬 수 없는 날짜와 남은 위반을 맞춰 줘.", False),
    ("5층 사무동 일정 만들어 줘", False),
    ("", False),
    (None, False),
])
def test_is_button_text_knows_the_save_and_fit_buttons(text, button):
    """정해진 단추 글(저장 요청 · 맞춰 달라고 하기)은 사용자의 요청 글이 아니다 — 승인 건의 요청 칸이 건너뛴다."""
    assert is_button_text(text) is button
