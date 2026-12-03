"""두 질문 항상 묻기: 새 일정을 만들 때 「꼭 들어가야 하는 작업」「꼭 지켜야 하는 날짜」는 늘 묻는다. 셋째로 「주 근무일」
(주 5·6·7일, 분야 기본값에 권장)을 함께 붙인다 — 그 답은 코드가 대화에서 읽어(generation_week) 생성의 calendar 입력 조건이 된다.

질문 글은 코드의 상수다(에이전트가 만들지 않는다 — 같은 id 로 만든 질문은 늘 버린다). ask.questionnaire 가 일정 만들기(purpose generate) 질문 끝에 붙이고
(with_must), 루프는 이 대화에서 두 질문이 나간 적이 없으면 generate.run 을 실행하지 않는다(asked · gates.generate_refusal).
답으로 무엇을 하는지(필수 작업·못 박는 날짜)는 생성 쪽이 정한다.
"""

import json
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import datetime

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.store import chats
from app.store.questionnaires import Question, QuestionOption
from app.store.tables import (
    QuestionnaireRecord,
    ScheduleDraft,
    WorkflowRun,
    WorkflowStep,
)

MUST_ACTIVITIES, MUST_DATES = "must_activities", "must_dates"
MUST_QUESTIONS: tuple[Question, Question] = (
    Question(id=MUST_ACTIVITIES, group="꼭 지킬 것", question="꼭 들어가야 하는 작업이 있나요?",
             why="빠지면 안 되는 작업을 초안에 반드시 넣습니다", options=[], allow_free=True,
             assumption="없음 — 분야 기준으로 구성합니다"),
    Question(id=MUST_DATES, group="꼭 지킬 것",
             question="꼭 지켜야 하는 날짜가 있나요? (예: 심의 3월 15일 시작, 완료일 11월 30일까지)",
             why="그 날짜를 못 박고 일정을 계산합니다", options=[], allow_free=True, assumption="없음"),
)
_MUST_IDS = frozenset({MUST_ACTIVITIES, MUST_DATES})  # asked 가 보는 두 질문(주 근무일은 보지 않는다 — 예전 대화도 물은 것으로)
MUST_WEEK = "must_week_days"
WEEK_QUESTION = "이 일정은 한 주에 며칠 일하나요?"  # 답 글의 줄을 코드가 이 글로 찾는다(generation_week)

# 주 근무일 답 읽기: 질문 카드의 답 글(화면 MiniQuestionsCard.answerText 의 고정 꼴 「카드 질문에 답합니다.」 + 「- 질문: 답」
# 줄들)과 질문지 제출(questionnaire_submitted 의 answers)에서 코드가 읽는다 — 모델이 옮기지 않는다
CARD_HEAD = "카드 질문에 답합니다."
WEEK_DAYS = (5, 6, 7)
WEEK_LABELS = {f"주 {n}일": n for n in WEEK_DAYS}  # 선택지 이름표 — 답은 이 글과 정확히 같을 때만 읽는다
WEEK_UNREAD = "주 근무일 답을 읽지 못해 주 {}일({})로 했습니다 — 바꾸려면 말씀해 주세요"

# 루프가 generate.run 을 실행하지 않고 모델에게 돌려주는 글(gates.generate_refusal)
GENERATE_NEEDS_ASK = ("새 일정을 만들기 전에 ask__questionnaire(purpose \"generate\")로 꼭 넣을 작업·꼭 지킬 날짜·주 근무일을 물어야 합니다. "
                      "이 호출은 실행하지 않았습니다. 지금 묻고 턴을 끝내세요.")
GENERATE_SAME_TURN = "방금 연 질문에 사용자가 답한 뒤 다음 턴에 생성하세요. 이 호출은 실행하지 않았습니다. 턴을 끝내세요."
# 모델이 묻지 않고 generate.run 을 거듭 불러 턴이 끝날 때 루프가 직접 여는 두 질문 카드의 제목
ASK_TITLE = "일정 만들기 전 확인"


def _is_week(q: Question) -> bool:
    """코드가 붙이는 주 근무일 질문과 같은 뜻인가: 같은 글이거나, 선택지가 둘 이상이고 모두 주 n일 이름표."""
    labels = [o.label for o in q.options]
    return q.question == WEEK_QUESTION or (len(labels) >= 2 and all(x in WEEK_LABELS for x in labels))


