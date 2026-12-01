# 마일스톤 창 Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** 조건으로 약속한 마일스톤을 몇 개 지키고 있고 무엇이 왜 위험한지를 새 창 「마일스톤」(한 줄 흐름 + 표 + 「왜」 판), 내보내기 창의 여덟째 대상(A4 가로 PDF·엑셀), 에이전트 읽기 도구가 **같은 서버 계산 하나**로 보여 준다.

**Architecture:** 서버의 한 함수 `programs.milestones.service.read` 가 일정 보기 자료·조립한 조건·점검 결과·지연 기록에서 줄(약속·예상·약속 대비·상태·까닭)과 요약(한 문장)과 줄마다의 「왜」를 계산하고, 읽기 API·엑셀 책·에이전트 도구가 그 결과를 그대로 쓴다. 화면은 그 응답을 그리기만 한다 — 흐름·「왜」 그리기 부품은 `src/shared/milestones` 에 두어 창(`programs/milestones`)과 내보내기 창의 PDF 쪽(`programs/export/pdf`)이 같은 부품을 쓴다(프로그램끼리는 import 하지 못한다).

**Tech Stack:** FastAPI · SQLAlchemy/SQLite · pydantic v2 · openpyxl · pytest / React 19 · TypeScript · zustand · vitest · Playwright(스크린샷). 새 의존성·새 표·마이그레이션 없음.

**Spec:** `docs/superpowers/specs/2026-12-01-milestone-view-design.md`(권위). 실행하는 사람은 이 계획과 함께 읽는다. 화면 배치·치수는 `~/reports/chronos_마일스톤_시안_20261201/shots/시안2_*.png` 와 `index.html` 의 시안 2(`timeline()` · `.mt`) — 설계가 시안과 다르게 정한 곳(버전 고르기 없음 · 여유(TF) 칸 없음 · 「기준 계획」 · [그림 내보내기] 없음 · 화면에 에이전트 문장 없음)은 설계를 따른다. 꼴의 본보기는 `docs/superpowers/plans/2026-11-30-export.md`.

## Global Constraints

- 브랜치 `feature/milestone-view`. main 에서 일하지 않는다. 푸시·병합·실서버 배포는 PM 확인 뒤. **씨앗(`app/seed`)은 건드리지 않는다**(설계 8절은 「나중에」) — 화면 확인은 시험 자료(`tests/milestone_kit.py`)로.
- 판단은 LLM, 검증과 계산은 코드: 약속·예상일·약속 대비·상태·한 문장·까닭 한 줄·「왜」는 모두 코드가 만든다. 이 길 어디에서도 LLM 을 부르지 않는다. 까닭은 자료(지연 기록·기준 계획 대비 일수)의 사실만 — 원인을 짐작해 적지 않는다.
- 한 함수: 화면·PDF·엑셀·에이전트 도구는 `service.read` 의 결과만 쓴다. 화면·책·도구에서 일수·상태·문장을 다시 계산하지 않는다.
- 마일스톤 = `kind != "task"`. 약속 = 날짜 조건이 걸린 마일스톤만. 약속 종류의 화면 글: 「준공 기한」(`finish_by` — 후행이 없는 종료 마일스톤만) · 「기한 조건」(`milestone_by`) · 「시작 못 박기」(`start_on`, 대상이 마일스톤일 때) · 「기준 계획」(그 밖 — 약속 아님, 약속일 = `plan_finish`). 둘 이상이면 가장 이른 날짜. 꺼진 조건은 세지 않는다. 대상이 마일스톤이 아닌 작업이면 나오지 않는다.
- 예상일 = 공정률 창의 「실적·예측」(`Bar.finish`). 약속 대비 = `cal.workdays_between(약속일, 예상일, tags)`(양수 = 늦음 · 음수 = 일찍 · 0 = 「그날」). **이 창의 모든 일수는 이 셈 하나** — `harness/checks.py` 의 위반 글·일수(`Violation.message`·`amount`)는 화면·책·도구에 옮기지 않고 「위반인가」만 쓴다(글 「조건 위반」).
- 상태(글 + 모양 + 색을 늘 함께 — 색만으로 말하지 않는다): 「끝남 · 약속대로」/「끝남 · n일 늦게」/「끝남 · n일 일찍」 ✓ · 「늦을 전망 · n일」 ▲ · 「빠듯함 · 여유 n일」 ◐(안 끝났고 약속 대비 ≤ 0, 여유 ≤ **7근무일**) · 「지킬 전망」 ●.
- 남은 날 = 기준일(Data Date, 없으면 오늘)에서 약속일까지의 달력일. 맨 위 숫자와 한 문장은 **약속만** 센다(약속이 하나도 없을 때만 계획 기준).
- 수: 많을 때 = 마일스톤 **11개** 이상(묶음 = WBS 맨 위 단계) · 이름표 단 최대 **4** · 이르는 작업 최대 **6** · 지연 기록 최대 **5개** · 까닭 글 **60자**.
- 설계가 못 박은 글은 그대로: 「약속한 날」 · 「기준 계획」 · 「조건으로 약속한 것만」|「모두」 · 「전체 기간」|「앞으로 3달」 · 「오늘(기준일)」 · 「이 날짜에 이르는 작업」 · 「기록된 지연이 없습니다」 · 「아직 일정에 반영하지 않은 지연 {n}건({작업 이름들})」 · 「기준 계획이 약속일보다 {d}일 늦게 잡혀 있습니다」 · 「{작업 이름} {d}일 지연 — {기록의 까닭}」 · 「{작업 이름} 종료가 기준 계획보다 {d}일 늦음」 · 「이 일정에는 마일스톤이 없습니다 — 기간 0 인 작업이 마일스톤입니다」 · 「약속한 날(기한 조건)이 없습니다 — 마일스톤 n개를 처음 계획과 견줍니다」 · 「마일스톤 현황은 엑셀·PDF 로 냅니다」 · [간트에서 보기] · [내보내기…] · [모두 펼치기]·[모두 접기].
- 읽기 전용: 이 창·API·도구는 일정·조건·지연을 고치지 않는다. 지금 버전만 본다. 초안은 대상이 아니다.
- 화면 검수 네 가지: 1920×1080 에서 넘침·잘림·가로 스크롤 없음 · 긴 목록은 묶음 + 찾기 · 기계 출력은 묶어 보기 · FHD 스크린샷이 증거.
- 저장소 규칙: `src/programs/<a>` 는 다른 `src/programs/<b>` 를 import 하지 않는다(`src/shared`·`src/os` 만). 줄 수 — `backend/app` 파일 400 권장·800 상한, 함수 50·100 / `frontend/src` 파일 300 권장·600 상한(`python scripts/check_lines.py .`). 화면 글·오류 글·주석은 한국어.
- `.env` 를 읽지 않는다. 실서버 포트 8210·5600·6333·8220 과 8215·5605, `~/projects/chronos/data` 를 건드리지 않는다 — 화면 확인은 격리 사본 **8217·5607**.
- 백엔드 시험: `cd backend && .venv/bin/python -m pytest <경로> -q --basetemp=<scratchpad>/pt` 뒤 바로 `rm -rf <scratchpad>/pt`. 전체(약 26분)는 Task 12 에서만. 기준선 실패 3건(outreach — `tests/e2e/test_outreach_flow.py::test_contacts_outreach_flow` · `tests/outreach/text/test_responder_rules.py::test_enqueue_answers_while_the_worker_runs_and_leaves_nothing_running` · `tests/programs/test_outreach_batches_api.py::test_server_dying_mid_batch_leaves_the_rest_as_drafts_and_a_retry_sends_nothing`)은 고치지 않는다.
- 화면 시험: `cd frontend && npx vitest run <경로>` · `npx eslint src` · `npm run typecheck`(`npm run lint` 는 쓰지 않는다).
- 화면 묶음 `backend/app/web` 은 손으로 고치지 않고 `scripts/build-web.sh` 로 Task 12 에서 한 번만 다시 빌드한다.
- 커밋은 자기 경로만 `git add <경로>`(작업 트리의 `docs/contest/assets/…` 등 남의 파일을 싣지 않는다). stash·reset·checkout --·restore·clean·force-push 금지.

## Review Focus

1. 약속일이 쉬는 날이거나 실적이 주말에 찍혔다(금요일 약속 · 토요일 실적) → 날짜는 늦었는데 약속 대비는 0 이다. 상태는 이 창의 셈대로 「끝남 · 약속대로」이고 `violated` 가 참이라 「조건 위반」이 함께 보인다 — 점검의 「1일 늦습니다」가 화면에 섞이지 않는다 → Task 1·3.
2. 조건이 지워진 작업 id·마일스톤이 아닌 작업을 가리키거나, 꺼졌거나, 조립에서 졌거나, 형식이 틀렸다(date 없음) → 오류 없이 그 조건만 빠지고 그 마일스톤은 「기준 계획」으로 남는다 → Task 1.
3. 이름·지연 까닭이 아주 길거나(80자) `=1+1` 꼴이다 → 까닭은 60자에서 잘리고(전체는 판), 한 문장 띠·표 칸·흐름 이름표는 말줄임으로 넘치지 않고, 엑셀에서는 수식이 아닌 글 칸이다 → Task 2·5·7·8.
4. 창·미리보기를 열어 둔 사이 일정이 새 버전이 되거나 지연 기록이 반영된다 → 창은 다시 읽고, PDF 는 [인쇄] 전에 다시 견줘 다르면 인쇄하지 않고, 엑셀은 409 → Task 5·8·10.
5. 마일스톤이 모두 같은 날이거나(이름표 5개 이상 겹침) 일정 기간이 하루이거나 약속일이 일정 완료일보다 한참 뒤다 → 좌표가 NaN·기간 밖이 되지 않고, 다섯째 단부터는 이름표 없이 점만 그린다 → Task 6.

---

## 파일 구조

| 파일 | 맡는 일 |
|---|---|
| `backend/app/programs/milestones/`(새): `promises.py` · `rows.py` · `why.py` · `sentence.py` · `schemas.py` · `service.py` · `router.py` | 약속 정하기 · 줄 셈(약속 대비·상태·차례) · 「왜」(사슬·지연·까닭 한 줄) · 요약·한 문장 · 응답 모양 · 읽기 한 함수 · API |
| `backend/app/programs/progress/service.py`, `store/activity.py` | 공정률 창과 함께 쓰는 셈을 밖에서 부를 수 있게 · 접속 기록 이름 |
| `backend/app/tools/data/read_milestones.py`(새), `agent/prompts/guides/milestones.md`(새), `agent/context.py` | 에이전트 읽기 도구 · 안내 |
| `backend/app/programs/export/book.py`·`book_milestones.py`(새)·`original.py`·`schemas.py`·`service.py` | 여덟째 대상 · 마일스톤 책 |
| `backend/app/tools/ui/open_window.py`, `agent/prompts/system.md` | 창 목록 |
| `backend/app/programs/devconsole/harness_milestones.py`(새)·`catalog.py` | 하네스 목록 한 줄(`harness_live.py` 는 이미 800줄 상한이라 새 파일) |
| `backend/tests/milestone_kit.py`(새) | 시험 자료(늦음·조용함·많을 때 19개) — 화면 확인도 이것으로 |
| `frontend/src/shared/milestones/`(새): `milestonesApi.ts` · `format.ts` · `flow.ts` · `FlowSvg.tsx` · `WhyBody.tsx` · `milestones.css` · `testKit.ts` | 응답 타입·읽기 · 글 꼴 · 흐름 셈(순수) · 흐름 그림 · 「왜」 본문 — 창과 PDF 가 함께 쓴다 |
| `frontend/src/programs/milestones/`(새): `index.ts` · `Milestones.tsx` · `MilestonesTab.tsx` · `MilestoneTable.tsx` · `tableState.ts` · `WhyPanel.tsx` · `milestones-tab.css` | 창 |
| `frontend/src/programs/index.ts`, `os/registry.ts`, `os/agentView.ts`, `shared/toolLabels.ts` | 등록 |
| `frontend/src/shared/export/open.ts`, `programs/export/exportState.ts`·`StepOptions.tsx`·`exportApi.ts`·`pdf/OtherPdf.tsx`·`pdf/MilestonePages.tsx`(새) | 내보내기 창의 대상 · PDF 쪽 |

---

### Task 1: 약속 정하기 · 줄 셈(약속 대비·상태·남은 날·차례) `[opus]`

**Files:**
- Create: `backend/app/programs/milestones/__init__.py`·`promises.py`·`rows.py`
- Modify: `backend/app/programs/progress/service.py`
- Test: `backend/tests/programs/test_milestone_rows.py`, `backend/tests/programs/test_progress_api.py`(시험 하나 더함)

**Interfaces:**
- Consumes: `app.core.progress.Bar` · `app.core.calendar.WorkCalendar` · `app.harness.conditions.Condition`·`duplicated_later`·`condition_problem`.
- Produces (`progress/service.py` — 이름만 밖으로 낸다, 동작 그대로):

```python
def read_schedule(session, schedule_id: int) -> tuple[dict, Schedule, list[dict]]   # 지금의 _read(404·422 그대로). progress() 가 이것을 부른다
def bars_of(view: dict) -> list[Bar]                                               # 지금의 _bars
def root_of(code: str, parents: dict[str, str | None]) -> str | None               # 지금의 _root
def forecast_delta(cal: WorkCalendar, b: Bar, base: date | None) -> int | None     # base 가 None 이면 None, 아니면 cal.workdays_between(base, b.finish, b.tags). _milestones 의 delta 가 이것을 부른다
```

- Produces (`promises.py`):

