# 외부 일정 가져오기 — 양식 불문(엑셀·사진·PDF) Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** 양식이 제각각인 엑셀·CSV 와 공정표 사진·PDF 를 「이렇게 읽었습니다」 확인 뒤 일정 초안으로 가져오고, 원본 날짜를 지킨 채 LLM 의 선후 관계·빠진 작업 제안을 「초안 검토」 창에서 고르게 한다.

**Architecture:** 표 파일은 LLM 이 「표 읽는 법」(`Layout`)만 정하고 코드가 값을 읽는다. 사진·PDF 는 LLM 이 행을 옮겨 적고 코드가 검사한다. 둘 다 `ImportedRows` 로 모여 기존 생성 루프의 `fixed` 길을 탄다. 달력이 필요한 셈(날짜에서 기간·주 눈금·시작 고정)은 분야가 정해지는 가져오기 때 `settle` 이 한다. 확인 카드에 보인 읽기는 `import_readings` 표에 두고 가져올 때 그대로 쓴다. 제안은 초안의 `review_json.proposals` 에 두고 `apply_review` 가 넣는다.

**Tech Stack:** FastAPI · SQLAlchemy/SQLite · pydantic v2 · openpyxl · pypdf · pytest / React 19 · TypeScript · zustand · vitest. 새 의존성 없음.

**Spec:** `docs/superpowers/specs/2026-11-30-import-any-design.md` (바탕: `docs/superpowers/specs/2026-11-29-draft-review-design.md`). 실행하는 사람은 이 계획과 함께 읽는다.

## Global Constraints

- 브랜치 `feature/import-any`. main 에서 일하지 않는다. 푸시·main 병합·실서버 배포는 PM 확인 뒤(저장소 공개 상태).
- 표 파일(csv·tsv·xlsx)의 날짜·기간·선행 값은 코드가 파일에서 읽은 것만 쓴다. LLM 이 낸 날짜는 쓰지 않는다 — 하나뿐인 예외는 눈금이 날짜 칸이 아닌 간트의 `anchor_date`(첫 눈금 칸의 첫날)이고, 그것으로 정한 날짜의 행은 「판독」으로 표시한다. 사진·PDF 에서 LLM 이 읽은 값은 코드 검사를 거쳐 출처 「판독」으로만 쓴다. 제안의 간격(lag)·날짜·여유·조건 통과는 코드가 계산한다.
- 표 파일의 LLM 호출 수를 늘리지 않는다: 확인은 지금처럼 2번(공정표 판단 + 열 대응), 확인한 읽기로 가져올 때는 다시 판단하지 않는다. 더해지는 호출은 가져온 뒤 「제안」 한 번(작업 300개 초과면 묶음 수만큼)뿐이다.
- 지금 되는 「첫 줄 머리 표」는 같은 값으로 읽힌다(`Layout()` 기본값 = 지금 동작). 한도는 그대로: 2,000행 · 액티비티 400(`MAX_ACTIVITIES`) · 빈 칸 150행(`BLANK_LIMIT`).
- 읽지 못한 칸·줄을 말없이 버리지 않는다: 그 칸만 비우고 알림(`notes`)·건너뛴 줄(`skipped`)에 남긴다.
- 검토 계산(`apply_review`·검토 API)은 LLM 을 부르지 않는다.
- 새 의존성 없음(옛 xls·스캔 PDF·PDF 쪽을 그림으로 바꾸기는 하지 않는다).
- 실서버 포트 8210·5600·6333·8220 과 `~/projects/chronos/data` 는 건드리지 않는다. 시험은 pytest 임시 DB 로만. `.env` 를 읽지 않는다.
- 백엔드 시험: `cd backend && .venv/bin/python -m pytest <경로> -q` (`-n`·`timeout` 없음). 시험 뒤 pytest basetemp 를 지운다. 화면 시험: `cd frontend && npx vitest run <파일>`, `npx eslint src/<경로>`, `npm run typecheck`. 린트는 `npm run lint` 로 보지 않는다 — git 이 무시하는 `frontend/.sop-pw.mjs` 때문에 오류 6건이 늘 난다.
- 백엔드 전체 시험은 약 22분이다 — 작업마다는 자기 경로만 돌리고 전체는 Task 12 에서만 돌린다.
- 기준선(main)에서 이미 실패하는 백엔드 시험 3건은 이 브랜치의 것이 아니다(고치지 않는다): `tests/e2e/test_outreach_flow.py::test_contacts_outreach_flow` · `tests/outreach/text/test_responder_rules.py::test_enqueue_answers_while_the_worker_runs_and_leaves_nothing_running` · `tests/programs/test_outreach_batches_api.py::test_server_dying_mid_batch_leaves_the_rest_as_drafts_and_a_retry_sends_nothing`.
- Playwright e2e 는 기준선에서도 devconsole-points·contacts 가 실패하고, 한 서버에서 이어 돌리면 연쇄 실패가 난다 — 돌린다면 새로 깨진 것만 가려 본다.
- 화면 글·오류 글·주석은 한국어, 기존 낱말(작업=액티비티, 못 박기, 저장 요청, 판독, 제안)을 따른다. 화면 검수 4항목: 넘침 없음 · 긴 목록은 분류+찾기 · 기계 출력은 묶어 보기 · FHD(1920×1080) 스크린샷.
- 커밋은 자기 경로만 `git add <경로>`. stash·reset·checkout --·restore·clean·force-push 금지. 저장소 파일에 개인정보·키를 넣지 않는다. 시험 파일은 모두 가상 자료(5층 사무동 신축 · 가상건설).
- spec 과 다르게 정한 곳(이 계획이 바로잡고, Task 13 에서 spec 에 한 줄씩 적는다):
  ① 달력은 가져올 때(분야가 정해질 때)만 알므로 날짜에서 기간 세기·주/월 눈금 맞추기·시작 고정은 확인이 아니라 가져오기 때 한다.
  ② FS 로 이으면 간격이 음수가 되는 선후 관계 제안은 버리지 않고 코드가 SS + 시작 차이(근무일)로 바꿔 넣는다(겹쳐 진행하는 작업). SS 로도 음수이거나 `MAX_LAG` 를 넘으면 버리고 그 수를 알린다(PM 결정).
  ③ 날짜가 있는 작업은 선행 열이 없어도 선행을 추정하지 않는다(추정한 선행이 원본 날짜를 옮기므로 — 「선행 없음 + 시작 고정」, 선후는 제안이 맡는다).
  ④ 선후 관계 제안은 에이전트가 시작일을 약속(`start_constraint`)으로 판단한 파일에도 만든다. 받아들인 관계는 「이 날 시작」 고정(선행이 없어 코드가 건 것)만 풀고, 약속으로 건 SNET 은 풀지 않는다(PM 결정).
  ⑤ 검토 목록에는 기간 칸이 없으므로 「판독」은 줄의 칩 하나로 보이고 title 에 읽은 값(기간·시작·종료)을 적는다.
  ⑥ 눈금이 날짜 칸이 아닌 간트(「3월」+「1주」 두 줄 머리 · 「W1 W2」 · 「1월 2월」)도 가져온다: LLM 이 머리글·제목의 연·월로 `timeline.anchor_date` 를 판단하고 코드가 칸마다 단위만큼 더한다. 연도가 파일에 없으면 질문 카드로 시작 연·월을 묻는다. 그 날짜의 행은 「판독」이다(spec 「내가 정한 것」 4 를 넓힘 — PM 결정).
  ⑦ 저장 요청의 승인 요약에 「제안한 선후 관계 n개 포함 · 빠진 작업 제안 m개 포함」 한 줄을 넣는다(검토 창을 열지 않고 저장해도 켜진 제안이 들어가므로 — PM 결정).

## Review Focus

1. LLM 의 양식 답이 깨지거나 엉뚱한 줄을 가리킨다(머리줄이 빈 줄 · `data_start` 가 머리줄보다 앞 · 없는 열 글자) → 오류가 아니라 첫 줄 머리로 한 번 읽고 그 사실을 카드에 알린다 → Task 2·4.
2. 묶음 제목 줄 판정이 모든 줄을 묶음으로 만든다(기간·날짜 열이 하나도 없는 표에 `group_rows` true) → 작업 0개가 되지 않고 판정을 무시한다 → Task 3.
3. 막대 색칠 간트인데 눈금이 날짜가 아닌 글이고 연도가 파일 어디에도 없다 → 지어내지 않고 질문 카드로 시작 연·월을 묻고, 답이 없으면 날짜 없이 가져온다. 색이 조건부 서식이거나 파일이 커서 색을 못 읽을 때도 실패가 아니라 날짜 없이 가져오고 까닭을 알린다 → Task 1·2·7.
4. 판독 답이 150행을 넘거나 길이 제한에 잘렸거나 PDF 가 스캔본이다 → 앞부분만 말없이 가져오지 않고 안내 글로 멈춘다 → Task 6.
5. 가져오기 단추 턴에 모델이 `reading_id` 를 빼거나 다른 대화·다른 파일의 것을 넣는다 → 카드 값으로 채우고, 맞지 않는 읽기는 거절한다(다시 판독해 카드와 다른 값이 들어가지 않게) → Task 7.

---

## 파일 구조

| 파일 | 맡는 일 |
|---|---|
| `backend/tests/fixtures/import/`(새: `make.py`·xlsx 넷·`photo_schedule.png`), `backend/tests/import_files.py`(새) | 시험 파일 다섯과 그 파일의 정답 양식·열 대응 |
| `backend/app/files/schedule_import.py` | `Grid`·`read_grid`, `Layout`·`table_from`·`grid_text`, 값의 꼴, `convert`(칸만 비움), `settle`·`date_diffs` |
| `backend/app/files/schedule_reading.py`(새), `prompts/import_read.md`(새) | 사진·PDF 판독과 코드 검사 |
| `backend/app/store/tables.py`·`import_readings.py`(새) | 확인한 읽기 저장 |
| `backend/app/tools/generate/import_schedule.py`, `prompts/import_detect.md` | 도구 흐름: 확인(양식 판단 포함) → 가져오기 → 결과 카드에서 멈춤 → 제안 |
| `backend/app/agent/loop.py`·`gates.py`·`generation.py`, `prompts/system.md`, `tools/generate/run.py` | 단추 턴 인자, 사진 한 장, 초안에 출처 싣기, 가져온 초안은 맞춤 거절 |
| `backend/app/agent/import_proposals.py`(새), `prompts/import_propose.md`(새) | 제안 LLM 호출, 간격 계산, 버리기 |
| `backend/app/agent/review.py`, `store/drafts.py`, `programs/drafts/`, `tools/out/submit_change.py` | 제안 모양, `apply_review` 가 제안을 넣기, 검토 API |
| `frontend/src/programs/chat/cards/ScheduleFileCard.tsx`·`ResultCard.tsx`, `shared/draftReview.ts` | 확인 카드 두 꼴, 결과 카드 알림, 타입 |
| `frontend/src/programs/draft-review/`(`ProposalStrip.tsx` 새, `DraftReview.tsx`·`ReviewList.tsx`·`ReviewGantt.tsx`·`useReview.ts`) | 「판독」·「제안」 칩, 「제안」 띠, 관계선, 맞춤 단추 끔 |

---

### Task 1: 시험 파일 다섯 · 격자 읽기(`read_grid`)

**Files:**
- Create: `backend/tests/fixtures/import/make.py`, 그 결과 `titled.xlsx`·`two_row_header.xlsx`·`gantt_bars.xlsx`·`p6_export.xlsx`·`photo_schedule.png`, `backend/tests/import_files.py`
- Modify: `backend/app/files/schedule_import.py`
- Test: `backend/tests/files/test_import_grid.py`

**Interfaces:**
- Produces (시험 파일 — `make.py` 가 openpyxl 로 만든다. 다시 만들기: `cd backend && .venv/bin/python tests/fixtures/import/make.py`. 날짜는 손으로 적지 않고 `make.py` 가 `resolve_pack("construction").default_calendar`(주 6일·KR 공휴일)로 `core.cpm.compute` 를 돌려 얻은 값을 쓴다 — 그래서 「가져온 직후 날짜 = 원본」이 성립한다. 착공 2027-03-02):
  - ① `titled.xlsx` 시트 「공정표」: A1 「5층 사무동 신축공사 공정표」(A1:F1 병합) · A2 「작성: 가상건설 공무팀」 · 3행 빈 줄 · 4행 머리 `번호, 작업명, 기간(일), 시작일, 종료일, 선행` · 5~12행 작업 8개(번호 1~8, 날짜는 날짜 칸, 1·2·5번은 선행 없음, 나머지는 「1」「2, 3 SS+2」 꼴) · 13행 A 「※ 우천 시 순연」(B 빈 칸).
  - ② `two_row_header.xlsx`: 머리 두 줄 — A1:A2 「ID」, B1:B2 「작업명」, C1:D1 「계획」 아래 C2 「시작」·D2 「종료」. 3행 「1. 토목」(B 만) · 4~6행 작업 · 7행 「2. 골조」 · 8~10행 작업(모두 6개). 날짜는 글 `03/02/2027`(월/일/연). 기간·선행 열 없음.
  - ③ `gantt_bars.xlsx`(월 + 주 두 줄 머리 — 눈금이 날짜 칸이 아닌 꼴): 1행 제목 「2027년 5층 사무동 신축공사 공정표」(병합) · 머리 2~3행 — A2:A3 「번호」, B2:B3 「작업명」, C2:F2 「3월」·G2:J2 「4월」·K2:N2 「5월」(병합), 3행 C~N 은 「1주」~「4주」 되풀이 · 4~9행 작업 6개, 행마다 이어진 2~4칸을 solid 색으로 칠함(4행은 C~E). 8행은 색 없음(날짜 없는 작업 — 가져올 때 추정 한 줄이 필요하다), 9행의 한 칸은 흰색(FFFFFF) 채움. 칠한 칸은 「2027-03-01 부터 칸마다 7일」로 센 주에 맞춘다.
  - ④ `p6_export.xlsx`: 1행 머리 `Activity ID, Activity Name, Original Duration, Start, Finish, Predecessors, WBS Code` · 작업 8개(A1000~A1070) · 기간 「5d」 · 날짜 글 `02/03/2027`(일/월/연) · 선행 「A1000FS」「A1010SS+2d; A1020」 · WBS 「1.1」「1.2」.
  - ⑤ `photo_schedule.png`: 작은 PNG(자리만 — `tests/fixtures/files/make.py` 의 `png()` 처럼 struct·zlib 로 만든다). 시험은 대본 LLM 을 쓰므로 그림 내용을 코드가 읽지 않는다. 진짜 그림은 Task 12 에서 바꾼다.
