"""일정 생성 루프: WBS → 스케줄 초안 → 코드 계산 → 크리티컬 패스 → 조건 점검 → (위반이면) 고침.

LLM 은 구조와 기간·선후 관계만 낸다. 날짜·여유·조건 통과는 app/core·app/harness 가 계산한다.

회차(round): 스케줄 초안 한 번(처음 초안 또는 고친 초안)이 한 회차다. WBS 답이 깨져 다시 받는 것도
한 회차로 센다(violations=-1). WBS 는 처음 한 번만 받고, 고침 답이 새 WBS 를 낼 때만 바꾼다.
멈춤: 위반 0 인 초안(ok) · 회차가 max_rounds 에 닿음(가장 나은 안) · 바로 앞 회차와 위반이 똑같음(가장 나은 안)
· LLM 실패(그때까지 가장 나은 안, 없으면 초안 없음).
쓰기: 초안은 맨 끝에 한 번만 넣고 commit 한다. LLM 을 부르는 동안 쓰지 않는다.
개략 일정(L1·L2)은 자원을 다루지 않는다: resource_cap 입력 조건은 빼고 warnings 에 알린다.
꼭 넣을 작업(required): LLM 이 스케줄 답의 required_map 에 항목 번호(요청한 차례, 1부터)마다 그 작업인 액티비티 id 를
적는다(이름이 달라도 된다 — 글자를 견주지 않는다). 코드는 그 id 가 초안에 있는지만 본다 — 빠진 항목은 조건 위반과
똑같이 세고 고침 회차로 간다(조건으로 저장하지는 않는다).
꼭 지킬 날짜(pins): LLM 이 스케줄 답의 pin_map 에 항목 번호(1부터)마다 그 날짜가 가리키는 액티비티 id 하나를 적는다. 코드는
그 id 가 초안에 있는지 보고 못 박기 조건(시작 start_on · 종료 milestone_by, 입력 겹, 출처 「생성 질문」)을 만든다 — 날짜는 받은
것만 쓴다. 회차마다 「조건 + 그 초안에 묶인 못 박기」로 계산·점검하고(어기면 다른 위반과 같이 고침 회차로), 가장 나은 초안의
것을 초안에 저장한다. 짚지 못한 날짜는 조건 없이 가정 줄(「묶지 못함」)로 남긴다.
묶음은 한 번 지어지면 고정이다: 묶인 작업이 초안에 있는 한 뒤 회차의 pin_map 이 그 날짜를 빼거나 다른 작업을 짚어도 그대로
둔다(고침이 묶음을 풀거나 옮겨 위반을 없애지 못하게). 묶였던 작업이 초안에서 없어지면 그 회차 pin_map 의 유효한 줄로 새로
묶고(그 작업이 다음 고정), 그런 줄도 없으면 위반(in.pin.n)으로 센다. 고침 요청 글에는 지금 고정된 묶음을 알린다.
가장 나은 초안: 사용자가 직접 청한 것을 잃은 위반(in.required.n · in.pin.n)이 적은 안이 먼저다 — 꼭 넣을 작업이나 못 박은
날짜를 잃은 초안은 날짜를 며칠 어긴 초안보다 나쁘다. 그 수가 같으면 위반 수, 어긴 양 합, 나중 안 차례다.
파일에서 가져온 행(fixed, Task 53)이 있으면 WBS 를 청하지 않고 그 행이 전부다: 파일 값이 LLM 답보다 앞서고, LLM 은
빈 칸만 정한다(가정 출처 「추정」). 빈 칸이 없으면 LLM 을 부르지 않는다. 파일 날짜 제약은 fixed 가 넣는다.
가져오기는 정밀도와 상관없이 주요 자원을 붙이지 않는다(파일에 없는 자원 맞춤이 파일 날짜를 옮기지 않게).
초안을 바탕으로(base — 초안 검토의 「에이전트에게 맞춰 달라고 하기」): 그 초안에 검토 수정(뺀 작업·못 박은 날짜)을 넣은 일정·조건에서
고침 회차만 돈다. WBS·처음 초안을 청하지 않고, 첫 고침 글은 그 일정을 점검한 위반이다(위반이 없으면 LLM 을 부르지 않는다 —
NothingToFix). 바탕 일정은 회차로 세지 않고 가장 나은 초안 후보도 아니다 — 결과는 늘 고친 초안의 새 줄이다(바탕 초안은 그대로 둔다).
사용자가 검토에서 정한 것은 고정 입력이다: 뺀 작업을 답이 다시 내면 깨진 초안, 요청한 작업(초안에 짝지어 둔 id — 짝이 있는
항목은 LLM 의 required_map 을 읽지 않는다)이 없어지면 위반(in.required.n), 못 박은 날짜는 보통 조건이라 점검이 그대로 본다(묶음·pin_map
없음). 못 박은 작업을 없앤 초안(「없는 액티비티를 가리킵니다」)도 요청을 잃은 것으로 순위에서 뒤로 간다. 바탕 일정 작업의
제약(가져온 파일의 SNET·FNLT)은 고친 초안의 같은 id 작업이 그대로 지닌다. 새 초안에 남기는 요청 작업의 짝은 그 초안에 있는 id 만이다.
고침 요청 글 끝에는 뺀 작업(다시 넣지 않는다)과 바탕 일정에 있는 요청한 작업(없애지 않는다)을 id·이름으로 미리 알린다.
처음부터 짝이 없던 요청 작업(생성이 끝내 넣지 못한 것 — 바탕 일정에 짝이 하나도 없고 사용자가 검토에서 뺀 것도 아니다)은 보통
생성처럼 다룬다: 번호(바탕 초안에 저장된 차례, 1부터)를 붙여 고침 글에 알리고(바탕 일정의 위반에도 넣는다 — 그것만 빠져도 맞출
것이 있다), 답의 required_map 그 번호 줄의 id 가 고친 초안에 있으면 들어간 것(그 id 를 새 초안에 남긴다), 아니면 위반
(in.required.n 「초안에 없습니다」)이다. 사용자가 검토에서 모두 뺀 요청 작업은 새 초안의 요청 목록에 남기지 않는다.
"""

import logging
from collections.abc import Collection, Mapping, Sequence
from dataclasses import asdict, dataclass, field, replace
from datetime import date
from typing import Literal

