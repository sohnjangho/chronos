"""schedule.import — 공정표 파일(표 csv·tsv·xlsx · 그림 · PDF)을 확인하고, 사용자가 원하면 일정 초안으로 가져온다(설계 5-4).

먼저 묻고 가져온다. 길은 파일의 종류(올릴 때 내용으로 가린 kind)로 정한다 — 표는 코드가 읽고, 그림·PDF 는 LLM 이 판독한다:
- confirmed=false(확인): 표는 끝까지 격자로 읽고(코드) 공정표인지와 표 읽는 법(Layout)을 에이전트가 한 번에 판단한 뒤 열 대응을
  받는다. 그림·PDF 는 판독한다(files.schedule_reading). 공정표면 그 읽기(양식·열 대응 또는 판독한 행)를 import_readings 에
  저장하고 요약 카드 card{kind: schedule_file, …, reading_id} 를 낸다(숫자는 코드가 센다). 아니면 카드 없음.
  눈금에 연도가 없는 간트는 카드 대신 시작 연·월을 묻고(step asked) 답(timeline_start·timeline_unknown)과 reading_id 로
  다시 부르면 LLM 없이 저장한 양식으로 읽어 카드를 낸다.
- confirmed=true(가져오기): reading_id 의 읽기를 그대로 쓴다 — 표는 저장한 양식·열 대응으로 코드가 다시 읽고, 그림·PDF 는
  저장한 행을 쓴다(LLM 이 다시 판단·판독하지 않는다). 읽기는 만든 사용자·대화·파일(그때의 내용)의 것이고 한 번만 쓴다
  (store.import_readings). reading_id 를 빼고 오면 이 대화에서 확인 카드를 낸 안 쓴 가장 새 읽기를 쓴다.
  쓸 읽기가 없으면(넘긴 id 가 낡았거나, 빼고 왔는데 그런 읽기가 없음) 오류로 끝내지 않고 확인 단계로 넘어가 새 카드를 띄운다 —
  카드에 보인 적 없는 행으로는 가져오지 않는다. 가져올 때 양식·열 대응을 정하는 LLM 호출은 없다.
  하나 남긴 예전 길: 읽기가 없는 표에 호출이 columns 를 넘겼으면 첫 줄 머리 + 그 열 대응으로 가져온다(빈 칸은 묻지 않고 추정).
  대화에서는 확인한 읽기가 없던 예전 카드의 단추 턴에만 columns 가 온다 — 그 밖의 모델 호출에서는 루프가 뺀다(agent.loop).
  카드를 낸 적 없는 읽기(시작 연·월만 물었다 — shown 이 아니다)는 reading_id 로 와도 쓰지 않고 확인 단계로 간다 — 시작
  연·월 답(timeline_start·timeline_unknown)이 함께 왔으면 그 답으로 카드를 낸다(가져오지는 않는다).
  물을 것이 있으면 기존 질문지 도구(ask.questionnaire)로 묻고 멈춘다. 아니면(또는 답을 받았으면) 생성 루프가 빈 칸만 추정해
  (같은 점검·고침, 가정 출처 「추정」) 초안을 만들고 결과 카드에서 멈춘다 — 승인함에 내지 않는다(저장 요청은 사용자가
  결과 카드·초안 검토에서 한다, agent.gates). 초안·읽기를 저장하므로 mutates.
- 원본 날짜 지키기: 가져올 때 분야 달력으로 파일 날짜를 맞추고(settle — 날짜에서 기간, 선행 없는 작업 시작 고정), 계산한
  초안 날짜를 파일 날짜와 대조해 dates·notes 로 알린다(다른 것을 숨기지 않는다). 판독한 행(그림·PDF)도 같은 규칙으로
  시작을 고정한다. 알림(notes)은 확인·가져오기 두 단계의 결과와 카드에 모두 싣고 읽기에도 남긴다 — 가져올 때는 실제로 쓴
  분야 달력으로 다시 계산한 것이다.
- 못 읽은 칸의 해석(files.schedule_cells): 표의 확인 단계는 convert 뒤에 코드가 못 읽어 비운 날짜·기간 칸만 LLM 에 한 번
  묻고(interpret — 코드가 검증한 값만 넣는다) 그 값을 읽기의 cells 에 둔다. 카드는 해석한 칸(interpreted: 수·앞 줄)을 보인다.
  저장한 읽기로 다시 읽을 때(시작 연·월 답·가져오기)는 LLM 을 부르지 않고 cells 를 다시 검증해 넣는다(apply_cells — cells 가
  없는 옛 읽기는 해석 없이). 가져올 때 settle 이 기간과 맞지 않는 해석 날짜를 버리므로 결과의 해석 수는 카드보다 적을 수
  있다(버린 칸은 알림 맨 앞쪽에). LLM 이 준비되지 않았거나 해석이 실패하면 비운 채 카드를 낸다(CELLS_FAILED). 원본 시작·종료
  칸을 끝내 읽지 못한 작업 수는 dates.unread · UNREAD_DATES 로 알린다(그 날짜는 원본과 견주지 못했다).
- 파일에서 온 글(이름·WBS·자원 값)은 LLM 에 줄 때 자료 블록(data_block)으로 감싼다. LLM 이 쓴 글(reason)은 한 줄로 줄인다.
- 제안: 초안이 생기면 결과 카드를 먼저 내고, 그 뒤에(멈춤 요청이 없을 때) 선후 관계·빠진 작업 제안을 만들어
  (agent.import_proposals — LLM 은 묶음마다 한 번, 간격은 코드가 센다) 초안의 검토 칸에 붙이고 결과(proposals: 수 · notes 의
  한 줄)로 알린다. 시작할 때 한 줄 안내(notice)를 낸다. 결과 카드에는 제안 줄이 없다(카드는 이미 화면에 나갔고, 낸 카드를 고쳐
  다시 내는 길이 없다 — 제안은 초안 검토 창에서 본다). 제안은 일정에 넣지 않는다 — 사용자가 초안 검토에서 고른다.
  제안 단계에서 무슨 일이 나도(LLM 실패·저장 실패) 가져오기는 그대로다.
"""

import asyncio
import logging
import re
from dataclasses import dataclass, replace
from datetime import date
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, ValidationError
from sqlalchemy import func, select
from sqlalchemy.exc import SQLAlchemyError

import app.tools.generate as package
from app.agent import must_ask
from app.agent.events import AgentEvent
from app.agent.generation import GenResult, generate
from app.agent.generation_steps import PROMPTS, strict_object
from app.agent.import_proposals import propose
from app.agent.review import Proposals
from app.core.cpm import ScheduleError
from app.core.model import CalendarSpec, Schedule
from app.domains.loader import UnknownDomain
from app.files import schedule_cells as cells
from app.files import schedule_import as imports
from app.files import schedule_reading as reading
from app.files.schedule_import import (
    _ANGLES,
    COLUMNS,
    FIRST_ROW,
    UNREAD,
    Grid,
    ImportedRow,
    ImportedRows,
    ImportProblem,
    Layout,
    Plan,
    Table,
    Timeline,
)
from app.files.schedule_import import data_block as _data
from app.llm.client import LlmClient, LlmFailed, LlmNotReady
from app.store import import_readings
from app.store.drafts import get_draft, set_proposals
from app.store.questionnaires import Question, QuestionOption
from app.store.schedules import run as run_schedule
from app.store.tables import FileRow, ImportReading, ScheduleDraft
from app.tools.context import ToolContext, ToolError
from app.tools.generate.run import RunOut, result_card
from app.tools.generate.run import _out as run_out
from app.tools.registry import call, tool

logger = logging.getLogger(__name__)

NEED_LEVEL = "가져오려면 분야(domain)와 정밀도(level)를 정해 주세요. 정밀도는 액티비티 수(rows)에 맞게 고릅니다."
ASK_TITLE = "공정표 가져오기 — 빈 칸 확인"
LAYOUT_FALLBACK = "표 읽는 법을 판단하지 못해 첫 줄을 머리줄로 읽었습니다."
NEXT_AFTER_CHECK = (  # 확인 결과에 붙는 다음 할 일(I1: 모델이 확인만 되풀이하지 않게)
    "요약 카드를 띄웠다. 카드 내용을 한두 문장으로 말하고 턴을 끝낸다 — 같은 인자로 다시 부르지 않는다. "
    "카드를 확인해 달라고 청하고 이 턴에는 가져오지 않는다(이 턴의 confirmed=true 는 실행되지 않는다). 사용자가 다음 턴에 "
    "[일정 초안으로 가져오기]를 누르거나 가져오라고 하면 그때 confirmed=true 와 domain·level, 위 reading_id 그대로 다시 부른다"
    "(domain·level 은 위 값이 카드에 보인 기본값이다 — 대화에서 따로 정했으면 그것). 가져오면 초안을 만들고 멈춘다 — "
    "사용자가 [초안 검토]나 [이대로 저장 요청]으로 저장을 요청한다."
)
NEXT_AFTER_ASK = "질문지가 제출되면 confirmed=true 와 같은 domain·level, 이 reading_id, answers·assumed 를 넣어 다시 부른다."
RECHECKED = "앞서 확인한 읽기를 쓸 수 없어 다시 읽었습니다. 아래 내용을 확인해 주세요."
BAD_START = "시작 연·월을 읽지 못했습니다 — 2027-03 꼴로 알려 주세요."
NOT_IMPORTABLE = "표 파일(csv·tsv·xlsx)·그림(png·jpg·webp)·PDF 만 공정표로 가져올 수 있습니다."
PATHS = {"table": "table", "sheet": "table", "image": "picture", "pdf": "pdf"}  # 파일 종류(kind) → 읽는 길(읽기의 kind)
READ_WORD = {"picture": "사진", "pdf": "PDF"}
ANCHOR_TITLE = "공정표 가져오기 — 시작 연·월 확인"
ANCHOR_QUESTION = {
    "id": "timeline_start", "group": "날짜", "question": "이 일정의 시작 연·월은 언제인가요? (예: 2027년 3월)",
    "why": "눈금에 연도가 없어 날짜를 정할 수 없습니다", "options": [], "allow_free": True,
    "assumption": "날짜 없이 가져옵니다",
}
NEXT_AFTER_ANCHOR = ("답을 받으면 confirmed=false 와 이 reading_id, `timeline_start`(답한 달의 1일, YYYY-MM-DD)를 넣어 다시 부른다. "
                     "답하지 않았으면 `timeline_unknown=true` 로 다시 부른다.")
