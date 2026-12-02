# 보고서 보강 — 연결 자료 13가지 · 보고 기간 · 블록 배치 Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** 보고서가 다른 창이 이미 계산한 값(마일스톤 추적 · 이행률과 편차 · 조건 · 지연 · 비교판 · 관리 포인트 등 13가지)을 그대로 받아 싣고, 보고 기간이 자료를 거르며, 블록을 전체/절반 너비로 놓고 끌어 옮길 수 있게 한다 — 화면 · PDF · Word 가 같은 `blocks_json` 하나를 그리고, 옛 보고서와 옛 양식은 그대로 열린다.

**Architecture:** 보고서 안에 연결 자료 **등록부**(`reports/registry.py` — 이름표)와 **만들개**(`reports/bindings/<id>.py` — `build(sec, ctx) -> ReportBlock`)를 둔다. 만들개는 「맥락」(`Ctx` — 공정률 · 일정 view · 마일스톤 · 지연 묶음을 한 번씩만 읽어 나눠 준다)에서 값을 받아 **고르고 자르고 글로 바꾸기만** 한다. 생성기의 옛 `if` 사슬(10가지)은 그대로 두고, 사슬에 들어가기 전에 새 블록을 미리 만들어(자료 읽기 → commit → LLM) 사슬 끝의 「직접 입력」 앞에서 끼운다. 학습기의 규칙표 · 값 목록 · 프롬프트와 화면 고르개는 모두 등록부에서 나온다. 나란히 놓임은 저장하지 않는다 — 블록에 `width` 만 두고 그릴 때 짝 규칙 하나(서버 `layout.py` · 화면 `pairing.ts`, 같은 벡터 JSON)로 정한다.

**Tech Stack:** FastAPI · SQLAlchemy/SQLite · pydantic v2 · 표준 라이브러리(`zipfile` · `xml.etree` · `re`) · pytest / React 19 · TypeScript · zustand · vitest · Playwright(스크린샷 · `page.pdf`) · LibreOffice(`/opt/homebrew/bin/soffice` — 내보낸 Word 가 열리는지 볼 때만). **새 의존성 없음** — 끌어 옮기기는 포인터 이벤트로 만든다(설계 5.3).

**Spec:** `docs/superpowers/specs/2026-12-02-reports-enhancement-design.md`(9662bb0, 권위) — **3절 전부**(3.1 공통 규칙 · 3.2 보고 기간 · 3.3 항목 13 · 3.4 겹침 · 3.5 기본 양식 · 3.6 요약 글과 수 대조)와 **5절 전부**(배치), 2절의 실패 조건, 6절의 등록부, 8절의 한계. 용어는 `docs/superpowers/specs/2026-12-02-milestone-widget-design.md` 3절이 규범이다.

**이 계획에 없는 것:** 설계 4절(양식 학습) — 첫 부분은 구현 · 배포됐고(`docx_reader.py` · `learn_outline.py` · `learner.py` · `LearnReportPanel.tsx`), 대화 길(4.4)은 `docs/superpowers/plans/2026-12-02-report-template-learning.md` Task 6 · 8 이 맡는다. 이 계획이 학습기에 손대는 것은 **새 연결 자료를 등록부 · 규칙표 · 프롬프트 · 패널 이름표에 올리는 것**뿐이다.

## 계획이 정한 것(PM 이 바꿀 수 있음)

설계 9절은 PM 이 손대지 않고 승인했다. 추천이 있는 것은 추천대로, 없는 것은 본문이 이미 적은 가장 작은 안으로 정했다.

| # | 정한 것 | 틀렸을 때 드는 것 |
|---|---|---|
| 1 | 보고 기간 기본값 = 기준일이 든 **달력 달 · 분기**(9-1 추천) | `period.default_range` 한 함수 + 시험 넷 |
| 2 | 첫 보고서의 ⑪ = **Plan 과 견준다**(9-2 추천) | ⑪ 만들개의 갈래 하나를 한 줄 글로 |
| 3 | ⑯ 날씨 = **가장 작은 안**(붙은 평년 통계 근거를 글 그대로, 9-3 추천). 기상청을 부르지 않는다 | 빼려면 등록부 한 줄 · 만들개 파일 하나 삭제 |
| 4 | 기본 양식에서 마일스톤 표 → ①, 월간 지연 표 → ⑥ 으로 **바꾼다**. 옛 것은 고르개에 남고 ⑩ 은 기본에서 뺀다(9-4 추천) | `templates_builtin.py` 의 줄 차례 |
| 5 | 실제 회사 보고서 파일(9-5, 추천 없음) = **받지 않은 것으로 하고 지금 견본**(`backend/tests/fixtures/reports/`)으로 시험한다 | 받으면 그 파일의 기대값 시험 하나를 Task 28 에 더한다 |
| 6 | 묶음 차례(9-6) = **A 틀과 기한 보고 → B 기간과 달라진 것 → C 나머지 다섯과 학습 → D 배치**. 설계 7절과 달리 ⑧ 위험 등급을 A 로 당겼다(기본 양식에서 ② 옆 자리이고, D 가 A 에만 기대게 하려고) | 묶음 사이에 Task 를 옮기는 것뿐 — D 는 A 다음이면 언제든 된다 |
| 7 | 새 블록의 글에서 설계의 「약속」 · 「기준 계획」은 마일스톤 위젯 설계의 말 **「기한」 · 「Plan」** 으로 적는다(①은 서버 글 그대로, ② · ⑪ · ⑭ 와 고르개 묶음 이름 「기한·마일스톤」) | 만들개의 글 상수 대여섯 개 |
| 8 | 표 모양에 설계 3.1 에 없는 칸 둘: `note`(표 아래 한 줄 — ⑪ 의 「크리티컬 n → m」, ⑥ · ⑩ 의 표마다 빈 글) · `row_links`(⑦ 의 주소) | 칸을 빼고 그 글을 `lead` 에 붙이면 된다(그리개 세 곳) |
| 9 | ① 의 「Plan 대비」 칸은 공정률 값을 id 로 짝짓지 않고 마일스톤 서버의 `plan_delta_text` 를 쓴다(같은 `forecast_delta` 의 값 — 위젯 계획이 더한 칸) | ① 만들개의 칸 하나 |
| 10 | [에이전트에게 고쳐 달라고 하기]의 수 대조에서 허락하는 글 = **기존 본문 + 사용자의 지시 + 공정 수치**(설계는 생성 때의 허락 글만 적었다) | `revise_block_text` 의 허락 글 한 줄 |
| 11 | ③ 주공정 · ⑭ 기간 안의 실적은 **작업(task)만** 싣는다(마일스톤은 ①) | 만들개의 거름 한 줄 |
| 12 | 줄 상자는 **grid 2열**로 시작하고, Task 36 의 PDF 확인에서 `break-inside` 가 듣지 않으면 flex 로 바꾼다(설계 5.4 가 맡긴 것) | CSS 세 줄 |

## 묶음과 결선(2026-12-05)

묶음은 차례대로 하되 **어느 묶음에서 멈춰도 그때까지가 배포할 수 있는 상태**다(묶음마다 끝에 확인 Task). 기대는 것: B → A, C → A(⑦ 은 Task 10 의 `Ctx.conditions`), D → A.

결선의 3분 시연 문장은 「약속한 날짜를 지키고 있는가를 발주처·경영진에게 보고한다」이다. 이 문장에 바로 답하는 것은 **묶음 A** 다 — 보고서를 열면 ① 마일스톤 추적(기한 대비 · Plan 대비가 한 표에) · ② 이행률과 편차 · ⑧ 위험 등급 · ⑤ 조건 점검 · ④ 관리 포인트가 기본 양식에 들어 있고, 화면 · PDF · Word 가 같은 수를 보인다. 그다음 값진 것은 **묶음 B** 다(「지난 보고 이후 무엇이 달라졌나」 · 「늦은 것을 어떻게 되찾나」 · 지어낸 수 막기 — 심사 질문에 답할 거리). 묶음 D(절반 너비 · 끌기)는 눈에 띄지만 시연 문장과는 멀고, 묶음 C 는 결선 뒤로 밀어도 잃는 것이 가장 적다. **권고: 결선 전에 A, 시간이 남으면 B.**

## Global Constraints

- **이 계획은 마일스톤 위젯 계획(`docs/superpowers/plans/2026-12-02-milestone-widget.md`)을 다 한 뒤에 실행한다.** ① 은 그 계획이 바꾼 서버 글(`status_text` · `kind_label` · `reason` · `summary.headline`/`detail`)과 더한 칸(`RowOut.deadline` · `deadline_delta_text` · `plan_delta_text`), 11칸이 된 `book_milestones.MILESTONE_HEAD` 를 **실행할 때** 받아 쓴다 — 마일스톤 낱말을 보고서 쪽에 베껴 적지 않는다. Task 7 의 첫 걸음이 이 전제를 확인하고, 안 맞으면 멈춘다.
- 브랜치는 **지금 체크아웃된 브랜치**(계획을 쓸 때 `fix/upload-hardening` — 설계가 적은 `fix/flow-test-r1` 이 아니다). 다른 에이전트가 같은 브랜치에서 일한다 — 커밋은 **자기 경로만** `git add <경로>`, `git commit --amend` · stash · reset · `checkout --` · restore · clean · 푸시 금지. 작업 트리의 `docs/contest/assets/…` 와 `backend/app/files/…` 의 고친 파일은 남의 것이다.
- **보고서의 수는 코드가 계산한다. LLM 은 서술 문단만 쓰고 그 안의 수는 코드 값과 대조한다**(설계 2절 · 3.6). 새 13가지에는 LLM 이 쓰는 글이 없다 — `lead` 한 문장도 코드가 만든다.
- **새 계산을 만들지 않는다**(설계 2절 · 3.1). 만들개는 받은 값을 고르고 자르고 글로 바꾸기만 한다. 연결 자료마다 「블록의 값 = 그 함수가 돌려준 값」 시험 하나.
- **한 번만 읽는다**: 한 보고서를 만드는 동안 같은 함수는 한 번(`Ctx` 가 기억). 양식에 없는 연결 자료의 함수는 부르지 않는다.
- **읽지 못했을 때**: 블록마다 따로 잡는다. 그 블록만 「자료를 읽지 못했습니다 — {까닭}」 한 줄이 되고 나머지는 만들어진다. 까닭은 서버의 한국어 오류 글 그대로다.
- **사용자의 단추 없이는 저장 · 내보내기 하지 않는다.** 차례 · 너비를 바꾼 것은 [내용 저장] · [양식 저장]을 눌러야 남는다. 끌어 놓는 것만으로 서버에 쓰지 않는다.
- **색만으로 상태를 말하지 않는다** — 글 + 모양 글자(▲ ◐ ● ✓). Word 는 글과 모양만으로 읽힌다.
- **화면 · PDF · Word 는 같은 `blocks_json` 을 그린다.** 연결 자료마다, 그리고 배치에, 출력마다 시험 하나(아래 「세 출력 시험」).
- **옛 것이 그대로 열린다**: `ReportBlock` · `TemplateSection` 의 새 칸은 모두 기본값이 있다. 연결 자료 id 는 더하기만 하고 지우거나 이름을 바꾸지 않는다. 옛 블록(새 칸이 없는 것)의 HTML 본문과 Word `document.xml` 은 이 계획 앞뒤로 **글자 하나 다르지 않다**(Task 1 의 고정 시험).
- 설계가 못 박은 값: 줄 수 상한 ① 20 · ③ 20 · ④ 15 · ⑤ 12 · ⑥ 지연 12 / 안 5 · ⑦ 15 · ⑨ 15 · ⑩ 지연 12 / 안 6 · ⑪ 15 · ⑭ 20 · ⑯ 5 / 「외 {n}개」 / 항목 수 상한 24(`learn_outline.MAX_SECTIONS`) / 종이 폭 720px · 나란한 두 칸 사이 16px · 560px 미만이면 한 칸 / 손잡이 28px · `aria-label="{제목} 옮기기"` / 절반 차트 폭 320(전체 640) / A4 세로 본문 178mm.
- 설계가 못 박은 글은 그대로(용어만 표 7번대로): 「자료를 읽지 못했습니다 — {까닭}」 · 「첫 보고 — Plan 과 견줍니다」 · 「지난 보고 이후 일정이 바뀌지 않았습니다(v{n})」 · 「지난 보고 때의 일정(v{n})을 계산할 수 없어 견주지 못했습니다」 · 「기간 시작 때의 버전이 없어 진도 변화는 싣지 않았습니다」 · 「지어낸 수가 있어 반영하지 않았습니다: {수}」 · 「절반 · 짝 없음(전체로 보임)」 · 「표가 넓어 절반으로 줄일 수 없습니다」 · 「{제목} — {n}번째로 옮김」 · 메뉴 「위로 · 아래로 · 맨 위로 · 맨 아래로」 · 「양식이 바뀌어 항목이 달라질 수 있습니다」. 항목마다의 빈 글은 그 Task 에 적었다.
- **절반을 허락하는 연결 자료**(설계 5.5 — 칸 수로 셈하지 않고 등록부가 갖는다): 요약 글 · 직접 입력 · KPI · ② · ⑧ · ⑤ · ⑯ · S-커브 · SPI 추이. 나머지는 늘 전체다 — `half` 가 저장돼 있어도 전체로 그린다.
- **짝 규칙**(설계 5.1 — 화면 · PDF · Word 가 같은 규칙 하나): 블록을 차례대로 보며 절반 다음이 바로 절반이면 둘을 한 줄로 묶는다. 묶인 둘째는 다음 짝의 첫째가 되지 못한다. 혼자 남은 절반은 어디서나 전체 너비로 그린다.
- 시험은 **실제 LLM 을 부르지 않는다**(`LlmClient.chat` 을 대본으로 바꾸거나 `CHRONOS_FAKE_LLM=1`). 시험 입력은 **작게**(작업 여섯 개짜리 `tests/milestone_kit.py` 일정이면 충분 — 부하 · 크기 탐침을 만들지 않는다).
- `.env` 를 읽지 않는다. 비밀 값 · 개인 정보 · 실제 회사 이름을 저장소에 넣지 않는다(공개 저장소다) — 시험 자료의 이름 · 주소는 가상이고 근거 주소는 `https://example.com/…`.
- 실서버 포트 **8210 · 5600**(과 6333 · 8220 · 8215 · 5605), `~/projects/chronos/data` 를 건드리지 않는다. 화면 확인은 격리 사본 **8218 · 5608**(`~/reports/chronos_보고서_조사_20261201/scripts/` 의 `up.sh` · `down.sh` · `run.sh` · `seed_kit.py` · `playwright.window.config.ts`, `CHRONOS_FAKE_LLM=1`)에서만 한다. 새 spec 파일도 그 폴더에 둔다(저장소 밖).
- 화면 검수 네 가지: 1920×1080 에서 넘침 · 잘림 · 가로 스크롤 없음 / 긴 목록은 분류 + 찾기(고르개 23가지는 `<optgroup>` 여섯 묶음, 종이의 긴 표는 줄 수 상한 + 「외 n개」) / 기계 출력은 묶어 보기 / **FHD 스크린샷이 증거**.
- 줄 수(`python scripts/check_lines.py .`): `backend/app` 파일 400 권장 · 800 상한, 함수 50 · 100 / `frontend/src` 파일 300 권장 · 600 상한, 함수 100. `generator.py`(554줄) · `reportsController.ts`(528줄) · `reports.css`(885줄)에는 줄을 되도록 더하지 않는다 — 새 것은 새 파일에. `src/programs/<a>` 는 다른 `src/programs/<b>` 를 import 하지 않는다.
- 화면 글 · 오류 글 · 주석은 한국어. 전체 시험과 화면 묶음(`backend/app/web`, `scripts/build-web.sh`) 다시 빌드 · 배포는 controller 가 한다 — 이 계획은 `backend/app/web` 을 손대지 않는다.

**명령 줄임** — 아래 Task 의 「Run」 은 이 둘이다.
- `PT <경로>` = `cd backend && .venv/bin/python -m pytest <경로> -q --basetemp=<scratchpad>/pt ; rm -rf <scratchpad>/pt`
- `VT <경로>` = `cd frontend && npx vitest run <경로>`
- 꼴 확인(Task 마다 커밋 전): `cd backend && .venv/bin/python -m ruff check app tests` · `cd frontend && npm run typecheck && npx eslint src`

## Review Focus

1. **마일스톤이 스무 개를 넘고 위험한 것이 뒤쪽 묶음에 있는 일정** → ① 이 20줄에서 자를 때 「▲ 지연 전망」 줄이 빠지면 보고서가 「다 지킨다」로 읽힌다. 기대: 완료 줄부터 빠지고, 빠진 수는 「외 n개」, `lead` 의 수는 줄이지 않는다 → Task 7(`test_cut_drops_done_rows_first`).
2. **연결 자료 하나가 예외를 던지는 일정**(옛 버전이 계산되지 않음 · 만회안 하나가 422 · 조건 저장 글이 깨짐) → 보고서 전체가 500 이 되면 실패다. 기대: 그 블록만 한 줄, 나머지는 만들어지고 세션이 다음 블록에 쓸 수 있는 상태다 → Task 4(`test_one_broken_builder_does_not_stop_the_report`) · Task 16(`test_uncomputable_previous_version`) · Task 18(`test_uncomputable_scenario_keeps_the_delay_table`).
3. **수가 든 사용자 글**(특기사항 「3층 타설 완료」 · 기간 이름 「2027년 3월」 · 양식의 기억 규칙) → 수 대조가 사용자가 준 수까지 지어낸 수로 잡으면 요약이 늘 자동 문안이 된다. 기대: 넘겨준 사실 · 기간 이름 · 추가 메모의 수는 허락 → Task 19(`test_numbers_from_the_note_and_period_are_allowed`).
4. **근거 줄의 주소가 `javascript:` · `data:` 이거나 제목에 `<` 가 있는 것**(⑦ — 외부 검색이 준 글) → PDF 의 링크가 스크립트가 되면 안 된다. 기대: `http(s)` 만 링크, 나머지는 글만, 제목은 늘 escape → Task 5(`test_only_http_links_become_anchors`).
5. **차례 · 너비를 바꾼 뒤 저장하지 않고 다른 보고서를 열거나 [다시 만들기]를 누름** → 바꾼 것이 말없이 사라지거나, 말없이 저장되면 둘 다 틀리다. 기대: 저장 전 바뀜은 그 보고서 화면에만 있고, [다시 만들기] 확인 글이 「차례·너비는 양식의 것으로 돌아갑니다」를 말한다 → Task 33(`test_width_change_is_local_until_saved`) · Task 35(`test_regenerate_confirm_mentions_layout`).

---

## 파일 구조

| 파일 | 맡는 일 |
|---|---|
| `backend/app/programs/reports/registry.py`(새) | 연결 자료 이름표 23가지(id · 화면 이름 · 묶음 · 종류 · 절반 허락 · 학습 낱말과 한 줄 설명 · 여는 창) — 스키마를 import 하지 않는 순수 자료 |
| `backend/app/programs/reports/bindings/__init__.py` · `context.py`(새) | `BUILDERS` · `build` · `build_all` · 줄 자르기 `table()` / `Ctx`(한 번만 읽기) |
| `backend/app/programs/reports/bindings/<id>.py`(새, 13개) | 연결 자료 하나 = 파일 하나: `build(sec, ctx) -> ReportBlock` |
| `backend/app/programs/reports/fmt.py`(새) | `format_date`(생성기에서 옮김 — 만들개와 생성기가 함께 쓴다) |
| `backend/app/programs/reports/period.py`(새) | 보고 기간(기본값 · 검증 · 글) · 지난 보고서 · 기간 시작 버전 |
| `backend/app/programs/reports/numcheck.py`(새) | 글에서 수 · 날짜를 뽑아 허락 글과 대조 |
| `backend/app/programs/reports/layout.py`(새) | 짝 규칙 · 실제 너비 |
| `backend/app/programs/reports/export_blocks.py`(새) · `export.py` | 새 칸(`lead` · `tables` · `more` · `note`)과 나란한 줄의 HTML · Word 조각 / 들머리 |
| `backend/app/programs/reports/columns.py`(새) | 표 열 이름 맞추기(생성기의 `_fit_columns` 묶음을 옮김, Task 28) |
| `backend/app/programs/reports/{schemas,generator,service,router,templates_builtin,learn_outline,learner}.py` | 새 칸 · 미리 만들기 · 기간 · 사용자 넘기기 · 기본 양식 · 규칙표와 프롬프트를 등록부에서 |
| `backend/app/programs/attention/service.py` · `backend/app/store/tables.py` · `backend/app/programs/devconsole/harness_reports.py` | 일정 하나 읽기 `item_of` / `reports.period_start` · `period_end` / H-RPT-03 |
| `backend/tests/report_kit.py`(새) · `backend/tests/programs/test_report_*.py` | 절 하나짜리 생성 · 고정 자료 · 가짜 보고서 줄 / 시험 |
| `frontend/src/shared/reports/__fixtures__/`(새) | `blocks/<id>.json`(서버가 만든 블록 그대로 — 서버 · 화면 시험이 함께 읽는다) · `pairing.json` · `old_report.json` |
| `frontend/src/shared/reports/{bindings.ts,pairing.ts,reorder.ts}`(새) · `reportsApi.ts` | 서버 등록부 받기 · 짝 규칙 · 차례 바꾸기 셈 / 타입 |
| `frontend/src/programs/reports/{ReportBlockBody,WidthSeg,DragHandle,RegenConfirm}.tsx` · `periodDraft.ts` · `useReorder.ts`(새) · `ReportsMain.tsx` · `ReportInspector.tsx` · `ReportsSidebar.tsx` · `ReportCharts.tsx` · `reports.css` | 새 칸 그리기 · 너비 고르개 · 손잡이와 메뉴 · 확인 글 · 기간 칸 |