- Produces (`tests/import_files.py`): `FIXTURES: Path`, `put_fixture(session, name: str) -> int`(파일 한 줄 + 원본을 넣는다 — `tests/tools/test_import_tool.py` 의 `put` 과 같은 방법, kind 는 xlsx `sheet`·png `image`).
- Produces (`schedule_import.py`):

```python
FULL_LOAD_LIMIT = extract.MAX_XML_BYTES          # 시트 XML 합이 이보다 크면 병합·색을 읽지 않는다
BIG_NO_STYLE = "파일이 커서 병합 칸·칸 색은 읽지 못했습니다."
CF_NOTE = "조건부 서식으로 칠한 색은 읽지 못합니다."

@dataclass(frozen=True)
class Grid:
    file_id: int; name: str; sheet: str | None; sheets: list[str]
    lines: list[tuple[int, list[str]]]                      # (파일 행 번호, 칸 글) — 빈 줄은 뺀다. read_table 이 읽던 것과 같다(첫 줄 포함)
    merges: tuple[tuple[int, int, int, int], ...] = ()      # (첫 행, 첫 열, 끝 행, 끝 열) 1부터
    fills: dict[int, tuple[int, ...]] = field(default_factory=dict)   # 행 번호 → 색칠된 열 번호(1부터, 오름차순)
    notes: tuple[str, ...] = ()

def read_grid(session: Session, file_id: int, sheet: str | None) -> Grid   # 오류 글·한도는 read_table 과 같다
def col_letter(n: int) -> str            # 1 → "A", 27 → "AA"
def col_number(letter: str) -> int | None
```

  - xlsx: 시트 XML 크기 합이 `FULL_LOAD_LIMIT` 이하면 `load_workbook(f, data_only=True)`(read_only 아님)로 열어 `ws.merged_cells.ranges`·칸 채움을 읽는다. 넘으면 지금처럼 read_only 로 값만 읽고 `notes` 에 `BIG_NO_STYLE`.
  - 색칠 = `fill.fill_type == "solid"` 이고 앞색이 흰색(rgb 끝 6자리 `FFFFFF`)·무색(`00000000`)이 아닌 칸. 테마·색인 색은 색칠로 본다. 시트에 조건부 서식 규칙이 있으면 `notes` 에 `CF_NOTE`.
  - csv·tsv: `merges=()`, `fills={}`.
  - `read_table` 은 `read_grid` 의 `lines` 로 지금과 같은 `Table` 을 만든다(동작 그대로).

- [ ] **Step 1: 시험 파일 만들기** — `make.py` 와 `import_files.py` 를 쓰고 한 번 돌려 다섯 파일을 만든다.
- [ ] **Step 2: 실패하는 시험**

```python
def test_lines_keep_file_row_numbers(session, admin_user):     # ① — 3행(빈 줄)이 빠지고 번호는 파일 그대로
    g = read_grid(session, put_fixture(session, "titled.xlsx"), None)
    assert [n for n, _ in g.lines][:4] == [1, 2, 4, 5] and g.lines[2][1][:2] == ["번호", "작업명"]
def test_merges(session, admin_user):                           # ② — (1,1,2,1) 과 (1,3,1,4) 가 있다
def test_fills_are_coloured_columns_only(session, admin_user):  # ③ — fills[4] == (3, 4, 5), 8 not in fills, 흰색 칸의 열은 fills[9] 에 없다
def test_csv_has_no_merges_or_fills(session, admin_user): ...
def test_big_workbook_reads_values_without_styles(session, admin_user, monkeypatch):   # Review Focus 3
    monkeypatch.setattr(schedule_import, "FULL_LOAD_LIMIT", 0)
    g = read_grid(...); assert g.merges == () and g.fills == {} and BIG_NO_STYLE in g.notes and g.lines == 평소의 lines
def test_conditional_format_is_noted(session, admin_user): ...  # 시험 안에서 만든 xlsx — CF_NOTE in g.notes
def test_col_letters(): assert (col_letter(28), col_number("AB"), col_number("a1")) == ("AB", 28, None)
```

- [ ] **Step 3: 실패 확인** — `pytest tests/files/test_import_grid.py -q` → import 오류.
- [ ] **Step 4: 구현** — 위 Interfaces 대로.
- [ ] **Step 5: 통과 확인** — 위 파일 PASS, `pytest tests/files/test_schedule_import.py tests/tools/test_import_tool.py -q` 그대로 PASS.
- [ ] **Step 6: 커밋** — `feat(import): 시험 파일 다섯 · 격자 읽기(병합 칸·칸 색)`

구현 모델: opus

### Task 2: 표 읽는 법 `Layout` → `Table`, LLM 에 줄 격자 글

**Files:**
- Modify: `backend/app/files/schedule_import.py`, `backend/tests/import_files.py`(`LAYOUTS`)
- Test: `backend/tests/files/test_import_layout.py`

**Interfaces:**
- Consumes: `Grid`·`col_number`·`col_letter`(Task 1).
- Produces:

```python
GRID_ROWS, GRID_COLS, GRID_CELL = 40, 30, 30
TICKS_UNREAD = "눈금의 날짜를 알 수 없어 날짜 없이 가져옵니다."
NO_COLOURS = "칸 색을 읽지 못해 날짜 없이 가져옵니다."
ANCHOR_NOTE = "눈금이 날짜 칸이 아니어서 머리글에서 판단한 시작일({}) 기준으로 날짜를 정했습니다(판독)."

class Timeline(BaseModel):        # extra="ignore"
    first_col: str; last_col: str; date_row: int; unit: Literal["day", "week", "month"]
    anchor_date: date | None = None   # 눈금이 날짜 칸이 아닐 때만: 첫 눈금 칸(first_col)의 첫날. 날짜 칸이면 null
class Layout(BaseModel):          # extra="ignore"
    sheet: str | None = None                 # 공정표가 있는 시트(지금 보인 시트면 null)
    header_rows: list[int] = [1]
    data_start: int = 2
    skip_if_blank_col: str | None = None     # 열 글자 — 이 열이 빈 줄은 건너뛴다
    group_rows: bool = False                 # 이름만 있고 기간·날짜가 빈 줄은 묶음 제목(WBS)
    timeline: Timeline | None = None
    duration_unit: Literal["day", "week", "month"] = "day"
    date_order: Literal["ymd", "mdy", "dmy"] = "ymd"
    pred_style: Literal["spaced", "attached"] = "spaced"     # "A1 SS+2" / "A1SS+2d"
FIRST_ROW = Layout()                         # 지금 동작(첫 줄 머리)

def layout_from(parsed: object, grid: Grid) -> Layout | None     # 쓸 수 없는 답이면 None
def table_from(grid: Grid, layout: Layout) -> Table
def grid_text(grid: Grid) -> str
# Table 에 더하는 칸(모두 기본값이 있어 지금 만드는 곳은 그대로다):
#   layout: Layout = FIRST_ROW
#   spans: dict[int, tuple[date | None, date | None]] | None = None   # 눈금에서 읽은 (시작, 끝 칸의 기간 끝 날). None = 눈금 길을 쓰지 않음
#   span_unit: Literal["day", "week", "month"] | None = None
#   span_read_by: Literal["file", "llm"] = "file"                     # "llm" = 눈금 날짜를 anchor_date 에서 세었다
#   needs_anchor: bool = False                                        # 색은 있는데 눈금이 날짜가 아니고 anchor_date 도 없다(도구가 묻는다 — Task 7)
#   skipped: tuple[tuple[str, int], ...] = ()                         # (까닭, 줄 수)
#   notes: tuple[str, ...] = ()
```

- `layout_from` 이 None 을 내는 답: 모양이 틀림 · `header_rows` 가 비었거나 3줄 초과·오름차순 아님·1 미만·격자에 없는 줄(빈 줄) · `data_start <= max(header_rows)` · 열 글자가 `[A-Z]{1,3}` 가 아니거나 격자 폭 밖 · timeline 의 `first_col > last_col` 또는 `date_row` 가 1 미만이거나 `data_start` 이상. `anchor_date` 가 날짜 꼴이 아니거나 1900~2199 밖이면 양식 전체가 아니라 그 칸만 null 로 본다. `sheet` 는 여기서 보지 않는다(Task 4).
- `table_from`:
  - 머리: 열마다 머리줄들의 글을 위에서 아래로 잇는다(빈 것·바로 위와 같은 것은 뺀다, 사이는 빈칸 하나). 그 뒤 지금의 `_header`(빈 머리 「열 n」, 겹치면 「이름 (n열)」). `FIRST_ROW` 면 지금의 `read_table` 결과와 같다.
  - 병합 칸: 머리줄에서는 병합 범위 전체에 왼쪽 위 값을 넣는다. 자료 줄에서는 한 열짜리 세로 병합만 채운다(가로로 병합한 묶음 제목 줄이 기간·날짜 칸까지 채워지지 않게).
  - 자료: `data_start` 부터 끝까지. `skip_if_blank_col` 열이 빈 줄은 빼고 `skipped` 에 `(f"건너뛸 줄({열}열이 빔)", n)`.
  - 눈금(`timeline`): 눈금 날짜 = `date_row` 의 `first_col~last_col` 칸을 `day(글, layout.date_order)` 로 읽은 것(Task 3 전에는 `day(글)`). 줄의 (시작, 끝) = 그 범위 안 색칠된 첫 열의 눈금 날짜, 끝 열 눈금의 기간 끝(day 는 그 날, week 는 +6일, month 는 그 달 말일). 색 없는 줄은 `(None, None)`. 첫·끝 열의 눈금을 읽지 못한 줄도 `(None, None)` 이고 `notes` 에 `f"눈금 날짜를 읽지 못한 작업 {n}개는 날짜 없이 가져옵니다."` 한 줄. `grid.fills` 가 비었으면 `spans=None` + `NO_COLOURS`. 읽힌 눈금이 하나도 없으면(날짜 칸이 아닌 눈금): `anchor_date` 가 있으면 k번째 눈금 칸(0부터)의 날짜를 코드가 센다 — day 는 anchor + k일, week 는 anchor + 7k일, month 는 anchor 의 달에서 k달 뒤 1일 — 그리고 `span_read_by="llm"`, `notes` 에 `ANCHOR_NOTE.format(anchor_date)`. `anchor_date` 도 없으면 `spans=None`·`needs_anchor=True` + `TICKS_UNREAD`. 눈금이 날짜 칸으로 읽히면 `anchor_date` 는 쓰지 않는다(파일 값이 앞선다). 눈금 열들은 `header`·`rows` 에서 뺀다. `notes` 는 `grid.notes` 를 이어받는다.
- `grid_text` 꼴(판단 없이 값 그대로):

```
파일: 공정표.xlsx · 시트: 공정표 (모든 시트: 공정표, 메모)          ← csv 는 「파일: 이름」만
전체 13줄 · 열 A~F · 앞 40줄(빈 줄 포함, 칸은 30자까지):
   | A | B | C | D | E | F
 1 | 5층 사무동 신축공사 공정표
 2 | 작성: 가상건설 공무팀
 3 |
 4 | 번호 | 작업명 | 기간(일) | 시작일 | 종료일 | 선행
병합: A1:F1                                                        ← 없으면 이 줄 없음
색칠(행: 열 범위): 3: C~E · 4: E~H                                 ← 색이 있는 시트만, 앞 40줄, 떨어진 구간은 쉼표
```

  30열을 넘는 줄은 30열까지만 쓰고 끝에 ` … (+{k}칸, 끝 열 {글자}, 끝 값 {값})`.

- [ ] **Step 1: 실패하는 시험** — `import_files.LAYOUTS` 에 네 파일의 정답 양식을 둔다: `titled` = `Layout(header_rows=[4], data_start=5, skip_if_blank_col="B")`, `two_row_header` = `Layout(header_rows=[1, 2], data_start=3, group_rows=True, date_order="mdy")`, `gantt_bars` = `Layout(header_rows=[2, 3], data_start=4, timeline=Timeline(first_col="C", last_col="N", date_row=3, unit="week", anchor_date=date(2027, 3, 1)))`, `p6_export` = `Layout(date_order="dmy", pred_style="attached")`.