WEEK_TITLE = "공정표 가져오기 — 주 근무일 확인"
WEEK_ID = "import_week_{}"  # 파일 id — 카드의 질문 id(사용자에게 보이지 않는다). 답 읽기가 이 카드 뒤의 답만 본다
WEEK_QUESTION = "「{}」 파일의 일정은 한 주에 며칠 일하나요?"  # 파일 이름(60자) — 답 글의 줄을 코드가 이 글로 찾는다
WEEK_UNANSWERED = "달력: 주 {}일(추천값 — 답하지 않음)"
READ_NOTE = "작업 {}개의 이름·기간·날짜는 {}에서 읽은 값입니다 — 초안 검토에서 확인하세요"
TICKS_NOTE = "작업 {}개의 날짜는 눈금 머리글에서 판단한 시작일({}) 기준으로 정한 값입니다 — 초안 검토에서 확인하세요"
READ_DATES_NOTE = "{}에서 읽은 날짜입니다 — 가져오기 전에 아래 값을 확인하세요(가져온 뒤 초안 검토에서는 시작을 늦추기만 할 수 있습니다)"
READ_LABELS = ("이름", "기간", "시작일", "종료일", "선행", "WBS")  # 판독 카드의 「찾은 열」 이름표
PREVIEW_SHOWN = 10  # 판독 카드에 미리 보일 줄 수
PREVIEW_ROWS = 20  # 판단에 보여 줄 앞 행 수(숫자는 코드가 센 통계로 따로 준다)
MAP_COLS, MAP_CELL = 60, 60  # 열 대응 판단에 보일 열 수 · 칸(열 이름·값) 글자 수 — 넘으면 「 … (+n)」(값은 코드가 그대로 읽는다)
NOTES_SHOWN = 5  # 카드에 보일 알림 줄 수(더 있으면 「외 n개」)
NOTES_OUT = 20  # 도구 결과(ImportOut.notes)에 실을 알림 줄 수 — 전부는 읽기(import_readings)에 남는다
MEMO_OUT = 60  # 도구 결과에 실을 「판독 메모」 한 줄의 글자 수(그림 속 글을 판독 LLM 이 옮긴 글 — 전체는 카드·읽기에만)
REASON_CHARS = 200  # LLM 이 쓴 까닭(reason)의 글자 수(한 줄로 접은 뒤)
LINE_SLACK = 40  # 사전 검사에서 제목·머리 줄 몫으로 봐주는 줄 수(정확한 작업 수 검사는 convert)
TOO_MANY_LINES = "표가 {}줄입니다. 한 번에 작업 " + f"{imports.MAX_ACTIVITIES}개까지 가져올 수 있습니다 — 표를 나눠 주세요."
NO_NAME_COLUMN = "작업 이름 열을 찾지 못해 가져올 수 없습니다. {}열: {} — 어느 열이 작업 이름인지 알려 주시면 다시 읽겠습니다."
NAMES_SHOWN = 10  # 이름 열을 못 찾았을 때 알려 줄 열 이름 수
DIFFS_SHOWN = 10  # ImportOut.dates 에 실을 원본과 다른 날짜 수
LINES_SHOWN = 10  # 같은 꼴 알림을 묶을 때 적을 행 번호 수
_ROW_NOTE = re.compile(r"(\d+)행 (.+)", re.DOTALL)  # 「n행 …」 알림
OFF_DAY_NOTE = ("원본 날짜가 쉬는 날인 작업이 {}개 있습니다(예: {}). 이 프로젝트 달력의 근무일로 옮겨 견주었습니다 — "
                "원본이 다른 달력(예: 주 6일)을 쓴다면 달력 설정을 확인해 주세요.")
NOT_COMPARED = "원본 날짜와 견주지 못했습니다"
SIDE_WORD = {"start": "시작", "finish": "종료"}
PROPOSED = "선후 관계 제안 {}개 · 빠진 작업 제안 {}개 — 초안 검토에서 고릅니다"
NONE_PROPOSED = "선후 관계·빠진 작업 제안이 없습니다"
PROPOSALS_DROPPED = " · 맞지 않아 버린 제안 {}개"
PROPOSALS_PARTIAL = " (일부 구간은 살펴보지 못했습니다)"
PROPOSING = "선후 관계와 빠진 작업을 살펴보는 중"  # 제안을 만들기 시작할 때의 한 줄 안내(notice)
NO_COUNTS = {"relations": 0, "activities": 0, "discarded": 0}
NO_PROPOSALS = "제안을 만들지 못했습니다 — 가져온 일정은 그대로입니다."
EXAMPLE_NAME = 30  # 알림(쉬는 날·원본 대조)에 넣는 작업 이름 글자 수(파일·판독에서 온 글 — 넘으면 「…」)
SOLVED_SHOWN = 20  # 확인 카드의 「LLM 이 해석한 칸」에 보일 줄 수(더 있으면 「외 n개」)
SOLVED_NOTE = "LLM 이 해석한 칸 {}개(예: {}) — 확인 카드의 값을 확인하세요"
UNREAD_DATES = "원본 날짜를 읽지 못한 작업 {}개 — 이 작업의 날짜는 원본과 견주지 못했습니다"
_CELLS_CUT = cells.CELLS_CUT.split("{", 1)[0]  # 「읽지 못한 칸이 n개로 많아 …」의 앞머리
_MISFIT_END = imports.MISFIT.rsplit("'", 1)[1]  # 「… — 기간 칸과 맞지 않아 쓰지 않았습니다」
JUDGE_MAX_TOKENS = 12000  # 판단 답의 한도. normal 기본(4000)이면 열 대응 답이 잘려 「표를 판단하지 못했습니다」가 잦다
ESTIMATE_RULES = (
    "- 파일 값은 그대로 쓴다: id·이름·WBS 와 파일에 있는 기간·선행은 코드가 파일 값으로 덮어쓴다.",
    "- '?' 인 칸만 정한다: 기간이 '?' 면 kind 와 od(근무일), 선행이 '?' 면 predecessors(이 표의 id 만).",
    "- '?' 칸이 있는 행만 activities 에 내면 된다(id 그대로). 새 액티비티(착공·준공 마일스톤 포함)는 더하지 않는다 — 더해도 버린다.",
    "- 날짜는 내지 않는다. 파일의 날짜도 코드가 다룬다.",
)
_NULLABLE = {"type": ["string", "null"]}
_QUESTION = strict_object({
    "id": {"type": "string"}, "group": {"type": "string"}, "question": {"type": "string"}, "why": {"type": "string"},
    "options": {"type": "array", "items": strict_object({
        "value": {"type": "string"}, "label": {"type": "string"}, "hint": _NULLABLE, "recommended": {"type": "boolean"},
    })},
    "allow_free": {"type": "boolean"}, "assumption": {"type": "string"},
})
_UNIT = {"type": "string", "enum": ["day", "week", "month"]}
_TIMELINE = strict_object({
    "first_col": {"type": "string"}, "last_col": {"type": "string"}, "date_row": {"type": "integer"}, "unit": _UNIT,
    "anchor_date": _NULLABLE,
})
_LAYOUT = strict_object({  # files.schedule_import.Layout 의 칸 전부
    "sheet": _NULLABLE, "header_rows": {"type": "array", "items": {"type": "integer"}}, "data_start": {"type": "integer"},
    "skip_if_blank_col": _NULLABLE, "group_rows": {"type": "boolean"},
    "timeline": {"anyOf": [_TIMELINE, {"type": "null"}]}, "duration_unit": _UNIT,
    "duration_basis": {"type": "string", "enum": ["work", "calendar"]},
    "date_order": {"type": "string", "enum": ["ymd", "mdy", "dmy"]},
    "pred_style": {"type": "string", "enum": ["spaced", "attached"]},
})
DETECT_SCHEMA = strict_object({"is_schedule": {"type": "boolean"}, "reason": {"type": "string"}, "layout": _LAYOUT})
PLAN_SCHEMA = strict_object({
    **dict.fromkeys(COLUMNS, _NULLABLE),
    "blanks": {"type": "string", "enum": ["ask", "estimate"]},
    "questions": {"type": "array", "items": _QUESTION},
    "start_constraint": {"type": "boolean"}, "finish_constraint": {"type": "boolean"}, "reason": {"type": "string"},
})


class AnswerIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    question: str
    answer: str


class AssumedIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    question: str
    assumption: str


class ColumnsIn(BaseModel):
    """확인 단계가 돌려준 columns(열 대응 + 파일 날짜를 제약으로 둘지) 그대로."""

    model_config = ConfigDict(extra="forbid")

    id_col: str | None = None
    name_col: str | None = None
    wbs_col: str | None = None
    duration_col: str | None = None
    pred_col: str | None = None
    start_col: str | None = None
    finish_col: str | None = None
    resource_col: str | None = None
    start_constraint: bool = False
    finish_constraint: bool = False


class ImportIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    file_id: int = Field(description="파일 id(#번호) — 표(csv·tsv·xlsx)·그림·PDF")
    sheet: str | None = Field(default=None, description="엑셀 시트 이름. null 이면 첫 시트")
    confirmed: bool = Field(
        default=False, description="사용자가 가져오기를 고르거나 가져오라고 했을 때만 true. false 면 확인(요약 카드)만"
    )
    domain: str | None = Field(
        default=None, description="가져올 때: 분야 id(예: construction, manufacturing, rnd, permitting, procurement, general 등)"
    )
    level: Literal["L1", "L2", "L3", "L4", "L5"] | None = Field(
        default=None, description="가져올 때: 정밀도(액티비티 수에 맞게)"
    )
    answers: list[AnswerIn] = Field(default_factory=list, description="질문지에 답한 것 [{question, answer}]")
    assumed: list[AssumedIn] = Field(default_factory=list, description="답하지 않아 가정한 것 [{question, assumption}]")
    columns: ColumnsIn | None = Field(
        default=None, description="넣지 않는다 — 열 대응은 확인한 읽기(reading_id)에 있다. 예전 확인 카드의 단추가 쓰는 칸이다"
    )
    reading_id: int | None = Field(
        default=None, description="확인 결과의 reading_id 그대로. 가져올 때 주면 확인 카드가 보인 읽기 그대로 가져온다"
    )
    timeline_start: date | None = Field(
        default=None, description="시작 연·월 질문의 답(그 달의 1일, YYYY-MM-DD) — confirmed=false·reading_id 와 함께"
    )
    timeline_unknown: bool = Field(default=False, description="시작 연·월 질문에 답하지 않았다 — 날짜 없이 읽는다")


class ImportOut(BaseModel):
    step: Literal["checked", "asked", "drafted"]  # 확인만 · 질문을 열고 멈춤 · 초안을 만들고 결과 카드에서 멈춤
    is_schedule: bool
    reason: str  # 에이전트 판단의 까닭
    file_id: int
    sheet: str | None
    sheets: list[str]  # 엑셀의 시트 이름들(csv 는 [])
    rows: int  # 코드가 센 액티비티 행 수
    columns_found: list[str]
    missing: list[str]
    columns: dict | None = None  # 표 파일: 열 대응·날짜 판단(카드와 같다)
    reading_id: int | None = None  # 확인한 읽기 — 가져올 때 그대로 넘긴다(공정표가 아니면 None)
    read_by: Literal["file", "llm"] | None = None  # 누가 읽었나: 코드가 파일에서 · 판독(행이 하나라도 판독이면 llm)
    domain: str | None = None  # checked(공정표): 카드에 보인 가져오기 기본 분야(files.schedule_import.defaults)
    level: str | None = None  # checked(공정표): 카드에 보인 가져오기 기본 정밀도
    next: str | None = None  # checked(공정표)·asked: 다음에 할 일(같은 인자로 다시 부르지 않는다)
    questionnaire: dict | None = None  # asked: ask.questionnaire 의 결과
    draft: RunOut | None = None  # drafted: generate.run 과 같은 모양(가정의 source "추정" = 추정한 칸)
    # drafted: 원본 대조 {compared: 대조한 파일 날짜 수, differ: 날짜가 다른 작업 수, items: 다른 날짜 앞 10개,
    # unread: 원본 시작·종료 칸을 읽지 못한 작업 수}. 초안이 없거나 파일에 날짜가 하나도 없으면 None
    dates: dict | None = None
    # drafted: 초안에 붙인 제안의 수 {relations, activities, discarded(맞지 않아 버린 수)} — 내용은 초안 검토에서 본다.
    # 제안을 만들지 않았으면(초안 없음·멈춤) None
    proposals: dict | None = None
    # 알릴 것(비운 칸·건너뛴 것·원본 대조·제안) — 카드와 같은 글, 앞 NOTES_OUT 줄. 맨 뒤에 둔다: 도구 결과가 길어 잘려도 draft·dates 가 남게
    notes: list[str] = Field(default_factory=list)


@dataclass(frozen=True)
class Detected:
    is_schedule: bool
    reason: str
    layout: Layout  # 쓸 표 읽는 법(답에 없거나 쓸 수 없으면 FIRST_ROW)
    fell_back: bool  # 양식 답이 있었는데 쓸 수 없어 FIRST_ROW 로 읽었다(카드 알림)
    move_to: str | None = None  # 첫 판단이 가리킨 다른(있는) 시트 — 그 시트로 옮겨 다시 판단한다


def _shown_cell(text: str) -> str:
    """열 대응 판단에 보일 칸 글(열 이름·값): MAP_CELL 자까지."""
    return imports._clip(text, MAP_CELL)


def _shown_cells(cells: list[str]) -> str:
    """한 줄: 앞 MAP_COLS 칸만(넘으면 「 … (+n)」)."""
    return imports._first([_shown_cell(c) for c in cells[:MAP_COLS + 1]] + cells[MAP_COLS + 1:], MAP_COLS, " | ")


def _preview(table: Table) -> str:
    """열 이름과 앞 PREVIEW_ROWS 행 — 받은 표가 아무리 넓어도 열 MAP_COLS 개·칸 MAP_CELL 자까지만 보인다."""
    lines = [f"파일: {table.title}", "열: " + _shown_cells(table.header), f"앞 {PREVIEW_ROWS}행:"]
    return "\n".join(lines + [_shown_cells(cells) for _, cells in table.rows[:PREVIEW_ROWS]])


def _stats(table: Table) -> str:
    """앞 MAP_COLS 열의 통계(코드가 센다). 더 있는 열은 수만 적는다."""
    lines = [f"열마다 값이 있는 칸(코드가 셈, 전체 {len(table.rows)}행):"]
    for i, name in enumerate(table.header[:MAP_COLS]):
        values = [cells[i] for _, cells in table.rows if i < len(cells) and cells[i]]
        samples = ", ".join(_shown_cell(v) for v in list(dict.fromkeys(values))[:3])
        lines.append(f"- {_shown_cell(name)}: 값 {len(values)} · 빈 칸 {len(table.rows) - len(values)}"
                     + (f" · 예: {samples}" if samples else ""))
    if (more := len(table.header) - MAP_COLS) > 0:
        lines.append(f"… (+{more})")
    return "\n".join(lines)


async def _judge(llm: LlmClient, prompt: str, user: str, schema: dict, ctx: ToolContext) -> object:
    """에이전트 판단 한 번(normal, strict JSON). 답을 읽지 못하면 ImportProblem, LLM 실패는 그대로 올라간다."""
    system = (PROMPTS / f"{prompt}.md").read_text(encoding="utf-8")
    messages = [{"role": "system", "content": system}, {"role": "user", "content": user}]
    reply = await llm.chat("normal", messages, json_schema=schema, chat_session_id=ctx.chat_session_id,
                           max_tokens=JUDGE_MAX_TOKENS)
    if reply.parsed is None or reply.finish_reason == "length":
        raise ImportProblem(UNREAD)
    return reply.parsed


def _layout(parsed: dict, grid: Grid, follow: bool) -> tuple[Layout, bool, str | None]:
    """(쓸 양식, 첫 줄 머리로 돌아갔나, 옮겨 갈 시트). 답에 layout 이 없으면(옛 꼴) 말없이 FIRST_ROW.
    follow(첫 판단 · 사용자가 시트를 주지 않음)면 sheet 가 지금이 아닌 있는 시트일 때 나머지 칸은 보지 않고 그 시트로
    옮기고, 없는 시트면 FIRST_ROW 로 돌아간다. follow 가 아니면 sheet 칸은 무시한다. 나머지 칸은 layout_from 이 지금
    격자로 검사한다(거르면 FIRST_ROW 로 돌아간다)."""
    if "layout" not in parsed:
        return FIRST_ROW, False, None
    raw = parsed["layout"]
    sheet = raw.get("sheet") if isinstance(raw, dict) else None
    if follow and sheet is not None and sheet != grid.sheet:
        return (FIRST_ROW, False, sheet) if sheet in grid.sheets else (FIRST_ROW, True, None)
    got = imports.layout_from({**raw, "sheet": None} if isinstance(raw, dict) else raw, grid)
    return (FIRST_ROW, True, None) if got is None else (got, False, None)


async def _detect(llm: LlmClient, grid: Grid, ctx: ToolContext, follow: bool) -> Detected:
    """표가 공정표인가 + 표 읽는 법(에이전트 판단 한 번, prompts/import_detect.md). 격자 글만 보여 준다."""
    parsed = await _judge(llm, "import_detect", _data(imports.grid_text(grid)), DETECT_SCHEMA, ctx)
    if not (isinstance(parsed, dict) and isinstance(parsed.get("is_schedule"), bool)):
        raise ImportProblem(UNREAD)
    return Detected(parsed["is_schedule"], str(parsed.get("reason") or ""), *_layout(parsed, grid, follow))


