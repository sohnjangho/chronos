# 일반 일정 용어 — 건설 말을 모든 분야에서 걷어 내기 Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** 화면 · 창 이름 · 에이전트 답 · 도구 설명과 결과 글 · 승인함 · 보고서(새로 만드는 것) · 내보내기 · 개발 콘솔이 건설 말(준공 · 공정률 · 공정표 · 주공정 · 공종 · 착공 · 시공사 …) 대신 일반 일정 말(완료일 · 진도율 · 일정표 · 크리티컬 패스 · 작업 분류 · 시작 · 우리 …)로 말한다 — 분야와 상관없이. 사용자가 올리거나 치는 건설 말은 계속 알아듣는다.

**Architecture:** 낱말 바꾸기다. 새 장치는 셋뿐이다 — ① 나온 글에 옛 말이 없는지 보는 지킴 시험(`backend/tests/test_general_words.py`, `test_milestone_words.py` 의 방식), ② 프로그램 매니페스트의 찾기 별칭(`aliases` — 「공정률」로 찾아도 진도율 창이 나온다), ③ 분야 묶음의 기한 낱말 장치(`deadline_label_of`)는 **남기고** 건설 값만 「완료 기한」으로. 저장된 것(보고서 글 · 양식 이름 · 일정 · 작업 · 조건 글 · 자료함 축 열쇠)은 손대지 않는다.

**Tech Stack:** FastAPI · pydantic v2 · pytest / React 19 · TypeScript · vitest · Playwright(화면 확인). 새 의존성 없음.

**Spec:** PM 결정(12-03, 이 계획의 「결정」 절에 옮겨 적음) + 오늘 시연에서 보고된 낱말 목록. 따로 설계 문서는 없다 — 아래 **용어 표가 규범**이다. 보고서 쪽 용어 규범은 `docs/superpowers/specs/2026-12-02-milestone-widget-design.md` 3절(이미 일반 말)이고, 이 계획은 그것을 건드리지 않는다.

## 결정(PM, 12-03)과 범위

- 결선(12-05) 시연은 R&D 일정(가상의 「CR-101 임상 1상 진입 과제」, 분야 R&D, 정밀도 L1)인데 화면 · 에이전트 답 · 보고서 블록이 건설 말을 썼다. PM 은 **분야마다 말을 달리하지 않고 모든 분야가 일반 일정 말을 쓴다**를 골랐다(건설 사용자도 일반 말을 본다).
- 이 변경은 같은 브랜치의 보고서 보강(미배포)과 **함께 12-04 에 배포**되어 리허설에서 확인한다.
- **나가는 말만 바꾼다.** 들어오는 말(사용자가 치거나 올린 글의 건설 말)은 계속 알아듣는다 — 인식 목록은 더하기만 한다.

## Global Constraints