```python
def test_first_row_layout_is_todays_table(session, admin_user):          # csv·plan.xlsx — table_from(grid, FIRST_ROW) 의 header·rows == read_table 의 것
def test_title_rows_header_and_skip(session, admin_user):                # ①
    t = table_from(grid, LAYOUTS["titled"])
    assert t.header == ["번호", "작업명", "기간(일)", "시작일", "종료일", "선행"] and len(t.rows) == 8
    assert t.skipped == (("건너뛸 줄(B열이 빔)", 1),)
def test_two_header_rows_join_merged_cells(session, admin_user):         # ② header == ["ID", "작업명", "계획 시작", "계획 종료"]
def test_vertical_merge_in_data_is_filled_but_horizontal_is_not(...): ...
def test_month_week_header_is_counted_from_the_anchor(session, admin_user):   # ③ — 눈금이 글, anchor 2027-03-01
    assert t.header == ["번호", "작업명"] and (t.span_unit, t.span_read_by, t.needs_anchor) == ("week", "llm", False)
    assert t.spans[4] == (date(2027, 3, 1), date(2027, 3, 21)) and t.spans[8] == (None, None)   # 3주 칠한 줄 · 색 없는 줄
    assert ANCHOR_NOTE.format("2027-03-01") in t.notes
def test_real_date_ticks_are_read_from_the_file(...):                    # 시험 안에서 만든 xlsx(눈금이 날짜 칸) — span_read_by "file", anchor_date 를 줘도 파일 값
def test_month_unit_from_anchor_and_month_end(...): ...                  # 「1월 2월 3월」+ anchor 2027-01-01 → 2월 칸 하나 = (2.1, 2.28)
def test_text_ticks_without_anchor_need_an_answer(...):                  # anchor None → spans is None, needs_anchor True, TICKS_UNREAD in notes (Review Focus 3)
def test_bad_anchor_is_only_that_field(...):                             # anchor_date "2027-13" → layout_from 은 Layout 을 내고 anchor_date None
def test_no_colours_drop_the_timeline(...):                              # fills {} → NO_COLOURS
@pytest.mark.parametrize("bad", [{"header_rows": []}, {"header_rows": [3]}, {"header_rows": [4], "data_start": 4},
                                 {"header_rows": [1, 2, 4, 5]}, {"skip_if_blank_col": "ZZZ"}, {"header_rows": "4"},
                                 {"timeline": {"first_col": "N", "last_col": "C", "date_row": 2, "unit": "week"}}])
def test_unusable_layout_is_none(bad, ...): assert layout_from(bad, grid) is None            # Review Focus 1 (①: 3행은 빈 줄)
def test_layout_ignores_unknown_keys(...): ...
def test_grid_text_shape(session, admin_user):                           # ① — " 4 | 번호 | 작업명 | 기간(일) | 시작일 | 종료일 | 선행" in text, "병합: A1:F1" in text, " 3 |" 줄 있음
def test_grid_text_shows_colour_runs_and_cuts_at_40_rows_and_30_cols(...): ...
```

- [ ] **Step 2~4:** 실패 확인 → 구현 → `pytest tests/files -q` PASS.
- [ ] **Step 5: 커밋** — `feat(import): 표 읽는 법(Layout) — 머리 여러 줄·병합·건너뛰기·색칠 눈금 → 날짜`

구현 모델: opus

### Task 3: 값의 꼴 · 못 읽는 칸은 그 칸만 비움 · 묶음 줄 → WBS

**Files:**
- Modify: `backend/app/files/schedule_import.py`, `backend/tests/import_files.py`(`PLANS` — 네 파일의 열 대응 `Plan`)
- Test: `backend/tests/files/test_schedule_import.py`(고침·추가), `backend/tests/tools/test_import_tool.py`(고침)

**Interfaces:**
- Consumes: `Table.layout`·`spans`·`span_unit`·`skipped`·`notes`(Task 2).
- Produces:

```python
def duration(text: str, unit: Literal["day", "week", "month"] = "day") -> int     # 그 단위의 정수. 못 읽으면 ValueError
def day(text: str, order: Literal["ymd", "mdy", "dmy"] = "ymd") -> date
def predecessors(text: str, ids: set[str], style: Literal["spaced", "attached"] = "spaced") -> list[dict]
def method_of(table: Table) -> str        # "표에서 읽음 · 머리줄 4행" / "… 머리줄 1~2행" + 눈금 길이면 " · 막대 색칠 간트"
# ImportedRow 에 더함: read_by: Literal["file", "llm"] = "file"
# ImportedRows 에 더함(기본값): notes: tuple[str, ...] = (), skipped: tuple[tuple[str, int], ...] = (),
#   duration_unit: Literal["day", "week", "month"] = "day", span_unit: Literal["day", "week", "month"] | None = None, method: str = ""
```

- 꼴: 기간 뒷말 — day `일|근무일|d|day(s)`, week `주|주일|w|wk(s)|week(s)`, month `개월|달|월|m|mon(s)|month(s)`(숫자는 지금처럼 ASCII 정수). 날짜 — `ymd` 는 지금 그대로, `mdy`·`dmy` 는 `1~2자리 [-./] 1~2자리 [-./] 4자리`. 두 자리 연도는 읽지 않는다. 선행 `attached` — 쉼표·쌍반점으로 나누고, 조각이 통째로 id 면 FS 0, 아니면 `(.+?)(FS|SS|FF|SF)([+-]\d+)?(d|일|days?)?` 로 읽되 앞부분이 id 여야 한다.
- `convert(table, p)` 는 `table.layout` 의 꼴로 읽고, 못 읽는 칸은 **그 칸만 비운다**(기간 → None, 선행 → `()`, 날짜 → None). `notes` 에 `f"{n}행 {칸 이름} '{글}' — 읽지 못해 비웠습니다"`(선행은 `f"{n}행 선행: {까닭} — 비웠습니다"`). 종료 < 시작이면 종료만 비우고 `f"{n}행 종료일이 시작일보다 앞서 종료일을 비웠습니다"`. 그대로 `ImportProblem` 인 것: 이름 열 없음 · 행 0 · `MAX_ACTIVITIES` 초과 · ID 겹침 · 고리 · 빈 칸 150 초과.
- 날짜: 대응한 시작·종료 열의 칸이 있으면 그 값, 없으면 `table.spans` 의 값. `table.span_read_by == "llm"` 인 눈금에서 날짜를 얻은 행은 `read_by="llm"`(판독)이다.
- 묶음 줄: `layout.group_rows` 이고 `p.wbs_col` 이 없고 (기간·시작·종료 열 가운데 하나라도 대응됐거나 `table.spans` 가 있을 때) — 이름은 있고 그 칸들과 선행 칸이 모두 비고 색칠도 없는 줄은 작업이 아니라 묶음 제목이다. 뒤따르는 줄의 `wbs` 는 `G{k}`(k 는 묶음 차례), WBS 마디는 `{code: "G{k}", name: 제목 60자까지, parent: None}`, 첫 묶음 앞의 줄은 `ROOT`. `skipped` 에 `("묶음 제목 줄 — WBS 이름으로 씀", n)`. 그렇게 하면 작업이 0개가 되는 표에서는 판정을 쓰지 않고 `notes` 에 `"묶음 제목 줄을 가려낼 수 없어 모든 줄을 작업으로 읽었습니다."`
- ID·이름이 둘 다 빈 줄은 지금처럼 빼되 `skipped` 에 `("이름·ID 가 없는 줄", n)`.
- `convert` 가 `table.skipped`·`table.notes` 를 앞에 잇고, `duration_unit`·`span_unit`·`method=method_of(table)` 를 싣는다. 기간 값은 아직 그 단위의 수다(근무일로 바꾸는 것은 Task 5 `settle`).

- [ ] **Step 1: 실패하는 시험**

```python
@pytest.mark.parametrize("text, unit, n", [("3주", "week", 3), ("2 weeks", "week", 2), ("2개월", "month", 2), ("5d", "day", 5), ("4", "week", 4)])
def test_duration_units(text, unit, n): assert duration(text, unit) == n
def test_duration_unit_mismatch(): pytest.raises(ValueError, duration, "2주", "day")
def test_date_orders():
    assert day("03/02/2027", "mdy") == date(2027, 3, 2) and day("03/02/2027", "dmy") == date(2027, 2, 3)
    pytest.raises(ValueError, day, "03/02/27", "mdy")
def test_attached_predecessors():
    ids = {"A1000", "A1010", "A1020", "PROFS"}
    assert predecessors("A1010SS+2d; A1020, PROFS", ids, "attached") == [
        {"pred": "A1010", "type": "SS", "lag": 2}, {"pred": "A1020", "type": "FS", "lag": 0}, {"pred": "PROFS", "type": "FS", "lag": 0}]
def test_unreadable_cell_blanks_only_that_cell(session, admin_user):      # 옛 test_convert_lists_every_unreadable_cell 을 고친 것
    rows = convert(table, plan)        # 5행 기간 「2주」(단위 day), 6행 선행 「ZZ」
    assert rows.rows[3].od is None and rows.rows[3].start is not None and rows.rows[4].preds == ()
    assert "5행 기간 '2주' — 읽지 못해 비웠습니다" in rows.notes and len(rows.rows) == 6
def test_finish_before_start_blanks_the_finish(...): ...
def test_group_rows_become_wbs(session, admin_user):                       # ② + PLANS["two_row_header"]
    assert [r.wbs for r in rows.rows] == ["G1"] * 3 + ["G2"] * 3 and rows.wbs[0] == {"code": "G1", "name": "1. 토목", "parent": None}
    assert ("묶음 제목 줄 — WBS 이름으로 씀", 2) in rows.skipped
def test_group_rows_are_ignored_when_every_row_would_be_a_group(...):      # Review Focus 2 — 이름 열만 있는 표, 작업 수 == 줄 수
def test_rows_without_name_and_id_are_counted(...): ...                     # ("이름·ID 가 없는 줄", 1)
def test_rows_dated_from_an_anchor_are_marked_read_by_llm(session, admin_user):   # ③ — 색칠한 다섯 줄 read_by "llm", 색 없는 줄 "file"
def test_p6_file_is_read(session, admin_user):                             # ④ — 8행, od 5, preds 에 SS+2, start == make.py 가 쓴 날
def test_duplicate_ids_and_cycles_still_refuse(...): ...                    # 기존 시험 그대로
```

  `test_import_tool.py` 의 `test_unreadable_cells_stop_the_import_with_row_numbers` 는 「그 칸을 비우고 추정으로 가져온다」로 고친다(추정 답 대본을 하나 더하고, 초안이 생기고 가정에 그 행의 출처 「추정」 줄이 있음을 본다).
- [ ] **Step 2~4:** 실패 확인 → 구현 → `pytest tests/files tests/tools/test_import_tool.py -q` PASS.
- [ ] **Step 5: 커밋** — `feat(import): 값의 꼴(기간 단위·날짜 순서·선행 적는 법) · 못 읽는 칸만 비움 · 묶음 줄은 WBS`

구현 모델: opus

### Task 4: 양식 판단을 「공정표인지」 호출에 합친다

**Files:**
- Modify: `backend/app/tools/generate/import_schedule.py`(`DETECT_SCHEMA`·`_detect`·`_check`), `backend/app/agent/prompts/import_detect.md`
- Test: `backend/tests/tools/test_import_layout.py`(새), `backend/tests/tools/test_import_tool.py`(고침)

**Interfaces:**
- Consumes: `read_grid`·`grid_text`·`layout_from`·`table_from`·`FIRST_ROW`·`convert`·`method_of`(Task 1~3).
- Produces:
  - `DETECT_SCHEMA` = `{is_schedule, reason, layout}`. `layout` 은 Task 2 `Layout` 의 칸 전부(strict — `sheet`·`skip_if_blank_col`·`timeline` 은 null 가능).
  - `Detected(is_schedule: bool, reason: str, layout: Layout, fell_back: bool)`. 답에 `layout` 칸이 없으면(옛 꼴) `FIRST_ROW`·`fell_back=False`, 있는데 `layout_from` 이 None 이면 `FIRST_ROW`·`fell_back=True`.
  - `LAYOUT_FALLBACK = "표 읽는 법을 판단하지 못해 첫 줄을 머리줄로 읽었습니다."`
  - `_detect` 의 사용자 글은 `grid_text(grid)`(지금의 `_preview` 대신). 열 대응 호출(`_plan`)은 `table_from` 으로 만든 표의 `_preview`·`_stats` 그대로.
  - 다른 시트: 답의 `layout.sheet` 가 지금 읽은 시트가 아닌 있는 시트이고 `args.sheet` 가 None 이면 그 시트를 읽어 한 번만 더 판단한다(그 뒤의 `sheet` 답은 따르지 않는다).
  - 확인 때도 `convert` 를 돌린다(건너뛴 줄·알림을 카드에 싣기 위해 — `ImportProblem` 은 지금처럼 `ToolError`). 확인 카드에 더하는 칸: `read_by: "file"`, `method`(= `rows.method`), `skipped: [{reason, count}]`, `notes: [str]`(앞 5줄, 더 있으면 끝에 `f"외 {n}개"` — `fell_back` 이면 맨 앞에 `LAYOUT_FALLBACK`).
  - `import_detect.md` 에 더한다: 격자 읽는 법(행 번호 · 열 글자 · 병합 · 색칠 줄), `layout` 칸마다의 뜻(Task 2 의 설명 그대로), 「값의 꼴은 보이는 값으로 고른다 — 모르면 기본값(day · ymd · spaced)」, 「막대 색칠 간트가 아니면 timeline 은 null」, 「눈금 줄이 실제 날짜면 anchor_date 는 null(코드가 읽는다). 눈금이 『3월·1주』『W1』『1월』 같은 글이면 제목·머리글에 적힌 연·월로 첫 눈금 칸의 첫날을 anchor_date(YYYY-MM-DD)에, 칸 하나의 길이를 unit 에 적는다. 연도가 파일 어디에도 없으면 짐작하지 말고 anchor_date 를 null 로 둔다」, 「첫 줄이 머리줄인 보통 표면 header_rows [1] · data_start 2」.
  - 이 작업에서 가져오기(`confirmed=true`)는 아직 `FIRST_ROW` 로 읽는다(확인한 양식을 쓰는 것은 Task 7).

- [ ] **Step 1: 실패하는 시험** (대본 LLM. `layout_reply(name)` = `reply({"is_schedule": True, "reason": "…", "layout": LAYOUTS[name].model_dump()})`)

```python
async def test_check_still_makes_two_llm_calls(ctx, llm, session):          # csv 와 ① 모두 — LlmCall 줄 수 == 2
async def test_titled_file_is_read_by_the_layout(ctx, events, llm, session):
    card = events[-1].data
    assert card["rows"] == 8 and card["method"] == "표에서 읽음 · 머리줄 4행" and card["read_by"] == "file"
    assert card["skipped"] == [{"reason": "건너뛸 줄(B열이 빔)", "count": 1}]
async def test_broken_layout_falls_back_to_the_first_row(ctx, events, llm, session):   # Review Focus 1 — 보통 csv 에 layout {"header_rows": [], …}
    assert card["rows"] == 6 and card["columns_found"] == 지금과 같은 값 and card["notes"][0] == LAYOUT_FALLBACK
async def test_old_answer_without_layout_reads_the_first_row_silently(...):   # notes == []
async def test_detect_sees_the_grid(ctx, llm, session):                      # user_text(llm, 0) 에 " 4 | 번호 | 작업명" 과 "병합: A1:F1"
async def test_first_row_file_card_is_unchanged(ctx, events, llm, session):  # 기존 카드 칸(rows·columns_found·missing·columns·over_limit·blank_rows)이 지금 값과 같다
async def test_schedule_on_another_sheet_is_read_once(ctx, events, llm, session):   # 첫 시트 「메모」 → 답 sheet "공정표" → 호출 3번, card["sheet"] == "공정표"
async def test_month_week_gantt_card_says_the_dates_are_read(ctx, events, llm, session):   # ③ + layout_reply("gantt_bars") — card["rows"] == 6, ANCHOR_NOTE.format("2027-03-01") in card["notes"]
async def test_gantt_without_a_year_is_dateless_for_now(ctx, events, llm, session): # anchor_date null → TICKS_UNREAD in card["notes"] (묻는 것은 Task 7)
def test_detect_schema_has_the_anchor_date(): assert "anchor_date" in json.dumps(DETECT_SCHEMA)
```