def _table(grid: Grid, layout: Layout) -> Table:
    """격자 → 표. 기본 양식(첫 줄 머리)이면 병합 칸을 채우지 않는다 — 지금의 첫 줄 머리 표와 같은 값으로 읽는다."""
    if layout.model_copy(update={"sheet": None}) == FIRST_ROW:
        grid = replace(grid, merges=())
    return imports.table_from(grid, layout)


def _grouped(notes: list[str]) -> list[str]:
    """같은 꼴(「n행 …」 뒤 글이 같은) 알림을 한 줄로 묶는다: 「… — 18개 행: 6, 13, … 외 8행」(처음 나온 자리에)."""
    lines: dict[str, list[str]] = {}
    for note in notes:
        m = _ROW_NOTE.fullmatch(note)
        lines.setdefault(m[2] if m else note, []).extend([m[1]] if m else [])
    out = []
    for text, rows in lines.items():
        if len(rows) > 1:
            more = f" 외 {len(rows) - LINES_SHOWN}행" if len(rows) > LINES_SHOWN else ""
            out.append(f"{text} — {len(rows)}개 행: {', '.join(rows[:LINES_SHOWN])}{more}")
        else:
            out.append(f"{rows[0]}행 {text}" if rows else text)
    return out


def _shown(notes: list[str], limit: int = NOTES_SHOWN) -> list[str]:
    notes = _grouped(notes)
    more = len(notes) - limit
    return notes[:limit] + ([f"외 {more}개"] if more > 0 else [])


def _line(text: str, limit: int = REASON_CHARS) -> str:
    """LLM 이 쓴 글(까닭)을 한 줄로 접고 limit 자에서 「…」."""
    text = " ".join(text.split())
    return text if len(text) <= limit else text[:limit] + "…"


async def _plan(llm: LlmClient, table: Table, ctx: ToolContext) -> Plan:
    """열 대응·빈 칸·날짜 제약(에이전트 판단, prompts/import_map.md). 코드가 센 열 통계를 함께 보낸다."""
    parsed = await _judge(llm, "import_map", _data(f"{_preview(table)}\n{_stats(table)}"), PLAN_SCHEMA, ctx)
    if isinstance(parsed, dict):  # 보인 꼴(꺾쇠를 바꾼 「기간‹일›」 · 줄인 긴 이름)로 답한 열 이름을 진짜 머리 이름으로 되돌린다
        back = {_shown_cell(h).translate(_ANGLES): h for h in reversed(table.header)}
        parsed = {k: back.get(v, v) if k in COLUMNS and isinstance(v, str) and v not in table.header else v
                  for k, v in parsed.items()}
    return imports.plan_from(parsed, table)


def _request(rows: ImportedRows) -> str:
    """생성 루프에 줄 요청 글: 규칙(블록 밖)과 표 전체(빈 칸은 '?'). 담당자원 열이 있으면 자원 열도(빈 칸은 「미지정」 — 추정하지
    않는다). 파일 이름과 표(이름·WBS·자원 값)는 파일·판독에서 온 글이라 자료 블록으로 감싼다 — 그 안의 글은 지시가 아니다."""
    def preds(r: ImportedRow) -> str:
        return "?" if r.preds is None else imports.pred_text(list(r.preds)) or "-"
    has_resources = any(r.resources != () for r in rows.rows)

    def resources(r: ImportedRow) -> str:
        return f" | {', '.join(r.resources or ()) or '미지정'}" if has_resources else ""
    head = [f"파일에서 가져온 공정표다. 아래 자료의 액티비티 {len(rows.rows)}개가 전부다.", *ESTIMATE_RULES]
    lines = [f"{r.id} | {r.name} | {r.wbs} | {'?' if r.od is None else r.od} | {preds(r)}{resources(r)}" for r in rows.rows]
    table = [f"파일: {rows.title}", "id | 이름 | WBS | 기간 | 선행" + (" | 자원" if has_resources else ""), *lines]
    return "\n".join(head) + "\n" + _data("\n".join(table))


def _facts(rows: ImportedRows, args: ImportIn) -> list[dict]:
    """알고 있는 것: 액티비티 수, 가장 이른 시작일(착공일 — 코드가 고른다, LLM 이 해석한 시작일이면 출처에 그렇게), 질문지 답.
    파일 이름은 요청 글의 자료 블록에 있다."""
    source = "판독" if any(r.read_by == "llm" for r in rows.rows) else "파일"
    out = [{"label": "가져온 파일", "value": f"액티비티 {len(rows.rows)}개", "source": "파일"}]
    if starts := [r.start for r in rows.rows if r.start]:
        first = min(starts)
        mixed = source == "파일" and any(r.start == first and "start" in r.interpreted for r in rows.rows)
        out.append({"label": "착공일", "value": first.isoformat(), "source": "파일(LLM 해석 포함)" if mixed else source})
    return out + [{"label": a.question, "value": a.answer, "source": "질문지"} for a in args.answers]


def _where(src: Table | FileRow) -> dict:
    """결과의 파일 자리: 표는 읽은 시트·모든 시트, 그림·PDF 는 파일뿐."""
    if isinstance(src, Table):
        return {"file_id": src.file_id, "sheet": src.sheet, "sheets": src.sheets}
    return {"file_id": src.id, "sheet": None, "sheets": []}


def _out(step: str, src: Table | FileRow, is_schedule: bool, reason: str, card: dict | None = None, *,
         notes: list[str] | None = None, **more) -> ImportOut:
    """도구 결과. card(요약 카드의 칸)가 없으면 행 수만(표의 줄 수). notes 는 알림 전부 — 앞 NOTES_OUT 줄만 싣고,
    「판독 메모」 줄은 MEMO_OUT 자로 줄인다(대화 모델이 읽는 글이다)."""
    card = card or {"rows": len(src.rows) if isinstance(src, Table) else 0, "columns_found": [], "missing": []}
    return ImportOut(step=step, is_schedule=is_schedule, reason=_line(reason), **_where(src), rows=card["rows"],
                     columns_found=card["columns_found"], missing=card["missing"], columns=card.get("columns"),
                     domain=card.get("domain"), level=card.get("level"), read_by=card.get("read_by"),
                     notes=_shown([imports.note_value(n, MEMO_OUT) if n.startswith(reading.MEMO) else n for n in notes or []],
                                  NOTES_OUT), **more)


async def _grid(ctx: ToolContext, file_id: int, sheet: str | None) -> Grid:
    """원본 전체를 격자로 읽는다(루프를 막지 않게). 내용 있는 줄이 작업 한도 + LINE_SLACK 을 넘으면 판단(LLM) 전에
    멈춘다(호출을 아끼는 거친 거르개 — 정확한 작업 수는 convert 가 센다)."""
    grid = await asyncio.to_thread(imports.read_grid, ctx.session, file_id, sheet)
    if len(grid.lines) > imports.MAX_ACTIVITIES + LINE_SLACK:
        raise ImportProblem(TOO_MANY_LINES.format(len(grid.lines)))
    return grid


def _name_known(table: Table, plan: Plan) -> None:
    """이름 열을 못 찾았으면 찾은 시트와 열 이름(앞 NAMES_SHOWN 개)을 알리고 멈춘다(ImportProblem)."""
    if table.index(plan.name_col) is not None:
        return
    more = len(table.header) - NAMES_SHOWN
    names = ", ".join(table.header[:NAMES_SHOWN]) + (f" 외 {more}개" if more > 0 else "")
    raise ImportProblem(NO_NAME_COLUMN.format(f"시트: {table.sheet} · " if table.sheet else "", names))


def _owner(ctx: ToolContext, row: FileRow) -> dict:
    """읽기를 묶는 것: 사용자·대화·파일과 그 내용(그때 활성이던 일정은 적어 두기만 한다 — 묶지 않는다)."""
    return {"user_id": ctx.user.id if ctx.user is not None else None, "chat_session_id": ctx.chat_session_id,
            "file_id": row.id, "sha256": row.sha256}


class _Unusable(Exception):
    """확인한 읽기를 쓸 수 없다(없음·남의 것·쓰임·오래됨·파일이 바뀜·모양이 깨짐) — 까닭을 가르지 않고 다시 확인한다."""


def _found(ctx: ToolContext, row: FileRow, args: ImportIn) -> ImportReading | None:
    """쓸 읽기: reading_id 가 있으면 그것, 없으면 이 사용자·대화·파일(지금 내용)의 안 쓴 가장 새 읽기(확인 카드를 낸
    것만, 호출이 시트를 주었으면 그 시트의 것만). 둘 다 이 사용자·대화·파일의 것이고 아직 쓰지 않은 것만 — 아니면
    None(reading_id 가 가리키는 줄이 있는지는 드러내지 않는다)."""
    owner, path = _owner(ctx, row), PATHS[row.kind]
    if args.reading_id is None:
        return import_readings.latest_reading(ctx.session, **owner, kind=path, sheet=args.sheet)
    got = import_readings.find_reading(ctx.session, args.reading_id, **owner)
    return got if got is not None and got.kind == path else None


