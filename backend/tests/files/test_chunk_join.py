"""chunk.join — 조각을 원문으로 되돌린다(겹친 앞 글을 빼고 잇기 · 위치가 바뀌면 줄 바꿈)."""

from app.files import chunk


def test_join_drops_the_overlap_of_continued_pieces():
    text = "\n".join(f"{i}. 항목 {i} 제목\n" + "가" * 300 for i in range(1, 9))
    pieces = [(c.locator, c.text) for c in chunk.chunks([("본문", text)])]
    assert len(pieces) >= 4 and chunk.join(pieces) == text


def test_join_breaks_the_line_between_places():
    assert chunk.join([("1쪽", "가"), ("2쪽", "나")]) == "가\n나"