- [ ] **Step 2~4:** 실패 확인 → 구현 → `pytest tests/tools tests/agent/test_loop.py -q -k "import"` PASS. 판단 요청 글의 옛 꼴(「열: …」)을 단언하던 기존 시험은 격자 글로 고친다.
- [ ] **Step 5: 커밋** — `feat(import): 양식 판단을 공정표 판단 호출에 합침 — 깨진 답은 첫 줄 머리로`

구현 모델: opus

### Task 5: 원본 날짜 지키기 — 날짜에서 기간 · 선행 없는 작업 시작 고정 · 원본 대조

**Files:**
- Modify: `backend/app/files/schedule_import.py`, `backend/app/tools/generate/import_schedule.py`(`_draft`·`ImportOut`), `backend/app/tools/generate/run.py`(`result_card`)
- Test: `backend/tests/files/test_import_dates.py`(새), `backend/tests/tools/test_import_tool.py`(고침·추가)

**Interfaces:**
- Consumes: `ImportedRows.duration_unit`·`span_unit`(Task 3).
- Produces:

```python
def calendar_of(domain: str) -> CalendarSpec      # resolve_pack(domain).default_calendar → CalendarSpec(days_per_week, holidays_of(...)) — generation_build.setting 과 같은 셈
def settle(rows: ImportedRows, calendar: CalendarSpec) -> ImportedRows
def date_diffs(rows: ImportedRows, cpm: CpmResult, calendar: CalendarSpec) -> list[dict]
    # 파일 날짜가 있는 쪽마다 계산 날짜(시작 es · 종료 ef)와 다르면 {id, name, side: "start"|"finish", file, computed, days} — days = workdays_between(file, computed)
# ImportedRow 에 더함: od_from: Literal["file", "dates"] | None = None, hold: bool = False   # hold = 파일 시작일을 「이 날 시작」(SNET)으로 건다
# ImportedRows.source_notes() -> list[dict]      # 가정 줄(묶어서 한 줄씩)
# run.result_card(out, *, reviewable=False, notes: Sequence[str] = ())   # 카드 data["notes"] (비면 칸 없음)
# ImportOut.dates: dict | None = {"compared": int, "differ": int, "items": [앞 10개]}
```

- `settle` 은 행마다 이 차례로(달력은 꼬리표 없는 `WorkCalendar(calendar)`):
  1. `span_unit` 이 week·month 면 시작 = `next_workday(시작)`, 종료 = `prev_workday(종료)`. 종료 < 시작이 되면 둘 다 비우고 알림.
  2. 기간 단위: week 는 `× days_per_week`, month 는 `× {5: 22, 6: 26, 7: 30}[days_per_week]`. `MAX_OD` 를 넘으면 비우고 알림.
  3. 기간이 비었고 시작·종료가 있으면 `n = workdays_between(시작 − 1일, 종료)`. n ≥ 1 이면 `od = n`·`od_from = "dates"`, 0 이면 비운 채 `f"{line}행 시작~종료에 근무일이 없어 기간을 추정합니다"`. 파일에 기간이 있으면 `od_from = "file"`(날짜와 달라도 파일 기간이 앞선다 — 차이는 대조가 알린다).
  4. 시작일이 있는데 `preds is None`(선행 열 없음)이면 `preds = ()` — 날짜가 있는 작업은 선행을 추정하지 않는다.
  5. `hold = 시작일이 있고 preds == ()`.
  결과의 `duration_unit` 은 `"day"`, `span_unit` 은 None.
- `ImportedRows.constrain` 의 제약 차례(작업의 제약은 하나): `self.snet` 이고 시작일 → SNET · `r.hold` → SNET(파일 시작일) · `self.fnlt` 이고 종료일 → FNLT. 선행이 있는 작업은 `snet` 이 아니면 SNET 을 걸지 않는다.
- 빈 칸 한도는 `settle` 뒤에 본다(날짜에서 기간을 센 행은 빈 칸이 아니다): `convert` 에서 `TOO_MANY_BLANKS` 를 빼고 `check_blanks(rows: ImportedRows) -> None`(150 초과면 `ImportProblem(TOO_MANY_BLANKS…)`)을 둔다. 확인 때는 카드의 기본 분야(`defaults()`) 달력으로 `settle` 해 `check_blanks` 와 카드의 `blank_rows` 를 정하고(읽기 결과 자체는 바꾸지 않는다), 가져올 때는 `args.domain` 달력으로 다시 한다.
- `source_notes`: `od_from == "dates"` 인 행이 있으면 `{"label": "기간", "value": f"작업 {n}개의 기간은 파일의 시작~종료 날짜에서 근무일로 셌습니다", "source": "파일 날짜"}`.
- 도구 `_draft`: `rows = settle(rows, calendar_of(args.domain))` 를 생성 전에(없는 분야는 지금의 `ToolError`). 빈 칸 수·질문 판단은 `settle` 뒤의 `rows.blanks` 로 한다. 가정에 `rows.source_notes()` 를 잇는다. 초안이 생기면 `run(초안 일정, 조건)` 과 `date_diffs` 로 `ImportOut.dates` 를 채우고 결과 카드 `notes` 에 한 줄: 다른 것이 없으면 `f"원본 날짜와 같습니다(대조 {n}개)"`, 있으면 `f"원본과 날짜가 다른 작업 {k}개 — {id} {시작|종료} {days:+d}일"` + (k > 1 이면 ` 외`). 날짜가 하나도 없는 파일은 줄을 내지 않는다.

- [ ] **Step 1: 실패하는 시험** (달력 `CAL = calendar_of("construction")` — 주 6일, 2027-03-01 삼일절)

```python
def test_duration_is_counted_from_dates_on_a_six_day_week_with_a_holiday():
    r = settled(start=date(2027, 2, 27), finish=date(2027, 3, 3))      # 토 · (일) · (삼일절) · 화 · 수
    assert (r.od, r.od_from) == (3, "dates")
def test_file_duration_wins_over_dates(): ...                           # od 5 + 날짜 3일분 → (5, "file")
def test_week_span_snaps_to_workdays():                                 # span_unit week, (3.1, 3.7) → 시작 3.2 · 종료 3.6 · od 5
def test_week_and_month_units_scale_by_the_calendar():                  # 2주 → 12, 1개월 → 26 (주 6일)
def test_no_workday_between_dates_stays_blank_with_a_note(): ...
def test_dated_row_without_a_predecessor_column_is_not_estimated():     # preds None + 시작일 → preds == (), blank False, hold True
def test_undated_row_still_goes_to_the_estimate(): ...                  # 날짜 없음 + 기간 없음 → od None, hold False
def test_only_predecessorless_dated_rows_are_held(): ...
def test_constrain_order():                                             # hold → SNET(파일 시작) · 선행 있는 행 None · snet 이면 모두 SNET · fnlt + 선행 있는 행 FNLT · hold 행은 fnlt 여도 SNET
def test_date_diffs_counts_workdays(): ...                              # 계산 시작이 파일보다 2 근무일 늦음 → [{"id": "B", "side": "start", "days": 2, …}]
@pytest.mark.parametrize("name", ["titled", "two_row_header", "gantt_bars", "p6_export"])
def test_dated_rows_without_durations_are_not_counted_as_blanks():       # 날짜만 있는 200행 → check_blanks 통과, 날짜도 기간도 없는 151행 → TOO_MANY_BLANKS
async def test_fixture_dates_equal_the_file(name, ctx, llm, session):   # 대본 없이(LLM 호출 0) — gantt_bars 만 색 없는 8행의 추정 답 하나
    rows = settle(convert(table_from(read_grid(session, put_fixture(session, f"{name}.xlsx"), None), LAYOUTS[name]), PLANS[name]), CAL)
    r = await generate(ctx, client, domain="construction", level="L2", request="", fixed=rows,
                       facts=[{"label": "착공일", "value": min(x.start for x in rows.rows if x.start).isoformat(), "source": "파일"}])
    assert date_diffs(rows, run(r.schedule, [c.to_dict() for c in r.conditions]), CAL) == []
# test_import_tool.py
async def test_import_reports_that_dates_equal_the_file(ctx, events, llm, session):   # COMPLETE_CSV
    assert out["dates"]["differ"] == 0 and events 의 결과 카드 data["notes"][0].startswith("원본 날짜와 같습니다")
async def test_import_reports_which_dates_differ(...): ...               # 선행이 있는데 파일 시작이 계산과 다른 표 → differ 1, 카드 글에 그 id
```

- [ ] **Step 2~4:** 실패 확인 → 구현 → `pytest tests/files tests/tools tests/agent/test_generation.py -q` PASS. 「선행 없는 작업에 제약이 없다」를 단언하던 기존 가져오기 시험은 새 규칙(시작 고정)으로 고친다 — 값(이름·기간·선행)의 단언은 그대로 둔다.
- [ ] **Step 5: 커밋** — `feat(import): 원본 날짜 지키기 — 날짜에서 기간 · 선행 없는 작업 시작 고정 · 원본 대조`

구현 모델: opus

### Task 6: 판독 길 — 사진·PDF 를 LLM 이 읽고 코드가 검사

**Files:**
- Create: `backend/app/files/schedule_reading.py`, `backend/app/agent/prompts/import_read.md`
- Modify: `backend/tests/import_files.py`(`PHOTO_ROWS` — ①의 작업 8개를 판독 답 꼴로)
- Test: `backend/tests/files/test_schedule_reading.py`

**Interfaces:**
- Consumes: `ImportedRow`·`ImportedRows`·`predecessors`·`ImportProblem`(Task 3), `agent/image_turn.image_part`, `files/extract.extract`.
- Produces:

```python
READ_LIMIT, READ_MAX_TOKENS, PDF_TEXT_LIMIT = 150, 16000, 60_000
TOO_MANY_READ = "판독한 작업이 150개를 넘습니다. 표 파일(xlsx·csv)로 올려 주세요."
CUT_READ = "끝까지 읽지 못했습니다(답이 길이 제한에 걸림). 표 파일(xlsx·csv)로 올려 주세요."
SCANNED_GUIDE = "스캔한 PDF 라 글을 읽을 수 없습니다. 공정표가 있는 쪽을 사진(png·jpg)으로 찍어 올려 주세요."
PDF_TOO_LONG = "PDF 의 글이 너무 깁니다. 공정표가 있는 쪽만 남겨 올려 주세요."
PICTURE_UNSENT = "그림을 읽을 수 없습니다(크기가 크거나 원본이 없습니다). 줄여서 다시 올려 주세요."
READ_SCHEMA   # strict: {is_schedule: bool, reason: str, notes: [str],
              #  rows: [{id: str|null, name: str, wbs: str|null, duration_days: int|null, start: str|null, finish: str|null, preds: str|null, unreadable: bool}]}

@dataclass(frozen=True)
class Reading:
    is_schedule: bool; reason: str; rows: ImportedRows | None      # 공정표가 아니면 rows None

async def read_picture(llm: LlmClient, row: FileRow, *, chat_session_id: int | None) -> Reading
async def read_pdf(llm: LlmClient, row: FileRow, *, chat_session_id: int | None) -> Reading
def rows_from_reading(title: str, method: str, parsed: object) -> ImportedRows     # method: "사진에서 판독" | "PDF 글에서 판독"
```

- 사진: `llm.chat("vision", [system(import_read.md), user([글, image_part(row)])], json_schema=READ_SCHEMA, max_tokens=READ_MAX_TOKENS, chat_session_id=…)`. `image_part` 가 그림 조각이 아니면(크거나 원본 없음) LLM 을 부르지 않고 `ImportProblem(PICTURE_UNSENT)`.
- PDF: `extract.extract(raw_path, "pdf")`. `scanned` 면 LLM 을 부르지 않고 `ImportProblem(SCANNED_GUIDE)`. 글은 쪽마다 `[n쪽]` 머리를 달아 한 번에 보낸다(쪽마다 나누지 않는다). 합이 `PDF_TEXT_LIMIT` 자를 넘으면 `ImportProblem(PDF_TOO_LONG)`. 호출은 `"longdoc"`, `max_tokens=READ_MAX_TOKENS`.
- 둘 다: 답을 읽지 못하면 `ImportProblem(UNREAD)`, `finish_reason == "length"` 면 `ImportProblem(CUT_READ)`.
- `import_read.md` 의 규칙: 한 줄 = 작업 하나 · 날짜는 적힌 것만 `YYYY-MM-DD` 로 옮겨 적고 연도가 안 보이면 null · 막대만 있고 눈금이 흐리면 null · 기간·선행이 없으면 null(짓지 않는다) · 선행은 「A1, A3 SS+2」 꼴 · 묶음 제목은 줄로 내지 않고 아래 작업의 `wbs` 에 그 이름 · 못 읽은 곳은 `notes`, 자신 없는 줄은 `unreadable: true`.
- `rows_from_reading` 의 검사(어긴 것은 그 칸만 비우고 `notes` 에 `f"{k}번째 줄 …"` 로 남긴다 — k 는 답의 차례, `ImportedRow.line` 도 k):
  - 이름이 빈 줄은 버리고 `skipped` 에 `("이름 없는 줄", n)`. 남은 줄이 0 이면 `ImportProblem("가져올 행이 없습니다.")`, `READ_LIMIT` 초과면 `ImportProblem(TOO_MANY_READ)`.
  - id: 없으면 `R{k}`, 겹치면 뒤의 것을 `R{k}` 로 바꾸고 알림.
  - 날짜: `YYYY-MM-DD` 꼴이고 실제 날짜이며 1900~2199 — 아니면 None. 종료 < 시작이면 종료 None.
  - 기간: 0~`MAX_OD` 정수 — 아니면 None.
  - 선행: `predecessors(글, ids)` 가 실패하면 `()`. null 이면 None(선행을 모름). 고리가 생기면 고리에 든 줄의 선행을 모두 `()` 로 하고 알림.
  - WBS: 이름별로 `G{k}` 코드(Task 3 의 묶음 줄과 같은 마디 꼴), 없으면 `ROOT`.
  - `unreadable` 줄은 두되 `f"{k}번째 줄 「{이름}」 — 읽기 어려웠다고 표시됨"`. LLM 의 `notes` 는 앞 10개를 `f"판독 메모: {글 200자까지}"` 로 잇는다.
  - 모든 행 `read_by="llm"`, `snet=False`·`fnlt=False`(판독 값은 예전 계획의 결과로 본다), `method=method`.

