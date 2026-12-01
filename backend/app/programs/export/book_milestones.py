"""마일스톤 책(마일스톤 설계 6절): 「마일스톤」(표의 칸 그대로) + 「요약」(한 문장 · 수 · 기준일 · 버전).

마일스톤 읽기 한 함수(milestones.service.read)의 결과를 옮기기만 한다 — 날수·상태·글을 여기서 다시 세거나 고르지 않는다.
글 칸은 모두 text() — 이름·까닭이 = + - @ 로 시작해도 수식이 아닌 글이다.
"""

from datetime import date

from app.programs.export.book import Book, BookOptions, Sheet, day, number, text
from app.programs.export.book_more import ASSUMED, HEAD, _facts, _name, _pick
from app.programs.milestones.schemas import MilestonesOut, RowOut
from app.programs.milestones.sentence import PLAN_WORD

MILESTONE_HEAD = ("상태", "마일스톤", "약속 종류", "약속일", "지금 예상·실적", "약속 대비(근무일)", "남은 날", "기준 계획", "크리티컬", "까닭")
WIDTHS = (18.0, 28.0, 11.0, 11.0, 13.0, 14.0, 8.0, 11.0, 8.0, 48.0)
CRITICAL = "●"


def _row(r: RowOut) -> tuple:
    return (text(f"{r.glyph} {r.status_text}"), text(r.name), text(r.kind_label), day(r.promise), day(r.forecast),
            number(r.delta), number(r.days_left), day(r.plan), text(CRITICAL if r.critical else ""), text(r.reason_full))


def milestone_book(out: MilestonesOut, *, today: date, opt: BookOptions) -> Book:
    """줄은 out.rows 차례 그대로. 파일 이름의 날짜는 읽기 결과의 기준일(가정이면 그 가정한 날)."""
    table = Sheet("마일스톤", WIDTHS, (tuple(text(h, **HEAD) for h in MILESTONE_HEAD), *(_row(r) for r in out.rows)))
    s = out.summary
    word = PLAN_WORD if s.basis == "plan" else "약속"  # 약속이 없으면 한 문장과 같은 낱말(최종 검토 B-(2))
    summary = _facts([
        ("일정", text(out.name)), ("버전", number(out.version)),
        ("기준일", text(ASSUMED.format(out.data_date.isoformat())) if out.data_date_assumed else day(out.data_date)),
        ("한 문장", text(s.headline)), *([("위험", text(s.detail))] if s.detail else []),
        (word, number(s.total)), (f"남은 {word}", number(s.remaining)), ("지킬 전망", number(s.keeping)),
        ("늦을 전망", number(s.late)), ("빠듯함", number(s.tight)), ("끝남", number(s.done)),
    ])  # fmt: skip
    name = _name(opt, out.name, out.version, "milestones", out.data_date)
    return Book(name, _pick([table, summary], opt), all_sheets=(table.name, summary.name))
