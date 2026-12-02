"""⑯ 날씨 — 근거 목록 API(GET /api/evidence?schedule_id=)가 읽는 같은 함수(evidence.service.list_evidence)의 줄 가운데 날씨 근거
(mode weather) 중 평년 통계만, 새것부터(근거 id 큰 순). 평년 통계인지는 긍정형으로 가린다 — 검색 글이 「…(지난 n년)」으로
끝나는 줄만(info.weather 의 history · 관리 포인트 겨냥 검색의 기후). 예보(금방 낡는다)와 꼴을 모르는 줄, 「다시 쓰지 않기」 한
근거는 싣지 않는다.
줄마다 [자료(제목 — 출처), 내용] 을 저장된 글 그대로(음수 부호만 보고서의 U+2212). 기상청을 부르지 않는다 — 저장된 근거만 읽고 아무것도 쓰지 않는다.
보이는 범위: list_evidence 의 일정 갈래는 사용자를 보지 않는다 — 보고서는 누르는 사람과 무관하다(⑦ 근거 자료와 같은 읽기 한 번).
"""

import re

from app.programs.evidence import service as evidence_service
from app.programs.reports import bindings
from app.programs.reports.bindings.context import Ctx
from app.programs.reports.bindings.evidence_list import _retired, _text
from app.programs.reports.fmt import MINUS
from app.programs.reports.schemas import ReportBlock, TemplateSection
from app.store.evidence import WEATHER_MODE

CAP = 5
# 평년 통계 조회가 남기는 검색 글의 끝: tools/data/weather.py 「{곳} {m}월 날씨(지난 {n}년)」 · points/risk.py 「관리 포인트 기후
# {곳} {m}월(지난 {n}년)」. 예보(「{곳} 3일 예보」 · 「관리 포인트 예보 …」)는 이 꼴이 아니다
_CLIMATE = re.compile(r"\(지난 \d+년\)$")
EMPTY = "이 일정에 붙은 날씨 근거가 없습니다 — 대화에서 날씨를 조회해 가정의 근거로 붙이면 실립니다"
COLUMNS = ["자료", "내용"]
_NEGATIVE = re.compile(r"(?<!\w)-(?=\d)")  # 숫자 바로 앞의 빼기(날짜의 03-14 · 낱말 사이의 a-b 는 아니다)


def _minus(value: str) -> str:
    return _NEGATIVE.sub(MINUS, value)


def is_climate(query: str) -> bool:
    """그 날씨 근거가 평년 통계인가 — 검색 글의 꼴로만 본다."""
    return _CLIMATE.search(query) is not None


def build(sec: TemplateSection, ctx: Ctx) -> ReportBlock:
    head = {"id": sec.id, "heading": sec.heading, "block_kind": sec.block_kind, "data_binding": sec.data_binding}
    listed = ctx.once("evidence", lambda: evidence_service.list_evidence(ctx.session, ctx.user, ctx.schedule_id, None))
    retired = _retired(ctx, [e.id for e in listed])  # 「다시 쓰지 않기」 한 근거는 ⑦ 처럼 싣지 않는다(R-35 ③)
    rows = sorted((e for e in listed if e.mode == WEATHER_MODE and is_climate(e.query) and e.id not in retired),
                  key=lambda e: e.id, reverse=True)
    if not rows:
        return ReportBlock(**head, text=EMPTY)
    cells = [[_text(_minus(e.title)), _text(_minus(e.description))] for e in rows]
    lead = f"이 일정의 가정에 쓰인 날씨 근거 {len(rows)}건 — 평년 통계이며 이번 기간의 관측값이 아닙니다"
    return ReportBlock(**head, lead=lead, tables=[bindings.table(COLUMNS, cells, cap=CAP)])