- [ ] **Step 1: 실패하는 시험**

```python
def test_valid_rows_become_imported_rows():
    rows = rows_from_reading("공정표.png", "사진에서 판독", {"is_schedule": True, "reason": "", "notes": [], "rows": PHOTO_ROWS})
    assert len(rows.rows) == 8 and all(r.read_by == "llm" for r in rows.rows) and rows.rows[0].start == date(2027, 3, 2)
@pytest.mark.parametrize("field, value", [("start", "2027-13-40"), ("start", "3/2"), ("finish", "1800-01-01"), ("duration_days", 99999)])
def test_bad_cell_is_blanked_and_noted(field, value): ...               # 그 칸만 None, 다른 칸·다른 줄 그대로, notes 한 줄
def test_finish_before_start_blanks_the_finish(): ...
def test_unknown_predecessor_is_blanked(): ...                           # preds == (), notes 에 "2번째 줄"
def test_cycle_clears_the_predecessors_in_it(): ...
def test_duplicate_id_is_renamed(): ...
def test_blank_names_are_dropped_and_counted(): ...                      # skipped == (("이름 없는 줄", 1),)
def test_null_dates_are_never_invented(): ...                            # start·finish None 그대로, od None → blank True
def test_more_than_150_rows_is_refused():                                # Review Focus 4
    with pytest.raises(ImportProblem) as e: rows_from_reading("t", "사진에서 판독", answer(rows=151)); assert e.value.message == TOO_MANY_READ
async def test_cut_answer_is_refused(session, llm): ...                  # finish_reason "length" → CUT_READ
async def test_picture_goes_to_the_vision_model_with_the_image(session, llm):
    assert llm.last_body["max_tokens"] == 16000 and any(p.get("type") == "image_url" for p in llm.last_body["messages"][-1]["content"])
async def test_oversized_picture_is_refused_without_a_call(session, llm, monkeypatch): ...   # image_turn.IMAGE_MAX_BYTES = 1 → PICTURE_UNSENT, 호출 0
async def test_scanned_pdf_is_guided_to_photos_without_a_call(session, llm): ...            # tests/fixtures/files/scanned.pdf → SCANNED_GUIDE, 호출 0
async def test_pdf_text_is_sent_with_page_heads(session, llm): ...       # 사용자 글에 "[1쪽]"
async def test_not_a_schedule(session, llm): ...                         # Reading(False, reason, None)
```

- [ ] **Step 2~4:** 실패 확인 → 구현 → `pytest tests/files -q` PASS.
- [ ] **Step 5: 커밋** — `feat(import): 판독 길 — 사진·PDF 를 LLM 이 읽고 코드가 검사(150행·스캔본 안내)`

구현 모델: opus

### Task 7: 확인한 읽기 저장 · 도구 흐름(확인 → 가져오기 → 결과 카드에서 멈춤)

**Files:**
- Create: `backend/app/store/import_readings.py`
- Modify: `backend/app/store/tables.py`(`ImportReading`), `backend/app/files/schedule_import.py`(`to_json`·`from_json`·`meta`), `backend/app/store/drafts.py`, `backend/app/agent/generation.py`(`_Loop.result`), `backend/app/tools/generate/import_schedule.py`, `backend/app/tools/generate/run.py`, `backend/app/tools/out/submit_change.py`(`open_draft` 설명글), `backend/app/agent/loop.py`, `backend/app/agent/gates.py`(모듈 설명글), `backend/app/agent/prompts/system.md`
- Test: `backend/tests/tools/test_import_flow.py`(새), `backend/tests/tools/test_import_tool.py`·`backend/tests/agent/test_loop.py`·`backend/tests/agent/test_generation.py`(고침·추가), `backend/tests/store/test_import_readings.py`(새)

**Interfaces:**
- Consumes: Task 4 의 확인, Task 5 `settle`, Task 6 `read_picture`·`read_pdf`.
- Produces (저장):

```python
class ImportReading(Base):    # __tablename__ = "import_readings" — 새 표라 create_all 이 만든다
    id; chat_session_id: int | None; file_id: int; sheet: str | None; kind: str   # "table" | "picture" | "pdf"
    payload_json: dict; created_at
def save_reading(session, *, chat_session_id: int | None, file_id: int, sheet: str | None, kind: str, payload: dict) -> int
def find_reading(session, reading_id: int, *, chat_session_id: int | None, file_id: int) -> ImportReading | None   # 다른 대화·다른 파일의 것이면 None
# payload — table: {"layout": Layout.model_dump(), "columns": {열 대응 8칸 + start_constraint·finish_constraint}}
#           picture·pdf: {"rows": ImportedRows.to_json()}
# ImportedRows.to_json() -> dict / ImportedRows.from_json(data: dict) -> ImportedRows     # 날짜는 ISO 글, 왕복하면 같다
# ImportedRows.meta() -> dict   # {"read_by": "llm"(판독 행이 하나라도 있음) | "file", "method": str,
#                               #  "held": [hold 인 id], "promised": self.snet,   # promised = 에이전트가 시작일을 약속으로 판단(그 SNET 은 제안이 풀지 않는다)
#                               #  "cells": {id: {"od": int|None, "start": iso|None, "finish": iso|None}}  (read_by 가 llm 인 행만 — 읽은 값)}
# drafts.create_draft(..., imported: dict | None = None)   → review_json["import"]
# drafts.review_of(row) 기본값에 "import": None
```

- Produces (도구 `schedule.import`):
  - `ImportIn.reading_id: int | None`(「확인 결과의 reading_id 그대로」). `ImportOut` 에 `reading_id`·`read_by` 를 더하고 `approval` 칸을 없앤다. `step` 의 `drafted` 는 「초안을 만들고 결과 카드에서 멈춤」.
  - 파일 종류: `table`·`sheet` → 표 길, `image` → 사진, `pdf` → PDF, 그 밖은 `ToolError("표 파일(csv·tsv·xlsx)·그림(png·jpg·webp)·PDF 만 공정표로 가져올 수 있습니다.")`.
  - 확인(표): Task 4 그대로 + `save_reading(kind="table")`, 카드와 결과에 `reading_id`.
  - 눈금의 시작 연·월 묻기(`table.needs_anchor`): 확인이 카드를 띄우지 않고 읽기(양식·열 대응)를 저장한 뒤 `ask.questionnaire`(`_ask` 와 같은 방법, `must: False`, 제목 「공정표 가져오기 — 시작 연·월 확인」)로 질문 하나를 열고 `step: "asked"`·`reading_id` 를 돌려준다. 질문: id `timeline_start`, group 「날짜」, question 「이 일정의 시작 연·월은 언제인가요? (예: 2027년 3월)」, why 「눈금에 연도가 없어 날짜를 정할 수 없습니다」, options `[]`, allow_free true, assumption 「날짜 없이 가져옵니다」. `next` 글: 「답을 받으면 confirmed=false 와 이 reading_id, `timeline_start`(답한 달의 1일, YYYY-MM-DD)를 넣어 다시 부른다. 답하지 않았으면 `timeline_unknown=true` 로 다시 부른다.」
  - `ImportIn.timeline_start: date | None`·`timeline_unknown: bool = False`. 확인에 `reading_id` 와 이 둘 가운데 하나가 오면 LLM 을 부르지 않고 저장한 양식으로 다시 읽는다: `timeline_start` 는 그 양식의 `timeline.anchor_date` 가 되어(저장한 읽기도 고친다) 날짜가 정해지고 그 행은 판독이다. `timeline_unknown` 이면 날짜 없이(`TICKS_UNREAD`). 그 뒤는 보통 확인처럼 카드를 띄운다. 답 없이 같은 파일을 다시 확인하면 다시 묻는다.
  - 확인(사진·PDF): 판독 → 공정표가 아니면 카드 없이 `checked`·`is_schedule=False`. 맞으면 `save_reading`, 카드 `{kind: "schedule_file", file_id, sheet: None, rows, columns_found, missing, read_by: "llm", method, skipped, notes, preview, reading_id, domain, level, over_limit: False, blank_rows, blank_limit}`. `columns_found` = 값이 하나라도 있는 칸의 이름표(`이름`·`기간`·`시작일`·`종료일`·`선행`·`WBS`), `missing` = `기간`·`선행` 가운데 값이 하나도 없는 것, `preview` = 앞 10줄 `[{name, od, start, finish}]`.
  - 가져오기: `reading_id` 가 있으면 `find_reading`. 없으면 `ToolError("확인한 읽기 결과를 찾지 못했습니다. confirmed=false 로 다시 확인해 주세요.")`. 표는 저장한 `layout`·`columns` 로 코드가 파일을 다시 읽고(LLM 판단 없음, `args.columns` 는 보지 않는다), 사진·PDF 는 저장한 행을 그대로 쓴다(LLM 을 다시 부르지 않는다). `reading_id` 없이: 표는 지금처럼(`FIRST_ROW` + `columns` 또는 열 대응 판단), 사진·PDF 는 `ToolError("그림·PDF 는 먼저 확인(confirmed=false)한 뒤 그 reading_id 로 가져옵니다.")`.
  - 그 뒤: `settle` → (지금처럼) 묻기 또는 추정 → 초안. **`out.submit_change` 를 부르지 않는다.** 결과 카드는 `result_card(out, reviewable=True, notes=…)`.
  - 가정 줄: 판독이면 `{"label": "판독", "value": f"작업 {n}개의 이름·기간·날짜는 {사진|PDF}에서 읽은 값입니다 — 초안 검토에서 확인하세요", "source": "판독"}` 를 `source_notes()` 에 더한다. 표 파일의 눈금 판독이면 value 는 `f"작업 {n}개의 날짜는 눈금 머리글에서 판단한 시작일({anchor}) 기준으로 정한 값입니다 — 초안 검토에서 확인하세요"`.
  - 초안에 출처: `_Loop.result` 가 `create_draft(..., imported=self.fixed.meta() if self.fixed else None)`.
  - `NEXT_AFTER_CHECK` 와 도구 설명글을 새 흐름으로 고친다(「columns 그대로」 → 「reading_id 그대로」, 「승인함에 낸다」 → 「초안을 만들고 멈춘다 — 사용자가 [초안 검토]나 [이대로 저장 요청]으로 저장을 요청한다」, 그림·PDF 도 받는다).
- Produces (루프·문):
  - `loop.IMPORT_FILLED = ("sheet", "columns", "domain", "level", "reading_id")` — 단추 턴에 모델이 뺀 `reading_id` 를 확인 카드 값으로 채운다.
  - `schedule.import` 결과의 `approval` 을 보던 가지(`submitted`·`applied`)를 걷어 낸다. 가져오기가 초안을 만들면 `generate.run` 과 같이 `waiting_for_user = False`.
  - 사진 한 장: 한 턴에 그림 파일의 확인이 성공했으면 다른 그림 파일의 `schedule.import` 는 실행하지 않고 `ONE_PICTURE = "사진은 한 번에 한 장만 가져옵니다. 첫 장(#{})만 확인했습니다 — 나머지는 한 장씩 따로 올려 달라고 알리세요."` 를 돌려준다(`_import_again` 옆, 결과의 `read_by == "llm"` 이고 파일 kind 가 image 인 것으로 안다).
  - `generate.run(base_draft_id)` 의 바탕이 가져온 초안(`review_of(draft)["import"]` 가 있음)이면 `ToolError("파일에서 가져온 초안은 맞춰 달라고 할 수 없습니다 — 파일의 기간을 바꾸지 않습니다. 초안 검토에서 직접 고쳐 주세요.")`.
  - `system.md` 에 한 줄: 「대화에 올린 그림·PDF 가 공정표(작업·기간·날짜가 있는 표나 간트)로 보이면 `schedule__import(file_id, confirmed=false)` 로 확인 카드를 띄운다. 여러 장이면 첫 장만 확인하고 그렇게 알린다. 가져온 초안도 저장 요청은 단추 글이 온 턴에만 한다.」

- [ ] **Step 1: 실패하는 시험**