from pydantic import BaseModel, ValidationError

from app.agent.domain_synth import synthesize_pack
from app.agent.events import AgentEvent
from app.agent.generation_build import (
    ROUGH_RESOURCE_MESSAGE,
    DraftProblem,
    DraftReply,
    Setting,
    WbsIn,
    as_draft,
    build,
    condition_tags,
    cycle_ids,
    fit_warnings,
    read_draft,
    read_wbs,
    setting,
    start_date,
    uses_resources,
)
from app.agent.generation_steps import (
    PIN_SIDES,
    REPAIR_SCHEMA,
    SCHEDULE_SCHEMA,
    WBS_SCHEMA,
    Brief,
    ask,
    repair_messages,
    schedule_messages,
    wbs_messages,
)
from app.agent.review import Edits, apply_review
from app.core.cpm import CpmResult, ScheduleError
from app.core.model import CalendarSpec, Schedule
from app.domains.loader import DomainPack, is_specialty_domain, resolve_pack
from app.files.schedule_import import REPAIR_NOTE, ImportedRows, data_block
from app.harness.assemble import assemble
from app.harness.checks import CheckReport, Violation
from app.harness.checks import check as check_schedule
from app.harness.conditions import Condition, read_conditions
from app.llm.client import LlmClient, LlmFailed, LlmNotReady, LlmReply
from app.store import my_rules
from app.store.drafts import create_draft, review_of
from app.store.schedules import from_json, run
from app.store.tables import ScheduleDraft
from app.tools.context import ToolContext

logger = logging.getLogger(__name__)

GenStage = Literal["wbs", "schedule", "compute", "critical", "check"]
# 이 기본 규칙을 어기면 초안이 깨진 것이다(LLM 이 고쳐야 한다). base.calendar 는 조건 탓이라 위반으로 센다.
BROKEN_RULES = frozenset({"base.no_cycle", "base.no_dangling", "base.valid"})
LIMIT_REASON = "조건을 모두 맞추지 못했습니다."
REPEAT_REASON = f"같은 위반이 두 회차 이어져 고치기를 멈췄습니다. {LIMIT_REASON}"
NO_DRAFT_REASON = "일정 초안을 만들지 못했습니다. 다시 시도해 주세요."
OUT_OF_RANGE = "날짜 계산이 범위를 넘었습니다(기간·lag 가 너무 큽니다)."
STOPPED_REASON = "중단했습니다."
SHORTENED_SOURCE = "고침"  # 고침 회차가 줄인 기간을 적은 가정 줄의 출처
PIN_SOURCE = "생성 질문"  # 꼭 지킬 날짜에서 온 못 박기 조건·가정 줄의 출처
UNBOUND_PIN = "묶지 못함 — 초안 검토에서 직접 못 박아 주세요"
# 사용자가 직접 청한 것을 잃은 위반의 id 머리(뒤에 항목 번호): 꼭 넣을 작업이 빠짐 · 못 박은 날짜가 묶였던 작업이 없어짐
MISSING_REQUIRED_ID, LOST_PIN_ID = "in.required.", "in.pin."
MISSING_REQUIRED = "요청한 작업 「{}」이 초안에 없습니다."  # 꼭 넣을 작업이 빠진 위반의 글(초안 검토 화면도 이 글을 쓴다)
HELD_PINS_HEAD = "못 박을 날짜가 묶인 액티비티(바꾸거나 없앨 수 없다):"
REMOVED_HEAD = "검토에서 뺀 작업(다시 넣지 않는다):"
REQUIRED_HEAD = "요청한 작업(없애지 않는다):"
UNMATCHED_HEAD = "요청한 작업 가운데 초안에 짝이 없던 것(없으면 액티비티로 넣고, required_map 에 이 번호로 짝짓는다):"
_PIN_KINDS = {"start": "start_on", "finish": "milestone_by"}  # 못 박을 날짜의 쪽(side) → 조건 종류


class _Stopped(Exception):
    """사용자가 멈춤을 눌렀다(LLM 을 부르기 전에 ctx.stop_requested 로 안다)."""


class NothingToFix(Exception):
    """바탕 초안(검토 수정을 넣은 것)에 지킬 수 없는 날짜도 남은 위반도 없다 — LLM 을 부르지 않았다."""


@dataclass(frozen=True)
class GenRound:
    n: int
    activity_count: int
    violations: int  # -1 = 깨진 초안


@dataclass(frozen=True)
class GenResult:
    ok: bool
    draft_id: int | None
    schedule: Schedule | None  # 맞춤 전 일정(조건도 넣지 않은 것). 화면 날짜는 run(schedule, conditions)
    conditions: list[Condition]  # 조립된 목록(기본 규칙 + 분야 규칙 + 내 규칙 + 입력 조건) + 돌려준 초안에 묶인 못 박기
    report: CheckReport | None
    rounds: list[GenRound]
    assumptions: list[dict]  # [{label, value, source}]
    warnings: list[str] = field(default_factory=list)  # 정밀도 맞춤·뺀 조건 알림(위반 아님)
    conflict: list[str] = field(default_factory=list)  # 끝에 아직 어긴 조건 id(돌려준 초안 기준)
    reason: str | None = None
    # 자동 점검하지 않은 조건(통과가 아니다) [{id, name}]·형식이 틀려 읽지 않은 조건 [{id, reason}]
    uncheckable: list[dict] = field(default_factory=list)
    invalid: list[dict] = field(default_factory=list)


@dataclass(frozen=True)
class _Scored:
    """점검까지 마친 초안."""

    round: int
    schedule: Schedule
    report: CheckReport
    warnings: list[str]
    required: list[dict]  # 꼭 넣을 작업마다 짝지은 액티비티 [{item(요청한 글), activity_ids}] — 초안에 있는 id 만
    conditions: list[Condition]  # 이 초안을 계산·점검한 조건(조립된 목록 + 이 초안에 묶인 못 박기)
    pin_notes: list[dict]  # 묶지 못한(또는 뒤의 것에 밀린) 못 박을 날짜의 가정 줄