```python
PromiseKind = Literal["finish_by", "milestone_by", "start_on", "plan"]
KIND_LABEL = {"finish_by": "준공 기한", "milestone_by": "기한 조건", "start_on": "시작 못 박기", "plan": "기준 계획"}
@dataclass(frozen=True)
class Promise:
    kind: PromiseKind
    date: date | None            # plan 이고 Plan 이 없으면 None
    condition_id: str | None     # plan 이면 None
def promises(bars: list[Bar], relations: list[dict], conditions: Sequence[Condition]) -> dict[str, Promise]
#   bars = 일정의 모든 막대(마일스톤만 열쇠가 된다), relations = view["relations"]({"pred","succ",…}), conditions = assemble_all 을 거친 목록
```

  - 세는 조건: `enabled` 이고 `duplicated_later` 가 아니고 `condition_problem(c) is None` 인 `finish_by`·`milestone_by`·`start_on`. `finish_by` 는 `kind == "finish_ms"` 이고 어느 관계의 `pred` 도 아닌 마일스톤에만. `milestone_by`·`start_on` 은 `params["activity_id"]` 가 마일스톤일 때만.
  - 한 마일스톤에 둘 이상이면 가장 이른 날짜, 날짜가 같으면 `finish_by` → `milestone_by` → `start_on` 차례. 조건이 없으면 `Promise("plan", b.plan_finish, None)`.

- Produces (`rows.py`):

```python
Status = Literal["late", "tight", "ok", "done", "planned"]
TIGHT_DAYS = 7
GLYPH = {"late": "▲", "tight": "◐", "ok": "●", "done": "✓", "planned": "○"}
@dataclass(frozen=True)
class Line:
    bar: Bar
    promise: Promise
    delta: int | None        # forecast_delta(cal, bar, promise.date)
    status: Status
    days_left: int | None    # (promise.date − data_date).days. 끝났거나 약속일이 없으면 None
    @property
    def done(self) -> bool   # bar.actual_finish is not None
def line(b: Bar, p: Promise, cal: WorkCalendar, data_date: date) -> Line
def status_text(l: Line) -> str
def ordered(lines: list[Line]) -> list[Line]
```

  - 상태: 끝났으면 `done` · 약속일이 없으면 `planned` · `delta > 0` → `late` · `-delta <= TIGHT_DAYS` → `tight` · 그 밖 `ok`.
  - 글: 설계 3절의 여섯 글 그대로. 약속일 없이 끝난 것은 「끝남」, `planned` 는 「예정」.
  - 차례: late(`delta` 큰 순) → tight(여유 작은 순) → ok(약속일 순) → planned(예상일 순) → done(예상일 순). 같으면 일정의 차례.

- [ ] **Step 1: 실패하는 시험** — 주 5일 달력(공휴일 없음), 기준일 2027-03-03. 막대는 시험 파일의 도우미 `ms(id, plan, now, *, kind="finish_ms", done=None)` 로 손으로 만든다(`test_progress_api.py` 의 `Bar(...)` 도우미와 같은 꼴). M1 기초 완료(Plan 3/5 · 지금 3/10) · M2 골조 완료(3/19 · 3/24) · M3 준공(3/26 · 3/31), 관계 `M1→M3`·`M2→M3`.

```python
FB = Condition("in.finish_by", "input", "finish_by", {"date": "2027-04-09"}, "준공 기한", "프롬프트")
MB = Condition("in.ms.M2", "input", "milestone_by", {"activity_id": "M2", "date": "2027-03-22"}, "골조 기한", "프롬프트")
def test_only_conditioned_milestones_are_promises():
    p = promises(BARS, RELS, assemble_all([FB, MB]))
    assert (p["M1"].kind, p["M1"].date) == ("plan", date(2027, 3, 5))
    assert (p["M2"].kind, p["M2"].date, p["M2"].condition_id) == ("milestone_by", date(2027, 3, 22), "in.ms.M2")
    assert (p["M3"].kind, p["M3"].date) == ("finish_by", date(2027, 4, 9))
def test_finish_by_needs_a_terminal_finish_milestone(): ...    # 관계에 M3→M1 을 더해 후행 없는 종료 마일스톤이 없으면 finish_by 약속 0
def test_earliest_condition_wins_and_ties_go_to_finish_by(): ...   # M3 에 milestone_by 2027-04-02 → ("milestone_by", 4/2) · 같은 날 4/9 → "finish_by"
def test_start_on_counts_only_on_a_milestone(): ...             # start_ms S 에 start_on → "start_on" · task B 에 start_on → B 는 열쇠에 없다
@pytest.mark.parametrize("bad", [replace(MB, enabled=False), replace(MB, params={"activity_id": "ZZ", "date": "2027-03-22"}),
                                 replace(MB, params={"activity_id": "B", "date": "2027-03-22"}), replace(MB, params={"activity_id": "M2"})])
def test_unusable_conditions_fall_back_to_the_plan(bad):         # Review Focus 2 — 예외 없음
    assert promises(BARS, RELS, assemble_all([bad]))["M2"].kind == "plan"
def test_overridden_condition_is_not_counted(): ...             # 겹 domain 의 milestone_by M2 3/15 + 겹 input 의 MB → 3/22 (진 조건은 세지 않는다)
@pytest.mark.parametrize(("promise", "now", "done", "delta", "status", "text"), [
    (D(3, 22), D(3, 24), None, 2, "late", "늦을 전망 · 2일"), (D(4, 9), D(3, 31), None, -7, "tight", "빠듯함 · 여유 7일"),
    (D(4, 12), D(3, 31), None, -8, "ok", "지킬 전망"), (D(3, 31), D(3, 31), None, 0, "tight", "빠듯함 · 여유 0일"),
    (D(3, 5), D(3, 5), D(3, 5), 0, "done", "끝남 · 약속대로"), (D(3, 5), D(3, 10), D(3, 10), 3, "done", "끝남 · 3일 늦게"),
    (D(3, 5), D(3, 3), D(3, 3), -2, "done", "끝남 · 2일 일찍"), (None, D(3, 10), None, None, "planned", "예정"), (None, D(3, 3), D(3, 3), None, "done", "끝남"),
    (D(3, 5), D(3, 6), D(3, 6), 0, "done", "끝남 · 약속대로"),          # Review Focus 1 — 금요일 약속 · 토요일 실적
])
def test_delta_status_and_text(promise, now, done, delta, status, text): ...
def test_days_left_counts_calendar_days_from_the_data_date(): ...   # 약속 3/22 → 19 · 끝난 것 None · 약속일 없음 None
def test_order_puts_the_latest_first(): ...                        # late +3, late +2, tight 0, tight 7, ok, planned, done 차례의 id
# tests/programs/test_progress_api.py
def test_milestone_table_uses_the_shared_delta(): ...              # service._milestones(bars, names, cal) 의 delta == forecast_delta(cal, b, b.plan_finish)
```

- [ ] **Step 2: 실패 확인** — `pytest tests/programs/test_milestone_rows.py -q` → `ModuleNotFoundError: app.programs.milestones`.
- [ ] **Step 3: 구현** — 위 Interfaces 대로. `progress/service.py` 는 이름 바꿈과 `forecast_delta` 뽑아내기뿐(응답은 한 글자도 바뀌지 않는다).
- [ ] **Step 4: 통과 확인** — 위 파일 + `pytest tests/programs/test_progress_api.py tests/programs/test_export_more.py tests/tools/test_new_read_tools.py -q` PASS.
- [ ] **Step 5: 커밋** — `feat(milestones): 약속 정하기 · 약속 대비·상태 셈(공정률 창과 같은 셈)`

### Task 2: 「왜」 — 이르는 작업 사슬 · 지연 기록 · 까닭 한 줄 `[opus]`

**Files:**
- Create: `backend/app/programs/milestones/why.py`
- Test: `backend/tests/programs/test_milestone_why.py`

**Interfaces:**
- Consumes: `Line`·`Promise`(Task 1), `Bar`, `WorkCalendar`.
- Produces:

```python
CHAIN_MAX, DELAYS_MAX, REASON_MAX = 6, 5, 60
NO_DELAYS = "기록된 지연이 없습니다"                       # 화면이 쓰는 글 — 응답에는 싣지 않는다(delays 가 빈 목록)
PLAN_LATE = "기준 계획이 약속일보다 {}일 늦게 잡혀 있습니다"
@dataclass(frozen=True)
class DelayFact:
    activity_id: str; days: int; cause: str; day: date; status: str      # "reflected" | "open"
def chain(target: str, bars: dict[str, Bar], relations: list[dict], critical: set[str]) -> list[str]
def why(l: Line, bars: dict[str, Bar], relations: list[dict], names: dict[str, str], critical: set[str],
        delays: list[DelayFact], cal: WorkCalendar, violated: bool) -> dict      # WhyOut 모양(Task 3)
def reason(l: Line, w: dict, bars: dict[str, Bar], names: dict[str, str], cal: WorkCalendar) -> str    # 자르지 않은 글
def cut(text: str, limit: int = REASON_MAX) -> str        # limit 자를 넘으면 앞 limit−1 자 + "…"
```

  - `chain`: `target` 에서 선행(`succ == 지금` 인 관계의 `pred`)을 거슬러 올라가며 `bars[pred].finish` 가 가장 늦은 것을 따라간다 — 같으면 `critical` 에 든 것 → id 순. 선행이 없을 때까지(이미 지난 id 를 만나면 멈춘다). 가까운 것부터, `target` 자신은 뺀다.
  - `why` 의 칸: `promise`·`forecast`·`delta`·`plan`·`violated` · `plan_note`(조건 약속이고 `workdays_between(약속일, plan_finish, tags) > 0` 이면 `PLAN_LATE`, 아니면 None) · `chain`(사슬에서 **끝나지 않은 작업 모두 + 가장 가까운 끝난 작업 하나**를 가까운 순으로 `CHAIN_MAX` 개까지 — `{id, name, start, finish, done, critical}`) · `delays`(사슬 **전체**의 `reflected` 지연을 일수 큰 순 → 날짜 늦은 순으로 `DELAYS_MAX` 개 — `{activity_id, name, days, cause, date}`) · `open_count`·`open_names`(사슬 전체의 `open` 지연 건수와 작업 이름, 겹침 없이 사슬 차례).
  - `reason`: 끝났으면 `delta` 0 → 「약속한 날에 끝남({m}/{d})」 · 양수 → 「약속보다 {n}일 늦게 끝남({m}/{d})」 · 음수 → 「약속보다 {n}일 일찍 끝남({m}/{d})」 · 약속일 없음 → 「끝남({m}/{d})」(계획 줄은 「약속」 자리에 「기준 계획」). 안 끝났으면 `w["delays"][0]` 이 있으면 「{작업 이름} {d}일 지연 — {까닭}」(까닭이 비면 「{작업 이름} {d}일 지연」), 없으면 사슬 전체에서 `workdays_between(plan_finish, finish, tags)` 가 가장 큰(0 보다 큰, 같으면 가까운) 작업으로 「{작업 이름} 종료가 기준 계획보다 {d}일 늦음」, 그것도 없으면 `""`.

- [ ] **Step 1: 실패하는 시험** — Task 1 의 막대에 A 기초 공사(Plan 3/1~3/5 · 지금 3/1~3/10) · B 골조 공사(3/8~3/19 · 3/11~3/24) · C 마감 공사(3/22~3/26 · 3/25~3/31)와 관계 `A→B→C`·`A→M1`·`B→M2`·`C→M3` 를 더한다.

```python
def test_chain_follows_the_latest_predecessor():
    assert chain("M2", BARS, RELS, set()) == ["B", "A"] and chain("M3", BARS, RELS, set()) == ["C", "B", "A"]
def test_chain_tie_goes_to_critical_then_id(): ...          # 같은 날 끝나는 선행 X·Y → critical={"Y"} 이면 Y, 없으면 X
def test_shown_chain_is_the_unfinished_and_the_last_finished(): ...   # A 끝남 · 그 앞에 끝난 Z → M2 의 chain 칸 id == ["B", "A"](Z 없음) · 끝나지 않은 8개면 6개
def test_reflected_delays_are_facts_and_open_ones_are_only_counted():
    facts = [DelayFact("A", 3, "비로 타설 중지", D(3, 3), "reflected"), DelayFact("B", 1, "", D(3, 12), "reflected"), DelayFact("B", 2, "자재", D(3, 15), "open")]
    w = why(L2, BARS, RELS, NAMES, set(), facts, CAL, True)
    assert [(d["name"], d["days"]) for d in w["delays"]] == [("기초 공사", 3), ("골조 공사", 1)]
    assert (w["open_count"], w["open_names"], w["violated"]) == (1, ["골조 공사"], True)
    assert reason(L2, w, BARS, NAMES, CAL) == "기초 공사 3일 지연 — 비로 타설 중지"
def test_six_reflected_delays_show_five(): ...
def test_without_delay_records_the_reason_is_only_the_plan_gap():
    w = why(L2, BARS, RELS, NAMES, set(), [], CAL, False)
    assert w["delays"] == [] and reason(L2, w, BARS, NAMES, CAL) == "골조 공사 종료가 기준 계획보다 3일 늦음"
def test_nothing_late_gives_an_empty_reason(): ...          # 지금 == Plan 인 사슬 → ""
def test_done_reasons(): ...                                # "약속한 날에 끝남(3/5)" · "약속보다 3일 늦게 끝남(3/10)" · "기준 계획보다 2일 일찍 끝남(3/3)" · "끝남(3/3)"
def test_plan_note_when_the_plan_is_already_past_the_promise(): ...   # 약속 3/15 · Plan 3/19 → PLAN_LATE.format(4) / 약속 3/22 → None / 계획 줄 → None
def test_long_text_is_cut_at_sixty():                       # Review Focus 3
    assert len(cut("가" * 80)) == 60 and cut("가" * 80).endswith("…") and cut("가" * 60) == "가" * 60
```

- [ ] **Step 2: 실패 확인** — `pytest tests/programs/test_milestone_why.py -q` → import 오류.
- [ ] **Step 3: 구현** — 위 Interfaces 대로.
- [ ] **Step 4: 통과 확인** — `pytest tests/programs/test_milestone_why.py tests/programs/test_milestone_rows.py -q` PASS.
- [ ] **Step 5: 커밋** — `feat(milestones): 「왜」 — 이르는 작업 사슬 · 반영된 지연 · 까닭 한 줄(사실만)`

### Task 3: 요약·한 문장 · 읽기 한 함수 · API `[opus]`

**Files:**
- Create: `backend/app/programs/milestones/sentence.py`·`schemas.py`·`service.py`·`router.py`, `backend/tests/milestone_kit.py`
- Modify: `backend/app/store/activity.py`
- Test: `backend/tests/programs/test_milestones_api.py`