```python
# test_import_readings.py
def test_reading_is_found_only_for_its_chat_and_file(session): ...       # 다른 chat_session_id · 다른 file_id → None
def test_imported_rows_round_trip(): assert ImportedRows.from_json(rows.to_json()) == rows
# test_import_flow.py
async def test_import_stops_at_the_result_card(ctx, events, llm, session):          # 옛 test_import_goes_to_approvals 를 고친 것
    assert session.scalars(select(Approval)).all() == [] and "approval" not in r.output
    assert events[-1].data["kind"] == "generation_result" and events[-1].data["reviewable"] is True
async def test_import_uses_the_stored_reading_without_judging_again(ctx, llm, session):   # ① 확인(호출 2) → 가져오기(reading_id): 더한 호출 0, 초안 작업 8개
@pytest.mark.parametrize("name", ["titled", "two_row_header", "gantt_bars", "p6_export"])
async def test_table_fixtures_import_with_the_original_dates(name, ...): assert out["dates"]["differ"] == 0   # gantt_bars 는 추정 답 하나를 대본에
async def test_picture_card_previews_and_import_reuses_the_reading(ctx, events, llm, session):    # ⑤ + PHOTO_ROWS 대본
    card = events[-1].data
    assert (card["read_by"], card["method"], len(card["preview"]), card["rows"]) == ("llm", "사진에서 판독", 8, 8)
    out = (await call("schedule.import", importing(fid, reading_id=card["reading_id"]), ctx)).output     # LLM 호출이 늘지 않는다
    review = review_of(get_draft(session, out["draft"]["draft_id"]))
    assert review["import"]["read_by"] == "llm" and review["import"]["cells"]["1"]["start"] == "2027-03-02"
    assert any(a["source"] == "판독" for a in out["draft"]["assumptions"]) and out["dates"]["differ"] == 0
async def test_gantt_without_a_year_asks_the_start_month(ctx, events, llm, session):          # Review Focus 3 — ③ + anchor_date null
    assert (out["step"], out["reading_id"] is not None) == ("asked", True) and 질문지에 id "timeline_start" 질문 하나, schedule_file 카드 없음, LLM 호출 2
async def test_the_answer_dates_the_rows_without_another_llm_call(ctx, events, llm, session):
    r = await call("schedule.import", {"file_id": fid, "reading_id": rid, "timeline_start": "2027-03-01"}, ctx)   # 호출 수 그대로
    assert ANCHOR_NOTE.format("2027-03-01") in events[-1].data["notes"] and 가져오면 dates["differ"] == 0, review["import"]["read_by"] == "llm"
async def test_unknown_start_imports_without_dates(...): ...             # timeline_unknown=true → TICKS_UNREAD in card["notes"], 가져온 초안의 dates["compared"] == 0
async def test_gantt_fixture_rows_are_marked_read(...): ...              # ③(anchor 있음) 가져오기 → cells 에 색칠한 다섯 작업, 가정에 source "판독" 줄(눈금 글)
async def test_picture_import_without_a_check_is_refused(...): ...
async def test_reading_of_another_file_or_chat_is_refused(...): ...      # Review Focus 5
async def test_scanned_pdf_tells_the_user_to_send_photos(...): ...       # r.error == SCANNED_GUIDE
async def test_unsupported_kind_is_refused(...): ...                      # docx
async def test_review_of_an_imported_draft_keeps_the_file_constraints(client, ...):   # GET /api/drafts/{id}/review — 시작 고정 작업의 start == 파일 시작일
# test_loop.py
def test_button_turn_fills_the_reading_id_from_the_card(...): ...        # Review Focus 5 — 모델이 reading_id 를 뺀 호출 → 실제로 부른 인자에 카드의 값
def test_save_button_turn_submits_an_imported_draft(...): ...            # 가져오기 턴 뒤 단추 글 턴 → 승인 건 1개
def test_second_picture_in_one_turn_is_refused(...): ...                 # 도구 결과에 ONE_PICTURE
# test_generation.py
async def test_fit_on_an_imported_draft_is_refused(...): ...             # generate.run(base_draft_id=가져온 초안) → ToolError 글
```

- [ ] **Step 2: 실패 확인** — 새 시험 FAIL(칸 없음·승인 건이 생김).
- [ ] **Step 3: 구현** — 저장 → 도구 → 루프 차례로. 기존 시험 가운데 「가져오자마자 승인 건」·`out["approval"]`·「가져오기 카드는 reviewable 없음」을 전제한 것은 「결과 카드에서 멈춤 + 저장 단추 턴에 승인 건」으로 고친다(지우지 않는다): `test_import_tool.py`·`test_loop.py`·`tests/programs/test_devconsole_harness.py`·`tests/security/test_roles.py` 의 해당 단언.
- [ ] **Step 4: 통과 확인** — `pytest tests/tools tests/agent tests/store tests/programs tests/security -q` PASS.
- [ ] **Step 5: 커밋** — `feat(import): 확인한 읽기로 가져오기 · 사진·PDF 연결 · 가져온 초안도 결과 카드에서 멈춤`

구현 모델: fable

### Task 8: 제안 만들기 — 선후 관계(간격은 코드) · 빠진 작업

**Files:**
- Create: `backend/app/agent/import_proposals.py`, `backend/app/agent/prompts/import_propose.md`
- Modify: `backend/app/agent/review.py`(제안 모양·`accept_relations`), `backend/app/store/drafts.py`(`set_proposals`), `backend/app/tools/generate/import_schedule.py`
- Test: `backend/tests/agent/test_import_proposals.py`(새), `backend/tests/tools/test_import_flow.py`·`test_import_tool.py`(고침·추가)

**Interfaces:**
- Consumes: `review_of(draft)["import"]["held"]`(Task 7), `core.cpm._sides`, `MAX_LAG`·`MAX_OD`.
- Produces:

```python
# review.py
class RelationProposal(BaseModel):
    id: str; pred: str; succ: str; type: Literal["FS", "SS", "FF"]; lag: int; reason: str
    release: bool = True      # 받아들이면 후행의 「이 날 시작」 고정(SNET)을 푼다. 에이전트가 약속으로 건 SNET 이면 False(풀지 않는다)
class ActivityProposal(BaseModel): id: str; name: str; wbs: str; od: int; after: str | None; before: str | None; reason: str
class Proposals(BaseModel): relations: list[RelationProposal] = []; activities: list[ActivityProposal] = []; discarded: int = 0
def accept_relations(schedule: Schedule, relations: Sequence[RelationProposal]) -> Schedule
    # 관계를 더하고, release 인 제안의 후행 작업 제약이 SNET 이면 푼다(관계가 날짜를 정한다). release 가 False 면 제약은 그대로 둔다
# drafts.py
def set_proposals(session: Session, row: ScheduleDraft, proposals: dict) -> None      # review_json["proposals"], commit
#   review_of 기본값에 "proposals": {"relations": [], "activities": [], "discarded": 0}
# import_proposals.py
CHUNK, MAX_ACTIVITY_PROPOSALS = 300, 10
PROPOSE_SCHEMA    # strict: {relations: [{pred, succ, type: FS|SS|FF, reason}], activities: [{name, wbs, od, after: str|null, before: str|null, reason}]} — lag·날짜 칸이 없다
def lag_for(cal: WorkCalendar, type: str, pred: Activity, succ: Activity, p: CpmRow, s: CpmRow) -> int
def chunks(schedule: Schedule) -> list[list[Activity]]
def settle_proposals(schedule: Schedule, conditions: Sequence[dict], held: Collection[str], promised: bool, raw: Mapping) -> Proposals
async def propose(ctx: ToolContext, llm: LlmClient, draft: ScheduleDraft) -> Proposals
```

- `lag_for`(관계를 넣어도 후행의 날짜가 그대로이게 하는 간격 — 날짜는 초안을 계산한 `CpmRow`):

```python
src = p.es if type[0] == "S" else p.ef              # 선행 쪽 날짜
dst = s.es if type[1] == "S" else s.ef              # 후행 쪽 날짜
evening_to_morning = _sides(pred)[type[0] == "F"] == _PM and _sides(succ)[type[1] == "F"] == _AM
return cal.workdays_between(src, dst) - (1 if evening_to_morning else 0)
```

- `settle_proposals` — LLM 답(`raw`)을 차례대로 보고, 버린 것은 `discarded` 에 센다:
  - 관계: `pred`·`succ` 가 초안에 없거나 같음 · `succ` 가 `held` 에 없음(선행이 이미 있거나 날짜가 없는 작업) · 같은 `succ` 의 둘째 제안 · 파일 관계 + 앞서 받아들인 제안과 고리를 이룸 → 버린다.
  - 간격: `lag_for` 로 센다. **FS 인데 간격이 음수면 버리지 않고 SS 로 바꿔** 간격을 다시 센다(시작 차이 — 겹쳐 진행하는 작업, 날짜는 그대로). 그렇게 해도(또는 처음부터 SS·FF 인데) 간격이 0 미만이거나 `MAX_LAG` 를 넘으면 버린다.
  - `release = not promised` — 에이전트가 시작일을 약속으로 판단한 파일(`import.promised`)이면 모든 제안이 `release=False`(관계는 넣되 SNET 은 그대로 — 날짜는 어느 쪽이든 같다). 남은 것을 모두 넣어(`accept_relations`) `store.schedules.run` 으로 계산해, 처음 계산과 시작·종료가 달라진 작업을 후행으로 둔 제안을 버리고 한 번 더 확인한다(그래도 다른 날짜가 있으면 관계 제안을 모두 버린다). id 는 `r1`, `r2`, ….
  - 작업: 이름이 빔 · `od` 가 1~`MAX_OD` 밖 · `after`·`before` 가 둘 다 null 이거나 초안에 없거나 서로 같음 → 버린다. `wbs` 가 초안의 WBS 코드가 아니면 `after`(없으면 `before`) 작업의 WBS. `MAX_ACTIVITY_PROPOSALS` 를 넘는 것은 버린다. id 는 초안의 id 와 겹치지 않는 `P1`, `P2`, …(새 작업의 id 로 그대로 쓴다).
- `propose`: 초안 일정·조건을 계산하고 `chunks` 마다 LLM 을 `"hard"` 로 한 번 부른다. 사용자 글은 줄마다 `id | 이름 | WBS 이름 | 시작 | 종료 | 선행 id 들(없으면 -)`, 머리에 분야 이름과 「선행이 없어 제안할 작업: id, …」(`held` 가운데 그 묶음의 것). 묶음들의 답을 이어 `settle_proposals(…, held=import["held"], promised=import["promised"], …)` 에 준다. 제안은 약속 판단과 상관없이 언제나 만든다. `LlmNotReady`·`LlmFailed`·읽지 못한 답이면 그 묶음은 빈 답으로 본다 — 가져오기는 실패하지 않는다.
- `chunks`: 작업이 `CHUNK` 이하면 하나. 넘으면 맨 위 WBS(코드의 첫 마디) 묶음을 파일 차례대로 `CHUNK` 까지 채워 나누고, 한 묶음이 `CHUNK` 를 넘으면 `CHUNK` 개씩 자른다.
- `import_propose.md`: 「어느 작업 뒤에 오는지와 종류(FS·SS·FF)만 정한다 — 간격·날짜는 코드가 계산한다」「목록의 날짜 차례와 맞지 않는 관계를 내지 않는다」「선행이 없는 작업마다 가장 직접적인 선행 하나」「빠진 작업은 분야에서 보통 있어야 하는데 목록에 없는 것만, 확실하지 않으면 내지 않는다, 기간은 근무일 추정」「까닭은 한 줄」.
- 도구: 초안이 생겼고 멈춤 요청이 없으면 `propose` → `set_proposals`. `ImportOut.proposals = {"relations": a, "activities": b, "discarded": d}`. 결과 카드 `notes` 에 한 줄: `f"선후 관계 제안 {a}개 · 빠진 작업 제안 {b}개 — 초안 검토에서 고릅니다"`(+ d > 0 이면 `f" · 맞지 않아 버린 제안 {d}개"`). a = b = 0 이고 LLM 이 실패했으면 `"제안을 만들지 못했습니다 — 가져온 일정은 그대로입니다."`

- [ ] **Step 1: 실패하는 시험** (작은 일정은 `tests/schedules.py`·`tests/harness_doubles.py`, 달력 주 6일·삼일절)

```python
@pytest.mark.parametrize("type, pred, succ, lag", [
    ("FS", ("task", "2027-03-02", "2027-03-06"), ("task", "2027-03-08", "2027-03-10"), 0),     # 토 끝 → (일) → 월 시작
    ("FS", ("task", "2027-02-25", "2027-02-27"), ("task", "2027-03-02", "2027-03-04"), 0),     # 일요일 + 삼일절을 건넘
    ("FS", ("task", "2027-03-02", "2027-03-03"), ("task", "2027-03-06", "2027-03-08"), 2),
    ("SS", ("task", "2027-03-02", "2027-03-06"), ("task", "2027-03-08", "2027-03-10"), 5),
    ("FF", ("task", "2027-03-02", "2027-03-06"), ("task", "2027-03-04", "2027-03-09"), 2),
    ("FS", ("start_ms", "2027-03-02", "2027-03-02"), ("task", "2027-03-02", "2027-03-04"), 0),  # 아침 → 아침: 같은 날
])
def test_lag_for(type, pred, succ, lag): ...
def test_accepting_every_proposal_keeps_every_date():                    # 시작 고정 작업 넷에 FS·SS·FF 제안
    after = run(accept_relations(s, out.relations), cs)
    assert {i: (r.es, r.ef) for i, r in after.rows.items()} == {i: (r.es, r.ef) for i, r in base.rows.items()}
    assert all(a.constraint is None for a in accept_relations(s, out.relations).activities if a.id in {x.succ for x in out.relations})
def test_overlapping_fs_becomes_ss_with_the_start_gap():                # 선행 3.2~3.9, 후행 3.5 시작 — LLM 답 FS
    assert (out.relations[0].type, out.relations[0].lag, out.discarded) == ("SS", 3, 0)     # 3.2 → 3.5 근무일 3, 받아들여도 날짜 그대로
@pytest.mark.parametrize("raw, why", [(후행이 선행보다 먼저 시작, "SS 로도 음수"), (서로를 가리키는 둘, "고리"), (없는 id, "없는 작업"),
                                       (선행이 이미 있는 후행, "held 아님"), (같은 후행 둘, "둘째"), (간격 400일, "MAX_LAG")])
def test_unfit_relations_are_discarded_and_counted(raw, why): assert out.relations == 남는 것 and out.discarded == 1
def test_activity_proposals_are_checked(): ...                           # od 0 · after 없는 id · 둘 다 null → 버림, wbs 는 after 의 것, id "P1"
def test_at_most_ten_activity_proposals(): ...
def test_chunks_split_by_top_wbs_over_300(): ...                         # 350개(WBS 1: 200, 2: 150) → [200, 150]
async def test_two_chunks_make_two_calls(ctx, llm, session): ...
async def test_llm_failure_gives_no_proposals(ctx, llm, session): ...    # FAIL("server") → Proposals(), 예외 없음
def test_schema_has_no_lag_or_dates(): assert "lag" not in json.dumps(PROPOSE_SCHEMA) and "start" not in json.dumps(PROPOSE_SCHEMA)
# test_import_flow.py
async def test_import_stores_proposals_on_the_draft(ctx, events, llm, session):
    assert review_of(get_draft(session, did))["proposals"]["relations"][0]["lag"] == 0 and out["proposals"] == {"relations": 1, "activities": 1, "discarded": 0}
    assert "선후 관계 제안 1개 · 빠진 작업 제안 1개 — 초안 검토에서 고릅니다" in events[-1].data["notes"]
async def test_import_succeeds_when_the_proposal_call_fails(...): ...
async def test_promised_starts_still_get_proposals_but_keep_their_snet(...):   # start_constraint true → relations 있음, 모두 release False
    assert accept_relations(s, out.relations) 의 후행 constraint == Constraint("SNET", 파일 시작일) and 날짜 그대로
```