def _rank(scored: _Scored) -> tuple[int, int, int]:
    """좋은 초안 차례(작을수록 좋다): 잃은 요청 수, 위반 수, 그다음 어긴 양(근무일·대수) 합(잴 수 없는 위반은 0).
    잃은 요청 = 사용자가 직접 청한 것을 잃은 위반: 꼭 넣을 작업이 빠짐 · 못 박은 날짜가 묶였던 작업이 없어짐 · 못 박기 조건이
    가리키는 작업이 초안에 없음(「없는 액티비티를 가리킵니다」). 마지막 것은 초안을 바탕으로 고칠 때만이 아니라 어느 경로에서든
    같다 — 조건(start_on·milestone_by)이 가리키는 작업을 없앤 초안은 그 작업을 두고 날짜를 어긴 초안보다 뒤다."""
    ids = {a.id for a in scored.schedule.activities}
    gone = {c.id for c in scored.conditions if c.kind in _PIN_KINDS.values() and c.params.get("activity_id") not in ids}
    violations = scored.report.violations
    lost = sum(v.condition_id.startswith((MISSING_REQUIRED_ID, LOST_PIN_ID)) or v.condition_id in gone for v in violations)
    return lost, len(violations), sum(v.amount or 0 for v in violations)


@dataclass(frozen=True)
class _Base:
    """초안을 바탕으로 고칠 때의 고정 입력 — 사용자가 초안 검토에서 정한 것(고침 회차가 되돌릴 수 없다)."""

    schedule: Schedule  # 검토 수정을 넣은 일정(고칠 바탕)
    removed: dict[str, str]  # 검토에서 뺀 작업 {id: 이름}
    required: list[dict]  # 요청한 작업 [{item, activity_ids}] — 저장된 차례 그대로, id 는 검토에서 빼지 않은 것만
    kept: dict[str, str]  # 그 가운데 바탕 일정에 있는 작업 {id: 이름} — 일정 순서
    unmatched: frozenset[int] = frozenset()  # 처음부터 짝이 없던 항목의 번호(저장된 차례, 1부터) — LLM 이 새로 짝짓는다

    def constrain(self, schedule: Schedule) -> Schedule:
        """바탕 일정 작업의 제약(가져온 파일의 SNET·FNLT — LLM 이 내지 않는 칸)을 같은 id 의 작업에 그대로 둔다."""
        constraints = {a.id: a.constraint for a in self.schedule.activities if a.constraint is not None}
        acts = tuple(replace(a, constraint=constraints[a.id]) if a.id in constraints else a for a in schedule.activities)
        return replace(schedule, activities=acts)

    def asked(self) -> dict[int, str]:
        """처음부터 짝이 없던 항목 {번호: 요청한 글}."""
        return {n: self.required[n - 1]["item"] for n in sorted(self.unmatched)}

    def missing(self, required_map: Sequence[dict], ids: set[str]) -> list[Violation]:
        """처음부터 짝이 없던 항목 가운데 이 초안에도 없는 것 — 보통 생성과 같은 규칙(required_map 의 그 번호 줄이 짝지은 id 가
        모두 초안에 있어야 들어간 것)."""
        return [v for v in missing_required([r["item"] for r in self.required], required_map, ids)
                if int(v.condition_id.removeprefix(MISSING_REQUIRED_ID)) in self.unmatched]

    def kept_required(self, ids: set[str], required_map: Sequence[dict] = ()) -> list[dict]:
        """새 초안에 남길 짝 [{item, activity_ids}]: 저장된 차례 그대로, 그 초안에 있는 id 만(보통 생성의 kept_required 와 같은 계약).
        처음부터 짝이 없던 항목의 짝은 이 회차 required_map 의 그 번호 줄이다. 사용자가 검토에서 모두 뺀 항목(짝이 비었지만 처음부터
        없던 것은 아니다)은 남기지 않는다 — 새 초안의 검토·맞춤이 사용자가 뺀 것을 빠진 요청으로 되묻지 않게."""
        out = []
        for n, r in enumerate(self.required, start=1):
            mapped = _mapped(n, required_map) if n in self.unmatched else r["activity_ids"]
            if n in self.unmatched or r["activity_ids"]:
                out.append({"item": r["item"], "activity_ids": [i for i in mapped if i in ids]})
        return out


