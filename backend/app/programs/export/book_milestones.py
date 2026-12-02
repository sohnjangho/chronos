"""마일스톤 책(마일스톤 설계 6절): 「마일스톤」(표의 칸 그대로) + 「요약」(한 문장 · 수 · 기준일 · 버전).

마일스톤 읽기 한 함수(milestones.service.read)의 결과를 옮기기만 한다 — 날수·상태·글을 여기서 다시 세거나 고르지 않는다.
글 칸은 모두 text() — 이름·사유가 = + - @ 로 시작해도 수식이 아닌 글이다.
"""

from datetime import date

from app.programs.export.book import Book, BookOptions, Sheet, day, number, text
from app.programs.export.book_more import ASSUMED, HEAD, _facts, _name, _pick
from app.programs.milestones.schemas import MilestonesOut, RowOut
from app.programs.milestones.sentence import PLAN_WORD

# 11칸 차례 = 화면 가 꼴 · PDF(R-30): 기한과 그 차이, Plan 과 그 차이가 붙는다. 머리는 한 줄이라 두 차이 칸은 「기한 대비」 · 「Plan 대비」.
MILESTONE_HEAD = ("상태", "마일스톤", "기한 종류", "실적·예측", "기한", "기한 대비(근무일)", "Plan", "Plan 대비(근무일)",
                  "잔여일(달력일)", "크리티컬", "사유")
WIDTHS = (18.0, 28.0, 11.0, 13.0, 11.0, 14.0, 11.0, 14.0, 8.0, 8.0, 48.0)
CRITICAL = "●"
SIGNED = "+0;-0;0"  # 차이 칸은 부호가 늘 보이게(+ 가 늦음 · 지연, − 가 여유 · 앞섬)
READING = (  # 「요약」 끝의 읽는 법 — 화면의 말(「+n일 초과」 · 「여유 n일」 · 「기한 당일」 · 「+n일 지연」 · 「n일 앞섬」 · 「Plan 대로」)과 같은 뜻
    (MILESTONE_HEAD[5], "+ = 기한 초과(늦음), − = 여유, 0 = 기한 당일"),
    (MILESTONE_HEAD[7], "+ = 지연, − = 앞섬, 0 = Plan 대로"),
    (MILESTONE_HEAD[8], "달력일 기준"),
)


def _row(r: RowOut) -> tuple:
    return (text(f"{r.glyph} {r.status_text}"), text(r.name), text(r.kind_label), day(r.forecast), day(r.deadline),
            number(r.deadline_delta, fmt=SIGNED), day(r.plan), number(r.plan_delta, fmt=SIGNED), number(r.days_left),
            text(CRITICAL if r.critical else ""), text(r.reason_full))  # 기한 없는 줄의 기한 · 기한 대비 · 잔여일은 빈칸


def milestone_book(out: MilestonesOut, *, today: date, opt: BookOptions) -> Book:
    """줄은 out.rows 차례 그대로. 파일 이름의 날짜는 읽기 결과의 기준일(가정이면 그 가정한 날)."""
    table = Sheet("마일스톤", WIDTHS, (tuple(text(h, **HEAD) for h in MILESTONE_HEAD), *(_row(r) for r in out.rows)))
    s = out.summary
    plan = s.basis == "plan"  # 기한이 없으면 한 문장과 같은 낱말 「Plan」(최종 검토 B-(2))
    word = f"{PLAN_WORD} 마일스톤" if plan else "기한 마일스톤"
    summary = _facts([
        ("일정", text(out.name)), ("버전", number(out.version)),
        ("기준일", text(ASSUMED.format(out.data_date.isoformat())) if out.data_date_assumed else day(out.data_date)),
        ("요약 문장", text(s.headline)), *([("주요 위험", text(s.detail))] if s.detail else []),
        (word, number(s.total)), (f"남은 {word}", number(s.remaining)),
        ("계획 내 전망" if plan else "기한 내 전망", number(s.keeping)),
        # 세 수는 summary(센 줄 = word)의 수 — 화면 칩(counts · 표의 모든 줄)과 다른 수라 센 범위를 이름표에 붙인다(R-45)
        (f"지연 전망({word})", number(s.late)), (f"여유 부족({word})", number(s.tight)), (f"완료({word})", number(s.done)),
        *[(k, text(v)) for k, v in READING],
    ])  # fmt: skip
    name = _name(opt, out.name, out.version, "milestones", out.data_date)
    return Book(name, _pick([table, summary], opt), all_sheets=(table.name, summary.name))