def _kept(ctx: ToolContext, row: FileRow, sheet: str | None, payload: dict, stored: ImportReading | None = None) -> int:
    """읽기를 저장하고(stored 가 있으면 그 줄을 고친다) id 를 준다."""
    if stored is not None:
        import_readings.set_payload(ctx.session, stored, payload)
        return stored.id
    return import_readings.save_reading(ctx.session, **_owner(ctx, row), schedule_id=ctx.schedule_id, sheet=sheet,
                                        kind=PATHS[row.kind], payload=payload)


def _skipped(rows: ImportedRows) -> list[dict]:
    """건너뛴 줄: 까닭·줄 수·그 줄의 글 예시(없으면 [])."""
    texts = dict(rows.skip_texts)
    return [{"reason": reason, "count": count, "examples": list(texts.get(reason, ()))} for reason, count in rows.skipped]


def _solved_cells(rows: ImportedRows) -> list[dict]:
    """읽기에 둘 해석(검증을 통과한 칸): [{line, field, value}]."""
    return [{"line": c.line, "field": c.field, "value": c.value} for c in rows.solved]


def _interpreted(rows: ImportedRows) -> dict:
    """카드의 해석한 칸: 수 · 앞 SOLVED_SHOWN 줄(더 있으면 「외 n개」)."""
    lines = cells.solved_lines(rows)
    more = len(lines) - SOLVED_SHOWN
    return {"count": len(lines), "lines": lines[:SOLVED_SHOWN] + ([f"외 {more}개"] if more > 0 else [])}


def _solved_note(rows: ImportedRows) -> list[str]:
    """도구 결과·결과 카드의 해석 한 줄(해석한 칸이 없으면 없음)."""
    lines = cells.solved_lines(rows)
    return [SOLVED_NOTE.format(len(lines), lines[0])] if lines else []


def _cells_first(notes: tuple[str, ...] | list[str]) -> list[str]:
    """해석에 관한 알림(받지 못함·잘림·기간과 맞지 않아 버림)을 앞으로 — 카드는 앞 NOTES_SHOWN 줄만 보인다(나머지 차례 그대로)."""
    def mine(n: str) -> bool:
        return n == cells.CELLS_FAILED or n.startswith(_CELLS_CUT) or n.endswith(_MISFIT_END)
    return [n for n in notes if mine(n)] + [n for n in notes if not mine(n)]


async def _interpret(ctx: ToolContext, llm: LlmClient, rows: ImportedRows, grid: Grid, layout: Layout) -> ImportedRows:
    """확인 단계의 칸 해석(못 읽은 칸이 없으면 부르지 않는다). LLM 이 준비되지 않았으면 해석 없이 CELLS_FAILED 만 — 카드는 낸다."""
    try:
        return await cells.interpret(llm, rows, cells.top_lines(grid, layout.data_start),
                                     chat_session_id=ctx.chat_session_id)
    except LlmNotReady:
        return replace(rows, notes=(*rows.notes, cells.CELLS_FAILED))


def _table_payload(layout: Layout, plan: Plan, fell_back: bool) -> dict:
    """표의 읽기: 양식·열 대응과, 가져올 때 다시 판단하지 않으려고 확인 때 받은 빈 칸 판단(물을지·질문·까닭)."""
    return {"layout": layout.model_dump(mode="json"),
            "columns": plan.model_dump(include={*COLUMNS, "start_constraint", "finish_constraint"}),
            "blanks": plan.blanks, "questions": plan.questions, "reason": plan.reason, "fell_back": fell_back}


def _lead(fell_back: bool) -> list[str]:
    return [LAYOUT_FALLBACK] if fell_back else []


def _table_card(ctx: ToolContext, row: FileRow, table: Table, plan: Plan, rows: ImportedRows, reason: str, payload: dict,
                stored: ImportReading | None = None, first: tuple[str, ...] = ()) -> ImportOut:
    """표의 확인 카드: 읽은 행(rows — convert 의 결과)을 기본 분야 달력으로 맞춘 숫자·알림을 싣고, 그 읽기를 저장한다.
    first 는 알림 맨 앞 줄."""
    card = imports.card(table, plan)
    card |= imports.defaults(ctx.session, ctx.schedule_id, card["rows"])  # 카드 단추가 쓸 기본 분야·정밀도(I1)
    # 빈 칸 수·알림은 기본 분야 달력으로 맞춘 뒤의 것(날짜에서 기간을 센 행은 빈 칸이 아니다) — 행 수·열은 읽은 그대로
    cal, why, answered = _week(ctx, row, rows, card["domain"])  # 주 근무일: 답 → 추천값(파일 날짜의 요일)
    settled = imports.settle(rows, cal)
    imports.check_blanks(settled)  # 추정을 부르기 전에 멈춘다(빈 칸 수는 열 대응에 달려 있다)
    told = [*_lead(payload["fell_back"]), *_cells_first(settled.notes)]
    notes = [*first, *told]
    rid = _kept(ctx, row, table.sheet, payload | {"notes": notes, "domain": card["domain"], "shown": True,
                                                  "days_per_week": cal.days_per_week}, stored)
    card |= {"blank_rows": settled.blanks, "read_by": settled.meta()["read_by"], "method": rows.method,
             "notes": _shown(notes), "skipped": _skipped(rows), "reading_id": rid}
    used = replace(rows, solved=settled.solved)  # settle 뒤 실제로 쓴 해석(기간과 맞지 않아 버린 칸 빼고) · 단위 낱말은 표의 것
    if used.solved:
        card["interpreted"] = _interpreted(used)
    ctx.emit(AgentEvent("card", {"kind": "schedule_file", **card}))
    if not answered:
        _ask_week(ctx, row, cal.days_per_week, why)
    return _out("checked", table, True, reason, card, notes=[*first, *_solved_note(used), *told], next=NEXT_AFTER_CHECK,
                reading_id=rid)


async def _ask_anchor(ctx: ToolContext, args: ImportIn) -> dict:
    asked = await call("ask.questionnaire", {"purpose": "generate", "title": ANCHOR_TITLE, "domain": args.domain,
                                             "level": args.level, "questions": [ANCHOR_QUESTION], "must": False}, ctx)
    if not asked.ok:
        raise ToolError(f"질문을 열지 못했습니다: {asked.error}")
    return asked.output or {}


async def _check_table(ctx: ToolContext, llm: LlmClient, row: FileRow, args: ImportIn,
                       first: tuple[str, ...] = ()) -> ImportOut:
    grid = await _grid(ctx, args.file_id, args.sheet)
    found = await _detect(llm, grid, ctx, follow=args.sheet is None)
    if found.move_to:  # 다른 시트: 그 시트로 한 번만 더 판단(이 답의 sheet 칸은 무시한다)
        grid = await _grid(ctx, args.file_id, found.move_to)
        found = await _detect(llm, grid, ctx, follow=False)
    table = await asyncio.to_thread(_table, grid, found.layout)  # 넓은 표는 오래 걸린다 — 루프를 막지 않게
    if not found.is_schedule:
        return _out("checked", table, False, found.reason)
    plan = await _plan(llm, table, ctx)
    _name_known(table, plan)
    # 건너뛴 줄·알림을 카드에 싣는다(가져올 수 없으면 여기서 ImportProblem — 묻기 전에 멈춘다)
    rows = await asyncio.to_thread(imports.convert, table, plan)
    rows = await _interpret(ctx, llm, rows, grid, found.layout)  # 못 읽은 칸만 LLM 이 해석(검증한 값 — 읽기에 둔다)
    payload = _table_payload(found.layout, plan, found.fell_back) | {"cells": _solved_cells(rows)}
    if not table.needs_anchor:
        return _table_card(ctx, row, table, plan, rows, found.reason, payload, first=first)
    # 눈금에 연도가 없다: 카드 대신 시작 연·월을 묻는다. 읽기(양식·열 대응·해석)는 저장해 두고 답이 오면 LLM 없이 다시 읽는다
    card = imports.card(table, plan)
    told = [*_lead(found.fell_back), *_cells_first(rows.notes)]
    rid = _kept(ctx, row, table.sheet, payload | {"notes": [*first, *told], "domain": None})
    return _out("asked", table, True, found.reason, card, notes=[*first, *_solved_note(rows), *told],
                questionnaire=await _ask_anchor(ctx, args), next=NEXT_AFTER_ANCHOR, reading_id=rid)


def _stored_table(grid: Grid, stored: object, anchor: date | None = None) -> tuple[Table, Plan, dict]:
    """저장한 양식·열 대응(stored — 읽기의 payload_json)으로 표를 다시 읽는다(LLM 없음, DB 를 보지 않는다 — 작업 스레드에서
    돈다) → (표, 열 대응·빈 칸 판단, 읽기 내용). anchor 가 있으면 눈금의
    첫날로 넣는다(읽기 내용에도) — 날짜가 범위 밖이면 ToolError(BAD_START). 읽기의 모양이 틀리면 _Unusable."""
    try:
        payload = dict(stored)
        layout = Layout.model_validate(payload["layout"])
        if anchor is not None and layout.timeline is not None:  # Timeline 의 날짜 범위 검사를 다시 거친다
            timeline = Timeline.model_validate({**layout.timeline.model_dump(), "anchor_date": anchor})
            if timeline.anchor_date is None:
                raise ToolError(BAD_START)
            layout = layout.model_copy(update={"timeline": timeline})
            payload["layout"] = layout.model_dump(mode="json")
        table = _table(grid, layout)
        plan = imports.plan_from({**payload["columns"], "blanks": payload["blanks"], "questions": payload["questions"],
                                  "reason": payload["reason"]}, table)
        payload["fell_back"] = bool(payload["fell_back"])
    except (KeyError, TypeError, ValidationError, ImportProblem):
        raise _Unusable from None
    return table, plan, payload


