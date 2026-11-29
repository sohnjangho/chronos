# 생성 때 두 가지 묻기 + 초안 검토 창 Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** 일정 생성 때 「꼭 넣을 작업」「꼭 지킬 날짜」를 항상 묻고, 초안을 저장하기 전에 작업을 빼거나 날짜를 못 박는 「초안 검토」 창을 넣는다.

**Architecture:** 못 박기는 조건(`start_on` 새 종류, `milestone_by` 기존)으로만 저장하고 조립·계산·점검은 기존 하네스를 그대로 탄다. 검토 수정은 초안 줄의 `review_json` 에 두고 순수 함수 `apply_review` 가 일정·조건에 넣는다. 저장 요청은 대화 한 길(`out.submit_change`)뿐이며, 에이전트 루프가 단추 글로 온 턴에서만 실행한다.

**Tech Stack:** FastAPI · SQLAlchemy/SQLite · pydantic v2 · pytest / React 19 · TypeScript · zustand · vitest. 새 의존성 없음.

**Spec:** `docs/superpowers/specs/2026-11-29-draft-review-design.md` (시안 https://claude.ai/artifact/8g2fbsHseFrakBjzrZa9CK). 실행하는 사람은 이 계획과 함께 읽는다.

## Global Constraints

- 브랜치 `feature/draft-review`. main 에서 일하지 않는다. 푸시·main 병합·실서버 배포는 PM 확인 뒤(저장소 공개 상태).
- 날짜·여유·조건 통과는 코드가 계산한다. LLM 이 낸 날짜·숫자를 화면이나 저장에 쓰지 않는다.
- 검토 계산(`apply_review`·검토 API)은 LLM 을 부르지 않는다.
- 못 박은 날짜를 맞추려고 선후 관계를 깨지 않는다. 지킬 수 없으면 위반으로 알린다.
- 기존 `delete_activity` 고침(`agent/ops.py`)·가져오기(`schedule.import`) 흐름의 동작은 바꾸지 않는다.
- 실서버 포트 8210·5600·6333·8220 과 `~/projects/chronos/data` 는 건드리지 않는다. 시험은 pytest 임시 DB 로만.
- 백엔드 시험: `cd backend && .venv/bin/python -m pytest <경로> -q` (`-n`·`timeout` 없음). 시험 뒤 pytest basetemp 를 지운다. 화면 시험: `cd frontend && npx vitest run <파일>`, `npm run lint`, `npm run typecheck`.
- 화면 글·오류 글·주석은 한국어, 기존 낱말(작업=액티비티, 못 박기, 저장 요청)을 따른다. 화면 검수 4항목: 넘침 없음 · 긴 목록은 분류+찾기 · 기계 출력은 묶어 보기 · FHD(1920×1080) 스크린샷.
- 커밋은 자기 경로만 `git add <경로>`. stash·reset·checkout --·restore·clean·force-push 금지. 저장소 파일에 개인정보·키를 넣지 않는다.
- spec 과 다른 두 곳(이 계획이 바로잡는다, Task 1·3 에서 spec 도 같이 고친다): ① 마일스톤도 시작·종료 못 박기 둘 다 받는다(`milestone_by` 는 원래 마일스톤 기한용). ② 검토 상태는 `open`·`waiting`·`saved` 셋이다 — 거절된 초안은 기존 규칙대로 다시 낼 수 있으므로 `open`.

## Review Focus

1. 옛 초안(`review_json` 이 NULL — 배포 전에 만든 것)을 검토 창으로 열어도 빈 수정으로 동작한다 → Task 3.
2. 검토 창을 연 채 그 초안이 승인 대기로 넘어간 뒤의 PUT 은 409 로 거절되고 창은 읽기 전용이 된다 → Task 3·9.
3. 이웃한 두 작업을 함께 빼도(A→X→Y→B 에서 X·Y) A→B 로 이어지고 관계가 겹치지 않는다 → Task 2.
4. 범위 밖 날짜(1900 이전·2199 이후)나 없는 작업 id 로 못 박으면 500 이 아니라 422 와 한국어 글 → Task 2·3.
5. 같은 대화에서 두 번째 일정을 만들 때 두 질문을 다시 묻고, 승인 거부 뒤 「다시 짜기」 턴과 「맞춰 달라고 하기」는 다시 묻지 않는다 → Task 6·12.

---

## 파일 구조

| 파일 | 맡는 일 |
|---|---|
| `backend/app/harness/conditions.py`·`assemble.py`·`checks.py`, `backend/app/domains/loader.py` | 조건 종류 `start_on` |
| `backend/app/agent/review.py` (새) | `Edits`, `apply_review` — 빼기·잇기·못 박기를 일정·조건에 넣는 순수 함수 |
| `backend/app/store/tables.py`·`drafts.py` | `schedule_drafts.review_json`, 읽기·쓰기 |
| `backend/app/programs/drafts/` (새: `router.py`·`service.py`·`schemas.py`) | 검토 GET·PUT |
| `backend/app/tools/out/submit_change.py`, `backend/app/agent/proposals.py` | 저장 요청에 검토 수정 넣기, 요약 줄 |
| `backend/app/agent/gates.py` (새), `backend/app/agent/loop.py`, `prompts/system.md` | 저장 단추 턴·두 질문 보장 |
| `backend/app/agent/must_ask.py` (새), `tools/ask/make_questionnaire.py`, `store/questionnaires.py` | 두 질문 상수·붙이기·미리 채우기 |
| `backend/app/tools/generate/extract_conditions.py`·`run.py`, `agent/generation.py`·`generation_steps.py`, `prompts/extract.md`·`schedule.md`·`repair.md` | `required`·`pending_pins` → `required_map`·`pin_map` |
| `frontend/src/programs/draft-review/` (새) | 창: `index.ts`·`DraftReview.tsx`·`ReviewList.tsx`·`ReviewGantt.tsx`·`PinPopover.tsx`·`useReview.ts`·`reviewApi.ts`·`review.css` |
| `frontend/src/programs/chat/cards/ResultCard.tsx`·`MiniQuestionsCard.tsx`, `programs/questionnaire/QuestionCard.tsx` | 결과 카드 단추, 미리 채운 답 |

---

### Task 1: 조건 종류 `start_on`

**Files:**
- Modify: `backend/app/harness/conditions.py`(Kind·`_PARAMS`·`_dates`·모듈 설명글), `backend/app/harness/assemble.py`(`_TARGET_PARAM`·`_APPLY`), `backend/app/harness/checks.py`(`_CHECKS`), `backend/app/domains/loader.py`(`PARAM_KEYS`), `backend/app/agent/approval.py`(`_value`), `frontend/src/programs/conditions/labels.ts`
- Modify: `docs/superpowers/specs/2026-11-29-draft-review-design.md` §2 — 「마일스톤은 … 시작 못 박기만」 줄을 「마일스톤도 둘 다 받는다」로
- Test: `backend/tests/harness/test_start_on.py`

**Interfaces:**
- Produces: 조건 `{"kind": "start_on", "params": {"activity_id": str, "date": "YYYY-MM-DD"}}`.
  - 조립: `assemble._start_on(s: Schedule, params: dict) -> Schedule` — 그 작업에 `Constraint("SNET", date)`. 이미 SNET 이면 더 늦은 날. FNLT 가 있으면 그대로 둔다(계산에 넣지 않음). 없는 작업 id 면 그대로.
  - 점검: `checks._start_on(c, x) -> Violation | None` — `row.es > date` 면 `Violation(c.id, f"{aid} 시작이 못 박은 날보다 {n}일 늦습니다.", (aid,), n)` (n = `_late_by` 와 같은 근무일 셈). 없는 작업이면 `"없는 액티비티를 가리킵니다."`.
  - 겨루기 대상 칸: `activity_id`. `approval._value`: `f"{p['activity_id']} {p['date']} 시작"`. 화면 이름표: 묶음 「날짜」, 글 「시작 못 박기」, `${activity_id} 시작 날짜`.

- [ ] **Step 1: 실패하는 시험** — `tests/harness/test_start_on.py`, 기존 `tests/harness_doubles.py`·`tests/schedules.py` 의 작은 일정(A→B→C, 주 5일)을 쓴다.

```python
def test_waits_until_pinned_day_and_pushes_successors():   # B 를 앞 작업 종료보다 5 근무일 뒤로 못 박음
    cpm = run(s, [start_on("B", day).to_dict()])
    assert cpm.rows["B"].es == day and cpm.rows["C"].es > base.rows["C"].es
    assert check(s, [start_on("B", day)]).violations == []

def test_violation_when_predecessor_ends_later():          # 못 박은 날이 앞 작업 종료보다 앞
    v = check(s, [start_on("B", early)]).violations
    assert [x.condition_id for x in v] == ["in.start_on.B"] and v[0].amount == 3 and "3일 늦습니다" in v[0].message

def test_holiday_pin_moves_to_next_workday_without_violation(): ...   # 토요일에 못 박음 → es 는 월요일, 위반 없음
def test_later_of_existing_snet_and_pin(): ...                         # 작업에 SNET(늦은 날)이 이미 있으면 그 날
def test_fnlt_activity_is_checked_but_not_constrained(): ...           # constraint 는 FNLT 그대로, 점검은 한다
def test_format(): assert validate_params("start_on", {"activity_id": "B"}) == "'date' 칸이 없습니다."
def test_unknown_activity(): ...                                       # "없는 액티비티를 가리킵니다."
def test_domain_pack_keys_match(): assert PARAM_KEYS["start_on"] == frozenset({"activity_id", "date"})
```

- [ ] **Step 2: 실패 확인** — `.venv/bin/python -m pytest tests/harness/test_start_on.py -q` → `start_on` 을 모르는 종류로 FAIL.
- [ ] **Step 3: 구현** — 위 Interfaces 대로. 쉬는 날 처리는 CPM 의 `_earliest` 가 이미 한다(따로 만들지 않는다).
- [ ] **Step 4: 통과 확인** — 위 명령 PASS, 이어서 `tests/harness tests/domains tests/agent/test_approval.py -q` 도 PASS.
- [ ] **Step 5: 화면 이름표** — `labels.ts` 에 `start_on` 을 넣고 `npx vitest run src/programs/conditions` PASS.
- [ ] **Step 6: 커밋** — `feat(harness): 조건 start_on — 시작 못 박기(SNET 조립·늦으면 위반)`

### Task 2: 검토 계산 `apply_review`

**Files:**
- Create: `backend/app/agent/review.py`
- Test: `backend/tests/agent/test_review.py`

**Interfaces:**
- Consumes: Task 1 의 `start_on`.
- Produces:

```python
class Edits(BaseModel):                       # extra="forbid"
    removed: list[str] = []
    start_pins: dict[str, date | None] = {}   # 초안 조건 위에 덮는다: 날짜 = 못 박음, None = 풂, 없음 = 초안 그대로
    finish_pins: dict[str, date | None] = {}

class ReviewError(Exception):                 # .message — 사용자에게 그대로 보일 한국어 글
@dataclass(frozen=True)
class Applied:
    schedule: Schedule
    conditions: list[Condition]
    notes: list[str]

REVIEW_SOURCE = "초안 검토"
def draft_pins(conditions: Sequence[Condition]) -> tuple[dict[str, date], dict[str, date]]
    # 입력 겹(layer input)·켜진 start_on / milestone_by 를 {작업 id: 날짜} 로 (시작, 종료)
def apply_review(schedule: Schedule, conditions: Sequence[Condition], edits: Edits) -> Applied
def edit_counts(edits: Edits) -> tuple[int, int]   # (뺀 수, 못 박기를 바꾼 수) — 승인 요약 줄에 쓴다
```

- 빼기: 뺀 작업 X 마다 X 의 선행 P·후행 S 를 `Relation(P, S, "FS", 0)` 로 잇는다(같은 pred·succ 관계가 이미 있으면 더하지 않는다). 여러 개를 빼면 하나씩 차례로 넣는다. `notes` 에 `「{이름}」을 빼고 앞·뒤 작업을 바로 이었습니다.`
- 뺀 작업을 가리키는 `start_on`·`milestone_by` 조건(겹과 상관없이)은 뺀다. `notes` 에 `「{이름}」을 가리키던 조건 {n}개도 뺐습니다.`
- 못 박기: 결과 = `draft_pins` 위에 edits 를 덮은 것(뺀 작업 것은 버림). 바뀐 작업만 그 작업의 입력 겹 `start_on`/`milestone_by` 를 지우고 `Condition(f"in.start_on.{aid}" | f"in.milestone_by.{aid}", "input", kind, {"activity_id": aid, "date": iso}, text, REVIEW_SOURCE)` 를 넣는다. text = `{이름} {날짜} 시작` / `{이름} {날짜}까지 끝`.
- `ReviewError`: 없는 작업 id(`없는 작업입니다: {id}`) · `kind != "task"` 인 작업 빼기(`시작·종료 마일스톤은 뺄 수 없습니다.`) · 남는 task 가 0(`작업을 모두 뺄 수는 없습니다.`) · 날짜가 1900-01-01~2199-12-31 밖(`conditions.DATE_RANGE_MESSAGE`).
- 일정의 `constraint` 칸은 건드리지 않는다(SNET 은 조립이 넣는다).

- [ ] **Step 1: 실패하는 시험**

```python
def test_remove_bridges_preds_to_succs(): ...            # A→X→B, X 뺌 → 관계 [A→B FS 0], notes 한 줄
def test_remove_two_adjacent(): ...                      # A→X→Y→B, X·Y 뺌 → A→B 하나뿐(겹침 없음)
def test_remove_keeps_existing_relation(): ...           # A→B 가 이미 있으면 그대로 하나
def test_remove_drops_conditions_pointing_to_it(): ...   # milestone_by(X) 가 빠지고 notes 에 "조건 1개도"
def test_start_pin_adds_condition(): 
    out = apply_review(s, [], Edits(start_pins={"B": date(2027, 3, 15)}))
    c = out.conditions[-1]
    assert (c.id, c.kind, c.layer, c.source) == ("in.start_on.B", "start_on", "input", "초안 검토")
    assert c.params == {"activity_id": "B", "date": "2027-03-15"}
def test_finish_pin_uses_milestone_by(): ...             # id "in.milestone_by.B"
def test_none_releases_generation_pin(): ...             # 초안 조건에 start_on(B, source "생성 질문") → start_pins={"B": None} → 조건 없음
def test_empty_edits_is_identity(): assert apply_review(s, cs, Edits()) == Applied(s, list(cs), [])
def test_pin_on_removed_is_ignored(): ...
@pytest.mark.parametrize("edits, text", [
    (Edits(removed=["ZZ"]), "없는 작업입니다: ZZ"),
    (Edits(removed=["START"]), "시작·종료 마일스톤은 뺄 수 없습니다."),
    (Edits(removed=["A", "B", "C"]), "작업을 모두 뺄 수는 없습니다."),
    (Edits(start_pins={"B": date(1800, 1, 1)}), DATE_RANGE_MESSAGE),
])
def test_refusals(edits, text): ...
def test_result_computes(): run(out.schedule, [c.to_dict() for c in out.conditions])   # 깨지지 않는다
def test_edit_counts(): assert edit_counts(Edits(removed=["X"], start_pins={"B": d}, finish_pins={"C": None})) == (1, 2)
```

- [ ] **Step 2: 실패 확인** — `pytest tests/agent/test_review.py -q` → import 오류.
- [ ] **Step 3: 구현** — 위 Interfaces·규칙 그대로.
- [ ] **Step 4: 통과 확인** — PASS.
- [ ] **Step 5: 커밋** — `feat(review): 초안 검토 계산 — 빼기·잇기·못 박기(apply_review)`

### Task 3: 초안 `review_json` 과 검토 API

**Files:**
- Modify: `backend/app/store/tables.py`(`ScheduleDraft.review_json: Mapped[dict | None] = mapped_column(JSON, default=None)`), `backend/app/store/drafts.py`, `backend/app/store/activity.py`(`_PARTS` 에 `("/drafts", "초안 검토 보기", "초안 검토")`), `backend/app/main.py`(라우터 등록 — 다른 프로그램 라우터와 같은 자리)
- Create: `backend/app/programs/drafts/__init__.py`·`schemas.py`·`service.py`·`router.py`
- Modify: spec §4 — 상태 목록에서 `rejected` 를 지우고 「거절된 초안은 open」 한 줄
- Test: `backend/tests/programs/test_draft_review_api.py`, `backend/tests/store/test_drafts_review.py`

**Interfaces:**
- Consumes: `Edits`·`apply_review`·`draft_pins`·`ReviewError`(Task 2).
- Produces (store):

```python
def create_draft(..., required: Sequence[dict] = ()) -> int      # review_json = {"required": [...], "edits": {}}
def review_of(row: ScheduleDraft) -> dict                        # NULL·옛 줄이면 {"required": [], "edits": {}}
def set_edits(session: Session, row: ScheduleDraft, edits: dict) -> None   # review_json["edits"] 를 바꾸고 commit
```

- Produces (API, `/api/drafts`, 로그인 필요):
  - `GET /{draft_id}/review` → `ReviewOut`, `PUT /{draft_id}/review` body `Edits` → `ReviewOut`.
  - 권한: 그 초안의 대화(`chat_session_id`)를 만든 사용자 또는 관리자. 아니면 404(`초안을 찾을 수 없습니다.`). 현장 관리자는 기존 `FIELD_READ_ONLY_MESSAGE` 로 403.
  - PUT 은 status 가 `open` 이 아니면 409 `draft_closed`(`이미 저장을 요청한 초안입니다.`), `ReviewError` 는 422 `invalid_review` + 그 글.

```python
class RowOut(BaseModel):
    id: str; name: str; wbs: str; kind: str
    removed: bool; removable: bool; required: bool      # required = review_json.required 의 activity_ids 에 있음
    critical: bool
    base_start: date; base_finish: date                 # 수정 전 초안의 계산 날짜
    start: date | None; finish: date | None             # 수정 뒤(뺀 작업은 None)
    shift: int                                          # 종료가 밀린 근무일(+) / 당겨진(−), 뺀 작업 0
    start_pin: date | None; finish_pin: date | None     # 지금 못 박힌 날(초안 것 + 수정)
    start_late: int | None; finish_late: int | None     # 못 박은 날보다 늦은 근무일(지킬 수 없음), 아니면 None
    start_note: str | None                              # "쉬는 날이라 3.16 시작" / FNLT 작업 안내

class SummaryOut(BaseModel):
    base_finish: date; finish: date; finish_shift: int
    base_count: int; count: int; pinned: int; unmet: int; critical: int

class ReviewOut(BaseModel):
    draft_id: int; status: Literal["open", "waiting", "saved"]; schedule_id: int | None
    chat_session_id: int | None; domain: str; level: str; title: str      # title = 일정 이름
    wbs: list[dict]; rows: list[RowOut]; summary: SummaryOut
    violations: list[str]; notes: list[str]; edits: Edits
```

  - status: `used_at` 있으면 `saved`(+`schedule_id`), `approvals.pending_for_draft` 면 `waiting`, 아니면 `open`.
  - 날짜는 `store.schedules.run(schedule, [c.to_dict() …])` 의 `cpm.rows[id].es/.ef`, 위반 글은 `harness.checks.check` 의 `Violation.message`(못 박기 위반 포함 전부). `start_late`/`finish_late` 는 그 위반의 `amount`.
  - 줄 순서: WBS 순, 그 안에서는 초안의 작업 순서.

- [ ] **Step 1: 실패하는 시험** (`client`·`session`·`admin`·`user` fixture, 초안은 `create_draft` 로 직접 넣는다)

```python
def test_old_draft_without_review_json_opens(client, session, admin): ...   # review_json=None → 200, edits 비어 있음, rows 수 = 작업 수
def test_put_remove_and_pin_recomputes(client, session, admin):
    body = client.put(f"/api/drafts/{d}/review", json={"removed": ["X"], "start_pins": {"B": "2027-03-15"}}, headers=admin).json()
    row = {r["id"]: r for r in body["rows"]}
    assert row["X"]["removed"] and row["X"]["start"] is None
    assert row["B"]["start_pin"] == "2027-03-15" and row["B"]["start"] == "2027-03-15"
    assert body["summary"]["count"] == body["summary"]["base_count"] - 1 and body["summary"]["pinned"] == 1
    assert client.get(f"/api/drafts/{d}/review", headers=admin).json()["edits"]["removed"] == ["X"]   # 저장됨
def test_unmet_pin_reports_late_days(...): ...          # finish_pins 를 계산 종료보다 앞 → finish_late > 0, summary.unmet == 1, violations 에 그 글
def test_reset_with_empty_edits(...): ...               # PUT {} → rows 가 처음과 같음
def test_other_users_draft_is_404(client, session, user): ...
def test_field_role_403(...): ...
def test_waiting_draft_put_409(...): ...                # 승인 대기 건을 만든 뒤 PUT → 409 draft_closed, GET 은 status "waiting"
def test_saved_status_has_schedule_id(...): ...
@pytest.mark.parametrize("body", [{"removed": ["ZZ"]}, {"start_pins": {"B": "1800-01-01"}}])
def test_bad_edits_422(...): ...                        # code invalid_review, 한국어 글
def test_generation_pin_shows_and_can_be_released(...): # 초안 조건에 start_on(source "생성 질문") → start_pin 보임, PUT {"start_pins": {"B": None}} → None
def test_activity_log_names(): assert feature_name("PUT", "/api/drafts/{draft_id}/review") == "초안 검토"
```

- [ ] **Step 2: 실패 확인** — 404(라우터 없음)로 FAIL.
- [ ] **Step 3: 구현** — store → service(`status_of`, `view(session, row, user) -> ReviewOut`, `save(session, row, edits) -> ReviewOut`) → router.
- [ ] **Step 4: 통과 확인** — 두 시험 파일 PASS, `tests/test_program_routers.py tests/programs/test_devconsole_activity.py -q` PASS.
- [ ] **Step 5: 커밋** — `feat(drafts): 초안 검토 API(GET·PUT) · schedule_drafts.review_json`

### Task 4: 저장 요청에 검토 수정 넣기

**Files:**
- Modify: `backend/app/tools/out/submit_change.py`(`_from_draft`), `backend/app/agent/proposals.py`(`Proposal.review_note: str | None = None` → `summary_json["review_note"]`), `frontend/src/programs/approvals/ApprovalDetail.tsx`(요약 아래 한 줄)
- Test: `backend/tests/tools/test_submit_review.py`, `frontend/src/programs/approvals/Approvals.test.tsx`

**Interfaces:**
- Consumes: `review_of`(Task 3), `apply_review`·`edit_counts`·`Edits`·`ReviewError`(Task 2).
- Produces: `out.submit_change(draft_id)` 가 `review_json.edits` 를 넣은 일정·조건으로 `Proposal` 을 만든다. 수정이 있으면 `review_note = f"검토에서 고침: 뺌 {a} · 못 박음 {b}"`. `ReviewError` → `ToolError(message)`.

- [ ] **Step 1: 실패하는 시험**

```python
def test_submit_applies_review_edits(session, ...):
    set_edits(session, draft, {"removed": ["X"], "start_pins": {"B": "2027-03-15"}, "finish_pins": {}})
    out = submit_change(SubmitIn(title="t", draft_id=draft.id), ctx)
    row = session.get(Approval, out.approval_id)
    assert "X" not in {a["id"] for a in row.snapshot_json["activities"]}
    assert any(c["id"] == "in.start_on.B" for c in row.conditions_json)
    assert row.summary_json["review_note"] == "검토에서 고침: 뺌 1 · 못 박음 1"
def test_submit_without_edits_is_unchanged(...): ...     # snapshot == 초안, summary 에 review_note 없음
```

- [ ] **Step 2~4:** 실패 확인 → 구현 → `pytest tests/tools/test_submit_review.py tests/agent/test_approval.py tests/programs -q -k "approval or submit"` PASS.
- [ ] **Step 5: 화면** — `ApprovalDetail` 이 `summary.review_note` 가 있으면 요약 띠 아래에 그 글을 보인다. 시험 한 개(글이 보임) 추가, `npx vitest run src/programs/approvals` PASS.
- [ ] **Step 6: 커밋** — `feat(approvals): 저장 요청이 초안 검토 수정을 반영 · 요약에 「검토에서 고침」`

### Task 5: 초안 뒤 멈춤 — 저장 단추 턴에서만 저장 요청

**Files:**
- Create: `backend/app/agent/gates.py`
- Modify: `backend/app/agent/loop.py`(턴 시작에서 단추 읽기, 도구 실행 전 거절 사슬), `backend/app/agent/prompts/system.md`(「일정 만들기」 3단계 마지막 줄), `backend/app/tools/generate/run.py`(`result_card(out, *, reviewable: bool = False)` — `generate.run` 만 True), `backend/app/programs/devconsole/service.py`(거절 글 앞부분 목록에 새 글)
- Test: `backend/tests/agent/test_gates.py`, `backend/tests/agent/test_loop.py`(추가)

**Interfaces:**
- Produces:

```python
SAVE_BUTTON = re.compile(r"초안\(#(\d+)\)을 이대로 저장 요청해 줘\.?")
SAVE_NEEDS_BUTTON = ("초안은 사용자가 [초안 검토]에서 확인하거나 [이대로 저장 요청]을 눌러야 저장을 요청할 수 있습니다. "
                     "이 호출은 실행하지 않았습니다. 초안 결과를 짧게 알리고 턴을 끝내세요.")
def save_draft_of(text: str | None) -> str | None            # 단추 글이면 초안 id 글자, 아니면 None
def save_refusal(button_draft: str | None, name: str, arguments: object) -> str | None
    # name == "out.submit_change" 이고 arguments["draft_id"] 가 있고 str(그 값) != button_draft 면 SAVE_NEEDS_BUTTON
```

- 루프: `self.save_draft = gates.save_draft_of(text)` (import_file 옆). 거절 사슬은 `self._import_again(call) or gates.save_refusal(self.save_draft, call.name, call.arguments) or self._failing_again(call)`. `schedule.import` 가 도구 안에서 부르는 submit 은 루프를 거치지 않으므로 그대로다.
- system.md: 「초안(draft_id)이 생겼으면 … 저장을 요청한다」를 「초안이 생기면 결과를 짧게 요약하고 턴을 끝낸다. 사용자의 글이 `초안(#n)을 이대로 저장 요청해 줘.` 이면 `out__submit_change(draft_id=n, title=짧은 제목)` 을 부른다. 그 밖에는 draft_id 로 저장을 요청하지 않는다.」로 바꾼다.
- 결과 카드 data 에 `reviewable: true`(생성) / 없음(가져오기).

- [ ] **Step 1: 실패하는 시험**

```python
def test_save_draft_of(): assert save_draft_of("초안(#12)을 이대로 저장 요청해 줘.") == "12" and save_draft_of("저장해줘") is None
@pytest.mark.parametrize("button, name, args, refused", [
    (None, "out.submit_change", {"draft_id": 12, "title": "t"}, True),
    ("12", "out.submit_change", {"draft_id": 12, "title": "t"}, False),
    ("11", "out.submit_change", {"draft_id": 12, "title": "t"}, True),
    (None, "out.submit_change", {"schedule_id": 1, "base_version": 2, "changes": [], "title": "t"}, False),   # 일정 고침은 그대로
    (None, "generate.run", {}, False),
])
def test_save_refusal(...): ...
# test_loop.py (ScriptedLlm): 
def test_submit_draft_is_refused_outside_button_turn(...): ...   # 모델이 generate.run 뒤 submit(draft_id) 를 불러도 승인 건 0개, 도구 결과에 SAVE_NEEDS_BUTTON
def test_button_turn_submits_draft(...): ...                     # 턴 글이 단추 글 → 승인 건 1개
def test_generation_card_is_reviewable_and_import_card_is_not(...): ...
```

- [ ] **Step 2~4:** 실패 확인 → 구현 → `pytest tests/agent/test_gates.py tests/agent/test_loop.py tests/tools -q` PASS. 기존 시험 가운데 「생성 뒤 같은 턴에 저장 요청」을 전제한 것은 두 턴(생성 → 단추 글)으로 고친다.
- [ ] **Step 5: 커밋** — `feat(agent): 초안 뒤 멈춤 — 저장 단추 턴에서만 out.submit_change(draft_id)`

### Task 6: 두 질문 항상 묻기

**Files:**
- Create: `backend/app/agent/must_ask.py`
- Modify: `backend/app/store/questionnaires.py`(`Question.prefill: str | None = Field(default=None, max_length=500, description="미리 채운 답")`), `backend/app/tools/ask/make_questionnaire.py`(`AskIn.must_prefill`, 붙이기), `backend/app/agent/gates.py`·`loop.py`(생성 거절), `backend/app/agent/prompts/system.md`(2단계), `frontend/src/programs/chat/cards/MiniQuestionsCard.tsx`, `frontend/src/programs/questionnaire/QuestionCard.tsx`·`qApi.ts`
- Test: `backend/tests/agent/test_must_ask.py`, `backend/tests/tools/test_make_questionnaire.py`(추가), `backend/tests/agent/test_loop.py`(추가), 화면 시험 두 파일

**Interfaces:**
- Produces:

```python
MUST_ACTIVITIES, MUST_DATES = "must_activities", "must_dates"
MUST_QUESTIONS: tuple[Question, Question]
#  must_activities — group "꼭 지킬 것", question "꼭 들어가야 하는 작업이 있나요?", why "빠지면 안 되는 작업을 초안에 반드시 넣습니다",
#                    options [], allow_free True, assumption "없음 — 분야 기준으로 구성합니다"
#  must_dates      — group "꼭 지킬 것", question "꼭 지켜야 하는 날짜가 있나요? (예: 심의 3월 15일 시작, 준공 11월 30일까지)",
#                    why "그 날짜를 못 박고 일정을 계산합니다", options [], allow_free True, assumption "없음"
def with_must(questions: Sequence[Question], prefill: Mapping[str, str] = {}) -> list[Question]
    # 같은 id 의 질문은 버리고 두 상수 질문(prefill 넣은 것)을 끝에 붙인다
def asked(session: Session, chat_session_id: int | None) -> bool
    # 이 대화의 가장 최근 초안(ScheduleDraft.created_at) 뒤에 두 id 를 모두 담은 질문이 나갔는가:
    # questionnaires(purpose generate) 의 questions_json, 또는 대화 event 메시지의 card:mini_questions
GENERATE_NEEDS_ASK = ("새 일정을 만들기 전에 ask__questionnaire(purpose \"generate\")로 꼭 넣을 작업·꼭 지킬 날짜를 물어야 합니다. "
                      "이 호출은 실행하지 않았습니다. 지금 묻고 턴을 끝내세요.")
GENERATE_SAME_TURN = "방금 연 질문에 사용자가 답한 뒤 다음 턴에 생성하세요. 이 호출은 실행하지 않았습니다. 턴을 끝내세요."
# gates.py
def generate_refusal(name: str, arguments: object, *, asked: bool, asked_this_turn: bool, exempt: bool) -> str | None
    # name == "generate.run" 일 때만. exempt(승인 거부 뒤 다시 짜기 턴, 또는 arguments 에 base_draft_id) 면 None.
    # asked_this_turn 이면 GENERATE_SAME_TURN, not asked 면 GENERATE_NEEDS_ASK.
```

- `ask.questionnaire`: `AskIn.must_prefill: dict[Literal["must_activities", "must_dates"], str] = {}`. purpose `generate` 이고 `domain` 이 있고 `not must_ask.asked(...)` 면 `questions = with_must(args.questions, args.must_prefill)`. 질문 수 한도(15)·`_problems` 는 에이전트가 낸 질문에만 건다. 붙인 뒤 2개 이하면 카드, 3개 이상이면 질문지.
- `AskIn.questions` 는 `min_length=0` 으로 바꾼다. 붙인 뒤에도 질문이 하나도 없으면 `ToolError("질문이 없습니다.")`.
- system.md 2단계에 더한다: 「꼭 넣을 작업·꼭 지킬 날짜 두 질문은 코드가 붙인다 — 직접 만들지 않는다. 요청에서 이미 읽은 것이 있으면 `must_prefill` 로 넘긴다. 다른 물을 것이 없으면 `questions: []` 로 `ask__questionnaire` 를 부른다(두 질문만 카드로 뜬다).」
- 화면: 질문에 `prefill` 이 있으면 직접 입력 칸의 처음 값으로 넣고 「요청에서 읽은 내용입니다 — 고치거나 그대로 두세요」 한 줄.

- [ ] **Step 1: 실패하는 시험**

```python
def test_with_must_appends_and_replaces_same_ids(): ...       # 에이전트가 must_dates 를 직접 넣어도 상수 질문 하나만
def test_with_must_prefill(): assert with_must([], {"must_dates": "준공 11월 30일"})[1].prefill == "준공 11월 30일"
def test_asked_false_then_true_after_card(session, chat): ...
def test_asked_resets_after_new_draft(session, chat): ...     # 초안이 생긴 뒤에는 다시 False (Review Focus 5)
def test_questionnaire_appends_when_domain_set(...): ...      # 질문 1개 + 2 → 질문지(3개), ids 끝 둘이 must_*
def test_no_append_when_domain_null(...): ...                 # 1단계 카드는 그대로
def test_no_append_second_time_before_draft(...): ...
def test_empty_questions_become_two_card_questions(...): ...   # questions=[] + domain → 카드 2개
def test_empty_questions_without_domain_is_error(...): ...     # "질문이 없습니다."
@pytest.mark.parametrize("asked, this_turn, exempt, expected", [
    (False, False, False, GENERATE_NEEDS_ASK), (True, True, False, GENERATE_SAME_TURN),
    (True, False, False, None), (False, False, True, None)])
def test_generate_refusal(...): ...
# test_loop.py
def test_generate_without_questions_is_refused(...): ...      # 초안 0개, 도구 결과에 GENERATE_NEEDS_ASK
def test_rejected_retry_turn_is_exempt(...): ...              # approval_id 로 시작한 턴은 묻지 않고 생성
```

- [ ] **Step 2~4:** 실패 확인 → 구현 → `pytest tests/agent tests/tools -q` PASS. 생성을 바로 부르던 기존 루프 시험은 앞에 질문 카드 메시지를 넣는 도우미(`tests/loop_doubles.py` 에 `asked_must(session, chat_id)`)로 고친다.
- [ ] **Step 5: 화면 시험·구현** — `MiniQuestionsCard`·`QuestionCard` 에 prefill 시험(입력 칸 처음 값) 추가 → 구현 → `npx vitest run src/programs/chat src/programs/questionnaire` PASS.
- [ ] **Step 6: 커밋** — `feat(agent): 생성 때 꼭 넣을 작업·꼭 지킬 날짜를 항상 묻는다`

### Task 7: 꼭 넣을 작업 — `required` → `required_map`

**Files:**
- Modify: `backend/app/tools/generate/extract_conditions.py`(LLM 스키마·`ExtractOut.required: list[str]`), `backend/app/agent/prompts/extract.md`, `backend/app/tools/generate/run.py`(`RunIn.required: list[str] = Field(default_factory=list, max_length=30)`), `backend/app/agent/generation.py`, `backend/app/agent/generation_steps.py`(`Brief.required`, `SCHEDULE_SCHEMA`·`REPAIR_SCHEMA` 에 `required_map`), `backend/app/agent/prompts/schedule.md`·`repair.md`
- Test: `backend/tests/agent/test_generation.py`(추가), `backend/tests/tools/test_extract_conditions.py`(추가)

**Interfaces:**
- Consumes: `create_draft(required=…)`(Task 3).
- Produces:
  - `generate(..., required: Sequence[str] = ())`. `Brief.text()` 에 `반드시 포함할 작업:` 줄들(없으면 「없음」).
  - LLM 답 칸 `required_map: [{"item": str, "activity_ids": [str]}]` (스키마는 항상 요구, 없으면 `[]`). 가져오기(`fixed`) 길은 이 칸을 읽지 않는다.
  - `generation.missing_required(required: Sequence[str], required_map: Sequence[dict], ids: set[str]) -> list[Violation]` — 항목 n(1부터)이 map 에 없거나 `activity_ids` 가 비었거나 초안에 없는 id 를 담으면 `Violation(f"in.required.{n}", f"요청한 작업 「{item}」이 초안에 없습니다.", (), None)`.
  - `_Loop.score` 가 점검 뒤 이 위반을 `report.violations` 에 더한다(그래서 ok·회차 기록·고침 글·결과 카드에 그대로 센다). 가장 나은 초안의 `required_map`(초안에 있는 id 만 남긴 것)을 `create_draft(required=…)` 로 저장한다.

- [ ] **Step 1: 실패하는 시험** (`tests/gen_doubles.py` 의 `script`·`sched`)

```python
async def test_missing_required_goes_to_repair_round(...):
    script(liner, wbs, sched() | {"required_map": []}, sched(extra=[act("A9", "소방 완공검사", …)]) | {"required_map": [{"item": "소방 완공검사", "activity_ids": ["A9"]}]})
    r = await generate(ctx, llm, domain="construction", level="L3", request="…", required=["소방 완공검사"])
    assert [x.violations for x in r.rounds] == [1, 0] and r.ok
    assert "요청한 작업 「소방 완공검사」이 초안에 없습니다." in user_text(liner, 2)       # 고침 글에 실림
    assert review_of(get_draft(session, r.draft_id))["required"] == [{"item": "소방 완공검사", "activity_ids": ["A9"]}]
async def test_required_in_brief(...): assert "반드시 포함할 작업:\n- 소방 완공검사" in user_text(liner, 0)
async def test_unknown_ids_in_map_count_as_missing(...): ...
async def test_no_required_no_violation(...): ...             # required=() 이고 map [] → 위반 없음
def test_missing_required_numbering(): ...                    # 둘째 항목만 빠짐 → condition_id "in.required.2"
async def test_extract_returns_required(...): ...             # LLM 답의 required 가 ExtractOut.required 로
```

- [ ] **Step 2~4:** 실패 확인 → 구현 → `pytest tests/agent/test_generation.py tests/tools -q` PASS(기존 대본 답에는 `required_map` 이 없으므로 읽을 때 없으면 `[]` 로 본다).
- [ ] **Step 5: 커밋** — `feat(generate): 꼭 넣을 작업 — 초안에 없으면 위반으로 고침 회차에`

### Task 8: 꼭 지킬 날짜 — `pending_pins` → `pin_map` → 조건

**Files:**
- Modify: `extract_conditions.py`(`ExtractOut.pending_pins: list[PinOut]`, 연도 규칙), `prompts/extract.md`, `run.py`(`RunIn.pins: list[PinIn]`), `generation.py`, `generation_steps.py`(`Brief.pins`, 스키마 `pin_map`), `prompts/schedule.md`·`repair.md`
- Test: `backend/tests/agent/test_generation.py`, `backend/tests/tools/test_extract_conditions.py`

**Interfaces:**
- Consumes: `start_on`(Task 1).
- Produces:
  - `PinIn`/`PinOut`: `{"text": str, "side": Literal["start", "finish"], "date": date}`. 추출의 날짜는 기존 규칙대로 그 연도가 원문에 있어야 쓴다 — 없으면 버리고 `unknown` 에 `못 박을 날짜의 연도: 「…」`.
  - `generate(..., pins: Sequence[dict] = ())`. `Brief.text()` 에 `못 박을 날짜(해당 작업을 pin_map 에 짚는다):` 줄들 `- {text} — {시작|종료} {date}`.
  - LLM 답 칸 `pin_map: [{"text": str, "activity_id": str}]`.
  - `generation.pin_conditions(pins, pin_map, ids: set[str], names: Mapping[str, str]) -> tuple[list[Condition], list[dict]]` — 묶인 것은 `Condition(f"in.start_on.{aid}" | f"in.milestone_by.{aid}", "input", kind, {"activity_id", "date"}, text=pin["text"], source="생성 질문")`, 못 묶은 것은 가정 줄 `{"label": f"못 박을 날짜 「{text}」", "value": "묶지 못함 — 초안 검토에서 직접 못 박아 주세요", "source": "생성 질문"}`.
  - `_Loop`: 회차마다 `조건 = self.conditions + 묶인 못 박기` 로 계산(`run`)·점검(`check_schedule`)한다. `_Scored.conditions` 에 실어 가장 나은 초안의 것을 `create_draft`·`GenResult.conditions` 로 쓴다. 못 박기 위반은 다른 조건 위반과 같이 고침 회차로 간다.

- [ ] **Step 1: 실패하는 시험**

```python
async def test_pin_becomes_condition_and_moves_dates(...):
    r = await generate(..., pins=[{"text": "심의 3월 15일 시작", "side": "start", "date": date(2027, 3, 15)}])   # 답 pin_map [{"text": …, "activity_id": "A1020"}]
    c = next(c for c in r.conditions if c.id == "in.start_on.A1020")
    assert c.source == "생성 질문" and c.params["date"] == "2027-03-15"
    assert run(r.schedule, [x.to_dict() for x in r.conditions]).rows["A1020"].es == date(2027, 3, 15)
async def test_finish_pin_violation_goes_to_repair(...): ...   # milestone_by 위반이 첫 회차 violations 에 세어짐
async def test_unbound_pin_is_reported_as_assumption(...): ... # pin_map [] → assumptions 에 "묶지 못함" 줄, 조건 없음
async def test_draft_stores_pin_conditions(...): ...           # get_draft(...).conditions_json 에 in.start_on.A1020
async def test_extract_pin_without_year_is_unknown(...): ...
```

- [ ] **Step 2~4:** 실패 확인 → 구현 → `pytest tests/agent/test_generation.py tests/tools -q` PASS.
- [ ] **Step 5: 커밋** — `feat(generate): 꼭 지킬 날짜를 작업에 묶어 못 박기 조건으로`

### Task 9: 화면 — 결과 카드 단추와 「초안 검토」 창(목록)

**Files:**
- Create: `frontend/src/programs/draft-review/index.ts`·`reviewApi.ts`·`useReview.ts`·`DraftReview.tsx`·`ReviewList.tsx`·`PinPopover.tsx`·`review.css`·`DraftReview.test.tsx`·`testKit.ts`
- Modify: `frontend/src/os/registry.ts`(`ProgramManifest.noLauncher?: boolean` — Dock·전체 목록·찾기에 내지 않음, 보이는 프로그램 거르는 곳에 반영), `frontend/src/programs/index.ts`, `frontend/src/programs/chat/cards/ResultCard.tsx`·`cards2.test.tsx`

**Interfaces:**
- Consumes: Task 3 API, Task 5 단추 글.
- Produces:

```ts
// reviewApi.ts — 타입은 Task 3 의 ReviewOut·RowOut·SummaryOut·Edits 를 그대로(snake_case 칸 이름 그대로)
export const saveText = (draftId: number) => `초안(#${draftId})을 이대로 저장 요청해 줘.`;
export const reviewApi = { get: (id: number) => api<Review>(`/api/drafts/${id}/review`),
                           put: (id: number, edits: Edits) => api<Review>(`/api/drafts/${id}/review`, { method: 'PUT', body: … }) };
// useReview.ts
export function useReview(draftId: number): { data: Review | null; error: string | null; busy: boolean;
  toggle(id: string): void; pin(id: string, side: 'start' | 'finish', date: string | null): void; reset(): void; reload(): void }
```

- manifest: id `draft-review`, name 「초안 검토」, kind `system`, `noLauncher: true`, `defaultSize { w: 1400, h: 860 }`, params `id`(초안)·`session`(대화).
- 결과 카드: `data.reviewable === true && draft_id` 면 `reviewApi.get` 으로 상태를 읽는다(카드가 뜰 때, 그리고 대화 턴이 끝날 때마다 다시). `open` → [초안 검토](`useWindows.open('draft-review', { id, session })`) · [이대로 저장 요청](`useChat.send(saveText(id))`), `waiting` → [승인함에서 보기], `saved` → [간트차트 열기](지금 있는 단추의 동작, `schedule_id` 는 API 값). 읽기 실패면 단추 없이 지금 모양.
- 창 배치는 spec §6 그림. 이 작업은 요약 띠 · 왼쪽 목록 · 아래 알림 띠 · 바닥 단추까지(간트 자리는 빈 칸 — Task 10).
  - 요약 띠: `완료 예정 {base_finish 줄 긋기} {finish} ({n}일 당겨짐|밀림)` · `작업 {count}/{base_count}` · `못 박은 날짜 {pinned}` · `지킬 수 없는 날짜 {unmet}`(0 이 아니면 danger) · `크리티컬 {critical}`.
  - 목록: WBS 별 접기, 찾기 칸, 「고친 것만」 체크. 줄 = 체크(빼기, `removable` 아니면 꺼짐 + title 까닭: 마일스톤이면 「시작·종료 마일스톤은 뺄 수 없습니다」, 아니면 「작업을 모두 뺄 수는 없습니다」) · 이름(넘치면 말줄임 + title) · 시작 · 종료 · 상태 칩. 시작·종료 칸을 누르면 `PinPopover`(날짜 입력 `<input type="date">` + [못 박기] / 못 박힌 칸이면 [풀기]). 칩: 뺌 · 시작 고정 · 종료 고정 · 지킬 수 없음 · `{n}일 밀림/당겨짐` · 크리티컬 · 요청한 작업.
  - `required` 줄의 체크를 끄면 창 안 확인 띠(「생성 때 꼭 넣으라고 한 작업입니다. 뺄까요?」 [빼기] [그대로 두기]) — `confirm()` 은 쓰지 않는다.
  - 아래 띠: `violations`·`notes` 를 묶어 보이고 3줄을 넘으면 접는다.
  - 바닥: [처음 초안으로 되돌리기](`reset`) · [저장 요청](`useChat.send(saveText(id))` 뒤 창은 다시 읽어 읽기 전용). status 가 `open` 이 아니면 모든 입력이 꺼지고 「승인함에서 보기」/「간트차트 열기」만.
  - PUT 이 409 면 다시 읽어 읽기 전용으로 바꾸고 「이미 저장을 요청한 초안입니다」를 보인다. 422 면 그 글을 아래 띠에 보이고 화면 값은 서버의 마지막 상태로 둔다.
  - 폭 900px 아래에서는 목록만(간트 칸 숨김).

- [ ] **Step 1: 실패하는 시험** (`testKit.ts` 에 예시 `Review` 한 벌 — 작업 6개, 뺌 1·시작 고정 1·지킬 수 없음 1)

```tsx
it('요약 띠에 완료 전→후와 수가 보인다', …)             // "2029-01-11", "작업 5/6", "지킬 수 없는 날짜 1"
it('체크를 끄면 PUT 에 removed 가 실린다', …)            // fetch body {"removed":["X"],…}
it('시작 칸에서 날짜를 못 박으면 PUT 에 start_pins', …)
it('못 박힌 칸의 [풀기]는 null 을 보낸다', …)
it('요청한 작업은 확인 띠를 거쳐야 빠진다', …)
it('고친 것만 을 켜면 바뀐 줄만 남는다', …); it('찾기', …); it('WBS 접기', …)
it('waiting 이면 입력이 꺼지고 「승인함에서 보기」가 있다', …)
it('PUT 409 면 읽기 전용으로 바뀐다', …)                 // Review Focus 2
it('저장 요청은 대화로 단추 글을 보낸다', …)             // useChat.send("초안(#7)을 이대로 저장 요청해 줘.")
// cards2.test.tsx
it('reviewable 초안 카드는 open 에서 두 단추', …); it('가져오기 카드(reviewable 없음)는 단추가 없다', …); it('saved 면 간트차트 열기', …)
```

- [ ] **Step 2~4:** 실패 확인 → 구현 → `npx vitest run src/programs/draft-review src/programs/chat src/os` PASS, `npm run lint`·`npm run typecheck` 0건.
- [ ] **Step 5: 커밋** — `feat(draft-review): 초안 검토 창(목록·요약·못 박기) · 결과 카드 단추`

### Task 10: 화면 — 검토 창의 간트

**Files:**
- Create: `frontend/src/programs/draft-review/ReviewGantt.tsx`, `ReviewGantt.test.tsx`
- Modify: `DraftReview.tsx`(오른쪽 칸), `review.css`

**Interfaces:**
- Consumes: `Review`(Task 9), `shared/gantt` 의 `makeScale`·`barRect`·`x`·`Header`·`TrackBar`·`Milestone`·`Ghost`·`GhostMilestone`·`Weekends`·`ROW_H`.
- Produces: `ReviewGantt({ rows, width }: { rows: VisibleRow[]; width: number })` — 목록과 같은 줄 순서·같은 줄 높이(목록 줄 높이를 `ROW_H` 에 맞춘다). 읽기 전용(끌기 없음).
  - 눈금: `makeScale(min(base_start, start), max(base_finish, finish), width)`.
  - 줄마다: 지금 막대(`critical` 이면 크리티컬 색) · 날짜가 바뀐 줄은 고치기 전 자리를 `Ghost`(점선) · 뺀 줄은 `Ghost` 만 · 마일스톤은 `Milestone`/`GhostMilestone` · 못 박은 날은 세로 표시(`data-pin="start|finish"`, 지킬 수 없으면 danger 색).
  - 범례는 창 바닥 왼쪽: 크리티컬 · 여유 있음 · 고치기 전·뺀 작업 · 못 박은 날.
  - 목록과 세로 스크롤을 같이 한다(한 스크롤 상자 안에 두 칸).

- [ ] **Step 1: 실패하는 시험**

```tsx
it('줄 수와 순서가 목록과 같다', …)                       // [data-row] 수 = 보이는 줄 수
it('바뀐 줄에 고치기 전 점선 막대가 있다', …)             // B 줄에 .gantt-ghost 1개
it('뺀 줄은 점선 막대만', …)
it('못 박은 날 표시의 x 는 scale 의 그 날짜 자리', …)     // data-pin="start" 의 x == x(scale, "2027-03-15")
it('지킬 수 없는 못 박기는 danger', …)
```

- [ ] **Step 2~4:** 실패 확인 → 구현 → `npx vitest run src/programs/draft-review` PASS, lint·typecheck 0건.
- [ ] **Step 5: 커밋** — `feat(draft-review): 검토 창 간트 — 고치기 전 점선·못 박은 날 표시`

### Task 11: 웹 묶음·FHD 확인·실제 Liner 한 번

**Files:**
- Modify: `backend/app/web/`(`scripts/build-web.sh` 결과), `backend/app/programs/devconsole/harness_live.py`(규칙 줄 2개: 「저장 단추 턴에서만 초안 저장 요청」「두 질문 없이 생성 거절」— 기존 `H-IMP-01` 과 같은 꼴, id `H-SAVE-01`·`H-ASK-01`)

- [ ] **Step 1:** `scripts/build-web.sh` → `backend/app/web` 갱신. `cd backend && .venv/bin/python -m pytest -q`(전체) PASS, `cd frontend && npx vitest run && npm run lint && npm run typecheck` PASS. basetemp 삭제.
- [ ] **Step 2: 격리 사본에서 띄우기** — 실서버가 아닌 임시 데이터 폴더(`<scratchpad>/review-data`, `python -m app.seed demo v3`)와 포트 8215·5605 로 이 브랜치를 띄운다(`CHRONOS_OUTREACH_WORKER=off`, 화면은 `CHRONOS_API_URL=http://127.0.0.1:8215`). LLM 연결은 PM 이 그 사본의 설정 화면에서 넣는다(키를 받거나 복사하지 않는다) — 연결이 없으면 Step 4 는 PM 에게 넘긴다.
- [ ] **Step 3: FHD 스크린샷**(1920×1080, playwright) — 초안을 `create_draft` 로 넣은 상태에서 ① 검토 창 처음 ② 작업 하나 빼고 시작 못 박기 하나 ③ 지킬 수 없는 종료 못 박기(아래 띠) ④ 작업 80개 초안에서 WBS 접기·찾기 ⑤ 결과 카드 두 단추 ⑥ 승인 상세의 「검토에서 고침」 줄. 넘침·잘림이 없는지 본다.
- [ ] **Step 4: 실제 Liner 한 번** — R&D 일정 생성 요청 → 두 질문 카드 → 답 → 초안 → 검토에서 하나 빼고 하나 못 박기 → 저장 요청 → 승인 → 「조건·규칙」 창에 못 박은 날이 보이고 간트 날짜가 맞는지. 결과를 PR 보고서에 적는다.
- [ ] **Step 5: 커밋** — `build(web): 초안 검토 화면 묶음 · 하네스 목록 H-SAVE-01·H-ASK-01`

### Task 12: [에이전트에게 맞춰 달라고 하기]

**Files:**
- Modify: `backend/app/tools/generate/run.py`(`RunIn.base_draft_id: int | None = None`), `backend/app/agent/generation.py`(`generate(..., base: ScheduleDraft | None = None)`), `backend/app/agent/prompts/system.md`, `frontend/src/programs/draft-review/DraftReview.tsx`
- Test: `backend/tests/agent/test_generation.py`, `backend/tests/agent/test_loop.py`, `DraftReview.test.tsx`

**Interfaces:**
- Consumes: `review_of`·`apply_review`(Task 2·3), `generate_refusal(exempt=…)`(Task 6 — `base_draft_id` 가 있으면 면제).
- Produces:
  - 화면 단추가 보내는 글: `초안(#{id})의 지킬 수 없는 날짜와 남은 위반을 맞춰 줘.` (status `open` 이고 `unmet > 0` 또는 `violations` 가 있을 때만 켜짐).
  - system.md: 그 글이 오면 `generate__run(base_draft_id=n, domain·level·request 는 그 초안 것)` 을 부른다.
  - `generate.run(base_draft_id)`: 그 초안(이 대화 것, 아직 `open`)에 검토 수정을 넣은 일정·조건을 바탕으로 **고침 회차만** 돈다 — WBS 를 새로 받지 않고(`self.wbs` = 초안 WBS, `self.draft` = 초안 작업, `drafted = True`), 조건 = 수정 뒤 조건, 첫 고침 글 = 그 일정의 점검 위반. 검토에서 뺀 작업은 고침 프롬프트에 「다시 넣지 않는다」 목록으로 준다. 끝나면 새 초안 줄(수정이 이미 녹아 있으므로 `edits` 는 비고 `required` 는 이어받는다)을 만들고 결과 카드(`reviewable`)를 낸다.
  - 검토 창: 대화 턴이 끝났을 때 이 대화에 더 새로운 초안이 있으면(결과 카드의 `draft_id`) 「새 초안이 만들어졌습니다 — 새 초안 보기」 띠를 보이고 누르면 창 인자를 새 id 로 바꾼다.

- [ ] **Step 1: 실패하는 시험**

```python
async def test_base_draft_runs_repair_only(...):      # LLM 호출 1번(고침), WBS 요청 없음, 새 draft_id != 옛 것
async def test_base_draft_keeps_review_removals(...): # 뺀 작업이 새 초안에 없음, 고침 글에 "다시 넣지 않는다"
async def test_base_draft_from_other_chat_is_refused(...)
def test_fit_request_turn_is_exempt_from_must_questions(...)   # Review Focus 5
```
```tsx
it('지킬 수 없는 날짜가 있을 때만 [에이전트에게 맞춰 달라고 하기]가 켜진다', …)
it('누르면 정해진 글을 대화로 보낸다', …)
```

- [ ] **Step 2~4:** 실패 확인 → 구현 → 백엔드 `tests/agent -q`·화면 `src/programs/draft-review` PASS. `scripts/build-web.sh` 다시.
- [ ] **Step 5: 커밋** — `feat(draft-review): 에이전트에게 맞춰 달라고 하기 — 초안을 바탕으로 고침 회차만`

### Task 13: 마무리 — PR 보고서·업데이트 내역

- [ ] **Step 1:** 전체 시험·린트·타입 검사 다시(Task 11 Step 1 과 같은 명령). 결과 줄을 그대로 보고서에 붙인다.
- [ ] **Step 2:** `git diff main...HEAD > ~/reports/pr_<YYYYMMDD_HHMM>.diff`, `git log --oneline main..HEAD > ~/reports/pr_<…>_commits.txt`, `~/reports/pr_<…>.md`(요약 · diff 경로 · 영향 — 바뀐 함수의 호출처를 grep 출력으로 · 시험 로그 · 검토 요청과 불확실한 점: 스킬 다시 돌리기가 초안에서 멈추는 것, 두 질문이 생성마다 뜨는 것).
- [ ] **Step 3:** `deploy/updates.jsonl` 에 한 줄(새 기능: 두 질문 · 초안 검토 창 · 저장 요청 단추 / 주의: 생성 뒤 자동으로 승인함에 가지 않음)은 **배포할 때** 붙인다 — 실서버·심사 서버 배포와 푸시는 PM 확인 뒤.
- [ ] **Step 4: 커밋** — 남은 문서 변경이 있으면 `docs: …`.