def without_must(questions: Sequence[Question]) -> list[Question]:
    """코드가 붙이는 질문(두 질문 · 주 근무일)의 id 를 쓴 질문을 뺀 것. 에이전트가 만든 그런 질문은 늘 버린다 — 그 id 는
    with_must 로만 대화에 나간다(그래야 asked 가 「코드가 붙인 두 질문이 나갔다」는 뜻이다)."""
    return [q for q in questions if q.id not in _MUST_IDS | {MUST_WEEK}]


def week_question(days: int | None, said: bool = False) -> Question:
    """주 근무일 질문: 주 5·6·7일 가운데 고르기만(직접 적는 칸 없음 — 특별한 경우는 사용자가 따로 요청한다). days 에 권장 —
    요청 글에서 읽은 값(said)이거나 분야 기본. 「답하지 않으면」 글도 같은 값을 말한다."""
    assumption = (f"요청에서 주 {days}일이라고 하셨습니다 — 주 {days}일로 만듭니다" if said and days
                  else f"분야 기본 주 {days}일" if days else "분야 기본 달력")
    return Question(id=MUST_WEEK, group="꼭 지킬 것", question=WEEK_QUESTION,
                    why="일하는 요일로 작업 달력을 정합니다 — 공휴일 같은 특별한 경우는 따로 말씀해 주세요",
                    options=[QuestionOption(value=str(n), label=f"주 {n}일", recommended=n == days) for n in WEEK_DAYS],
                    allow_free=False, assumption=assumption)


def with_must(questions: Sequence[Question], prefill: Mapping[str, str] = {}, days: int | None = None,
              said: bool = False) -> list[Question]:
    """같은 id 의 질문과 주 근무일과 같은 뜻의 질문(_is_week — 코드가 붙이는 것과 겹친다)은 버리고 두 상수 질문(prefill 을 넣은
    것 — 빈 글은 없는 것)과 주 근무일 질문(days 에 권장 — said 면 요청에서 읽은 값)을 끝에 붙인다."""
    return [q for q in without_must(questions) if not _is_week(q)] + [q.model_copy(update={"prefill": prefill.get(q.id) or None}) for q in MUST_QUESTIONS] + [
        week_question(days, said)]


def _has_both(questions: object) -> bool:
    ids = {q.get("id") for q in questions if isinstance(q, dict)} if isinstance(questions, list) else set()
    return _MUST_IDS <= ids


def asked(session: Session, chat_session_id: int | None) -> bool:
    """이 대화의 가장 최근 초안 뒤에 두 질문을 모두 담은 질문이 나갔는가(초안이 없으면 언제든).

    질문지(purpose generate)의 질문 목록이나, 대화에 저장된 질문 카드(event 메시지 card:mini_questions)를 본다.
    초안이 생기면 다시 False 다 — 같은 대화에서 다음 일정을 만들 때 또 묻는다.
    """
    if chat_session_id is None:
        return False
    drafted = session.scalar(select(func.max(ScheduleDraft.created_at)).where(ScheduleDraft.chat_session_id == chat_session_id))
    after = [] if drafted is None else [QuestionnaireRecord.created_at > drafted]
    sheets = session.scalars(select(QuestionnaireRecord).where(
        QuestionnaireRecord.chat_session_id == chat_session_id, QuestionnaireRecord.purpose == "generate", *after))
    if any(_has_both(row.questions_json) for row in sheets):
        return True
    for message in chats.messages(session, chat_session_id):
        content = message.content_json if isinstance(message.content_json, dict) else {}
        data = content.get("data") if message.role == "event" and content.get("type") == "card" else None
        if (isinstance(data, dict) and data.get("kind") == "mini_questions" and _has_both(data.get("questions"))
                and (drafted is None or message.created_at > drafted)):
            return True
    return False


@dataclass(frozen=True)
class WeekReply:
    """주 근무일 질문의 답: days = 읽은 주 근무일, text = 답 칸의 글(답 줄·제출 값이 없으면 None)."""

    days: int | None = None
    text: str | None = None

    @property
    def unread(self) -> bool:
        """답을 적어 보냈는데 주 5·6·7일 이름표(또는 값)로 읽지 못했다(「답하지 않음」은 아니다)."""
        return self.days is None and self.text is not None and not self.text.startswith("답하지 않음")


def _drafted(session: Session, chat_session_id: int) -> datetime | None:
    return session.scalar(select(func.max(ScheduleDraft.created_at)).where(ScheduleDraft.chat_session_id == chat_session_id))