- [ ] **Step 2~4:** 실패 확인 → 구현 → `pytest tests/agent tests/tools -q` PASS. 가져오기까지 가는 기존 시험의 대본에는 끝에 제안 답(`reply({"relations": [], "activities": []})` — `tests/import_files.py` 에 `no_proposals()`)을 더하고, LLM 호출 수를 단언하던 곳은 제안 호출 1번을 더한 값으로 고친다.
- [ ] **Step 5: 커밋** — `feat(import): LLM 제안 — 선후 관계(간격은 원본 날짜로 코드가 계산)·빠진 작업, 맞지 않는 제안은 버림`

구현 모델: fable

### Task 9: 검토 계산·API 가 제안을 넣는다

**Files:**
- Modify: `backend/app/agent/review.py`, `backend/app/programs/drafts/schemas.py`·`service.py`, `backend/app/tools/out/submit_change.py`, `backend/app/agent/proposals.py`(`Proposal.proposal_note: str | None = None` → `summary_json["proposal_note"]`, `review_note` 와 같은 방식), `frontend/src/programs/approvals/ApprovalDetail.tsx`(`review_note` 줄 아래 한 줄)
- Test: `backend/tests/agent/test_review.py`, `backend/tests/programs/test_draft_review_api.py`, `backend/tests/tools/test_submit_review.py`, `frontend/src/programs/approvals/Approvals.test.tsx`

**Interfaces:**
- Consumes: `Proposals`·`accept_relations`·`set_proposals`(Task 8), `review_of(...)["import"]`(Task 7).
- Produces:

```python
class Edits(BaseModel):                 # 더하는 칸
    relations_off: list[str] = []       # 끈 선후 관계 제안 id(기본은 모두 켜짐)
    activities_on: list[str] = []       # 켠 빠진 작업 제안 id(기본은 모두 꺼짐)
def apply_review(schedule, conditions, edits, proposals: Proposals | None = None) -> Applied
def proposal_counts(proposals: Proposals | None, edits: Edits) -> tuple[int, int]     # (일정에 들어간 제안 관계 수, 넣은 제안 작업 수)
```

- `apply_review` 차례: ① 제안 관계 — `relations_off` 에 없고 양 끝이 `edits.removed` 에 없는 것을 `accept_relations` 로 넣는다(끝이 빠진 제안은 넣지 않아 후행의 시작 고정이 남는다). ② 제안 작업 — `activities_on` 의 것을 `Activity(id, name, "task", wbs, od)` 로 넣고 `after → id`·`id → before` 를 FS 0 으로 잇는다(`after`·`before` 가 빠진 작업이면 그 쪽은 잇지 않는다). `notes` 에 `f"제안한 작업 「{이름}」을 넣었습니다."` ③ 빼기 ④ 못 박기(지금 그대로). 모듈 설명글의 「제약 칸은 건드리지 않는다」에 예외(받아들인 제안 관계 가운데 `release` 인 것의 후행 SNET 만 푼다 — 약속으로 건 SNET 은 그대로)를 적는다.
- 없는 제안 id 는 `ReviewError(f"없는 제안입니다: {id}")`. `proposals` 가 None 이고 두 칸이 비면 지금과 같은 결과다.
- 저장 요청(`_from_draft`): `apply_review(..., proposals=Proposals(**review["proposals"]))` 를 수정이 없어도 제안이 있으면 넣는다(검토 창을 열지 않고 [이대로 저장 요청]만 눌러도 켜진 선후 관계 제안이 들어간다). `review_note`(「검토에서 고침: 뺌 a · 못 박음 b」)는 지금 그대로 두고, `(c, d) = proposal_counts(…)` 로 `proposal_note` 를 따로 만든다: c > 0 이면 `f"제안한 선후 관계 {c}개 포함"`, d > 0 이면 `f"빠진 작업 제안 {d}개 포함"`, 둘 다면 ` · ` 로 잇고, 둘 다 0 이면 None(요약에 칸 없음). 승인 상세는 `summary.proposal_note` 가 있으면 `review_note` 줄 아래에 그 글을 보인다.
- 검토 API 에 더하는 칸:

```python
class ReadOut(BaseModel): od: int | None; start: date | None; finish: date | None      # 판독 값(사진·PDF 에서 읽었거나 눈금 머리글 기준으로 정한 것)
class RowOut:  read: ReadOut | None = None ; proposed: bool = False                    # proposed = 제안으로 넣은 작업(빼기는 띠에서)
class RelationOut(BaseModel):
    id: str; pred: str; succ: str; pred_name: str; succ_name: str; type: str; lag: int; reason: str
    on: bool; usable: bool                       # usable False = 한쪽 작업을 빼서 넣을 수 없음
class ActivityOut(BaseModel):
    id: str; name: str; wbs: str; od: int; anchor: str; where: str; reason: str        # anchor = after or before, where = "{after 이름} 뒤" | "{before 이름} 앞"
    on: bool; effect: int | None                 # 꺼진 것: 이것 하나를 켰을 때 완료가 밀리는 근무일(지금 고침 위에서). 켜진 것 None
class ProposalsOut(BaseModel): relations: list[RelationOut]; activities: list[ActivityOut]; discarded: int
class LinkOut(BaseModel): id: str; pred: str; succ: str; type: str; lag: int           # 지금 일정에 들어간 제안 관계
class ReviewOut:  imported: bool ; proposals: ProposalsOut | None ; links: list[LinkOut]
```

  - `imported` = `review["import"]` 가 있음. `proposals` 는 가져온 초안만(생성 초안은 None, `links` 는 `[]`). `RowOut.read` 는 `import.cells[id]`(판독 초안만).
  - 줄: 초안의 작업 + 켠 제안 작업(그 WBS 의 끝, `proposed=True`, `removable=False`, `base_start`·`base_finish` 는 계산한 시작·종료, `shift` 0).
  - 「고치기 전」(`base`)은 지금처럼 저장된 초안 그대로의 계산이다 — 제안 관계가 켜져 있어도 날짜가 같으므로 요약의 밀림은 0 이다.

- [ ] **Step 1: 실패하는 시험**

```python
# test_review.py
def test_relations_are_on_by_default_and_dates_stay(): ...          # Edits() + proposals → 관계가 일정에 있고 후행 constraint None, run 날짜 == 초안 날짜
def test_relation_turned_off_keeps_the_start_hold(): ...            # relations_off=["r1"] → 관계 없음, constraint SNET 그대로
def test_promised_snet_is_not_released(): ...                       # release False 제안 → 관계는 들어가고 후행 constraint 는 SNET 그대로, 날짜 그대로
def test_activity_turned_on_is_inserted_between(): ...              # activities_on=["P1"] → P1 있음, after→P1·P1→before FS 0, 완료가 od 만큼 밀림
def test_activity_off_again_is_the_original(): assert apply_review(s, cs, Edits(), p).schedule == apply_review(s, cs, Edits(activities_on=[]), p).schedule
def test_relation_to_a_removed_activity_is_not_applied(): ...       # removed=[pred] → 그 제안 관계 없음, 후행 SNET 남음, 날짜 그대로
def test_unknown_proposal_id(): ...                                 # "없는 제안입니다: r9"
def test_without_proposals_nothing_changes(): assert apply_review(s, cs, Edits()) == Applied(s, list(cs), [])
def test_proposal_counts(): assert proposal_counts(p, Edits(relations_off=["r1"], activities_on=["P1"])) == (len(p.relations) - 1, 1)
# test_draft_review_api.py
def test_imported_draft_shows_proposals(client, session, admin):
    body = client.get(...).json()
    assert body["imported"] and body["proposals"]["relations"][0]["on"] and len(body["links"]) == 1
    assert body["proposals"]["activities"][0]["on"] is False and body["proposals"]["activities"][0]["effect"] == 5
def test_put_relation_off_keeps_dates(...): ...                     # rows 의 start·finish 가 GET 과 같다, links == []
def test_put_activity_on_recomputes(...): ...                       # rows 에 P1(proposed true), summary.finish_shift == 5, 그 제안의 effect None
def test_read_values_ride_on_rows(...): ...                         # 판독 초안 → row["read"] == {"od": 5, "start": "2027-03-02", "finish": …}, 표 초안 → None
def test_generated_and_old_drafts_have_no_proposals(...): ...       # proposals None · imported False · links [] (review_json NULL 인 옛 줄 포함)
def test_bad_proposal_id_422(...): ...
# test_submit_review.py
def test_submit_applies_relations_that_are_on_by_default(...):      # 고침 없이 저장 요청 → snapshot 관계에 제안 관계
    assert row.summary_json["proposal_note"] == "제안한 선후 관계 1개 포함" and "review_note" not in row.summary_json
def test_submit_with_activity_on(...): ...                          # proposal_note == "제안한 선후 관계 1개 포함 · 빠진 작업 제안 1개 포함"
def test_submit_with_every_relation_off_has_no_proposal_note(...): ...
def test_submit_text_without_proposals_is_unchanged(...): ...       # review_note == "검토에서 고침: 뺌 1 · 못 박음 1", proposal_note 없음
```
```tsx
it('승인 상세에 「제안한 선후 관계 2개 포함 · 빠진 작업 제안 1개 포함」이 보인다', …)   // Approvals.test.tsx — summary.proposal_note
```

- [ ] **Step 2~4:** 실패 확인 → 구현 → `pytest tests/agent/test_review.py tests/programs tests/tools -q` PASS, `npx vitest run src/programs/approvals`·`npx eslint src/programs/approvals` PASS.
- [ ] **Step 5: 커밋** — `feat(review): 검토 계산·API 가 제안(선후 관계 켜짐·빠진 작업 꺼짐)을 넣는다 · 승인 요약에 제안 포함 줄`

구현 모델: opus

### Task 10: 화면 — 확인 카드 두 꼴 · 결과 카드 알림 · 「판독」·「제안」 칩 · 맞춤 단추 끔

**Files:**
- Modify: `frontend/src/programs/chat/cards/ScheduleFileCard.tsx`·`ResultCard.tsx`·`cards2.css`·`cards2.test.tsx`, `frontend/src/shared/draftReview.ts`, `frontend/src/programs/draft-review/reviewApi.ts`·`ReviewList.tsx`·`DraftReview.tsx`·`rows.ts`·`testKit.ts`·`DraftReview.test.tsx`·`review.css`

**Interfaces:**
- Consumes: 확인 카드 data(Task 4·7), 결과 카드 `notes`(Task 5·8), 검토 API 의 새 칸(Task 9).
- Produces (`shared/draftReview.ts` — 서버 칸 이름 그대로): `Row.read: { od: number | null; start: string | null; finish: string | null } | null`, `Row.proposed: boolean`, `Edits.relations_off: string[]`·`activities_on: string[]`, `RelationProposal`·`ActivityProposal`·`Proposals`·`Link` 타입(Task 9 의 `RelationOut`·`ActivityOut`·`ProposalsOut`·`LinkOut`), `Review.imported: boolean`·`proposals: Proposals | null`·`links: Link[]`. `reviewApi.ts` 가 새 타입을 다시 내보낸다.
- 확인 카드(`method` 가 없는 옛 카드는 지금 모양 그대로):
  - 첫 줄: `{method} · 작업 {rows}개`, 판독이면 그 앞에 배지 「판독」.
  - `찾은 칸: …` · `빠진 칸: …`(지금의 「찾은 열」「비어 있는 열」 줄을 이 글로).
  - `skipped` 가 있으면 `건너뛴 줄 {합}개 — {까닭} {n} · …`.
  - `notes` 는 3줄까지, 넘으면 「알림 모두 보기 ({n})」 단추로 편다.
  - 판독이면 미리 보기 표(이름·기간·시작·종료, 앞 10줄 — 이름은 넘치면 말줄임 + title, 빈 칸은 「–」)와 그 아래 「판독한 값입니다 — 가져온 뒤 초안 검토에서 확인하세요」.
  - 단추와 단추 글(`네, 확인했으니 이 파일(#n)을 일정 초안으로 가져와 줘.`)은 그대로.
- 결과 카드: `data.notes` 가 있으면 요약 아래 흐린 글 줄로(4줄까지).
- 검토 창:
  - 칩 「판독」(`row.read` 가 있음, title `판독한 값(사진·PDF 에서 읽었거나 눈금 머리글 기준) — 기간 {od}일 · 시작 {start} · 종료 {finish}`, 없는 값은 「없음」) · 칩 「제안」(`row.proposed`). 제안 줄의 빼기 체크는 꺼져 있고 title 「제안 띠에서 끕니다」.
  - `rows.isChanged` 는 `proposed` 줄도 고친 것으로 본다.
  - 바닥: `data.imported` 면 [에이전트에게 맞춰 달라고 하기]가 꺼지고 title 「파일에서 가져온 초안은 맞춰 달라고 할 수 없습니다 — 파일의 기간을 바꾸지 않습니다」. [처음 초안으로 되돌리기]는 `relations_off`·`activities_on` 이 있어도 켜진다.
  - `testKit.ts` 의 예시 `Review` 에 새 칸의 기본값(`imported: false`, `proposals: null`, `links: []`, 줄마다 `read: null`·`proposed: false`, `edits` 의 두 목록)을 넣고, 가져온 초안 예시 `importedReview`(판독 줄 2 · 제안 관계 3(하나는 꺼짐, 하나는 `usable: false`) · 제안 작업 2 · links 1)를 더한다.