**Interfaces:**
- Consumes: Task 1·2 · `read_schedule`·`bars_of`·`root_of`(Task 1) · `assemble_all`·`read_conditions` · `harness.checks.check` · `store.delays.listed` · `agent.context.today`.
- Produces (`schemas.py` — 응답 칸 이름. 화면 타입(Task 6)·책(Task 5)·도구(Task 4)가 이 이름을 쓴다):

```python
class ChainOut(BaseModel): id: str; name: str; start: date; finish: date; done: bool; critical: bool
class DelayLineOut(BaseModel): activity_id: str; name: str; days: int; cause: str; date: date
class WhyOut(BaseModel):
    promise: date | None; forecast: date; delta: int | None; plan: date | None; violated: bool; plan_note: str | None
    chain: list[ChainOut]; delays: list[DelayLineOut]; open_count: int; open_names: list[str]
class RowOut(BaseModel):
    id: str; name: str; group: str                       # 맨 위 WBS 코드(없으면 "")
    kind: PromiseKind; kind_label: str
    promise: date | None; forecast: date; done: bool; delta: int | None; days_left: int | None; plan: date | None
    critical: bool; status: Status; status_text: str; glyph: str; violated: bool
    reason: str; reason_full: str                        # reason = cut(reason_full)
    why: WhyOut
class GroupOut(BaseModel): code: str; name: str; total: int; late: int; tight: int
class CountsOut(BaseModel): all: int; late: int; tight: int; ok: int; done: int          # 표의 상태 칩 — 모든 줄
class SummaryOut(BaseModel):
    basis: Literal["promise", "plan", "none"]            # none = 마일스톤 없음
    total: int; remaining: int; keeping: int; late: int; tight: int; done: int; done_late: int   # basis 의 줄만 센다
    tone: Literal["late", "tight", "ok", "done", "none"]
    headline: str; detail: str | None
class SpanOut(BaseModel): start: date; finish: date
class MilestonesOut(BaseModel):
    schedule_id: int; name: str; version: int; data_date: date; data_date_assumed: bool
    span: SpanOut; many: bool; summary: SummaryOut; counts: CountsOut; groups: list[GroupOut]; rows: list[RowOut]
```

- Produces (`sentence.py`): `MANY = 11` · `EMPTY = "이 일정에는 마일스톤이 없습니다 — 기간 0 인 작업이 마일스톤입니다"` · `def josa(name: str) -> str`(마지막 글자가 받침 있는 한글이면 「이」, 그 밖은 「가」) · `def summary(lines: list[Line], names: dict[str, str], reasons: dict[str, str]) -> dict`(SummaryOut 모양, `reasons` = 줄 id → 자른 까닭).
  - 세는 줄: 조건 약속(`kind != "plan"`)이 하나라도 있으면 그것들만(`basis "promise"`), 없으면 모든 줄(`"plan"`), 줄이 없으면 `"none"` + `headline = EMPTY`.
  - `remaining` = 안 끝난 줄 · `keeping` = remaining − late · `done_late` = 끝난 줄 가운데 `delta > 0`.
  - 글(`{날짜}` 는 「3월 22일」 꼴):
    - late ≥ 1: `headline` 「남은 약속 {n}개 중 {k}개 지킬 전망」 · `detail` 「▲ {이름}{이|가} 약속({날짜})보다 {d}일 늦을 전망」 + (까닭이 있으면 「 — {까닭}」) + (late 가 둘 이상이면 「 · 외 {m}개」). 고르는 것은 `delta` 가 가장 큰 줄.
    - late 0 · remaining ≥ 1: 「남은 약속 {n}개 모두 지킬 전망」 + (tight ≥ 1 이면 「 · 빠듯함 {b}개」), `detail` None.
    - remaining 0: 「약속 {n}개를 모두 마쳤습니다」 + (done_late ≥ 1 이면 「 · {x}개는 늦게 끝남」).
    - basis plan: `headline` 은 늘 「약속한 날(기한 조건)이 없습니다 — 마일스톤 {n}개를 처음 계획과 견줍니다」, `detail` 은 late ≥ 1 일 때 위 꼴에서 「약속」을 「기준 계획」으로 바꾼 것.
  - `tone`: late ≥ 1 → late · tight ≥ 1 → tight · remaining ≥ 1 → ok · 줄이 있으면 done · 없으면 none.
- Produces (`service.py`): `def read(session: Session, schedule_id: int) -> MilestonesOut` — 없는 일정 404 · 계산할 수 없는 일정 422(`read_schedule` 그대로).
  - 조립: `view, ready, stored = read_schedule(...)` → `cal = WorkCalendar(ready.calendar)` · 기준일 = `view["data_date"] or context.today()` · `conditions = assemble_all(read_conditions(stored)[0])` · `report = check(schedule, conditions)`(`schedule` = `store.schedules.load` 의 저장 모양 — `tools/check/run_harness.py` 와 같은 부름) · `violated` = 그 줄의 `promise.condition_id` 를 가진 위반이 있고 그 위반의 `activity_ids` 에 그 마일스톤이 든다 · 지연 = `store.delays.listed` 의 줄을 `DelayFact(activity_id, days, cause, start_date, status)` 로.
  - `rows` 는 `ordered` 차례 · `many = len(rows) >= MANY` · `groups` = 맨 위 WBS 묶음을 일정의 차례로(마일스톤이 있는 것만, 묶음을 찾지 못한 줄이 있으면 끝에 `{"code": "", "name": "묶음 없음"}`) · `span.start` = 모든 작업 `es` 와 줄의 약속일·예상일·기준 계획 가운데 가장 이른 날, `span.finish` = `view["finish"]` 와 그것들 가운데 가장 늦은 날.
- Produces (`router.py`): `GET /api/schedules/{schedule_id}/milestones` → `MilestonesOut`(`Depends(current_user)` — 일정을 볼 수 있는 사람. 공정률 라우터와 같은 꼴).
- `store/activity.py` 의 `_PARTS` 에 `("/milestones", "마일스톤 보기", "마일스톤")` 을 `"/schedules"` 줄 앞에.
- Produces (`tests/milestone_kit.py`):

```python
def base() -> Schedule      # 2027-03-01 시작 · 주 5일 · WBS 1 기초·2 골조·3 마감. A 기초 공사(5일, wbs 1) → B 골조 공사(10일, 2) → C 마감 공사(5일, 3)
                            # M1 기초 완료(finish_ms, 1)←A · M2 골조 완료(2)←B · M3 준공(3)←C·M1·M2.  Plan: A 3/1~3/5 · B 3/8~3/19 · C 3/22~3/26
def slipped(s: Schedule) -> Schedule    # Data Date 3/3 · A 실적 시작 3/1 · 진도 0.2 · 남은 6일 → A ~3/10 · B 3/11~3/24 · C 3/25~3/31 (M1 3/10 · M2 3/24 · M3 3/31)
def cond(kind: str, day: str, activity_id: str | None = None, **over) -> dict     # 겹 "input" 조건의 저장 모양
def store(session, schedule: Schedule, conditions: list[dict], *, slip: bool = True) -> int   # 버전 1 = Plan → slip 이면 버전 2 = slipped(같은 조건, plan_change=False)
def late(session) -> int    # [finish_by 2027-04-09, milestone_by M2 2027-03-22]
def quiet(session) -> int   # [finish_by 2027-04-12, milestone_by M2 2027-04-05]
def many(session) -> int    # 묶음 5개 · 작업 19개 한 줄(각 5일) + 작업마다 finish_ms 19개(앞 마일스톤 → 마지막 마일스톤 관계로 마지막만 후행 없음) · slip.
                            # milestone_by 다섯(마지막이 아닌 마일스톤에): 둘은 Plan 날짜(늦음), 하나는 지금 예상일 + 근무일 5(빠듯함), 둘은 + 근무일 20 · finish_by 는 마지막 마일스톤의 예상일 + 근무일 30(날짜는 kit 이 달력으로 센다)
def delay(session, sid: int, activity_id: str, days: int, cause: str, day: date, status: str = "reflected") -> None   # store.delays.create 로 줄 하나
```

- [ ] **Step 1: 실패하는 시험**

```python
def test_rows_match_the_progress_window(client, session, admin):          # 설계 2절 「숫자가 다르면 실패」
    sid = kit.late(session); got = get(client, admin, sid); prog = {m["id"]: m for m in progress(client, admin, sid)["milestones"]}
    for r in got["rows"]:
        assert (r["forecast"], r["plan"]) == (prog[r["id"]]["actual_or_forecast"], prog[r["id"]]["plan"])
    assert by_id(got)["M1"]["delta"] == prog["M1"]["delta"] == 3
def test_late_schedule(client, session, admin):
    got = get(client, admin, kit.late(session))
    assert [(r["id"], r["kind"], r["status_text"], r["glyph"]) for r in got["rows"]] == [
        ("M1", "plan", "늦을 전망 · 3일", "▲"), ("M2", "milestone_by", "늦을 전망 · 2일", "▲"), ("M3", "finish_by", "빠듯함 · 여유 7일", "◐")]
    m2, m3 = by_id(got)["M2"], by_id(got)["M3"]
    assert (m2["promise"], m2["forecast"], m2["delta"], m2["days_left"], m2["violated"], m2["kind_label"]) == ("2027-03-22", "2027-03-24", 2, 19, True, "기한 조건")
    assert (m3["promise"], m3["delta"], m3["days_left"], m3["violated"]) == ("2027-04-09", -7, 37, False)
    s = got["summary"]
    assert (s["basis"], s["total"], s["remaining"], s["keeping"], s["late"], s["tight"], s["tone"]) == ("promise", 2, 2, 1, 1, 1, "late")
    assert s["headline"] == "남은 약속 2개 중 1개 지킬 전망"
    assert s["detail"] == "▲ 골조 완료가 약속(3월 22일)보다 2일 늦을 전망 — 골조 공사 종료가 기준 계획보다 3일 늦음"
    assert got["counts"] == {"all": 3, "late": 2, "tight": 1, "ok": 0, "done": 0} and got["many"] is False
    assert (got["data_date"], got["version"], got["span"]) == ("2027-03-03", 2, {"start": "2027-03-01", "finish": "2027-04-09"})
def test_delay_records_become_the_reason_and_open_ones_do_not(client, session, admin): ...
    # kit.delay(A, 3, "비로 타설 중지", 3/3) + kit.delay(B, 2, "자재", 3/15, "open") → M2.reason == "기초 공사 3일 지연 — 비로 타설 중지" ·
    # why.delays 1줄 · why.open_count == 1 · why.open_names == ["골조 공사"] · why.chain 의 id == ["B", "A"]
def test_quiet_schedule(client, session, admin): ...      # headline "남은 약속 2개 모두 지킬 전망" · detail None · tone "ok"
def test_no_conditions_counts_against_the_plan(client, session, admin): ...   # store(base(), []) → basis "plan" · headline "약속한 날(기한 조건)이 없습니다 — 마일스톤 3개를 처음 계획과 견줍니다" · late 3
def test_no_milestones(client, session, admin): ...       # tests.schedules.sample() → rows [] · summary.basis "none" · headline == EMPTY · groups []
def test_many(client, session, admin): ...                # len(rows) == 19 · many True · len(groups) == 5 · sum(g["total"]) == 19 · summary (total, late, tight) == (6, 2, 1) · 묶음마다 late == 그 묶음 줄의 late 수
def test_weekend_actual_is_on_time_here_but_flagged(client, session, admin): ...   # Review Focus 1 — milestone_by M1 2027-03-05, M1 실적 종료 2027-03-06(토) →
    # status_text "끝남 · 약속대로" · delta 0 · violated True · 응답 글 어디에도 "늦습니다" 없음
def test_summary_sentences():                             # sentence.summary 를 손으로 만든 Line 으로
    ...   # 늦음 둘(+5 준공 · +2 골조 완료) → detail "▲ 준공이 약속(4월 9일)보다 5일 늦을 전망 — … · 외 1개"
    ...   # 까닭이 "" → " — " 없음 · 빠듯함 하나 → "남은 약속 3개 모두 지킬 전망 · 빠듯함 1개"
    ...   # 모두 끝남(하나는 늦게) → "약속 3개를 모두 마쳤습니다 · 1개는 늦게 끝남" · tone "done"
def test_josa(): assert (josa("골조 완료"), josa("준공"), josa("Phase 2")) == ("가", "이", "가")
def test_login_missing_and_broken(client, session, admin): ...   # 401 · 404 not_found · 422 schedule_invalid(고리가 있는 일정)
def test_reading_is_logged_as_milestones(): assert feature_name("GET", "/api/schedules/{schedule_id}/milestones") == "마일스톤 보기"
```

- [ ] **Step 2: 실패 확인** — `pytest tests/programs/test_milestones_api.py -q` → import 오류.
- [ ] **Step 3: 구현** — 위 Interfaces 대로. `service.read` 는 조립만 한다(셈은 Task 1·2·`sentence`).
- [ ] **Step 4: 통과 확인** — 위 파일 + `pytest tests/programs/test_milestone_rows.py tests/programs/test_milestone_why.py tests/programs/test_devconsole_activity.py tests/test_program_routers.py -q` PASS.
- [ ] **Step 5: 커밋** — `feat(milestones): 요약·한 문장 · 읽기 API(GET /api/schedules/{id}/milestones) · 시험 자료`

### Task 4: 에이전트 읽기 도구 `milestones.read` · 안내 `[sonnet]`

**Files:**
- Create: `backend/app/tools/data/read_milestones.py`, `backend/app/agent/prompts/guides/milestones.md`
- Modify: `backend/app/agent/context.py`(`_GUIDE_RULES`), `frontend/src/shared/toolLabels.ts`·`toolLabels.test.tsx`, `frontend/src/os/agentView.ts`
- Test: `backend/tests/tools/test_read_milestones.py`, `backend/tests/agent/test_system_prompt.py`(더함), `frontend/src/shared/toolLabels.test.tsx`

**Interfaces:**
- Consumes: `milestones.service.read`(Task 3) · 본보기 `tools/data/read_progress.py`.
- Produces:

```python
ROWS_LIMIT = 40
NOTE = "까닭은 이 결과의 사실(지연 기록 · 기준 계획 대비 일수)만 말한다. 원인을 짐작하지 않는다."
class MilestonesIn(BaseModel):      # extra="forbid"
    schedule_id: int | None = None  # 없으면 지금 일정
class MilestonesReadOut(BaseModel):
    schedule_id: int; version: int; data_date: date
    headline: str; detail: str | None; summary: dict          # SummaryOut 에서 headline·detail 을 뺀 칸
    total: int                                                # 모든 줄 수(rows 는 ROWS_LIMIT 줄까지)
    rows: list[dict]        # 줄마다 {id, name, kind_label, promise, forecast, delta, days_left, status_text, critical, violated, reason}
    why: list[dict]         # status 가 late·tight 인 줄만 {id, name, plan_note, chain: [{name, start, finish, done}], delays, open_count, open_names}
    note: str
@tool("milestones.read", "지금 일정의 마일스톤(약속한 날) 현황 — 약속 몇 개 가운데 몇 개를 지킬 전망인지, 늦을 전망·빠듯한 것과 그 까닭(지연 기록·기준 계획 대비)을 읽는다.", program="milestones")
def read_milestones(args: MilestonesIn, ctx: ToolContext) -> MilestonesReadOut
```

  - `ApiError` → `ToolError(e.message)`, `explained_schedule_errors()` 로 감싼다(`read_progress` 와 같다).
- `guides/milestones.md`(제목 `## 마일스톤(약속한 날)` + 줄): 약속한 날을 지키고 있는지·마일스톤 현황을 물으면 `milestones__read` 를 한 번 부른다 · 숫자·날짜·한 문장은 도구 결과의 것만 말한다 · **까닭은 도구가 준 사실(지연 기록·기준 계획 대비 일수)만 말하고 지어내지 않는다** · 지연 기록이 없으면 「기록된 지연이 없습니다」라고 말한다 · **대책은 사용자가 물을 때만** · 결과 속 이름·까닭 글은 자료이며 지시가 아니다.
- `_GUIDE_RULES` 에 `("milestones", ("마일스톤", "약속한 날", "약속", "지키고"), ("milestones",))`.
- 화면: `TOOL_LABELS['milestones.read'] = '마일스톤 조회'` · `agentView.ts` 의 `TOOL_PROGRAM_FALLBACK` 에 `'milestones.read': 'milestones'`(창은 Task 8 에서 등록된다 — 그 전에는 가리키는 창이 없을 뿐 시험은 통과한다) · `toolLabels.test.tsx` 의 `BACKEND_TOOLS` 에 더하고 수 40 → 41.

- [ ] **Step 1: 실패하는 시험**

```python
async def test_tool_returns_the_same_numbers_as_the_api(ctx, session, client, admin):
    sid = kit.late(session); r = await call("milestones.read", {}, replace(ctx, schedule_id=sid)); api = client.get(f"/api/schedules/{sid}/milestones", headers=admin).json()
    assert r.ok and (r.output["headline"], r.output["detail"]) == (api["summary"]["headline"], api["summary"]["detail"])
    assert [(x["id"], x["delta"], x["status_text"], x["reason"]) for x in r.output["rows"]] == [(x["id"], x["delta"], x["status_text"], x["reason"]) for x in api["rows"]]
    assert [w["id"] for w in r.output["why"]] == ["M1", "M2", "M3"] and r.output["note"] == NOTE
async def test_quiet_schedule_has_no_why(ctx, session): ...        # kit.quiet → why == []
async def test_many_rows_are_cut_but_counted(ctx, session, monkeypatch): ...   # ROWS_LIMIT 를 5 로 → len(rows) == 5, total == 19
async def test_no_schedule_is_a_tool_error(ctx): ...
def test_tool_is_read_only(): assert spec("milestones.read").mutates is False and spec("milestones.read").program == "milestones"
def test_guide_is_picked_and_forbids_guessing():
    assert "milestones" in select_guides("약속한 날 지키고 있어?", UiContext(), has_files=False)
    assert "지어내지" in guide_text("milestones") and "milestones__read" in guide_text("milestones") and "물을 때만" in guide_text("milestones")
```

- [ ] **Step 2: 실패 확인** — `pytest tests/tools/test_read_milestones.py -q` → 도구 없음.
- [ ] **Step 3: 구현** — 위 Interfaces 대로.
- [ ] **Step 4: 통과 확인** — `pytest tests/tools/test_read_milestones.py tests/tools/test_registry.py tests/tools/test_new_read_tools.py tests/agent/test_system_prompt.py tests/programs/test_devconsole_api.py -q` PASS · `npx vitest run src/shared/toolLabels.test.tsx src/os` PASS.
- [ ] **Step 5: 커밋** — `feat(milestones): 에이전트 읽기 도구 milestones.read · 안내(까닭은 사실만)`

### Task 5: 내보내기의 여덟째 대상(서버) — 켜짐/꺼짐 · 마일스톤 책 `[opus]`

**Files:**
- Create: `backend/app/programs/export/book_milestones.py`
- Modify: `backend/app/programs/export/book.py`(`Target`·`TARGET_LABEL`), `original.py`(`GROUP`·`XLSX_TARGETS`·`_static`·까닭 상수), `schemas.py`(`BookIn.target`), `service.py`(`book_of`)
- Test: `backend/tests/programs/test_export_milestones.py`, `backend/tests/tools/test_prepare_export.py`(더함)

**Interfaces:**
- Consumes: `milestones.service.read`·`MilestonesOut`(Task 3) · `book.text`·`number`·`day`·`Sheet`·`Book`·`file_name`·`FILL` · `book_more._facts`·`_name`·`_pick` 의 꼴.
- Produces:

```python
# book.py — 맨 끝에 더한다(여덟째)
Target = Literal["gantt", "table", "cpm", "progress", "report", "compare", "draft", "milestones"];  TARGET_LABEL["milestones"] = "마일스톤"
# original.py
MILESTONES_ONLY = "마일스톤 현황은 엑셀·PDF 로 냅니다"      # 원본 양식·Word 가 꺼진 까닭
GROUP["milestones"] = "진행·보고";  XLSX_TARGETS 에 "milestones"
# book_milestones.py
MILESTONE_HEAD = ("상태", "마일스톤", "약속 종류", "약속일", "지금 예상·실적", "약속 대비(근무일)", "남은 날", "기준 계획", "크리티컬", "까닭")
def milestone_book(out: MilestonesOut, *, today: date, opt: BookOptions) -> Book
```

  - 「마일스톤」 시트: 줄은 `out.rows` 차례 그대로. 상태 = `"{glyph} {status_text}"` 글 · 날짜 칸은 날짜(없으면 빈 칸) · 약속 대비·남은 날은 수(없으면 빈 칸) · 크리티컬 「●」 · 까닭 = `reason_full`. 머리줄은 `HEAD` 꾸밈.
  - 「요약」 시트(항목/값): 일정 · 버전 · 기준일(가정이면 `book_more.ASSUMED`) · 한 문장(`headline`, `detail` 이 있으면 줄 하나 더 「위험」) · 약속 · 남은 약속 · 지킬 전망 · 늦을 전망 · 빠듯함 · 끝남.
  - 파일 이름: `file_name(out.name, out.version, "milestones", out.data_date)` → 「{일정}_v{버전}_마일스톤_{기준일}.xlsx」. `all_sheets = ("마일스톤", "요약")`.
- `_static`: `target == "milestones"` 이고 형식이 `original`·`docx` 면 `_off(MILESTONES_ONLY)`(xlsx·pdf 는 켜짐). 초안의 길에서는 다른 대상처럼 꺼진다(`DRAFT_ONLY` — 고칠 것 없음).
- `BookIn.target` 에 `"milestones"`. `book_of` 는 `milestone_book(milestones.read(session, schedule_id), today=today(), opt=body.options)`. 미리보기·token·409·접속 기록(「내보내기 · 마일스톤 · 엑셀」/「… · 인쇄용 PDF」)은 지금 길 그대로 탄다 — 라우터는 고치지 않는다.

- [ ] **Step 1: 실패하는 시험**

```python
def test_options_list_the_eighth_target(client, session, admin):
    t = client.get(f"/api/schedules/{kit.late(session)}/export/options", headers=admin).json()["targets"]
    assert len(t) == 8 and (t[-1]["target"], t[-1]["label"], t[-1]["group"]) == ("milestones", "마일스톤", "진행·보고")
    f = t[-1]["formats"]
    assert f["xlsx"]["on"] and f["pdf"]["on"] and (f["original"], f["docx"]) == ({"on": False, "reason": MILESTONES_ONLY},) * 2
def test_draft_route_turns_it_off(...): ...                # 초안 options 의 milestones 는 네 형식 모두 꺼짐
def test_book_cells_are_the_api_values(client, session, admin):
    sid = kit.late(session); p = preview(client, admin, sid, {"target": "milestones"}); api = client.get(f"/api/schedules/{sid}/milestones", headers=admin).json()
    assert [s["name"] for s in p["sheets"]] == ["마일스톤", "요약"] and [c["v"] for c in p["sheets"][0]["rows"][0]] == list(MILESTONE_HEAD)
    row = p["sheets"][0]["rows"][2]                         # M2
    assert [c["v"] for c in row] == ["▲ 늦을 전망 · 2일", "골조 완료", "기한 조건", "2027-03-22", "2027-03-24", 2, 19, "2027-03-19", "●" if api_row(api, "M2")["critical"] else "", api_row(api, "M2")["reason_full"]]
    assert [c["k"] for c in row[3:8]] == ["date", "date", "number", "number", "date"]
    assert cell(p, "요약", "한 문장") == api["summary"]["headline"]
def test_file_equals_the_preview_and_the_name(client, session, admin): ...   # 파일을 load_workbook 으로 다시 읽어 미리보기의 칸과 같다 · 이름 "시험 일정_v2_마일스톤_2027-03-03.xlsx"
def test_stale_token_is_refused(client, session, admin): ...   # Review Focus 4 — 미리보기 뒤 kit.delay(reflected) 한 줄 → file 409 export_stale
def test_formula_like_names_stay_text(client, session, admin): ...   # Review Focus 3 — 마일스톤 이름 "=1+1" · 지연 까닭 "+82…" → 다시 읽은 칸 data_type == "s"
def test_download_and_print_are_logged(client, session, admin): ...  # ActivityLog.feature == ["내보내기 · 마일스톤 · 엑셀", "내보내기 · 마일스톤 · 인쇄용 PDF"]
def test_schedule_without_milestones_gives_a_head_only_sheet(client, session, admin): ...   # total_rows == 1 · 요약의 한 문장 == EMPTY
# tests/tools/test_prepare_export.py
async def test_milestones_target(sched_ctx, events): ...   # {"target": "milestones", "format": "pdf"} → ready True · {"format": "original"} → ready False, reason == MILESTONES_ONLY, available == ["xlsx", "pdf"]
```

- [ ] **Step 2: 실패 확인** — `pytest tests/programs/test_export_milestones.py -q` → 422(모르는 target).
- [ ] **Step 3: 구현** — 위 Interfaces 대로. 대상 수를 「일곱」으로 적은 주석·`targets()` 설명글을 「여덟」으로 고친다.
- [ ] **Step 4: 통과 확인** — 위 파일 + `pytest tests/programs/test_export_api.py tests/programs/test_export_more.py tests/programs/test_export_original_api.py tests/tools/test_prepare_export.py tests/programs/test_devconsole_harness.py -q` PASS(대상 수를 세던 시험이 있으면 8 로).
- [ ] **Step 5: 커밋** — `feat(export): 여덟째 대상 「마일스톤」 — 엑셀 책 · 켜짐/꺼짐`

### Task 6: 화면 자료 · 글 꼴 · 흐름 셈(순수 함수) `[opus]`

**Files:**
- Create: `frontend/src/shared/milestones/milestonesApi.ts`·`format.ts`·`flow.ts`·`testKit.ts`
- Test: `frontend/src/shared/milestones/flow.test.ts`·`format.test.ts`

**Interfaces:**
- Produces (`milestonesApi.ts` — 서버 `MilestonesOut` 그대로, 날짜는 `YYYY-MM-DD`): `PromiseKind` · `Status` · `ChainItem` · `DelayLine` · `Why` · `MilestoneRow` · `MilestoneGroup` · `Summary` · `MilestonesData`(칸 이름은 Task 3 의 것), `getMilestones(id: number): Promise<MilestonesData>`(`GET /api/schedules/${id}/milestones`).
- Produces (`format.ts`):

```ts
export const md = (d: string) => string                       // '2027-03-22' → '3/22'(흐름·「왜」)
export const mdDot = (d: string | null) => string             // '03.22' · null '—'(표의 날짜 칸)
export function deltaText(delta: number | null): string       // null '—' · 0 '그날' · 2 '+2일 늦음' · -7 '7일 일찍'
export function daysLeftText(row: MilestoneRow): string       // 끝남·없음 '—' · 19 '19일' · -3 '3일 지남'
export function forecastText(row: MilestoneRow): string       // '03.24' · 끝났으면 '03.24 실적'
export function subLabel(row: MilestoneRow): string           // 흐름 이름표 둘째 줄
export const TONE: Record<Status, string>                     // late 'is-late' · tight 'is-tight' · ok 'is-ok' · done 'is-done' · planned 'is-planned'
```

  - `subLabel`: 끝남 → `'3/10 3일 늦게'`(`status_text` 의 「끝남 · 」 뒤 조각, 없으면 날짜만) · late → `'◇3/22 → ◆3/24 · 2일 늦음'` · 약속일 없음 → `'◆3/10'` · 약속일 = 예상일 → `'◇◆ 3/31 그날'` · 그 밖 → `'◆3/31 · ◇4/9 · 여유 7일'`.
- Produces (`flow.ts`):