**세 출력 시험(연결 자료마다 저절로 붙는다)** — 연결 자료 Task 는 만든 블록을 `frontend/src/shared/reports/__fixtures__/blocks/<id>.json` 에 고정한다(`report_kit.golden`). 그 폴더의 파일마다 ⓐ `tests/programs/test_report_outputs.py`(Task 5)가 HTML 과 Word `document.xml` 에, ⓑ `ReportBlocks.test.tsx`(Task 6)가 화면에 그 블록의 `lead` · 표 제목 · 열 이름 · 묶음 이름 · 첫 줄의 칸 · 「외 n개」 · `note` · 빈 글이 **모두 보이는가**를 본다. 그래서 연결 자료 Task 의 넷째 걸음은 늘 「고정 자료를 쓰고 세 출력 시험을 돌린다」이다.

---

# 묶음 A — 틀과 기한 보고(① ② ⑧ ⑤ ④)

### Task 1: 옛 보고서 · 옛 양식을 고정한다 `[sonnet]`

아무것도 바꾸기 전에 지금 코드의 출력을 고정 자료로 남긴다(뒤 Task 가 「옛 것이 그대로」를 이것으로 증명한다).

**Files:**
- Create: `frontend/src/shared/reports/__fixtures__/old_report.json`, `backend/tests/fixtures/reports/old_report.body.html`, `backend/tests/fixtures/reports/old_report.document.xml`, `backend/tests/programs/test_report_old_data.py`

**Interfaces:**
- Produces: `old_report.json` = `{"report": {title, cadence, period_label, data_date, schedule_version, template_name, created_by}, "blocks": [...], "sections": [...]}` — `blocks` 는 지금 스키마 그대로의 블록 열(prose · kpi · wbs 표 · 줄 없는 지연 표(`text` 있음) · S-커브 · SPI · manual, **새 칸 없음**), `sections` 는 지금 기본 월간 양식의 `sections_json` 꼴(`width` 없음). 값은 손으로 적은 작은 것(표 2줄 · 점 3개).

- [ ] **Step 1: 고정 자료를 만든다** — `old_report.json` 을 적고, **지금 코드로** `export.render_html` · `render_docx` 를 돌려 `<div class="head">…</div>` 뒤부터 `</div>\n</body>` 앞까지를 `old_report.body.html` 로, `word/document.xml` 을 `old_report.document.xml` 로 쓴다(한 번 쓰는 스크립트는 저장소에 넣지 않는다).
- [ ] **Step 2: 시험을 쓴다**

```python
def test_old_blocks_render_the_same_html_and_word():      # tests/report_kit 가 아직 없으므로 SimpleNamespace 로 ReportRow 꼴을 만든다
    assert body_of(export.render_html(row, "가상 현장")) == (FIX / "old_report.body.html").read_text()
    assert document_xml(export.render_docx(row, "가상 현장")) == (FIX / "old_report.document.xml").read_text()

def test_old_report_row_opens(client, session, admin):       # blocks_json 을 그대로 넣은 ReportRow
    got = client.get(f"/api/schedules/{sid}/reports/{rid}", headers=admin).json()
    assert [b["heading"] for b in got["blocks"]] == [b["heading"] for b in OLD["blocks"]]
    assert all(old.items() <= new.items() for old, new in zip(OLD["blocks"], got["blocks"]))   # 옛 칸은 값까지 그대로

def test_old_template_row_opens_and_generates(client, session, admin):   # sections_json = OLD["sections"]
    assert client.get(f"/api/reports/templates?schedule_id={sid}", headers=admin).status_code == 200
    assert client.post(f"/api/schedules/{sid}/reports", headers=admin, json={"cadence": "monthly", "template_id": tid}).status_code == 200
```

- [ ] **Step 3: Run** `PT tests/programs/test_report_old_data.py` → PASS(지금 코드의 성질을 적은 시험이라 처음부터 통과한다 — 뒤 Task 에서 깨지면 그 Task 가 틀린 것이다).
- [ ] **Step 4: Commit** `test(reports): 옛 보고서·양식의 화면 밖 출력을 고정(HTML 본문 · Word document.xml)`

### Task 2: 연결 자료 등록부 · `GET /api/reports/bindings` · 학습기 잇기 `[opus]`

**Files:**
- Create: `backend/app/programs/reports/registry.py`, `backend/tests/programs/test_report_registry.py`
- Modify: `backend/app/programs/reports/router.py`, `schemas.py`(`BindingOut` · `BindingsOut`), `learn_outline.py:46-57,347-371`, `learner.py:104-126`

**Interfaces:**
- Produces:

```python
# registry.py — app.programs.reports.schemas 를 import 하지 않는다(스키마가 이 모듈을 쓴다)
GROUPS = ("요약·지표", "기한·마일스톤", "실적·변경", "지연·만회", "위험·조건", "그 밖")
@dataclass(frozen=True)
class BindingSpec:
    id: str; label: str; group: str; kind: str; half: bool
    words: tuple[str, ...] = ()   # 학습 규칙의 낱말(새 13가지만 — 옛 10가지의 규칙은 learn_outline 의 표 그대로)
    hint: str = ""                # 학습 프롬프트의 한 줄 설명
    window: str | None = None     # 「외 n개」 옆 단추가 여는 프로그램 id — frontend/src/programs/*/index.ts 의 id 여야 한다(없는 id 를 적지 않는다)
LEARN_ORDER: tuple[str, ...] = ("changes_since", "period_actuals", "plan_variance", "critical_path", "points_table", "condition_check",
    "delay_analysis", "risk_level", "resource_load", "visual_tables", "weather_notes", "evidence_list", "promise_table")  # 설계 4.2 표의 차례
def specs() -> tuple[BindingSpec, ...]          # 묶음 차례, 묶음 안은 적힌 차례
def ids() -> frozenset[str]
def spec_of(binding: str) -> BindingSpec | None
def kind_of(binding: str) -> str                # 모르면 "manual"
def allows_half(binding: str) -> bool           # 모르면 False
def learn_rules() -> tuple[tuple[tuple[str, ...], str, str], ...]   # (낱말, 종류, id) — LEARN_ORDER 차례, 등록된 것만
def prompt_lines() -> str                       # 「- {id} (block_kind='{kind}'): {hint}」 줄들
```
- 이 Task 에서 `specs()` 는 **옛 10가지**만 담는다(화면 이름은 `frontend/src/shared/reports/reportsApi.ts:17-28` 의 `BINDING_OPTIONS` 글 그대로, `hint` 는 `learner.SYSTEM_PROMPT` 의 슬롯 줄 글 그대로). 묶음: 요약·지표 = `summary_prose` · `kpi_summary` · `s_curve_month` · `spi_trend` / 기한·마일스톤 = `milestone_table` / 실적·변경 = `wbs_table` · `lookahead_3w` / 지연·만회 = `delay_table` · `scenario_compare` / 그 밖 = `manual_input`. 절반 허락은 Global Constraints 의 목록. 새 13가지는 **자기 Task 가 자기 줄을 더한다**(이름표와 만들개가 함께 들어온다).
- `learn_outline`: 지금 `RULES` 의 글자 그대로를 `_OLD_RULES` 로 두고 `RULES = (*registry.learn_rules(), *_OLD_RULES)`, `VALID_BINDINGS = set(registry.ids())`, `_BINDING_KIND_MAP = {s.id: s.kind for s in registry.specs()}`. `learner.SYSTEM_PROMPT` 의 슬롯 줄 열 개는 `registry.prompt_lines()` 로 바꾼다(머리 글과 `manual_input` 줄의 뜻은 그대로).
- `GET /api/reports/bindings` → `BindingsOut{groups: list[str], items: list[BindingOut{id, label, group, kind, half, window}]}`. 라우터는 `bindings_router = APIRouter(prefix="/api/reports", …)` — `templates_router` 가 앱에 붙는 곳(`grep -rn templates_router backend/app`)에 같은 방식으로 붙인다.

- [ ] **Step 1: 실패하는 시험**

```python
def test_registry_has_the_ten_old_bindings_and_one_place_feeds_the_learner():
    old = {"summary_prose", "kpi_summary", "wbs_table", "milestone_table", "s_curve_month", "spi_trend", "delay_table",
           "lookahead_3w", "scenario_compare", "manual_input"}
    assert old <= registry.ids() == learn_outline.VALID_BINDINGS
    assert sorted(registry.ids()) == learner.LEARN_SCHEMA["properties"]["sections"]["items"]["properties"]["data_binding"]["enum"]
    assert all(f"- {s.id} (block_kind='{s.kind}')" in learner.SYSTEM_PROMPT for s in registry.specs())
    assert {s.group for s in registry.specs()} <= set(registry.GROUPS)
    assert {s.id for s in registry.specs() if s.half} >= {"summary_prose", "manual_input", "kpi_summary", "s_curve_month", "spi_trend"}
    assert not registry.allows_half("wbs_table") and not registry.allows_half("없는것") and registry.kind_of("없는것") == "manual"

def test_old_rules_keep_their_order_behind_the_new_rows():
    assert learn_outline.RULES[len(registry.learn_rules()):] == learn_outline._OLD_RULES
    assert learn_outline.infer_binding("5. 주요 마일스톤 추적") == ("table", "milestone_table")

def test_bindings_api_lists_groups_in_order(client, admin):
    got = client.get("/api/reports/bindings", headers=admin).json()
    assert got["groups"] == list(registry.GROUPS) and [i["id"] for i in got["items"]] == [s.id for s in registry.specs()]
    assert client.get("/api/reports/bindings").status_code == 401
```

- [ ] **Step 2: Run** `PT tests/programs/test_report_registry.py` → FAIL(`registry` 없음)
- [ ] **Step 3: 구현** — 위 서명대로. 프롬프트 글이 바뀌므로 `tests/programs/test_report_learner.py` 가 슬롯 줄의 글자를 견주면 등록부의 `hint` 를 옛 글과 같게 맞춘다(시험을 고치지 않는다).
- [ ] **Step 4: Run** `PT tests/programs/test_report_registry.py tests/programs/test_report_learner.py tests/programs/test_report_learn_outline.py tests/programs/test_devconsole_harness.py tests/test_reports.py` → PASS
- [ ] **Step 5: Commit** `feat(reports): 연결 자료 등록부 — 학습 규칙표·값 목록·프롬프트·화면 고르개가 한 곳에서`

### Task 3: 블록 · 양식의 새 칸과 느슨한 읽기 `[opus]`

**Files:**
- Modify: `backend/app/programs/reports/schemas.py:9-33,41,140-150`
- Test: `backend/tests/programs/test_report_old_data.py`(더함)

**Interfaces:**
- Consumes: `registry.ids()` · `registry.kind_of()`
- Produces:

```python
Width = Literal["full", "half"]
class ReportTable(BaseModel):
    caption: str = ""
    columns: list[str] = []
    groups: list[dict] = []        # 표 머리 묶음 [{label, span}] — 없으면 빈 목록
    rows: list[list] = []          # 칸은 글·수. 글 안의 「\n」 뒤는 작은 글(둘째 줄)
    more: int = 0                  # 잘린 줄 수 → 「외 n개」
    note: str = ""                 # 표 아래 한 줄. rows 가 비면 표 대신 이 글
    row_links: list[str] = []      # 줄마다 첫 칸의 주소("" = 없음)
class ReportBlock:      # 더하는 칸: width: Width = "full" · lead: str = "" · tables: list[ReportTable] = []
class TemplateSection:  # 더하는 칸: width: Width = "full"
DataBinding = str       # 세 곳(TemplateSection · ReportBlock · LearnOutlineItem) 모두
```
- `TemplateSection`: 등록부에 없는 `data_binding` 은 읽을 때 `manual_input` + `block_kind = "manual"` 로 바꾼다(양식 목록 전체가 오류가 되지 않게 — 설계 3.4). `ReportBlock` 은 **바꾸지 않는다**(스냅숏이다 — 모르는 id 라도 `block_kind` 대로 그려 모습이 그대로다).

- [ ] **Step 1: 실패하는 시험**

```python
def test_new_fields_default_and_old_json_reads_unchanged():
    blk = ReportBlock.model_validate(OLD["blocks"][2])
    assert (blk.width, blk.lead, blk.tables) == ("full", "", []) and blk.table == OLD["blocks"][2]["table"]
    assert TemplateSection.model_validate(OLD["sections"][0]).width == "full"

def test_unknown_binding_in_a_stored_template_reads_as_manual(client, session, admin):
    # sections_json 의 한 줄이 {"data_binding": "gone_binding", "block_kind": "table", …} 인 ReportTemplate
    tpl = client.get(f"/api/reports/templates?schedule_id={sid}", headers=admin).json()["current_project"][0]
    assert [(s["data_binding"], s["block_kind"]) for s in tpl["sections"]][1] == ("manual_input", "manual")

def test_unknown_binding_in_a_stored_report_keeps_its_look(client, session, admin):
    # blocks_json 의 한 블록이 {"data_binding": "gone_binding", "block_kind": "table", "table": {...}}
    blk = client.get(f"/api/schedules/{sid}/reports/{rid}", headers=admin).json()["blocks"][0]
    assert (blk["data_binding"], blk["block_kind"]) == ("gone_binding", "table") and blk["table"]["rows"]
```

- [ ] **Step 2: Run** `PT tests/programs/test_report_old_data.py` → FAIL(`width` 없음 · 모르는 id 에서 422/500)
- [ ] **Step 3: 구현** — 위 서명대로. `LEARN_SCHEMA` 의 enum 은 Task 2 의 값 목록이 그대로 거른다(느슨해지는 것은 **읽기**뿐이다).
- [ ] **Step 4: Run** `PT tests/programs/test_report_old_data.py tests/test_reports.py tests/programs/test_report_learning_flow.py` → PASS(Task 1 의 고정 시험 포함)
- [ ] **Step 5: Commit** `feat(reports): 블록에 width·lead·tables, 양식 항목에 width — 옛 줄은 그대로 읽고 모르는 연결 자료는 직접 입력으로`

### Task 4: 맥락(`Ctx`)과 블록마다 따로 잡는 만들개 `[opus]`

**Files:**
- Create: `backend/app/programs/reports/fmt.py`, `bindings/__init__.py`, `bindings/context.py`, `backend/tests/report_kit.py`, `backend/tests/programs/test_report_bindings.py`, `frontend/src/shared/reports/__fixtures__/blocks/_frame.json`
- Modify: `backend/app/programs/reports/generator.py:34-42,252-300,485-496`

**Interfaces:**
- Produces:

```python
# fmt.py
def format_date(d: date | str | None, fmt: str) -> str        # generator 의 것을 옮김. generator 는 `from .fmt import format_date` 로 이름을 그대로 둔다

# bindings/context.py
@dataclass
class Ctx:
    session: Session; schedule_id: int; cadence: Cadence; style: StyleMemory; user: User | None = None
    def progress(self) -> ProgressOut        # progress_service.progress(session, schedule_id, "month") — 한 번
    def view(self) -> dict                   # progress_service.read_schedule(session, schedule_id)[0] — 한 번
    def calendar(self) -> WorkCalendar       # 같은 read_schedule 의 둘째 값의 calendar
    def milestones(self) -> MilestonesOut    # programs.milestones.service.read — 한 번
    def delays(self) -> dict                 # store.delays.report — 한 번
    def day(self, d: date | str | None) -> str   # format_date(d, style.date_format)

# bindings/__init__.py
Builder = Callable[[TemplateSection, Ctx], ReportBlock]
BUILDERS: dict[str, Builder] = {}            # 연결 자료 Task 가 한 줄씩 더한다
READ_FAILED = "자료를 읽지 못했습니다 — {}"
UNKNOWN_REASON = "알 수 없는 오류"
MORE = "외 {}개"
def table(columns: list[str], rows: list[list], cap: int, **more) -> ReportTable   # rows[:cap], more = 넘친 줄 수
def build(sec: TemplateSection, ctx: Ctx) -> ReportBlock          # 예외는 여기서 잡는다: ApiError.message · TableError.message, 그 밖은 UNKNOWN_REASON. 잡은 뒤 session.rollback()
def build_all(sections: list[TemplateSection], ctx: Ctx) -> dict[str, ReportBlock]   # 절 id → 블록. BUILDERS 에 있는 절만

# generator.generate_report_blocks(…, extra_note="", *, user: User | None = None)  — 키워드 인자를 더한다(옛 호출은 그대로)

# tests/report_kit.py
def sec(binding: str, kind: str = "table", *, raw: bool = False, **over) -> TemplateSection   # raw = model_construct(검증을 건너뛴다 — 등록부에 없는 시험용 가짜 연결 자료)
def ctx(session, sid: int, **over) -> Ctx
async def one(session, sid: int, binding: str, kind: str = "table", **gen) -> ReportBlock   # 절 하나짜리 양식으로 generate_report_blocks
def golden(name: str, block: ReportBlock) -> None     # __fixtures__/blocks/{name}.json 과 같아야 한다. CHRONOS_WRITE_GOLDEN=1 이면 쓴다
def row(blocks: list[dict], **fields) -> SimpleNamespace          # export 가 받는 ReportRow 꼴
def html(blocks: list[dict]) -> str ; def document_xml(blocks: list[dict]) -> str
```
- 생성기: 옛 commit(`generator.py:295`) **앞에서** `built = bindings.build_all(sections, Ctx(...))` 를 부르고(자료 읽기 → commit → LLM), 절 고리의 마지막 `else`(직접 입력) 앞에 `elif sec.id in built: blocks.append(built[sec.id])` 한 갈래를 더한다. 옛 갈래 여덟은 손대지 않는다.
- `_frame.json`: 손으로 적은 블록 하나 — `lead` · 표 둘(첫 표에 `groups` · `more: 3` · 두 줄짜리 칸 `"골조 완료\n기한 조건"` · `row_links` 에 `https://example.com/a` 와 `javascript:alert(1)`, 둘째 표는 `rows: []` + `note`) — Task 5 · 6 의 그리개 시험이 쓴다.

- [ ] **Step 1: 실패하는 시험**

```python
async def test_one_broken_builder_does_not_stop_the_report(session, monkeypatch):
    sid = milestone_kit.late(session)
    monkeypatch.setitem(bindings.BUILDERS, "t_ok", lambda s, c: ReportBlock(id=s.id, heading=s.heading, block_kind="table", data_binding="t_ok", lead="됨"))
    def boom(s, c): raise ApiError(422, "schedule_invalid", "일정을 계산할 수 없습니다.")
    monkeypatch.setitem(bindings.BUILDERS, "t_bad", boom)
    monkeypatch.setitem(bindings.BUILDERS, "t_bug", lambda s, c: 1 / 0)
    secs = [report_kit.sec("t_bad", id="a", raw=True), report_kit.sec("t_ok", id="b", raw=True), report_kit.sec("t_bug", id="c", raw=True),
            report_kit.sec("wbs_table", id="d")]
    _, _, _, blocks = await generator.generate_report_blocks(session, sid, "monthly", "2027년 3월", secs, StyleMemory())
    assert [b.text for b in blocks[:3]] == ["자료를 읽지 못했습니다 — 일정을 계산할 수 없습니다.", "", "자료를 읽지 못했습니다 — 알 수 없는 오류"]
    assert blocks[1].lead == "됨" and blocks[3].table["rows"]            # 옛 갈래도 그 뒤에 그대로 돈다

def test_ctx_reads_each_source_once(session, monkeypatch):
    calls = count_calls(monkeypatch, progress_service, "progress")      # 부른 수를 세는 작은 도우미(이 파일 안)
    c = report_kit.ctx(session, milestone_kit.late(session)); c.progress(); c.progress()
    assert calls() == 1

async def test_sections_without_a_new_binding_read_nothing_new(session, monkeypatch):
    monkeypatch.setattr(milestones_service, "read", lambda *a: 1 / 0)   # 양식에 없는 연결 자료의 함수는 부르지 않는다
    await report_kit.one(session, milestone_kit.late(session), "wbs_table")

def test_table_cuts_rows_and_counts_the_rest():
    t = bindings.table(["가"], [[i] for i in range(5)], cap=3)
    assert (len(t.rows), t.more) == (3, 2) and bindings.table(["가"], [[1]], cap=3).more == 0
```