async def _check_answered(ctx: ToolContext, row: FileRow, args: ImportIn) -> ImportOut:
    """시작 연·월 답(또는 모름)을 받은 확인: LLM 없이 저장한 양식으로 다시 읽어 카드를 낸다. 답한 날은 눈금의 첫날
    (anchor_date)이 되고 그 날짜의 행은 판독이다. 모르면 날짜 없이(TICKS_UNREAD 알림)."""
    stored = _found(ctx, row, args)
    if stored is None:
        raise _Unusable
    grid = await _grid(ctx, args.file_id, stored.sheet)
    table, plan, payload = await asyncio.to_thread(_stored_table, grid, stored.payload_json,
                                                   None if args.timeline_unknown else args.timeline_start)
    _name_known(table, plan)
    rows = await asyncio.to_thread(imports.convert, table, plan)
    rows = cells.apply_cells(rows, payload.get("cells") or [])  # 확인 때 받은 해석을 다시 검증해 넣는다(LLM 없음)
    return _table_card(ctx, row, table, plan, rows, plan.reason, payload, stored)


def _read_card(rows: ImportedRows) -> dict:
    """판독한 행의 요약(코드가 센다): 행 수 · 값이 하나라도 있는 칸 · 기간·선행 가운데 값이 하나도 없는 것."""
    has = dict(zip(READ_LABELS, (True, any(r.od is not None for r in rows.rows), any(r.start for r in rows.rows),
                                 any(r.finish for r in rows.rows), any(r.preds for r in rows.rows),
                                 any(r.wbs != imports.ROOT for r in rows.rows)), strict=True))
    return {"rows": len(rows.rows), "columns_found": [label for label in READ_LABELS if has[label]],
            "missing": [label for label in ("기간", "선행") if not has[label]]}


def _read_lead(rows: ImportedRows, path: str) -> list[str]:
    """판독한 날짜가 있으면: 읽은 값이니 가져오기 전에 확인하라는 알림(맨 앞) — 가져온 뒤 초안 검토에서는 시작을 늦추기만 된다."""
    return [READ_DATES_NOTE.format(READ_WORD[path])] if any(r.start or r.finish for r in rows.rows) else []


async def _check_read(ctx: ToolContext, llm: LlmClient, row: FileRow, first: tuple[str, ...] = ()) -> ImportOut:
    """그림·PDF 의 확인: 판독하고(LLM 한 번), 공정표면 판독한 행을 저장해 미리보기 카드를 낸다."""
    path = PATHS[row.kind]
    read = await (reading.read_picture if path == "picture" else reading.read_pdf)(
        llm, row, chat_session_id=ctx.chat_session_id)
    if read.rows is None:
        return _out("checked", row, False, read.reason)
    rows = read.rows
    card = {"file_id": row.id, "sheet": None, **_read_card(rows)}
    card |= imports.defaults(ctx.session, ctx.schedule_id, card["rows"])
    cal, why, answered = _week(ctx, row, rows, card["domain"])  # 빈 칸 수·알림은 이 달력(답 → 추천값)으로 맞춘 뒤의 것
    settled = imports.settle(rows, cal)
    imports.check_blanks(settled)
    notes = [*first, *_read_lead(rows, path), *settled.notes]
    rid = _kept(ctx, row, None, {"rows": rows.to_json(), "reason": read.reason, "notes": notes, "domain": card["domain"],
                                 "shown": True, "days_per_week": cal.days_per_week})
    card |= {"read_by": "llm", "method": rows.method, "skipped": _skipped(rows), "notes": _shown(notes),
             "preview": [{"name": r.name, "od": r.od, "start": r.start.isoformat() if r.start else None,
                          "finish": r.finish.isoformat() if r.finish else None} for r in rows.rows[:PREVIEW_SHOWN]],
             "reading_id": rid, "over_limit": False, "blank_rows": settled.blanks, "blank_limit": imports.BLANK_LIMIT}
    ctx.emit(AgentEvent("card", {"kind": "schedule_file", **card}))
    if not answered:
        _ask_week(ctx, row, cal.days_per_week, why)
    return _out("checked", row, True, read.reason, card, notes=notes, next=NEXT_AFTER_CHECK, reading_id=rid)


async def _ask(ctx: ToolContext, args: ImportIn, plan: Plan, rows: ImportedRows) -> dict:
    prefilled = [{"label": "파일", "value": rows.title, "source": "파일"},
                 {"label": "액티비티", "value": f"{len(rows.rows)}개", "source": "파일"}]
    asked = await call("ask.questionnaire", {"purpose": "generate", "title": ASK_TITLE, "domain": args.domain,
                                             "level": args.level, "questions": plan.questions, "prefilled": prefilled,
                                             "must": False}, ctx)  # 파일의 빈 칸만 묻는다(두 질문은 새 일정 생성에만)
    if not asked.ok:
        raise ToolError(f"질문지를 열지 못했습니다: {asked.error}")
    return asked.output or {}


def _calendar(domain: str) -> CalendarSpec:
    try:
        return imports.calendar_of(domain)
    except UnknownDomain:
        raise ToolError(f"올바르지 않은 분야입니다: {domain}") from None


def _week_question(row: FileRow) -> str:
    return WEEK_QUESTION.format(imports.note_value(row.name, 60))


def week_answered(ctx: ToolContext, row: FileRow) -> must_ask.WeekReply:
    """이 대화에서 그 파일의 주 근무일 질문에 가장 나중에 한 답(코드가 답 글에서 읽는다). 이름이 같은 다른 파일의 답과 섞이지
    않게 그 파일의 질문 카드(id) 뒤 · 같은 글의 다른 카드 앞의 답만 본다."""
    return must_ask.week_answer(ctx.session, ctx.chat_session_id, WEEK_ID.format(row.id), _week_question(row),
                                card=True)


def _week(ctx: ToolContext, row: FileRow, rows: ImportedRows, domain: str) -> tuple[CalendarSpec, str, bool]:
    """확인 단계의 달력(분야 달력의 주 근무일을 읽은 답 → 추천값으로)·추천의 까닭·답이 왔는가(읽지 못한 답도 — 다시 묻지
    않는다. 그 알림은 가져올 때)."""
    base = _calendar(domain)
    recommended, why = imports.calendar_from(rows, base)
    got = week_answered(ctx, row)
    return (recommended if got.days is None else replace(base, days_per_week=got.days)), why, got.text is not None


def _ask_week(ctx: ToolContext, row: FileRow, days: int, why: str) -> None:
    """파일 카드 뒤에 주 근무일 질문 카드(주 5·6·7일, 추천에 recommended, 까닭 = why). 답 없이 가져오면 추천값."""
    options = [QuestionOption(value=str(n), label=f"주 {n}일", recommended=n == days) for n in must_ask.WEEK_DAYS]
    q = Question(id=WEEK_ID.format(row.id), group="달력", question=_week_question(row), why=why, options=options,
                 allow_free=False, assumption=f"추천값 주 {days}일로 가져옵니다")
    ctx.emit(AgentEvent("card", {"kind": "mini_questions", "title": WEEK_TITLE, "questions": [q.model_dump(mode="json")]}))


def _import_calendar(ctx: ToolContext, row: FileRow, rows: ImportedRows, domain: str,
                     stored: ImportReading | None) -> tuple[CalendarSpec, list[str]]:
    """가져오기의 달력과 알림: 답한 값, 아니면 확인 때 읽기에 실은 추천값(확인 카드와 분야가 다르면 같은 함수로 다시 셈 — 날짜
    없는 파일의 추천은 분야 기본값이다) + WEEK_UNANSWERED(읽지 못한 답이면 WEEK_UNREAD). 질문을 한 적 없는 읽기(읽기에 값이
    없음)는 분야 기본 달력, 알림 없음."""
    base = _calendar(domain)
    got = week_answered(ctx, row)
    if got.days is not None:
        return replace(base, days_per_week=got.days), []
    shown = (stored.payload_json or {}) if stored is not None else {}
    if "days_per_week" not in shown and got.text is None:  # 질문을 한 적 없는 읽기(배포 전·예전 열 대응 길) — 예전처럼
        return base, []
    kept = shown.get("days_per_week") if shown.get("domain") == domain else None  # 분야가 바뀌었으면 그 분야로 다시 센다
    n = kept if kept in must_ask.WEEK_DAYS else imports.calendar_from(rows, base)[0].days_per_week
    return replace(base, days_per_week=n), [must_ask.WEEK_UNREAD.format(n, "추천값") if got.unread else WEEK_UNANSWERED.format(n)]