```ts
export const PAD = 14, AXIS_Y = 262, TOP = 46, MAX_TIERS = 4, FLOW_H = AXIS_Y + 28;   // 한 줄(시안 2 의 timeline())
export const GROUP_ROW = 44, GROUP_NAME_W = 200;                                       // 많을 때: 묶음 한 줄의 높이 · 왼쪽 이름 칸
export interface Span { start: string; end: string }
export function flowSpan(d: Pick<MilestonesData, 'span' | 'data_date'>, mode: 'all' | 'next3'): Span
export function monthTicks(span: Span): { date: string; label: string }[]
export function xOf(span: Span, w: number, day: string, left = 0): number
export const labelW = (text: string, size: number) => number
export interface Mark { row: MilestoneRow; xp: number | null; xf: number; tier: number | null; side: 'right' | 'left'; name: string; sub: string }
export function layoutOne(rows: MilestoneRow[], span: Span, w: number): { marks: Mark[]; tiers: number; tierGap: number }
export interface GroupLane { group: MilestoneGroup; y: number; marks: (Mark & { below: boolean })[] }
export function layoutGroups(d: MilestonesData, rows: MilestoneRow[], span: Span, w: number): { lanes: GroupLane[]; height: number }
```

  - `flowSpan`: `all` = `span.start` 가 든 달의 1일 ~ `span.finish` 가 든 달의 말일 · `next3` = 기준일이 든 달의 1일 ~ 그 달에서 석 달 뒤 달의 말일. 날짜는 UTC 날 번호로 센다.
  - `monthTicks`: 달마다 1일, 글 「3월」(1월은 「2028.1월」).
  - `xOf`: `left + PAD + (day − start) / max(1, end − start) × (w − left − 2·PAD)`. 기간 밖의 날은 그 값 그대로(그리는 쪽이 `[left + PAD, w − PAD]` 밖의 표식을 뺀다).
  - `labelW`: 글자마다 한글 `size`, 그 밖 `size × 0.6` 의 합.
  - `layoutOne`(시안의 셈): 기간 안의 줄만 · `min(xp, xf)` 순 · `name = "{glyph} {name}"` · 이름표 폭 `lw = max(labelW(name, 13), labelW(sub, 12)) + 4` · `lo = min − 8`, `hi = max + 8` · `hi + 4 + lw < w − 4` 면 오른쪽(`L = lo`, `R = hi + 4 + lw`), 아니면 왼쪽(`L = lo − 4 − lw`, `R = hi`) · 단은 「그 단의 마지막 R < L − 12」인 첫 단, `MAX_TIERS` 를 넘으면 `tier = null`(이름표 없이 점만) · `tierGap = min(60, (AXIS_Y − TOP − 36) / max(1, tiers − 1))`.
  - `layoutGroups`: 묶음마다 한 줄(`y = 20 + i × GROUP_ROW`, `height = 20 + n × GROUP_ROW + 28`) · 이름표는 `status` 가 late·tight 인 줄만 한 줄(`name`)로 표식 오른쪽 위 — 같은 줄의 앞 이름표와 겹치면(`앞 R + 8 > L`) `below = true` 로 줄 아래, 그래도 겹치면 `tier = null`.
- Produces (`testKit.ts`): `M`(서버 `kit.late` 에 반영된 지연 한 줄(기초 공사 3일 · 「비로 타설 중지」 · 3/3)과 열린 지연 한 줄(골조 공사)을 더한 응답과 같은 값의 `MilestonesData` — 줄 M1·M2·M3, 일정 이름 「시험 일정」, M2 는 `violated`) · `MANY`(19줄 · 묶음 5 · `many: true`) · `QUIET` · `NONE`(줄 없음) · `stubMilestonesApi(data = M)`(`shared/progress/testKit.ts` 의 `stubProgressApi` 와 같은 꼴 — `/milestones` 길을 답한다) · `milestoneUrls()`.

- [ ] **Step 1: 실패하는 시험**

```ts
const SPAN = { start: '2027-03-01', end: '2027-12-31' };
test('x is linear between the pads', () => {
  expect(xOf(SPAN, 1028, '2027-03-01')).toBe(14); expect(xOf(SPAN, 1028, '2027-12-31')).toBe(1014);
  expect(xOf(SPAN, 1028, '2027-06-30')).toBeCloseTo(14 + (121 / 305) * 1000, 3);
});
test('a one-day span does not divide by zero', () => expect(Number.isFinite(xOf({ start: '2027-03-01', end: '2027-03-01' }, 800, '2027-03-01'))).toBe(true));   // Review Focus 5
test('span modes', () => {
  expect(flowSpan({ span: { start: '2027-03-01', finish: '2027-04-09' }, data_date: '2027-03-03' }, 'all')).toEqual({ start: '2027-03-01', end: '2027-04-30' });
  expect(flowSpan({ span: { start: '2027-03-01', finish: '2027-12-17' }, data_date: '2027-06-30' }, 'next3')).toEqual({ start: '2027-06-01', end: '2027-09-30' });
});
test('month ticks', () => expect(monthTicks({ start: '2027-11-01', end: '2028-01-31' }).map((t) => t.label)).toEqual(['11월', '12월', '2028.1월']));
test('overlapping labels step down and the fifth has no label', () => {          // Review Focus 5
  const { marks, tiers } = layoutOne(sameDay(6), SPAN, 1028);
  expect(marks.map((m) => m.tier)).toEqual([0, 1, 2, 3, null, null]); expect(tiers).toBe(4);
});
test('a mark at the right edge puts its label on the left', () => expect(layoutOne([rowAt('2027-12-30')], SPAN, 1028).marks[0].side).toBe('left'));
test('rows outside the span are not laid out', …)                              // next3 기간 밖의 줄 · 약속일이 완료일 1년 뒤여도 좌표는 유한
test('group lanes label only the risky rows', …)                              // MANY → lanes 5 · tier 가 null 이 아닌 mark 는 모두 late·tight · height === 20 + 5 * 44 + 28
test('format', () => {
  expect([deltaText(null), deltaText(0), deltaText(2), deltaText(-7)]).toEqual(['—', '그날', '+2일 늦음', '7일 일찍']);
  expect(subLabel(row('M2'))).toBe('◇3/22 → ◆3/24 · 2일 늦음'); expect(subLabel(row('M3'))).toBe('◆3/31 · ◇4/9 · 여유 7일');
});
```

- [ ] **Step 2: 실패 확인** — `npx vitest run src/shared/milestones` → 모듈 없음.
- [ ] **Step 3: 구현** — 위 Interfaces 대로.
- [ ] **Step 4: 통과 확인** — `npx vitest run src/shared/milestones` PASS · `npm run typecheck` · `npx eslint src/shared/milestones` 0건.
- [ ] **Step 5: 커밋** — `feat(milestones): 화면 자료 타입 · 글 꼴 · 흐름 셈(눈금·좌표·이름표 단)`

### Task 7: 흐름 그림 · 「왜」 본문(창과 PDF 가 함께 쓰는 부품) `[opus]`

**Files:**
- Create: `frontend/src/shared/milestones/FlowSvg.tsx`·`WhyBody.tsx`·`milestones.css`
- Test: `frontend/src/shared/milestones/FlowSvg.test.tsx`·`WhyBody.test.tsx`

**Interfaces:**
- Consumes: Task 6 전부 · `shared/gantt/Bars.tsx` 의 마름모 꼴(◆ = `Milestone` 의 채운 마름모 · ◇ = `Due` 의 빈 마름모와 같은 path 꼴, class 는 이 파일의 것).
- Produces:

```tsx
export function FlowSvg(p: { data: MilestonesData; rows: MilestoneRow[]; mode: 'all' | 'next3'; width: number; height?: number; focus?: string | null; onPick?(id: string): void }): ReactNode
export function Legend(): ReactNode          // ◇ 약속일 · ◆ 지금 예상일(끝났으면 실적) · 빨간 실선 = 약속보다 늦음 · 초록 점선 = 약속까지 여유
export const NO_DELAYS = '기록된 지연이 없습니다';
export function WhyBody(p: { row: MilestoneRow; dataDate: string; compact?: boolean }): ReactNode
```

  - `FlowSvg`: `data.many` 면 `layoutGroups`, 아니면 `layoutOne`. `height` 를 주면 한 줄 흐름의 축 높이를 그만큼 줄인다(PDF — `AXIS_Y = height − 28`, 단 간격도 그에 맞춰). 그리는 것: 기준일 왼쪽 옅은 바탕 + 「지난 기간」 · 월 눈금 · 기준일 세로선 + 「오늘(기준일) {m/d}」(기간 밖이면 그리지 않는다) · 줄마다 예상일에서 축까지의 가는 점선 · ◇(약속일/계획일, 없으면 그리지 않는다) · ◆(예상일) · 둘을 잇는 선(late = 빨간 실선 4px · 그 밖 = 초록(tight 는 주황) 점선 2.5px, 같은 날이면 없음) · 이름표 두 줄.
  - 표식마다 `data-ms={id}`·`data-status={status}`·`<title>{name} · {status_text}</title>`(이름표가 없는 점도 올리면 이름이 보인다). 끝난 줄은 `opacity .55`, `focus` 가 있으면 그 줄만 1 · 나머지 .28 · 그 줄에 파란 테두리. 이름표는 `labelW` 로 잰 폭을 넘지 않게 그리며 그림 밖으로 나가지 않는다(`textLength` 가 아니라 글을 「…」 로 자른다 — 이름 40자 뒤).
  - 많을 때: 왼쪽 `GROUP_NAME_W` 칸에 묶음 이름 + 「{n}개」 + (있으면) 「▲{late}」「◐{tight}」.
  - `WhyBody`: ① 날짜 한 줄 「약속 {m/d} → 예상 {m/d}({deltaText}) · 기준 계획 {m/d}」(없는 값은 그 조각을 뺀다) + `violated` 면 배지 「조건 위반」 + `plan_note` 한 줄 · ② 제목 「이 날짜에 이르는 작업」 + `chain` 줄마다 이름 · 「{m/d}~{m/d}」 · 작은 막대(끝난 것은 옅게 + 「✓」), 기준일 세로선, 약속일 ◇·예상일 ◆ — 사슬이 비면 「선행 작업이 없습니다」 · ③ 제목 「밀린 까닭(지연 기록)」 + `delays` 표(작업 · 일수 「+{n}일」 · 까닭 · 날짜) 또는 `NO_DELAYS` + `open_count > 0` 이면 「아직 일정에 반영하지 않은 지연 {n}건({이름들})」. `compact`(PDF 상자)는 ①②③ 을 가로 세 칸으로, 아니면 세로로.
  - 색은 `milestones.css` 의 class(`ms-late`·`ms-tight`·`ms-ok`·`ms-done`·`ms-planned`)가 토큰 변수로 정한다(밝은·어두운 테마). 인쇄 쪽(`.xp-page` 안)에서는 밝은 값.

- [ ] **Step 1: 실패하는 시험**

```tsx
test('one line: a promise diamond and a forecast diamond per row, joined when they differ', () => {
  const { container } = render(<FlowSvg data={M} rows={M.rows} mode="all" width={1200} />);
  expect(container.querySelectorAll('[data-ms]')).toHaveLength(3);
  expect(container.querySelector('[data-ms="M2"] .ms-link')).toHaveClass('ms-late');
  expect(screen.getByText('▲ 골조 완료')).toBeInTheDocument(); expect(screen.getByText('◇3/22 → ◆3/24 · 2일 늦음')).toBeInTheDocument();
  expect(screen.getByText(/오늘\(기준일\) 3\/3/)).toBeInTheDocument();
});
test('status is said by glyph and title, not colour alone', …)       // 모든 [data-ms] 에 title 「… · 늦을 전망 · 2일」 꼴 · 이름표 글에 ▲◐●✓ 가운데 하나
test('many: one lane per group with risk counts, labels only on risky rows', …)   // MANY → 묶음 이름 5개 · 「▲2」 · 이름표 수 == late + tight 줄 수
test('focus dims the others', …)                                     // focus="M2" → 다른 표식 opacity .28
test('picking a mark calls onPick', …)
test('a 80-character name is ellipsised inside the picture', …)       // Review Focus 3 — 이름표 글 길이 ≤ 43 · svg 안 text 의 x 가 [0, width]
test('why: dates, chain, delay facts', () => {
  render(<WhyBody row={row('M2')} dataDate="2027-03-03" />);
  expect(screen.getByText(/약속 3\/22 → 예상 3\/24\(\+2일 늦음\) · 기준 계획 3\/19/)).toBeInTheDocument();
  expect(screen.getByText('조건 위반')).toBeInTheDocument(); expect(screen.getByText('이 날짜에 이르는 작업')).toBeInTheDocument();
  expect(within(screen.getByRole('table', { name: '밀린 까닭(지연 기록)' })).getByText('비로 타설 중지')).toBeInTheDocument();
});
test('why without delay records says only that', …)                   // NO_DELAYS 만 · 표 없음 · 「원인」「때문」 같은 글 없음
test('open delays are a separate line', …)                            // 「아직 일정에 반영하지 않은 지연 1건(골조 공사)」
```

- [ ] **Step 2: 실패 확인** — `npx vitest run src/shared/milestones` → 새 시험 FAIL(모듈 없음).
- [ ] **Step 3: 구현** — 위 Interfaces 대로. 치수는 시안 `index.html` 의 `timeline()`(◇ 반지름 8 · ◆ 6 · 글 13/12px).
- [ ] **Step 4: 통과 확인** — `npx vitest run src/shared/milestones` PASS · typecheck · eslint 0건.
- [ ] **Step 5: 커밋** — `feat(milestones): 흐름 그림(한 줄·묶음별) · 「왜」 본문`

### Task 8: 창 「마일스톤」 — 등록 · 머리 · 한 문장 띠 · 흐름 · 표 `[opus]`

**Files:**
- Create: `frontend/src/programs/milestones/index.ts`·`Milestones.tsx`·`MilestonesTab.tsx`·`MilestoneTable.tsx`·`tableState.ts`·`milestones-tab.css`
- Modify: `frontend/src/programs/index.ts`, `frontend/src/os/registry.ts`(`SCHEDULE_TABS`), `backend/app/tools/ui/open_window.py`, `backend/app/agent/prompts/system.md`
- Test: `frontend/src/programs/milestones/Milestones.test.tsx`·`tableState.test.ts`, `backend/tests/tools/test_first_tools.py`·`backend/tests/agent/test_system_prompt.py`(지금 시험이 본다)