- [ ] **Step 2: Run** `PT tests/programs/test_report_bindings.py` → FAIL
- [ ] **Step 3: 구현** — 위 서명대로. `TableError` 는 `app.store.visuals.TableError`.
- [ ] **Step 4: Run** `PT tests/programs/test_report_bindings.py tests/programs/test_report_old_data.py tests/test_reports.py` → PASS
- [ ] **Step 5: Commit** `feat(reports): 연결 자료 만들개의 틀 — 맥락은 한 번만 읽고, 블록 하나의 실패는 그 블록 한 줄로`

### Task 5: HTML · Word 가 새 칸을 그린다 `[opus]`

**Files:**
- Create: `backend/app/programs/reports/export_blocks.py`, `backend/tests/programs/test_report_outputs.py`
- Modify: `backend/app/programs/reports/export.py:88-120,214-253`(블록 고리의 들머리 · CSS 몇 줄)

**Interfaces:**
- Consumes: `bindings.MORE`, `report_kit.html` · `document_xml`
- Produces:

```python
def safe_href(url: str) -> str | None                 # http:// · https:// 로 시작하는 것만
def html_lead(blk: dict) -> str                       # lead 가 있으면 <p class="lead">, 없으면 ""
def html_tables(blk: dict) -> str                     # tables 의 표마다: 작은 제목(caption) · 묶음 머리 줄(groups, colspan) · 열 머리 · 줄 · 「외 n개」 · note
def docx_lead(blk: dict) -> list[str]
def docx_tables(blk: dict) -> list[str]               # 묶음 머리 = 가로 병합(w:gridSpan) 칸 한 줄 + 열 이름 한 줄. 주소는 제목 뒤 괄호 글
```
- 그리는 규칙(HTML · Word 같다): ⓐ `lead` 는 본문 위 한 문단 ⓑ `tables` 가 있으면 옛 `table` 대신 그것을 ⓒ `lead` 가 있고 `tables` · `table` · `text` · `metrics` 가 모두 비면 `lead` 만(「해당 자료가 없습니다」를 덧붙이지 않는다) ⓓ `kpi` 블록에 `metrics` 가 없고 `text` 가 있으면 그 글 한 줄 ⓔ 칸 글의 「\n」 뒤는 작은 글(HTML `<span class="sub">`, Word 같은 칸의 작은 문단) ⓕ `lead` · 표 · 「외 n개」 는 한 덩어리(`<div class="keep">`, `break-inside: avoid`). **`lead` 도 `tables` 도 없는 블록은 옛 길 그대로**(Task 1 고정 시험).

- [ ] **Step 1: 실패하는 시험**

```python
FILES = sorted((ROOT / "frontend/src/shared/reports/__fixtures__/blocks").glob("*.json"))

def texts_of(blk: dict) -> list[str]:    # 그 블록에서 종이에 보여야 하는 글: lead · caption · groups.label · columns · 첫 줄의 칸(「\n」 로 나눔) · MORE.format(more) · note · (tables·table 이 없을 때) text · metrics 의 label·value
    ...

@pytest.mark.parametrize("path", FILES, ids=lambda p: p.stem)
def test_every_fixture_block_shows_in_html_and_word(path):
    blk = json.loads(path.read_text())
    page, word = report_kit.html([blk]), report_kit.document_xml([blk])
    for t in texts_of(blk):
        assert html.escape(t) in page and xml_escape(t) in word, t
    ET.fromstring(word)                                # Word XML 은 늘 바른 꼴

def test_only_http_links_become_anchors():
    page = report_kit.html([FRAME])
    assert 'href="https://example.com/a"' in page and 'href="javascript:' not in page and "javascript:alert(1)" not in page
    assert export_blocks.safe_href("javascript:alert(1)") is None and export_blocks.safe_href("data:text/html,x") is None

def test_group_header_spans_in_both_outputs():
    assert 'colspan="3"' in report_kit.html([FRAME]) and '<w:gridSpan w:val="3"/>' in report_kit.document_xml([FRAME])

def test_lead_only_block_adds_no_empty_line():
    blk = {"id": "x", "heading": "조건 점검", "block_kind": "table", "data_binding": "condition_check", "lead": "조건 3개 — 지킴 3 · 어김 0 · 점검하지 않음 0"}
    assert "해당 자료가 없습니다" not in report_kit.html([blk]) and "해당 자료가 없습니다" not in report_kit.document_xml([blk])
```

- [ ] **Step 2: Run** `PT tests/programs/test_report_outputs.py` → FAIL
- [ ] **Step 3: 구현** — 위 서명과 규칙대로. `export.py` 는 블록 고리에서 새 함수를 부르는 줄만 더한다.
- [ ] **Step 4: Run** `PT tests/programs/test_report_outputs.py tests/programs/test_report_old_data.py tests/programs/test_report_learning_flow.py` → PASS
- [ ] **Step 5: Commit** `feat(reports): PDF·Word 가 lead·tables·외 n개·표 아래 한 줄을 그림 — 옛 블록의 출력은 그대로`

### Task 6: 화면 — 서버 등록부의 고르개와 새 칸 그리기 `[opus]`

**Files:**
- Create: `frontend/src/shared/reports/bindings.ts`, `frontend/src/programs/reports/ReportBlockBody.tsx`, `frontend/src/programs/reports/ReportBlocks.test.tsx`
- Modify: `frontend/src/shared/reports/reportsApi.ts:5-28,116,118-133`, `frontend/src/programs/reports/ReportsMain.tsx:70-92,157-181`, `ReportInspector.tsx:88-103`, `reportsController.ts`(`bindingKindOf` 를 새 모듈 것으로 · 첫 불러오기에 한 줄), `learnReport.ts:2`, `LearnReportPanel.tsx:5`, `reports.css`

**Interfaces:**
- Produces:

```ts
// shared/reports/bindings.ts
export interface BindingOption { id: string; label: string; group: string; kind: BlockKind; half: boolean; window: string | null }
export async function loadBindings(): Promise<void>      // GET /api/reports/bindings 한 번(모듈 안에 기억). 실패하면 FALLBACK 을 둔다
export function bindingGroups(): { group: string; items: BindingOption[] }[]   // 서버가 준 묶음 차례
export function bindingLabel(id: string | null): string
export function bindingKindOf(id: string): BlockKind
export function allowsHalf(id: string): boolean
export function windowOf(id: string): string | null
// reportsApi.ts: DataBinding = string · ReportTable 타입 · ReportBlock 에 width?: 'full'|'half' · lead?: string · tables?: ReportTable[] · TemplateSection 에 width?
// ReportBlockBody.tsx
export function Lead({ blk }: { blk: ReportBlock }): JSX.Element | null
export function Tables({ blk, onOpen }: { blk: ReportBlock; onOpen?: () => void }): JSX.Element   // 「외 n개」 옆 [창에서 보기](onOpen 이 있을 때만 · 인쇄에는 없다)
```
- `FALLBACK` = 지금 `BINDING_OPTIONS` 열 줄(등록부를 못 받았을 때만). `reportsApi.ts` 의 `BINDING_OPTIONS` · `bindingLabel` 은 지우고 쓰는 곳 넷을 새 모듈로 옮긴다. 고르개는 `<optgroup label={group}>`. [창에서 보기]는 `shared/export/open.ts` 가 창을 여는 방식(`useWindows`)으로 `windowOf(blk.data_binding)` 을 연다.
- 그리는 규칙은 Task 5 의 ⓐ~ⓔ 와 같다(칸의 둘째 줄은 `<small>`).

- [ ] **Step 1: 실패하는 시험**

```tsx
const files = import.meta.glob<ReportBlock>('../../shared/reports/__fixtures__/blocks/*.json', { eager: true, import: 'default' });
describe.each(Object.entries(files))('%s', (_name, blk) => {
  it('lead · 표 제목 · 열 · 첫 줄 · 외 n개 · note 가 화면에 있다', () => {
    render(<><Lead blk={blk} /><Tables blk={blk} /></>);
    for (const t of textsOf(blk)) expect(screen.getAllByText(t, { exact: false }).length).toBeGreaterThan(0);   // textsOf = 서버 시험과 같은 목록
  });
});
it('고르개는 서버 묶음대로 optgroup 으로 나뉜다', async () => { /* /api/reports/bindings 를 묶음 둘·항목 셋으로 흉내 → 양식 패널의 select 안 optgroup label 차례 */ });
it('등록부를 못 받으면 옛 열 가지가 보인다', async () => { /* 500 → option 10개 */ });
it('http 주소만 링크다', () => { /* _frame: a[href="https://example.com/a"] 하나, javascript: 줄은 글만 */ });
it('외 n개 옆 단추는 여는 창이 있을 때만', () => { /* onOpen 없음 → 단추 없음 */ });
```

- [ ] **Step 2: Run** `VT src/programs/reports/ReportBlocks.test.tsx` → FAIL
- [ ] **Step 3: 구현** — 위 서명대로. `ReportsMain.tsx` 의 `TableBlock` 은 `blk.tables?.length` 면 `Tables` 를, 아니면 지금 그대로.
- [ ] **Step 4: Run** `VT src/programs/reports src/shared/reports` → PASS(`Reports.test.tsx` · `LearnReport.test.tsx` 포함)
- [ ] **Step 5: Commit** `feat(reports): 화면이 등록부로 고르개(묶음)와 이름표를 받고 lead·tables 를 그림`

### 연결 자료 Task 의 공통 꼴(Task 7~11 · 16~18 · 23~27)

- **Files(늘 같다):** Create `backend/app/programs/reports/bindings/<id>.py` · `backend/tests/programs/test_report_binding_<id>.py` · `frontend/src/shared/reports/__fixtures__/blocks/<id>.json` / Modify `bindings/__init__.py`(`BUILDERS["<id>"] = <id>.build`) · `registry.py`(이름표 한 줄). 그 밖에 건드리는 파일만 Task 에 적는다.
- **Produces(늘 같다):** `def build(sec: TemplateSection, ctx: Ctx) -> ReportBlock` — `id = sec.id`, `heading = sec.heading`, `data_binding = "<id>"`, `block_kind` 는 Task 의 표대로.
- **걸음:** ① 실패하는 시험(Task 의 코드) ② `PT tests/programs/test_report_binding_<id>.py` → FAIL(`BUILDERS` 에 없어 `block_kind == "manual"`) ③ 구현 ④ `CHRONOS_WRITE_GOLDEN=1` 로 한 번 돌려 고정 자료를 쓰고, `PT tests/programs/test_report_binding_<id>.py tests/programs/test_report_outputs.py tests/programs/test_report_registry.py tests/programs/test_report_learn_outline.py tests/programs/test_report_learner.py` 와 `VT src/programs/reports/ReportBlocks.test.tsx` → PASS ⑤ 커밋 `feat(reports): 연결 자료 <화면 이름>`.
- **규칙표와의 부딪힘:** 이름표의 `words` 가 들어가면 옛 규칙으로 가던 제목이 새 연결 자료로 갈 수 있다(예: 「지연 현황 및 만회 대책」 → ⑥). 넷째 걸음에서 깨지는 옛 기대값은 **그 제목에 이 Task 의 낱말이 들어 있을 때만** 새 값으로 고치고 커밋 글에 적는다. 그 밖의 깨짐은 구현이 틀린 것이다.
- 모든 연결 자료 시험의 첫 줄은 `assert learn_outline.infer_binding("<견본 제목>") == ("<종류>", "<id>")` 이다(Task 에 견본 제목을 적었다). 일정은 따로 적지 않으면 `sid = milestone_kit.late(session)`(작업 A·B·C · 마일스톤 M1~M3 · 기준일 2027-03-03 · 준공 기한 4/9 · M2 기한 3/22 어김).

### Task 7: ① 마일스톤 추적 요약과 표 — `promise_table` `[opus]`

**Files(더):** Modify `backend/app/programs/milestones/sentence.py`(아래 `TITLE` 이 없을 때만)

**Interfaces:**
- Consumes: `ctx.milestones()` → `summary.basis` · `headline` · `detail`, `rows[]`(`glyph` · `status_text` · `name` · `kind_label` · `deadline` · `forecast` · `deadline_delta_text` · `plan` · `plan_delta_text` · `reason` · `done`) / `programs.export.book_milestones.MILESTONE_HEAD`(11칸)
- Produces: `def cut(rows: list[RowOut], cap: int) -> tuple[list[RowOut], int]` — 넘치면 **완료 줄부터**(뒤에서부터) 빼고, 그래도 넘치면 뒤를 자른다. 차례는 서버 차례 그대로.

| 칸 | 값 |
|---|---|
| 이름표 | `label = milestones 의 제목 상수` · 묶음 「기한·마일스톤」 · `kind="table"` · `half=False` · `words=("약속", "계약마일스톤", "기한준수")` · `window="progress"`(위젯 계획 뒤 마일스톤 추적은 공정률 창 안에 있다) · `hint="마일스톤마다 기한 대비·Plan 대비를 한 표에(마일스톤 추적)"` |
| `lead` | `headline` + (있으면) `" " + detail` |
| 표 하나 | `H = MILESTONE_HEAD` 일 때 `columns = [H[0], H[1], H[3], H[4], H[5], H[7], H[8], H[10]]`, `groups = [{"", 2}, {H[5] 의 「(」 앞, 3}, {H[8] 의 「(」 앞, 2}, {"", 1}]` |
| 줄 | `[f"{glyph} {status_text}", f"{name}\n{kind_label}", day(deadline), day(forecast), deadline_delta_text or "—", day(plan), plan_delta_text or "—", reason]` |
| 상한 · 없을 때 | 20 · `summary.basis == "none"` 이면 `text = headline`, 표 없음 |

- [ ] **Step 1: 전제 확인(안 맞으면 멈추고 controller 에게 알린다 — 마일스톤 위젯 계획이 먼저다)**

Run: `cd backend && .venv/bin/python -c "from app.programs.milestones.schemas import RowOut; from app.programs.export.book_milestones import MILESTONE_HEAD as H; assert {'deadline','deadline_delta_text','plan_delta_text'} <= set(RowOut.model_fields) and len(H) == 11, H; print(H)"`
Expected: 11칸이 찍힌다(4번째 「기한」 · 6번째 「기한 대비(근무일)」 · 9번째 「Plan 대비(근무일)」 · 11번째 「사유」). 이어서 `grep -rn "마일스톤 추적" backend/app/programs/milestones/` — 제목 상수가 있으면 그것을 이름표가 import 하고, 없으면 `sentence.py` 에 `TITLE = "마일스톤 추적"` 한 줄을 더한다(화면 위젯 이름 `frontend/src/programs/progress/widgetLayout.ts:17` 과 같은 글 — 서버가 갖는 한 곳).

- [ ] **Step 2: 실패하는 시험**

```python
async def test_block_is_the_milestone_reading(session):
    assert learn_outline.infer_binding("3. 계약 마일스톤 기한 준수") == ("table", "promise_table")
    sid = milestone_kit.late(session)
    out = milestones_service.read(session, sid)
    blk = await report_kit.one(session, sid, "promise_table")
    t = blk.tables[0]
    assert blk.lead == " ".join(x for x in (out.summary.headline, out.summary.detail) if x)
    assert t.columns == [H[i] for i in (0, 1, 3, 4, 5, 7, 8, 10)] and [g["span"] for g in t.groups] == [2, 3, 2, 1]
    assert [r[0] for r in t.rows] == [f"{r.glyph} {r.status_text}" for r in out.rows]          # 서버 차례 · 서버 글
    assert [r[1] for r in t.rows] == [f"{r.name}\n{r.kind_label}" for r in out.rows]
    assert [(r[4], r[6], r[7]) for r in t.rows] == [(r.deadline_delta_text or "—", r.plan_delta_text or "—", r.reason) for r in out.rows]
    assert t.more == 0 and len(t.rows) == 3
    report_kit.golden("promise_table", blk)

def test_cut_drops_done_rows_first(session):
    a, b, c = milestones_service.read(session, milestone_kit.late(session)).rows
    assert promise_table.cut([a.model_copy(update={"done": True}), b, c], 2) == ([b, c], 1)
    assert promise_table.cut([a, b, c], 2) == ([a, b], 1) and promise_table.cut([a, b, c], 20) == ([a, b, c], 0)

async def test_no_milestones_is_one_line(session):
    blk = await report_kit.one(session, schedules.store(session, schedules.sample()), "promise_table")
    assert blk.tables == [] and blk.text == sentence.EMPTY

def test_promise_table_has_no_words_of_its_own():           # 마일스톤 낱말을 베껴 적지 않는다 — 한글 글 상수가 없다(한 줄 docstring 제외)
    tree = ast.parse(Path(promise_table.__file__).read_text())
    docs = {ast.get_docstring(n) for n in ast.walk(tree) if isinstance(n, (ast.Module, ast.FunctionDef))}
    assert [c.value for c in ast.walk(tree) if isinstance(c, ast.Constant) and isinstance(c.value, str)
            and c.value not in docs and re.search("[가-힣]", c.value)] == []
```

- [ ] **Step 3~5:** 공통 꼴대로(구현 → 고정 자료 · 세 출력 → 커밋).

### Task 8: ② 계획 이행률과 편차 — `plan_variance` `[sonnet]`

**Interfaces:** Consumes `ctx.progress()` 의 `.cpm`(`plan_compliance` · `critical_variance` · `finish_variance`) · `.finish`(`deadline` · `deadline_float`), `ctx.view()` 의 `activities[].name` · `display.deadline_label`.

| 칸 | 값 |
|---|---|
| 이름표 | 「계획 이행률과 편차」 · 요약·지표 · `kind="kpi"` · `half=True` · `words=("이행률", "준수율", "계획대비편차", "공정편차")` · `window="progress"` · `hint="계획 이행률(누계)·주공정 편차·준공 편차·기한 여유 카드"` |
| `metrics` | ⓐ `{"계획 이행률(누계)", f"{pct}%", f"Plan 상 기준일 전에 끝났어야 할 {due}개 중 {done}개를 제때 끝냄"}` ⓑ `{"주공정 편차(근무일)", f"{days:+d}일", f"가장 큰 작업: {max_id 의 이름}"}` ⓒ `{"준공 편차(근무일)", f"{days:+d}일", f"Plan {day(plan)} → 지금 {day(current)}"}` ⓓ `{"기한 여유(근무일)", f"{deadline_float}일", f"{deadline_label} {day(deadline)}"}` — 값이 `None` 인 카드는 `value="—"`, `sub=""`. ⓓ 는 `deadline` 이 없으면 카드 자체가 없다 |
| 없을 때 | ⓐⓑⓒ 가 모두 `None` 이면 `metrics=[]`, `text="Plan 이 없어 이행률과 편차를 내지 않았습니다"` |

- [ ] **Step 1: 실패하는 시험**

```python
async def test_cards_are_the_progress_values(session):
    assert learn_outline.infer_binding("2. 계획 이행률 및 공정 편차") == ("kpi", "plan_variance")
    sid = milestone_kit.late(session)
    prog, view = progress_service.progress(session, sid, "month"), progress_service.read_schedule(session, sid)[0]
    blk = await report_kit.one(session, sid, "plan_variance", "kpi")
    assert [m["label"] for m in blk.metrics] == ["계획 이행률(누계)", "주공정 편차(근무일)", "준공 편차(근무일)", "기한 여유(근무일)"]
    assert prog.cpm.plan_compliance is None and blk.metrics[0]["value"] == "—"       # 기준일 전에 끝났어야 할 작업이 없다
    assert blk.metrics[1] == {"label": "주공정 편차(근무일)", "value": f"{prog.cpm.critical_variance.days:+d}일", "sub": "가장 큰 작업: 기초 공사"}
    assert blk.metrics[2]["value"] == f"{prog.finish.delta:+d}일" == "+3일" and blk.metrics[2]["sub"] == "Plan 2027.03.26 → 지금 2027.03.31"
    assert blk.metrics[3] == {"label": "기한 여유(근무일)", "value": f"{prog.finish.deadline_float}일", "sub": f"{view['display']['deadline_label']} 2027.04.09"}
    assert blk.metrics[3]["value"] == "7일"
    report_kit.golden("plan_variance", blk)

def test_no_plan_is_one_line(session, monkeypatch):
    c = report_kit.ctx(session, milestone_kit.late(session)); prog = c.progress()
    bare = prog.model_copy(update={"cpm": CpmOut(plan_compliance=None, critical_variance=None, finish_variance=None)})
    monkeypatch.setattr(Ctx, "progress", lambda self: bare)
    blk = plan_variance.build(report_kit.sec("plan_variance", "kpi"), c)
    assert (blk.metrics, blk.text) == ([], "Plan 이 없어 이행률과 편차를 내지 않았습니다")

async def test_kpi_summary_still_has_five_cards(session):          # 옛 KPI 는 그대로(설계 3.4)
    assert len((await report_kit.one(session, milestone_kit.late(session), "kpi_summary", "kpi")).metrics) == 5
```