def _compared(rows: ImportedRows, schedule: Schedule, conditions: list) -> tuple[dict | None, list[str]]:
    """원본 대조 → (ImportOut.dates, 결과 카드 알림). 초안을 화면과 같게 계산해 파일 날짜와 견준다. 원본 시작·종료 칸을
    읽지 못한 작업이 있으면 대조 줄 바로 뒤에 UNREAD_DATES(대조할 날짜가 없어도). 대조할 날짜가 없으면 (None, 그 줄만),
    계산하지 못하면(None, [NOT_COMPARED]) — 「날짜 없는 파일」과 구분한다."""
    try:
        cpm = run_schedule(schedule, [c.to_dict() for c in conditions])
    except ScheduleError:  # 달력 조건이 일할 날을 없앤 경우
        return None, [NOT_COMPARED]
    ids = {r.line: r.id for r in rows.rows}
    unread = len({ids[u.line] for u in rows.unread if u.field in ("start", "finish") and ids.get(u.line) in cpm.rows})
    gap = [UNREAD_DATES.format(unread)] if unread else []
    compared = sum((r.start is not None) + (r.finish is not None) for r in rows.rows if r.id in cpm.rows)
    if not compared:
        return None, gap
    items = imports.date_diffs(rows, cpm, schedule.calendar)
    dates = {"compared": compared, "differ": len({x["id"] for x in items}), "items": items[:DIFFS_SHOWN], "unread": unread}
    off = [r for r in imports.off_day_rows(rows, schedule.calendar) if r.id in cpm.rows]
    return dates, _date_line(dates) + gap + ([OFF_DAY_NOTE.format(len(off), _example(off[0].name))] if off else [])


def _example(name: str) -> str:
    """알림에 넣을 작업 이름: 줄바꿈·겹친 빈칸은 한 칸으로 접고 EXAMPLE_NAME 자에서 「…」."""
    name = " ".join(name.split())
    return name if len(name) <= EXAMPLE_NAME else name[:EXAMPLE_NAME] + "…"


def _date_line(dates: dict) -> list[str]:
    """결과 카드 notes 의 원본 대조 한 줄. 다른 작업은 이름으로(한 줄 EXAMPLE_NAME 자) — id 만으로는 무엇인지 알 수 없다."""
    if not dates["items"]:
        return [f"원본 날짜와 같습니다(날짜 {dates['compared']}개 대조)"]
    first, k = dates["items"][0], dates["differ"]
    return [f"원본과 날짜가 다른 작업 {k}개 — {_example(first['name'])} {SIDE_WORD[first['side']]} {first['days']:+d}일"
            + (" 외" if k > 1 else "")]


@dataclass(frozen=True)
class _Source:
    """가져올 것: 읽은 행(settle 전)과 그 출처."""

    src: Table | FileRow
    read: ImportedRows
    plan: Plan  # 표의 열 대응·빈 칸 판단(그림·PDF 는 기본값 — 묻지 않고 추정)
    card: dict  # 결과에 실을 행 수·찾은 열·빠진 것
    lead: list[str]  # 알림 맨 앞에 둘 것(양식을 못 읽음 · 판독한 날짜임)
    said: list[dict]  # 가정에 더할 「판독」 줄


def _read_said(rows: ImportedRows, value: str) -> list[dict]:
    return [{"label": "판독", "value": value, "source": "판독"}] if any(r.read_by == "llm" for r in rows.rows) else []


async def _table_source(ctx: ToolContext, args: ImportIn, stored: ImportReading | None) -> _Source:
    """표 파일에서 가져올 것(LLM 판단 없음). 읽기가 있으면 저장한 양식·열 대응으로 코드가 다시 읽는다(args.columns·sheet 는
    보지 않는다). 없으면 호출이 columns 를 넘긴 예전 길: 첫 줄 머리 + 그 열 대응(빈 칸은 묻지 않고 추정)."""
    if stored is None:
        table = await asyncio.to_thread(_table, await _grid(ctx, args.file_id, args.sheet), FIRST_ROW)
        plan = imports.plan_from(args.columns.model_dump(), table)
        lead: list[str] = []
        solved: object = []  # 예전 길은 해석하지 않는다
    else:
        table, plan, payload = await asyncio.to_thread(_stored_table, await _grid(ctx, args.file_id, stored.sheet),
                                                       stored.payload_json)
        lead = _lead(payload["fell_back"])
        solved = payload.get("cells") or []  # cells 가 없는 옛 읽기는 해석 없이
    _name_known(table, plan)
    read = await asyncio.to_thread(imports.convert, table, plan)  # 액티비티 400 한도는 여기서 — 추정 LLM 전
    read = cells.apply_cells(read, solved)  # 확인 때 받은 해석을 다시 검증해 넣는다(LLM 없음)
    anchor = table.layout.timeline.anchor_date if table.layout.timeline else None
    said = _read_said(read, TICKS_NOTE.format(sum(r.read_by == "llm" for r in read.rows), anchor))
    return _Source(table, read, plan, imports.card(table, plan), lead, said)


def _read_source(row: FileRow, stored: ImportReading) -> _Source:
    """그림·PDF 에서 가져올 것: 확인 때 판독해 저장한 행 그대로(LLM 을 다시 부르지 않는다)."""
    try:
        read = ImportedRows.from_json(stored.payload_json["rows"])
    except (KeyError, TypeError, ValueError):
        raise _Unusable from None
    path = PATHS[row.kind]
    said = _read_said(read, READ_NOTE.format(len(read.rows), READ_WORD[path]))
    return _Source(row, read, Plan(reason=str(stored.payload_json.get("reason") or "")), _read_card(read),
                   _read_lead(read, path), said)


def _release(ctx: ToolContext, stored: ImportReading | None) -> None:
    """잡았던 읽기를 풀어 준다. 풀다가 난 문제는 기록만 한다(지금 올라가는 예외·결과를 가리지 않는다)."""
    if stored is None:
        return
    try:
        import_readings.release(ctx.session, stored)
    except (SQLAlchemyError, OSError) as exc:  # 풀지 못해도 그 읽기는 쓰인 것으로 남을 뿐이다(다음에 다시 확인)
        logger.warning("읽기를 풀지 못했습니다: reading=%s (%s)", stored.id, type(exc).__name__)


def _last_draft(ctx: ToolContext) -> int | None:
    """이 대화의 지금 가장 새 초안의 id(없으면 0). 읽지 못하면 None."""
    try:
        mine = ScheduleDraft.chat_session_id == ctx.chat_session_id  # 대화 밖(None)이면 IS NULL
        return ctx.session.scalar(select(func.max(ScheduleDraft.id)).where(mine)) or 0
    except SQLAlchemyError:
        return None


async def _generated(ctx: ToolContext, llm: LlmClient, args: ImportIn, rows: ImportedRows, said: list[dict],
                     stored: ImportReading | None, calendar: CalendarSpec) -> GenResult:
    """settle 한 행으로 초안을 만든다. 읽기(stored)는 만들기 전에 한 번만 잡고(그 사이 쓰였으면 _Unusable), 초안이 하나도
    안 나왔거나 초안 줄이 생기기 전에 예외가 나면 풀어 준다 — 초안이 나온 뒤에는 무슨 일이 있어도 쓰인 것이다. 초안 줄이 생긴
    뒤에 난 예외로는 풀지 않는다(같은 읽기로 초안이 하나 더 생기지 않게) — 생겼는지 알 수 없을 때도 풀지 않는다."""
    if stored is not None and not import_readings.claim(ctx.session, stored):
        raise _Unusable
    before = _last_draft(ctx)
    facts = _facts(rows, args)
    assumed = [{"label": a.question, "value": a.assumption, "source": "가정"} for a in args.assumed]
    try:
        result = await generate(ctx, llm, domain=args.domain, level=args.level, request=_request(rows), facts=facts,
                                assumptions=[*assumed, *rows.source_notes(), *said], fixed=rows,
                                max_rounds=2, calendar=calendar)  # 파일 값이 많아 고칠 것이 적다
    except BaseException as exc:
        after = _last_draft(ctx)
        if before is not None and after == before:  # 초안 줄이 생기지 않았다
            _release(ctx, stored)
        if isinstance(exc, UnknownDomain):
            raise ToolError(f"올바르지 않은 분야입니다: {args.domain}") from None
        raise
    if result.draft_id is None:
        _release(ctx, stored)
    return result


def _proposal_lines(got: Proposals) -> list[str]:
    """제안 결과의 알림 줄. LLM 답을 하나도 받지 못했으면 NO_PROPOSALS, 제안이 0개인 정상 답은 NONE_PROPOSED."""
    a, b, d = len(got.relations), len(got.activities), got.discarded
    if got.failed:
        return [NO_PROPOSALS]
    line = (PROPOSED.format(a, b) if a or b else NONE_PROPOSED) + (PROPOSALS_DROPPED.format(d) if d else "")
    return [line + (PROPOSALS_PARTIAL if got.partial else "")]


async def _proposed(ctx: ToolContext, llm: LlmClient, draft_id: int) -> tuple[dict, list[str]]:
    """가져온 초안의 제안을 만들어 초안에 붙인다 → (ImportOut.proposals, 알림 줄). 제안은 일정에 넣지 않는다.
    이 단계는 가져오기를 실패시키지 않는다 — 무슨 예외든(LLM 밖의 것도) 기록하고 NO_PROPOSALS 로 알린다."""
    ctx.emit(AgentEvent("notice", {"text": PROPOSING, "transient": True}))  # 「하는 중」 안내 — 화면이 턴이 끝나면 지운다
    try:
        draft = get_draft(ctx.session, draft_id)
        got = await propose(ctx, llm, draft)
        if not set_proposals(ctx.session, draft, got.model_dump(exclude={"failed", "partial"})):
            return dict(NO_COUNTS), [NO_PROPOSALS]  # 그 사이 초안이 닫혔다(저장됐거나 승인 대기) — 제안을 붙이지 않는다
    except Exception as exc:  # noqa: BLE001 — 초안은 이미 있다: 제안 때문에 가져오기가 실패로 끝나지 않게
        logger.warning("제안을 만들지 못했습니다: draft=%s (%s)", draft_id, type(exc).__name__)
        try:
            ctx.session.rollback()
        except SQLAlchemyError:
            pass
        return dict(NO_COUNTS), [NO_PROPOSALS]
    counts = {"relations": len(got.relations), "activities": len(got.activities), "discarded": got.discarded}
    return counts, _proposal_lines(got)