class _Loop:
    def __init__(self, ctx: ToolContext, llm: LlmClient, pack: DomainPack, brief: Brief, s: Setting,
                 conditions: list[Condition], notes: list[str], fixed: ImportedRows | None = None,
                 base: _Base | None = None) -> None:
        self.ctx, self.llm, self.pack, self.brief, self.setting = ctx, llm, pack, brief, s
        self.conditions = conditions
        self.notes = notes  # 생성 전에 정한 알림(뺀 조건 등)
        self.chat_session_id: int | None = getattr(ctx, "chat_session_id", None)  # 문맥이 대화 id 를 가질 때만
        self.rounds: list[GenRound] = []
        self.fixed = fixed  # 파일에서 가져온 행(있으면 그 WBS 를 쓰고, 파일 값이 LLM 답보다 앞선다)
        self.wbs: list[WbsIn] | None = [WbsIn(**n) for n in fixed.wbs] if fixed else None
        self.draft: DraftReply | None = None  # 마지막으로 읽은 초안(고칠 바탕)
        self.drafted = False  # 스케줄 초안을 한 번이라도 청했나(다음부터는 고침)
        self.feedback = ""  # 다음 부름에 줄 문제
        self.violation_note = ""  # 마지막으로 점검한 초안의 위반·계산 결과(깨진 회차에도 함께 보낸다)
        self.sent: set[str] = set()  # 이미 보낸 정밀도 맞춤 알림
        self.best: _Scored | None = None
        self.last_violations: frozenset[Violation] | None = None  # 바로 앞 회차의 위반(깨진 회차면 None)
        self.repeated = False  # 같은 위반이 두 회차 이어져 멈췄다
        self.first_od: dict[str, int] | None = None  # 처음 만든(읽은) 초안의 작업 기간 {id: od}
        self.held: dict[int, str] = {}  # 못 박을 날짜 번호 → 묶인 액티비티 id(한 번 묶이면 그 작업이 초안에 있는 한 고정)
        self.base = base  # 초안을 바탕으로 고칠 때(있으면 start 가 고칠 바탕과 첫 고침 글을 둔다)

    def start(self) -> bool:
        """바탕 일정을 고칠 바탕(WBS·초안)으로 두고, 점검한 위반을 첫 고침 글로 둔다. 위반이 없으면(고칠 것이 없다) False.
        바탕 일정은 회차로 세지 않고 가장 나은 초안 후보도 아니다 — 생성 카드도 내지 않는다(고칠 것이 없으면 아무것도 남지 않게)."""
        schedule = self.base.schedule
        self.wbs = [WbsIn(code=n.code, name=n.name, parent=n.parent) for n in schedule.wbs]
        self.draft, self.drafted = as_draft(schedule), True
        self.first_od = {a.id: a.od for a in schedule.activities if a.kind == "task"}
        try:
            cpm = run(schedule, [c.to_dict() for c in self.conditions])
        except ScheduleError:  # 달력 조건이 일할 날을 없앤 경우(점검의 base.calendar 위반)
            cpm = None
        report = check_schedule(schedule, self.conditions)
        absent = self.base.missing([], {a.id for a in schedule.activities})  # 처음부터 없던 요청 작업도 맞출 것이다
        report = replace(report, violations=[*report.violations, *absent])
        self.feedback = self.repair_note(report, [], cpm)
        return bool(report.violations)

    def card(self, stage: GenStage) -> None:
        rounds = [asdict(r) for r in self.rounds]
        self.ctx.emit(AgentEvent("card", {"kind": "generation", "stage": stage, "rounds": rounds}))

    def record(self, activity_count: int, violations: int) -> None:
        self.rounds.append(GenRound(len(self.rounds) + 1, activity_count, violations))

    def broken(self, problem: DraftProblem) -> None:
        self.record(problem.activity_count, -1)
        self.feedback = f"앞 답이 깨졌습니다: {problem.message}"
        if self.violation_note:
            self.feedback += f"\n그 앞 초안(점검한 것)에서 아직 남은 문제:\n{self.violation_note}"

    async def run(self, max_rounds: int) -> None:
        while len(self.rounds) < max_rounds:
            if self.wbs is None and not await self.make_wbs():
                continue
            self.stop_check()
            self.card("schedule")
            scored = self.score(await self.ask_draft())
            if scored is not None and not scored.report.violations:
                return
            if self.fixed is not None and not self.fixed.blanks:  # 파일 값뿐 — LLM 이 고칠 칸이 없다
                return
            if self.same_as_before(scored):  # 고쳐도 나아지지 않는다 — 가장 나은 안으로 끝낸다
                self.repeated = True
                return

    def same_as_before(self, scored: _Scored | None) -> bool:
        """이 회차의 위반(조건·액티비티·양·글)이 바로 앞 회차와 똑같은가. 깨진 회차는 견주지 않는다."""
        now = frozenset(scored.report.violations) if scored is not None else None
        same = now is not None and now == self.last_violations
        self.last_violations = now
        return same

    def stop_check(self) -> None:
        if self.ctx.stop_requested():
            raise _Stopped

    async def make_wbs(self) -> bool:
        self.stop_check()
        self.card("wbs")
        messages = wbs_messages(self.pack, self.brief, self.feedback)
        reply = await ask(self.llm, messages, WBS_SCHEMA, self.chat_session_id)
        try:
            self.wbs = read_wbs(reply)
        except DraftProblem as problem:
            self.broken(problem)
            return False
        self.feedback = ""
        return True

    async def ask_draft(self) -> LlmReply:
        if self.fixed is not None and not self.fixed.blanks:  # 빈 칸이 없으면 LLM 을 부르지 않는다
            return self.fixed.merge(None)
        wbs = [n.model_dump() for n in self.wbs or ()]
        quote = data_block if self.fixed is not None else str  # 가져온 WBS·작업 이름은 파일의 글이다 — 자료 블록으로
        if not self.drafted:
            self.drafted = True
            messages = schedule_messages(self.pack, self.brief, wbs, quote=quote)
            return await ask(self.llm, messages, SCHEDULE_SCHEMA, self.chat_session_id)
        draft = [a.model_dump() for a in self.draft.activities] if self.draft else None
        resources = [r.model_dump() for r in self.draft.resources] if self.draft and self.draft.resources else None
        feedback = self.feedback + held_note(self.held)
        if self.base is not None:  # 사용자가 검토에서 정한 것을 미리 알린다
            feedback += listed_note(REMOVED_HEAD, self.base.removed) + listed_note(REQUIRED_HEAD, self.base.kept)
            feedback += numbered_note(UNMATCHED_HEAD, self.base.asked())
        messages = repair_messages(self.pack, self.brief, wbs, draft, feedback, resources=resources, quote=quote)
        if self.fixed is not None:  # repair.md 의 「activities 전부」 를 덮는다: '?' 칸 행만
            messages[-1]["content"] += f"\n{REPAIR_NOTE}"
        return await ask(self.llm, messages, REPAIR_SCHEMA, self.chat_session_id)

    def compute(self, schedule: Schedule, conditions: list[Condition]) -> CpmResult | None:
        """화면과 같은 계산(조건을 넣고 자원 맞춤까지). 깨졌으면 None(점검이 까닭을 알린다)."""
        self.card("compute")
        try:
            cpm = run(schedule, [c.to_dict() for c in conditions])
        except ScheduleError:
            return None
        self.card("critical")
        return cpm

    def score(self, reply: LlmReply) -> _Scored | None:
        """초안을 읽고 계산·점검한다. 깨졌으면 None 이고 그 까닭이 다음 고침으로 간다."""
        required_map = read_required_map(reply) if self.fixed is None else []  # 가져오기는 이 칸을 읽지 않는다
        pin_map = read_pin_map(reply) if self.fixed is None else []  # 이 칸도 읽지 않는다
        try:
            if self.fixed is not None:
                reply = self.fixed.merge(reply)  # 파일 값으로 덮는다(빈 칸 행이 빠졌으면 DraftProblem)
            self.draft, self.wbs = read_draft(reply, self.wbs or [], check_connectivity=self.fixed is None)
            self.keep_removed(self.draft)
        except DraftProblem as problem:
            if problem.draft is not None:
                self.draft = problem.draft
            self.broken(problem)
            return None
        schedule = build(self.draft, self.wbs, self.setting)
        if self.fixed is not None:
            schedule = self.fixed.constrain(schedule)
        if self.base is not None:
            schedule = self.base.constrain(schedule)
        if self.first_od is None:
            self.first_od = {a.id: a.od for a in schedule.activities if a.kind == "task"}
        count = len(schedule.activities)
        names = {a.id: a.name for a in schedule.activities}
        ids = set(names)
        pin_map = held_pin_map(pin_map, self.held)  # 앞 회차에 묶인 것이 이 회차의 답보다 앞선다
        pinned, pin_notes = pin_conditions(self.brief.pins, pin_map, ids, names)
        lost = lost_pins(self.brief.pins, self.held, pin_map, ids)
        self.held |= pin_targets(self.brief.pins, pin_map, ids)
        conditions = [*self.conditions, *pinned]  # 이 회차의 조건: 계산과 점검이 같은 것을 쓴다
        try:
            cpm, report = self.measure(schedule, count, conditions)
        except DraftProblem as problem:
            self.broken(problem)
            self.card("check")
            return None
        if self.base is None:
            missing = missing_required(self.brief.required, required_map, ids)
            kept = kept_required(self.brief.required, required_map, ids)
        else:  # 짝은 바탕 초안의 것 — 이 회차의 required_map 은 처음부터 짝이 없던 항목의 번호 줄만 읽는다
            missing = [*dropped_required(self.base.required, ids), *self.base.missing(required_map, ids)]
            kept = self.base.kept_required(ids, required_map)
        report = replace(report, violations=[*report.violations, *missing, *lost])  # 빠진 작업·잃은 묶음도 위반으로 센다
        self.record(count, len(report.violations))
        self.card("check")  # 점검을 마친 뒤: 이 회차의 결과가 rounds 에 들어 있다
        scored = _Scored(len(self.rounds), schedule, report, fit_warnings(self.brief.level, self.wbs, count), kept,
                         conditions, pin_notes)
        if self.best is None or _rank(scored) <= _rank(self.best):
            self.best = scored  # 잃은 요청 수·위반 수가 같으면 어긴 양 합이 작은 안, 그것도 같으면 나중 안
        self.feedback = self.repair_note(report, scored.warnings, cpm)
        return scored

    def keep_removed(self, draft: DraftReply) -> None:
        """초안을 바탕으로 고칠 때: 검토에서 뺀 작업의 id 를 답이 다시 냈으면 DraftProblem(깨진 초안)."""
        back = [a.id for a in draft.activities if self.base is not None and a.id in self.base.removed]
        if back:
            raise DraftProblem(f"검토에서 뺀 작업을 다시 넣었습니다: {', '.join(back)}", len(draft.activities), draft=draft)

    def measure(self, schedule: Schedule, count: int,
                conditions: list[Condition]) -> tuple[CpmResult | None, CheckReport]:
        """계산과 점검. 날짜 셈이 넘치거나(OverflowError·ValueError) 구조 규칙을 어기면 DraftProblem."""
        try:
            cpm = self.compute(schedule, conditions)
            report = check_schedule(schedule, conditions)
        except (OverflowError, ValueError):
            raise DraftProblem(OUT_OF_RANGE, count) from None
        base = [v for v in report.violations if v.condition_id in BROKEN_RULES]
        if base:
            msg = " / ".join(_described(v) for v in base)
            if any(v.condition_id == "base.no_cycle" for v in base) and (ids := cycle_ids(schedule)):
                msg += f" (고리 액티비티: {', '.join(ids[:10])})"
            raise DraftProblem(msg, count)
        return cpm, report

    def repair_note(self, report: CheckReport, warnings: list[str], cpm: CpmResult | None) -> str:
        lines = ["지킬 조건을 어긴 곳:", *(f"- [{v.condition_id}] {_described(v)}" for v in report.violations)]
        if cpm is not None:
            path = " → ".join(cpm.critical_path)
            deadline_label = self.pack.terms.get("deadline", "완료")
            lines.append(f"코드가 계산한 결과: {deadline_label} {cpm.finish.isoformat()}, 크리티컬 패스 {path}")
        self.violation_note = "\n".join(lines)
        fresh = [w for w in warnings if w not in self.sent]
        if not fresh:
            return self.violation_note
        self.sent.update(fresh)
        fit = ["정밀도 맞춤(위반은 아니지만 고칠 때 맞춘다):", *(f"- {w}" for w in fresh)]
        return "\n".join([self.violation_note, *fit])

    def shortened(self, schedule: Schedule) -> list[dict]:
        """처음 초안보다 기간이 줄어든 작업(같은 id)마다 가정 한 줄(출처 「고침」) — 줄인 것을 말없이 넘기지 않는다."""
        first = self.first_od or {}
        return [
            {"label": f"{a.id} {a.name} 기간", "source": SHORTENED_SOURCE,
             "value": f"조건을 맞추려 {first[a.id]}일 → {a.od}일(근무일)로 줄였습니다 — 확인 필요"}
            for a in schedule.activities if a.kind == "task" and a.id in first and a.od < first[a.id]
        ]

    def result(self, assumptions: list[dict], failure: str | None = None, stopped: bool = False) -> GenResult:
        """끝 결과. failure 는 LLM 실패 안내 글, stopped 는 멈춤(둘 다 그때까지 가장 나은 초안이 있으면 저장한다)."""
        best = self.best
        if best is not None and self.fixed is not None:  # 추정한 칸(출처 「추정」)
            assumptions = [*assumptions, *self.fixed.estimates(best.schedule)]
        if best is not None:
            assumptions = [*assumptions, *best.pin_notes, *self.shortened(best.schedule)]
        conditions = best.conditions if best is not None else self.conditions  # 가장 나은 초안의 못 박기까지
        base ={"conditions": conditions, "rounds": self.rounds, "assumptions": assumptions}
        if best is None:
            if not stopped and failure is None:
                logger.warning(
                    "일정 초안 생성 실패(초안 없음): domain=%s rounds=%d feedback=%s",
                    self.pack.id,
                    len(self.rounds),
                    self.feedback[:400],
                )
            reason = STOPPED_REASON if stopped else f"일정을 만들지 못했습니다. {failure}" if failure else NO_DRAFT_REASON
            return GenResult(ok=False, draft_id=None, schedule=None, report=None, warnings=list(self.notes),
                             reason=reason, **base)
        ok = not best.report.violations
        draft_id = create_draft(
            self.ctx.session, chat_session_id=self.chat_session_id, domain=self.pack.id, level=self.brief.level,
            schedule=best.schedule, conditions=conditions, report=best.report, assumptions=assumptions,
            required=best.required, imported=self.fixed.meta() if self.fixed is not None else None,
        )
        uncheckable, invalid = _unchecked(best.report, conditions)
        return GenResult(
            ok=ok, draft_id=draft_id, schedule=best.schedule, report=best.report,
            warnings=[*self.notes, *best.warnings], conflict=[] if ok else [v.condition_id for v in best.report.violations],
            reason=None if ok else _end_reason(best, failure, stopped, self.repeated), uncheckable=uncheckable,
            invalid=invalid,
            **base,
        )