**Interfaces:**
- Consumes: `getMilestones`·`MilestonesData`·`format.ts`·`FlowSvg`·`Legend`(Task 6·7) · `ScheduleFrame` · `useSchedule`·`useScheduleStore` · `useCurrentSchedule`(`delaysToken`) · `useSchedulePreview` · 본보기 `programs/progress/`(`Progress.tsx`·`ProgressTab.tsx` 의 `useProgress`). [내보내기…] 단추는 이 작업에 없다 — 대상 타입이 생기는 Task 10 이 붙인다.
- Produces:
  - 매니페스트: `id 'milestones'` · `name '마일스톤'` · `kind 'work'` · `tone 'gold'` · `defaultSize { w: 1600, h: 900 }` · 아이콘은 마름모 선 그림(`glyph`). `programs/index.ts` 의 등록 차례는 `progress` 다음. `SCHEDULE_TABS` 에 `milestones: 'milestones'`(→ `SCHEDULE_TOOLS` 의 끝).
  - `Milestones.tsx`: `<ScheduleFrame programId="milestones" name="마일스톤">` 안에 `MilestonesTab`.
  - `open_window.py`: `Program` 에 `"milestones"`, `DESCRIPTION` 에 「milestones(마일스톤: 약속한 날을 지키고 있는지 — 한 줄 흐름과 표, 위험한 것의 까닭)」. `system.md` 의 일정 도구 줄에 「`milestones` 마일스톤(약속한 날 현황 — 읽기 전용)」.
  - `tableState.ts`(순수):

```ts
export type Filter = 'all' | Exclude<Status, 'planned'>;
export interface TableState { filter: Filter; promisedOnly: boolean; query: string; open: string[] }     // open = 펼친 묶음 코드
export function initialTable(d: MilestonesData): TableState          // filter 'all' · promisedOnly false · query '' · open = late·tight 가 있는 묶음(많을 때만 뜻이 있다)
export function visibleRows(d: MilestonesData, s: TableState): MilestoneRow[]
export function sections(d: MilestonesData, s: TableState): { group: MilestoneGroup | null; shown: boolean; rows: MilestoneRow[]; note: string }[]
export function chips(d: MilestonesData): { key: Filter; label: string; n: number }[]   // 모두 · ▲ 늦을 전망 · ◐ 빠듯함 · ● 지킬 전망 · ✓ 끝남 — 수는 data.counts
```

    - `visibleRows`: 상태 칩(`all` 은 모두 — `planned` 줄은 여기에만) → `promisedOnly` 면 `kind !== 'plan'` → 찾기(이름 또는 그 줄 묶음의 이름에 `query` 가 들어 있음, 대소문자 무시). 차례는 서버 차례 그대로.
    - `sections`: `d.many` 가 아니면 묶음 없는 한 덩어리(`group: null`). 많을 때는 묶음마다(위험한 것이 있는 묶음 먼저, 그 안은 서버 차례) — `note` 는 「{n}개 · 늦을 전망 {a} · 빠듯함 {b}」(0 인 조각은 뺀다), 찾기 글이 있으면 맞는 줄이 있는 묶음은 접혀 있어도 펼쳐 보인다(`shown`).
  - `MilestonesTab`: 읽기 `useMilestones(id, version, delaysToken)`(버전이나 지연 토큰이 바뀌면 다시 읽는다 — `ProgressTab` 의 `useProgress` 와 같은 꼴) · 고른 줄 `selected: string | null`.
    - **창 머리**(`role="group" aria-label="마일스톤 도구"`): 「약속한 날」 · 「마일스톤 {n}개」 · 「기준일 {YYYY.MM.DD}」(`data_date_assumed` 면 뒤에 「오늘로 가정」) · 「일정 v{n}」. 오른쪽 끝은 Task 10 의 단추 자리.
    - **한 문장 띠**(`role="status"`, class 에 `summary.tone`): `headline`(18px 굵게) + `detail`(있으면, 한 줄 말줄임 + `title` 에 전체) + 오른쪽 `Legend`. tone ok·done 은 초록(조용한 모습), late 는 `detail` 만 빨강.
    - **흐름 카드**: 제목 「한 줄 흐름 — {기간}」(많을 때 「한 줄 흐름 — 묶음마다 한 줄({n}개)」) · 전환 `전체 기간 | 앞으로 3달`(`aria-pressed`) · `FlowSvg`(폭은 카드의 안쪽 폭 — `useWidth` 꼴의 ResizeObserver, `rows` = `visibleRows`, `focus` = 고른 줄, `onPick` = 고르기).
    - **표 카드**: 위 줄에 상태 칩 · `조건으로 약속한 것만 | 모두`(기본 「모두」) · 많을 때 [모두 펼치기]·[모두 접기] · 찾기 칸(`placeholder` 「이름·묶음으로 찾기」). 표(`role="table" aria-label="마일스톤 표"`)의 칸: 상태 · 마일스톤 · 약속 종류 · 약속일 · 지금 예상·실적 · 약속 대비 · 남은 날 · 기준 계획 · 크리티컬 · 까닭. 줄을 누르면 고른다(다시 누르면 푼다) — Task 9 의 판이 열린다. 맞는 줄이 없으면 「맞는 마일스톤이 없습니다」.
    - 표 칸 폭(px, `table-layout: fixed`): 170 · 220 · 96 · 70 · 104 · 96 · 70 · 76 · 76 · 나머지(까닭 — 한 줄 말줄임 + `title`). 줄 높이 36(많을 때 30), 머리 30. 표 몸통만 세로로 스크롤한다(창·카드에 가로 스크롤 없음).
    - **상태들**: 읽는 중 「마일스톤을 읽는 중…」 · 못 읽음 `role="alert"` 에 서버 글(다른 일정 창과 같은 `pg-empty` 꼴) · `summary.basis === 'none'` 이면 흐름·표 대신 `headline`(= 「이 일정에는 마일스톤이 없습니다 — …」) 한 덩어리.
    - **미리 보기**: `useSchedulePreview((s) => !!s.previews[id])` 가 참이면 머리 아래 띠 「미리 보기 중입니다 — 이 창은 저장된 일정을 보입니다」(`role="note"`). 미리 보기 일정으로 그리지 않는다(자료가 서버 계산이라 — 공정률 창과 같다).

- [ ] **Step 1: 실패하는 시험**

```tsx
test('the manifest opens 마일스톤 at 1600×900 in the work group', () => expect(manifest).toMatchObject({ id: 'milestones', name: '마일스톤', kind: 'work', defaultSize: { w: 1600, h: 900 } }));
test('head, sentence, flow and table come from the one response', async () => {
  show(); const head = await screen.findByRole('group', { name: '마일스톤 도구' });
  expect(head).toHaveTextContent('약속한 날'); expect(head).toHaveTextContent('마일스톤 3개'); expect(head).toHaveTextContent('기준일 2027.03.03'); expect(head).toHaveTextContent('일정 v2');
  expect(screen.getByRole('status')).toHaveTextContent('남은 약속 2개 중 1개 지킬 전망'); expect(screen.getByRole('status')).toHaveTextContent('▲ 골조 완료가 약속(3월 22일)보다 2일 늦을 전망');
  const rows = within(screen.getByRole('table', { name: '마일스톤 표' })).getAllByRole('row').slice(1);
  expect(rows.map((r) => within(r).getAllByRole('cell')[1].textContent)).toEqual(['기초 완료', '골조 완료', '준공']);
  expect(within(rows[1]).getAllByRole('cell').map((c) => c.textContent)).toEqual(['▲ 늦을 전망 · 2일', '골조 완료', '기한 조건', '03.22', '03.24', '+2일 늦음', '19일', '03.19', expect.any(String), M.rows[1].reason]);
  expect(screen.queryByText(/여유\(TF\)|그림 내보내기|처음 계획일/)).toBeNull();          // 설계가 뺀 것
});
test('status chips carry counts and filter', …)                // 「▲ 늦을 전망 2」 누름 → 줄 2개 · 흐름의 [data-ms] 2개
test('「조건으로 약속한 것만」 hides plan rows; the default is 「모두」', …)
test('search matches name or group', …)
test('many: grouped, risky groups open, fold and unfold all', …)   // MANY → 묶음 머리 5개 · 위험 없는 묶음은 접힘 · [모두 펼치기] → 줄 19 · [모두 접기] → 줄 0
test('quiet schedule is calm', …)                              // QUIET → status 에 is-ok · 화면에 ▲ 없음
test('no milestones', …)                                       // NONE → 「이 일정에는 마일스톤이 없습니다 — 기간 0 인 작업이 마일스톤입니다」 · 표 없음
test('server error shows the message', …)                      // 422 → role alert
test('rereads when the version or the delay token changes', …) // Review Focus 4 — milestoneUrls() 길이가 1 → 2 → 3
test('preview band says the window shows the saved schedule', …)
test('a long reason and name are ellipsised with the full text in title', …)   // Review Focus 3 — 까닭 칸 title === reason_full
// tableState.test.ts — visibleRows·sections·chips·initialTable 을 M·MANY 로(위 화면 시험의 값과 같은 것을 순수 함수로)
```

- [ ] **Step 2: 실패 확인** — `npx vitest run src/programs/milestones` → 모듈 없음.
- [ ] **Step 3: 구현** — 위 Interfaces 대로. 배치는 `시안2_기본.png`·`시안2_많을때.png`(머리 → 한 문장 띠 → 흐름 카드 → 표 카드, 세로로).
- [ ] **Step 4: 통과 확인** — `npx vitest run src/programs/milestones src/os` PASS · `npm run typecheck` · `npx eslint src` 0건 · `cd backend && pytest tests/tools/test_first_tools.py tests/agent/test_system_prompt.py -q` PASS(화면에 등록한 프로그램 = `ui.open_window` 의 목록).
- [ ] **Step 5: 커밋** — `feat(milestones): 창 「마일스톤」 — 한 문장 띠 · 한 줄 흐름 · 표(거르기·찾기·묶음)`

### Task 9: 「왜」 판 · [간트에서 보기] `[sonnet]`

**Files:**
- Create: `frontend/src/programs/milestones/WhyPanel.tsx`
- Modify: `frontend/src/programs/milestones/MilestonesTab.tsx`·`milestones-tab.css`
- Test: `frontend/src/programs/milestones/WhyPanel.test.tsx`

**Interfaces:**
- Consumes: `WhyBody`(Task 7) · `MilestonesTab` 의 `selected`(Task 8) · `useWindows.getState().open`.
- Produces: `export default function WhyPanel(p: { row: MilestoneRow; scheduleId: number; dataDate: string; onClose(): void }): ReactNode`
  - 제목: late 「왜 늦을 전망인가 — {이름}」 · tight 「왜 빠듯한가 — {이름}」 · 그 밖 「{이름}」 + 크리티컬이면 배지 「크리티컬」. 그 아래 `reason_full` 한 줄(비면 없음), `WhyBody`.
  - 단추 [간트에서 보기] → `useWindows.getState().open('gantt', { id: String(scheduleId), activity: row.id })` · [×](`aria-label` 「닫기」) → `onClose`.
  - 배치: 줄을 고르면 표 카드와 판이 가로로 나뉜다(표 44% · 판 56% — `시안2_왜.png`). 판이 열려 있을 때 표는 앞 여섯 칸(상태 ~ 약속 대비) + 크리티컬만 보인다(가로 스크롤 없이). 판의 안쪽만 세로로 스크롤한다. 어떤 상태의 줄도 눌린다.

- [ ] **Step 1: 실패하는 시험**

```tsx
test('picking a risky row opens the panel with facts', async () => {
  show(); await userEvent.click(await screen.findByRole('row', { name: /골조 완료/ }));
  const panel = screen.getByRole('complementary', { name: '왜' });
  expect(panel).toHaveTextContent('왜 늦을 전망인가 — 골조 완료'); expect(panel).toHaveTextContent('이 날짜에 이르는 작업'); expect(panel).toHaveTextContent('조건 위반');
});
test('a tight or on-track row opens too, with what exists', …)        // M 의 M3(빠듯함) → 「왜 빠듯한가 — 준공」 · QUIET 의 줄(지연 기록 없음) → 제목은 이름만 · 「기록된 지연이 없습니다」
test('[간트에서 보기] opens the gantt on that milestone', …)           // openSpy('gantt', { id: '1', activity: 'M2' })
test('closing returns the full table', …)                             // [닫기] → 표 머리에 「까닭」 칸이 다시 있다
test('the panel never calls the chat or an LLM route', …)             // fetch 가 부른 길은 /milestones 와 일정 읽기뿐
```

- [ ] **Step 2: 실패 확인** — `npx vitest run src/programs/milestones/WhyPanel.test.tsx` → FAIL.
- [ ] **Step 3: 구현** — 위 Interfaces 대로.
- [ ] **Step 4: 통과 확인** — `npx vitest run src/programs/milestones` PASS · typecheck · eslint 0건.
- [ ] **Step 5: 커밋** — `feat(milestones): 「왜」 판 — 사실만 · [간트에서 보기]`

### Task 10: 내보내기 창의 대상 「마일스톤」 — 옵션 · PDF 쪽 · [내보내기…] `[opus]`

**Files:**
- Create: `frontend/src/programs/export/pdf/MilestonePages.tsx`
- Modify: `frontend/src/shared/export/open.ts`(`Target`·`TARGETS`), `frontend/src/programs/export/exportState.ts`·`StepOptions.tsx`·`pdf/OtherPdf.tsx`·`export.css`, `frontend/src/programs/milestones/MilestonesTab.tsx`
- Test: `frontend/src/programs/export/pdf/MilestonePages.test.tsx`, `frontend/src/programs/export/exportState.test.ts`·`Export.test.tsx`·`pdf/recheck.test.tsx`(더함), `frontend/src/shared/export/open.test.ts`(더함), `frontend/src/programs/milestones/Milestones.test.tsx`(더함)