- [ ] **Step 2~5:** 공통 꼴대로.

### Task 9: ⑧ 위험 등급 — `risk_level` `[sonnet]`

**Files(더):** Modify `backend/app/programs/attention/service.py:81-87`

**Interfaces:**
- Produces: `attention.service.item_of(session: Session, schedule_id: int) -> AttentionItem` — 지금 `_item` 에 일정 id 로 들어가는 문만 낸다(셈은 그대로, 없는 일정은 `ApiError(404, "not_found", …)`).

| 칸 | 값 |
|---|---|
| 이름표 | 「위험 등급」 · 위험·조건 · `kind="kpi"` · `half=True` · `words=("위험등급", "종합판정", "종합평가", "신호등")` · `hint="주의할 일정 위젯의 등급(위험·주의·양호)과 그 수 다섯"` |
| `lead` | `f"등급: {글} {모양}"` + (위험) `" — 여유가 음수인 작업 또는 조건 위반이 있습니다"` / (주의) `" — 계획보다 늦은 작업 또는 열린 지연이 있습니다"` / (`finish is None`) `" — 일정을 계산할 수 없습니다"`. 글 · 모양: danger 「위험 ▲」 · warning 「주의 ◐」 · ok 「양호 ●」 |
| `metrics` | 다섯: 「여유가 음수인 작업」 `negative_float_count` · 「조건 위반」 `violations` · 「계획보다 늦은 작업」 `late_count` · 「열린 지연」 `open_delays` · 「관리 포인트」 `points_count`(`None` 이면 「—」). `value` 는 수를 글로, `sub` 는 `""`. `points_changed` 는 싣지 않는다(지금 시각에 달린 값) |

- [ ] **Step 1: 실패하는 시험**

```python
async def test_level_and_counts_are_the_attention_item(session):
    assert learn_outline.infer_binding("1. 종합 판정") == ("kpi", "risk_level")
    assert learn_outline.infer_binding("리스크 관리") == ("table", "delay_table")          # 옛 낱말 「리스크」는 그대로
    sid = milestone_kit.late(session)
    item = attention_service.item_of(session, sid)
    blk = await report_kit.one(session, sid, "risk_level", "kpi")
    assert item.level == "danger" and blk.lead == "등급: 위험 ▲ — 여유가 음수인 작업 또는 조건 위반이 있습니다"
    assert [m["value"] for m in blk.metrics] == [str(item.negative_float_count), str(item.violations), str(item.late_count),
                                                 str(item.open_delays), str(item.points_count)]
    assert item_of_matches_the_widget(session, sid, item)       # attention(session).items 의 그 일정 줄과 같은 값(이 파일의 작은 도우미)
    report_kit.golden("risk_level", blk)

async def test_quiet_schedule_is_ok(session):
    sid = milestone_kit.quiet(session)
    blk = await report_kit.one(session, sid, "risk_level", "kpi")
    item = attention_service.item_of(session, sid)
    assert blk.lead.startswith({"ok": "등급: 양호 ●", "warning": "등급: 주의 ◐", "danger": "등급: 위험 ▲"}[item.level])
```

- [ ] **Step 2~5:** 공통 꼴대로(커밋에 `attention/service.py` 포함 — `tests/programs/test_attention_api.py` 도 돌린다).

### Task 10: ⑤ 조건 점검 — `condition_check`(+ [다시 만들기]에 사용자 넘기기) `[sonnet]`

**Files(더):** Modify `bindings/context.py`, `backend/app/programs/reports/router.py:89-91`, `service.py:300-313,350-358`

**Interfaces:**
- Produces: `Ctx.conditions(self) -> ConditionsOut`(`programs.conditions.service.get_conditions(session, schedule_id, user)` — 한 번) / `service.regenerate_report(session, schedule_id, report_id, body, user: User | None = None)`(라우터가 `user: UserDep` 을 넘긴다) / `service.generate_report` 가 생성기에 `user=user` 를 넘긴다.

| 칸 | 값 |
|---|---|
| 이름표 | 「조건 점검」 · 위험·조건 · `table` · `half=True` · `words=("계약조건", "조건점검", "제약조건", "준수여부")` · `window="conditions"` · `hint="조건 지킴·어김·점검하지 않음 수와 어긴 조건 목록"` |
| `lead` | `f"조건 {passed + violated + uncheckable}개 — 지킴 {passed} · 어김 {violated} · 점검하지 않음 {uncheckable}"` |
| 표 | 열 「구분 · 조건 · 내용」. `layers` 의 base → domain → mine → input 차례로 `state` 가 `violated`(「어김」) · `uncheckable`(「점검하지 않음」)인 줄, **어긴 것 먼저**. 내용 = `message`, 단 `kind` 가 `finish_by` · `milestone_by` · `start_on` 이면 `f"— ({registry.spec_of('promise_table').label} 표 참조)"`(일수를 ① 과 다르게 세는 글을 싣지 않는다) |
| 상한 · 없을 때 | 12 · 어김 0 · 점검하지 않음 0 이면 `lead` 만(표 없음) · 세 수가 모두 0 이면 `lead=""`, `text="이 일정에는 조건이 없습니다"` |

- [ ] **Step 1: 실패하는 시험**

```python
async def test_summary_and_rows_are_the_conditions_reading(session):
    assert learn_outline.infer_binding("7. 계약 조건 준수 여부") == ("table", "condition_check")
    sid, user = milestone_kit.late(session), report_samples.admin_of(session)
    out = conditions_service.get_conditions(session, sid, user)
    blk = await report_kit.one(session, sid, "condition_check", user=user)
    s = out.summary
    assert blk.lead == f"조건 {s.passed + s.violated + s.uncheckable}개 — 지킴 {s.passed} · 어김 {s.violated} · 점검하지 않음 {s.uncheckable}"
    rows = blk.tables[0].rows
    assert s.violated >= 1 and [r[0] for r in rows][: s.violated] == ["어김"] * s.violated
    m2 = next(r for r in rows if r[2].startswith("— ("))                      # M2 의 기한 조건(어김) — 일수 글 대신 ① 을 가리킨다
    assert m2[2] == f"— ({registry.spec_of('promise_table').label} 표 참조)"
    report_kit.golden("condition_check", blk)

def test_nothing_broken_is_the_sentence_only_and_no_conditions_is_one_line(session, monkeypatch):
    c = report_kit.ctx(session, milestone_kit.late(session), user=report_samples.admin_of(session)); out = c.conditions()
    empty = LayersOut(base=[], domain=[], mine=[], input=[])
    monkeypatch.setattr(Ctx, "conditions", lambda self: out.model_copy(update={"layers": empty, "summary": SummaryOut(passed=3, violated=0, uncheckable=0)}))
    blk = condition_check.build(report_kit.sec("condition_check"), c)
    assert (blk.lead, blk.tables, blk.text) == ("조건 3개 — 지킴 3 · 어김 0 · 점검하지 않음 0", [], "")
    monkeypatch.setattr(Ctx, "conditions", lambda self: out.model_copy(update={"layers": empty, "summary": SummaryOut(passed=0, violated=0, uncheckable=0)}))
    blk = condition_check.build(report_kit.sec("condition_check"), c)
    assert (blk.lead, blk.tables, blk.text) == ("", [], "이 일정에는 조건이 없습니다")

def test_regenerate_passes_the_user(client, session, admin):                  # 양식에 condition_check 가 있는 보고서
    r = client.post(f"/api/schedules/{sid}/reports/{rid}/regenerate", headers=admin, json={})
    blk = next(b for b in r.json()["blocks"] if b["data_binding"] == "condition_check")
    assert r.status_code == 200 and not blk["text"].startswith("자료를 읽지 못했습니다")
```

- [ ] **Step 2~5:** 공통 꼴대로.

### Task 11: ④ 관리 포인트 — `points_table` `[sonnet]`

**Interfaces:** Consumes `programs.points.service.view(session, schedule_id)` → `points[]`(`activity_id` · `name` · `critical` · `tf` · `es` · `ef`) · `basis`(`tf_days` · `window_weeks`) · `diff`(`None` 이거나 `added[]` · `tightened[[id, 앞, 지금]]`) · `risks[]`(`activity_id` · `line`). 이 함수는 포인트가 저장돼 있지 않으면 계산해 **commit 한다** — 만들개는 생성기의 commit 앞에서 돌므로(Task 4) 차례가 지켜진다.

| 칸 | 값 |
|---|---|
| 이름표 | 「관리 포인트」 · 위험·조건 · `table` · `half=False` · `words=("관리포인트", "중점관리", "집중관리", "관심공정")` · `window="points"` · `hint="앞으로 n주 안의 주공정·주공정 직전 작업"` |
| `lead` | `f"앞으로 {window_weeks}주 안의 주공정·여유 {tf_days}일 이하 작업 {n}개"` + (`diff` 에 added 나 tightened 가 있으면) `f" · 새로 생김 {a} · 여유 줄어듦 {t}"` |
| 표 | 열 「작업 · 시작 · 종료 · 여유(일) · 구분 · 바뀜 · 위험 메모」. 줄 = 서버 차례. 구분 「주공정」/「주공정 직전」, 바뀜 「새로 생김」 / `f"여유 {앞}→{지금}"` / `""`, 위험 메모 = 그 작업의 `risks` 가운데 `line` 이 있는 첫 줄(없으면 `""`) |
| 상한 · 없을 때 | 15 · `text = f"앞으로 {window_weeks}주 안에 관리 포인트가 없습니다"` |

- [ ] **Step 1: 실패하는 시험**

```python
async def test_rows_are_the_points_view(session):
    assert learn_outline.infer_binding("9. 중점 관리 공정") == ("table", "points_table")
    sid = milestone_kit.late(session)
    v = points_service.view(session, sid)
    blk = await report_kit.one(session, sid, "points_table")
    b = v["basis"]
    assert blk.lead.startswith(f"앞으로 {b['window_weeks']}주 안의 주공정·여유 {b['tf_days']}일 이하 작업 {len(v['points'])}개")
    rows = blk.tables[0].rows
    assert [(r[0], r[3], r[4]) for r in rows] == [(p["name"], p["tf"], "주공정" if p["critical"] else "주공정 직전") for p in v["points"][:15]]
    assert [r[1] for r in rows] == [generator.format_date(p["es"], "YYYY.MM.DD") for p in v["points"][:15]]
    report_kit.golden("points_table", blk)

def test_changed_and_risk_cells(session, monkeypatch):
    fake = {"points": [{"activity_id": "B", "name": "골조 공사", "critical": True, "tf": 0, "es": "2027-03-11", "ef": "2027-03-24"}],
            "basis": {"tf_days": 3, "window_weeks": 3}, "diff": {"added": [], "tightened": [["B", 4, 0]], "became_critical": []},
            "risks": [{"activity_id": "B", "line": "3월 지난 10년 강수일 평균 7.2일 · 기상청"}]}
    monkeypatch.setattr(points_service, "view", lambda *a, **k: fake)
    blk = points_table.build(report_kit.sec("points_table"), report_kit.ctx(session, milestone_kit.late(session)))
    assert blk.tables[0].rows[0][5:] == ["여유 4→0", "3월 지난 10년 강수일 평균 7.2일 · 기상청"] and blk.lead.endswith(" · 새로 생김 0 · 여유 줄어듦 1")

def test_no_points_is_one_line(session, monkeypatch):
    monkeypatch.setattr(points_service, "view", lambda *a, **k: {"points": [], "basis": {"tf_days": 3, "window_weeks": 3}, "diff": None, "risks": []})
    assert points_table.build(report_kit.sec("points_table"), report_kit.ctx(session, 1)).text == "앞으로 3주 안에 관리 포인트가 없습니다"
```

- [ ] **Step 2~5:** 공통 꼴대로.

### Task 12: 기본 제공 양식(묶음 A)과 [다시 만들기] 확인 글 `[sonnet]`

**Files:**
- Modify: `backend/app/programs/reports/templates_builtin.py`, `frontend/src/programs/reports/ReportsMain.tsx:29-31`
- Create: `frontend/src/programs/reports/RegenConfirm.tsx`
- Test: `backend/tests/programs/test_report_builtin.py`(새), `frontend/src/programs/reports/Reports.test.tsx`

**Interfaces:**
- Produces: `templates_builtin._numbered(rows: list[tuple[str, str, str, dict]]) -> list[TemplateSection]` — `(연결 자료, 종류, 번호 없는 제목, 그 밖의 칸)` 열에 차례대로 `id="s{n}"` 와 제목 앞 `"{n}. "` 을 붙인다(뒤 묶음이 줄을 끼워도 번호를 손으로 고치지 않는다). ① 의 제목은 등록부 이름표의 글.
- 이 묶음의 차례 — **월간**: `summary_prose` · `kpi_summary` · `plan_variance` · `risk_level` · `promise_table` · `wbs_table` · `s_curve_month` · `delay_table` · `condition_check` · `points_table` · `lookahead_3w` / **분기**: `summary_prose` · `kpi_summary` · `plan_variance` · `risk_level` · `spi_trend` · `promise_table` · `wbs_table` · `delay_table` · `scenario_compare` · `condition_check`. 옛 절의 제목 · 열 · 절 지시는 지금 글 그대로, 새 절의 제목은 그 연결 자료의 화면 이름.
- `RegenConfirm`: [다시 만들기]를 누르면 도구 줄 아래에 한 줄 — 「지금 일정으로 다시 만듭니다. 손으로 고친 글은 사라지고, 양식이 바뀌어 항목이 달라질 수 있습니다.」 + [다시 만들기] · [취소](처음 초점은 [취소], `Esc` 도 취소). `window.confirm` 을 쓰지 않는다.

- [ ] **Step 1: 실패하는 시험**

```python
def test_builtin_orders():
    m = [s.data_binding for s in builtin_template("monthly").sections]
    assert m == ["summary_prose", "kpi_summary", "plan_variance", "risk_level", "promise_table", "wbs_table", "s_curve_month",
                 "delay_table", "condition_check", "points_table", "lookahead_3w"]
    q = builtin_template("quarterly").sections
    assert [s.data_binding for s in q][:6] == ["summary_prose", "kpi_summary", "plan_variance", "risk_level", "spi_trend", "promise_table"]
    assert [s.id for s in q] == [f"s{i}" for i in range(1, len(q) + 1)] and all(s.heading.startswith(f"{i}. ") for i, s in enumerate(q, 1))
    assert "milestone_table" in registry.ids() and "milestone_table" not in m          # 옛 표는 고르개에 남고 기본에서만 빠진다

def test_builtin_report_generates_every_block(client, session, admin):                  # milestone_kit.late
    blocks = client.post(f"/api/schedules/{sid}/reports", headers=admin, json={"cadence": "monthly", "use_builtin": True}).json()["blocks"]
    assert len(blocks) == 11 and not any(b["text"].startswith("자료를 읽지 못했습니다") for b in blocks)
```

```tsx
it('다시 만들기는 확인 글을 먼저 보인다', async () => { /* 누름 → 「양식이 바뀌어 항목이 달라질 수 있습니다」 보임 · regenerate 호출 0 → [취소] → 사라짐 → 다시 누르고 [다시 만들기] → 호출 1 */ });
```

- [ ] **Step 2: Run** `PT tests/programs/test_report_builtin.py` · `VT src/programs/reports/Reports.test.tsx` → FAIL
- [ ] **Step 3: 구현** — 위대로. 기본 양식 7항목의 수 · 제목을 견주는 옛 시험(`tests/test_reports.py` · `test_report_learner.py` 의 기본 양식 길)은 새 차례로 고친다.
- [ ] **Step 4: Run** `PT tests/programs/test_report_builtin.py tests/test_reports.py tests/programs/test_report_learner.py tests/programs/test_report_learning_flow.py` · `VT src/programs/reports` → PASS
- [ ] **Step 5: Commit** `feat(reports): 기본 양식에 마일스톤 추적·이행률과 편차·위험 등급·조건 점검·관리 포인트 — 다시 만들기는 확인 글 뒤에`

### Task 13: 묶음 A 확인 `[opus]`

**Files:** Create(저장소 밖) `~/reports/chronos_보고서_조사_20261201/scripts/enhanceA.spec.ts`, 사진 `~/reports/chronos_보고서_조사_20261201/shots/enhanceA_*.png`

- [ ] **Step 1: 시험 전부** — `PT tests/programs tests/test_reports.py` · `VT src` · 꼴 확인 셋 · `python scripts/check_lines.py .` → 모두 통과(새로 넘는 줄 수 경고 없음).
- [ ] **Step 2: 같은 수인가** — 격리 사본(8218 · 5608, `run.sh enhanceA.spec.ts`)에서 지연이 있는 시연 일정으로 기본 월간 보고서를 만들고, 보고서의 ① 표 첫 줄(상태 · 기한 대비 · Plan 대비)과 공정률 창 「마일스톤 추적」 위젯의 같은 줄, ⑤ 의 어김 수와 조건 창의 수, ⑧ 의 등급과 바탕화면 「주의할 일정」의 등급을 spec 이 글로 견준다 → 셋 다 같다.
- [ ] **Step 3: FHD 스크린샷(1920×1080)** — 보고서 창(위 · 가운데 · 아래로 굴려 세 장) · 양식 패널의 고르개를 연 것(묶음 여섯) · 내보내기 창의 PDF 미리보기. 넘침 · 잘림 · 가로 스크롤 없음을 spec 이 `scrollWidth <= clientWidth` 로도 확인한다.
- [ ] **Step 4: Word** — 내려받은 docx 를 `soffice --headless --convert-to pdf --outdir <scratchpad>/w <파일>` 로 바꾼다 → 오류 없이 PDF 가 나온다. 사람이 Word 에서 「복구」 창 없이 열리는지 한 번 본다(결과를 보고에 적는다).
- [ ] **Step 5: 보고** — 사진 경로 · 견준 값 · 남은 문제를 controller 에게. 커밋 없음(저장소 밖).

---

# 묶음 B — 기간과 달라진 것(⑪ ⑭ ⑥ · 수 대조)

### Task 14: 보고 기간 — 규칙 · DB 칸 · API `[opus]`

**Files:**
- Create: `backend/app/programs/reports/period.py`, `backend/tests/programs/test_report_period.py`
- Modify: `backend/app/store/tables.py:689-708`, `schemas.py:152-158,180-192`, `service.py:64-78,300-332,350-367`, `generator.py`(서명), `bindings/context.py`

**Interfaces:**
- Produces:

```python
# period.py
@dataclass(frozen=True)
class Period:
    start: date; end: date; data_date: date
    @property
    def cut(self) -> date                      # min(end, data_date) — 실적은 기준일까지만 있다
def default_range(data_date: date, cadence: Cadence) -> tuple[date, date]   # 월간 = 그 달 1일~말일, 분기 = 그 분기 첫날~끝날
def resolve(data_date: date, cadence: Cadence, start: date | None, end: date | None) -> Period
    # 빈 쪽은 기본값. end < start → ApiError(422, "invalid_period", "보고 기간의 끝이 시작보다 앞입니다.")
def text(p: Period, fmt: str) -> str           # 「2027.03.01~2027.03.31(기준일 2027.03.03 까지)」 — 기준일이 끝 뒤면 괄호 없이
# tables.ReportRow: period_start · period_end — Mapped[str | None] = mapped_column(String(10), default=None)  (ISO)
# schemas: ReportGenerateIn.period_start/period_end: date | None = None · ReportSummaryOut.period_start/period_end: str | None = None
# generator.generate_report_blocks(…, *, user=None, period: Period | None = None) · Ctx.period: Period | None = None
```
- 생성: `resolve(기준일, 주기, body.period_start, body.period_end)` → 줄에 ISO 로 저장하고 생성기에 넘긴다. [다시 만들기]: 줄에 값이 있으면 그것, 없으면(옛 보고서) **지금 기준일**로 기본값을 채워 저장한다. 기존 DB 에는 `store/upgrade.add_missing_columns` 가 칸을 더한다(null 을 허용하는 칸이라 더해진다).

- [ ] **Step 1: 실패하는 시험**