async def _import(ctx: ToolContext, llm: LlmClient, row: FileRow, args: ImportIn,
                  stored: ImportReading | None) -> ImportOut:
    """가져오기(양식·열 대응을 정하는 LLM 호출 없음). stored(확인한 읽기)가 없으면 호출이 columns 를 넘긴 예전 표 길이다.
    읽기가 깨졌거나 그 사이 쓰였으면 _Unusable. 결과 카드는 초안이 있으면 검토 단추를 띄운다(reviewable — generate.run 과
    같다)와 원본 대조 줄 + 읽기·settle 알림을 싣고, 제안 호출보다 먼저 화면에 나간다(대화에 저장되는 것은 다른 도구
    사건처럼 도구가 끝날 때다 — agent.loop).
    도구 결과의 알림은 원본 대조 줄 · 제안 줄 뒤에 읽기·settle 알림을 잇는다."""
    _calendar(args.domain)  # 없는 분야면 읽기 전에 멈춘다
    got = await _table_source(ctx, args, stored) if PATHS[row.kind] == "table" else _read_source(row, stored)
    calendar, week = _import_calendar(ctx, row, got.read, args.domain, stored)
    rows = imports.settle(got.read, calendar)  # 실제로 쓰는 분야 달력으로 원본 날짜를 맞춘 뒤의 빈 칸으로 묻고 추정한다
    imports.check_blanks(rows)  # 빈 칸 150 한도 — 추정 LLM 전
    plan, card = got.plan, got.card | {"read_by": rows.meta()["read_by"]}
    rid = stored.id if stored is not None else None
    # 이 달력으로 다시 계산한 알림(확인 카드의 것은 기본 분야 달력 기준) — 맨 앞은 settle 뒤 실제로 쓴 해석 수
    notes = [*week, *_solved_note(rows), *got.lead, *_cells_first(rows.notes)]
    if rows.blanks and plan.blanks == "ask" and plan.questions and not (args.answers or args.assumed):
        return _out("asked", got.src, True, plan.reason, card, notes=notes, reading_id=rid, next=NEXT_AFTER_ASK,
                    questionnaire=await _ask(ctx, args, plan, rows))
    result = await _generated(ctx, llm, args, rows, got.said, stored, calendar)
    draft = run_out(result)
    made = result.draft_id is not None and result.schedule is not None
    dates, lines = _compared(rows, result.schedule, result.conditions) if made else (None, [])
    ctx.emit(result_card(draft, reviewable=draft.draft_id is not None, notes=_shown(lines + notes)))
    if draft.draft_id is None and not ctx.stop_requested():  # 초안이 하나도 없다 — generate.run 처럼 실패한 단계로(A2)
        raise ToolError(draft.reason or "일정 초안을 만들지 못했습니다.")
    proposals, proposed = await _proposed(ctx, llm, result.draft_id) if made and not ctx.stop_requested() else (None, [])
    told = lines + proposed + notes
    if stored is not None and made:  # 실제로 쓴 달력의 알림을 읽기에 남긴다
        import_readings.set_payload(ctx.session, stored, {**stored.payload_json, "notes": told, "domain": args.domain})
    return _out("drafted", got.src, True, plan.reason, card, notes=told, reading_id=rid, draft=draft, dates=dates,
                proposals=proposals)


async def _check(ctx: ToolContext, llm: LlmClient, row: FileRow, args: ImportIn, first: tuple[str, ...] = ()) -> ImportOut:
    """확인 단계(카드 또는 시작 연·월 묻기). first 는 알림 맨 앞 줄(다시 읽은 까닭)."""
    if PATHS[row.kind] != "table":
        return await _check_read(ctx, llm, row, first)
    return await _check_table(ctx, llm, row, args, first)


async def _run(ctx: ToolContext, llm: LlmClient, row: FileRow, args: ImportIn, confirmed: bool) -> ImportOut:
    """확인이냐 가져오기냐. 가져오라고 왔는데 쓸 읽기가 없으면(넘긴 reading_id 가 낡았거나, 빼고 왔는데 이 대화에 카드를 낸
    안 쓴 읽기가 없음) 오류로 끝내지 않고 확인 단계로 넘어가 새 카드를 띄운다 — 표도 그림·PDF 도. 읽기 없이 가져오는 것은
    호출이 columns 를 넘긴 표(예전 길)뿐이다."""
    answered = args.timeline_start is not None or args.timeline_unknown
    if not confirmed:
        if args.reading_id is not None and answered and PATHS[row.kind] == "table":
            return await _check_answered(ctx, row, args)
        return await _check(ctx, llm, row, args)
    stored = _found(ctx, row, args)
    if stored is not None and (stored.payload_json or {}).get("shown") is not True:  # 카드를 낸 적 없는 읽기(질문만 띄웠다)
        if answered and PATHS[row.kind] == "table":  # 시작 연·월 답을 가져오기 꼴(confirmed·answers)로 넘겼다 — 그 답으로 카드를 낸다
            return await _check_answered(ctx, row, args)
        raise _Unusable
    legacy = args.reading_id is None and args.columns is not None and PATHS[row.kind] == "table"
    if stored is None and not legacy:
        raise _Unusable
    return await _import(ctx, llm, row, args, stored)


@tool(
    "schedule.import",
    "공정표 파일을 일정 초안으로 가져온다 — 표 파일(csv·tsv·xlsx)은 코드가 읽고, 그림(png·jpg·webp)·PDF 는 판독한다. 먼저 "
    "confirmed=false 로 부르면 공정표인지 판단해, 공정표면 요약 카드(작업 수·찾은 칸·빠진 칸·[일정 초안으로 가져오기])를 "
    "대화에 띄우고 reading_id(확인한 읽기)를 준다 — 가져오지는 않는다. 눈금에 연도가 없는 간트는 카드 대신 시작 연·월을 묻는다"
    "(step asked, 결과의 next 대로 다시 부른다). 사용자가 가져오기를 고르거나 가져오라고 하면 confirmed=true 와 domain·level, "
    "확인 결과의 reading_id 그대로 다시 부른다 — 카드에 보인 읽기 그대로 가져온다(그 읽기를 쓸 수 없으면 가져오지 않고 다시 확인해 새 카드를 띄운다 — step checked). "
    "물을 빈 칸이 있으면 질문지를 열고 멈춘다(step asked) — 제출되면 reading_id·answers·assumed 를 넣어 다시 부른다. 아니면 "
    "빈 칸만 추정해 초안을 만들고 멈춘다(step drafted, draft) — 사용자가 [초안 검토]나 [이대로 저장 요청]으로 저장을 요청한다"
    "(이 도구는 승인함에 내지 않고, 저장했다고 말하지 않는다). 파일 값은 그대로 두고(코드가 못 읽은 날짜·기간 칸은 LLM 이 "
    "해석해 검증한 값 — 확인 카드에 보인다), 추정한 칸은 가정(source 추정)에, "
    "판독한 값은 가정(source 판독)에 남는다. 날짜는 코드가 계산하고 원본 날짜와의 대조는 dates·notes 에 있다. 가져온 뒤 선후 "
    "관계·빠진 작업 제안을 초안에 붙인다(proposals 는 그 수) — 제안은 아직 일정에 들어가지 않았고 사용자가 초안 검토에서 고른다.",
    mutates=True,
)
async def import_schedule(args: ImportIn, ctx: ToolContext) -> ImportOut:
    ctx.require_editor()  # 현장 관리자는 새 일정을 만들 수 없다(F4) — 가져오기 자체를 막는다
    # 질문지 답(answers·assumed)을 넣어 다시 부른 것은 가져오기다 — confirmed 를 빠뜨려도 확인 단계로 되돌아가지 않는다(I1).
    confirmed = args.confirmed or bool(args.answers or args.assumed)
    if confirmed and (args.domain is None or args.level is None):
        raise ToolError(NEED_LEVEL)
    llm = package.client_for(ctx)
    try:
        row = imports.file_row(ctx.session, args.file_id)
        if row.kind not in PATHS:  # 길은 올릴 때 내용으로 가린 종류로 정한다(확장자가 아니다)
            raise ToolError(NOT_IMPORTABLE)
        try:
            return await _run(ctx, llm, row, args, confirmed)
        except _Unusable:  # 까닭을 가르지 않고 다시 읽어 새 카드를 띄운다(모델·사용자에게 오류 글을 내지 않는다)
            return await _check(ctx, llm, row, args, (RECHECKED,))
    except ImportProblem as e:
        raise ToolError(e.message) from None
    except LlmNotReady as e:
        raise ToolError(e.message) from None
    except LlmFailed as e:
        raise ToolError(e.error.message) from None
