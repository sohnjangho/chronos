"""루프의 문(app.agent.gates): 초안 저장 요청은 저장 단추 글로 온 턴에서만."""

import pytest

from app.agent.gates import SAVE_NEEDS_BUTTON, save_draft_of, save_refusal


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