def _week_asks(session: Session, chat_session_id: int, after: datetime | None) -> list[tuple[datetime, dict]]:
    """after 뒤에 낸 생성 주 근무일 질문(카드 또는 질문지)의 (낸 때, 그 질문), 오래된 것부터."""
    found = []
    for message in chats.messages(session, chat_session_id):
        if after is None or message.created_at > after:
            found += [(message.created_at, q) for q in _card_questions(message) if q.get("id") == MUST_WEEK][:1]
    sheets = session.scalars(select(QuestionnaireRecord).where(
        QuestionnaireRecord.chat_session_id == chat_session_id, QuestionnaireRecord.purpose == "generate",
        *([QuestionnaireRecord.created_at > after] if after else [])))
    for row in sheets:
        questions = row.questions_json if isinstance(row.questions_json, list) else []
        found += [(row.created_at, q) for q in questions if isinstance(q, dict) and q.get("id") == MUST_WEEK][:1]
    return sorted(found, key=lambda x: x[0])


def generation_week(session: Session, chat_session_id: int | None) -> WeekReply:
    """이 대화의 가장 최근 초안 뒤이자 가장 나중에 낸 주 근무일 질문(생성 — 카드 또는 질문지) 뒤에 한 답(가져오기와 같은 규칙 —
    옛 카드에 보낸 답은 읽지 않는다). 질문이 기록에 없으면 초안 뒤의 답."""
    if chat_session_id is None:
        return WeekReply()
    drafted = _drafted(session, chat_session_id)
    asks = _week_asks(session, chat_session_id, drafted)
    return week_answer(session, chat_session_id, MUST_WEEK, WEEK_QUESTION, after=asks[-1][0] if asks else drafted)


def drafted_week(session: Session, chat_session_id: int | None, sources: Sequence[str]) -> dict | None:
    """이 대화 가장 최근 초안의 주 근무일 입력 조건(in.calendar, 출처가 sources 의 것) — 그 초안 뒤에 주 근무일을 다시 묻지
    않았을 때만(다시 물었으면 새 생성이다). 없으면 None."""
    if chat_session_id is None:
        return None
    draft = session.scalars(select(ScheduleDraft).where(ScheduleDraft.chat_session_id == chat_session_id)
                            .order_by(ScheduleDraft.created_at.desc(), ScheduleDraft.id.desc()).limit(1)).first()
    if draft is None or _week_asks(session, chat_session_id, draft.created_at):
        return None
    kept = [c for c in draft.conditions_json or [] if isinstance(c, dict) and c.get("id") == "in.calendar"
            and c.get("layer") == "input" and c.get("kind") == "calendar" and c.get("source") in sources]
    return kept[-1] if kept else None


def _drafting_step(session: Session, chat_session_id: int) -> int | None:
    """이 대화에서 초안을 낸 가장 나중 단계(generate.run · schedule.import — 출력에 draft_id)의 id."""
    steps = session.scalars(
        select(WorkflowStep).join(WorkflowRun, WorkflowStep.run_id == WorkflowRun.id)
        .where(WorkflowRun.chat_session_id == chat_session_id, WorkflowStep.tool.in_(("generate.run", "schedule.import")))
        .order_by(WorkflowStep.id.desc()))
    for step in steps:
        try:
            out = json.loads(step.output_json or "{}")
        except ValueError:
            continue
        draft = out.get("draft") if isinstance(out, dict) else None
        if isinstance(out, dict) and (out.get("draft_id") is not None
                                      or isinstance(draft, dict) and draft.get("draft_id") is not None):
            return step.id
    return None


def request_week(session: Session, chat_session_id: int | None) -> int | None:
    """이 대화의 가장 최근 초안 뒤에 generate.extract_conditions 가 요청 글에서 뽑은 calendar 입력 조건의 주 근무일(실행 기록에서
    코드가 읽는다 — 모델이 넘기는 것에 기대지 않는다). 없으면 None. 초안 뒤는 초안을 낸 단계 뒤(단계 id)로 본다 — 승인 대기
    실행은 다음 턴에 이어 쓰이므로 실행 시작 시각으로 거르면 그 뒤의 뽑기를 놓친다. 그 단계가 기록에 없으면 실행 시작 시각."""
    if chat_session_id is None:
        return None
    drafted = _drafted(session, chat_session_id)
    made = _drafting_step(session, chat_session_id) if drafted else None
    after = [WorkflowStep.id > made] if made is not None else [WorkflowRun.started_at > drafted] if drafted else []
    steps = session.scalars(
        select(WorkflowStep).join(WorkflowRun, WorkflowStep.run_id == WorkflowRun.id)
        .where(WorkflowRun.chat_session_id == chat_session_id, WorkflowStep.tool == "generate.extract_conditions",
               WorkflowStep.status == "done", *after)
        .order_by(WorkflowStep.id.desc()))
    for step in steps:
        try:
            got = json.loads(step.output_json or "{}").get("conditions") or []
        except (ValueError, AttributeError):
            continue
        days = [c.get("params", {}).get("days_per_week") for c in got if isinstance(c, dict) and c.get("kind") == "calendar"
                and c.get("layer") == "input" and isinstance(c.get("params"), dict)]
        return days[-1] if days and days[-1] in WEEK_DAYS else None  # 가장 나중 뽑기의 결과만 본다
    return None