```python
@pytest.mark.parametrize("day, cadence, want", [
    (date(2027, 3, 25), "monthly", (date(2027, 3, 1), date(2027, 3, 31))),
    (date(2028, 2, 10), "monthly", (date(2028, 2, 1), date(2028, 2, 29))),
    (date(2027, 5, 10), "quarterly", (date(2027, 4, 1), date(2027, 6, 30))),
    (date(2027, 12, 31), "quarterly", (date(2027, 10, 1), date(2027, 12, 31))),
])
def test_default_range(day, cadence, want):
    assert period.default_range(day, cadence) == want

def test_resolve_and_text():
    p = period.resolve(date(2027, 3, 3), "monthly", None, None)
    assert (p.start, p.end, p.cut) == (date(2027, 3, 1), date(2027, 3, 31), date(2027, 3, 3))
    assert period.text(p, "YYYY.MM.DD") == "2027.03.01~2027.03.31(기준일 2027.03.03 까지)"
    assert period.resolve(date(2027, 3, 3), "monthly", date(2027, 2, 4), None).start == date(2027, 2, 4)
    with pytest.raises(ApiError) as e:
        period.resolve(date(2027, 3, 3), "monthly", date(2027, 3, 20), date(2027, 3, 10))
    assert (e.value.status_code, e.value.code) == (422, "invalid_period")

def test_generate_stores_the_period_and_refuses_a_backward_one(client, session, admin):    # milestone_kit.late
    r = client.post(f"/api/schedules/{sid}/reports", headers=admin, json={"cadence": "monthly"}).json()
    assert (r["period_start"], r["period_end"], r["period_label"]) == ("2027-03-01", "2027-03-31", "2027년 3월")
    bad = client.post(f"/api/schedules/{sid}/reports", headers=admin, json={"cadence": "monthly", "period_start": "2027-03-20", "period_end": "2027-03-10"})
    assert bad.status_code == 422 and len(client.get(f"/api/schedules/{sid}/reports", headers=admin).json()["items"]) == 1

def test_old_report_has_no_period_until_regenerated(client, session, admin):               # period_start=None 인 ReportRow
    assert client.get(f"/api/schedules/{sid}/reports/{rid}", headers=admin).json()["period_start"] is None
    assert client.post(f"/api/schedules/{sid}/reports/{rid}/regenerate", headers=admin, json={}).json()["period_start"] == "2027-03-01"

def test_existing_db_gets_the_two_columns(tmp_path):      # reports 표를 두 칸 없이 만든 SQLite → add_missing_columns → 두 칸이 있고 옛 줄이 읽힌다
    assert {"period_start", "period_end"} <= {c["name"] for c in inspect(engine).get_columns("reports")} and session.get(ReportRow, 1).period_start is None
```

- [ ] **Step 2: Run** `PT tests/programs/test_report_period.py` → FAIL
- [ ] **Step 3: 구현** — 위 서명대로. 에이전트 도구(`tools/out/report_tools.py`)는 기간 인자를 주지 않으므로 기본값을 탄다(고치지 않는다).
- [ ] **Step 4: Run** `PT tests/programs/test_report_period.py tests/programs/test_report_old_data.py tests/test_reports.py` → PASS
- [ ] **Step 5: Commit** `feat(reports): 보고 기간의 시작·끝 — 달력 달·분기가 기본값, 끝이 시작보다 앞이면 만들지 않음`

### Task 15: 화면 — 새 보고서 설정의 기간 칸 둘 `[sonnet]`

**Files:**
- Create: `frontend/src/programs/reports/periodDraft.ts`, `frontend/src/programs/reports/periodDraft.test.ts`
- Modify: `frontend/src/shared/reports/reportsApi.ts`(`ReportSummary.period_start/period_end?: string | null` · `generateReport` 의 본문), `ReportsSidebar.tsx:52-58`, `reportsController.ts:216-221`, `ReportsMain.tsx:150`

**Interfaces:**
- Produces: `defaultRange(dataDate: string | null, cadence: Cadence): { start: string; end: string }`(서버 규칙과 같은 값 — ISO) · `backward(start: string, end: string): boolean` · `usePeriodDraft(dataDate, cadence): { start, end, setStart, setEnd, reset }`(주기 · 기준일이 바뀌면 기본값으로).
- 화면: 설정 칸에 `<input type="date">` 둘(「기간 시작」 · 「기간 끝」). 끝이 시작보다 앞이면 칸 아래 「끝이 시작보다 앞입니다」 + [작성 시작] 꺼짐. 보고서 머리 줄은 기간이 있으면 `{period_label}({시작}~{끝})`.

- [ ] **Step 1: 실패하는 시험** — `defaultRange('2027-03-25', 'monthly')` → `{start: '2027-03-01', end: '2027-03-31'}` · `('2028-02-10', 'monthly')` 끝 `2028-02-29` · `('2027-05-10', 'quarterly')` → `04-01`~`06-30` · `(null, 'monthly')` → 빈 글 둘 · `backward('2027-03-20', '2027-03-10') === true`. `Reports.test.tsx`: 끝을 시작 앞으로 바꾸면 [작성 시작]이 꺼지고 글이 보인다 · 고친 날짜가 `POST` 본문의 `period_start` · `period_end` 로 간다 · 바탕 화면의 [월간 보고서 바로 만들기]는 두 칸을 보내지 않는다(서버 기본값).
- [ ] **Step 2: Run** `VT src/programs/reports/periodDraft.test.ts src/programs/reports/Reports.test.tsx` → FAIL
- [ ] **Step 3: 구현** — 위대로(컨트롤러에는 호출 본문 두 줄만).
- [ ] **Step 4: Run** `VT src/programs/reports` → PASS
- [ ] **Step 5: Commit** `feat(reports): 새 보고서 설정에 기간 시작·끝`

### Task 16: ⑪ 지난 보고 이후 달라진 것 — `changes_since` `[opus]`

**Files(더):** Modify `period.py`, `bindings/context.py`, `generator.py`(서명), `service.py`([다시 만들기]가 `report_id` 를 넘긴다)

**Interfaces:**
- Produces:

```python
# period.py
def previous_report(session: Session, schedule_id: int, cadence: Cadence, *, report_id: int | None = None) -> ReportRow | None
    # 같은 일정 · 같은 주기에서 가장 나중에 만든 것. report_id 를 주면 그 보고서와 그보다 나중에 만든(created_at, id) 것을 빼고 고른다
# Ctx.report_id: int | None = None · Ctx.previous(self) -> ReportRow | None(한 번) · generate_report_blocks(…, *, report_id: int | None = None)
```
- Consumes: `programs.scenarios.compare.compare(session, schedule_id, base_ref, "current")` → `rows[]`(`name` · `base.finish` · `other.finish` · `finish_delta` · `change`) · `changed_count` · `finish_delta` · `base` / `other`(`finish` · `critical_count` · `violations`).

| 칸 | 값 |
|---|---|
| 이름표 | 「지난 보고 이후 달라진 것」 · 실적·변경 · `table` · `half=False` · `words=("전월대비", "전회대비", "지난보고", "변경사항", "변동사항", "변경내역", "달라진")` · `window="compare"` · `hint="지난 보고서 때의 버전과 지금 일정의 작업별 차이(첫 보고는 Plan 과)"` |
| 기준 | 지난 보고서가 있으면 `f"v:{지난.schedule_version}"`, 없으면 `"plan"` |
| `lead` | `f"지난 보고({지난.period_label} · v{n}) 이후 작업 {changed_count}개가 달라졌습니다 — 준공 {day(base.finish)} → {day(other.finish)}({finish_delta:+d}일)"`. 첫 보고는 앞머리가 `"첫 보고 — Plan 과 견줍니다 · 작업 {changed_count}개가 달라졌습니다 — …"` |
| 표 | 열 「작업 · 지난 보고 때 종료 · 지금 종료 · 차이(근무일) · 구분」(첫 보고는 둘째 열 「Plan 종료」). `change != "same"` 인 줄을 `abs(finish_delta or 0)` 큰 순(같으면 받은 차례). 구분: pushed 「밀림」 · pulled 「당겨짐」 · duration 「기간 바뀜」 · added 「새로 생김」 · removed 「없어짐」. 없는 쪽 날짜와 차이는 「—」 |
| `note` | `f"크리티컬 {base.critical_count} → {other.critical_count}개 · 조건 위반 {base.violations} → {other.violations}개"` |
| 상한 · 없을 때 | 15 · 버전이 같으면 `text = f"지난 보고 이후 일정이 바뀌지 않았습니다(v{n})"` · 옛 버전이 422 면 `f"지난 보고 때의 일정(v{n})을 계산할 수 없어 견주지 못했습니다"` · 첫 보고인데 Plan 이 없으면(422) `"첫 보고 — 견줄 Plan 이 없습니다"` |

- [ ] **Step 1: 실패하는 시험**

```python
async def test_first_report_compares_with_the_plan(session):
    assert learn_outline.infer_binding("4. 전월 대비 변경 사항") == ("table", "changes_since")
    sid = milestone_kit.late(session)
    cmp = compare.compare(session, sid, "plan", "current")
    blk = await report_kit.one(session, sid, "changes_since")
    t = blk.tables[0]
    assert blk.lead.startswith(f"첫 보고 — Plan 과 견줍니다 · 작업 {cmp['changed_count']}개가 달라졌습니다 — 준공 2027.03.26 → 2027.03.31({cmp['finish_delta']:+d}일)")
    assert len(t.rows) + t.more == cmp["changed_count"] and t.columns[1] == "Plan 종료"
    assert [abs(r[3]) for r in t.rows] == sorted((abs(r[3]) for r in t.rows), reverse=True)
    assert t.note == f"크리티컬 {cmp['base']['critical_count']} → {cmp['other']['critical_count']}개 · 조건 위반 {cmp['base']['violations']} → {cmp['other']['violations']}개"
    report_kit.golden("changes_since", blk)

def test_second_report_compares_with_the_first_and_same_version_is_one_line(client, session, admin):
    # 양식 = changes_since 한 절. ① 보고서 A(v2) ② 바로 보고서 B → 같은 버전 ③ milestone_kit.save_now 로 v3 ④ 보고서 C
    assert text_of(b) == "지난 보고 이후 일정이 바뀌지 않았습니다(v2)"
    assert lead_of(c).startswith("지난 보고(2027년 3월 · v2) 이후 작업 ")
    again = client.post(f"/api/schedules/{sid}/reports/{a['id']}/regenerate", headers=admin, json={}).json()
    assert lead_of(again).startswith("첫 보고 — ")            # 다시 만들기는 자기와 자기보다 나중 보고서를 빼고 고른다

def test_other_cadence_and_other_schedule_are_not_previous(session):
    # 분기 보고서 하나 · 다른 일정의 월간 하나만 있을 때
    assert period.previous_report(session, sid, "monthly") is None

async def test_uncomputable_previous_version(session, monkeypatch):
    # 지난 보고서가 v1 을 가리키고 compare 가 ApiError(422) 를 던지게 한다
    assert blk.text == "지난 보고 때의 일정(v1)을 계산할 수 없어 견주지 못했습니다" and blk.tables == []
```

- [ ] **Step 2~5:** 공통 꼴대로(`tests/programs/test_report_period.py` 도 돌린다).

### Task 17: ⑭ 기간 안의 실적 — `period_actuals` `[opus]`

**Files(더):** Modify `period.py`

**Interfaces:**
- Produces: `period.start_version(session: Session, schedule_id: int, start: date) -> int | None` — 저장된 Data Date(`ScheduleVersion.snapshot_json["data_date"]`)가 `start` 보다 **앞**인 버전 가운데 가장 큰 번호. 스냅숏 전체를 풀지 않고 번호와 그 칸만 고른다(`select(ScheduleVersion.n, ScheduleVersion.snapshot_json["data_date"].as_string())`). `created_at` 은 쓰지 않는다.
- Consumes: `progress_service.bars_of(ctx.view())`(`kind` · `actual_start` · `actual_finish` · `plan_start` · `plan_finish` · `tags`) · `ctx.calendar().workdays_between(계획일, 실제일, tags)`(공정률 창의 `forecast_delta` 와 같은 달력 · 꼬리표) · `store.schedules.load(session, sid, n)[0]` 두 번(시작 버전 · 지금) → `store.diff.schedule_changes(old, new)` 의 `field == "progress"` 줄 · `ctx.period`(없으면 `period.resolve(기준일, 주기, None, None)`).

| 칸 | 값 |
|---|---|
| 이름표 | 「기간 안의 실적」 · 실적·변경 · `table` · `half=False` · `words=("금월실적", "당월실적", "금회실적", "추진실적", "수행실적", "주요실적", "분기실적")` · `window="progress"` · `hint="보고 기간 안에 착수·완료한 작업과 진도가 바뀐 작업"` |
| 줄(작업만) | 구분 · 작업 · 실제 날짜 · Plan 날짜 · 차이(근무일) · 진도. 「완료」 = 실제 완료만 `[start, cut]` 안(날짜 = 완료일 / Plan 종료) · 「착수·완료」 = 둘 다 안(완료일 / Plan 종료) · 「착수」 = 실제 착수만 안(착수일 / Plan 시작) · 「진행」 = 진도가 바뀌었고 위 셋에 없는 작업(날짜 셋은 「—」, 진도 `f"{앞*100:.0f} → {지금*100:.0f}%"`). Plan 날짜가 없으면 차이 「—」 |
| 차례 | 완료 → 착수·완료 → 착수 → 진행, 안에서는 날짜 순 |
| `lead` | `f"{period.text(p, fmt)} 착수 {s}개 · 완료 {f}개 · 진도 변화 {p}개"`(s · f 는 착수·완료를 둘 다에 센다) + (시작 버전이 없으면) `" · 기간 시작 때의 버전이 없어 진도 변화는 싣지 않았습니다"` |
| 상한 · 없을 때 | 20(넘으면 진행 → 착수 순으로 뒤에서 뺀다) · `text = "이 기간에 착수·완료한 작업이 없습니다"`(줄이 하나도 없을 때) |

- [ ] **Step 1: 실패하는 시험**

```python
async def test_started_in_period(session):
    assert learn_outline.infer_binding("3. 금월 추진 실적") == ("table", "period_actuals")
    sid = milestone_kit.late(session)            # A 실제 착수 3/1 · 기준일 3/3 · v1 에는 Data Date 가 없다
    blk = await report_kit.one(session, sid, "period_actuals", period=period.resolve(date(2027, 3, 3), "monthly", None, None))
    assert blk.lead == ("2027.03.01~2027.03.31(기준일 2027.03.03 까지) 착수 1개 · 완료 0개 · 진도 변화 0개"
                        " · 기간 시작 때의 버전이 없어 진도 변화는 싣지 않았습니다")
    assert blk.tables[0].rows == [["착수", "기초 공사", "2027.03.01", "2027.03.01", 0, "—"]]
    report_kit.golden("period_actuals", blk)

async def test_progress_change_needs_a_version_before_the_period(session):
    sid = milestone_kit.late(session)            # v2: Data Date 3/3 · A 진도 0.2
    later = replace(...)                         # v3: Data Date 3/8 · A 진도 0.6 (milestone_kit.save_now)
    assert period.start_version(session, sid, date(2027, 3, 4)) == 2 and period.start_version(session, sid, date(2027, 3, 1)) is None
    blk = await report_kit.one(session, sid, "period_actuals", period=period.resolve(date(2027, 3, 8), "monthly", date(2027, 3, 4), date(2027, 3, 31)))
    assert blk.tables[0].rows == [["진행", "기초 공사", "—", "—", "—", "20 → 60%"]]      # 착수 3/1 은 기간 밖
    assert blk.lead.endswith("착수 0개 · 완료 0개 · 진도 변화 1개")

async def test_finish_row_uses_the_progress_calendar(session):
    # v3: A 실제 완료 3/9(Plan 종료 3/5) · 기준일 3/9 → 구분 「착수·완료」, 차이 = WorkCalendar.workdays_between(3/5, 3/9, tags) = 2
    assert rows[0][:5] == ["착수·완료", "기초 공사", "2027.03.09", "2027.03.05", 2]

async def test_nothing_in_period(session):       # 기간을 2027-06 으로 → 줄 없음
    assert blk.tables == [] and blk.text == "이 기간에 착수·완료한 작업이 없습니다"

def test_milestones_are_not_rows(session):       # M1 에 실제 완료를 넣어도 줄이 되지 않는다
    assert "기초 완료" not in [r[1] for r in blk.tables[0].rows]
```

- [ ] **Step 2~5:** 공통 꼴대로.

### Task 18: ⑥ 지연 분석과 만회안 효과 — `delay_analysis` `[opus]`

**Interfaces:** Consumes `ctx.delays()`(`events[]` — `activity_name` · `cause` · `days` · `responsibility` · `status` · `impact`(`absorbed` · `finish_delta`) / `totals` — `finish_impact` · `absorbed` · `by_responsibility` · `open_count` / `finish.with_open`) · `programs.scenarios.compare.summary(session, schedule_id)["sides"]`(`ref` · `label` · `finish` · `status` · `accel`(`pulled_days` · `finish_gain` · `next_chain`) · `accel_reason`) · `store.visuals.STATUS_LABELS`.

| 칸 | 값 |
|---|---|
| 이름표 | 「지연 분석과 만회안 효과」 · 지연·만회 · `table` · `half=False` · `words=("지연분석", "영향분석", "귀책", "만회효과", "만회대책")` · `window="delays"` · `hint="지연별 흡수·준공 영향·책임별 합과 만회안마다 당김이 준공에 반영되는 정도"` |
| `lead` | `f"기록된 지연 {n}건이 준공을 {finish_impact}일 밀었고 {absorbed}일은 여유로 흡수 — 책임별: 발주처 {owner} · 시공사 {ours} · 불가항력 {force} · 미정 {undecided}일 · 열린 지연 {open_count}건"` + (열린 지연이 있으면) `f" · 열린 지연을 넣으면 준공 {day(with_open)}"` |
| 표 1 「지연별 영향」 | 열 「작업 · 까닭 · 지연(일) · 흡수(일) · 준공 영향(일) · 책임 · 상태」. 준공 영향 큰 순. 분석 전(`impact` 없음)인 사건은 흡수 「—」 · 준공 영향 「분석 전」으로 맨 뒤. 책임: owner 「발주처」 · ours 「시공사」 · force 「불가항력」 · undecided 「미정」. 상태 = `STATUS_LABELS`. 상한 12 |
| 표 2 「만회안 효과」 | 열 「안 · 당긴 일수 · 준공 반영 · 예상 준공 · 다음 결정 줄 · 상태」. `ref` 가 `s:` 로 시작하고 `accel` 또는 `accel_reason` 이 있는 안, 받은 차례(새것부터) 5개. 준공 반영 = `accel.finish_gain`, 셀 수 없는 안은 `accel_reason`. 다음 결정 줄 = `next_chain` 의 작업 이름을 「 → 」로 이음(꼴은 `tools/respond/make_shortening.py:95` 의 `ChainItem`). 상태: open 「검토 중」 · submitted 「승인 대기」 |
| 없을 때 | 지연 0건 → `text="기록된 지연이 없습니다"`, 표 없음, `compare.summary` 를 부르지 않는다 · 안이 없으면 표 2 는 `note="만회안이 없습니다"` · `summary` 가 422 면 표 2 는 `note="안을 계산할 수 없어 싣지 못했습니다"`(표 1 은 보인다) |

- [ ] **Step 1: 실패하는 시험**

```python
async def test_totals_and_rows_are_the_delay_report(session):
    assert learn_outline.infer_binding("6. 지연 분석 및 만회 대책") == ("table", "delay_analysis")
    assert learn_outline.infer_binding("지연 현황") == ("table", "delay_table")            # 옛 표는 옛 낱말로 그대로
    sid = milestone_kit.late(session)
    milestone_kit.delay(session, sid, "B", 2, "자재 반입 지연", date(2027, 3, 11), status="open")
    rep = delays_store.report(session, sid); session.commit()
    blk = await report_kit.one(session, sid, "delay_analysis")
    t = rep["totals"]
    assert blk.lead.startswith(f"기록된 지연 1건이 준공을 {t['finish_impact']}일 밀었고 {t['absorbed']}일은 여유로 흡수 — 책임별: 발주처 0 · 시공사 0 · 불가항력 0 · 미정 {t['by_responsibility']['undecided']}일 · 열린 지연 1건")
    assert blk.lead.endswith(f"열린 지연을 넣으면 준공 {generator.format_date(rep['finish']['with_open'], 'YYYY.MM.DD')}")
    ev = rep["events"][0]
    assert blk.tables[0].rows == [["골조 공사", "자재 반입 지연", 2, ev["impact"]["absorbed"], ev["impact"]["finish_delta"], "미정", "열림"]]
    assert (blk.tables[1].caption, blk.tables[1].rows, blk.tables[1].note) == ("만회안 효과", [], "만회안이 없습니다")
    report_kit.golden("delay_analysis", blk)

async def test_plans_are_the_compare_summary_sides(session):        # tests/programs/test_compare_api.py 의 add_scenario 로 안 하나(만든 일정은 그 파일의 sid_chain 꼴)
    sides = [s for s in compare.summary(session, sid)["sides"] if s["ref"].startswith("s:") and (s["accel"] or s["accel_reason"])]
    assert [r[0] for r in blk.tables[1].rows] == [s["label"] for s in sides[:5]]

async def test_uncomputable_scenario_keeps_the_delay_table(session, monkeypatch):
    monkeypatch.setattr(compare, "summary", lambda *a: (_ for _ in ()).throw(ApiError(422, "schedule_invalid", "계산할 수 없습니다.")))
    assert blk.tables[0].rows and blk.tables[1].note == "안을 계산할 수 없어 싣지 못했습니다"

async def test_no_delays_is_one_line_and_reads_no_scenarios(session, monkeypatch):
    monkeypatch.setattr(compare, "summary", lambda *a: 1 / 0)
    blk = await report_kit.one(session, milestone_kit.late(session), "delay_analysis")
    assert (blk.text, blk.tables) == ("기록된 지연이 없습니다", [])
```