class _MapRow(BaseModel):
    n: int
    activity_ids: list[str]


class _PinRow(BaseModel):
    n: int
    activity_id: str


def _map_rows(reply: LlmReply, key: str, shape: type[BaseModel]) -> list[dict]:
    """LLM 답의 key 칸에서 shape 에 맞는 줄만. 칸이 없거나 목록이 아니면 []."""
    raw = reply.parsed.get(key) if isinstance(reply.parsed, dict) else None
    rows = []
    for row in raw if isinstance(raw, list) else ():
        try:
            rows.append(shape.model_validate(row).model_dump())
        except ValidationError:
            continue
    return rows


def read_required_map(reply: LlmReply) -> list[dict]:
    """LLM 답의 required_map [{n, activity_ids}] — n 은 Brief 가 「반드시 포함할 작업」에 붙인 번호(1부터).
    칸이 없거나 목록이 아니면 []. 모양이 틀린 줄(번호 없이 글만 있는 옛 꼴 등)은 읽지 않는다 — 그 항목은 빠진 것으로 센다."""
    return _map_rows(reply, "required_map", _MapRow)


def read_pin_map(reply: LlmReply) -> list[dict]:
    """LLM 답의 pin_map [{n, activity_id}] — n 은 Brief 가 「못 박을 날짜」에 붙인 번호(1부터).
    칸이 없거나 목록이 아니면 []. 모양이 틀린 줄은 읽지 않는다 — 그 날짜는 짚지 않은 것으로 본다."""
    return _map_rows(reply, "pin_map", _PinRow)