def shown_week(session: Session, chat_session_id: int | None) -> int | None:
    """이 대화의 가장 최근 초안 뒤에 낸 생성 주 근무일 질문(카드 또는 질문지)의 권장값 — 「답하지 않으면」이 말한 값."""
    if chat_session_id is None:
        return None
    asks = _week_asks(session, chat_session_id, _drafted(session, chat_session_id))
    if not asks:
        return None
    picked = [o.get("value") for o in asks[-1][1].get("options") or [] if isinstance(o, dict) and o.get("recommended")]
    return week_of(picked[0]) if picked else None


def week_of(answer: object) -> int | None:
    """답 하나의 주 근무일: 선택지 이름표(「주 5일」)나 값(「5」)과 정확히 같을 때만. 그 밖(「주 5일이 아니라 6일」 등)은 None."""
    text = str(answer).strip() if isinstance(answer, str | int) else ""
    return WEEK_LABELS.get(text) or (int(text) if text in {str(n) for n in WEEK_DAYS} else None)


def _card_questions(message) -> list[dict]:
    content = message.content_json if isinstance(message.content_json, dict) else {}
    data = content.get("data") if message.role == "event" and content.get("type") == "card" else None
    ok = isinstance(data, dict) and data.get("kind") == "mini_questions" and isinstance(data.get("questions"), list)
    return [q for q in data["questions"] if isinstance(q, dict)] if ok else []


def _window(messages: list, qid: str, question: str) -> list:
    """질문 카드 qid 의 가장 나중 것 뒤부터, 같은 글을 다른 id 로 낸 카드 앞까지의 메시지(카드가 없으면 빈 목록)."""
    shown = [i for i, m in enumerate(messages) if any(q.get("id") == qid for q in _card_questions(m))]
    if not shown:
        return []
    rest = messages[shown[-1] + 1:]
    stop = next((i for i, m in enumerate(rest)
                 if any(q.get("question") == question and q.get("id") != qid for q in _card_questions(m))), len(rest))
    return rest[:stop]


def week_answer(session: Session, chat_session_id: int | None, qid: str, question: str,
                after: datetime | None = None, card: bool = False) -> WeekReply:
    """이 대화에서 그 주 근무일 질문(id·글)에 가장 나중에 한 답(after 뒤의 사용자 메시지만 · card 면 그 질문 카드(qid) 뒤이자
    같은 글의 다른 카드 앞만). 그 답이 「답하지 않음」이거나 읽지 못해도 더 앞의 답으로 거슬러 가지 않는다."""
    if chat_session_id is None:
        return WeekReply()
    line = f"- {question}: "
    messages = chats.messages(session, chat_session_id)
    for message in reversed(_window(messages, qid, question) if card else messages):
        content = message.content_json if isinstance(message.content_json, dict) else {}
        if message.role != "user" or (after is not None and message.created_at <= after):
            continue
        text = content.get("text") if content.get("kind") == "text" else None
        if isinstance(text, str) and text.startswith(CARD_HEAD):
            got = [x[len(line):] for x in text.splitlines() if x.startswith(line)]
            if got:
                return WeekReply(week_of(got[0]), got[0])
        if content.get("kind") == "questionnaire_submitted":
            got = [a.get("value") for a in content.get("answers") or [] if isinstance(a, dict) and a.get("question_id") == qid]
            assumed = any(isinstance(a, dict) and a.get("question_id") == qid for a in content.get("assumed") or [])
            if got or assumed:
                return WeekReply(week_of(got[0]), str(got[0])) if got else WeekReply(text="답하지 않음")
    return WeekReply()
