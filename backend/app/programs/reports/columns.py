"""표 열 이름 맞추기 — 양식(학습한 표)의 열 이름을 연결 자료의 기본 열에 잇는다. 생성기의 옛 갈래와 만들개(⑥ · ⑭)가 함께 쓴다."""

# 표 종류마다 기본 열(순서대로)의 값을 넣을 양식 열 이름에 들어 있을 낱말. 뜻이 넓은 낱말(비율·지연·내용·일수)은
# 넣지 않는다 — 「실적 비율」이 가중치로, 「지연 사유」가 차이로, 「조치 내용」이 사건 이름으로 가지 않게(리뷰 I-4).
COL_WORDS: dict[str, list[tuple[str, ...]]] = {
    "wbs_table": [("wbs", "공종", "구분", "작업", "항목", "분류"), ("가중", "비중"), ("계획",), ("실적",),
                  ("차이", "편차", "증감")],
    "milestone_table": [("마일스톤", "구분", "이름", "항목", "공종"), ("계획", "plan", "기준"), ("예측", "실적", "전망", "예상"),
                        ("차이", "편차"), ("상태", "특기", "비고", "결과")],
    "delay_table": [("사건", "작업", "공종", "원인", "항목"), ("책임", "귀책"), ("영향", "준공"),
                    ("상태", "대책", "조치", "결과")],
    "lookahead_3w": [("일자", "날짜", "기간", "일정", "예정", "시기"), ("구분", "상태"), ("작업", "공종", "액티비티", "항목"),
                     ("선행", "유의", "조치", "점검", "비고")],
    "scenario_compare": [("시나리오", "대안", "만회안", "이름"), ("준공", "완료일", "종료"), ("차이", "단축", "효과", "증감"),
                         ("크리티컬 수", "크리티컬 작업", "주공정 수"), ("상태", "승인", "결과")],
    # 새 연결 자료 가운데 이 둘만 열 이름을 따라 한다(설계 4.2 — ① 은 마일스톤 화면의 글 그대로라 바꾸지 않는다)
    "delay_analysis": [("작업", "공종", "사건", "항목"), ("까닭", "원인", "사유"), ("지연일", "지연기간"), ("흡수",),
                       ("영향", "준공"), ("책임", "귀책"), ("상태", "조치", "결과")],  # 표 1 「지연별 영향」
    "period_actuals": [("구분", "유형"), ("작업", "공종", "항목"), ("실제", "실적일", "수행일"), ("계획", "plan"),
                       ("차이", "편차"), ("진도", "공정률", "진척")],
}


def _candidates(binding: str, name: str, std: list[str]) -> set[int]:
    """양식 열 이름이 뜻할 수 있는 기본 열 번호들. 기본 열 이름과 똑같으면 그 열 하나."""
    if name in std:
        return {std.index(name)}
    low = name.lower()
    return {i for i, ws in enumerate(COL_WORDS[binding]) if any(w in low for w in ws)}


def fit_columns(binding: str, custom: list[str], std: list[str]) -> tuple[list[str], list[int | None]]:
    """양식 열마다 뜻이 맞는 기본 열 번호(없으면 None). 뜻이 하나인 열만 값을 받는다 — 두 기본 열에 걸치면
    (「계획 대비 실적」·「선행 작업」) 「—」. 같은 기본 열을 뜻하는 양식 열이 여럿이면 앞의 것만.
    양식 열이 없거나 기본 열의 절반도 못 맞추면 기본 열을 그대로 쓴다(틀린 칸보다 낫다)."""
    same: list[int | None] = list(range(len(std)))
    plain = (list(std), same)
    if not custom:
        return plain
    used: set[int] = set()
    picks: list[int | None] = []
    for col in custom:
        found = _candidates(binding, col, std)
        only = next(iter(found)) if len(found) == 1 else None
        if only is not None and only in used:
            only = None
        if only is not None:
            used.add(only)
        picks.append(only)
    if len(used) * 2 < len(std):
        return plain
    return list(custom), picks


def pick(row: list[object], picks: list[int | None]) -> list[object]:
    return ["—" if i is None else row[i] for i in picks]