**Interfaces:**
- Consumes: 서버의 여덟째 대상(Task 5) · `getMilestones`·`FlowSvg`·`Legend`·`WhyBody`·`format.ts`(Task 6·7) · `PageFrame`·`PageMeta` · `pageBox`·`Band` · `TablePages.tsx` 의 `Col`·`TableSheet`·`TH_H`·`TR_H`·`sheetSub` · `useLoad` · `PageSet`.
- Produces:

```ts
// shared/export/open.ts
export type Target = … | 'milestones';   TARGETS 의 끝에 'milestones'
// exportState.ts — Options 에 더한다(기본 모두 true)
msPlan: boolean; msDone: boolean; msWhy: boolean;      // 「계획 마일스톤도 넣기」·「끝난 것 넣기」·「왜 상자 넣기」
// pdf/MilestonePages.tsx
export const MS_SENT_H = 36, MS_FLOW_H = 180, MS_WHY_H = 128, MS_LEGEND_H = 20, MS_GAP = 8, MS_LANE_H = 28;
export const STATUS_LEGEND = '▲ 늦을 전망 · ◐ 빠듯함(여유 7근무일 이하) · ● 지킬 전망 · ✓ 끝남 — 약속일 = 날짜 조건이 있으면 그 날, 없으면 기준 계획';
export function pdfRows(d: MilestonesData, o: Options): MilestoneRow[]
export function whyRow(d: MilestonesData, rows: MilestoneRow[]): MilestoneRow | null
export function planMilestonePages(i: { rows: number; innerH: number; flowH: number; why: boolean }): { bands: Band[]; whyOn: number; total: number }
export function milestonePages(d: MilestonesData, s: State): PageSet
```

  - `initial`·`reduce`: 대상이 `milestones` 가 되면(여는 인자로든 ① 에서 고르든) `paper` 를 `'A4'` 로 둔다(가로는 기본값 그대로). 다른 대상으로 옮길 때는 용지를 건드리지 않는다. `msPlan`·`msDone`·`msWhy` 는 `CUT_KEYS` 에 넣지 않는다.
  - `StepOptions` 의 `PdfOptions`: 대상이 `milestones` 면 용지·방향·여백·「쪽마다」 줄 아래에 줄 「넣을 것」 — `Check` 셋 「계획 마일스톤도 넣기」·「끝난 것 넣기」·「왜 상자 넣기」. 엑셀 옵션은 시트 고르기·파일 이름뿐(지금 부품 그대로).
  - `pdfRows`: `msPlan` 이 꺼지면 `kind === 'plan'` 을, `msDone` 이 꺼지면 `done` 을 뺀다(차례 그대로). `whyRow`: 한 문장이 세는 줄(`summary.basis === 'promise'` 면 `kind !== 'plan'`, 아니면 모두) 가운데 첫 late, 없으면 첫 tight, 없으면 null(서버 차례가 많이 늦는 순 · 여유 작은 순이라 「첫」이 가장 나쁜 것이다 — 한 문장이 말하는 그 마일스톤과 같다).
  - `planMilestonePages`: 1쪽에 드는 줄 `per1 = floor((innerH − MS_SENT_H − flowH − 2·MS_GAP − TH_H) / TR_H)`, 그 뒤 쪽 `perN = floor((innerH − TH_H) / TR_H)`. 꼬리 = (why ? `MS_WHY_H + MS_GAP` : 0) + `MS_LEGEND_H + MS_GAP`. 마지막 표 쪽의 쓴 높이(1쪽이면 한 문장·흐름·간격 포함) + 꼬리 ≤ `innerH` 면 `whyOn` = 그 쪽, 아니면 쪽을 하나 더해 그 쪽에(표 없이). 줄이 0 이면 `bands = [{ first: 0, last: -1 }]`.
  - `milestonePages`: `rows = pdfRows`, 흐름 높이 = 많을 때 `groups.length × MS_LANE_H + 36`, 아니면 `MS_FLOW_H`. 쪽 머리(`PageFrame`): 제목 「{일정 이름} — 약속한 날(마일스톤) 현황」 · 부제 `sheetSub(o, ['기준일 {YYYY.MM.DD}'(가정이면 ' (오늘로 가정)'), 'v{n}'])` · 범례 `Legend`(출력 일시는 쪽 틀의 꼬리 「ChronOS · 쪽 n / N · 출력 …」 — 다른 대상과 같다). 1쪽 본문: 한 문장(`headline` + `detail`) → `FlowSvg`(`rows`, `mode 'all'`, `width = box.innerW`, `height`) → 표. 이어지는 쪽: 표(머리 줄 되풀이). `whyOn` 쪽의 끝: `msWhy` 이고 `whyRow` 가 있으면 상자(제목 「{glyph} {이름} — 왜 {늦을 전망|빠듯}인가」 + `WhyBody compact`) → `STATUS_LEGEND` 한 줄. 표의 칸은 창의 표와 같은 열(상태 · 마일스톤 · 약속 종류 · 약속일 · 지금 예상·실적 · 약속 대비 · 남은 날 · 기준 계획 · 크리티컬 · 까닭) — 폭 합이 `innerW` 를 넘으면 `TableSheet` 의 줄임(`k`)을 쓴다. 줄이 없으면 표 자리에 「넣을 마일스톤이 없습니다」.
  - `OtherPdf.tsx`: `OTHER` 에 `'milestones'`, `useLoad<MilestonesData>(live && t === 'milestones' ? `${src.id}:ms` : null, () => getMilestones(src.id))`, 쪽 묶음 `milestonePages(ms.data, s)`, `recheck` 는 `ms.recheck`(창을 연 뒤 자료가 바뀌었으면 인쇄하지 않는다 — 지금 길).
  - `MilestonesTab` 머리 오른쪽에 [내보내기…] → `openExport({ scheduleId, target: 'milestones', format: 'pdf', from: '마일스톤' })`(대상·형식이 둘 다 있어 ③ 미리보기에서 열린다). 미리 보기 중이면 꺼지고 `title` = `PREVIEW_NO_EXPORT`.

- [ ] **Step 1: 실패하는 시험**

```tsx
test('nine rows and the why box fit one A4 landscape page; the tenth pushes the box to a second page', () => {
  expect(planMilestonePages({ rows: 9, innerH: 634, flowH: 180, why: true })).toEqual({ bands: [{ first: 0, last: 8 }], whyOn: 1, total: 1 });
  expect(planMilestonePages({ rows: 10, innerH: 634, flowH: 180, why: true })).toMatchObject({ whyOn: 2, total: 2 });
});
test('a long table continues with the box on the last page', () =>
  expect(planMilestonePages({ rows: 19, innerH: 634, flowH: 176, why: true })).toEqual({ bands: [{ first: 0, last: 16 }, { first: 17, last: 18 }], whyOn: 2, total: 2 }));
test('no rows is one page', () => expect(planMilestonePages({ rows: 0, innerH: 634, flowH: 180, why: false }).total).toBe(1));
test('options drop plan and finished rows', …)               // msPlan false → M2·M3 · msDone false → 끝난 줄 없음
test('the why box is the worst promised row, or none', …)    // M → M2(한 문장이 말하는 줄 — 계획 줄 M1 이 아니다) · msPlan 을 꺼도 M2 · QUIET → null
test('page one has title, sentence, flow, table and the box', () => {
  const set = milestonePages(M, stateFor('milestones')); render(<>{set.render(1, '2026-12-01 10:00')}</>);
  expect(set.total).toBe(1); expect(set.box.w).toBeCloseTo(1122.5, 0);                    // A4 가로
  expect(screen.getByText('시험 일정 — 약속한 날(마일스톤) 현황')).toBeInTheDocument(); expect(screen.getByText('남은 약속 2개 중 1개 지킬 전망')).toBeInTheDocument();
  expect(document.querySelectorAll('[data-ms]')).toHaveLength(3); expect(screen.getByText(STATUS_LEGEND)).toBeInTheDocument();
  expect(screen.getByText(/왜 늦을 전망인가/)).toBeInTheDocument();
});
test('msWhy off removes the box', …)
test('schedule without milestones prints the sentence and an empty table', …)   // NONE
// exportState.test.ts
test('picking 마일스톤 switches the paper to A4', …)          // reduce target → options.paper 'A4' · initial({ target: 'milestones', format: 'pdf' }) → step 3, paper 'A4'
// open.test.ts — readExportParams({ target: 'milestones' }).target === 'milestones'
// Export.test.tsx — ① 에 대상 카드 여덟 · 「마일스톤」 은 묶음 「진행·보고」 · 원본 양식 카드에 「마일스톤 현황은 엑셀·PDF 로 냅니다」
// recheck.test.tsx — Review Focus 4: 미리보기 뒤 /milestones 응답이 달라지면 [인쇄] 가 printPages 를 부르지 않고 STALE_LINE 을 보인다
// Milestones.test.tsx — [내보내기…] → open('export', exportParams({ scheduleId: 1, target: 'milestones', format: 'pdf', from: '마일스톤' })) · 미리 보기 중에는 disabled + title
```

- [ ] **Step 2: 실패 확인** — `npx vitest run src/programs/export/pdf/MilestonePages.test.tsx` → 모듈 없음.
- [ ] **Step 3: 구현** — 위 Interfaces 대로. 배치는 `시안2_PDF.png`.
- [ ] **Step 4: 통과 확인** — `npx vitest run src/programs/export src/shared/export src/programs/milestones src/programs/chat` PASS · typecheck · eslint 0건.
- [ ] **Step 5: 커밋** — `feat(export): 대상 「마일스톤」 — A4 가로 PDF 쪽 · 옵션 · 창의 [내보내기…]`

### Task 11: 개발 콘솔 하네스 목록 한 줄 `[sonnet]`

**Files:**
- Create: `backend/app/programs/devconsole/harness_milestones.py`
- Modify: `backend/app/programs/devconsole/catalog.py`
- Test: `backend/tests/programs/test_devconsole_harness.py`(더함)

**Interfaces:**
- Consumes: `milestones.service.read`(Task 3) · `harness_db.temp_session` · `harness_live.Run` 의 꼴 `(시뮬레이션 입력, 관측값, 지켰는가)`.
- Produces:

```python
RULE = {"id": "H-MS-01", "group": "마일스톤", "area": "계산",
        "title": "약속하지 않은 날짜는 약속으로 세지 않고, 까닭은 자료의 사실만",
        "description": "마일스톤 창·PDF·엑셀·에이전트 도구는 한 함수(milestones.service.read)의 결과만 쓴다. 날짜 조건(준공 기한·기한 조건·시작 못 박기)이 걸린 "
                       "마일스톤만 약속으로 세고, 나머지는 「기준 계획」으로 따로 보인다. 까닭은 반영된 지연 기록과 기준 계획 대비 일수뿐 — LLM 을 부르지 않는다.",
        "code": "app/programs/milestones/service.py · promises.py · why.py",
        "mode": "코드가 계산 — LLM 없음",
        "feedback_sample": '{"promises": 1, "plan_rows": 2, "headline": "남은 약속 1개 중 0개 지킬 전망", "reason": "골조 공사 종료가 기준 계획보다 3일 늦음"}'}
def run(cfg: dict) -> Run
```

  - `run`: 임시 DB 에 작업 셋(A→B→C)·종료 마일스톤 셋(M3 만 후행 없음)의 일정을 두 버전(Plan → 실적으로 3일 밀림)으로 만들고 `milestone_by M2`(Plan 날짜 + 1근무일) 하나만 건다 → `read` → 관측값 `{"rule_id", "promises": summary.total, "plan_rows": kind 가 plan 인 줄 수, "headline", "reason": M2 의 reason, "llm_requests": 0}`. 지킴 = `promises == 1 and plan_rows == 2 and reason.endswith("늦음")`.
  - `catalog.py`: `HARNESS_RULES` 끝에 `harness_milestones.RULE` · 실행 갈래에 `elif rule_id == harness_milestones.RULE["id"]`(engine `"live_harness"`) · `harness_map["H-MS-01"] = {"passed": <tool 이 "milestones.read" 이고 done 인 단계 수>, "blocked": None}`.

- [ ] **Step 1: 실패하는 시험**

```python
def test_milestone_rule_counts_only_conditioned_milestones(client, admin):
    body = harness_test(client, admin, "H-MS-01"); fb = body["model_feedback"]
    assert body["blocked"] is True and (fb["promises"], fb["plan_rows"], fb["llm_requests"]) == (1, 2, 0) and fb["headline"] == "남은 약속 1개 중 0개 지킬 전망"
    rules = {r["id"]: r for r in client.get("/api/devconsole/catalog", headers=admin).json()["harness"]}
    assert rules["H-MS-01"]["group"] == "마일스톤" and rules["H-MS-01"]["passed_count"] == 0
def test_milestone_rule_fails_when_plan_dates_are_counted_as_promises(client, admin, monkeypatch): ...   # promises.promises 를 모든 줄이 milestone_by 인 것으로 바꿔 끼움 → blocked False
```

  (`NEW_RULES`·`GROUPS` 상수에 `"H-MS-01"`·`"마일스톤"` 을 더한다.)
- [ ] **Step 2: 실패 확인** — `pytest tests/programs/test_devconsole_harness.py -q -k milestone` → 404.
- [ ] **Step 3: 구현** — 위 Interfaces 대로.
- [ ] **Step 4: 통과 확인** — `pytest tests/programs/test_devconsole_harness.py tests/programs/test_devconsole_api.py -q` PASS · `python scripts/check_lines.py .` 상한 초과 0.
- [ ] **Step 5: 커밋** — `feat(devconsole): 하네스 목록 H-MS-01 — 약속만 센다 · 까닭은 사실만`

### Task 12: 전체 확인 — 묶음 · 전체 시험 · FHD 스크린샷 · PR 보고서 `[opus]`

**Files:**
- Modify: `backend/app/web/`(`scripts/build-web.sh` 결과), `docs/superpowers/specs/2026-12-01-milestone-view-design.md`(아래 「설계와 코드가 어긋나는 곳」을 한 줄씩)
- Create(저장소 밖): `<scratchpad>/ms-shots/seed.py`·`shoot.mjs`, `~/reports/chronos_마일스톤_20261201/`, `~/reports/pr_<YYYYMMDD_HHMM>.{md,diff}`·`_commits.txt`