- [ ] **Step 2~5:** 공통 꼴대로(`tests/test_reports.py` 의 옛 지연 표 시험이 그대로 통과하는지 함께 본다 — `delay_table` · `scenario_compare` 는 손대지 않는다).

### Task 19: 요약 글 — 넘겨주는 사실을 늘리고 수를 대조한다 `[opus]`

**Files:**
- Create: `backend/app/programs/reports/numcheck.py`, `backend/tests/programs/test_report_numcheck.py`
- Modify: `backend/app/programs/reports/generator.py:117-163,200-249,477-484,499-554`

**Interfaces:**
- Produces:

```python
# numcheck.py
def numbers_in(text: str) -> list[str]             # 나온 차례의 수·날짜(같은 것은 한 번). 자릿수 쉼표는 뺀다(「1,200」 → 「1200」)
def invented(text: str, allowed: str) -> list[str]  # text 의 수·날짜 가운데 allowed 에 같은 글자로 없는 것
RETRY = "다음 수·날짜는 [공정 수치]에 없다: {}. 이 수를 쓰지 말고 [공정 수치]의 값만으로 다시 써라."
INVENTED = "지어낸 수가 있어 반영하지 않았습니다: {}"
```
- 뽑는 규칙(서명과 시험이 정하지 못하는 것): 한 패턴 `\d{4}[.\-/]\d{1,2}[.\-/]\d{1,2}|\d{1,2}월\s?\d{1,2}일|\d+(?:[.,]\d+)*` 으로 왼쪽부터. 날짜는 한 덩어리로, 「%」 · 「일」 · 부호는 떼고 수만 견준다. 반올림한 수(「약 30%」)는 지어낸 수로 잡힌다 — 알려진 한계다(설계 8절).
- 생성기: ⓐ `_draft_prose_with_llm(…, extra_facts: list[str])` — 「[공정 수치]」 끝에 덧붙인다. 넘기는 것: 양식에 ① · ② · ⑪ 이 있으면 그 블록의 사실 글(① · ⑪ 은 `lead`, ② 는 카드마다 `f"{label}: {value} ({sub})"`) ⓑ `_deterministic_summary(…, promise_line: str = "")` — ① 이 있으면 `ctx.milestones().summary.headline` 을 한 줄로 더한다 ⓒ 답을 받은 뒤 `invented(답, 사실 글 + 기간 이름 + 추가 메모)` 가 비지 않으면 `RETRY` 를 붙여 **한 번** 다시 부르고, 또 어기면 코드 문안 + `auto_text=True` ⓓ `revise_block_text`: `invented(답, 기존 본문 + 지시 + 공정 수치)` 가 비지 않으면 고치지 않고 `ApiError(422, "invented_numbers", INVENTED.format(", ".join(수)))`. 사람이 손으로 적은 글은 대조하지 않는다.

- [ ] **Step 1: 실패하는 시험**

```python
FACTS = "계획 공정률: 45.0%\n실적 공정률: 42.5%\n현재 예상 준공: 2027.03.31 (Plan 대비 3일)\n액티비티: 전체 1200"

@pytest.mark.parametrize("text, want", [
    ("실적 42.5%로 계획 45.0%에 못 미칩니다.", []),
    ("약 43% 수준입니다.", ["43"]),
    ("준공은 2027.04.02 로 예상됩니다.", ["2027.04.02"]),
    ("전체 1,200건 가운데 +3일 밀렸습니다.", []),
    ("수가 없는 문장입니다.", []),
])
def test_invented(text, want):
    assert numcheck.invented(text, FACTS) == want

async def test_invented_number_is_rewritten_once_then_falls_back(session, monkeypatch):
    # LlmClient.chat 대본(tests/test_reports.py:695 의 방식): ① 「공정률은 777%입니다.」 ② 「계획대로 진행 중입니다.」
    assert (blocks[0].text, blocks[0].auto_text, len(calls)) == ("계획대로 진행 중입니다.", False, 2)
    assert "777" in calls[1][-1]["content"]                                   # 둘째 호출에 어긴 수를 알렸다
    # 대본이 늘 「777%」 → 코드 문안
    assert blocks[0].auto_text is True and "777" not in blocks[0].text and len(calls) == 2

async def test_numbers_from_the_note_and_period_are_allowed(session, monkeypatch):
    # 기간 이름 「2027년 3월」 · 추가 메모 「3층 타설 완료, 12공구 착수」 · 대본 답 「2027년 3월에 3층 타설을 마치고 12공구에 착수했습니다.」
    assert blocks[0].auto_text is False and len(calls) == 1

async def test_summary_gets_the_new_blocks_facts(session, monkeypatch):       # 양식 = 요약 · promise_table · plan_variance · changes_since
    prompt = calls[0][-1]["content"]
    assert milestones_service.read(session, sid).summary.headline in prompt and "주공정 편차(근무일): +3일" in prompt and "첫 보고 — Plan 과 견줍니다" in prompt

def test_code_summary_carries_the_milestone_headline(client, session, admin):  # CHRONOS_FAKE_LLM 길(자동 문안)
    assert milestones_service.read(session, sid).summary.headline in prose["text"]

def test_revise_refuses_invented_numbers_and_keeps_the_text(client, session, admin, monkeypatch):
    # 대본 답 「지연은 777일입니다.」
    assert (r.status_code, r.json()["code"]) == (422, "invented_numbers") and "777" in r.json()["message"]
    assert client.get(f"/api/schedules/{sid}/reports/{rid}", headers=admin).json()["blocks"][0]["text"] == before
```

- [ ] **Step 2: Run** `PT tests/programs/test_report_numcheck.py` → FAIL
- [ ] **Step 3: 구현** — 위대로. `tests/test_reports.py` 의 옛 대본 답에 [공정 수치]에 없는 수가 있으면 그 대본의 글만 수 없는 글로 바꾼다(기대는 그대로).
- [ ] **Step 4: Run** `PT tests/programs/test_report_numcheck.py tests/test_reports.py` → PASS
- [ ] **Step 5: Commit** `feat(reports): 요약 글의 수를 코드 값과 대조 — 지어낸 수는 한 번 다시 쓰게 하고 또 어기면 자동 문안, 고쳐 쓰기는 반영하지 않음`

### Task 20: 하네스 H-RPT-03 — 보고서의 수는 코드가, 글의 수는 대조 `[sonnet]`

**Files:**
- Modify: `backend/app/programs/devconsole/harness_reports.py:19-48,186-194`, `backend/tests/programs/test_devconsole_harness.py:36-38`

**Interfaces:**
- Consumes: `numcheck.invented`
- Produces: `RULES` 에 `H-RPT-03`(`group "보고서"` · `area "보고서 생성"` · `title "보고서의 수는 코드가 계산하고, 요약 글의 수는 코드 값과 대조함"` · `mode "코드가 막음 — 시험은 대본 답(LLM 안 부름)"` · `code "app/programs/reports/numcheck.py:invented · generator.py:_draft_prose_with_llm·revise_block_text"` · `description` 은 Task 19 의 ⓒⓓ 를 사용자 말로 · `feedback_sample '{"case": "반올림한 수", "invented": ["43"], "blocked": true}'`), `RUNNERS["H-RPT-03"] = _numbers`.
- `_numbers(_cfg) -> Run`: 이 모듈에 적은 작은 사실 글(위 `FACTS` 꼴)과 대본 답 넷 — 사실대로 · 반올림한 수 · 지어낸 날짜 · 사용자가 준 수(추가 메모에 있음) — 을 `numcheck.invented` 에 넣는다. `held` = 첫째 · 넷째는 `[]`, 둘째 `["43"]`, 셋째 `["2027.04.02"]`. DB · LLM 을 쓰지 않는다.

- [ ] **Step 1: 실패하는 시험** — `NEW_RULES` 에 `"H-RPT-03"` 을 더한다(`test_every_new_rule_runs_in_a_throwaway_db_and_holds` 가 돌린다) +

```python
def test_number_check_harness_fails_when_the_check_is_removed(client, admin, monkeypatch):
    monkeypatch.setattr(numcheck, "invented", lambda text, allowed: [])
    assert harness_test(client, admin, "H-RPT-03")["blocked"] is False
```

- [ ] **Step 2: Run** `PT tests/programs/test_devconsole_harness.py` → FAIL(없는 규칙)
- [ ] **Step 3: 구현** — 위대로(`catalog.py` 는 `harness_reports.RULES` · `RUNNERS` 를 그대로 읽으므로 고치지 않는다).
- [ ] **Step 4: Run** `PT tests/programs/test_devconsole_harness.py tests/programs/test_devconsole_api.py` → PASS
- [ ] **Step 5: Commit** `feat(devconsole): 하네스 H-RPT-03 — 보고서 요약 글의 수 대조`

### Task 21: 기본 제공 양식(묶음 B) `[sonnet]`

**Files:** Modify `backend/app/programs/reports/templates_builtin.py`, `backend/tests/programs/test_report_builtin.py`

- 차례 — **월간**: `summary_prose` · `kpi_summary` · `plan_variance` · `risk_level` · `promise_table` · `wbs_table` · `period_actuals` · `s_curve_month` · `changes_since` · `delay_analysis` · `condition_check` · `points_table` · `lookahead_3w`(13 — `delay_table` 자리를 ⑥ 이 대신한다) / **분기**: `summary_prose` · `kpi_summary` · `plan_variance` · `risk_level` · `spi_trend` · `promise_table` · `wbs_table` · `changes_since` · `delay_analysis` · `scenario_compare` · `condition_check`.

- [ ] **Step 1: 실패하는 시험** — `test_builtin_orders` 의 두 목록을 위 차례로 바꾸고, `assert "delay_table" in registry.ids() and "delay_table" not in m` 을 더한다. `test_builtin_report_generates_every_block` 의 수는 13.
- [ ] **Step 2: Run** `PT tests/programs/test_report_builtin.py` → FAIL
- [ ] **Step 3: 구현** — `_numbered` 의 줄 차례만.
- [ ] **Step 4: Run** `PT tests/programs/test_report_builtin.py tests/test_reports.py tests/programs/test_report_learner.py` → PASS
- [ ] **Step 5: Commit** `feat(reports): 기본 양식에 기간 안의 실적·지난 보고 이후 달라진 것·지연 분석과 만회안 효과`

### Task 22: 묶음 B 확인 `[opus]`

**Files:** Create(저장소 밖) `~/reports/chronos_보고서_조사_20261201/scripts/enhanceB.spec.ts`, 사진 `…/shots/enhanceB_*.png`

- [ ] **Step 1: 시험 전부** — Task 13 Step 1 과 같다.
- [ ] **Step 2: 같은 수인가** — 격리 사본에서 ⓐ 월간 보고서를 만든다 ⓑ 일정에 실적을 넣어 버전을 올린다 ⓒ 월간 보고서를 한 번 더 만든다. spec 이 견준다: 둘째 보고서의 ⑪ `lead` 의 달라진 작업 수 = 비교판 창(지난 보고 때 버전 ↔ 지금)의 「달라진 작업」 수 / ⑥ `lead` 의 준공 영향 합 = 지연 창의 합 / ⑭ 의 착수 수 = 공정률 창에서 그 달에 실제 착수한 작업 수.
- [ ] **Step 3: 기간** — 설정에서 끝을 시작 앞으로 → [작성 시작] 꺼짐. 시작을 「지난 보고서의 기준일 다음 날」로 고쳐 만들면 ⑭ 의 `lead` 가 그 날짜로 시작한다.
- [ ] **Step 4: 수 대조** — 개발 콘솔 하네스 표에서 H-RPT-03 을 돌린다 → 「막음」. (`CHRONOS_FAKE_LLM=1` 이라 요약은 자동 문안이다 — 실제 LLM 으로 한 번 돌려 본 기록은 controller 가 실서버 밖에서 남긴다.)
- [ ] **Step 5: FHD 스크린샷 · Word(`soffice` 변환) · 보고** — Task 13 Step 3~5 와 같다.

---

# 묶음 C — 나머지 다섯과 학습(③ ⑨ ⑩ ⑦ ⑯)

### Task 23: ③ 주공정 — `critical_path` `[sonnet]`

**Interfaces:** Consumes `ctx.view()` 의 `activities[]`(`kind` · `name` · `critical` · `es` · `ef` · `od` · `tf` · `actual_finish`) · `summary.negative_float_count`. `calc.cpm` 도구를 거치지 않는다(간트 · 공정률 창과 같은 view).

| 칸 | 값 |
|---|---|
| 이름표 | 「주공정(크리티컬 패스)」 · 위험·조건 · `table` · `half=False` · `words=("주공정", "크리티컬", "criticalpath", "임계경로")` · `window="gantt"` · `hint="남은 주공정 작업(시작 순)"` |
| 줄 | `kind == "task"` 이고 `critical` 이고 끝나지 않은(`actual_finish` 없음) 작업, 시작 순 — `[name, day(es), day(ef), od, tf]`. 열 「작업 · 시작 · 종료 · 기간(일) · 여유(일)」 |
| `lead` | `f"남은 주공정 작업 {표의 줄 수 + more}개 · 여유가 음수인 작업 {negative_float_count}개"` |
| 상한 · 없을 때 | 20 · `text="남은 주공정 작업이 없습니다"` |

- [ ] **Step 1: 실패하는 시험**

```python
async def test_rows_are_the_view_critical_tasks(session):
    assert learn_outline.infer_binding("5. 주공정 현황") == ("table", "critical_path")
    sid = milestone_kit.late(session)
    view = progress_service.read_schedule(session, sid)[0]
    blk = await report_kit.one(session, sid, "critical_path")
    by = {a["name"]: a for a in view["activities"]}
    rows = blk.tables[0].rows
    assert [r[0] for r in rows] == ["기초 공사", "골조 공사", "마감 공사"]                     # 마일스톤은 싣지 않는다
    assert all((r[3], r[4]) == (by[r[0]]["od"], by[r[0]]["tf"]) for r in rows) and rows[0][1:3] == ["2027.03.01", "2027.03.10"]
    assert blk.lead == f"남은 주공정 작업 3개 · 여유가 음수인 작업 {view['summary']['negative_float_count']}개"
    report_kit.golden("critical_path", blk)

def test_finished_tasks_are_left_out(session, monkeypatch):      # view 의 A 에 actual_finish 를 넣은 사본 → 줄 2 · lead 「남은 주공정 작업 2개」
    assert [r[0] for r in blk.tables[0].rows] == ["골조 공사", "마감 공사"] and blk.lead.startswith("남은 주공정 작업 2개")
```

- [ ] **Step 2~5:** 공통 꼴대로.

### Task 24: ⑨ 자원 부하 — `resource_load` `[sonnet]`

**Interfaces:** Consumes `store.visuals.build(session, "resource_load", schedule_id, today=agent.context.today())` → `VisualTable.columns`(「자원 · 한도 · 최고 사용 · 최고 사용일 · 한도 넘은 날(일)」) · `rows`.

| 칸 | 값 |
|---|---|
| 이름표 | 「자원 부하」 · 그 밖 · `table` · `half=False` · `words=("자원", "인력", "장비", "투입현황", "동원현황")` · `hint="자원마다 한도·최고 사용·한도 넘은 날"` |
| 표 | 열 = 받은 `columns` 그대로. 줄 = 받은 줄을 「한도 넘은 날」 많은 순으로(같으면 받은 차례), 「최고 사용일」만 `day()` 로 |
| `lead` | 한도 넘은 날이 0 보다 큰 자원이 k개면 `f"한도를 넘는 자원 {k}개"`, 0 이면 `"한도를 넘는 자원이 없습니다"` |
| 상한 · 없을 때 | 15 · `TableError` 면 `text = e.message`(「쓰는 자원이 없습니다」 — 「자료를 읽지 못했습니다」가 아니다) |

- [ ] **Step 1: 실패하는 시험**

```python
async def test_rows_are_the_resource_table(session):
    assert learn_outline.infer_binding("8. 자원 투입 현황") == ("table", "resource_load")
    sch = schedules.make([schedules.task("A", 3, resources=("crane",)), schedules.task("B", 2, resources=("crane",))], [],
                         [Resource("crane", "타워크레인", "대", 1)])
    sid = schedules.store(session, sch)
    vt = visuals_store.build(session, "resource_load", sid, today=date(2027, 3, 1))
    blk = await report_kit.one(session, sid, "resource_load")
    t = blk.tables[0]
    assert t.columns == vt.columns and [[r[0], r[1], r[2], r[4]] for r in t.rows] == [[r[0], r[1], r[2], r[4]] for r in vt.rows]
    assert t.rows[0][3] == generator.format_date(vt.rows[0][3], "YYYY.MM.DD")
    assert blk.lead == (f"한도를 넘는 자원 1개" if vt.rows[0][4] > 0 else "한도를 넘는 자원이 없습니다")
    report_kit.golden("resource_load", blk)

async def test_no_used_resource_is_the_table_message(session):
    blk = await report_kit.one(session, schedules.store(session, schedules.sample()), "resource_load")
    assert (blk.text, blk.tables) == ("쓰는 자원이 없습니다.", [])
```

- [ ] **Step 2~5:** 공통 꼴대로.

### Task 25: ⑩ 요약 표 — `visual_tables` `[sonnet]`

**Interfaces:** Consumes `store.visuals.build(session, "delay_impact" | "scenario_compare", schedule_id, today=…)` → `title` · `columns` · `rows`. 표마다 따로 잡는다.

| 칸 | 값 |
|---|---|
| 이름표 | 「요약 표(지연 영향 · 안 비교)」 · 지연·만회 · `table` · `half=False` · `words=("총괄표", "요약표", "종합표")` · `hint="그림 창의 검증된 표 둘(지연 영향·안 비교)을 그림 없이"` |
| 표 둘 | `caption = VisualTable.title`, 열 · 줄은 받은 그대로(「안 비교」의 준공 칸만 `day()`). 상한: 지연 영향 12 · 안 비교 6 |
| 없을 때 | 그 표가 `TableError` 면 그 자리에 `ReportTable(caption=<그 표의 이름>, note=e.message)` — 「기록한 지연이 없습니다.」 · 「비교할 만약에 안이 없습니다.」. 블록의 `lead` · `text` 는 늘 `""` |

- [ ] **Step 1: 실패하는 시험**

```python
async def test_two_tables_each_caught_on_its_own(session):
    assert learn_outline.infer_binding("부록. 공정 총괄표") == ("table", "visual_tables")
    sid = milestone_kit.late(session)
    milestone_kit.delay(session, sid, "B", 2, "자재 반입 지연", date(2027, 3, 11), status="open")
    vt = visuals_store.build(session, "delay_impact", sid, today=date(2027, 3, 3)); session.commit()
    blk = await report_kit.one(session, sid, "visual_tables")
    assert (blk.tables[0].caption, blk.tables[0].columns, blk.tables[0].rows) == (vt.title, vt.columns, vt.rows)
    assert (blk.tables[1].rows, blk.tables[1].note) == ([], "비교할 만약에 안이 없습니다.")
    report_kit.golden("visual_tables", blk)

async def test_both_empty_still_draws_two_notes(session):
    blk = await report_kit.one(session, milestone_kit.late(session), "visual_tables")
    assert [t.note for t in blk.tables] == ["기록한 지연이 없습니다.", "비교할 만약에 안이 없습니다."]
```

- [ ] **Step 2~5:** 공통 꼴대로.

### Task 26: ⑦ 근거 자료 — `evidence_list` `[sonnet]`