- 브랜치 `feature/reports-enhancement`(worktree `/Users/janghosohn/projects/chronos-reports`, 계획을 쓸 때 HEAD 3b7248c). 커밋 전 `git -C /Users/janghosohn/projects/chronos-reports branch --show-current` 가 `feature/reports-enhancement` 인지 본다. **자기 경로만** `git add <경로>`. `--amend` · stash · reset · `checkout --` · restore · clean · 푸시 금지.
- **바꾸지 않는 것**(아래 「바꾸지 않는 것」 절이 목록이다): 입력 인식 · 저장된 사용자 자료 · 프로그램 id · 라우트 · API 칸 이름 · DB 열 · 저장된 배치 열쇠 · 건설 분야 묶음의 분야 자료.
- **옛 보고서 고정 자료는 한 바이트도 바뀌지 않는다**: `backend/tests/fixtures/reports/old_report.body.html` · `old_report.document.xml` · `old_report.style.css`, `frontend/src/shared/reports/__fixtures__/old_report.json` · `old_report.screen.json`. 이 시험들은 스위치 없이 통과해야 한다. 새로 만드는 블록의 고정 자료(`frontend/src/shared/reports/__fixtures__/blocks/*.json`, `report_kit.golden`)는 **일부러** `CHRONOS_WRITE_GOLDEN=1` 로 다시 쓰고 `git diff` 가 낱말만 바뀌었는지 본다(Task 4).
- 실제 LLM 을 부르지 않는다(`CHRONOS_FAKE_LLM=1` 또는 대본). `.env` 를 읽지 않는다. 실서버(8210 · 5600 · 6333 · 8220 · 8215 · 5605)와 `~/projects/chronos` 를 건드리지 않는다. 화면 확인은 격리 사본 **8218 · 5608**(`~/reports/chronos_보고서_조사_20261201/scripts/` 의 `up.sh` · `down.sh` · `seed_kit.py`)에서만.
- 이 계획은 `backend/app/web`(화면 묶음)을 손대지 않는다 — 다시 빌드는 controller 가 한다.
- 화면 글 · 주석 · 커밋 글은 한국어. 줄 수(`python3 scripts/check_lines.py .`) 상한을 넘기지 않는다.
- 지킴 시험은 **주석만 있는 줄과 docstring 은 보지 않지만 코드 줄 끝의 주석은 본다**(마일스톤 낱말 시험과 같은 규칙). SCOPE 에 든 파일의 줄 끝 주석(예: `make_shortening.py:90-93` 「# 복사본 준공」, `store/tables.py:114` 「# 발주처·시공사」)도 같은 말로 바꾼다 — 주석만 있는 줄은 바꾸지 않아도 된다(Surgical).

**명령 줄임**
- 이 worktree 에는 `backend/.venv` 가 없다. Task 1 전에 controller 가 한 번: `cd backend && uv venv -p 3.13 .venv && uv pip install -p .venv -e '.[dev]'`(다른 worktree 의 .venv 를 가리키지 않는다).
- `PT <경로>` = `cd backend && .venv/bin/python -m pytest <경로> -q --basetemp=<scratchpad>/pt ; rm -rf <scratchpad>/pt`
- `PTALL` = `PT tests`(백엔드 전체 — Task 마다 마지막에 한 번. 이 계획 전에도 실패하던 시험이 있으면 Task 1 첫 걸음에서 이름을 적어 두고 그것만 예외로 본다)
- `VT <경로>` = `cd frontend && npx vitest run <경로>` · `VTALL` = `cd frontend && npx vitest run`
- 꼴: `cd backend && .venv/bin/python -m ruff check app tests` · `cd frontend && npm run typecheck && npx eslint src`

## Review Focus

1. **건설 사용자가 옛 말로 묻는다**(「공정률 몇 %야?」 · 「준공 언제야?」 · 「공정표 파일 가져와」) → 안내 고르기가 그대로 맞고(실적 · 가져오기 안내), 답은 「진도율」 · 「완료일」 · 「일정표」로 한다 → Task 2(`test_guide_rules_still_hear_construction_words` · `test_system_prompt_tells_general_words`).
2. **옛 보고서 · 옛 양식을 연다** → 저장된 제목 · 칸 · 글(「월간 공정 보고서」 · 「준공 영향」)이 그대로 보이고 내보낸 HTML/Word 가 한 바이트도 다르지 않다 → Task 4(기존 `test_report_old_data.py` · `ReportBlocks.test.tsx -t '옛 보고서'` 를 스위치 없이).
3. **건설 분야 일정**(분야 `construction`)의 기한 이름 → 조건 창 · 마일스톤 표 · KPI 띠 · 보고서 ⑧ 가 모두 「완료 기한」, 생산은 「납기」 그대로 → Task 1(`test_deadline_label_is_general_but_packs_may_override`).
4. **옛 말로 된 보고서 양식 파일을 학습시킨다**(머리 「공종별 공정률」 · 「준공 전망」 · 「공정 지표」) → 학습 초안이 여전히 `wbs_table` · `milestone_table` · `kpi_summary` 로 잇는다 → Task 4(`test_learner_still_reads_construction_headings`).
5. **찾기 · 에이전트로 옛 창 이름을 부른다**(찾기에 「공정률」, 「공정률 창 열어 줘」) → 진도율 창이 나온다 → Task 5(`SearchPalette` 별칭 시험) · Task 2(`open_window` 설명에 옛 이름).

---

## 용어 표(규범)

「근거」의 `파일:줄`은 HEAD 3b7248c 기준이다. 같은 낱말이 여러 곳이면 대표만 적고, 각 Task 의 「Files」가 전부다. 「까닭」은 고르기가 뻔하지 않을 때만.

| # | 옛 말(나오는 자리) | 새 말 | 근거(대표) | 까닭 |
|---|---|---|---|---|
| 1 | 준공(날짜 이름표 · 표 칸 · 카드 dt) | **완료일** | `KpiRow.tsx:69` · `AccelCheckCard.tsx:62` · `DelayImpactCard.tsx:58` · `DelayDetail.tsx:38` · `ScenarioCard.tsx:19` · `VersionPanel.tsx:75` · `SummaryTable.tsx:103` · `store/visuals.py:124` | CPM 창이 이미 「프로젝트 완료 편차」(`CpmSummary.tsx:44`)를 쓴다. 작업의 끝은 「종료」라 겹치지 않는다. 「프로젝트 완료일」은 칸 · 배지에 길다 |
| 2 | 준공 영향 | **완료일 영향** | `DelayTable.tsx:29` · `DelayTop.tsx:33` · `delays/KpiBar.tsx:20,45,58`(「책임별 준공 영향」) · `reports/bindings/delay_analysis.py:38` · `generator.py:417` · `store/visuals.py:108` · `llm/fake.py:34` | 시연 보고 「준공 영향」 · 「책임별 준공 영향」 |
| 3 | 준공 반영 | **완료일 반영** | `compare/SummaryTable.tsx:109` · `AccelCheckCard.tsx:52` · `delay_analysis.py:39` | 시연 보고(비교판 칸) |
| 4 | 준공에 반영(됩니다) · 준공 m일 당겨짐 | **완료일에 반영** · **완료일 m일 당겨짐** | `tools/points/accel_check.py:30,32,105-106` · `PointDetail.tsx:88-89` · `PointsConfigPanel.tsx:15` · `prompts/system.md:12` | |
| 5 | 준공이 …(문장의 주어) | **완료일이 …** | `harness/checks.py:103`(「완료일이 기한보다 {days}일 늦습니다.」) · `core/delay.py:35` · `delay_analysis.py:42` · `AccelCheckCard.tsx:78,103,105` | 시연 보고 「준공이 2028-02-15에서 2028-03-15로…」는 모델 글이다 — 지시문 · 도구 글이 「완료일」이면 따라온다(Task 2) |
| 6 | 준공 +n일 · 준공 n일 앞섬 · 준공 Plan 대로 · Plan 준공 없음 | **완료일 +n일** · **완료일 n일 앞섬** · **완료일 Plan 대로** · **Plan 완료일 없음** | `os/attention.ts:30` · `KpiRow.tsx:11-14` · `CpmSummary.tsx:55` · `ActualCard.tsx:27` · `delays/KpiBar.tsx:10` | 시연 보고 「준공 +19일」 |
| 7 | 예상 준공 · 예상 준공일 · 현재 예상 준공 | **예상 완료일** · **현재 예상 완료일** | `generator.py:103-109,156,368,474` · `delay_analysis.py:39` · `templates_builtin.py:82` | |
| 8 | 준공 편차 · 준공 차이 | **완료일 편차** · **완료일 차이** | `bindings/plan_variance.py:32-33` · `generator.py:474` | `generator.py:477` 의 `c == "준공 차이"` 는 **옛 양식 열 이름 인식** — 남기고 「완료일 차이」도 같은 열로 잇는다 |
| 9 | 기준 준공 · Plan 준공 | **기준 완료일** · **Plan 완료일** | `ShortenCard.tsx:65` · `make_shortening.py:277` | |
| 10 | 준공 전망 | **완료 전망** | `templates_builtin.py:43`(문단 지시) · `registry.py:47`(hint) | |
| 11 | 준공 기한(건설의 finish_by 이름) | **완료 기한**(모든 분야 같음 · 생산은 PM 확인 3) | `domains/loader.py:148` · `construction/pack.yaml:28` · `store/view.py:123` · `submit_change.py:139` · `agent/ops.py:122` · `devconsole/catalog.py:83` · `harness_milestones.py:20` | 장치 `deadline_label_of` 는 **남긴다**(아래 「기한 낱말 장치」) |
| 12 | 준공일(승인 사유 태그 · 도구 설명) · 준공 변경 | **완료일** · **완료일 변경** | `approvals/apvApi.ts:82` · `approvals/format.ts:20,45,55` · `chat/labels.ts:16` · `run_cpm.py:32` · `read_schedule.py:33` · `list_schedules.py:46` | 시연 보고 「준공일 지연 반영안」 → 「완료일」 태그 + 「지연 반영안」 제목 |
| 13 | 준공(승인 기준 설명 목록) | **완료일** | `ApprovalList.tsx:26` · `settings/model.ts:164` · `submit_change.py:142` | |
| 14 | 준공(에이전트에게 주는 글: 일정 요약 줄 · 질문 예 · 조건 미리보기 요청 · 바뀐 것) | **완료일** | `agent/context.py:353` · `agent/must_ask.py:32`(「완료 11월 30일까지」) · `conditions/words.py:103,108` · `bindings/changes_since.py:51` | |
| 15 | 준공 예정 | **완료 예정** | 코드에 0건 | 앞으로 쓸 때의 말 |
| 16 | 공정률(**프로그램 이름**: Dock · 창 제목 · 모바일 탭 · 태블릿 레일 · 아이콘) | **진도율** | `programs/progress/index.ts:8` · `Progress.tsx:16` · `os/MobileShell.tsx:29` · `os/tabletRailStore.ts:36` · `os/customIcons.ts:85` | PM 확인 1. 제품이 이미 작업 하나의 %를 「진도율」로 쓴다(`FieldHub.tsx:167,369` · `HumanRead.tsx:231` · `progress/field.py:53,56`) — 한 뜻에 한 말 |
| 17 | 계획 공정률 · 실적 공정률 | **계획 진도율** · **실적 진도율** | `KpiRow.tsx:60-61,65` · `generator.py:152-153,365-366` · `harness_reports.py:210` | |
| 18 | 공정률(진도율 창 안의 글) | **진도율** | `KpiRow.tsx:58` · `ProgressTab.tsx:62,99,207,319,423,453,482` · `SCurveCard.tsx:15` · `exportSheet.tsx:41` · `widgetLayout.ts:16-19`(「WBS 묶음별 진도율」) · `milestones/WidgetHead.tsx:45` · `export/pdf/OtherPages.tsx:74` · `shared/progress/CurveSvg.tsx:63` · `shared/schedule/ScheduleFrame.tsx:95` | |
| 19 | 공정률(서버: 엑셀 시트 · 내보내기 대상 · 도구 이름 · 안내) | **진도율** | `export/book.py:18` · `export/book_more.py:67` · `prepare_export.py:82` · `ui/open_window.py:23,34-35` · `read_milestones.py:22-23` · `read_progress.py:44` · `shared/toolLabels.ts:36` · `system.md:16` · `guides/milestones.md:4,9` · `guides/delay.md:6` · `guides/visual.md:3` · `harness_milestones.py:19` | `open_window` 설명에 「옛 이름 공정률」을 한 번 남긴다(입력 인식) |
| 20 | 공정률 S-커브 · 월간 공정률 S-커브 차트 | **진도율 S-커브** · **월간 진도율 S-커브 차트** | `registry.py:42-43` · `templates_builtin.py:50` · `shared/reports/bindings.ts:24` · `ReportCharts.tsx:50` | **예외** `reports/export.py:84` 의 `aria-label="월간 공정률 S-커브"` 는 그대로 — 내보내기가 그릴 때 넣는 글이라 옛 보고서 고정 자료(`old_report.body.html`, 2번)에 들어 있다 |
| 21 | 공정 차이 · 공정률 소수점 자리 | **진도율 차이** · **진도율 소수점 자리** | `generator.py:154` · `ReportInspector.tsx:229` | |
| 22 | 공정표(카드 · 질문지 제목 · 오류 글 · 도구 이름 · 안내) | **일정표** | `ScheduleFileCard.tsx:139`(「일정표 파일」) · `toolLabels.ts:7`(「일정표 가져오기」) · `import_schedule.py:92,104,107,115,961-962` · `files/schedule_import.py:66` · `files/schedule_reading.py:47-48` · `agent/loop.py:103` · `guides/import.md`(7곳) · `system.md:51` · `healthChecks.ts:48,155` | 시연 보고 「공정표 파일」 · 「공정표 가져오기」. 앱 안 「스케줄표」(프로그램)와 다른 말이라 섞이지 않는다 |
| 23 | 공정 보고서 · 월간/분기별 공정 보고서 | **진행 보고서** · **월간/분기별 진행 보고서** | `generator.py:57`(새 보고서 제목) · `templates_builtin.py:38,67`(「기본 월간 진행 보고서」 · 「기본 분기별 진행 보고서」) · `ReportsMain.tsx:67,202` | |
| 24 | 공정 요약 · 에이전트 공정 요약 | **진행 요약** · **에이전트 진행 요약** | `templates_builtin.py:42` · `registry.py:38` · `bindings.ts:22` | |
| 25 | 핵심 공정 지표 · 분기 핵심 공정 성과 · 공정 흐름 · 공정 효율 | **핵심 일정 지표** · **분기 핵심 일정 성과** · **진행 흐름** · **일정 효율** | `templates_builtin.py:44,73,76` · `registry.py:40,45` · `bindings.ts:23` | |
| 26 | WBS 공종별 공정률 현황/표 · WBS 공종별 누적 진도 | **WBS 묶음별 진도율 현황** · **WBS 묶음별 진도율 표** · **WBS 묶음별 누적 진도** | `templates_builtin.py:48,78` · `registry.py:48-49,76` · `bindings.ts:27` | 진도율 창의 위젯 이름(18번)과 같은 「WBS 묶음별」 |
| 27 | [공정 수치] · [프로젝트 공정 수치](LLM 지시의 표지) | **[일정 수치]** · **[프로젝트 일정 수치]** | `generator.py:213-243,591,602` · `numcheck.py:42` | 둘이 함께 바뀌어야 다시 쓰기 지시가 표지와 맞는다. 모델이 표지 이름을 글에 옮길 수 있다 |
| 28 | LLM 역할 줄: 건설·플랜트 PM 보고서 작성 비서 · 건설·플랜트 공정 보고서 양식 분석기 · 건설·제조 일정의 만회안 · 공정 계획가 · 공정·프로젝트 일정 계획가 | **프로젝트 일정 보고서 작성 비서** · **프로젝트 진행 보고서 양식 분석기(건설 공정 보고서 양식도 읽는다)** · **프로젝트 일정의 만회안** · **일정 계획가** · **프로젝트 일정 계획가** | `generator.py:226` · `learner.py:107` · `shorten_note.md:1` · `import_map.md:1` · `import_propose.md:1` · `repair.md:1` · `schedule.md:1` · `wbs.md:1` | 역할 줄이 모델의 말투를 끈다. 학습기는 옛 양식도 읽어야 해서 괄호를 둔다 |
| 29 | 주공정 | **크리티컬 패스**(표 칸 값 · 배지는 **크리티컬** · **크리티컬 직전**) | `bindings/critical_path.py:11,24`(「남은 크리티컬 작업」) · `plan_variance.py:29,31`(「크리티컬 패스 편차(근무일)」) · `points_table.py:33,40` · `registry.py:59,69,85-87`(이름 「크리티컬 패스」) · `toolLabels.ts:9`(「크리티컬 패스(CPM) 계산」) · `settings/model.ts:164` · `read_schedule.py:26,33` · `run_cpm.py:32` | 화면은 이미 「크리티컬」(frontend 90줄) · 「크리티컬 직전」(`Points.tsx:91`, `PointsBoard` 배지) · 분야 말 `terms.critical_path` = 크리티컬 패스. 보고서만 「주공정」이었다 |
| 30 | 공종(WBS 묶음 · 작업 갈래) | **작업 분류**(이름 칸) · **작업**(「공종 담당자」 → 「작업 담당자」 · 「공종 의견」 → 「작업 의견」) | `FieldHub.tsx:283,562,608,615,625,844` · `HumanRead.tsx:76` · `progress/field.py:691` · `levels.yaml:32` | |
| 31 | 공종(연락처의 칸) | **작업 분류** | `contacts/CompanyForm.tsx:68` · `CsvImport.tsx:202` · `PersonLinks.tsx:40` · `shared/outreach/BatchSendDialog.tsx:85,178,188,193` · `contacts/csv_import.py:66` · `contacts/service.py:74` · `notify/list_contacts.py:30,58` · `guides/notify.md:3` | CSV 머리 「공종」은 계속 받고 「작업 분류」도 받는다(입력). 칸 `trade` · 열 `trade` 그대로 |
| 32 | 공종(자료함 분류 축의 **이름**) | 화면에만 **작업 분류** | `library/FacetBar.tsx` · `library/FileDetail.tsx` 의 축 이름 표시 | 축 **열쇠** 「공종」 · 「현장」은 저장 자료 · 도구 인자 값이라 그대로(`libraryApi.ts:5` · `files/classify.py:53-54` · `set_file_axes.py:19`) |
| 33 | 착공 · 착공일 | **시작** · **시작일** | `construction/pack.yaml:12`(terms.start) · `generation_build.py:35`(START_LABEL) · `import_schedule.py:158,418` · `agent/proposals.py:43,115` · `extract_conditions.py:386` · `guides/weather.md:2` | `generation_build.py:38` START_LABELS(「착공」 · 「착공일」 …)는 인식 — 그대로 |
| 34 | 기성 | — | 코드에 0건(`backend/app` · `frontend/src`) | 할 일 없음 |
| 35 | 현장(현장 점검 보기 · 현장 관리자 등급 · 현장 사진 · 현장 주소 · 협력사 통화의 현장) | **그대로** | `MobileShell.tsx:31` · `menus.ts:15` · `FieldHub.tsx` · `Projects.tsx:184` · `outreach/*` | 「현장」은 현업 · 현지(제조 · 연구에도 쓴다)이고 등급 이름은 저장 값 `field` 의 이름이다. PM 확인 4 |
| 36 | 현장(= 일정 · 프로젝트를 뜻할 때) | **일정** · **프로젝트** | `os/ContextTabs.tsx:101`(「일정을 고르면 …」) · `conditions/Conditions.tsx:14`(「메뉴바에서 일정을 고르면 …」) · `projects/service.py:32,34`(「두 프로젝트를」) | |
| 37 | 건설 현장 일정 담당 · 건설·제조 현장(AI 비서 · 판독기 자기소개) | **현장 일정 담당** · **현장** | `outreach/voice/instructions.py:76,101` · `outreach/text/instructions.py:14` · `outreach/worker.py:107` · `prompts/call_summary.md:1` · `prompts/outreach_draft.md:1` · `prompts/classify_file.md:1` · `progress/field.py:52` | 「건설」만 뗀다 |
| 38 | 시공사(지연 책임) · 시공사/우리 | **우리** | `delay_analysis.py:32` · `generator.py:37` | 지연 기록 창이 이미 「우리」(`delays/format.ts:33`) |
| 39 | 발주처·시공사(프로젝트 칸 이름) | **발주처·수행사** | `projects/service.py:39` · `Projects.tsx:186` · `outreach/site_name.py:51` | 열 `client_builder` 그대로 |
| 40 | 발주처 | **그대로** | `delays/format.ts:31` · `delay_analysis.py:32` | 연구 과제 · 조달에서도 쓰는 계약 말 |
| 41 | 공기 준수 | **일정 준수** | `generator.py:133`(자동 문안) | |
| 42 | 공정률은 계획 … 대비(자동 문안) | **진도율은 계획 … 대비** | `generator.py:121,129` | |
| 43 | 골조 · 타설 · 철근 · 거푸집 · 양생 · 타워크레인 … | **분야 자료 — 낱말이 아니다, 그대로** | 건설 묶음 규칙 · WBS · 자원(`construction/pack.yaml`), 시드(`seed/office.py`), 개발 콘솔 · 시험 자료, `points/risk.py` TRADES, `outreach/site_name.py` 받아쓰기 낱말, 에이전트 안내의 사용자 말 예(「골조 60% 됐어」) | 화면의 **예시 글**(placeholder)만 일반 예로: `ReportsSidebar.tsx:105` · `ReportsMain.tsx:127` · `compare/WhatIfDialog.tsx:33` · `contacts/PersonForm.tsx:292` · `FieldHub.tsx:284,293`(값은 Task 5) |
| 44 | 여유 부족 · 지연 전망 · 기한 초과 | **그대로** | | 이미 일반 말 |
| 45 | 업데이트 내역(`deploy/updates.jsonl`) | 지난 줄 **그대로**(기록) · 12-04 부터 새 줄은 새 말 | 25줄 중 8줄에 옛 말 | Task 6 이 새 줄을 쓰고 시험이 지킨다 |
| 46 | 에이전트 지시: 「일반 일정 말로 답한다」 | **새 한 줄**(system.md) | — | 지금 어느 지시문도 「준공이라고 말하라」고 하지 않지만, 건설 분야 묶음의 `terms`(「용어: 착공(start), 준공(deadline)」 — `loader.py:239` 가 생성 지시에 싣는다)와 안내 · 도구 글의 「준공」이 사실상 그 말을 쓰게 했다. 이것들을 바꾸고 한 줄을 더한다 |

**새 말 쓰임새 메모** — 「완료일」은 프로젝트 전체의 끝 날짜, 「종료」는 작업 하나의 끝(지금 그대로), 「완료 기한」은 finish_by 조건의 이름. 「진도율」은 % 값(프로젝트 · WBS · 작업 모두), 「진도」는 진행 정도를 말할 때(지금 그대로).

## 기한 낱말 장치(`deadline_label_of`)

- **남긴다.** 분야 묶음 `display.deadline_label` → `store/view.py:123` `deadline_label_of` → 조건 글(`conditions/words.py`) · 마일스톤 종류 이름(`milestones/promises.py:30`) · KPI 띠(`KpiRow.tsx` 의 `view.display.deadline_label`) · 보고서 ⑧ 여유 이름(`reports/fmt.py`). 묶음이 나중에 덮어쓸 수 있게 둔다.
- 값만 바꾼다: `DisplaySpec.deadline_label` 기본값(`loader.py:148`) 「준공 기한」 → 「완료 기한」, 건설 묶음 `display.deadline_label` · `terms.deadline` 「준공(기한)」 → 「완료 기한」, `terms.start` 「착공」 → 「시작」(일반 묶음 `general_pack` 의 값과 같다, `loader.py:318-332`).
- 건설 묶음의 `terms` · `display` 는 묶음 파일 스스로 「일정판·대화에서 쓰는 말」이라 적은 **말**이지 분야 자료가 아니다. 규칙 · WBS 틀(「착공 준비·가설」 · 「준공 준비」 · 「사용승인·준공 검사」) · 자원 · 작업 유형 · 가정 값 · 메모는 **그대로**다.
- 생산 묶음(`manufacturing/pack.yaml:15-16,30` — 착수 · 납기 · 활동 「공정」)은 **그대로**(건설 말이 아니다 — PM 확인 3). LLM 이 짓는 분야 묶음(`agent/domain_synth.py`)도 그대로 — 건설 · 생산 밖 분야의 생성 지시에만 쓰이고 화면 표시(`resolve_pack(...).display`)에는 쓰이지 않는다.

## 바꾸지 않는 것

**(a) 입력 인식 — 옛 말을 계속 알아듣는다(더하기만):**

| 인식기 | 자리 | 이 계획이 하는 것 |
|---|---|---|
| 에이전트 안내 고르기 | `agent/context.py:148-167` `_GUIDE_RULES`(actuals 「공정률」 · import 「공정표」) | 그대로 두고 import 에 「일정표 파일」을 더한다(맨 「일정표」는 생성 요청에도 들어 있어 넣지 않는다 — R-29 와 같은 까닭) |
| 분야 짐작 | `agent/context.py:170-171` `_CONSTRUCTION_CUES` · `_MANUFACTURING_CUES` | 그대로 |
| 시작일 사실 이름 | `agent/generation_build.py:37-39` `START_LABELS`(착공 · 착공일 …) | 그대로(「시작일」은 이미 들어 있다) |
| 조건 뽑기 지시 | `agent/prompts/extract.md:6,8,9,17`(준공 · 착공 → finish_by · start_after) | 그대로 — 사용자 글을 읽는 규칙이다 |
| 일정표 판독 · 판정 지시 | `agent/prompts/import_detect.md` · `import_read.md` · `import_cells.md` | 그대로 — 올린 파일이 「공정표」인지 알아보는 글이다(답은 JSON, 사람에게 보이지 않는다) |
| 보고서 양식 학습 규칙표 | `reports/learn_outline.py:53-59` `RULES` | 그대로 두고 일반 말을 더한다: kpi 줄에 「일정지표」, milestone 줄에 「완료전망」, wbs 줄에 「진도율」 · 「진척률」 · 「작업분류」 |
| 학습 낱말 | `reports/registry.py` 의 `words=`(「중점관리공정」 · 「주공정」 …) | 그대로 |
| 표 열 이름 맞추기 | `reports/columns.py` `COL_WORDS` 전체 | 그대로 — 새 열 이름은 이미 맞는다(「완료일 영향」 ⊃ 「영향」, 「진도율」 ⊃ 「진도」, 「완료일」은 scenario_compare 에 있다) |
| 옛 양식 열 「준공 차이」 | `reports/generator.py:477` | 그대로 두고 「완료일 차이」도 같은 열로 |
| 보고서 수 대조 | `reports/numcheck.py` `_COUNTER`(「층」 등) | 그대로(표지 이름 27번만) |
| 연락처 CSV 머리 | `contacts/csv_import.py:43` `COLUMNS` | 「공종」 그대로 + 「작업 분류」 → `trade` 를 더한다 |
| 통화 받아쓰기 낱말 | `outreach/site_name.py:46` `CONSTRUCTION_WORDS` | 그대로 |
| 외부 자료 고르기 | `points/risk.py:69-125` `TRADES` 와 내부 판단 지시 | 그대로(사람에게 보이지 않는다) |
| 찾기(Spotlight) | `os/SearchPalette.tsx:58` 프로그램 이름 맞추기 | 매니페스트에 `aliases?: string[]` 를 더하고 진도율 창은 `['공정률']`(Task 5) |
| 창 열기 도구 | `tools/ui/open_window.py` DESCRIPTION | 「progress(진도율 — 옛 이름 공정률 …)」로 옛 이름을 한 번 남긴다 |

**(b) 저장된 사용자 자료 — 다시 쓰지 않는다:** 저장된 보고서의 `blocks_json`(제목 · 칸 · 글), 저장 양식의 이름 · 항목 제목 · 열 이름, 일정 · 작업 · WBS 이름, 저장된 조건 글(「준공 기한 2027-…」), 승인 건의 `summary_json`, 자료함 파일의 축 값(「공정표」 종류 포함), 시드 자료(`seed/office.py` · `seed/factory.py`), 지난 업데이트 내역 줄. **마이그레이션 · 자료 고치기 스크립트를 만들지 않는다.** 내보내기 창 params 의 `from`(「공정률」에서 엶)이 저장된 배치에 남아 있으면 그 창을 다시 열 때까지 옛 글로 보인다 — 저장 자료라 그대로 둔다.

**(c) 이름 열쇠:** 프로그램 id `progress` · 라우트 · API 칸(`finish` · `finish_delta` · `deadline_label` · `trade` · `client_builder` …) · DB 열 · 연결 자료 id(`wbs_table` · `kpi_summary` · `s_curve_month` · `critical_path` …) · 승인 사유 코드(`finish_changed`) · 위젯 id(`kpi` · `scurve` · `wbs`) · 태블릿 레일 id(`field`) · 창 params(`view=field` · `show=milestones`) · 내보내기 대상(`progress`) · 자료함 축 열쇠(「종류」 · 「공종」 · 「현장」 · 「시기」 · 「출처」).

**(d) 건설 분야 묶음의 분야 자료:** `domains/construction/pack.yaml` 의 rules · key_resources · activity_types · wbs_template · assumption_defaults(바뀌는 것은 `terms.start` · `terms.deadline` · `display.deadline_label` 세 값뿐).

## 발표 페이지가 글로 부르는 이름

| 이름 | 바뀜 |
|---|---|
| Dock 「공정률」(aria-label `공정률` + 상태 꼬리) | **「진도율」** |
| 창 제목 「공정률 — {일정 이름}」(창 aria-label) | **「진도율 — {일정 이름}」** |
| 모바일 탭 · 태블릿 레일 「공정률」 | **「진도율」** |
| 진도율 창 KPI 「계획 공정률」 · 「실적 공정률」 | **「계획 진도율」 · 「실적 진도율」** |
| 승인함 태그 「준공일」 | **「완료일」**(제목 「지연 반영안 (n건)」은 그대로) |
| 비교판 칸 「준공 반영」 · 「준공」 | **「완료일 반영」 · 「완료일」** |
| 지연 기록 「책임별 준공 영향」 · 칸 「준공 영향」 | **「책임별 완료일 영향」 · 「완료일 영향」** |
| 대화 카드 「공정표 파일」 · 도구 줄 「공정표 가져오기」 | **「일정표 파일」 · 「일정표 가져오기」** |
| 「지연 기록」 · 「비교판」 · 「승인함」 · 「간트차트」 · 「워크플로우」 · 「보고서」 · 「에이전트 대화」 · 단추 「초안 검토」 · 「펼치기」 · 「비교판에서 보기」 · 「이 안을 반영 (승인함으로)」 · 「보내기」 · 「승인하고 반영」 · 「+ 새 대화」 · 「내보내기…」 · 승인 상세 제목 「지연 반영안」 · 로그인 「아이디」 · 「비밀번호」 · 「들어가기」 | **바뀌지 않는다 — 바이트 그대로**(Task 6 이 확인) |

---

## 파일 구조

새 파일은 하나다: `backend/tests/test_general_words.py`(지킴 시험 + 인식 시험). 나머지는 모두 기존 파일의 글 바꾸기다. 각 Task 는 자기 파일을 지킴 시험의 `SCOPE` 에 더한다 — 더하면 실패, 고치면 통과(마일스톤 낱말 시험과 같은 방식). Task 6 이 마지막에 「나무 전체 − 허락 목록」으로 넓힌다.

| Task | 맡는 면 | 모델 |
|---|---|---|
| 1 | 지킴 시험 뼈대 · 기한 낱말 장치(분야 묶음 · 조건 글) | opus |
| 2 | 에이전트: 지시문 · 안내 · 도구 설명 · 도구 결과 글 · 가짜 LLM · 역할 줄 | sonnet |
| 3 | 서버의 그 밖 화면 글: 하네스 · 지연 · 그림 표 · 내보내기 · 가져오기 · 승인 근거 · 프로젝트 · 연락처 · 외부 연락 역할 줄 · 개발 콘솔 설명 | sonnet |
| 4 | 보고서(서버 생성기 · 등록부 · 기본 양식 · 만들개 · 학습기 + 화면 보고서 창) · 고정 자료 다시 쓰기 | opus |
| 5 | 화면: OS 이름 · 진도율 창 · 대화 카드 · 승인함 · 비교판 · 지연 · 조건 · 관리 포인트 · 연락처 · 자료함 축 이름 · 찾기 별칭 · e2e | sonnet |
| 6 | 마무리: 나무 전체 지킴 · 업데이트 내역 · 전체 시험 · 화면 확인 · 발표 이름 목록 | opus |

Task 2~5 는 서로 다른 파일을 고친다(지킴 시험의 `SCOPE` 줄만 같이 고친다) — 차례대로 한다.

---

### Task 1: 지킴 시험 뼈대와 기한 낱말 장치 (opus)

**Files:**
- Create: `backend/tests/test_general_words.py`
- Modify: `backend/app/domains/loader.py:145-148`(DisplaySpec 기본값 · docstring의 「납기 이름」 → 「기한 이름」)
- Modify: `backend/app/domains/construction/pack.yaml:12-13,28`(terms.start 「시작」 · terms.deadline 「완료 기한」 · display.deadline_label 「완료 기한」 — 그 밖은 손대지 않는다)
- Modify: `backend/app/store/view.py:124`(docstring — 「건설 · 일반 「완료 기한」 · 생산 「납기」」)
- Modify: `backend/app/programs/conditions/words.py:33,103,108` · `backend/app/programs/conditions/schemas.py:108`(주석)
- Test: 기존 `backend/tests/domains/` · `backend/tests/programs/test_conditions_api.py` · `test_milestones_api.py` · `test_report_condition_check.py` · `test_report_plan_variance.py` 가운데 건설 일정의 기한 이름으로 「준공 기한」을 기대하는 줄

**Interfaces:**
- Produces(뒤 Task 가 쓰는 것): `test_general_words.py` 의
  - `RETIRED = r"준공|공정률|공정표|주공정|공종|착공|시공사|공정 (?:보고서|요약|지표|성과|흐름|수치|계획가|차이|효율)|공기 준수|건설·플랜트|건설·제조|건설 현장"`
  - `SCOPE: list[str]`(파일 · 폴더, 뒤 Task 가 더한다) · `ALLOW: dict[str, str | None]`(경로 → 그 파일에서 봐주는 줄의 정규식, `None` = 파일 통째. 줄마다 끝에 까닭 갈래 주석: `# 입력 인식` · `# 저장 열쇠` · `# 분야·시험 자료` · `# 옛 보고서 고정 자료`)
  - `retired_lines(path: Path, allow: str | None = None) -> list[tuple[int, str]]` · `retired_in(target: str) -> list[str]`
- 주석 · docstring 빼기는 `from tests.test_milestone_words import SUFFIXES, _COMMENT_ONLY, _docstring_lines` 를 그대로 쓴다(새로 짜지 않는다). `.md` 는 아무 줄도 빼지 않는다. 시험 파일(`*.test.*` · `test_*.py`) · `__fixtures__` · `testKit*`/`*Kit.ts` 는 폴더 훑기에서 뺀다.

- [ ] **Step 1: 출발점 확인** — `git -C /Users/janghosohn/projects/chronos-reports branch --show-current` → `feature/reports-enhancement`. `PTALL` 과 `VTALL` 을 한 번 돌려 이미 실패하는 시험 이름을 적어 둔다(이 계획의 예외 목록 — 고치지 않는다).

- [ ] **Step 2: 지킴 시험과 장치 시험을 쓴다** — `test_general_words.py`:

```python
SCOPE: list[str] = [
    "backend/app/domains/loader.py", "backend/app/programs/conditions/words.py",  # Task 1
]
ALLOW: dict[str, str | None] = {
    "backend/app/agent/context.py": r'^\s*\("(actuals|import)", \(|AXIS_ORDER',  # 입력 인식 · 저장 열쇠
    "backend/app/agent/generation_build.py": r'"착공", "착공일"',  # 입력 인식(START_LABELS)
    "backend/app/agent/prompts/extract.md": r"착공|준공",  # 입력 인식(조건 뽑기)
    "backend/app/programs/reports/learn_outline.py": r'^\s*\(\("',  # 입력 인식(RULES)
    "backend/app/programs/reports/registry.py": r"words=\(",  # 입력 인식
    "backend/app/programs/reports/columns.py": None,  # 입력 인식(COL_WORDS)
    "backend/app/programs/reports/generator.py": r'c == "준공 차이"',  # 입력 인식(옛 양식 열)
    "backend/app/programs/reports/export.py": r'aria-label="월간 공정률 S-커브"',  # 옛 보고서 고정 자료
    "backend/app/outreach/site_name.py": r"^CONSTRUCTION_WORDS",  # 입력 인식
    "backend/app/programs/contacts/csv_import.py": r"^COLUMNS = ",  # 입력 인식
    "backend/app/files/classify.py": r"^(AXES|AGENT_AXES) = ",  # 저장 열쇠
    "backend/app/tools/data/set_file_axes.py": r"Axis = Literal|종류·공종·현장·시기·출처",  # 저장 열쇠
    "backend/app/tools/data/search_files.py": r'"공종": \[|종류·공종·현장·시기·출처',  # 저장 열쇠
    "backend/app/agent/prompts/guides/files.md": r"종류·공종·현장·시기·출처",  # 저장 열쇠
    "backend/app/agent/prompts/classify_file.md": r"trade\(공종\)|공정표",  # 저장 열쇠(축 값)
    "frontend/src/programs/library/libraryApi.ts": r"^export const AXES",  # 저장 열쇠
    "frontend/src/shared/files/FileChip.tsx": r"for \(const key of \[",  # 저장 열쇠
}
```

시험 넷:
- `test_no_retired_words_on_output[target]`(SCOPE 로 매개) — `assert retired_in(target) == []`. frontend 가 없으면 건너뛴다(`test_milestone_words.py` 와 같은 skipif).
- `test_retired_lines_skips_comments_docstrings_and_allowed(tmp_path)` — `.py` 에 `'"""준공 docstring"""\n# 준공 주석\nA = "준공"\nB = "완료일"  # 공정률\nC = "착공"\n'` → `retired_lines(f) == [(3, 'A = "준공"'), (4, 'B = "완료일"  # 공정률'), (5, 'C = "착공"')]`, `retired_lines(f, allow=r"착공") == [(3, ...), (4, ...)]`. `.md` 의 「## 공정표」 머리 줄은 잡는다.
- `test_deadline_label_is_general_but_packs_may_override()`:

```python
from app.domains.loader import DisplaySpec, load
from app.store.view import deadline_label_of
assert DisplaySpec().deadline_label == "완료 기한"
assert deadline_label_of("construction") == "완료 기한"
assert deadline_label_of("rnd") == "완료 기한" and deadline_label_of("general") == "완료 기한"
assert deadline_label_of("manufacturing") == "납기"  # 묶음이 덮어쓴다 — 장치는 남는다(PM 확인 3)
c = load("construction")
assert (c.terms["start"], c.terms["deadline"]) == ("시작", "완료 기한")
assert {"착공 준비·가설", "준공 준비", "사용승인·준공 검사"} <= {n.name for n in c.wbs_template}  # 분야 자료는 그대로
```

- `test_condition_words_for_construction_say_완료_기한()` — `conditions.words.condition_text("finish_by", {"date": "2027-04-09"}, [], deadline_label_of("construction"))` 에 「완료 기한」이 들고 「준공」이 없다. `conditions.words.agent_request(...)`(줄 103 · 108 의 글 — 기존 `test_conditions_api.py` 가 만드는 인자 그대로)에 「지금 완료일 」 · 「계산하면 완료일 」이 들고 「준공」이 없다.

- [ ] **Step 3: 실패를 본다** — `PT tests/test_general_words.py` → `loader.py:148` · `words.py:103,108` 줄과 장치 시험 세 줄이 FAIL.

- [ ] **Step 4: 고친다** — 위 Files 의 값만(용어 표 11 · 14 · 33). `pack.yaml` 은 세 값만, 들여쓰기 · 주석 그대로.

- [ ] **Step 5: 옛 기대를 고친다** — `PTALL` 을 돌려 건설 일정의 기한 이름으로 「준공 기한」을 기대하던 시험만 「완료 기한」으로 바꾼다. **입력**으로 「준공 기한」을 넘기는 시험(예: `report_label(c, [], "준공 기한", names)` · `frontend/src/shared/reports/__fixtures__/deadline_float.json` · `cond_labels.json` 의 낱말 값)은 장치가 받은 낱말을 그대로 쓰는지 보는 시험이라 그대로 둔다. 저장된 조건 글(「준공 2027-12-24까지」 같은 시드 · 시험 자료)도 그대로.

- [ ] **Step 6: 통과 확인** — `PT tests/test_general_words.py tests/test_milestone_words.py` → PASS, `PTALL` → Step 1 의 예외 말고 실패 0, 꼴 확인.

- [ ] **Step 7: 커밋**

```bash
git add backend/tests/test_general_words.py backend/app/domains/loader.py backend/app/domains/construction/pack.yaml backend/app/store/view.py backend/app/programs/conditions/words.py backend/app/programs/conditions/schemas.py <고친 시험 파일들>
git commit -m "feat: 일반 일정 용어 — 지킴 시험과 기한 낱말(모든 분야 「완료 기한」)"
```

---

### Task 2: 에이전트가 하는 말 (sonnet)

**Files:**
- Modify(지시문 · 안내): `backend/app/agent/prompts/system.md:12,16,51` + 새 한 줄 · `guides/actuals.md:5` · `guides/delay.md:5-7` · `guides/import.md`(제목 셋과 「공정표」 7곳) · `guides/milestones.md:4,9` · `guides/scenario.md:4` · `guides/shorten.md:3,6` · `guides/visual.md:3` · `guides/weather.md:2`(「겨울 착공」 → 「겨울철 시작」) · `guides/notify.md:3` · `prompts/shorten_note.md:1,2,10` · `import_map.md:1` · `import_propose.md:1` · `repair.md:1` · `schedule.md:1` · `wbs.md:1` · `call_summary.md:1` · `outreach_draft.md:1` · `classify_file.md:1`
- Modify(도구 설명 · 결과 글): `backend/app/tools/calc/run_cpm.py:32` · `data/read_schedule.py:33` · `data/read_progress.py:44`(「완료일 예측」) · `data/list_schedules.py:46` · `data/read_milestones.py:22-23` · `data/read_file.py:107`(locator 예 「일정 행 1–20」) · `data/record_actual.py`(설명 글에 있으면) · `generate/extract_conditions.py:386`(「완료 기한·시작일」) · `generate/import_schedule.py:92,104,107,115,158,418,961-962` · `out/create_scenario.py:40` · `out/submit_change.py:139,142` · `out/prepare_export.py:82` · `points/accel_check.py:30,32,105-106` · `respond/analyze_delay.py:31-32` · `respond/make_shortening.py:277-278` · `respond/record_delay.py:50` · `ui/open_window.py:23,34-35` · `notify/list_contacts.py:30,58`
- Modify(에이전트 코드의 글): `backend/app/agent/context.py:158`(import 에 「일정표 파일」 더함) · `:353` · `agent/must_ask.py:32` · `agent/ops.py:122` · `agent/loop.py:103` · `agent/proposals.py:43,115` · `agent/generation_build.py:35` · `llm/fake.py:34`
- Test: `backend/tests/test_general_words.py` · 기존 `backend/tests/agent/` · `backend/tests/tools/` · `backend/tests/llm/test_fake.py` 의 바뀐 글 기대

**Interfaces:**
- Consumes: Task 1 의 `SCOPE` · `ALLOW` · `retired_in`.
- Produces: `system.md` 의 새 줄(아래 그대로) — Task 6 의 대화 확인이 찾는다.

- [ ] **Step 1: SCOPE 를 넓힌다** — `"backend/app/agent/prompts"`, `"backend/app/tools"`, `"backend/app/agent/context.py"`, `"backend/app/agent/must_ask.py"`, `"backend/app/agent/ops.py"`, `"backend/app/agent/loop.py"`, `"backend/app/agent/proposals.py"`, `"backend/app/agent/generation_build.py"`, `"backend/app/llm/fake.py"`. ALLOW 에 더한다: `prompts/import_detect.md` · `import_read.md` · `import_cells.md` → `None`(입력 인식 — 올린 파일 판정), `tools/ui/open_window.py` → `r"옛 이름 공정률"`(입력 인식), `prompts/system.md` → `r"사용자가 「준공」"`(새 줄 — 입력 인식), `tools/points/accel_check.py` 는 없음.
- 같은 Task 에서 시험 둘을 더한다:
  - `test_guide_rules_still_hear_construction_words()` — `context._GUIDE_RULES` 의 actuals 에 「공정률」, import 에 「공정표」와 「일정표 파일」, `generation_build.START_LABELS ⊇ {"착공", "착공일", "시작일"}`, `generation_build.START_LABEL == "시작일"`. 그리고 `context.select_guides("공정률 몇 %야?", <기존 시험의 빈 UiContext>, False)` 에 "actuals", `select_guides("공정표 파일 가져와", …)` 와 `select_guides("일정표 파일 가져와", …)` 에 "import" 가 든다.
  - `test_system_prompt_tells_general_words()` — `system_prompt(...)`(기존 `tests/agent/test_system_prompt.py` 가 쓰는 부름 그대로)에 새 줄이 든다.

- [ ] **Step 2: 실패를 본다** — `PT tests/test_general_words.py` → 위 파일들의 줄이 FAIL 목록으로 나온다(이 목록이 이 Task 의 할 일 전부다).

- [ ] **Step 3: 옛 기대를 고친다** — `PT tests/agent tests/tools tests/llm` 에서 바뀔 글(용어 표 1~14 · 19 · 22 · 28 · 29 · 31 · 33 · 37)을 기대하는 줄을 새 글로. 사용자 입력 예 · 일정 자료의 「준공」(작업 이름)은 그대로.

- [ ] **Step 4: 고친다** — 용어 표대로. `system.md` 의 「말하는 법」 묶음 끝(6~7줄 근처)에 이 한 줄을 더한다:

```
- 일정 말은 분야와 상관없이 일반 말로 한다: 완료일(프로젝트 끝 날짜) · 완료 기한 · 진도율 · 일정표 · 크리티컬 패스 · 작업 분류 · 시작일. 사용자가 「준공」 · 「공정률」 · 「공정표」 · 「주공정」 · 「공종」 · 「착공」이라고 써도 알아듣고, 답은 일반 말로 한다. 작업 · 마일스톤 이름은 받은 글자 그대로 쓴다.
```

`open_window.py` 의 progress 설명은 `"progress(진도율 — 옛 이름 공정률: 계획·실적 진도율과 S-커브)"`, milestones 설명 · `MILESTONES_NOTE` 의 「공정률 창」 → 「진도율 창」. `import_schedule.py` 제목 셋은 「일정표 가져오기 — 빈 칸 확인」 · 「일정표 가져오기 — 시작 연·월 확인」 · 「일정표 가져오기 — 주 근무일 확인」이고 `guides/import.md` 의 같은 제목도 같게(guide 가 카드 제목을 글자 그대로 부른다). `import_schedule.py:418` 사실 이름 「착공일」 → 「시작일」.

- [ ] **Step 5: 지시문 길이를 적는다** — `wc -m backend/app/agent/prompts/system.md backend/app/agent/prompts/guides/*.md` 를 고치기 전 · 뒤로 견주어 커밋 글에 적는다. 예상: system.md 6271자 → 약 6400자(+약 130자, 거의 새 줄), 안내는 ±20자 안(준공 → 완료일 +1자, 주공정 → 크리티컬 패스 +3자, 공정률 → 진도율 · 공정표 → 일정표 0자). 도구 설명 84곳은 합쳐 +100자 안.

- [ ] **Step 6: 통과 확인** — `PT tests/test_general_words.py tests/test_milestone_words.py tests/agent tests/tools tests/llm` → PASS, `PTALL`, 꼴.

- [ ] **Step 7: 커밋** — 고친 파일만 `git add`. `git commit -m "feat: 에이전트 지시문·도구 글을 일반 일정 용어로(system.md +N자)"`.

---

### Task 3: 서버의 그 밖 화면 글 (sonnet)

**Files:**
- Modify: `backend/app/harness/checks.py:103` · `core/delay.py:35` · `store/visuals.py:108,124` · `programs/export/book.py:18` · `export/book_more.py:67` · `files/schedule_import.py:66,74` · `files/schedule_reading.py:47-48,54-55` · `programs/projects/service.py:32,34,39` · `outreach/site_name.py:51`(「발주처·수행사」) · `programs/contacts/csv_import.py:43`(「작업 분류」: "trade" 더함) `,66` · `programs/contacts/service.py:74` · `programs/progress/field.py:52,691` · `outreach/voice/instructions.py:76,101` · `outreach/text/instructions.py:14` · `outreach/worker.py:107` · `programs/devconsole/catalog.py:83`(설명 글만) · `devconsole/harness_milestones.py:19-20`(설명 글만) · `devconsole/harness_live.py` · `harness_fixes.py` 의 **설명 · 제목 글만** · `domains/levels.yaml:14,32`(정밀도 설명 「주요 단계와 시작·완료」 · 「작업 분류별 액티비티」 — 생성 지시에 들어가는 말)
- Test: 기존 `backend/tests/harness` · `core` · `store` · `files` · `programs/test_export_*` · `test_projects*` · `test_contacts_*` · `test_field_*` · `outreach` · `test_devconsole_*` 의 바뀐 글 기대, `backend/tests/test_general_words.py`

**Interfaces:**
- Consumes: Task 1 의 SCOPE/ALLOW.
- Produces: 엑셀 시트 이름 「진도율」 · 내보내기 대상 이름 `TARGET_LABEL["progress"] == "진도율"`(화면 내보내기 창이 서버에서 받는다 — Task 5 의 `export/testKit.ts` LABEL 이 이것과 같아야 한다).

- [ ] **Step 1: SCOPE 를 넓힌다** — 위 Files 의 파일들(파일 단위). 개발 콘솔 하네스 파일은 **설명 줄만** 보게 `LINES` 식 needle 을 쓰지 말고 ALLOW 로 자료 줄을 봐준다: `devconsole/harness_live.py` → `r"_act\(|Activity\(|Condition\(|GEN_FINISH|\"label\": \"착공일\"|ImportedRows|_file\("`(분야·시험 자료), `harness_fixes.py` → `r"IMPORT_ROWS|ImportedRows|\"label\": \"착공일\"|\(7, \"준공\""`(분야·시험 자료), `harness_milestones.py` → `r"Activity\("`(분야·시험 자료), `catalog.py` → `r"Condition\(|WbsNode\(|Activity\("`(분야·시험 자료). `outreach` 는 `outreach/harness` 폴더 → `r"공종"`(협력사를 상대로 한 AI 범위 규칙 — 상대가 쓰는 말, 사람 화면에 나오지 않는 내부 규칙), `outreach/drafting.py` → `r'"공종": _hide'`(LLM 에게 주는 자료 열쇠).
- 시험 하나 더: `test_contacts_csv_accepts_both_trade_headers()` — `csv_import.COLUMNS["공종"] == csv_import.COLUMNS["작업 분류"] == "trade"`.

- [ ] **Step 2: 실패를 본다** — `PT tests/test_general_words.py`.

- [ ] **Step 3: 옛 기대를 고친다** — 위 Test 폴더에서 바뀔 글을 기대하는 줄만. 통화 첫마디(`outreach/voice/greeting.py`)는 바뀌지 않으니 그 시험도 그대로여야 한다.

- [ ] **Step 4: 고친다** — 용어 표 1 · 2 · 5 · 11 · 19 · 22 · 31 · 33 · 36 · 37 · 39.

- [ ] **Step 5: 통과 확인** — `PT tests/test_general_words.py` 와 위 Test 폴더, `PTALL`, 꼴.

- [ ] **Step 6: 커밋** — `git commit -m "feat: 하네스·내보내기·가져오기·연락처 글을 일반 일정 용어로"`.

---

### Task 4: 보고서 — 새로 만드는 보고서만 (opus)

**Files:**
- Modify: `backend/app/programs/reports/templates_builtin.py:38-82` · `registry.py:38-101`(label · hint — `words=` 는 그대로) · `generator.py:37,57,103-109,121-133,152-156,213-243,226,365-368,417,474-477,591,602` · `numcheck.py:42` · `learner.py:107` · `learn_outline.py:53,56,59`(더하기만) · `bindings/delay_analysis.py:32,38-42,102,111` · `bindings/plan_variance.py:29-33` · `bindings/critical_path.py:11,24` · `bindings/points_table.py:33,40` · `bindings/changes_since.py:51` · `bindings/visual_tables.py`(칸 이름이 `store/visuals.py` 에서 오면 그것만 — Task 3 이 바꿨다) · `devconsole/harness_reports.py:62-63,106,121,144,210,227`(설명 · 사실 글만 — 학습 시험의 머리 「공정 현황」 · 「세부 공정」은 **올린 양식의 머리(입력)**라 그대로)
- Modify(화면 보고서 창): `frontend/src/shared/reports/bindings.ts:22-27` · `frontend/src/programs/reports/ReportsMain.tsx:67,127,202` · `ReportInspector.tsx:229` · `ReportCharts.tsx:50` · `ReportsSidebar.tsx:105`(「예: 1차 시험 완료 강조」)
- Regenerate: `frontend/src/shared/reports/__fixtures__/blocks/*.json`(`report_kit.golden` — 스위치로)
- **바뀌면 안 되는 것**: `backend/tests/fixtures/reports/old_report.*` · `frontend/src/shared/reports/__fixtures__/old_report.json` · `old_report.screen.json`
- Test: `backend/tests/programs/test_report_*.py` · `backend/tests/test_reports.py` · `frontend/src/programs/reports/*.test.tsx` · `frontend/src/shared/reports/*.test.ts`

**Interfaces:**
- Consumes: Task 3 의 `store/visuals.py` 칸 이름(「완료일 영향(근무일)」 · 「완료일」).
- Produces: 기본 양식 이름 「기본 월간 진행 보고서」 · 「기본 분기별 진행 보고서」, 새 보고서 제목 머리 「월간 진행 보고서」 · 「분기별 진행 보고서」, 등록부 이름(용어 표 20 · 24~26 · 29). 화면 `bindings.ts` FALLBACK 은 등록부 이름과 글자까지 같다.

- [ ] **Step 1: SCOPE 를 넓힌다** — `"backend/app/programs/reports"`, `"backend/app/programs/devconsole/harness_reports.py"`, `"frontend/src/programs/reports"`, `"frontend/src/shared/reports"`. ALLOW 에 더한다: `harness_reports.py` → `r"HEADINGS = |EXPECTED_SECTIONS = |agent_rows|\"reason\": \"공종별"`(학습 시험의 올린 양식 머리 — 입력 인식 시험 자료), `docx_reader.py` 는 주석뿐이라 필요 없음.
- 시험 둘을 더한다(`test_general_words.py`):
  - `test_learner_still_reads_construction_headings()` — `learn_outline.infer_binding(heading) -> (kind, binding)` 에 머리 「공종별 공정률」 → `wbs_table`, 「준공전망」 → `milestone_table`, 「공정지표」 → `kpi_summary`, 그리고 새 말 「WBS 묶음별 진도율」 → `wbs_table`, 「완료 전망」 → `milestone_table`, 「핵심 일정 지표」 → `kpi_summary`.
  - `test_builtin_templates_speak_general_words()` — `builtin_template("monthly").name == "기본 월간 진행 보고서"`, 항목 제목에 `RETIRED` 가 없다(분기도).

- [ ] **Step 2: 실패를 본다** — `PT tests/test_general_words.py`.

- [ ] **Step 3: 옛 기대를 고친다** — 만들개 시험(`test_report_<binding>.py`)의 칸 · lead 기대를 새 말로. **옛 자료 시험(`test_report_old_data.py`, 화면 `ReportBlocks.test.tsx -t '옛 보고서'`)은 손대지 않는다.**

- [ ] **Step 4: 고친다** — 용어 표 7~10 · 17 · 20~29 · 38 · 41 · 42. `generator.py:477` 은 `c in ("준공 차이", "완료일 차이")` 로(옛 양식 열 이름 인식 유지). `[공정 수치]` 표지는 `generator.py` 와 `numcheck.py:42` 를 한꺼번에. `export.py:84` 의 aria-label 은 **그대로**(옛 보고서 고정 자료).

- [ ] **Step 5: 새 블록 고정 자료를 일부러 다시 쓴다**

```bash
cd backend && CHRONOS_WRITE_GOLDEN=1 .venv/bin/python -m pytest tests/programs -q -k report --basetemp=<scratchpad>/pt ; rm -rf <scratchpad>/pt   # 쓰고 일부러 실패한다
cd backend && .venv/bin/python -m pytest tests/programs -q -k report --basetemp=<scratchpad>/pt ; rm -rf <scratchpad>/pt   # 스위치 없이 PASS
git -C /Users/janghosohn/projects/chronos-reports diff --stat -- frontend/src/shared/reports/__fixtures__ backend/tests/fixtures
```

기대: `blocks/*.json` 만 바뀌고 diff 는 용어 표의 낱말뿐. `old_report.*` · `old_report.screen.json` 이 목록에 있으면 **멈추고** 그 글을 되돌린다(그리는 때 넣는 글이 옛 보고서에 들어간 것 — ALLOW 에 「옛 보고서 고정 자료」로 올린다).

- [ ] **Step 6: 통과 확인** — `PT tests/test_general_words.py tests/programs -k report` · `PT tests/test_reports.py` · `VT src/programs/reports src/shared/reports`(스위치 없이) · `PTALL` · 꼴.

- [ ] **Step 7: 커밋** — `git commit -m "feat: 보고서 기본 양식·블록 글을 일반 일정 용어로(옛 보고서는 그대로)"`.

---

### Task 5: 화면 (sonnet)

**Files:**
- OS · 이름: `frontend/src/programs/progress/index.ts:8`(+ `aliases: ['공정률']`) · `frontend/src/os/registry.ts`(`ProgramManifest` 에 `aliases?: string[]` — 「찾기에서 이 이름으로도 찾는다(옛 이름)」 주석) · `os/SearchPalette.tsx:58`(맞추기 글 = `${p.name} ${(p.aliases ?? []).join(' ')}`) · `os/MobileShell.tsx:29` · `os/tabletRailStore.ts:36` · `os/customIcons.ts:85` · `os/attention.ts:30` · `os/ContextTabs.tsx:101`
- 진도율 창: `programs/progress/Progress.tsx:16` · `KpiRow.tsx:11-14,58-69` · `ProgressTab.tsx:62,99,207,319,423,453,482` · `SCurveCard.tsx:15` · `exportSheet.tsx:41` · `widgetLayout.ts:16-19` · `milestones/WidgetHead.tsx:45` · `DelayTop.tsx:33` · `FieldHub.tsx:283-284,293,562,608,615,625,844` · `HumanRead.tsx:76` · `shared/progress/CurveSvg.tsx:63` · `shared/schedule/ScheduleFrame.tsx:95` · `programs/export/pdf/OtherPages.tsx:74`
- 카드 · 창: `programs/chat/labels.ts:16` · `chat/cards/AccelCheckCard.tsx:52,62,78,103,105` · `ActualCard.tsx:27` · `DelayImpactCard.tsx:58` · `ScenarioCard.tsx:19` · `ShortenCard.tsx:26,65` · `ScheduleFileCard.tsx:139` · `approvals/apvApi.ts:82` · `approvals/format.ts:20,45,55` · `approvals/ApprovalList.tsx:26` · `compare/SummaryTable.tsx:103,109` · `compare/WhatIfDialog.tsx:33`(「예: 시험 장비를 2대로 하면?」) · `conditions/PreviewBar.tsx:17` · `conditions/Conditions.tsx:14` · `cpm/CpmSummary.tsx:55` · `delays/DelayDetail.tsx:38` · `delays/DelayTable.tsx:29` · `delays/KpiBar.tsx:10,20,45,58` · `explorer/VersionPanel.tsx:75` · `points/PointDetail.tsx:88-89` · `settings/model.ts:164` · `devconsole/PointsConfigPanel.tsx:15` · `devconsole/healthChecks.ts:48,155` · `shared/toolLabels.ts:7,9,36` · `contacts/CompanyForm.tsx:68` · `contacts/CsvImport.tsx:202` · `contacts/PersonLinks.tsx:40` · `contacts/PersonForm.tsx:292`(「예: 품질 팀장」) · `shared/outreach/BatchSendDialog.tsx:85,178,188,193` · `programs/projects/Projects.tsx:186` · 자료함 축 이름 표시(`library/FacetBar.tsx` · `library/FileDetail.tsx` — `libraryApi.ts` 에 `AXIS_LABEL: Record<AxisName, string> = { 종류: '종류', 공종: '작업 분류', 현장: '현장', 시기: '시기', 출처: '출처' }` 를 두고 이름을 보일 때만 쓴다, 열쇠는 그대로)
- e2e: `frontend/e2e/bundle2.spec.ts:86-90` · `mobile.spec.ts:27` · `points.spec.ts:80,306-307,319` · `demo.spec.ts:85,99`(화면 글 기대만 — 사용자 요청 글 · CSV 머리 「공종」 · 대본 답 글은 입력이라 그대로)
- Test: 위 파일 옆 `*.test.tsx` · `testKit.ts`(`export/testKit.ts:28` LABEL 「진도율」 — Task 3 의 서버 값과 같게) · `backend/tests/test_general_words.py`

**Interfaces:**
- Consumes: Task 3 의 `TARGET_LABEL["progress"] == "진도율"`, Task 4 의 보고서 이름.
- Produces: `ProgramManifest.aliases?: string[]`. Dock · 창 이름 「진도율」(발표 페이지 목록의 근거).

- [ ] **Step 1: SCOPE 를 넓힌다** — `"frontend/src/os"`, `"frontend/src/programs/progress"`, `"frontend/src/programs/chat"`, `"frontend/src/programs/approvals"`, `"frontend/src/programs/compare"`, `"frontend/src/programs/conditions"`, `"frontend/src/programs/cpm"`, `"frontend/src/programs/delays"`, `"frontend/src/programs/explorer"`, `"frontend/src/programs/points"`, `"frontend/src/programs/settings"`, `"frontend/src/programs/devconsole"`, `"frontend/src/programs/contacts"`, `"frontend/src/programs/projects"`, `"frontend/src/programs/library"`, `"frontend/src/programs/export"`, `"frontend/src/shared"`. ALLOW 에 더한다: `programs/progress/index.ts` → `r"aliases: \['공정률'\]"`(입력 인식), `assets` 는 SCOPE 밖.
- vitest 하나 더: `SearchPalette.test.tsx` 에 「찾기에 '공정률'을 치면 '진도율' 프로그램이 나온다」(`getByRole('option', { name: /진도율/ })` 꼴 — 그 파일의 기존 찾기 시험과 같은 부름).

- [ ] **Step 2: 실패를 본다** — `PT tests/test_general_words.py`(화면 줄들) · `VT src/os/SearchPalette.test.tsx`(새 시험 FAIL).

- [ ] **Step 3: 옛 기대를 고친다** — `VTALL` 에서 화면에 보이는 글을 기대하는 `getByText` · `getByRole({ name })` · `toHaveTextContent` 줄만 새 글로. 시험 제목(it 의 한국어 설명)은 그대로 둬도 된다. 서버 자료를 흉내 낸 `testKit` 의 **자료 값**(작업 이름 「준공」, `deadline_label: '준공 기한'` 같은 입력)은 그대로 — 단 `export/testKit.ts:28` 의 대상 이름은 서버 값을 흉내 내므로 「진도율」.

- [ ] **Step 4: 고친다** — 용어 표 1~6 · 9 · 12 · 13 · 16~19 · 22 · 29~32 · 36 · 39 · 43.

- [ ] **Step 5: e2e 기대를 고친다** — 위 e2e 줄(돌리기는 Task 6).

- [ ] **Step 6: 통과 확인** — `PT tests/test_general_words.py tests/test_milestone_words.py` · `VTALL` · `npm run typecheck` · `npx eslint src` · `python3 scripts/check_lines.py .`.

- [ ] **Step 7: 커밋** — `git commit -m "feat: 화면 글을 일반 일정 용어로 — 공정률 창은 「진도율」(찾기 별칭 공정률)"`.

---

### Task 6: 마무리 — 나무 전체 지킴 · 업데이트 내역 · 확인 (opus)

**Files:**
- Modify: `backend/tests/test_general_words.py`(나무 전체 시험 · 업데이트 내역 시험 · ALLOW 마무리)
- Modify: `deploy/updates.jsonl`(새 줄 하나)
- 남은 한두 줄의 글(나무 전체 시험이 찾은 것)

**Interfaces:**
- Consumes: Task 1~5 전부.
- Produces: controller 가 발표 세션에 보낼 「바뀐 이름 목록」(Step 7).

- [ ] **Step 1: 나무 전체 시험을 쓴다** — `test_no_retired_words_anywhere()`: `backend/app` 과 `frontend/src` 의 `SUFFIXES` 파일 전부를 훑는다. 뺄 것: `backend/app/web` · `backend/app/seed` · `backend/app/outreach/scenarios`(개발 콘솔 시나리오 자료) · `frontend/src/assets` · 시험 파일 · `__fixtures__` · `testKit*`/`*Kit.ts`. 파일마다 `ALLOW` 를 적용. 업데이트 내역 시험 `test_new_update_notes_are_general()`: `deploy/updates.jsonl` 에서 `at >= "2026-12-04"` 인 줄의 title · notice · added · fixed · safety 에 `RETIRED` 가 없다.

- [ ] **Step 2: 돌려서 남은 줄을 가른다** — `PT tests/test_general_words.py` 의 실패 줄마다 하나로 정한다: (가) 나가는 글 → 용어 표대로 고친다(이 Task 에서), (나) 입력 인식 · 저장 열쇠 · 분야·시험 자료 · 옛 보고서 고정 자료 → ALLOW 에 까닭 주석과 함께. **나가는 글을 ALLOW 에 넣지 않는다.** 확인: ALLOW 의 모든 줄에 까닭 주석이 있다.

- [ ] **Step 3: 업데이트 내역 한 줄** — `deploy/updates.jsonl` 끝에 `{"at": "2026-12-04T…+09:00", "commit": "<이 Task 의 앞 커밋>", "title": "일정 용어를 일반 말로 — 진도율 · 완료일 · 일정표", "notice": "모든 분야의 화면 · 에이전트 답 · 새 보고서가 일반 일정 말을 씁니다(진도율 · 완료일 · 완료 기한 · 일정표 · 크리티컬 패스 · 작업 분류). 「공정률」 · 「준공」처럼 써도 알아듣고, 찾기에 「공정률」을 치면 진도율 창이 나옵니다. 이미 만든 보고서와 저장한 양식의 글은 그대로입니다.", "added": [], "fixed": [], "safety": []}`(줄 모양은 앞 줄과 같게, 다른 칸이 있으면 따른다).

- [ ] **Step 4: 전체 시험** — `PTALL` · `VTALL` · 꼴 · `python3 scripts/check_lines.py .` → Task 1 Step 1 의 예외 말고 실패 0. 옛 보고서 시험(`PT tests/programs/test_report_old_data.py` · `VT src/programs/reports/ReportBlocks.test.tsx -t '옛 보고서'`)을 **스위치 없이** 따로 한 번 더. `git diff 3b7248c -- backend/tests/fixtures/reports frontend/src/shared/reports/__fixtures__/old_report.json frontend/src/shared/reports/__fixtures__/old_report.screen.json` → 빈 출력.

- [ ] **Step 5: 화면 확인(격리 사본 8218 · 5608, `CHRONOS_FAKE_LLM=1`)** — controller 가 화면 묶음을 빌드한 뒤. 크기 **1920×1080(FHD)** 과 **iPad 1180×820 · 820×1180**. 스크린샷을 `~/reports/chronos_일반용어_20261204/` 에 남긴다. 볼 것(이름이 바뀐 곳 전부, 넘침 · 잘림 · 가로 스크롤 없음):
  1. Dock 「진도율」 · 창 제목 「진도율 — {일정}」 · KPI 「계획 진도율 / 실적 진도율」 · 「완료일」 카드 · 상태 띠 「완료일 +n일」 · 「완료 기한까지 여유」 · 위젯 이름 셋. 모바일 · 태블릿의 탭 · 레일 「진도율」.
  2. 찾기에 「공정률」 → 진도율 창.
  3. 승인함: 태그 「완료일」 + 「지연 반영안 (n건)」.
  4. 비교판 요약 표 「완료일」 · 「완료일 반영」. 지연 기록 「책임별 완료일 영향」 · 칸 「완료일 영향」. 관리 포인트 상세 「완료일에 반영됩니다」.
  5. 보고서: 새 월간 보고서 하나 만들기 → 제목 「… 월간 진행 보고서」, 항목 「진행 요약」 · 「핵심 일정 지표」 · 「WBS 묶음별 진도율 현황」 · 「월간 진도율 S-커브」 · ⑥ 칸 「완료일 영향(근무일)」 · ③/⑧ 「크리티컬 패스」. 옛 보고서 하나를 열어 옛 글 그대로인지. 고르개(연결 자료 23가지) 이름.
  6. 내보내기: 진도율 PDF(제목 「{일정} — 진도율」) · 엑셀(시트 「진도율」) · 보고서 PDF · Word(새 보고서 — LibreOffice `/opt/homebrew/bin/soffice --headless --convert-to pdf` 로 열리는지).
  7. 가짜 LLM 대화: 지연 기록 → 카드 「완료일 영향」 · 가짜 답 「완료일 영향은 카드와 지연 기록 창에서…」, 일정표 파일 하나 올림 → 카드 「일정표 파일」 · 도구 줄 「일정표 가져오기」, 당김 효과 → 「완료일 반영 n일 중 m일」.
  8. 개발 콘솔: 하네스 설명(「프로젝트 완료 기한(finish_by)…」) · 도구 목록 이름(「크리티컬 패스(CPM) 계산」 · 「진도율 조회」).
  9. e2e: `cd frontend && npx playwright test e2e/bundle2.spec.ts e2e/mobile.spec.ts e2e/points.spec.ts e2e/demo.spec.ts`(격리 사본 설정으로) → PASS.

- [ ] **Step 6: 발표 페이지가 부르는 이름 확인** — 아래 이름이 화면에 **글자 그대로** 있는지 격리 사본에서 `getByRole`/`getByText` 로 하나씩 본다: 「지연 기록」 · 「비교판」 · 「승인함」 · 「간트차트」 · 「워크플로우」 · 「보고서」 · 「에이전트 대화」 · 「초안 검토」 · 「펼치기」 · 「비교판에서 보기」 · 「이 안을 반영 (승인함으로)」 · 「보내기」 · 「승인하고 반영」 · 「+ 새 대화」 · 「내보내기…」 · 「지연 반영안」 · 「아이디」 · 「비밀번호」 · 「들어가기」(바뀌지 않음), 「진도율」(Dock · 창 제목, 옛 「공정률」은 없다).

- [ ] **Step 7: 발표 세션에 보낼 목록을 쓴다** — 보고(커밋하지 않음)로 controller 에게: 위 「발표 페이지가 글로 부르는 이름」 표 그대로 + Step 6 의 확인 결과. 바뀌는 것은 「공정률」 → 「진도율」(Dock · 창 제목 「진도율 — {일정}」 · 모바일 탭 · KPI 두 칸), 「준공일」 → 「완료일」(승인함 태그), 「준공 반영」 → 「완료일 반영」, 「책임별 준공 영향」 → 「책임별 완료일 영향」, 「공정표 파일」 → 「일정표 파일」뿐이고 나머지는 바이트 그대로.

- [ ] **Step 8: 커밋** — `git add backend/tests/test_general_words.py deploy/updates.jsonl <남은 고친 파일>` · `git commit -m "test: 나무 전체 일반 용어 지킴 · 업데이트 내역"`.

---

## 크기

- 글 바꾸는 줄: 서버 약 170줄(에이전트 · 도구 70 · 보고서 60 · 그 밖 40), 화면 약 120줄, 새 코드 약 25줄(별칭 · 축 이름 표 · 시험 도우미). 시험 기대 고침: 서버 약 150~250줄, 화면 약 120~180줄(「공정률」이 든 시험 줄이 화면 129 · 서버 91개지만 상당수는 시험 제목 · 입력 자료라 그대로), e2e 약 12줄. 새 시험 파일 약 180줄. 코드 줄 끝 주석(지킴 시험이 본다) 약 30줄 — 대부분 Task 6 의 나무 전체 시험이 찾는 `schemas.py` · `store/tables.py` 류.
- 시간(에이전트 기준, 차례대로): Task 1 40분 · Task 2 60분 · Task 3 50분 · Task 4 80분 · Task 5 100분 · Task 6 60분(+화면 빌드 · 스크린샷) ≈ **6.5시간**. 12-04 배포에 맞추려면 오전에 1~3, 오후에 4~6.
- 가장 큰 위험은 Task 4(고정 자료)와 Task 5(시험 기대가 많다). 결선 전에 시간이 모자라면 Task 3 의 개발 콘솔 · 외부 연락 역할 줄을 뒤로 미뤄도 시연 화면은 다 바뀐다 — 그때 Task 6 의 나무 전체 시험은 그 파일들을 ALLOW 가 아니라 **SCOPE 밖**으로 두고 남은 일로 적는다.

## PM 에게 확인할 것(답이 오기 전에는 추천대로 진행)

1. **「공정률」 → 「진도율」 또는 「진척률」** — 추천 **진도율**: 제품이 이미 작업 하나의 %를 「진도율」로 쓴다(현장 점검 · 사진 판독). 진척률을 고르면 Dock · 창 제목 · KPI · 보고서 이름이 모두 「진척률」이 되고 작업 % 말과 둘이 된다. 발표 페이지가 Dock 을 이 글로 부른다.
2. **「준공」 → 「완료일」 또는 「프로젝트 완료일」** — 추천 **완료일**: 칸 · 배지 · 카드에 짧고, 작업의 끝은 「종료」라 헷갈리지 않는다. CPM 창은 이미 「프로젝트 완료 편차」를 쓴다(그대로 둔다).
3. **생산 분야의 「납기」 · 「착수」 · 활동 「공정」** — 추천 **그대로**: 건설 말이 아니고 생산 사용자가 쓰는 말이다. 장치는 남겨 두므로 나중에 「완료 기한」으로 바꾸는 것은 묶음 파일 한 줄이다.
4. **「현장」(현장 점검 · 현장 관리자 · 현장 사진)** — 추천 **그대로**: 제조 · 연구에서도 쓰는 말이고 「현장 관리자」는 계정 등급 이름이다. 「현장」이 일정 · 프로젝트를 뜻하던 세 곳만 바꾼다.