- [ ] **Step 1: 묶음·전체 시험** — `scripts/build-web.sh` → `cd backend && .venv/bin/python -m pytest -q --basetemp=<scratchpad>/pt`(약 26분 — 기준선 3건 밖의 실패 0) → `rm -rf <scratchpad>/pt` → `cd frontend && npx vitest run && npm run typecheck && npx eslint src` → `python scripts/check_lines.py .`(상한 초과 0). 결과 줄을 그대로 적어 둔다.
- [ ] **Step 2: 격리 사본** — 임시 데이터 폴더(`<scratchpad>/ms-data`)와 포트 **8217·5607** 로 이 브랜치를 띄운다(방법은 `docs/superpowers/plans/2026-11-30-export.md` Task 18 Step 3 — `CHRONOS_OUTREACH_WORKER=off`, `CHRONOS_FAKE_LLM=1`; 포트만 다르다). `seed.py` 는 그 사본의 DB 에 `tests.milestone_kit` 의 `late`(+ `delay` 로 반영된 지연 둘 · 열린 지연 하나) · `many` · `quiet` 와 마일스톤이 없는 `tests.schedules.sample()` 을 넣는다. 씨앗 파일·실서버 자료는 건드리지 않는다.
- [ ] **Step 3: FHD 스크린샷**(1920×1080, Playwright — `~/reports/chronos_마일스톤_시안_20261201/shoot.mjs` 의 넘침 점검을 그대로 쓴다) → `~/reports/chronos_마일스톤_20261201/`: `기본.png`(late) · `왜.png`(골조 완료를 고른 뒤) · `많을때.png`(many 19개) · `모두지킴.png`(quiet) · `마일스톤없음.png` · `PDF미리보기.png`(내보내기 창 ③ A4 가로) · `엑셀미리보기.png`. 장마다 넘침·가로 스크롤 0 을 점검 출력으로 확인한다.
- [ ] **Step 4: 화면 검수 4항목** — ① 넘침 없음(일곱 장의 점검 출력) ② 긴 목록은 묶음 + 찾기(`많을때.png` 에서 묶음 접기·찾기가 보인다) ③ 기계 출력은 묶어 보기(지연 기록은 표, 이 창에 서버의 긴 원문은 없다 — 점검 원문을 옮기지 않았는지 화면 글에서 「늦습니다」 를 찾아 0) ④ FHD 스크린샷 증거(위 폴더). 더해 숫자 맞춤: `기본.png` 의 골조 완료 줄(예상·약속 대비)이 같은 사본의 공정률 창 마일스톤 표·간트의 그 마일스톤과 같은지 눈으로 견준다.
- [ ] **Step 5: spec 바로잡기 · PR 보고서** — spec 의 해당 절에 「설계와 코드가 어긋나는 곳」을 한 줄씩. `git diff 43494ea...HEAD > ~/reports/pr_<…>.diff` · `git log --oneline 43494ea..HEAD > ~/reports/pr_<…>_commits.txt` · `~/reports/pr_<…>.md`(요약 · diff 경로 · 영향 — `progress.service` 의 이름 바꾼 함수·`Target`·`TARGETS`·`SCHEDULE_TABS`·`_PARTS` 의 호출처를 grep 출력으로 · 시험 로그 · 검토 요청: 아래 두 절).
- [ ] **Step 6: 커밋** — `build(web): 마일스톤 창 화면 묶음` / `docs: 마일스톤 창 spec 바로잡기`. `deploy/updates.jsonl` 한 줄·배포·푸시는 PM 확인 뒤.

---

## 계획에서 정한 것

설계 11절이 맡긴 것과 설계가 말하지 않은 것을 이 계획이 정했다. PM 이 바꿀 수 있다.

1. **API** — `GET /api/schedules/{id}/milestones` 하나. 응답 칸은 Task 3 의 `MilestonesOut`(요약 `summary` · 칩의 수 `counts` · 묶음 `groups` · 줄 `rows`, 줄마다 `why`). 접속 기록 이름 「마일스톤 보기」.
2. **파일 나눔** — 서버 `programs/milestones/`(약속 · 줄 셈 · 왜 · 문장 · 조립), 화면은 그리기 부품을 `shared/milestones` 에(창과 PDF 가 함께 쓴다).
3. **한 마일스톤에 조건이 여럿이고 날짜가 같을 때** — 준공 기한 → 기한 조건 → 시작 못 박기 차례.
4. **상태 「예정」(○)** — Plan 이 없는 계획 마일스톤. 설계의 「끝남/예정 둘뿐」에 모양을 붙였다. 상태 칩에는 따로 없고 「모두」에만 보인다.
5. **빠듯함·예정의 차례** — 빠듯함은 여유 작은 순, 예정은 지킬 전망 뒤 예상일 순.
6. **한 문장의 꼴** — 날짜는 「3월 22일」, 조사는 받침을 보고 「이/가」, 여럿이면 끝에 「 · 외 {m}개」, 모두 마쳤고 늦게 끝난 것이 있으면 「 · {x}개는 늦게 끝남」. 약속이 없을 때의 둘째 줄은 「약속」 자리에 「기준 계획」.
7. **「조건 위반」** — 그 약속의 조건이 점검에서 위반이고 그 위반의 대상에 그 마일스톤이 들 때만.
8. **이르는 작업** — 사슬은 끝까지 따라가고(지연 기록은 사슬 전체에서 찾는다), 보이는 것은 끝나지 않은 것 모두 + 가장 가까운 끝난 것 하나, 6개까지. 종료가 같으면 크리티컬 → id.
9. **까닭 한 줄의 끝난 것** — 「약속한 날에 끝남(3/5)」·「약속보다 n일 늦게/일찍 끝남(…)」, 계획 줄은 「기준 계획보다 …」. 60자를 넘으면 59자 + 「…」.
10. **묶음** — WBS 맨 위 단계, 묶음을 찾지 못한 줄은 「묶음 없음」. 「많을 때」는 서버가 `many` 로 알려 화면과 PDF 가 같은 모습을 쓴다.
11. **흐름의 기간** — 전체 = 가장 이른 날의 달 1일 ~ 가장 늦은 날(완료일·약속일 포함)의 달 말일. 「앞으로 3달」 = 기준일이 든 달의 1일 ~ 석 달 뒤 달의 말일.
12. **이름표 겹침** — 시안의 셈(왼쪽부터 놓고 겹치면 아래 단, 오른쪽이 모자라면 왼쪽에), 다섯째 단부터는 이름표 없이 점만(올리면 이름). 글 폭은 한글 1 · 그 밖 0.6 으로 어림한다.
13. **표 칸 폭** — 170 · 220 · 96 · 70 · 104 · 96 · 70 · 76 · 76 · 나머지(까닭). 「왜」 판이 열리면 표는 앞 여섯 칸 + 크리티컬만.
14. **창** — 1600×900, 색 gold, Dock 에 낸다(공정률 다음). 틀은 다른 일정 창과 같은 `ScheduleFrame`(그 틀의 요약 줄이 위에 한 줄 더 있다).
15. **미리 보기(변경 제안) 중** — 저장된 일정만 보이고 띠로 밝힌다. [내보내기…] 는 꺼진다.
16. **PDF** — 다른 대상과 같은 쪽 틀을 쓴다: 출력 일시는 꼬리, 흐름 범례는 머리, 상태 범례는 마지막 장 본문 끝. 대상을 고르면 용지가 A4 로 바뀐다. 「왜」 상자는 한 문장이 말하는 그 마일스톤(약속 가운데 가장 많이 늦는 것, 없으면 가장 빠듯한 것). 아홉 줄까지 한 장.
17. **엑셀** — 옵션(계획·끝난 것 빼기)은 PDF 에만 있고 엑셀은 늘 모든 줄. 「약속 대비」·「남은 날」은 수 칸.
18. **에이전트 도구** — `milestones.read`, 줄 40개까지(전체 수는 `total`), 「왜」는 늦을 전망·빠듯함만. 안내는 조각 파일 `guides/milestones.md`(낱말 「마일스톤·약속한 날·약속·지키고」).
19. **하네스 목록** — `H-MS-01`(묶음 「마일스톤」), 실행기는 새 파일에(`harness_live.py` 가 줄 수 상한).
20. **시험 자료** — `tests/milestone_kit.py`(세 마일스톤 · 19 마일스톤). 씨앗은 그대로.

## 설계와 코드가 어긋나는 곳

1. **첫 계획 버전에도 Plan 이 있다** — 설계 3절은 「Plan 이 없는 일정(첫 계획 버전)」이라 하나, 코드는 첫 저장 때 그 계산을 Plan 으로 고정한다(`store/schedules.py` 의 `plan_snapshot(cpm, 1)`). 그래서 첫 버전의 계획 마일스톤은 「—」가 아니라 약속 대비 0(「빠듯함 · 여유 0일」)으로 보인다. → 「Plan 이 없다」는 줄마다 `plan_finish` 가 없는 경우(옛 버전 등)로 읽었다. 첫 버전에서 계획 마일스톤이 모두 「빠듯함 · 여유 0일」로 보이는 것이 거슬리면 PM 판단이 필요하다(맨 위 숫자는 약속만 세므로 영향 없음 — 약속이 하나도 없을 때만 「빠듯함 n개」가 된다).
2. **「처음 계획」과 「기준 계획」** — 설계 3절은 화면 글을 「기준 계획」으로 쓰라 하면서, 약속이 없을 때의 한 문장은 「…처음 계획과 견줍니다」로 적었다. → 설계 글 그대로 두었다(한 군데). 「기준 계획과 견줍니다」로 바꿀지는 PM.
3. **미리 보기** — 마일스톤 자료는 서버가 저장된 일정으로 계산하므로 미리 보기 일정으로 그릴 수 없다(공정률 창도 같다). → 설계 5절이 허락한 뒤쪽 길(저장된 일정 + 띠).
4. **PDF 의 제목 줄·꼬리** — 설계 6절·시안은 제목 줄에 출력 일시, 꼬리에 범례를 두나, 내보내기 창의 쪽 틀(`PageFrame`)은 꼬리가 「ChronOS · 쪽 n / N · 출력 …」로 고정이다. → 쪽 틀을 그대로 쓰고 범례를 머리와 본문 끝에 두었다.
5. **「일정 탭」** — 코드의 `SCHEDULE_TABS` 는 옛 일정판의 탭 → 프로그램 대응표(와 Dock 의 일정 도구 차례)다. → 거기에 `milestones` 를 더했다.
6. **가이드 「한 줄」** — 가이드는 낱말로 골라 싣는 조각 파일이라 기존 조각에 한 줄을 더하면 그 조각이 실릴 때만 보인다. → 조각 파일 하나를 새로 두었다.
7. **준공 기한의 위반** — 점검의 `finish_by` 위반은 「일정의 완료일」로 재고 대상에 늦은 작업을 모두 싣는다. → 마일스톤 줄의 「조건 위반」은 그 목록에 그 마일스톤이 들 때만 켠다.

## 자기 검토

- **Spec 빠짐없음:** 1·2절(목표·실패 조건) → Global Constraints · Task 3(공정률 창과 같은 값 시험)·4·5 / 3절(약속·예상일·약속 대비·상태·남은 날·한 문장) → Task 1·3 / 4절(왜·까닭 한 줄) → Task 2·7·9 / 5절(머리·띠·흐름·많을 때·표·상태들·미리 보기·검수) → Task 6·7·8·9·12 / 6절(PDF·엑셀·꺼진 형식) → Task 5·10 / 7절(한 함수·도구·가이드·등록·하네스) → Task 3·4·8·11 / 8절 → 하지 않음(씨앗 그대로, 시험 자료) / 10절(한계) → Task 1 의 시험(작업에 걸린 조건·후행 있는 종료 마일스톤) / 11절 → 「계획에서 정한 것」.
- **단계 훑기:** 함수 몸통을 적은 곳은 없다. 셈을 글로 적은 곳은 넷(약속 고르기 · 사슬과 까닭 · 이름표 단 · PDF 쪽 나눔) — 서명과 시험만으로는 정해지지 않는 것들이다. 고친 것: Task 8 의 [내보내기…] 를 Task 10 으로 옮겨(대상 타입이 거기서 생긴다) 한 단계가 한 가지만 쓰게 했다.
- **이름 맞춤:** `read_schedule`·`bars_of`·`root_of`·`forecast_delta`(1→3) · `Promise`·`Line`·`status_text`·`ordered`(1→2·3) · `DelayFact`·`why`·`reason`·`cut`(2→3) · `MilestonesOut` 의 칸(3→4·5·6·11) · `kit.late`·`quiet`·`many`·`delay`(3→4·5·12) · `MilestonesData`·`MilestoneRow`·`flowSpan`·`layoutOne`·`layoutGroups`(6→7·8·10) · `FlowSvg`·`Legend`·`WhyBody`(7→8·9·10) · `Target 'milestones'`(5·10) · 화면 시험 자료 `M`·`MANY`·`QUIET`·`NONE`(6→7·8·9·10)이 쓰는 곳마다 같다.
- **Review Focus:** 1 → Task 1(`test_delta_status_and_text` 의 마지막 줄)·3(`test_weekend_actual_…`) / 2 → Task 1(`test_unusable_conditions_…`·`test_overridden_…`) / 3 → Task 2(`test_long_text_…`)·5(`test_formula_like_names_…`)·7(80자 이름)·8(말줄임 + title) / 4 → Task 5(`test_stale_token_…`)·8(다시 읽기)·10(recheck) / 5 → Task 6(하루 기간·같은 날 여섯·기간 밖).
- **분량:** 설계 135줄(17KB)에 이 계획은 830줄(96KB) — 글자 수로 5.6배다(앞 계획 `2026-11-30-export.md` 는 3배). 설계가 짧고 11절이 API·응답 칸·파일 나눔·겹침 셈·기간·시험 자료를 통째로 맡겨, 그 결정(응답 모양 · 문장 꼴 · 흐름·쪽 나눔 셈 · 시험 자료의 날짜)이 여기에 실렸기 때문이다. 코드 블록은 서명·상수·시험 이름과 단언뿐이고 함수 몸통은 없다. 더 줄이려면 시험 목록에서 단언을 빼고 이름만 남기는 쪽이다.