def _mapped(n: int, required_map: Sequence[dict]) -> list[str]:
    """required_map 에서 n 번 항목에 짝지은 액티비티 id(같은 번호가 여러 줄이면 모두, 겹침 없이)."""
    return list(dict.fromkeys(i for row in required_map if row["n"] == n for i in row["activity_ids"]))


def missing_required(required: Sequence[str], required_map: Sequence[dict], ids: set[str]) -> list[Violation]:
    """꼭 넣을 작업 가운데 초안에 없는 것. 항목 n(1부터)이 map 에 없거나 짝이 비었거나 초안에 없는 id 를 담으면 위반이다.
    어느 액티비티가 그 작업인지는 LLM 이 정하고(required_map 의 번호 — 이름은 견주지 않는다), 코드는 그 id 가 초안에 있는지만
    본다. 요청한 범위 밖의 번호는 보지 않는다."""
    out = []
    for n, item in enumerate(required, start=1):
        mapped = _mapped(n, required_map)
        if not mapped or not set(mapped) <= ids:
            out.append(Violation(f"{MISSING_REQUIRED_ID}{n}", MISSING_REQUIRED.format(item), (), None))
    return out


def kept_required(required: Sequence[str], required_map: Sequence[dict], ids: set[str]) -> list[dict]:
    """초안에 남길 짝 [{item, activity_ids}]: 요청한 항목마다(요청한 차례, item 은 요청한 글) 짝지은 액티비티 가운데
    초안에 있는 id 만."""
    return [{"item": item, "activity_ids": [i for i in _mapped(n, required_map) if i in ids]}
            for n, item in enumerate(required, start=1)]


def unmatched_required(required: Sequence[dict], removed: Collection[str], ids: Collection[str]) -> list[int]:
    """요청한 작업 [{item, activity_ids}] 가운데 생성이 끝내 넣지 못한 항목의 번호(저장된 차례, 1부터): 짝지은 id 가 일정(ids —
    검토 수정을 넣은 것)에 하나도 없고, 사용자가 검토에서 뺀(removed) 것도 아니다. 짝을 사용자가 뺀 항목은 사용자가 정한 것이라
    세지 않는다. 초안 검토 화면과 초안을 바탕으로 고치는 생성이 같이 쓴다."""
    return [n for n, r in enumerate(required, start=1)
            if not any(i in ids or i in removed for i in r.get("activity_ids", ()))]


def dropped_required(required: Sequence[dict], ids: set[str]) -> list[Violation]:
    """초안을 바탕으로 고칠 때: 바탕 초안에 짝지어 둔 요청 작업 [{item, activity_ids}] 가운데 고친 초안에서 없어진 것.
    번호 n 은 저장된 차례(1부터). 짝이 빈 항목은 보지 않는다(검토에서 뺀 것은 사용자가 정한 것, 처음부터 짝이 없던 것은
    _Base.missing 이 required_map 으로 본다)."""
    return [Violation(f"{MISSING_REQUIRED_ID}{n}", f"요청한 작업 「{r['item']}」이 초안에서 없어졌습니다.", (), None)
            for n, r in enumerate(required, start=1) if r["activity_ids"] and not set(r["activity_ids"]) <= ids]


def _pin_target(n: int, pin_map: Sequence[dict], ids: set[str]) -> str | None:
    """pin_map 에서 n 번 날짜를 짚은 액티비티 id: 초안에 있는 id 를 가리킨 첫 줄. 없으면 None."""
    return next((row["activity_id"] for row in pin_map if row["n"] == n and row["activity_id"] in ids), None)


def pin_targets(pins: Sequence[dict], pin_map: Sequence[dict], ids: set[str]) -> dict[int, str]:
    """이 초안에서 묶인 것 {날짜 번호(1부터): 액티비티 id}. 범위 밖 번호는 보지 않는다."""
    targets = {n: _pin_target(n, pin_map, ids) for n in range(1, len(pins) + 1)}
    return {n: aid for n, aid in targets.items() if aid is not None}