**Interfaces:** Consumes `programs.evidence.service.list_evidence(session, ctx.user, schedule_id, None)` → `EvidenceOut`(`title` · `url` · `hostname` · `date` · `mode` · `links[]` — `condition_id` · `assumption_label`) · `store.evidence.WEATHER_MODE` · `ctx.conditions()`(Task 10 — 조건 id → `text`).

| 칸 | 값 |
|---|---|
| 이름표 | 「근거 자료」 · 그 밖 · `table` · `half=False` · `words=("근거", "참고자료", "출처", "참고문헌")` · `hint="이 일정의 조건·가정에 붙은 근거(제목·출처·날짜·쓰인 곳)"` |
| 줄 | `mode != WEATHER_MODE` 인 근거, 받은 차례(근거 id 순) — `[title, hostname, date or "—", 쓰인 곳]`. 쓰인 곳 = 링크마다 `assumption_label` 또는 그 조건의 글(못 찾으면 조건 id)을 「 · 」로 이음. `row_links` = 줄마다 `url` |
| `lead` · 상한 · 없을 때 | `f"이 일정의 조건·가정을 받친 근거 {n}건"` · 15 · `text="이 일정에 붙은 근거가 없습니다"` |

- [ ] **Step 1: 실패하는 시험** — 근거 줄은 `tests/programs/test_evidence_api.py` 가 만드는 방식(`store.evidence.record_search` → `store.evidence.link(schedule_id=…, assumption_label=…)`)으로 셋: 웹 둘(`https://example.com/a` · `https://example.com/b`, 가정 「골조 1개 층 10일」)과 날씨 하나(`mode=WEATHER_MODE`).

```python
async def test_rows_are_the_linked_evidence_without_weather(session):
    assert learn_outline.infer_binding("붙임. 참고 자료 및 출처") == ("table", "evidence_list")
    out = [e for e in evidence_service.list_evidence(session, user, sid, None) if e.mode != WEATHER_MODE]
    blk = await report_kit.one(session, sid, "evidence_list", user=user)
    t = blk.tables[0]
    assert blk.lead == "이 일정의 조건·가정을 받친 근거 2건"
    assert [(r[0], r[1], r[3]) for r in t.rows] == [(e.title, e.hostname, "골조 1개 층 10일") for e in out] and t.row_links == [e.url for e in out]
    assert "기후" not in " ".join(r[0] for r in t.rows)                    # 날씨 근거는 ⑯ 에만(양식에 ⑯ 이 없어도 뺀다)
    report_kit.golden("evidence_list", blk)

async def test_no_linked_evidence_is_one_line(session):
    assert blk.text == "이 일정에 붙은 근거가 없습니다" and blk.tables == []
```

- [ ] **Step 2~5:** 공통 꼴대로(세 출력 시험이 주소를 본다: HTML · 화면은 제목의 링크, Word 는 제목 뒤 괄호 글).

### Task 27: ⑯ 날씨 — `weather_notes` `[sonnet]`

**Interfaces:** Consumes `store.evidence.for_schedule(session, schedule_id)` → `Found`(`item.id` · `item.title` · `item.description` / `search.mode` · `search.query`) · `store.evidence.WEATHER_MODE`. 기상청을 **부르지 않는다**.

| 칸 | 값 |
|---|---|
| 이름표 | 「날씨」 · 그 밖 · `table` · `half=True` · `words=("날씨", "기상", "강우", "우천", "작업불능일")` · `hint="이 일정에 붙은 날씨(평년 통계) 근거의 글"` |
| 줄 | `search.mode == WEATHER_MODE` 이고 검색 글이 `"3일 예보"` 로 끝나지 않는 것(예보는 금방 낡는다 — `tools/data/weather.py:270-271` 이 만드는 글), 새것부터(근거 id 큰 순) — `[item.title, item.description]`. 열 「자료 · 내용」 |
| `lead` · 상한 · 없을 때 | `f"이 일정의 가정에 쓰인 날씨 근거 {n}건 — 평년 통계이며 이번 기간의 관측값이 아닙니다"` · 5 · `text="이 일정에 붙은 날씨 근거가 없습니다 — 대화에서 날씨를 조회해 가정의 근거로 붙이면 실립니다"` |

- [ ] **Step 1: 실패하는 시험** — Task 26 의 자료에 날씨 둘(검색 글 「가상시 3월 날씨(지난 10년)」 · 「가상시 3일 예보」).

```python
async def test_rows_are_weather_history_evidence_as_written(session):
    assert learn_outline.infer_binding("10. 기상 현황") == ("table", "weather_notes")
    blk = await report_kit.one(session, sid, "weather_notes")
    assert blk.lead == "이 일정의 가정에 쓰인 날씨 근거 1건 — 평년 통계이며 이번 기간의 관측값이 아닙니다"
    assert blk.tables[0].rows == [[history.item.title, history.item.description]]      # 글 그대로 — 예보 줄은 없다
    report_kit.golden("weather_notes", blk)

def test_forecast_mark_matches_the_weather_tool():
    assert weather_notes.FORECAST_END in inspect.getsource(weather)                     # 도구가 글을 바꾸면 이 시험이 알린다

async def test_no_weather_evidence_is_one_line(session):
    assert blk.text.startswith("이 일정에 붙은 날씨 근거가 없습니다 — ") and blk.tables == []
```

- [ ] **Step 2~5:** 공통 꼴대로.

### Task 28: 학습한 양식이 13가지 모두에 이어진다 + 기본 분기 양식(묶음 C) `[opus]`

**Files:**
- Create: `backend/app/programs/reports/columns.py`
- Modify: `backend/app/programs/reports/generator.py:66-114`(옮기고 import), `bindings/delay_analysis.py`, `bindings/period_actuals.py`, `templates_builtin.py`, `backend/tests/fixtures/reports/make_samples.py`(+ 다시 만든 `*.expected.json`), `backend/app/programs/devconsole/harness_reports.py:22-33`(H-RPT-01 설명의 수)
- Test: `backend/tests/programs/test_report_learn_bindings.py`(새), `backend/tests/programs/test_report_learning_flow.py`, `frontend/src/programs/reports/LearnReport.test.tsx`

**Interfaces:**
- Produces: `columns.py` — `COL_WORDS` · `fit_columns(binding, custom, std) -> tuple[list[str], list[int | None]]` · `pick(row, picks) -> list`(생성기의 `_COL_WORDS` · `_fit_columns` · `_pick` 을 **글자 그대로 옮기고** 생성기는 옛 이름으로 import 한다 — 만들개가 생성기를 import 하지 않게). `COL_WORDS` 에 두 줄을 더한다(설계 4.2 — 새 것 가운데 이 둘만 열 이름을 따라 한다. ① 은 마일스톤 화면의 글을 그대로 써야 하므로 바꾸지 않는다):
  - `"delay_analysis"`(표 1): `[("작업", "공종", "사건", "항목"), ("까닭", "원인", "사유"), ("지연일", "지연기간"), ("흡수",), ("영향", "준공"), ("책임", "귀책"), ("상태", "조치", "결과")]`
  - `"period_actuals"`: `[("구분", "유형"), ("작업", "공종", "항목"), ("실제", "실적일", "수행일"), ("계획", "plan"), ("차이", "편차"), ("진도", "공정률", "진척")]`
- 기본 양식 — **분기**(끝): `summary_prose` · `kpi_summary` · `plan_variance` · `risk_level` · `spi_trend` · `promise_table` · `wbs_table` · `changes_since` · `delay_analysis` · `scenario_compare` · `condition_check` · `resource_load` · `evidence_list`(13). 월간은 Task 21 그대로.

- [ ] **Step 1: 실패하는 시험**

```python
NEW = ("promise_table", "plan_variance", "critical_path", "points_table", "condition_check", "delay_analysis", "evidence_list",
       "risk_level", "resource_load", "visual_tables", "changes_since", "period_actuals", "weather_notes")

def test_all_thirteen_are_registered_with_a_builder_a_rule_and_a_prompt_line():
    assert set(NEW) <= registry.ids() and set(NEW) == set(bindings.BUILDERS) == set(registry.LEARN_ORDER)
    assert len(registry.ids()) == 23 and [r[2] for r in registry.learn_rules()] == list(registry.LEARN_ORDER)
    assert all(f"- {b} (block_kind=" in learner.SYSTEM_PROMPT for b in NEW)

@pytest.mark.parametrize("heading, binding", [          # 설계 4.2 표의 낱말 하나씩 + 옛 규칙으로 남아야 하는 것
    ("전회 대비 변동 사항", "changes_since"), ("금월 주요 실적", "period_actuals"), ("공정 준수율", "plan_variance"),
    ("Critical Path 현황", "critical_path"), ("집중 관리 공정", "points_table"), ("제약 조건 검토", "condition_check"),
    ("귀책 및 영향 분석", "delay_analysis"), ("공사 신호등", "risk_level"), ("장비 동원 현황", "resource_load"),
    ("공정 요약표", "visual_tables"), ("우천 및 작업 불능일", "weather_notes"), ("참고 문헌", "evidence_list"), ("계약 마일스톤", "promise_table"),
    ("주요 마일스톤", "milestone_table"), ("준공 전망", "milestone_table"), ("만회 시나리오 비교", "scenario_compare"),
    ("WBS 공종별 진도", "wbs_table"), ("안전·품질 특기사항", "manual_input"),
])
def test_heading_rules(heading, binding):
    assert learn_outline.infer_binding(heading)[1] == binding

def test_agent_may_pick_any_new_binding_and_code_accepts_it():
    # harness_reports 의 작은 Word(후보 c1~c6)와 같은 방식: 대본 답이 c1…에 NEW 의 id 를 차례로 준다 → learner._merge_llm
    assert got.bad_bindings == [] and {s.data_binding for s in merged_sections} <= set(NEW)

def test_sample_binds_its_new_sections(session):          # 견본 monthly_sample.docx (가짜 LLM — 규칙 길)
    learned = {s.heading_bare: s.data_binding for s in sections}        # 번호를 뗀 제목
    assert {k: learned[k] for k in ("금월 추진 실적", "전월 대비 변경 사항", "주공정 현황", "계약 조건 준수", "지연 분석 및 만회 대책",
                                    "자원 투입 현황", "기상 현황")} == {
        "금월 추진 실적": "period_actuals", "전월 대비 변경 사항": "changes_since", "주공정 현황": "critical_path",
        "계약 조건 준수": "condition_check", "지연 분석 및 만회 대책": "delay_analysis", "자원 투입 현황": "resource_load", "기상 현황": "weather_notes"}
    assert learned["안전·품질 특기사항"] == learned["발주처 요청사항"] == "manual_input"
    assert all(s.width == "full" for s in sections)                     # 학습한 양식은 모두 전체(설계 5.7)

async def test_learned_columns_are_followed_only_where_allowed(session):
    # 양식 열 ["공종", "원인", "귀책", "준공 영향"] 의 delay_analysis → 표 1 의 열이 그 넷이고 값이 뜻대로 든다
    # 양식 열을 준 promise_table → 열은 MILESTONE_HEAD 에서 고른 여덟 그대로
    assert delay_blk.tables[0].columns == ["공종", "원인", "귀책", "준공 영향"] and delay_blk.tables[0].rows[0][:2] == ["골조 공사", "자재 반입 지연"]
    assert promise_blk.tables[0].columns == [H[i] for i in (0, 1, 3, 4, 5, 7, 8, 10)]
```
`test_report_learning_flow.py`: 견본으로 학습 → 저장 → 생성 → HTML · Word 에 위 일곱 절의 `lead` 또는 빈 글이 있고 「자료를 읽지 못했습니다」가 없다. `LearnReport.test.tsx`: 원본 읽기 결과의 「자료와 이음」 줄이 `changes_since` 면 서버 등록부의 이름 「지난 보고 이후 달라진 것」을 보인다(등록부 응답을 흉내 낸다).

- [ ] **Step 2: Run** `PT tests/programs/test_report_learn_bindings.py tests/programs/test_report_learning_flow.py` · `VT src/programs/reports/LearnReport.test.tsx` → FAIL
- [ ] **Step 3: 구현** — 위대로. `make_samples.py` 의 명세에서 일곱 절의 정답 연결 자료를 바꾸고 `*.expected.json` 을 다시 만든다(docx 는 바뀌지 않는다 — 바이트가 같은지 `git status` 로 본다).
- [ ] **Step 4: Run** `PT tests/programs tests/test_reports.py` · `VT src/programs/reports` → PASS
- [ ] **Step 5: Commit** `feat(reports): 학습한 양식이 새 연결 자료 13가지에 이어짐 — 견본 정답·열 이름 낱말표·기본 분기 양식`

### Task 29: 묶음 C 확인 `[opus]`

- [ ] **Step 1: 시험 전부** — Task 13 Step 1 과 같다.
- [ ] **Step 2: 학습 → 보고서** — 격리 사본에서 견본 Word(`backend/tests/fixtures/reports/monthly_sample.docx`)를 올려 학습 → 「원본 읽기 결과」에서 일곱 절이 「● 자료와 이음」 + 새 이름표로 보이는지, 저장 → 그 양식으로 생성 → 절마다 표나 빈 글이 있는지를 spec(`enhanceC.spec.ts`, 저장소 밖)이 본다.
- [ ] **Step 3: 같은 수인가** — ③ 의 줄 수 = 간트에서 크리티컬이고 끝나지 않은 작업 수 / ⑨ 의 줄 = 그림 창 「자원 부하」 표의 줄.
- [ ] **Step 4: FHD 스크린샷**(고르개 23가지가 묶음 여섯으로 · 학습 결과 패널 · 근거 표의 링크) · **Word**(`soffice` 변환) · **보고**.

---

# 묶음 D — 블록 배치(전체/절반 · 끌어 옮기기)

### Task 30: 짝 규칙과 공용 벡터 `[sonnet]`

**Files:**
- Create: `backend/app/programs/reports/layout.py`, `backend/tests/programs/test_report_layout.py`, `frontend/src/shared/reports/pairing.ts`, `frontend/src/shared/reports/pairing.test.ts`, `frontend/src/shared/reports/__fixtures__/pairing.json`
- Modify: `backend/app/programs/reports/generator.py`(끝에서 `width` 를 옮겨 적는다)

**Interfaces:**
- Produces:

```python
# layout.py
def effective_width(width: str | None, binding: str) -> str            # "half" 이고 registry.allows_half(binding) 일 때만 "half"
def rows_of(blocks: list[dict]) -> list[list[dict]]                      # 줄마다 블록 하나 또는 (실제 너비가 절반인) 둘
```
```ts
// pairing.ts
export function effectiveWidth(width: string | undefined, binding: string, allowsHalf: (b: string) => boolean): 'full' | 'half'
export function rowsOf<T extends { width?: string; data_binding: string }>(blocks: T[], allowsHalf: (b: string) => boolean): T[][]
export function isLoneHalf<T …>(rows: T[][], blk: T, allowsHalf): boolean     // 절반인데 혼자인 줄 → 「절반 · 짝 없음(전체로 보임)」
```
- `pairing.json` = `[{"name", "blocks": [[너비, 연결 자료], …], "rows": [[번호…], …]}]` — 서버와 화면이 같은 파일을 읽는다. 경우: 모두 전체 → 하나씩 / 절반 둘 → `[[0, 1]]` / 절반 셋 → `[[0, 1], [2]]` / 절반 넷 → `[[0, 1], [2, 3]]` / 절반 · 전체 · 절반 → `[[0], [1], [2]]` / 끝의 절반 하나 → 혼자 / 절반을 허락하지 않는 `wbs_table` 에 `half` + `kpi_summary` 절반 → `[[0], [1]]` / 모르는 연결 자료의 `half` → 혼자 / 빈 목록 → `[]`.
- 생성기: 블록을 다 만든 뒤 `blk.width = effective_width(sec.width, blk.data_binding)`(절 차례와 블록 차례는 같다).

- [ ] **Step 1: 실패하는 시험**

```python
@pytest.mark.parametrize("case", VECTOR, ids=lambda c: c["name"])
def test_rows_follow_the_shared_vector(case):
    blocks = [{"id": str(i), "width": w, "data_binding": b} for i, (w, b) in enumerate(case["blocks"])]
    assert [[int(b["id"]) for b in row] for row in layout.rows_of(blocks)] == case["rows"]

async def test_generated_block_takes_the_section_width_only_where_allowed(session):
    assert (await report_kit.one(session, sid, "kpi_summary", "kpi", width="half")).width == "half"
    assert (await report_kit.one(session, sid, "wbs_table", width="half")).width == "full"
```
`pairing.test.ts`: 같은 `pairing.json` 을 `describe.each` 로 돌려 `rowsOf` 의 번호 줄이 `rows` 와 같다.

- [ ] **Step 2: Run** `PT tests/programs/test_report_layout.py` · `VT src/shared/reports/pairing.test.ts` → FAIL
- [ ] **Step 3: 구현** · **Step 4: Run** 같은 둘 + `PT tests/programs/test_report_old_data.py` → PASS
- [ ] **Step 5: Commit** `feat(reports): 짝 규칙 — 절반 다음이 절반이면 한 줄, 서버와 화면이 같은 벡터로`

### Task 31: PDF(HTML) — 나란한 줄 · 쪽 나눔 · 절반 차트 `[opus]`

**Files:** Modify `backend/app/programs/reports/export.py:18-85,88-150`, `export_blocks.py` / Test `backend/tests/programs/test_report_layout.py`

**Interfaces:**
- Consumes: `layout.rows_of`
- Produces: `export._render_svg_chart(chart: dict, width: int = 640) -> str`(절반일 때 `width=320` 으로 **다시 그린다** — 글자 크기 11 유지, S-커브 눈금은 0 · 50 · 100 셋, 범례 글은 「계획 · 실적 · 예측」) · `export_blocks.html_row(left: str, right: str) -> str` = `<div class="row2"><div class="col">…</div><div class="col">…</div></div>`.
- CSS: `.row2 { display: grid; grid-template-columns: 1fr 1fr; gap: 16px; align-items: start; break-inside: avoid; page-break-inside: avoid; }` · `.row2 .kpi-grid { grid-template-columns: repeat(2, minmax(0, 1fr)); }` · `.keep { break-inside: avoid; }`. 줄 안의 두 제목에도 `h2 { page-break-after: avoid }` 가 그대로 듣는다. 혼자인 블록(전체 · 짝 없는 절반)은 줄 상자 없이 지금 그대로.

- [ ] **Step 1: 실패하는 시험**

```python
def test_two_halves_share_one_row_and_a_lone_half_is_full():
    page = report_kit.html([kpi("a", "half"), kpi("b", "half"), kpi("c", "half")])
    assert page.count('class="row2"') == 1 and page.index("<h2>a</h2>") < page.index("<h2>b</h2>") < page.index("<h2>c</h2>")
    assert 'class="row2"' not in report_kit.html([kpi("a", "half"), wbs("b"), kpi("c", "half")])

def test_half_on_a_wide_table_is_drawn_full():
    assert 'class="row2"' not in report_kit.html([wbs("a", width="half"), wbs("b", width="half")])

def test_chart_is_redrawn_for_half_width():
    pair = report_kit.html([curve("a", "half"), spi("b", "half")])
    assert pair.count('viewBox="0 0 320 ') == 2 and 'viewBox="0 0 640 ' not in pair and 'font-size="11"' in pair
    assert 'viewBox="0 0 640 ' in report_kit.html([curve("a", "half")])           # 짝 없는 절반은 전체 그림

def test_row_and_new_tables_do_not_split_across_pages():
    css = report_kit.html([]).split("<style>")[1]
    assert re.search(r"\.row2\s*\{[^}]*break-inside:\s*avoid", css) and re.search(r"\.keep\s*\{[^}]*break-inside:\s*avoid", css)
```
(+ Task 1 의 고정 시험이 그대로 통과 — 옛 보고서에는 줄 상자가 하나도 없다.)

- [ ] **Step 2~4:** `PT tests/programs/test_report_layout.py tests/programs/test_report_outputs.py tests/programs/test_report_old_data.py` FAIL → 구현 → PASS
- [ ] **Step 5: Commit** `feat(reports): PDF — 절반 둘은 한 줄(쪽에서 갈라지지 않음), 절반 차트는 폭 320 으로 다시 그림`

### Task 32: Word — 나란한 둘은 테두리 없는 두 칸 표 `[opus]`

**Files:** Modify `backend/app/programs/reports/export.py:177-253`, `export_blocks.py` / Test `backend/tests/programs/test_report_layout.py`

**Interfaces:**
- Produces: `export_blocks.docx_row(left: list[str], right: list[str]) -> str` — 테두리 없는 두 칸 표 한 줄(칸 폭 4800 씩, `w:tblBorders` 의 여섯 선이 모두 `w:val="nil"`). 칸마다 그 블록의 제목 문단 + 본문. 칸 안의 본문: 글은 문단 그대로 / KPI · 카드는 표가 아니라 `f"{label}: {value} ({sub})"` 줄들(`sub` 가 없으면 괄호 없이) / 조건 점검 · 날씨 · 차트의 수치 표는 칸 안의 표 + **표 뒤 빈 문단**(Word 는 칸이 표로 끝나면 열지 못한다). 혼자 남은 절반은 표 없이 전체 너비.