- [ ] **Step 1: 실패하는 시험**

```tsx
// cards2.test.tsx
it('표 확인 카드에 읽은 방법·건너뛴 줄이 보인다', …)        // "표에서 읽음 · 머리줄 4행 · 작업 8개", "건너뛴 줄 1개 — 건너뛸 줄(B열이 빔) 1"
it('판독 카드에 배지·미리 보기 10줄·안내 글이 보인다', …)   // "판독한 값입니다 — 가져온 뒤 초안 검토에서 확인하세요", 표 줄 수 10
it('알림이 3줄을 넘으면 접힌다', …)
it('옛 카드(method 없음)는 지금 모양', …)
it('단추 글은 그대로다', …)                                  // send("네, 확인했으니 이 파일(#7)을 일정 초안으로 가져와 줘.")
it('결과 카드에 notes 가 보인다', …)
// DraftReview.test.tsx
it('판독 줄에 「판독」 칩과 읽은 값 title', …)
it('제안으로 넣은 줄은 「제안」 칩이고 빼기 체크가 꺼져 있다', …)
it('가져온 초안은 [에이전트에게 맞춰 달라고 하기]가 꺼져 있다', …)   // 위반이 있어도 disabled, title 글
it('제안을 고친 것이 있으면 [처음 초안으로 되돌리기]가 켜진다', …)
```

- [ ] **Step 2~4:** 실패 확인 → 구현 → `npx vitest run src/programs/chat src/programs/draft-review` PASS, `npx eslint src/programs/chat src/programs/draft-review src/shared`·`npm run typecheck` 0건.
- [ ] **Step 5: 커밋** — `feat(import): 확인 카드(표·판독) · 결과 카드 알림 · 검토 창 판독·제안 칩`

구현 모델: opus

### Task 11: 화면 — 「제안」 띠와 간트 관계선

**Files:**
- Create: `frontend/src/programs/draft-review/ProposalStrip.tsx`·`ProposalStrip.test.tsx`
- Modify: `frontend/src/programs/draft-review/DraftReview.tsx`·`useReview.ts`·`ReviewList.tsx`·`ReviewGantt.tsx`·`ReviewGantt.test.tsx`·`review.css`

**Interfaces:**
- Consumes: `Review.proposals`·`links`·`Edits.relations_off`·`activities_on`(Task 10), `shared/gantt/Links` 의 `Links`·`LinkItem`.
- Produces:

```ts
// useReview.ts 에 더함 — 지금의 edits 에 얹어 PUT 한다
setRelation(id: string, on: boolean): void
setAllRelations(on: boolean): void          // usable 한 것만
setActivity(id: string, on: boolean): void
// ProposalStrip.tsx
export default function ProposalStrip(props: { proposals: Proposals; readOnly: boolean;
  onRelation(id: string, on: boolean): void; onAllRelations(on: boolean): void; onActivity(id: string, on: boolean): void; onGo(activityId: string): void })
// ReviewGantt.tsx
export function linkItems(rows: VisibleRow[], links: Link[], scale: Scale): LinkItem[]
```

- 띠는 요약 띠 바로 아래. `proposals` 가 null 이거나(생성 초안) 두 목록이 비고 `discarded` 가 0 이면 그리지 않는다.
  - 접힌 글: `선후 관계 제안 {n}개(켜짐 {k}) · 빠진 작업 제안 {m}개(켜짐 {j})` + (`discarded > 0` 이면 ` · 버린 제안 {d}개`) + [펼치기]/[접기].
  - 펼치면 두 묶음(제목 「선후 관계 제안」 옆 [모두 켜기] [모두 끄기], 「빠진 작업 제안」). 묶음 상자는 높이 220px 까지이고 그 안에서 스크롤한다. 두 묶음의 줄이 합쳐 20개를 넘으면 위에 찾기 칸(이름·까닭).
  - 관계 줄: `☑ {pred_name} → {succ_name}` · `{type} +{lag}` · `까닭: {reason}`. `usable` 이 아니면 체크가 꺼지고 title 「뺀 작업에 이어진 제안입니다」.
  - 작업 줄: `☐ {name} ({od}일, {where})` · `까닭: {reason}` · 꺼져 있으면 `켜면 준공 {+n|−n}일`(0 이면 `켜면 준공 그대로`).
  - 이름·까닭은 넘치면 말줄임 + title. 줄(체크 밖)을 누르면 `onGo(succ | anchor)`.
  - `readOnly`(status 가 open 이 아님)면 체크와 두 단추가 모두 꺼진다.
- `onGo`: 찾기 글과 「고친 것만」을 비우고 그 작업의 WBS 묶음을 편 뒤 목록을 그 줄로 스크롤하고 2초 동안 `is-focus` 로 칠한다.
- 관계선: `linkItems` — `links` 가운데 양 끝 줄이 지금 보이는(뺀 줄 아님) 것만. `from`·`to` 는 `{x, w, row}`(작업은 `barRect`, 마일스톤은 ◆ 자리에 `w: 0`, `row` 는 보이는 줄 차례), `key` 는 `${pred}>${succ}:${type}`, `critical: false`, `title` 은 `${선행 이름} → ${후행 이름} ${type}+${lag} (제안)`. `Body` 가 막대보다 먼저 `<Links items={…} rowH={ROW_H} />` 를 그린다. 범례에 「제안한 선후 관계」 한 칸.

- [ ] **Step 1: 실패하는 시험** (`testKit.importedReview`)

```tsx
// ProposalStrip.test.tsx
it('접힌 띠에 수가 보인다', …)                       // "선후 관계 제안 3개(켜짐 2) · 빠진 작업 제안 2개(켜짐 0)"
it('생성 초안에는 띠가 없다', …)                     // proposals null → 「제안」 글 없음
it('관계 체크를 끄면 PUT 에 relations_off', …)       // body.relations_off == ["r2", "r1"] 꼴(이미 꺼진 것 + 새로 끈 것)
it('작업 체크를 켜면 PUT 에 activities_on', …)
it('[모두 끄기]는 쓸 수 있는 관계를 모두 끈다', …)
it('쓸 수 없는 관계는 체크가 꺼져 있다', …)
it('꺼진 작업 줄에 「켜면 준공 +5일」', …)
it('20줄을 넘으면 찾기 칸이 생기고 거른다', …)
it('줄을 누르면 목록이 그 작업으로 간다', …)         // 그 줄에 is-focus, 접혀 있던 묶음이 펴짐
it('승인 대기 초안은 체크가 모두 꺼져 있다', …)
// ReviewGantt.test.tsx
it('켜진 제안 관계가 선으로 보인다', …)              // [data-link="A>B:FS"] 1개
it('한쪽 줄이 접혀 안 보이면 선을 그리지 않는다', …)
```

- [ ] **Step 2~4:** 실패 확인 → 구현 → `npx vitest run src/programs/draft-review` PASS, `npx eslint src/programs/draft-review`·`npm run typecheck` 0건.
- [ ] **Step 5: 커밋** — `feat(draft-review): 「제안」 띠(선후 관계·빠진 작업) · 간트 관계선`

구현 모델: opus

### Task 12: 웹 묶음 · 하네스 목록 · FHD 확인 · 사진 시험 파일 · 실제 Liner 는 PM

**Files:**
- Modify: `backend/app/web/`(`scripts/build-web.sh` 결과), `backend/app/programs/devconsole/harness_live.py`, `backend/tests/programs/test_devconsole_harness.py`, `backend/tests/fixtures/import/photo_schedule.png`

- [ ] **Step 1: 하네스 목록** — `H-IMP-01` 의 글에서 「승인함」을 「결과 카드에서 멈춤」으로 고치고, 같은 꼴의 줄 `H-IMP-02`(묶음 「가져오기·생성」, 제목 「그림·PDF 는 확인한 읽기로만 가져오고 한 턴에 사진 한 장」, code `app/tools/generate/import_schedule.py · app/agent/loop.py:ONE_PICTURE`)를 더한다. 실행기는 대본 LLM 으로 「확인 없이 그림 가져오기 → 거절 글」을 보인다. `pytest tests/programs -q -k harness` PASS.
- [ ] **Step 2: 묶음·전체 시험** — `scripts/build-web.sh` → `backend/app/web` 갱신. `cd backend && .venv/bin/python -m pytest -q`(전체, 약 22분 — Global Constraints 의 기준선 3건 밖의 실패 0), `cd frontend && npx vitest run && npx eslint src && npm run typecheck` PASS(`npm run lint` 는 `.sop-pw.mjs` 오류 6건 때문에 쓰지 않는다). basetemp 삭제. Playwright e2e 를 돌린다면 기준선 실패(devconsole-points·contacts)와 한 서버에서 이어 돌 때의 연쇄 실패를 빼고 새로 깨진 것만 본다.
- [ ] **Step 3: 격리 사본에서 띄우기** — 실서버가 아닌 임시 데이터 폴더(`<scratchpad>/import-data`, `python -m app.seed demo v3`)와 포트 8215·5605 로 이 브랜치를 띄운다(`CHRONOS_OUTREACH_WORKER=off`, 화면은 `CHRONOS_API_URL=http://127.0.0.1:8215`). LLM 연결은 PM 이 그 사본의 설정 화면에서 넣는다(키를 받거나 복사하지 않는다).
- [ ] **Step 4: 사진 시험 파일** — ①의 표(제목 3줄 + 머리줄 + 작업 8줄)를 HTML 표로 그려 playwright 로 찍은 PNG(폭 1200px, 300KB 이하)로 `photo_schedule.png` 를 바꾼다. 백엔드 시험은 내용을 읽지 않으므로 그대로 통과한다(`pytest tests/tools/test_import_flow.py -q`).
- [ ] **Step 5: FHD 스크린샷**(1920×1080, playwright — 초안·카드는 시험과 같은 방법으로 DB 에 직접 넣는다): ① 표 확인 카드(①, 건너뛴 줄·알림) ② 판독 확인 카드(미리 보기 10줄) ③ 가져온 결과 카드(알림 줄 + 두 단추) ④ 검토 창 — 「제안」 띠 접힘 ⑤ 띠 펼침(관계 23 · 작업 4, 찾기 칸) + 간트 관계선 ⑥ 빠진 작업 하나를 켠 뒤(준공 밀림, 「제안」 칩) ⑦ 판독 초안의 「판독」 칩과 꺼진 맞춤 단추 ⑧ 작업 80개 가져온 초안에서 띠와 목록. 넘침·잘림이 없는지 본다.
- [ ] **Step 6: 실제 Liner 확인은 PM 에게 넘긴다** — 순서를 PR 보고서에 적는다: 다섯 파일을 한 번씩 올려 확인 카드 → 가져오기 → 검토. 볼 것: ③ 색칠 간트의 양식 판단(눈금 열 범위·단위·제목의 연도로 정한 anchor_date)과 제목에서 연도를 지운 사본에서 시작 연·월 질문 카드가 뜨는지, ⑤ 사진 판독의 틀린 칸 수(읽은 행을 ①과 대조), 결과 카드의 「원본 날짜와 같습니다」, 선후 관계·빠진 작업 제안이 쓸 만한지, 표 파일 확인의 LLM 호출이 2번인지(개발 콘솔).
- [ ] **Step 7: 커밋** — `build(web): 양식 불문 가져오기 화면 묶음 · 하네스 목록 H-IMP-02 · 사진 시험 파일`

구현 모델: opus

### Task 13: 마무리 — spec 바로잡기 · PR 보고서 · 업데이트 내역

- [ ] **Step 1:** `docs/superpowers/specs/2026-11-30-import-any-design.md` 에 Global Constraints 의 「spec 과 다르게 정한 곳」 일곱을 해당 절에 한 줄씩 적는다. `docs/superpowers/specs/2026-11-29-draft-review-design.md` 의 「가져오기 흐름은 바꾸지 않는다」류의 줄이 있으면 「가져온 초안도 검토를 거친다(2026-11-30)」로 고친다.
- [ ] **Step 2:** 전체 시험·린트·타입 검사 다시(Task 12 Step 2 와 같은 명령). 결과 줄을 그대로 보고서에 붙인다.
- [ ] **Step 3:** `git diff main...HEAD > ~/reports/pr_<YYYYMMDD_HHMM>.diff`, `git log --oneline main..HEAD > ~/reports/pr_<…>_commits.txt`, `~/reports/pr_<…>.md`(요약 · diff 경로 · 영향 — `read_table`·`convert`·`apply_review`·`create_draft`·`result_card`·`schedule.import` 의 호출처를 grep 출력으로 · 시험 로그 · 검토 요청과 불확실한 점: 가져온 뒤 자동으로 승인함에 가지 않는 것, 선행 없는 작업에 시작 고정이 걸리는 것, 「이대로 저장 요청」만 눌러도 켜진 선후 관계 제안이 저장되고 승인 요약에 그 수가 적히는 것, 겹치는 FS 제안을 SS 로 바꾸는 것, 선행이 있는 작업의 원본 날짜 차이는 고정하지 않고 알리기만 하는 것, 눈금이 글인 간트의 날짜는 LLM 이 판단한 시작일 기준의 판독 값인 것(월 눈금에 주 4칸처럼 칸 수와 달력이 어긋나는 양식의 정확도), PM 의 실제 Liner 확인 순서).
- [ ] **Step 4:** `deploy/updates.jsonl` 한 줄(새 기능: 양식 불문 엑셀·사진·PDF 가져오기 · 확인 카드 · 제안 띠 / 주의: 가져온 초안이 승인함으로 바로 가지 않음)은 **배포할 때** 붙인다 — 실서버·심사 서버 배포와 푸시는 PM 확인 뒤.
- [ ] **Step 5: 커밋** — `docs: 가져오기 spec 바로잡기`

구현 모델: sonnet