def held_pin_map(pin_map: Sequence[dict], held: Mapping[int, str]) -> list[dict]:
    """앞 회차까지 묶인 것 {날짜 번호: 액티비티 id} 을 이 회차 pin_map 앞에 둔 map. 첫 유효 줄이 쓰이므로 묶였던 작업이 초안에
    있으면 그 묶음이 남고(이 회차 답이 빼거나 옮겨도), 없어졌으면 이 회차의 줄로 새로 묶인다."""
    return [*({"n": n, "activity_id": aid} for n, aid in held.items()), *pin_map]


def lost_pins(pins: Sequence[dict], held: Mapping[int, str], pin_map: Sequence[dict], ids: set[str]) -> list[Violation]:
    """앞서 묶였던 날짜 가운데 이 초안에서 묶을 곳이 없는 것: 묶였던 작업이 없어졌고 pin_map 에 유효한 새 줄도 없다.
    한 번도 묶인 적 없는 날짜는 위반이 아니다(가정 줄 「묶지 못함」으로만 남는다)."""
    return [Violation(f"{LOST_PIN_ID}{n}", f"못 박을 날짜 「{pin['text']}」을 묶었던 작업이 초안에서 없어졌습니다.", (), None)
            for n, pin in enumerate(pins, start=1) if n in held and _pin_target(n, pin_map, ids) is None]


def held_note(held: Mapping[int, str]) -> str:
    """고침 요청 글 끝에 붙일 단락: 지금 고정된 묶음(번호 차례). 묶인 것이 없으면 빈 글."""
    if not held:
        return ""
    return "\n".join(["", HELD_PINS_HEAD, *(f"- {n}번 → {aid}" for n, aid in sorted(held.items()))])


def numbered_note(head: str, items: Mapping[int, str]) -> str:
    """고침 요청 글 끝에 붙일 단락: head 아래 항목 {번호: 글} 을 번호 차례로 한 줄씩. 없으면 빈 글."""
    if not items:
        return ""
    return "\n".join(["", head, *(f"- {n}번 {item}" for n, item in sorted(items.items()))])


def listed_note(head: str, activities: Mapping[str, str]) -> str:
    """고침 요청 글 끝에 붙일 단락: head 아래 액티비티 {id: 이름} 을 한 줄씩. 없으면 빈 글."""
    if not activities:
        return ""
    return "\n".join(["", head, *(f"- {aid} {name}" for aid, name in activities.items())])


def pin_conditions(pins: Sequence[dict], pin_map: Sequence[dict], ids: set[str],
                   names: Mapping[str, str]) -> tuple[list[Condition], list[dict]]:
    """꼭 지킬 날짜 [{text, side, date}] → (못 박기 조건, 가정 줄). 항목 n(1부터)을 pin_map 이 초안에 있는 액티비티에 짚었으면
    (같은 번호가 여러 줄이면 초안에 있는 id 를 가리킨 첫 줄) 시작은 start_on, 종료는 milestone_by 조건이 된다(입력 겹, 출처
    「생성 질문」, 글은 사용자가 쓴 말, id 는 초안 검토가 못 박기로 읽는 `in.<kind>.<액티비티 id>`). 짚지 못한 항목은 조건 없이
    가정 줄로 남긴다. 두 항목이 같은 작업의 같은 쪽에 묶이면 뒤에 적힌 것만 조건이 되고 앞의 것은 가정 줄로 알린다(같은 id 의
    조건을 둘 만들지 않는다). 어느 액티비티인지는 LLM 이 정하고(이름·글자는 견주지 않는다), 날짜는 받은 것만 쓴다."""
    bound: dict[str, Condition] = {}
    notes: list[dict] = []
    for n, pin in enumerate(pins, start=1):
        aid = _pin_target(n, pin_map, ids)
        if aid is None:
            notes.append({"label": f"못 박을 날짜 「{pin['text']}」", "value": UNBOUND_PIN, "source": PIN_SOURCE})
            continue
        kind = _PIN_KINDS[pin["side"]]
        cid = f"in.{kind}.{aid}"
        if cid in bound:
            side = PIN_SIDES[pin["side"]]
            value = f"같은 작업({aid} {names[aid]})의 {side}에 「{pin['text']}」도 묶여 뒤의 것만 못 박았습니다"
            notes.append({"label": f"못 박을 날짜 「{bound[cid].text}」", "value": value, "source": PIN_SOURCE})
        params = {"activity_id": aid, "date": pin["date"].isoformat()}
        bound[cid] = Condition(cid, "input", kind, params, pin["text"], PIN_SOURCE)
    return list(bound.values()), notes


def _described(v: Violation) -> str:
    return f"{v.message} ({', '.join(v.activity_ids)})" if v.activity_ids else v.message


def _end_reason(best: _Scored, failure: str | None, stopped: bool = False, repeated: bool = False) -> str:
    count = len(best.report.violations)
    if stopped:
        return f"중단해서 지금까지 가장 나은 초안({best.round}회차, 위반 {count})을 저장했습니다."
    if failure is None:
        return REPEAT_REASON if repeated else LIMIT_REASON
    return f"LLM 호출이 실패해 지금까지 가장 나은 초안({best.round}회차, 위반 {count})을 저장했습니다. {failure}"


def _unchecked(report: CheckReport, conditions: list[Condition]) -> tuple[list[dict], list[dict]]:
    """([{id, name}] 자동 점검하지 않은 조건, [{id, reason}] 형식이 틀린 조건). name 은 조건 글(같은 id 는 마지막 것)."""
    names = {c.id: c.text for c in conditions}
    uncheckable = [{"id": i, "name": names.get(i, i)} for i in report.uncheckable]
    invalid = [{"id": i["condition_id"], "reason": i["message"]} for i in report.invalid]
    return uncheckable, invalid


def _llm_message(error: LlmNotReady | LlmFailed) -> str:
    return error.message if isinstance(error, LlmNotReady) else error.error.message


def _for_level(level: str, inputs: Sequence[Condition]) -> tuple[list[Condition], list[str]]:
    """(쓸 입력 조건, 알림). 개략 일정(L1·L2)이면 resource_cap 을 뺀다."""
    if uses_resources(level):
        return list(inputs), []
    kept = [c for c in inputs if c.kind != "resource_cap"]
    return kept, [ROUGH_RESOURCE_MESSAGE] if len(kept) < len(inputs) else []


