"""ui.open_window — 화면에 프로그램 창을 열게 한다."""

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, model_serializer

from app.agent.events import AgentEvent
from app.tools.context import ToolContext, ToolError
from app.tools.registry import tool

# 화면(frontend/src/programs)에 있는 프로그램. 일정판(schedule)은 스케줄·간트차트·CPM·공정률로 나뉘었다(Task 16b).
# 화면에 프로그램을 더하면 여기와 prompts/system.md 의 프로그램 목록에 같이 더한다.
Program = Literal[
    "chat", "questionnaire", "workflow", "approvals", "explorer", "settings", "devconsole",
    "schedule-table", "gantt", "cpm", "progress", "milestones", "compare", "conditions", "delays", "reports", "contacts", "library",
    "projects", "points", "draft-review", "export",
]
# 화면에 창이 없는 이름 — 받은 그대로 화면에 보내고 화면의 resolveProgram 이 푼다(Program 목록에는 남는다).
# milestones: 마일스톤 추적은 공정률 창의 위젯이다(공정률 창을 연다).
ALIASES = {"milestones": "progress"}
# 별칭 milestones 로 열 때 결과에 싣는 글 — 화면(공정률 창의 show=milestones)이 하는 일. 사용자의 위젯 배치를 바꾸는 것은
# 사용자의 편집과 이 「열어 줘」뿐이라 무엇을 했는지 결과가 말한다.
MILESTONES_NOTE = ("진도율 창을 열고 마일스톤 추적 위젯이 보이게 스크롤해 잠깐 강조한다. 위젯이 꺼져 있었으면 켜서 "
                   "사용자의 위젯 배치에 저장한다.")

# 관리자만 여는 프로그램(화면 매니페스트의 adminOnly 와 같게 — 맞춤 시험이 있다).
ADMIN_ONLY = {"devconsole": "개발 콘솔"}
# 현장 관리자에게는 없는 프로그램(화면 매니페스트의 noField 와 같게 — 맞춤 시험이 있다).
NO_FIELD = {"contacts": "연락처", "projects": "프로젝트 관리"}

DESCRIPTION = (
    "사용자 화면에 프로그램 창을 연다. program: chat(에이전트 대화) · questionnaire(질문지) · workflow(워크플로우) · "
    "approvals(승인함) · explorer(탐색기) · settings(설정) · devconsole(개발 콘솔, 관리자용) · schedule-table(스케줄: 일정 표) · gantt(간트차트) · "
    "cpm(CPM 네트워크) · progress(진도율 — 옛 이름 공정률: 계획·실적 진도율과 S-커브) · "
    "milestones(마일스톤 추적: 진도율 창 안의 위젯 — 진도율 창을 열고 이 위젯을 보이게 한다. 마일스톤 기한을 지키고 있는지 — "
    "마일스톤 차트와 표, 위험한 것의 사유) · compare(비교판) · conditions(조건·규칙) · "
    "delays(지연 기록) · reports(보고서) · contacts(연락처: 이 프로젝트의 협력사 주소록과 문자·통화, 현장 관리자 제외) · library(자료함) · "
    "projects(프로젝트 관리: 프로젝트 이름·AI 가 부를 이름·주소·소개, 현장 관리자 제외) · "
    "points(관리 포인트: 앞으로 몇 주 안에 시작하는 크리티컬·크리티컬 직전 작업의 주별 보드와 버전별 바뀜, 당김 효과·담당자 연락) · "
    "draft-review(초안 검토: 저장 전 일정 초안에서 작업을 빼고 날짜를 못 박는 창) · "
    "export(내보내기: 미리보기를 보고 엑셀·인쇄용 PDF·원본 양식으로 내보내는 창 — 창을 열 뿐 파일은 사용자가 창에서 내려받는다). "
    "일정 창의 params: id(일정 id, 없으면 사용자가 고른 지금 일정) · activity(고르고 보일 액티비티 id). "
    "contacts 의 params: id(일정) · contact(고를 연락처 id) · tab(messages 또는 calls). "
    "draft-review 의 params: id(초안 id) · session(그 초안을 만든 대화 id). "
    "export 의 params: id(일정) · target · format."
)


class OpenWindowIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    program: Program = Field(description="열 프로그램 id (예: gantt)")
    params: dict[str, str] = Field(default_factory=dict, description="창에 넘길 값 (예: {\"id\": \"3\", \"activity\": \"A2020\"})")


class OpenWindowOut(BaseModel):
    opened: bool
    note: str | None = None  # 별칭으로 열 때만(MILESTONES_NOTE) — 없으면 결과에 싣지 않는다

    @model_serializer(mode="wrap")
    def _without_empty_note(self, handler):
        out = handler(self)
        if out.get("note") is None:
            out.pop("note", None)
        return out


@tool("ui.open_window", DESCRIPTION)
def open_window(args: OpenWindowIn, ctx: ToolContext) -> OpenWindowOut:
    if args.program in ADMIN_ONLY and (ctx.user is None or ctx.user.role != "admin"):
        raise ToolError(f"관리자만 열 수 있는 프로그램입니다: {ADMIN_ONLY[args.program]}")
    if args.program in NO_FIELD and ctx.user is not None and ctx.user.role == "field":
        raise ToolError(f"현장 관리자는 열 수 없는 프로그램입니다: {NO_FIELD[args.program]}")
    ctx.emit(AgentEvent("open_window", {"program": args.program, "params": dict(args.params), "explicit": True}))
    return OpenWindowOut(opened=True, note=MILESTONES_NOTE if args.program == "milestones" else None)