- [ ] **Step 1: 실패하는 시험**

```python
W = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"

def test_pair_is_one_borderless_two_cell_table_and_every_cell_ends_with_a_paragraph():
    body = ET.fromstring(report_kit.document_xml([kpi("a", "half"), cond("b", "half")])).find(f"{W}body")
    outer = [el for el in body if el.tag == f"{W}tbl"]
    assert len(outer) == 1 and len(outer[0].findall(f"{W}tr")) == 1 and len(outer[0].findall(f"{W}tr/{W}tc")) == 2
    assert all(tc[-1].tag == f"{W}p" for tc in body.iter(f"{W}tc"))               # 안쪽 표의 칸까지 모두
    left, right = outer[0].findall(f"{W}tr/{W}tc")
    assert left.find(f".//{W}tbl") is None and "계획 공정률: 45.0%" in "".join(left.itertext())     # 카드는 줄글
    assert right.find(f".//{W}tbl") is not None                                                    # 조건 표는 칸 안의 표
    assert {b.get(f"{W}val") for b in outer[0].find(f"{W}tblPr/{W}tblBorders")} == {"nil"}              # 여섯 선 모두 없음

def test_lone_half_and_full_blocks_have_no_wrapper_table():
    assert outer_tables(report_kit.document_xml([kpi("a", "half"), wbs("b")])) == 2     # KPI 표 · WBS 표 — 지금과 같다
```

- [ ] **Step 2~4:** `PT tests/programs/test_report_layout.py tests/programs/test_report_outputs.py tests/programs/test_report_old_data.py` FAIL → 구현 → PASS
- [ ] **Step 5: Commit** `feat(reports): Word — 나란한 둘은 테두리 없는 두 칸 표, 칸은 늘 문단으로 끝남`

### Task 33: 화면 — 나란히 그리기와 너비 고르개(보고서 · 양식 패널) `[opus]`

**Files:**
- Create: `frontend/src/programs/reports/WidthSeg.tsx`, `frontend/src/programs/reports/ReportLayout.test.tsx`
- Modify: `ReportsMain.tsx:157-181`, `ReportInspector.tsx:78-116`, `ReportCharts.tsx`, `reports.css`

**Interfaces:**
- Consumes: `rowsOf` · `isLoneHalf` · `allowsHalf`
- Produces: `WidthSeg({ value, allowed, label, onChange }: { value: 'full' | 'half'; allowed: boolean; label: string; onChange: (w: 'full' | 'half') => void })` — `.rp-seg` 단추 둘 「전체 | 절반」(눌린 것은 `aria-pressed`, `aria-label="{제목} 너비"`). `allowed` 가 거짓이면 「절반」이 꺼지고 `title` 과 작은 글 「표가 넓어 절반으로 줄일 수 없습니다」. / `ReportChart({ chart, half }: { …; half?: boolean })` — 절반이면 폭 320 기준으로 다시 그린다(서버와 같은 규칙).
- 종이: 줄마다 `.rp-row`(둘이면 `.rp-row.is-pair` — 같은 폭 두 칸 · 사이 16px · 위 맞춤, 높이가 달라도 늘이지 않는다). 종이 폭이 560px 보다 좁으면 한 칸으로 쌓는다(`.rp-sheet` 에 `container-type: inline-size`, `@container (max-width: 559px)`). 혼자 남은 절반의 머리에 「절반 · 짝 없음(전체로 보임)」. 절반 칸 안의 카드는 2열.
- 두 곳: ⓐ 양식 패널의 항목 카드(다음 보고서부터 · [양식 저장]으로 남는다 · 읽기 전용 양식에는 없다) ⓑ 종이의 블록 머리(이 보고서만 · [내용 저장]으로 남는다). 고르개를 누르는 것만으로 서버에 쓰지 않는다.

- [ ] **Step 1: 실패하는 시험**

```tsx
it('절반 둘은 한 줄, 셋째는 혼자', () => { /* 블록 셋(kpi 절반 ×3) → .rp-row.is-pair 하나 안에 section 둘, 셋째 머리에 「절반 · 짝 없음(전체로 보임)」 */ });
it('절반을 허락하지 않는 블록의 「절반」은 꺼져 있고 까닭이 보인다', () => { /* wbs_table → button[name 절반] disabled · title 과 글 */ });
it('test_width_change_is_local_until_saved', async () => { /* 「절반」 누름 → PATCH 0번 · 화면은 바뀜 → [내용 저장] → PATCH 본문 blocks[i].width === 'half' */ });
it('양식 패널에서 바꾼 너비는 [양식 저장] 본문의 sections[i].width 로 간다', async () => { … });
it('읽기 전용 양식에는 너비 고르개가 없다', () => { … });
it('절반 차트는 폭 320 그림', () => { /* svg viewBox 가 '0 0 320 ' 로 시작 */ });
```

- [ ] **Step 2~4:** `VT src/programs/reports` FAIL → 구현 → PASS(+ `npm run typecheck` · `npx eslint src` · `python scripts/check_lines.py .`)
- [ ] **Step 5: Commit** `feat(reports): 화면 — 블록 너비 전체/절반, 절반 둘은 나란히(보고서·양식 패널)`

### Task 34: 끌어 옮기기 — 손잡이 · 끼움 자리 · 키보드 · 메뉴 `[opus]`

**Files:**
- Create: `frontend/src/shared/reports/reorder.ts`, `frontend/src/shared/reports/reorder.test.ts`, `frontend/src/programs/reports/DragHandle.tsx`, `frontend/src/programs/reports/useReorder.ts`, `frontend/src/programs/reports/Reorder.test.tsx`
- Modify: `ReportsMain.tsx`(블록 머리), `ReportInspector.tsx:104-115`([↑][↓] 를 손잡이로, [삭제]는 남긴다), `reportsController.ts:450-459`(`moveSection(idx, delta)` → `moveSectionTo(from, to)`), `reports.css`

**Interfaces:**
- Produces:

```ts
// shared/reports/reorder.ts — 셈만(DOM 없음)
export function moveTo<T>(list: T[], from: number, to: number): T[]            // to 는 옮긴 뒤의 번호. 범위 밖은 끝으로 묶는다
export interface Slot { index: number; line: 'h' | 'v'; x: number; y: number; length: number }   // index = 끼울 자리(0…n)
export function slotsOf(rows: { index: number; rect: DOMRect }[][]): Slot[]    // 전체 줄의 위·아래는 가로 선, 나란한 두 블록의 왼쪽·사이·오른쪽은 세로 선
export function nearestSlot(slots: Slot[], x: number, y: number): Slot | null
export const MENU = ['위로', '아래로', '맨 위로', '맨 아래로'] as const
export function menuTarget(item: (typeof MENU)[number], from: number, n: number): number
// programs/reports/useReorder.ts
export function useReorder(n: number, onMove: (from: number, to: number) => void, titleOf: (i: number) => string):
  { lifted: number | null; slot: Slot | null; live: string; handleProps(i: number): HandleProps; containerRef: RefObject<HTMLElement> }
// programs/reports/DragHandle.tsx
export default function DragHandle(props: HandleProps & { title: string }): JSX.Element   // ⠿ · 28px · aria-label="{제목} 옮기기"
```
- 동작(설계 5.3): ⓐ **잡는 것은 손잡이뿐** — 본문(글 칸 · 표)은 잡히지 않는다 ⓑ 포인터를 누른 채 4px 넘게 움직이면 끌기(`setPointerCapture`), 가장 가까운 끼움 자리에 선, 놓으면 `onMove` — 차례만 바뀌고 짝은 다시 정해진다(끄는 동안 미리 보인다). 종이 위 · 아래 끝 40px 안에서는 굴러간다 ⓒ 끌지 않고 **누르면** 메뉴 「위로 · 아래로 · 맨 위로 · 맨 아래로」(못 가는 쪽은 꺼짐) ⓓ 키보드: 손잡이에 초점 → `Space` 로 집고 `↑` · `↓` 로 한 자리씩 → `Space` / `Enter` 로 놓고 `Esc` 로 되돌린다 ⓔ 옮길 때마다 `aria-live="polite"` 로 「{제목} — {n}번째로 옮김」 ⓕ 읽기 전용 양식에는 손잡이가 없다. 새 라이브러리를 넣지 않는다(본보기: `programs/export/pdf/BreakView.tsx` 의 포인터 + 키).

- [ ] **Step 1: 실패하는 시험**

```ts
// reorder.test.ts
expect(moveTo(['a', 'b', 'c', 'd'], 0, 2)).toEqual(['b', 'c', 'a', 'd']); expect(moveTo(['a', 'b', 'c'], 2, 0)).toEqual(['c', 'a', 'b']);
expect(moveTo(['a', 'b'], 0, 9)).toEqual(['b', 'a']); expect(moveTo(['a', 'b'], 1, 1)).toEqual(['a', 'b']);
expect(menuTarget('맨 아래로', 1, 4)).toBe(3); expect(menuTarget('위로', 0, 4)).toBe(0);
// 줄 둘: [전체 0] · [절반 1 | 절반 2] (rect 를 손으로) → 가로 선 0·1·3 자리, 세로 선 1·2·3 자리
expect(slotsOf(rows).filter((s) => s.line === 'v').map((s) => s.index)).toEqual([1, 2, 3]);
expect(nearestSlot(slotsOf(rows), 360, 330)?.index).toBe(2);        // 두 절반 사이의 세로 선
```
```tsx
// Reorder.test.tsx (보고서 종이 · 블록 셋)
it('메뉴 「아래로」가 차례를 바꾸고 알린다', async () => { /* 첫 블록 손잡이 클릭 → menuitem 넷(「위로」·「맨 위로」 꺼짐) → 「아래로」 → 제목 차례 b,a,c · status 「a — 2번째로 옮김」 */ });
it('키보드: Space 로 집고 ↓ 두 번, Enter 로 놓는다', async () => { /* 차례 b,c,a · 마지막 알림 「a — 3번째로 옮김」 */ });
it('Esc 는 집기 전 차례로 되돌린다', async () => { … });
it('본문을 눌러 끌어도 옮겨지지 않는다', async () => { /* textarea 에서 pointerdown·move·up → 차례 그대로 */ });
it('차례를 바꾼 것은 [내용 저장] 전에는 서버에 가지 않는다', async () => { /* PATCH 0 → 저장 → blocks 의 id 차례 */ });
it('양식 패널: [↑][↓] 대신 손잡이, [삭제]는 남는다 · 읽기 전용 양식에는 손잡이가 없다', async () => { … });
```

- [ ] **Step 2~4:** `VT src/shared/reports/reorder.test.ts src/programs/reports` FAIL → 구현 → PASS(+ 꼴 확인 · 줄 수)
- [ ] **Step 5: Commit** `feat(reports): 블록·양식 항목을 손잡이로 옮김 — 끌기·메뉴·키보드, 옮길 때마다 읽어 줌`

### Task 35: 기본 양식의 절반 짝 · 학습과 복사의 너비 · 확인 글 `[sonnet]`

**Files:** Modify `backend/app/programs/reports/templates_builtin.py`, `frontend/src/programs/reports/RegenConfirm.tsx` / Test `backend/tests/programs/test_report_builtin.py`, `backend/tests/programs/test_report_layout.py`, `frontend/src/programs/reports/Reports.test.tsx`

- 기본 양식(월간 · 분기): `plan_variance` 와 `risk_level` 두 절만 `width="half"`(3 ↔ 4 가 나란히). 확인 글에 한 문장을 더한다: 「이 보고서에서 바꾼 차례·너비는 양식의 것으로 돌아갑니다.」

- [ ] **Step 1: 실패하는 시험**

```python
def test_builtin_pairs_variance_with_risk():
    for cadence in ("monthly", "quarterly"):
        secs = builtin_template(cadence).sections
        assert [s.data_binding for s in secs if s.width == "half"] == ["plan_variance", "risk_level"]
        assert [[b["data_binding"] for b in row] for row in layout.rows_of([s.model_dump() for s in secs]) if len(row) == 2] == [["plan_variance", "risk_level"]]

def test_adopted_template_keeps_widths(client, session, admin):      # 다른 프로젝트 양식(sections 한 줄이 half) → adopt
    assert [s["width"] for s in adopted["sections"]] == [s["width"] for s in source["sections"]]

def test_regenerate_returns_to_the_template_order_and_widths(client, session, admin):
    # 보고서의 blocks 를 뒤집고 첫 블록을 half 로 PATCH → regenerate → 차례와 너비가 양식의 것
    assert [b["id"] for b in again["blocks"]] == [s["id"] for s in template["sections"]] and again["blocks"][0]["width"] == template["sections"][0].get("width", "full")
```
```tsx
it('test_regenerate_confirm_mentions_layout', async () => { /* 확인 줄에 「이 보고서에서 바꾼 차례·너비는 양식의 것으로 돌아갑니다」 */ });
```

- [ ] **Step 2~4:** `PT tests/programs/test_report_builtin.py tests/programs/test_report_layout.py` · `VT src/programs/reports/Reports.test.tsx` FAIL → 구현 → PASS
- [ ] **Step 5: Commit** `feat(reports): 기본 양식에서 이행률과 편차 ↔ 위험 등급을 나란히 — 복사한 양식은 너비를 따라가고 다시 만들기는 양식의 배치로`

### Task 36: 묶음 D 확인 `[opus]`

**Files:** Create(저장소 밖) `~/reports/chronos_보고서_조사_20261201/scripts/enhanceD.spec.ts`, 사진 · PDF `…/shots/enhanceD_*`

- [ ] **Step 1: 시험 전부** — Task 13 Step 1 과 같다.
- [ ] **Step 2: 쪽 끝의 짝(설계 5.4 가 맡긴 확인)** — 격리 사본에서 절반 짝이 쪽 끝에 걸리게 만든 보고서(짝 앞에 긴 직접 입력 글을 넣어 높이를 맞춘다)의 HTML 을 Playwright `page.pdf({ format: 'A4' })` 로 뽑는다. spec 이 PDF 의 쪽마다 글을 뽑아 **짝의 두 제목이 같은 쪽에 있는지** 본다. 다른 쪽에 떨어지면 `.row2` 를 flex 로 바꾸고(표 12번) 다시 본다 — 바꿨으면 그 커밋은 `fix(reports): …` 로 `export.py` 만.
- [ ] **Step 3: 끌기** — spec 이 마우스로 ⓐ 전체 블록을 두 절반 사이로 끌어 놓고(짝이 깨지는 미리 보기 → 놓은 뒤 차례) ⓑ 절반 블록을 다른 절반 옆으로 끌어 나란히 만든다. 놓기 전 · 뒤 사진. 글 칸에서 끌어도 옮겨지지 않는다.
- [ ] **Step 4: FHD 스크린샷** — 종이(나란한 줄 · 짝 없는 절반 · 꺼진 「절반」) · 양식 패널(손잡이 · 너비 고르개 · 330px 을 넘지 않음) · 좁힌 창(560px 미만에서 한 칸) · 메뉴가 열린 것. 넘침 · 잘림 · 가로 스크롤 없음.
- [ ] **Step 5: Word** — 나란한 줄이 든 docx 를 `soffice --headless --convert-to pdf` → 오류 없음. 사람이 Word 에서 「복구」 창 없이 열리고 두 칸이 나란한지 본다. 결과를 보고에 적는다.

---

## 설계와 지금 코드가 어긋난 곳 — 이 계획이 푼 방식

| 설계가 적은 것 | 지금 코드 | 푼 방식 |
|---|---|---|
| 브랜치 `fix/flow-test-r1` | 체크아웃된 것은 `fix/upload-hardening` | 지금 브랜치에서 한다(Global Constraints) |
| 같은 목록이 다섯 군데(`schemas.py` · `learner.py` 두 곳 · 프롬프트 · `reportsApi.ts`) | 학습 구현 뒤 자리가 바뀌었다: `learn_outline.RULES` · `VALID_BINDINGS` · `_BINDING_KIND_MAP`, `learner.SYSTEM_PROMPT`, `schemas.DataBinding`, `reportsApi.BINDING_OPTIONS` | 여섯 곳 모두 등록부에서 낸다(Task 2 · 3 · 6) |
| ① 의 「계획 대비」는 공정률 값을 id 로 짝짓는다 · 표 머리는 `MILESTONE_HEAD` | 위젯 계획 뒤 `RowOut.plan_delta_text` 가 생기고 `MILESTONE_HEAD` 는 11칸(①은 8칸) | 서버 글을 쓰고, 열 · 묶음 이름은 `MILESTONE_HEAD` 에서 번호로 골라 낸다(Task 7 — 낱말을 베끼지 않는다) |
| 요약 글이 ① · ② · ⑪ 의 `lead` 를 받는다 | 요약 절은 양식의 첫 절이라 사슬에서 가장 먼저 만들어진다 | 새 블록을 사슬 앞에서 미리 만든다(Task 4) — 「자료 읽기 → commit → LLM」 차례도 함께 지켜진다 |
| 모르는 연결 자료는 「직접 입력」으로 읽는다 | `data_binding` 이 `Literal` 이라 모르는 값 하나로 양식 목록 전체가 오류 | 타입을 글로 풀고, 양식은 읽을 때 바꾸며 보고서(스냅숏)는 그대로 둔다(Task 3) |
| 표 모양 `{caption, columns, groups, rows, more}` | ⑪ 의 표 아래 한 줄 · ⑥ ⑩ 의 표마다 빈 글 · ⑦ 의 주소를 실을 칸이 없다 | `note` · `row_links` 두 칸(표 8번) |
| ⑤: [다시 만들기] 길에 사용자를 넘긴다 **[만드는 사람]** | 라우터 · 서비스에 사용자 인자가 없다 | Task 10 이 더한다 |
| ⑧: 일정 하나를 읽는 공개 함수 **[만드는 사람]** | `_item(session, record)` 뿐 | `attention.service.item_of`(Task 9) |
| ⑥: `compare.summary` 의 `sides` | 「지금 일정」 · 「Plan」 줄도 들어 있다 | `ref` 가 `s:` 인 것만(Task 18) |
| 만들개가 날짜 표기 · 열 맞추기를 쓴다 | 둘 다 `generator.py` 안 — 만들개가 생성기를 import 하면 돌려 물린다 | `fmt.py` · `columns.py` 로 옮기고 생성기는 옛 이름으로 import(Task 4 · 28) |

## Self-Review

- **설계 대조**: 3.1(Task 3 · 4 · 5 · 6) · 3.2(14 · 15 · 16 · 17) · 3.3 ①~⑯(7 · 8 · 23 · 11 · 10 · 18 · 26 · 9 · 24 · 25 · 16 · 17 · 27) · 3.4(1 · 3 · 12 · 21) · 3.5(12 · 21 · 28 · 35) · 3.6(19 · 20) · 5.1(30) · 5.2(33) · 5.3(34) · 5.4(31 · 36) · 5.5(2 · 30 · 31 · 33) · 5.6(32) · 5.7(28 · 35) · 학습기 잇기(2 · 28). 2절의 실패 조건 일곱은 Task 13 · 22 · 29 · 36 의 「같은 수인가」와 Task 1 · 4 · 19 · 31 · 32 의 시험이 맡는다.
- **이름 맞춤**: `Ctx` 의 칸은 Task 4(`progress` · `view` · `calendar` · `milestones` · `delays` · `day`) → 10(`conditions`) → 14(`period`) → 16(`report_id` · `previous`) 차례로 늘고, `generate_report_blocks` 의 키워드 인자도 같은 차례(`user` → `period` → `report_id`)다. `registry.spec_of` · `allows_half` · `learn_rules`, `bindings.table` · `MORE`, `layout.rows_of` · `effective_width`, `period.resolve` · `text` · `previous_report` · `start_version`, `numcheck.invented` 는 정의한 Task 뒤에서만 쓴다.
- **분량**: 설계(3 · 5절 약 250줄)보다 길다 — Task 36개에 Task 마다 블록 모양 표와 단언 코드를 실었기 때문이다(Task 하나에 서른 줄 남짓). 함수 몸통은 하나도 적지 않았고, 코드 블록은 서명과 시험 단언뿐이다.
- **남긴 것**: Task 9 의 둘째 시험과 Task 17 · 18 · 19 의 몇 시험은 준비 줄(일정 만들기 · 대본 넣기)을 주석으로 줄였다 — 단언은 모두 코드다. 시험 안의 작은 도우미(`count_calls` · `texts_of` · `kpi()` · `wbs()` · `lead_of`)는 그 시험 파일에 둔다.