async def generate(
    ctx: ToolContext,
    llm: LlmClient,
    *,
    domain: str,
    level: str,
    request: str,
    facts: Sequence[dict] = (),
    inputs: Sequence[Condition] = (),
    assumptions: Sequence[dict] = (),
    max_rounds: int = 5,
    fixed: ImportedRows | None = None,
    required: Sequence[str] = (),
    pins: Sequence[dict] = (),
    base: ScheduleDraft | None = None,
    calendar: CalendarSpec | None = None,
) -> GenResult:
    """요청·알고 있는 것·입력 조건·가정으로 일정 초안을 만든다(모듈 설명글 참고).

    없는 분야면 UnknownDomain, 없는 정밀도면 KeyError. LLM 실패는 ok=False·reason 으로 바뀌고, 그때까지
    점검한 초안이 있으면 가장 나은 것을 저장한다(없으면 schedule=None). 결과 초안은 schedule_drafts 에만
    넣는다(일정 저장은 승인 뒤). ctx.stop_requested() 가 참이면 다음 LLM 호출 전에 멈추고 같은 식으로
    끝낸다(가장 나은 초안이 있으면 저장, 없으면 reason "중단했습니다.").
    fixed(파일에서 가져온 행)를 주면 그 행으로 초안을 만든다(모듈 설명글 참고). calendar 는 그때의 일정 달력(가져오기가
    정한 주 근무일 — 없으면 분야 기본 달력).
    required(꼭 넣을 작업 이름)는 초안에 없으면 위반(in.required.n)이 되고, 짝지은 액티비티는 초안의 검토 칸에 남는다
    (가져오기에는 주지 않는다).
    pins(꼭 지킬 날짜 [{text, side: "start"|"finish", date}])는 LLM 이 짚은 액티비티의 못 박기 조건이 되어 계산·점검에 들어가고
    초안의 조건으로 남는다. 짚지 못한 것은 가정 줄로 남는다(가져오기에는 주지 않는다). 한 번 묶인 날짜는 그 작업이 초안에
    있는 한 고정이고, 그 작업이 없어져 묶을 곳이 없으면 위반(in.pin.n)이다.
    base(바탕 초안)를 주면 그 초안에 검토 수정을 넣은 일정에서 고침 회차만 돌아 새 초안을 만든다(모듈 설명글 참고). 분야·정밀도·
    조건·가정·요청한 작업은 그 초안의 것을 쓰고 request·max_rounds 밖의 인자는 쓰지 않는다. 고칠 것이 없으면 NothingToFix,
    검토 수정을 넣을 수 없으면 ReviewError.
    """
    if base is not None:
        return await _from_base(ctx, llm, base, request, max_rounds)
    pack = resolve_pack(domain)
    inputs, notes = _for_level(level, inputs)
    if fixed is None and not is_specialty_domain(domain):
        pack = await synthesize_pack(
            llm,
            domain,
            request,
            facts=facts,
            assumptions=assumptions,
            conditions=inputs,
            chat_session_id=getattr(ctx, "chat_session_id", None),
        )
    domain_rules = [Condition.from_dict(r) for r in pack.rules_raw]
    conditions = assemble(domain_rules, my_rules.for_generation(ctx.session, domain), inputs)  # 켜진 분야 범위 내 규칙
    start, start_note = start_date(conditions, facts, date.today(), start_term=pack.terms.get("start", "시작"))
    noted = [*(dict(a) for a in assumptions), *start_note]
    s = setting(
        pack,
        level,
        start,
        condition_tags(conditions),
        conditions=conditions,
        strict_tags=is_specialty_domain(pack.id),
    )
    if fixed is not None:
        s = replace(s, resources=(), allow_resources=False,  # 가져오기: 자원 자동 붙이기 끄기(모든 정밀도)
                    calendar=calendar or s.calendar)
    effective = [c for c in conditions if c.layer not in ("base", "domain") and c.enabled]
    brief = Brief(level, request, [dict(f) for f in facts], noted, effective, list(s.known_tags), list(required),
                  list(pins))
    return await _run(_Loop(ctx, llm, pack, brief, s, conditions, notes, fixed), noted, max_rounds)


async def _run(loop: _Loop, noted: list[dict], max_rounds: int) -> GenResult:
    try:
        await loop.run(max_rounds)
    except (LlmNotReady, LlmFailed) as error:
        return loop.result(noted, failure=_llm_message(error))
    except _Stopped:
        return loop.result(noted, stopped=True)
    return loop.result(noted)


async def _from_base(ctx: ToolContext, llm: LlmClient, row: ScheduleDraft, request: str, max_rounds: int) -> GenResult:
    """바탕 초안(row)에 검토 수정을 넣은 일정·조건에서 고침 회차만 돈다. 시작일·달력·자원은 그 일정의 것을 쓰고,
    분야 프로필을 새로 합성하지 않는다(LLM 호출은 고침뿐)."""
    review = review_of(row)
    edits = Edits(**review["edits"])
    drafted = from_json(row.schedule_json)
    applied = apply_review(drafted, read_conditions(row.conditions_json)[0], edits)
    schedule, conditions = applied.schedule, applied.conditions
    removed = {a.id: a.name for a in drafted.activities if a.id in edits.removed}
    unmatched = frozenset(unmatched_required(review["required"], removed, {a.id for a in schedule.activities}))
    required = [{"item": r["item"],
                 "activity_ids": [] if n in unmatched else [i for i in r.get("activity_ids", ()) if i not in removed]}
                for n, r in enumerate(review["required"], start=1)]
    pack = resolve_pack(row.domain)
    s = replace(setting(pack, row.level, schedule.start, condition_tags(conditions), conditions=conditions),
                calendar=schedule.calendar, resources=schedule.resources)
    noted = [dict(a) for a in row.assumptions_json]
    effective = [c for c in conditions if c.layer not in ("base", "domain") and c.enabled]
    brief = Brief(row.level, request, [], noted, effective, list(s.known_tags))
    living = {i for r in required for i in r["activity_ids"]}
    kept = {a.id: a.name for a in schedule.activities if a.id in living}
    loop = _Loop(ctx, llm, pack, brief, s, conditions, [], base=_Base(schedule, removed, required, kept, unmatched))
    if not loop.start():
        raise NothingToFix
    return await _run(loop, noted, max_rounds)
