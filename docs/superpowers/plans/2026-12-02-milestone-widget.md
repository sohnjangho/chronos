# 마일스톤 추적 위젯 Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** 「마일스톤」 창의 기능을 공정률 창의 위젯 「마일스톤 추적」 하나로 옮기고(기한 대비 · Plan 대비를 한 표에 나란히), 화면 · PDF · 엑셀 · 에이전트 도구 · 안내의 말을 일정 관리 실무 용어 하나로 맞추며, 옛 이름(`milestones` 창 · `schedule?tab=milestones`)으로 열던 길이 모두 공정률 창을 열게 한다.

**Architecture:** 서버의 한 함수 `programs.milestones.service.read` 는 그대로 두고 칸 여섯(`deadline` · `deadline_delta(_text)` · `plan_delta(_text)` · `deadline_label`)만 더한다 — 차이 글도 서버가 만든다. 화면에만 있는 글은 `shared/milestones/format.ts` 한 곳에 모아 위젯 · 「지연 분석」 판 · PDF 가 가져다 쓴다. 창의 본문(한 문장 · 차트 · 표 · 판)은 먼저 제자리에서 너비별 꼴 다섯을 배우고, 그다음 `programs/progress/milestones/` 로 옮겨 위젯 카드가 감싼다(프로그램끼리 import 금지라 옮김과 창 없애기는 한 Task). 옛 이름은 `os/registry.ts` 의 `resolveProgram` 한 곳에서 `progress` + `show=milestones` 로 푼다.

**Tech Stack:** FastAPI · SQLAlchemy/SQLite · pydantic v2 · openpyxl · pytest / React 19 · TypeScript · zustand · vitest · Playwright(스크린샷). 새 의존성 · 새 표 · 마이그레이션 없음.

**Spec:** `docs/superpowers/specs/2026-12-02-milestone-widget-design.md`(권위 — 끝의 「부록」이 본문보다 앞선다). 실행하는 사람은 이 계획과 함께 읽는다. 11절의 다섯 선택은 모두 설계 추천대로 확정됐다(PM 2026-12-02). 화면의 본보기는 `~/reports/chronos_공정률_약속위젯_시안_20261201/shots/시안B_*.png` 와 `용어_제안.md` 8절의 글 목업(읽기만) — 시안과 설계가 다르면 설계를 따른다(꼴 다섯 · 알림 띠 없음 · 「새」 표시 없음). 앞선 설계 `docs/superpowers/specs/2026-12-01-milestone-view-design.md` 의 규칙과 `.superpowers/sdd/2026-12-01-milestone-view/progress.md` 의 `Ruling:` 은 그대로다. 꼴의 본보기는 `docs/superpowers/plans/2026-12-01-milestone-view.md`.

**이 계획에 없는 것:** 배치 이름 붙여 저장 · 「회의용 보기」 · 공정률 API 의 `milestones` 값과 보고서 표 · 초안 검토/생성 쪽의 「못 박기」 · 응답 칸 이름 바꾸기(`promise` · `tight` · `keeping`) · 저장된 조건 글/지난 대화/지난 업데이트 내역 고쳐 쓰기 · `HumanRead.tsx` 의 「까닭」과 `ScheduleFrame.tsx` 의 「기록된 지연」 · 실서버 배포(PM 이 배포마다 승인).

## Global Constraints

- 브랜치는 **지금 체크아웃된 것**(계획 작성 때 `fix/upload-hardening`). 다른 에이전트가 같은 브랜치에서 커밋한다 — 커밋은 **자기 경로만** `git add <경로>`, `git commit --amend` · stash · reset · `checkout --` · restore · clean · 푸시 금지. 작업 트리의 `docs/contest/assets/…` 는 남의 것이다.
- 계산은 코드, 판단은 LLM: 기한 · 예측 · 차이 일수 · 상태 · 한 문장 · 사유 · 「지연 분석」은 모두 코드가 만든다. 이 길 어디에서도 LLM 을 부르지 않는다. 사유는 자료의 사실(반영된 지연 사건 · Plan 대비 일수)만 — 원인을 짐작하지 않는다.
- 한 함수: 화면 · PDF · 엑셀 · 도구는 `service.read` 의 결과만 쓴다. 화면 · 책 · 도구에서 일수 · 상태 · 차이 글을 다시 만들지 않는다. 화면은 `kind` 를 보고 「—」를 고르지 않는다 — 서버가 준 `None` 을 「—」로 그린다.
- **사용자의 단추 없이는 저장하거나 내보내지 않는다.** 위젯은 읽기 전용이다. 사용자의 위젯 배치를 바꾸는 것은 사용자의 편집과 「열어 줘」(`ui.open_window` 의 `milestones`)뿐 — 도구 `milestones.read` 가 창을 비출 때는 꺼진 위젯을 켜지 않는다.
- 설계가 못 박은 값: 꼴 경계(위젯 안쪽 px) **1,200 · 860 · 580 · 360**(가는 R-42 로 1,180 — 구현자가 ±40 안에서 옮길 수 있다 — 옮기면 `shape.ts` 상수와 그 시험을 함께) · 판 경계 **1,400 · 700** · 「전체」가 아닌 너비의 위젯 높이 **440px** · 「전체」 최소 **560px** · 표 몸통 최소 **240px** · 띠 높이 **54px** · 판 옆 표 **300px**(판은 390px 이상) · 여유 부족 = 기한까지 여유 **7근무일** 이하 · 많을 때 = **11개** 이상 · 사유 글 **60자**.
- 응답 칸 이름은 바꾸지 않는다. `promise` · `delta` = **상태를 정한 견주는 날과 그 차이**(기한이 있으면 기한, 없으면 Plan — 차트의 ◇ · 상태 · 「지연 분석」이 쓴다), 표의 칸은 새 칸 `deadline*` · `plan*` 을 쓴다.
- 위젯 id 는 `milestone` 그대로(저장된 배치가 손대지 않고 넘어간다). 내보내기 대상 id `milestones` · 도구 이름 `milestones.read` · API 주소 `GET /api/schedules/{id}/milestones` · 시트 이름 「마일스톤」 · 「요약」 · 파일 이름 조각 「마일스톤」은 그대로.
- `show` 는 창 배치 기억에 넣지 않는다(`layoutMemory.KEEP.progress` · 서버 `ui_state` 의 `ParamKey` 에 더하지 않는다).
- 상태는 글 + 모양 + 색을 늘 함께(색만으로 말하지 않는다): ▲ 지연 전망 · ◐ 여유 부족 · ● 기한 내/계획 내 · ✓ 완료 · ○ Plan 없음. 두 기준도 모양과 글이 함께: 「◇ 기한 대비」 · 「─ Plan 대비」.
- 화면 검수 네 가지: 1920×1080 에서 넘침 · 잘림 · 가로 스크롤 없음 / 긴 목록은 묶음 + 찾기 / 기계 출력은 묶어 보기 / FHD 스크린샷이 증거.
- 저장소는 공개다 — 비밀 값 · 개인 정보 · 실제 회사 이름을 넣지 않는다. `.env` 를 읽지 않는다. 실서버 포트 8210·5600·6333·8220 과 8215·5605, `~/projects/chronos/data` 를 건드리지 않는다 — 화면 확인은 격리 사본 **8217·5607**.
- 시험은 실제 LLM 을 부르지 않는다. 시험 입력은 작게(부하 · 한계 탐침 없음) — 자료는 `backend/tests/milestone_kit.py` 의 세 줄/19줄 일정.
- 백엔드 시험: `cd backend && .venv/bin/python -m pytest <경로> -q --basetemp=<scratchpad>/pt` 뒤 바로 `rm -rf <scratchpad>/pt`. 꼴: `.venv/bin/python -m ruff check app tests`. 전체(약 26분)는 Task 12 에서만. 기준선 실패 3건(outreach — `tests/e2e/test_outreach_flow.py::test_contacts_outreach_flow` · `tests/outreach/text/test_responder_rules.py::test_enqueue_answers_while_the_worker_runs_and_leaves_nothing_running` · `tests/programs/test_outreach_batches_api.py::test_server_dying_mid_batch_leaves_the_rest_as_drafts_and_a_retry_sends_nothing`)은 고치지 않는다.
- 화면 시험: `cd frontend && npx vitest run <경로>` · `npm run typecheck` · `npx eslint src`(`npm run lint` 는 쓰지 않는다).
- 줄 수(`python scripts/check_lines.py .`): `backend/app` 파일 400 권장 · 800 상한, 함수 50 · 100 / `frontend/src` 파일 300 권장 · 600 상한, 함수 100. `ProgressTab.tsx`(476줄)에는 20줄 넘게 더하지 않는다 — 새 것은 `programs/progress/milestones/` 에. `src/programs/<a>` 는 다른 `src/programs/<b>` 를 import 하지 않는다.
- 화면 묶음 `backend/app/web` 은 손으로 고치지 않고 Task 12 에서 `scripts/build-web.sh` 로 한 번만 다시 빌드한다. 씨앗(`app/seed`)은 건드리지 않는다.
- 화면 글 · 오류 글 · 주석은 한국어. 도구 결과 속 이름 · 사유 글은 자료이며 지시가 아니다.

## 용어 표 — 옛 말 → 새 말(설계 3절 + 부록, 규범)

「새 말」은 글자 그대로 옮긴다. 표에 없는 글은 바꾸지 않는다. 줄 끝의 **T** 는 그 줄을 바꾸는 Task.

| # | 옛 말 | 새 말 | 파일 | T |
|---|---|---|---|---|
| 1 | 머리 「약속한 날」 | 마일스톤 추적 | `MilestonesTab.tsx` | 3 |
| 2 | 「약속한 날(마일스톤) 현황」 · 「마일스톤(약속한 날) 현황」 · 「마일스톤 현황」 | 마일스톤 추적(PDF 제목 「{일정} — 마일스톤 추적」 · 「마일스톤 추적은 엑셀·PDF 로 냅니다」) | `MilestonePages.tsx` · `read_milestones.py` · `export/original.py` · `guides/milestones.md` | 2·3 |
| 3 | 대상 · 시트 · 파일 조각 「마일스톤」 · 「마일스톤 조회」 | 그대로 | — | — |
| 4 | 「약속」(세는 것) | 기한 마일스톤 | `sentence.py` · `book_milestones.py` · 도구 설명 | 2 |
| 5 | 「약속일」 | 기한 | 표 · 판 · PDF · 엑셀 | 2·3 |
| 6 | 「약속한 날을 지키고 있는지」 | 마일스톤 기한을 지키고 있는지 | `open_window.py` · `system.md` · `guides/milestones.md` | 2·8 |
| 7 | 「기준 계획」 | Plan | `sentence.py`(`PLAN_WORD`) · `promises.py` · `why.py` · `WhyBody.tsx` · 표 · PDF · 엑셀 | 2·3 |
| 8 | 칸 「약속 대비」 | 기한 대비(묶음 머리 「◇ 기한 대비」) | 표 · `MilestonePages.tsx` · `book_milestones.py` | 2·3·5 |
| 9 | (없음) | Plan 대비(묶음 머리 「─ Plan 대비」) | 표 · PDF · 엑셀 · 도구 | 5·9·10 |
| 10 | 「약속 종류」 · 「약속 종류로 거르기」 | 기한 종류 · 기한 종류로 거르기 | 표 · PDF · 엑셀 | 2·3 |
| 11 | `finish_by` 「준공 기한」(고정) | 분야의 `deadline_label`(건설 「준공 기한」 · 생산 「납기」 · 그 밖 「완료 기한」) | `promises.py` | 2 |
| 12 | `milestone_by` 「기한 조건」 | 마일스톤 기한 | `promises.py` | 2 |
| 13 | `start_on` 「시작 못 박기」 | 시작 지정일 | `promises.py` | 2 |
| 14 | `plan` 「기준 계획」(칩) | Plan | `promises.py` | 2 |
| 15 | 칸 「지금 예상·실적」 | 실적·예측 | 표 · PDF · 엑셀 | 2·3 |
| 16 | 날짜 뒤 「실적」 | 그대로 | — | — |
| 17 | 「+3일 늦음」 · 「7일 일찍」 · 「그날」 | 「+3일 초과」 · 「여유 7일」 · 「당일」 · 기한 없는 줄 「—」 | 서버 `deadline_delta_text` | 1·3 |
| 18 | (없음) Plan 대비 값 | 「+3일 지연」 · 「2일 앞섬」 · 「0일」 · Plan 없으면 「—」 | 서버 `plan_delta_text` | 1·5 |
| 19 | 묶음 안 칸 「약속일」 · 「약속 대비」 · 「기준 계획」 | 「기한」 · 「차이」 / 「Plan」 · 「차이」 | `format.ts` | 5 |
| 20 | 칸 「남은 날」 | 잔여일(엑셀 「잔여일(달력일)」), 값 꼴 그대로 | 표 · PDF · 엑셀 | 2·3 |
| 21 | 「크리티컬」 · 「조건 위반」 | 그대로 + 풀이 「크리티컬 패스 위의 마일스톤 — 늦으면 전체 완료도 늦어집니다」 | `format.ts` | 3 |
| 22 | 칸 「까닭」 | 사유 | 표 · PDF · 엑셀 | 2·3 |
| 23 | ▲ 「늦을 전망 · n일」 | ▲ 지연 전망 · n일 | `rows.py` | 2 |
| 24 | ◐ 「빠듯함 · 여유 n일」 | ◐ 여유 부족 · n일 | `rows.py` | 2 |
| 25 | ● 「지킬 전망」 | ● 기한 내(기한 줄) · ● 계획 내(기한 없는 줄) | `rows.py` | 2 |
| 26 | ✓ 「끝남 · 약속대로」 · 「끝남 · 계획대로」 · 「끝남 · n일 늦게」 · 「끝남 · n일 일찍」 · 「끝남」 | ✓ 완료 · 기한 당일 · 완료 · Plan 대로 · 완료 · n일 지연 · 완료 · n일 앞섬 · 완료 | `rows.py` · `format.ts`(`DONE_HEAD` = 「완료 · 」) | 2·3 |
| 27 | ○ 「예정」 | ○ Plan 없음 | `rows.py` | 2 |
| 28 | 칩 「모두 · ▲ 늦을 전망 · ◐ 빠듯함 · ● 지킬 전망 · ✓ 끝남」 | 모두 · ▲ 지연 전망 · ◐ 여유 부족 · ● 기한·계획 내 · ✓ 완료. 칩의 수 = 고른 범위의 **표의 모든 줄**(「모두」면 Plan 줄도 — 서버 `counts`, R-46) | `tableState.ts` → `format.ts` | 3 |
| 29 | 묶음 머리 「n개 · 늦을 전망 a · 빠듯함 b」 | n개 · 지연 전망 a · 여유 부족 b | `tableState.ts` → `format.ts` | 3 |
| 30 | PDF 상태 범례 | ▲ 지연 전망 · ◐ 여유 부족(기한까지 여유 7근무일 이하) · ● 기한·계획 내 · ✓ 완료 — 기한 = 날짜 조건의 날, 없으면 Plan 과 비교 | `MilestonePages.tsx` → `format.ts` | 3 |
| 31 | 「남은 약속 {n}개 중 {m}개 지킬 전망」 | 남은 기한 마일스톤 {n}개 중 {m}개 기한 내 전망 | `sentence.py` | 2 |
| 32 | 「남은 약속 {n}개 모두 지킬 전망 · 빠듯함 {k}개」 | 남은 기한 마일스톤 {n}개 모두 기한 내 전망 · 여유 부족 {k}개 | `sentence.py` | 2 |
| 33 | 「약속 {n}개를 모두 마쳤습니다 · {k}개는 늦게 끝남」 | 기한 마일스톤 {n}개 모두 완료 · {k}개는 기한 초과 완료 | `sentence.py` | 2 |
| 34 | 「약속한 날(기한 조건)이 없습니다 — 마일스톤 {n}개를 기준 계획과 견줍니다」 | 기한이 걸린 마일스톤이 없습니다 — 마일스톤 {n}개를 Plan 과 비교합니다 | `sentence.py` | 2 |
| 35 | 「▲ {이름}{이/가} 약속({날짜})보다 {d}일 늦을 전망 — {까닭} · 외 {k}개」 | ▲ {이름}: 기한({날짜})보다 {d}일 지연 전망 — {사유} · 외 {k}개(기한이 하나도 없으면 「Plan({날짜})보다」). `josa()` 는 지운다 | `sentence.py` | 2 |
| 36 | 「…— 기간 0 인 작업이 마일스톤입니다」 | 이 일정에는 마일스톤이 없습니다 — 기간이 0인 액티비티가 마일스톤입니다 | `sentence.py` | 2 |
| 37 | 「기초 공사 3일 지연 — 비로 타설 중지」 | 기초 공사 3일 지연(비로 타설 중지) | `why.py` | 2 |
| 38 | 「○○ 종료가 기준 계획보다 n일 늦음」 | ○○ 종료가 Plan 보다 n일 늦음 | `why.py` | 2 |
| 39 | 「약속한 날에 끝남(3/5)」 · 「약속보다 n일 늦게/일찍 끝남(…)」 | 기한 당일 완료(3/5) · 기한보다 n일 늦게 완료(…) · 기한보다 n일 앞서 완료(…) | `why.py` | 2 |
| 40 | 「계획한 날에 끝남(…)」 · 「계획보다 n일 늦게/일찍 끝남(…)」 · 「끝남(…)」 | Plan 대로 완료(…) · Plan 보다 n일 늦게/앞서 완료(…) · 완료(…) | `why.py` | 2 |
| 41 | 판 이름(aria) 「왜」 | 지연 분석 | `WhyPanel.tsx` | 3 |
| 42 | 「왜 늦을 전망인가 — {이름}」 | 지연 분석 — {이름} | `WhyPanel.tsx` → `format.ts` | 3 |
| 43 | 「왜 빠듯한가 — {이름}」 | 여유 부족 분석 — {이름}(그 밖은 이름만) | 위와 같다 | 3 |
| 44 | PDF 상자 「▲ {이름} — 왜 늦을 전망인가 / 빠듯한가」 | ▲ {이름} — 지연 분석 · ◐ {이름} — 여유 부족 분석 | `MilestonePages.tsx` | 3 |
| 45 | 「약속 3/22 → 예상 3/24(+2일 늦음) · 기준 계획 3/19」 | 기한 3/22 → 예측 3/24(+2일 초과) · Plan 3/19. 기한 없는 줄 「Plan 3/5 → 예측 3/10(+3일 지연)」. 끝난 줄은 「예측」 자리에 「실적」 | `WhyBody.tsx`(괄호 속은 서버 차이 글) | 3 |
| 46 | 「기준 계획이 약속일보다 n일 늦게 잡혀 있습니다」 | Plan 이 기한보다 n일 늦게 잡혀 있습니다 | `why.py` | 2 |
| 47 | 소제목 「이 날짜에 이르는 작업」 | 선행 작업 경로 | `WhyBody.tsx` | 3 |
| 48 | 사슬 밑글 「◇ 약속 3/22 · ◆ 예상 3/24」 | ◇ 기한 3/22 · ◆ 예측 3/24(기한 없는 줄 「◇ Plan …」) | `WhyBody.tsx` | 3 |
| 49 | 소제목 「밀린 까닭(지연 기록)」 | 반영된 지연 사건 | `WhyBody.tsx` | 3 |
| 50 | 지연 표 머리 「작업 · 일수 · 까닭 · 날짜」 | 대상 액티비티 · 일수 · 사건(원인) · 발생 | `WhyBody.tsx` | 3 |
| 51 | 「아직 일정에 반영하지 않은 지연 n건(…)」 | 열린 지연 사건 n건(…) — 예측에 아직 반영 안 됨 | `WhyBody.tsx` | 3 |
| 52 | 「기록된 지연이 없습니다」 | 반영된 지연 사건이 없습니다 | `WhyBody.tsx` → `format.ts` · `why.py` · `guides/milestones.md` | 2·3 |
| 53 | 「한 줄 흐름 — 2027년 3월 ~ 4월」 · 「한 줄 흐름 — 묶음마다 한 줄(19개)」 | 마일스톤 차트 — 2027년 3월 ~ 4월 · 마일스톤 차트 — 묶음마다 한 줄(19개). 좁은 꼴 「마일스톤 차트」 + 「◆를 누르면 지연 분석」 | `MilestonesTab.tsx` → `format.ts` | 3·6 |
| 54 | 세로선 「오늘(기준일) 3/3」 | Data Date 3/3 | `FlowSvg.tsx` | 3 |
| 55 | 범례 「◇ 약속일(없으면 기준 계획)」 | ◇ 기한(없으면 Plan) | `FlowSvg.tsx` · `MilestonePages.tsx`(범례 폭) | 3 |
| 56 | 범례 「◆ 지금 예상일(끝났으면 실적)」 | ◆ 예측(완료는 실적) | 위와 같다 | 3 |
| 57 | 범례 「━ 약속보다 늦음」 · 「┅ 약속까지 여유」 | ━ 기한 초과 · ┅ 기한까지 여유(짧은 꼴 「◇ 기한 ◆ 예측 ━ 기한 초과 ┅ 여유」) | 위와 같다 | 3·6 |
| 58 | 차트 이름표 둘째 줄 끝 조각(「2일 늦음」 · 「그날」 · 「여유 7일」) | 표의 차이 글과 같은 서버 글(기한 줄은 기한 대비, 기한 없는 줄은 Plan 대비) | `format.ts`(`subLabel`) | 3 |
| 59 | 「조건으로 약속한 것만 \| 모두」 | 기한 있는 것만 \| 모두(좁은 꼴 「기한만 \| 모두」) | `MilestoneTable.tsx` | 3·5 |
| 60 | 「약속일 = 날짜 조건이 있으면 그 날, 없으면 기준 계획」 | 기한 = 날짜 조건의 날, 없으면 Plan 과 비교 | `format.ts` | 3 |
| 61 | 「미리 보기 중입니다 — 이 창은 저장된 일정을 보입니다」 | 미리 보기 중입니다 — 이 위젯은 저장된 일정을 보입니다 | `MilestonesTab.tsx` | 7 |
| 62 | (없음) 「Plan」 묶음 머리 풀이 | Plan = 승인된 기준 일정(계획 변경을 승인할 때마다 다시 고정) | `format.ts` | 5 |
| 63 | 엑셀 「마일스톤」 칸 10 | 상태 · 마일스톤 · 기한 종류 · 기한 · 실적·예측 · 기한 대비(근무일) · 잔여일(달력일) · Plan · Plan 대비(근무일) · 크리티컬 · 사유(11칸) | `book_milestones.py` | 2(글)·10(칸) |
| 64 | 「요약」 이름표 「한 문장 · 위험 · 약속 · 남은 약속 · 지킬 전망 · 늦을 전망 · 빠듯함 · 끝남」 | 요약 문장 · 주요 위험 · 기한 마일스톤 · 남은 기한 마일스톤 · 기한 내 전망 · 지연 전망(기한 마일스톤) · 여유 부족(기한 마일스톤) · 완료(기한 마일스톤). 기한이 하나도 없으면 「Plan 마일스톤 · 남은 Plan 마일스톤 · 계획 내 전망 · 지연 전망(Plan 마일스톤) · 여유 부족(Plan 마일스톤) · 완료(Plan 마일스톤)」. 이 수는 **기한 마일스톤만** 센 서버 `summary` — 화면 칩(28번, 표의 모든 줄)과 다른 수라 이름표에 센 범위를 붙인다(R-46) | `book_milestones.py` | 2 |
| 65 | PDF 칸 10 | 화면 가 꼴과 같은 11칸 · 묶음 머리 둘 | `MilestonePages.tsx` | 3(글)·9(칸) |
| 66 | 옵션 「계획 마일스톤도 넣기」 | 기한 없는 마일스톤(Plan 비교)도 넣기 | `export/StepOptions.tsx` | 3 |
| 67 | 옵션 「끝난 것 넣기」 · 「왜 상자 넣기」 | 완료한 것 넣기 · 지연 분석 상자 넣기 | `StepOptions.tsx` | 3 |
| 68 | 도구 설명 | 지금 일정의 마일스톤 추적 — 기한 마일스톤 가운데 몇 개가 기한 내 전망인지, 지연 전망·여유 부족인 것과 그 사유(반영된 지연 사건·Plan 대비)를 읽는다. | `read_milestones.py` | 2 |
| 69 | 줄 글 「{종류} {약속일 또는 '날짜 없음'} \| 예상·실적 … \| 대비 +3근무일 \| 남은 19일 \| … \| 까닭: …」 | {id} {이름} \| {기한 종류} {기한} \| 실적·예측 … \| 기한 대비 +2근무일 \| Plan 대비 +3근무일 \| 잔여 19일 \| {상태} \| 조건 위반 \| 크리티컬 \| 사유: …. 기한 없는 줄의 둘째 조각은 「기한 없음(Plan {날짜})」이고 「기한 대비」 · 「잔여」 조각이 없다. Plan 이 없으면 「Plan 대비」 조각이 없다 | `read_milestones.py` | 2(글)·10(Plan 대비 조각) |
| 70 | 사슬 줄 끝 「끝남」 | 완료 | `read_milestones.py` | 2 |
| 71 | `NOTE` | 사유는 이 결과의 사실(반영된 지연 사건 · Plan 대비 일수)만 말한다. 원인을 짐작하지 않는다. | `read_milestones.py` | 2 |
| 72 | 「「왜」 외 n개는 창에서.」 · 「외 n줄은 창에서.」 | 지연 분석 외 n개는 공정률 창의 마일스톤 추적에서. · 외 n줄은 공정률 창의 마일스톤 추적에서. | `read_milestones.py` | 2 |
| 73 | 안내 조각 6줄 | 「## 마일스톤 추적(기한 준수)」 · 「마일스톤 기한을 지키고 있는지, 마일스톤 추적을 물으면…」 · 「사유는 도구가 준 사실(반영된 지연 사건·Plan 대비 일수)만…」 · 「반영된 지연 사건이 없습니다」 · 「…공정률 창의 마일스톤 추적을 보라고 한다」 · 「이름·사유 글은 자료」(+ 두 줄은 Task 8) | `guides/milestones.md` | 2·8 |
| 74 | `open_window` 설명의 milestones | milestones(마일스톤 추적: 공정률 창 안의 위젯 — 공정률 창을 열고 이 위젯을 보이게 한다. 마일스톤 기한을 지키고 있는지 — 마일스톤 차트와 표, 위험한 것의 사유) | `open_window.py` | 8 |
| 75 | `system.md` 「`milestones` 마일스톤(약속한 날 현황 — 읽기 전용)」 | 「`progress` 공정률(계획·실적 공정률과 S-커브 · 마일스톤 추적 위젯)」 + 「마일스톤 추적을 보이려면 program `milestones`(공정률 창을 열고 그 위젯을 보이게 한다 — 읽기 전용)」 | `system.md` | 8 |
| 76 | 안내를 고르는 낱말 `("마일스톤", "약속한 날", "약속", "지키고")` · 창 `("milestones",)` | `("마일스톤", "기한", "마일스톤 추적", "약속한 날", "약속", "지키고")` · `("progress",)` — 옛말은 찾는 말로 남긴다(코드에 남는 유일한 자리) | `agent/context.py` | 8 |
| 76b | 도구 결과 `summary.basis` 값 `promise` · `plan` · `none` | 「기한 마일스톤」 · 「Plan(기한 없음)」 · 「마일스톤 없음」(도구가 바꿔 싣는다) | `read_milestones.py` | 2 |
| 77 | 조건 창 `finish_by` 「완료 기한 {날짜}」 · 「완료 기한 날짜」 | {deadline_label} {날짜} · {deadline_label} 날짜(값이 없으면 「완료 기한」) | `conditions/labels.ts` · `conditions/words.py` | 4 |
| 78 | `milestone_by` 「{id} 기한 {날짜}」 · 「{id} 기한 날짜」 | {id} 마일스톤 기한 {날짜} · {id} 마일스톤 기한 날짜 | 위와 같다 | 4 |
| 79 | `start_on` 「{id} 시작 못 박기 {날짜}」 | {id} 시작 지정일 {날짜} | 위와 같다 | 4 |
| 80 | 「{id} 시작이 못 박은 날보다 n일 늦습니다.」 | {id} 시작이 시작 지정일보다 n일 늦습니다. | `harness/checks.py` | 4 |
| 81 | 스케줄표 상태 「선행 -2일」 · 거르기 「선행」 · 「지연 +4일」 | 앞섬 2일 · 앞섬 · 지연 4일(부호를 뗀다 — 부록 3) | `shared/schedule/format.ts` | 4 |
| 82 | 스케줄표·간트 엑셀 상태 「선행 -2일」 · 「지연 +3일」 | 앞섬 2일 · 지연 3일 | `export/book_gantt.py` | 4 |
| 83 | KPI 「· 준공 여유 n일」 | · {deadline_label}까지 여유 n일 | `progress/KpiRow.tsx` | 4 |
| 84 | KPI 「기한 넘김 n일」 | 기한 초과 n일 | `KpiRow.tsx` | 4 |
| 85 | H-MS-01 제목 · 설명 · 예시 글 · 실행 글 「기한 조건」 | 제목 「기한이 없는 날짜는 기한 마일스톤으로 세지 않고, 사유는 자료의 사실만」 · 설명 「공정률 창의 마일스톤 추적·PDF·엑셀·에이전트 도구는… 날짜 조건(준공 기한·마일스톤 기한·시작 지정일)이 걸린 마일스톤만 기한 마일스톤으로 세고, 나머지는 「Plan」과 비교한다. 사유는 반영된 지연 사건과 Plan 대비 일수뿐…」 · 예시 글 값은 새 서버 글 · 「마일스톤 기한」. 열쇠 이름(`promises` · `plan_rows`)과 판정은 그대로 | `devconsole/harness_milestones.py` | 2 |
| 86 | 지난 업데이트 내역의 옛 글 | 고치지 않는다 | — | — |
| 부록5 | 접근 이름 「마일스톤 흐름」 · 「마일스톤 흐름(묶음마다 한 줄)」 · 「흐름 기간」 | 마일스톤 차트 · 마일스톤 차트(묶음마다 한 줄) · 차트 기간. 설정의 「Plan (기준 계획)」은 그대로 | `FlowSvg.tsx` · `MilestonesTab.tsx` | 3 |

- 그대로 두는 글: 「마일스톤 n개」 · 「일정 v2」 · 「마일스톤을 읽는 중…」 · 「마일스톤을 읽을 수 없습니다.」 · 「맞는 마일스톤이 없습니다」 · 「이름·묶음으로 찾기」 · 「모두 펼치기」 · 「모두 접기」 · 「전체 기간 | 앞으로 3달」 · 「지난 기간」 · 「묶음 없음」 · 「선행 작업이 없습니다」 · 「간트에서 보기」 · 「넣을 마일스톤이 없습니다」 · 스케줄표의 **칸 이름** 「선행」.
- 쓰지 않는 말: 「계약 기한」 · 「기준선」 · 「목표일」 · 「남은 기한 n개」.

### 남은 옛 말을 잡는 시험(부록 1의 범위 그대로)

`backend/tests/test_milestone_words.py`(Task 2 가 만들고, 용어 Task 마다 자기 파일을 `SCOPE` 에 더한다 — 더하면 실패, 고치면 통과). 끝 모습:

```python
OLD = r"약속|지킬 전망|늦을 전망|빠듯|기준 계획|남은 날|까닭|못 박|일찍|끝남|그날|예상일|지금 예상|한 줄 흐름|오늘\(기준일\)|이르는 작업|기록된 지연|반영하지 않은|마일스톤 흐름|흐름 기간|마일스톤 현황|마일스톤 창"
SCOPE = [  # 파일 통째(폴더는 그 아래 *.py·*.ts·*.tsx·*.css·*.md, 시험 파일 *.test.* 과 __fixtures__ 는 뺀다)
    "backend/app/programs/milestones", "backend/app/tools/data/read_milestones.py", "backend/app/programs/export/book_milestones.py",
    "backend/app/programs/devconsole/harness_milestones.py", "backend/app/agent/prompts/guides/milestones.md",
    "backend/app/programs/conditions/words.py",                                   # Task 2 · 4
    "frontend/src/shared/milestones", "frontend/src/programs/export/pdf/MilestonePages.tsx", "frontend/src/programs/conditions/labels.ts",
    "frontend/src/programs/progress/milestones", "frontend/src/programs/progress/KpiRow.tsx",   # Task 3~7(Task 7 전에는 frontend/src/programs/milestones)
]
LINES = {  # 그 파일에서 needle 이 든 줄만 본다(다른 기능의 말이 같은 파일에 있다)
    "backend/app/tools/ui/open_window.py": "milestones(", "backend/app/agent/prompts/system.md": "milestones",
    "frontend/src/programs/export/StepOptions.tsx": "ms",   # msPlan · msDone · msWhy 줄
    "frontend/src/shared/schedule/format.ts": "early", "backend/app/programs/export/book_gantt.py": "early",   # 이 둘은 OLD 에 「선행」을 더해 본다
}
def old_words(path: Path, needle: str | None = None, extra: str = "") -> list[tuple[int, str]]
#   .py 는 docstring 과 주석(#)을 빼고, 그 밖은 주석만 있는 줄(//, *, /*, {/*)을 뺀다. 코드 줄 끝의 주석은 본다(새 말로 고친다)
@pytest.mark.skipif(not FRONTEND.is_dir(), reason="frontend 폴더가 없다(Docker backend 컨테이너)")
@pytest.mark.parametrize("target", [*SCOPE, *LINES])
def test_no_old_words_on_milestone_surfaces(target): assert old_words_in(target) == []
def test_the_only_old_words_left_are_search_keywords():       # Task 8
    assert _GUIDE_RULES 의 milestones 줄 낱말 == ("마일스톤", "기한", "마일스톤 추적", "약속한 날", "약속", "지키고")
```

- 범위 밖(시험이 훑지 않는다): `programs/progress` 의 `HumanRead.tsx`(사진 판독의 「까닭」) · `shared/schedule/ScheduleFrame.tsx`(「기록된 지연」) · 초안 검토 · 생성 · 연락 · 알림.

## Review Focus

1. **저장된 배치에서 이 위젯이 1/3 · 숨김이던 사용자** → 자리 · 너비 · 숨김이 한 줄도 바뀌지 않고, 1/3(FHD 기본 창에서 안쪽 약 430px)은 라 꼴(띠 + 4칸)로 넘침 없이 보인다. 숨김이면 마일스톤 API 를 부르지 않는다 → Task 7(`test_saved_layout_survives` · `test_hidden_widget_does_not_read`).
2. **기한이 하나도 없는 일정 · 기한 없는 줄** → 「기한」 · 「차이」 · 「잔여일」이 「—」이고 Plan 날짜가 「기한」 칸에 적히지 않으며, 「기한 초과」로 세지 않는다. 한 문장은 「Plan(…)보다」로 말하고 엑셀 「요약」은 「Plan 마일스톤」이다 → Task 1(`test_rows_without_a_deadline`) · Task 2(`test_no_deadline_basis_says_plan`) · Task 3 · Task 5.
3. **생산 일정(분야 `manufacturing`) · 분야 묶음이 없는 일정** → 종류 이름 · 조건 창 · KPI 가 「납기」 · 「완료 기한」이고 한 문장의 「기한」은 그대로 「기한」이다. `deadline_label` 이 빈 글이어도 「완료 기한」으로 떨어진다 → Task 2(`test_kind_label_follows_the_domain`) · Task 4(`test_condition_text_uses_the_domain_word`).
4. **옛 이름으로 여는 모든 길**(지난 대화의 `open_window(milestones)` · `schedule?tab=milestones` · 저장된 창 배치 · 저장된 Dock 차례 · 태블릿/스마트폰 배치 · 작업 흐름 이름표) → 오류 창 · 빈 창 없이 공정률 창이 열리거나 조용히 첫 화면이 된다. 같은 요청이 다시 와도 다시 보이고, 현장 모바일 점검 보기였으면 대시보드로 돌아온다 → Task 7 · Task 8(별칭마다 시험 하나).
5. **위젯을 좁힌 채 고르기**(1/4 에서 차트가 없고, 700px 아래에서 판이 표를 대신하고, 보드를 스크롤한 상태에서 차트의 ◆를 누름) → 보드(`.pg-scroll`)는 움직이지 않고 표 몸통만 스크롤하며, 판을 여닫아도 위젯 높이가 그대로다. 이름 · 사유가 아주 길어도(80자) 말줄임이고 가로 스크롤이 없다 → Task 6(`test_pick_scrolls_only_the_table_box` · `test_panel_replaces_the_table_below_700`) · Task 11.
6. **위젯을 보는 사이 일정이 새 버전이 되거나 지연이 반영된다 · 마일스톤 읽기만 실패한다** → 위젯이 다시 읽고(공정률 단위 주/월을 바꿀 때는 다시 읽지 않는다), 실패하면 카드 안에 서버 글만 뜨고 다른 위젯은 그대로다 → Task 7(`test_rereads_on_version_and_delays_not_on_unit` · `test_error_stays_inside_the_card`).

---

## 파일 구조

| 파일 | 맡는 일 |
|---|---|
| `backend/app/programs/milestones/rows.py` · `promises.py` · `sentence.py` · `why.py` · `schemas.py` · `service.py` | 새 칸 · 차이 글 · 새 말(계산 규칙은 그대로) |
| `backend/app/store/view.py` | `deadline_label_of(domain)` — 분야의 기한 낱말을 밖에서 부르게 |
| `backend/app/programs/export/book_milestones.py` · `book_gantt.py` · `original.py` | 엑셀 글 · 11칸 · 스케줄 상태 글 |
| `backend/app/tools/data/read_milestones.py` · `tools/ui/open_window.py` · `agent/prompts/system.md` · `guides/milestones.md` · `agent/context.py` | 도구 글 · 별칭 · 안내 |
| `backend/app/programs/conditions/words.py` · `changes.py` · `service.py` · `schemas.py`, `harness/checks.py`, `programs/devconsole/harness_milestones.py` | 조건 종류 이름 · 위반 글 · 하네스 글 |
| `backend/tests/test_milestone_words.py`(새) · `tests/programs/test_milestone_fixtures.py`(새) | 남은 옛 말 잡기 · 화면 시험 자료가 서버 응답 그대로인지(다시 만들기 겸함) |
| `frontend/src/shared/milestones/format.ts` · `milestonesApi.ts` · `flow.ts` · `FlowSvg.tsx` · `WhyBody.tsx` · `milestones.css` · `__fixtures__/*.json` | 화면 글 한 곳 · 타입 · 띠 꼴 · 판 본문 — 위젯과 PDF 가 함께 쓴다 |
| `frontend/src/programs/progress/milestones/`(새 폴더 — Task 5·6 은 옛 폴더에서 만들고 Task 7 이 옮긴다): `MilestoneWidget.tsx` · `MilestoneTable.tsx` · `WhyPanel.tsx` · `tableState.ts` · `shape.ts` · `tableScroll.ts` · `useShowWidget.ts` · `milestone-widget.css` | 위젯 카드 · 표 · 판 · 거르기 상태 · 꼴 고르기 · 표 몸통 스크롤 · 「보이게」 한 번 |
| `frontend/src/programs/progress/ProgressTab.tsx` · `Progress.tsx` · `widgetLayout.ts` · `KpiRow.tsx` · `progress.css` | 위젯 끼우기 · `show` 인자 · 기본 배치 · KPI 글 |
| `frontend/src/programs/milestones/`(지움) · `programs/progress/MilestoneTable.tsx`(지움) · `programs/index.ts` | 창과 옛 Plan 표 없애기 |
| `frontend/src/os/registry.ts` · `windowStore.ts` · `layoutMemory.ts` · `agentView.ts` · `tokens.css` · `os.css` | 별칭 · 일정 따라가기 · 창 배치 기억 · 도구가 비추는 창 · 타일 색 |
| `frontend/src/programs/export/pdf/MilestonePages.tsx` · `TablePages.tsx` · `StepOptions.tsx` · `export.css` | PDF 글 · 11칸 · 묶음 머리 |
| `frontend/src/programs/conditions/labels.ts` · `Conditions.tsx` · `PreviewBar.tsx` · `ConditionItem.tsx` · `condApi.ts`, `shared/schedule/format.ts` | 조건 창 · 스케줄표의 말 |

---

### Task 1: 서버 칸 — 기한 · 기한 대비 · Plan 대비 · 분야의 기한 낱말 `[opus]`

더하기만 한다. 옛 글 · 옛 칸은 그대로라 화면은 바뀌지 않는다.

**Files:**
- Modify: `backend/app/programs/milestones/rows.py` · `schemas.py` · `service.py`
- Test: `backend/tests/programs/test_milestone_rows.py` · `test_milestones_api.py`

**Interfaces:**
- Consumes: `app.programs.progress.service.forecast_delta(cal, b, base) -> int | None` · `read_schedule` 이 돌려준 `view["display"]["deadline_label"]`.
- Produces (`rows.py`):

```python
@dataclass(frozen=True)
class Line:                      # 칸 하나 더함(끝에)
    plan_delta: int | None       # forecast_delta(cal, bar, bar.plan_finish) — 공정률 API milestones[].delta 와 같은 값
def deadline_delta_text(delta: int | None) -> str | None   # 「+{n}일 초과」 · 「여유 {n}일」 · 「당일」 · None
def plan_delta_text(delta: int | None) -> str | None       # 「+{n}일 지연」 · 「{n}일 앞섬」 · 「0일」 · None
```

- Produces (`schemas.py` — `RowOut` 에 `deadline: date | None` · `deadline_delta: int | None` · `deadline_delta_text: str | None` · `plan_delta: int | None` · `plan_delta_text: str | None`, `MilestonesOut` 에 `deadline_label: str`). 주석에 `promise`·`delta`(상태를 정한 견주는 날과 그 차이)와 새 칸의 구별을 적는다.
  - 기한 줄(`kind != "plan"`): `deadline` = `promise` · `deadline_delta` = `delta`(시작 지정일 줄은 지금처럼 다음 근무일과 견준 값, `deadline` 은 조건의 날짜 그대로 — Ruling B-I2). 기한 없는 줄: 셋 다 `None`.

- [ ] **Step 1: 실패하는 시험** — 자료 `kit.late`(M1 기한 없음 · M2 마일스톤 기한 3/22 → 3/24 · M3 준공 기한 4/9 → 3/31, Plan 은 각각 3/5 · 3/19 · 3/26).

```python
@pytest.mark.parametrize(("d", "text"), [(3, "+3일 초과"), (-7, "여유 7일"), (0, "당일"), (None, None)])
def test_deadline_delta_text(d, text): assert deadline_delta_text(d) == text
@pytest.mark.parametrize(("d", "text"), [(3, "+3일 지연"), (-2, "2일 앞섬"), (0, "0일"), (None, None)])
def test_plan_delta_text(d, text): assert plan_delta_text(d) == text
def test_rows_without_a_deadline(client, session, admin):        # Review Focus 2
    r = rows(client, kit.late(session))
    assert [r["M1"][k] for k in ("deadline", "deadline_delta", "deadline_delta_text")] == [None, None, None]
    assert (r["M1"]["plan_delta"], r["M1"]["plan_delta_text"]) == (3, "+3일 지연")
    assert (r["M2"]["deadline"], r["M2"]["deadline_delta"], r["M2"]["deadline_delta_text"]) == ("2027-03-22", 2, "+2일 초과")
    assert (r["M3"]["deadline_delta_text"], r["M3"]["plan_delta_text"]) == ("여유 7일", "+3일 지연")
def test_plan_delta_matches_the_progress_window(client, session, admin):
    # 같은 일정의 GET …/progress 의 milestones[].delta 와 id 마다 같다(test_rows_match_the_progress_window 와 같은 꼴)
def test_deadline_label_is_the_schedule_views_word(client, session, admin):
    # 응답의 deadline_label == GET /api/schedules/{id} 의 display.deadline_label
def test_start_on_keeps_the_condition_date_as_deadline(client, session, admin):
    # test_start_on_a_saturday_counts_from_the_next_workday 의 자료: deadline 은 토요일 그대로, deadline_delta == delta
```

- [ ] **Step 2:** `pytest tests/programs/test_milestone_rows.py tests/programs/test_milestones_api.py -q` → FAIL(`deadline_delta_text` 없음 · 응답에 칸 없음)
- [ ] **Step 3: 구현** — 위 시그니처. `line()` 이 `plan_delta` 를 채우고 `service.read` 가 줄에 다섯 칸, 맨 위에 `deadline_label` 을 싣는다.
- [ ] **Step 4:** 같은 명령 → PASS. `tests/programs/test_export_milestones.py tests/tools/test_read_milestones.py` 도 PASS(옛 칸 그대로).
- [ ] **Step 5: Commit** — `git add backend/app/programs/milestones backend/tests/programs/test_milestone_rows.py backend/tests/programs/test_milestones_api.py && git commit -m "feat(milestones): 응답에 기한 · 기한 대비 · Plan 대비 칸과 차이 글, 분야의 기한 낱말"`

---

### Task 2: 서버 글 — 마일스톤 계산 · 엑셀 · 도구 · 안내 · 하네스 `[opus]`

용어 표 4·7·10~15·20·22~27·31~40·46·52·63(글)·64·68~73·76b·85 와 `days_left` 의 뜻. 칸 구조(엑셀 11칸 · 도구의 Plan 대비 조각)는 Task 10.

**Files:**
- Modify: `backend/app/programs/milestones/promises.py` · `rows.py` · `sentence.py` · `why.py` · `service.py` · `schemas.py`(주석) · `__init__.py`(주석), `backend/app/programs/export/book_milestones.py` · `original.py:68`, `backend/app/tools/data/read_milestones.py`, `backend/app/agent/prompts/guides/milestones.md`, `backend/app/programs/devconsole/harness_milestones.py`
- Create: `backend/tests/test_milestone_words.py`
- Test: `backend/tests/programs/test_milestone_rows.py` · `test_milestone_why.py` · `test_milestones_api.py` · `test_export_milestones.py` · `test_export_original_api.py` · `test_devconsole_harness.py`, `backend/tests/tools/test_read_milestones.py`, `backend/tests/agent/test_system_prompt.py`(안내 글), `backend/tests/milestone_kit.py`(`_TEXT` 의 조건 글)

**Interfaces:**
- Consumes: Task 1 의 `RowOut.deadline` · `deadline_delta` · `MilestonesOut.deadline_label`.
- Produces:

```python
# promises.py — KIND_LABEL(고정 표)을 지우고
def kind_label(kind: PromiseKind, deadline_label: str) -> str   # finish_by → deadline_label or "완료 기한" · "마일스톤 기한" · "시작 지정일" · "Plan"
# sentence.py
PLAN_WORD = "Plan"        # josa() 는 지운다
# why.py
NO_DELAYS = "반영된 지연 사건이 없습니다"; PLAN_LATE = "Plan 이 기한보다 {}일 늦게 잡혀 있습니다"
# read_milestones.py
BASIS_TEXT = {"promise": "기한 마일스톤", "plan": "Plan(기한 없음)", "none": "마일스톤 없음"}   # summary["basis"] 에 이 글을 싣는다
# book_milestones.py — 10칸 그대로, 글만
MILESTONE_HEAD = ("상태", "마일스톤", "기한 종류", "기한", "실적·예측", "기한 대비(근무일)", "잔여일(달력일)", "Plan", "크리티컬", "사유")
```

  - `rows.line`: `days_left` 는 기한 없는 줄에서 `None`(Plan 까지의 날수를 주지 않는다).
  - 엑셀 줄: 「기한」 = `day(r.deadline)` · 「기한 대비(근무일)」 = `number(r.deadline_delta)` — 기한 없는 줄은 빈칸.
  - 한 문장의 「기한」은 분야와 상관없이 「기한」. `deadline_label` 은 종류 이름에만 쓴다.

- [ ] **Step 1: 실패하는 시험** — 옛 글을 견주던 단언을 새 글로 고치고 아래를 더한다. `test_milestone_words.py` 는 위 「남은 옛 말을 잡는 시험」 꼴로 만들되 `SCOPE` 는 이 Task 의 백엔드 다섯 줄만.

```python
@pytest.mark.parametrize(("promise", "now", "done", "kind", "text"), [
    (D(3, 22), D(3, 24), None, "milestone_by", "지연 전망 · 2일"), (D(4, 9), D(3, 31), None, "finish_by", "여유 부족 · 7일"),
    (D(4, 12), D(3, 31), None, "finish_by", "기한 내"), (D(3, 31), D(3, 31), None, "plan", "계획 내"),
    (D(3, 5), D(3, 5), D(3, 5), "milestone_by", "완료 · 기한 당일"), (D(3, 5), D(3, 5), D(3, 5), "plan", "완료 · Plan 대로"),
    (D(3, 5), D(3, 10), D(3, 10), "plan", "완료 · 3일 지연"), (D(3, 10), D(3, 5), D(3, 5), "milestone_by", "완료 · 3일 앞섬"),
    (None, D(3, 5), D(3, 5), "plan", "완료"), (None, D(3, 5), None, "plan", "Plan 없음")])
def test_status_text(...): ...
def test_days_left_is_none_without_a_deadline(): ...               # 기한 없는 줄 None · 기한 줄은 달력일 그대로
@pytest.mark.parametrize(("label", "want"), [("준공 기한", "준공 기한"), ("납기", "납기"), ("", "완료 기한")])
def test_kind_label_follows_the_domain(label, want):                # Review Focus 3
    assert kind_label("finish_by", label) == want
    assert [kind_label(k, label) for k in ("milestone_by", "start_on", "plan")] == ["마일스톤 기한", "시작 지정일", "Plan"]
def test_summary_sentences():                                       # 지금 시험을 새 꼴로
    # 「남은 기한 마일스톤 2개 중 1개 기한 내 전망」 · 「남은 기한 마일스톤 2개 모두 기한 내 전망 · 여유 부족 1개」
    # 「기한 마일스톤 2개 모두 완료 · 1개는 기한 초과 완료」 · EMPTY == 「이 일정에는 마일스톤이 없습니다 — 기간이 0인 액티비티가 마일스톤입니다」
def test_late_schedule(...):                                        # kit.late + 반영 지연(A 3일 「비로 타설 중지」)
    assert s["detail"] == "▲ 골조 완료: 기한(3월 22일)보다 2일 지연 전망 — 기초 공사 3일 지연(비로 타설 중지) · 외 1개"
def test_no_deadline_basis_says_plan(...):                          # Review Focus 2 — 조건 없는 일정
    assert s["headline"] == "기한이 걸린 마일스톤이 없습니다 — 마일스톤 3개를 Plan 과 비교합니다" and "Plan(" in s["detail"]
def test_done_reasons(): ...   # 「기한 당일 완료(3/5)」 · 「기한보다 2일 늦게 완료(3/9)」 · 「기한보다 2일 앞서 완료(3/3)」 · 「Plan 대로 완료(3/5)」 · 「완료(3/5)」
def test_plan_gap_reason(): ...  # 「골조 공사 종료가 Plan 보다 3일 늦음」 · plan_note 「Plan 이 기한보다 2일 늦게 잡혀 있습니다」
# test_export_milestones.py
def test_sheet_head_and_blank_deadline_cells(...):   # 머리 == MILESTONE_HEAD, M1 줄의 「기한」 · 「기한 대비(근무일)」 · 「잔여일(달력일)」 칸 값 None
def test_summary_labels(...):                        # 「요약 문장 · 주요 위험 · 기한 마일스톤 · 남은 기한 마일스톤 · 기한 내 전망 · 지연 전망 · 여유 부족 · 완료」, 조건 없는 일정은 「Plan 마일스톤 · 남은 Plan 마일스톤 · 계획 내 전망」
# test_read_milestones.py
def test_row_lines(...):
    assert rows[0] == "M2 골조 완료 | 마일스톤 기한 2027-03-22 | 실적·예측 2027-03-24 | 기한 대비 +2근무일 | 잔여 19일 | 지연 전망 · 2일 | 조건 위반 | 크리티컬 | 사유: 기초 공사 3일 지연(비로 타설 중지)"
    assert "기한 없음(Plan 2027-03-05)" in line("M1") and "기한 대비" not in line("M1") and "잔여" not in line("M1")
    assert out["summary"]["basis"] == "기한 마일스톤" and out["note"].startswith("사유는 이 결과의 사실(반영된 지연 사건 · Plan 대비 일수)만")
def test_cut_notes_point_at_the_widget(...):  # 「지연 분석 외 1개는 공정률 창의 마일스톤 추적에서.」 · 「외 3줄은 공정률 창의 마일스톤 추적에서.」
# test_devconsole_harness.py — H-MS-01: held 그대로 True, title·description 은 용어 표 85, feedback["headline"] 은 새 서버 글
```

  (`rows[0]` 의 「크리티컬」 · 「잔여 19일」은 지금 시험이 견주는 값을 그대로 쓴다 — 조각의 이름과 차례만 이 계획이 정한다.)

- [ ] **Step 2:** `pytest tests/programs/test_milestone_rows.py tests/programs/test_milestone_why.py tests/programs/test_milestones_api.py tests/programs/test_export_milestones.py tests/programs/test_export_original_api.py tests/programs/test_devconsole_harness.py tests/tools/test_read_milestones.py tests/agent/test_system_prompt.py tests/test_milestone_words.py -q` → FAIL(옛 글)
- [ ] **Step 3: 구현** — 용어 표의 해당 줄을 글자 그대로. `service.read` 는 `kind_label(l.promise.kind, view["display"]["deadline_label"])` 을 쓴다. 도구의 `_row_line` 은 `deadline` · `deadline_delta` · `days_left` 로 조각을 만든다(Plan 대비 조각은 아직 없다). 안내 조각은 6줄 모두 새 말(「…공정률 창의 마일스톤 추적을 보라고 한다」). 줄 끝 주석 · docstring 의 옛 말도 이 파일들에서는 새 말로 고친다(「못 박」이 든 주석은 그대로 둬도 된다 — 시험이 주석 줄을 빼고 본다).
- [ ] **Step 4:** 같은 명령 → PASS · `ruff check app tests` 깨끗.
- [ ] **Step 5: Commit** — `git commit -m "feat(milestones): 서버 글을 실무 용어로 — 상태 · 한 문장 · 사유 · 엑셀 · 도구 · 안내 · 하네스"`(자기 경로만 add)

---

### Task 3: 화면 글 — 한 곳에 모으고 새 말로(창 · 판 · 차트 · PDF · 내보내기 옵션) `[opus]`

용어 표 1·2·5·8·10·15·17·20~22·26(`DONE_HEAD`)·28~30·41~45·47~60·65(글)·66·67·부록5. 표는 아직 10칸이다 — 「기한」 칸이 새 칸 `deadline` 을, 「기한 대비」 칸이 `deadline_delta_text` 를 그린다.

**Files:**
- Create: `backend/tests/programs/test_milestone_fixtures.py`
- Modify: `frontend/src/shared/milestones/__fixtures__/late.json` · `many.json` · `quiet.json` · `none.json`(다시 만든다) · `milestonesApi.ts` · `format.ts` · `flow.ts`(주석) · `FlowSvg.tsx` · `WhyBody.tsx` · `milestones.css`(주석) · `testKit.ts`(주석), `frontend/src/programs/milestones/MilestonesTab.tsx` · `MilestoneTable.tsx` · `tableState.ts` · `WhyPanel.tsx` · `index.ts`(주석) · `milestones-tab.css`(주석), `frontend/src/programs/export/pdf/MilestonePages.tsx` · `export/StepOptions.tsx:198-200` · `export/testKit.ts`(`WHY.milestonesOnly`), `backend/tests/test_milestone_words.py`(`SCOPE` · `LINES` 에 화면 줄 더함)
- Test: `frontend/src/shared/milestones/*.test.ts(x)` · `programs/milestones/*.test.ts(x)` · `programs/export/pdf/MilestonePages.test.tsx` · `recheck.test.tsx` · `programs/export/Export.test.tsx` · `OriginalPreview.test.tsx`

**Interfaces:**
- Consumes: Task 1·2 의 응답(새 칸 · 새 글).
- Produces (`milestonesApi.ts`): `MilestoneRow` 에 `deadline: string | null` · `deadline_delta: number | null` · `deadline_delta_text: string | null` · `plan_delta: number | null` · `plan_delta_text: string | null`, `MilestonesData` 에 `deadline_label: string`.
- Produces (`format.ts` — 화면에만 있는 글은 모두 여기, `deltaText` · `PROMISE_DAY_NOTE` 는 지운다):

```ts
export const TITLE = '마일스톤 추적';
export const DEADLINE_NOTE = '기한 = 날짜 조건의 날, 없으면 Plan 과 비교';
export const COL = { status: '상태', name: '마일스톤', kind: '기한 종류', forecast: '실적·예측', deadline: '기한', deadlineDelta: '기한 대비',
  plan: 'Plan', left: '잔여일', critical: '크리티컬', reason: '사유' } as const;
export const CRITICAL_TIP = '크리티컬 패스 위의 마일스톤 — 늦으면 전체 완료도 늦어집니다';
export const CHIP: Record<'all' | 'late' | 'tight' | 'ok' | 'done', string>;   // 모두 · ▲ 지연 전망 · ◐ 여유 부족 · ● 기한·계획 내 · ✓ 완료
export const SCOPE = { label: '기한 종류로 거르기', only: '기한 있는 것만', all: '모두' } as const;
export const LEGEND = ['기한(없으면 Plan)', '예측(완료는 실적)', '기한 초과', '기한까지 여유'] as const;   // FlowSvg Legend 와 PDF 범례 폭이 쓴다
export const STATUS_LEGEND: string;                 // 용어 표 30
export const NO_DELAYS = '반영된 지연 사건이 없습니다';   // WhyBody 에서 옮김
export const WHY = { panel: '지연 분석', chain: '선행 작업 경로', delays: '반영된 지연 사건', head: ['대상 액티비티', '일수', '사건(원인)', '발생'] } as const;
export const dash = (text: string | null) => text ?? '—';
export function groupNote(g: MilestoneGroup): string;                    // 「4개 · 지연 전망 3 · 여유 부족 1」(0 인 조각은 뺀다)
export function chartTitle(many: boolean, count: number, period: string): string;   // 용어 표 53
export function whyTitle(row: MilestoneRow): string;                     // 「지연 분석 — {이름}」 · 「여유 부족 분석 — {이름}」 · 이름
export function whyBoxTitle(row: MilestoneRow): string;                  // PDF: 「▲ {이름} — 지연 분석」 · 「◐ {이름} — 여유 부족 분석」
export function openDelays(n: number, names: string[]): string;          // 용어 표 51
export const dataDateLabel = (d: string) => `Data Date ${md(d)}`;
export function subLabel(row: MilestoneRow): string;   // 끝 조각 = row.deadline_delta_text ?? row.plan_delta_text(다시 만들지 않는다)
```

- Produces (`test_milestone_fixtures.py`): 화면 시험 자료 넷이 서버 응답 그대로인지 견주고, `CHRONOS_WRITE_FIXTURES=1` 이면 견주는 대신 쓴다.

```python
CASES = {"late": late_with_delays, "many": kit.many, "quiet": kit.quiet, "none": no_milestones}
#   late_with_delays = kit.late + kit.delay(A 3일 「비로 타설 중지」 3/3) + kit.delay(B 2일 「자재」 3/15, "open") — testKit.ts 의 설명과 같다
#   none = kit.store(session, schedules.sample(), [], slip=False), context.today 는 지금 none.json 의 data_date 로 고정(monkeypatch)
@pytest.mark.skipif(not FIXTURES.is_dir(), reason="frontend 폴더가 없다")
@pytest.mark.parametrize("name", CASES)
def test_screen_fixtures_are_the_server_response(name, client, session, admin, monkeypatch):
    got = client.get(f"/api/schedules/{CASES[name](session)}/milestones").json()
    assert {**got, "schedule_id": 1} == json.loads((FIXTURES / f"{name}.json").read_text(encoding="utf-8"))
```

- [ ] **Step 1: 실패하는 시험** — 먼저 `test_milestone_fixtures.py` 를 만들고 돌려 FAIL(자료에 새 칸 · 새 글이 없다)을 본 뒤 `CHRONOS_WRITE_FIXTURES=1` 로 자료 넷을 다시 쓴다. 그다음 화면 시험의 옛 글 단언을 용어 표대로 고치고 아래를 더한다.

```ts
// format.test.ts
test('the table draws the server texts and a dash for null', () => {
  expect(dash(row('M1').deadline_delta_text)).toBe('—'); expect(dash(row('M2').deadline_delta_text)).toBe('+2일 초과'); });
test('the chart sub label ends with the same server text as the table', () => {
  expect(subLabel(row('M2'))).toBe('◇3/22 → ◆3/24 · +2일 초과'); expect(subLabel(row('M1'))).toContain('+3일 지연'); });
test('titles', () => { expect(whyTitle(row('M2'))).toBe('지연 분석 — 골조 완료'); expect(whyTitle(row('M3'))).toBe('여유 부족 분석 — 준공');
  expect(chartTitle(true, 19, '')).toBe('마일스톤 차트 — 묶음마다 한 줄(19개)'); expect(groupNote({ code: '4', name: '골조', total: 4, late: 3, tight: 1 })).toBe('4개 · 지연 전망 3 · 여유 부족 1'); });
// Milestones.test.tsx
test('a row without a deadline shows dashes, never the Plan date, under 기한', async () => {   // Review Focus 2
  const cells = within(rowOf('M1')); expect(cells.getByRole('cell', { name: /기한$/ })).toHaveTextContent('—'); /* 기한 대비 · 잔여일도 — */ });
test('head, chips, scope and chart use the practice words', async () => {
  // 머리 「마일스톤 추적」 · 칩 「▲ 지연 전망 2」 · 「◐ 여유 부족 1」 · group 「기한 종류로 거르기」 의 「기한 있는 것만」 · group 「차트 기간」 · svg 이름 「마일스톤 차트」 · 「Data Date 3/3」 });
// WhyBody.test.tsx
test('date line and section names', () => {
  // 「기한 3/22 → 예측 3/24(+2일 초과) · Plan 3/19」 · M1 은 「Plan 3/5 → 예측 3/10(+3일 지연)」 · 소제목 「선행 작업 경로」 · 「반영된 지연 사건」
  // 표 머리 「대상 액티비티 · 일수 · 사건(원인) · 발생」 · 「열린 지연 사건 1건(골조 공사) — 예측에 아직 반영 안 됨」 });
// WhyPanel.test.tsx — complementary 의 이름 「지연 분석」
// MilestonePages.test.tsx — 쪽 제목 「시험 일정 — 마일스톤 추적」 · 칸 머리 10개(COL 의 글) · STATUS_LEGEND · 상자 「▲ 골조 완료 — 지연 분석」
// Export.test.tsx — 옵션 「기한 없는 마일스톤(Plan 비교)도 넣기」 · 「완료한 것 넣기」 · 「지연 분석 상자 넣기」
```

- [ ] **Step 2:** `cd frontend && npx vitest run src/shared/milestones src/programs/milestones src/programs/export` → FAIL(옛 글 · 없는 함수). `pytest tests/test_milestone_words.py tests/programs/test_milestone_fixtures.py -q` → 화면 줄이 FAIL.
- [ ] **Step 3: 구현** — `format.ts` 를 위 시그니처로 채우고 `tableState.ts`(칩 · 묶음 머리 글) · `MilestoneTable.tsx`(칸 이름 · 거르기 글 · 「기한」=`mdDot(r.deadline)` · 「기한 대비」=`dash(r.deadline_delta_text)`) · `FlowSvg.tsx`(범례 · 기준일 · 접근 이름) · `WhyBody.tsx`(괄호 속은 `row.deadline_delta_text ?? row.plan_delta_text`) · `WhyPanel.tsx` · `MilestonesTab.tsx` · `MilestonePages.tsx`(칸 이름 · 범례 폭 · 제목 · 상자) 가 여기서 가져다 쓴다. 글을 두 번 적지 않는다. 차이 칸의 색 class 는 수(`deadline_delta`)의 부호로 고르되 글은 서버 글이다.
- [ ] **Step 4:** Step 2 의 두 명령 → PASS · `npm run typecheck` · `npx eslint src` 깨끗.
- [ ] **Step 5: Commit** — `git commit -m "feat(milestones): 화면 글을 한 곳에 모으고 실무 용어로 — 표 · 차트 · 지연 분석 · PDF · 내보내기 옵션"`

---

### Task 4: 다른 창의 말 — 조건 종류 이름 · 스케줄표 「앞섬」 · KPI `[sonnet]`

용어 표 77~84.

**Files:**
- Modify: `backend/app/store/view.py` · `backend/app/programs/conditions/words.py` · `changes.py` · `service.py` · `schemas.py`(`ConditionsOut`), `backend/app/harness/checks.py:126`, `backend/app/programs/export/book_gantt.py:45,74`, `frontend/src/programs/conditions/labels.ts` · `condApi.ts` · `Conditions.tsx` · `PreviewBar.tsx` · `ConditionItem.tsx`, `frontend/src/shared/schedule/format.ts`, `frontend/src/programs/progress/KpiRow.tsx` · `ProgressTab.tsx`(`KpiRow` 에 값 하나 넘김), `backend/tests/test_milestone_words.py`(`SCOPE` · `LINES` 더함)
- Test: `backend/tests/programs/test_conditions_api.py` · `tests/harness/test_start_on.py` · `tests/programs/test_export_book.py`, `frontend/src/programs/conditions/Conditions.test.tsx` · `programs/schedule-table/TableTab.test.tsx` · `Toolbar.test.tsx` · `programs/progress/Progress.test.tsx`

**Interfaces:**
- Produces:

```python
# store/view.py
def deadline_label_of(domain: str) -> str          # _display(domain)["deadline_label"]
# conditions/words.py
def condition_text(kind: str, params: dict, resources: Sequence[Resource], deadline_label: str = "완료 기한") -> str | None
# conditions/changes.py
def apply_changes(stored, changes, user, resources, deadline_label: str = "완료 기한") -> list[dict]   # service 가 deadline_label_of(loaded.record.domain) 을 넘긴다
# conditions/schemas.py — ConditionsOut 에 deadline_label: str
# export/book_gantt.py — status_text("late +3") == "지연 3일" · status_text("early -2") == "앞섬 2일"
```
```ts
// conditions/labels.ts
export function condLabel(c: Cond, resources: Resources, deadlineLabel = '완료 기한'): string;
export function fieldLabel(c: Cond, label: string, deadlineLabel = '완료 기한'): string;
// shared/schedule/format.ts — STATUS_KEYS 의 early 는 「앞섬」, statusBadge('late +4').label === '지연 4일', statusBadge('early -2').label === '앞섬 2일'
// progress/KpiRow.tsx
export default function KpiRow(p: { data: ProgressData; planStart: string | null; deadlineLabel: string }): ReactNode;   // ProgressTab 이 useSchedule((s) => s.view?.display?.deadline_label ?? '기한') 을 넘긴다
```

- [ ] **Step 1: 실패하는 시험**

```python
@pytest.mark.parametrize(("label", "want"), [("납기", "납기 2027.09.30"), ("완료 기한", "완료 기한 2027.09.30")])
def test_condition_text_uses_the_domain_word(label, want):          # Review Focus 3
    assert condition_text("finish_by", {"date": "2027-09-30"}, [], label) == want
def test_condition_text_kind_names():
    assert condition_text("milestone_by", {"activity_id": "M2", "date": "2027-03-22"}, []) == "M2 마일스톤 기한 2027.03.22"
    assert condition_text("start_on", {"activity_id": "D", "date": "2027-03-08"}, []) == "D 시작 지정일 2027.03.08"
def test_conditions_api_carries_the_deadline_label(...): assert body["deadline_label"] == "준공 기한"      # 건설 일정
def test_start_on_violation_message(...): assert v.message == "D 시작이 시작 지정일보다 2일 늦습니다."     # test_start_on.py 의 자료
def test_status_text(): assert status_text("late +3") == "지연 3일" and status_text("early -2") == "앞섬 2일" and status_text("done") == "완료" and status_text("weird") == "weird"
```
```ts
// TableTab.test.tsx: cell('A2020','상태') '지연 4일' · cell('A1040','상태') '앞섬 2일' · 칸 이름 「선행」은 그대로
// Toolbar.test.tsx: CSV 줄의 상태 칸 '지연 4일'
// Conditions.test.tsx: deadline_label '납기' 인 응답 → 「납기 2027.09.30」 · 값 칸 이름 「납기 날짜」 · 「M2 마일스톤 기한 …」 · 「D 시작 지정일 …」
// Progress.test.tsx: deadline_float 7 → 「· 준공 기한까지 여유 7일」 · −2 → 「· 기한 초과 2일」
```

- [ ] **Step 2:** `pytest tests/programs/test_conditions_api.py tests/harness/test_start_on.py tests/programs/test_export_book.py tests/test_milestone_words.py -q` · `npx vitest run src/programs/conditions src/programs/schedule-table src/programs/progress/Progress.test.tsx` → FAIL
- [ ] **Step 3: 구현** — 위 시그니처. 바꾸는 것은 **상태** 「선행」뿐 — `book_gantt.py:31,209` 의 칸 이름 「선행」과 화면 칸 이름은 그대로. `Condition.text` 가 그대로 나가는 곳을 `grep -rn "\.text" backend/app/tools/data` 로 훑어 PR 메모에 적는다(고치지 않는다 — 설계 3-13).
- [ ] **Step 4:** Step 2 의 명령 → PASS · `npm run typecheck` · `npx eslint src` · `ruff check app tests`.
- [ ] **Step 5: Commit** — `git commit -m "feat(words): 조건 종류 이름 「마일스톤 기한」·「시작 지정일」·분야의 기한 낱말, 스케줄표 「앞섬 n일」, KPI 「기한까지 여유」"`

**용어 묶음 끝 확인:** `pytest tests/test_milestone_words.py -q` 가 Task 2~4 의 모든 줄에서 PASS(남는 줄은 Task 8 의 `open_window.py` · `system.md`).

---

### Task 5: 너비별 꼴 다섯 — 칸 꾸러미 · 묶음 머리 둘 · 「Plan 대비」 칸 `[opus]`

아직 창 안이다(`programs/milestones`). 창은 자기 폭을 재어 꼴을 고른다 — FHD 기본 창(1,600)은 가 꼴 = 「전체」 위젯과 같은 화면.

**Files:**
- Create: `frontend/src/programs/milestones/shape.ts` · `shape.test.ts`
- Modify: `frontend/src/programs/milestones/MilestoneTable.tsx` · `MilestonesTab.tsx` · `milestones-tab.css`, `frontend/src/shared/milestones/format.ts`
- Test: `frontend/src/programs/milestones/MilestoneTable.test.tsx` · `Milestones.test.tsx`, `frontend/src/shared/milestones/format.test.ts`

**Interfaces:**
- Produces (`shape.ts`):

```ts
export type Shape = 'a' | 'b' | 'c' | 'd' | 'e';                       // 설계 5-2 의 가 · 나 · 다 · 라 · 마
export const SHAPE_MIN = { a: 1200, b: 860, c: 580, d: 360 } as const;
export function shapeOf(innerWidth: number): Shape;
export type ColKey = 'status' | 'name' | 'kind' | 'forecast' | 'deadline' | 'deadlineDelta' | 'plan' | 'planDelta' | 'left' | 'critical' | 'reason';
export const SHAPE_COLS: Record<Shape, readonly ColKey[]>;
//  a: status name kind forecast deadline deadlineDelta plan planDelta left critical reason (11)
//  b: a 에서 left · reason 을 뺀다 (9)      c: status name forecast deadline deadlineDelta plan planDelta (7)
//  d: status name deadlineDelta planDelta (4)   e: status name (2)
export const GROUPS: { key: 'deadline' | 'plan'; cols: readonly ColKey[] }[];   // deadline: [deadline, deadlineDelta] · plan: [plan, planDelta]
```

- Produces (`format.ts` 에 더함): `GROUP_HEAD = { deadline: '◇ 기한 대비', plan: '─ Plan 대비', deadlineShort: '◇ 기한', planShort: '─ Plan' }` · `COL.delta = '차이'` · `PLAN_TIP = 'Plan = 승인된 기준 일정(계획 변경을 승인할 때마다 다시 고정)'` · `SCOPE.onlyShort = '기한만'` · `rowSub(row: MilestoneRow, kind: 'dates' | 'deltas'): string` — dates 「기한 3/22 · 예측 3/24」(기한 없는 줄 「Plan 3/5 · 예측 3/10」), deltas 「◇ +2일 초과 · ─ +3일 지연」(값이 없는 조각은 뺀다).
- Produces (`MilestoneTable` props): `narrow` 를 지우고 `shape: Shape` · `cols?: readonly ColKey[]`(판이 열렸을 때 호출자가 주는 칸 — 없으면 `SHAPE_COLS[shape]`).
  - 묶음 머리는 표 머리 위의 한 줄: `<th colSpan scope="colgroup">`, 글은 `GROUP_HEAD`(라 꼴은 짧은 글), 기한 쪽은 강조색 · Plan 쪽은 회색(모양 ◇ · ─ 이 글에 들어 있다). 묶음 안 칸 이름은 「기한」 · 「차이」 / 「Plan」 · 「차이」. 마 꼴은 묶음 머리 없이 둘째 줄(`rowSub(r, 'deltas')`)이 두 기준을 남긴다.
  - 다~마: 칩은 모양과 수만(「모두 3」 · 「▲ 2」 · 「◐ 1」), 글 전체는 `aria-label` 과 `title`. 거르기는 「기한만 | 모두」. 찾기 칸은 어느 꼴에서도 남는다. 나 꼴은 줄의 `title` 에 사유 전체.

- [ ] **Step 1: 실패하는 시험**

```ts
// shape.test.ts
test.each([[1200, 'a'], [1199, 'b'], [860, 'b'], [859, 'c'], [580, 'c'], [579, 'd'], [360, 'd'], [359, 'e']])('shapeOf(%i) is %s', (w, s) => expect(shapeOf(w)).toBe(s));
test('column sets', () => expect(Object.values(SHAPE_COLS).map((c) => c.length)).toEqual([11, 9, 7, 4, 2]));
test('every shape but 마 keeps both delta columns', () => { for (const s of ['a', 'b', 'c', 'd'] as const) expect(SHAPE_COLS[s]).toEqual(expect.arrayContaining(['deadlineDelta', 'planDelta'])); });
// MilestoneTable.test.tsx
test('가: eleven columns under two group heads', () => {
  // columnheader 이름 차례: 상태 · 마일스톤 · 기한 종류 · 실적·예측 · 기한 · 차이 · Plan · 차이 · 잔여일 · 크리티컬 · 사유
  // colgroup 머리 「◇ 기한 대비」(colSpan 2) · 「─ Plan 대비」(colSpan 2, title = PLAN_TIP) });
test('both deltas side by side: M2 +2일 초과 / +3일 지연, M1 — / +3일 지연', () => { ... });      // 설계 1절의 문제
test('라: four columns and a second line with the dates', () => { /* M2 「기한 3/22 · 예측 3/24」 · M1 「Plan 3/5 · 예측 3/10」 */ });
test('마: two columns, the second line carries both bases', () => { /* M2 「◇ +2일 초과 · ─ +3일 지연」 · M1 「─ +3일 지연」 · 묶음 머리 없음 */ });
test('narrow shapes show glyph-and-count chips with the full words as the accessible name', () => { /* 다: 글 「▲ 2」 · 이름 「▲ 지연 전망 2」 · 「기한만」 */ });
test('MANY at 라 keeps grouping, search and risky groups open', () => { ... });                    // 긴 목록 = 묶음 + 찾기
```

- [ ] **Step 2:** `npx vitest run src/programs/milestones src/shared/milestones/format.test.ts` → FAIL
- [ ] **Step 3: 구현** — 칸 폭은 구현자가 정한다(가 꼴의 합이 1,200 안, 이름 칸은 남는 폭). `MilestonesTab` 은 카드 안쪽 폭(지금 있는 `useWidth`)으로 `shapeOf` 를 불러 표에 넘긴다.
- [ ] **Step 4:** Step 2 의 명령 → PASS · `npm run typecheck` · `npx eslint src`.
- [ ] **Step 5: Commit** — `git commit -m "feat(milestones): 표의 너비별 꼴 다섯 · 묶음 머리 「◇ 기한 대비」「─ Plan 대비」 · Plan 대비 칸"`

---

### Task 6: 좁은 꼴의 차트 띠 · 「지연 분석」 판 세 방식 · 표 몸통만 스크롤 `[opus]`

**Files:**
- Create: `frontend/src/programs/milestones/tableScroll.ts` · `tableScroll.test.ts`
- Modify: `frontend/src/shared/milestones/flow.ts` · `FlowSvg.tsx` · `format.ts` · `milestones.css`, `frontend/src/programs/milestones/shape.ts` · `MilestonesTab.tsx` · `MilestoneTable.tsx` · `WhyPanel.tsx` · `milestones-tab.css`
- Test: `frontend/src/shared/milestones/flow.test.ts` · `FlowSvg.test.tsx`, `frontend/src/programs/milestones/shape.test.ts` · `Milestones.test.tsx` · `WhyPanel.test.tsx`

**Interfaces:**
- Consumes: Task 5 의 `Shape` · `SHAPE_COLS` · `MilestoneTable` 의 `cols`.
- Produces:

```ts
// flow.ts
export const BAND_H = 54;
export function layoutOne(rows: MilestoneRow[], span: Span, w: number, axisY?: number, maxTiers?: number): { marks: Mark[]; tiers: number; tierGap: number };   // maxTiers 기본 MAX_TIERS, 0 이면 이름표 없음(위험한 줄은 glyphOnly)
// FlowSvg.tsx — FlowSvgProps 에 band?: boolean. band 면 data.many 여도 한 줄 띠(높이 BAND_H, 이름표 없음, 「지난 기간」 글 없음)
// format.ts
export const LEGEND_SHORT = '◇ 기한 ◆ 예측 ━ 기한 초과 ┅ 여유';
export const BAND_HINT = '◆를 누르면 지연 분석';
// shape.ts
export type ChartMode = 'full' | 'band' | 'none';
export const chartOf = (s: Shape): ChartMode => (s === 'a' || s === 'b' ? 'full' : s === 'e' ? 'none' : 'band');
export type PanelMode = 'split' | 'side' | 'replace';
export const PANEL_MIN = { split: 1400, side: 700 } as const;
export function panelOf(innerWidth: number): PanelMode;
export const PANEL_COLS: Record<'split' | 'side', readonly ColKey[]>;   // split: status name kind forecast deadline deadlineDelta critical · side: status name
// tableScroll.ts
export function scrollRowIntoBox(box: HTMLElement, row: HTMLElement, headH: number): void;   // box.scrollTop 만 옮긴다(scrollIntoView 를 부르지 않는다)
```

  - 판이 열렸을 때: `split` = 표 44%(7칸) · 판 56%, 차트는 남는다. `side` = 표 300px(2칸) + 판, 가·나 꼴이면 차트가 남고 다 꼴이면 띠와 범례를 접는다. `replace` = 판이 표 자리를 대신하고(도구 줄 아래 전체) 띠와 범례를 접는다 — 판 머리의 ×로 표로 돌아간다.
  - 판을 여닫아도 본문 상자의 높이는 그대로다(판 안쪽만 세로 스크롤).
  - 범례: 가·나 는 넷, 다·라 는 `LEGEND_SHORT`, 마 는 없음. 한 문장은 다~마에서 두 줄로 줄바꿈(말줄임 대신) — `title` 에 전체.

- [ ] **Step 1: 실패하는 시험**

```ts
// flow.test.ts
test('with no tiers every mark sits on the axis and risky ones keep their glyph', () => {
  const { marks, tiers } = layoutOne(M.rows, flowSpan(M, 'all'), 560, 30, 0);
  expect(tiers).toBe(0); expect(marks.every((m) => m.tier === null)).toBe(true); expect(marks.filter((m) => m.glyphOnly).map((m) => m.row.id).sort()).toEqual(['M1', 'M2', 'M3']); });
// FlowSvg.test.tsx
test('band: 54px, no labels, one line even for many', () => { /* svg height 54 · .ms-label 없음 · MANY 에서도 .ms-lane 없음 · ◆ 는 누를 수 있다(role button) */ });
// shape.test.ts
test.each([[1400, 'split'], [1399, 'side'], [700, 'side'], [699, 'replace']])('panelOf(%i) is %s', (w, m) => expect(panelOf(w)).toBe(m));
test('chart per shape', () => expect((['a', 'b', 'c', 'd', 'e'] as const).map(chartOf)).toEqual(['full', 'full', 'band', 'band', 'none']));
// tableScroll.test.ts
test('a row below the box scrolls the box only', () => { /* box.scrollTop 이 바뀌고 row.scrollIntoView 는 불리지 않는다 · 이미 보이는 줄이면 그대로 · 고정 머리(headH) 밑에 가리지 않는다 */ });
// Milestones.test.tsx (폭은 useWidth 의 처음 값을 바꿔 준다)
test('pick_scrolls_only_the_table_box', async () => { /* Review Focus 5: MANY, 차트의 ◆ 를 누름 → 묶음이 펼쳐지고 scrollIntoView 는 불리지 않는다 */ });
test('panel_replaces_the_table_below_700', async () => { /* 폭 640: 줄을 누르면 표가 없고 complementary 「지연 분석」만, × 를 누르면 표가 돌아온다 */ });
test('side panel at 900 keeps a two-column table and hides the band at 다', async () => { ... });
test('마 has no chart and no legend, only the sentence', async () => { ... });
```

- [ ] **Step 2:** `npx vitest run src/shared/milestones src/programs/milestones` → FAIL
- [ ] **Step 3: 구현** — `MilestoneTable` 의 고른 줄 효과는 `scrollIntoView` 대신 `scrollRowIntoBox(표 몸통 상자, 줄, 머리 높이)`. 띠는 `layoutOne(…, 0)` 의 결과를 지금의 `OneMark` 로 그린다(새 그리기 부품을 만들지 않는다).
- [ ] **Step 4:** Step 2 의 명령 → PASS · `npm run typecheck` · `npx eslint src` · PDF 쪽 회귀 `npx vitest run src/programs/export/pdf`.
- [ ] **Step 5: Commit** — `git commit -m "feat(milestones): 좁은 꼴의 차트 띠 · 지연 분석 판 세 방식 · 표 몸통만 스크롤"`

---

### Task 7: 위젯으로 옮기고 창을 없앤다 — 카드 · 높이 · 자료 읽기 · 기본 배치 · 옛 Plan 표 · 프로그램 등록 `[opus]`

설계 9절의 3·4 묶음(부록 2 — eslint 가 프로그램 사이 import 를 막아 한 Task). 옛 이름 `milestones` 가 어디서도 깨지지 않게 하는 최소(이름 풀기 한 줄 · 도구 목록의 별칭)까지가 이 Task 이고, 「보이게 하기」와 배치 기억은 Task 8.

**Files:**
- Move(`git mv`): `frontend/src/programs/milestones/{MilestoneTable.tsx,MilestoneTable.test.tsx,WhyPanel.tsx,WhyPanel.test.tsx,tableState.ts,tableState.test.ts,shape.ts,shape.test.ts,tableScroll.ts,tableScroll.test.ts}` → `frontend/src/programs/progress/milestones/`, `MilestonesTab.tsx` → `progress/milestones/MilestoneWidget.tsx`, `Milestones.test.tsx` → `progress/milestones/MilestoneWidget.test.tsx`, `milestones-tab.css` → `progress/milestones/milestone-widget.css`
- Delete: `frontend/src/programs/milestones/index.ts` · `Milestones.tsx`, `frontend/src/programs/progress/MilestoneTable.tsx`
- Modify: `frontend/src/programs/progress/ProgressTab.tsx` · `widgetLayout.ts` · `progress.css`(`.pg-ms-card` · `.pg-ms-body` 지움), `frontend/src/programs/index.ts`, `frontend/src/os/registry.ts` · `windowStore.ts:46` · `tokens.css:102-103,209-210` · `os.css:260`, `backend/app/tools/ui/open_window.py`, `backend/tests/test_milestone_words.py`(`SCOPE` 의 화면 폴더를 새 자리로)
- Test: 옮긴 시험들 · `frontend/src/programs/progress/Progress.test.tsx` · `programs/index.test.ts` · `os/registry.test.ts` · `os/windowStore.test.ts` · `os/prefs.test.ts`, `backend/tests/tools/test_first_tools.py`

**Interfaces:**
- Consumes: Task 5·6 의 `shapeOf` · `chartOf` · `panelOf` · `PANEL_COLS` · `scrollRowIntoBox`, `programs/progress/useWidth.ts` 의 `useWidth<T>(fallback)`(옮긴 파일 안의 같은 이름 함수는 지운다).
- Produces:

```ts
// programs/progress/milestones/MilestoneWidget.tsx
export default function MilestoneWidget(p: { scheduleId: number; span: WidgetSpan; boardHeight: number }): ReactNode;
//   section.pg-card.msw-card[aria-label="마일스톤 추적"]. span !== 12 → 높이 440px 고정(표 몸통만 스크롤). span === 12 → max(560, boardHeight − 24), 표 몸통이 240px 아래로 줄면 그만큼 커진다
//   자료는 위젯이 스스로 읽는다(getMilestones) — id · view.version · delaysToken 이 바뀔 때만. 공정률의 단위 · 가중치와 무관
// programs/progress/widgetLayout.ts
export const DEFAULT_WIDGET_LAYOUT   // scurve span 6 · milestone span 6(그 밖은 그대로)
export const WIDGET_META: Record<WidgetId, { label: string; shortLabel: string; editHint?: string }>;   // milestone.editHint = '차트: 좁으면 모양만 · 넓으면 이름표'
// os/registry.ts
const SCHEDULE_TABS = { table: 'schedule-table', gantt: 'gantt', cpm: 'cpm', progress: 'progress' };   // SCHEDULE_TOOLS 는 넷
export const SHOW_MILESTONES = { show: 'milestones' } as const;
export function resolveProgram(id, params?)   // 'milestones' → { id: 'progress', params: { ...params, show: 'milestones' } }
                                              // 'schedule' + tab 'milestones' → 같은 결과(tab 은 뗀다). 그 밖은 지금 그대로
// IconTone 에서 'plum' 을 지운다(쓰는 곳이 이 창뿐 — tokens.css · os.css 의 줄도)
```
```python
# tools/ui/open_window.py
ALIASES = {"milestones": "progress"}   # 화면에 창이 없는 이름 — 받은 그대로 화면에 보내고 화면의 resolveProgram 이 푼다. Program 목록에는 남는다
```

  - 머리: 「마일스톤 추적」 · 「마일스톤 n개 · 일정 v2」 · (가 꼴만) `DEADLINE_NOTE` · 오른쪽 끝 [내보내기…](`openExport({ scheduleId, target: 'milestones', format: 'pdf', from: '공정률' })`, 마 꼴에서도 남는다). 「오늘로 가정」 알림은 두지 않는다(공정률 도구줄이 보인다).
  - 상태: 읽는 중(머리 + 「마일스톤을 읽는 중…」, 높이 그대로) · 오류(카드 안 `role="alert"`) · 마일스톤 없음(머리의 「일정 v2」와 한 문장만) · 미리 보기 중(한 줄 「미리 보기 중입니다 — 이 위젯은 저장된 일정을 보입니다」, [내보내기…] 꺼짐 · `title` = `PREVIEW_NO_EXPORT`).
  - 편집 모드: 다른 위젯과 같은 막대 + `editHint` 한 줄. 본문은 평소처럼 보인다. 알림 띠 · 「새」 표시는 두지 않는다.
  - `ProgressTab` 은 `.pg-scroll` 의 보이는 높이를 재어(`ResizeObserver`, 시험 환경 기본 800) `boardHeight` 로 넘긴다. 위젯이 숨김이거나 현장 모바일 점검 보기이면 그려지지 않는다(= 읽지 않는다).

- [ ] **Step 1: 실패하는 시험** — 옮긴 `MilestoneWidget.test.tsx` 는 공정률 보드 안에서 그리게 바꾸고(지금 `Progress.test.tsx` 의 그리기 도우미 + `stubMilestonesApi`), 창 시험(매니페스트 · 창 머리)은 지운다.

```ts
// Progress.test.tsx
test('saved_layout_survives', async () => {                         // Review Focus 1
  // 저장값 [{id:'kpi',span:12,visible:true},{id:'milestone',span:4,visible:false},{id:'scurve',span:8,visible:true}, …] → loadWidgetLayout 이 같은 차례 · 너비 · 숨김 그대로
  // 숨김을 켜면 data-widget-id="milestone" 의 data-span 은 4 });
test('the default layout puts the S-curve and 마일스톤 추적 side by side at half width', ...);   // scurve 6 · milestone 6, 그 밖은 그대로
test('the old Plan table is gone and the widget takes its place', ...);                          // 「Plan 대비 실적 · 아직 안 온 것은 예측…」 글이 없다
// MilestoneWidget.test.tsx
test('hidden_widget_does_not_read', async () => { /* 숨김 → milestoneUrls() 가 비어 있다 · 켜면 한 번 · 현장 모바일 점검 보기에서도 0 */ });
test('rereads_on_version_and_delays_not_on_unit', async () => { /* Review Focus 6: 단위를 「월」로 → 호출 수 그대로 · version · delaysToken 이 바뀌면 +1 */ });
test('error_stays_inside_the_card', async () => { /* 마일스톤 API 500 → 카드 안 alert, 「공정률 요약」 · S-커브는 그대로 보인다 */ });
test('height is 440 unless full width; full fills the board with a floor of 560', ...);          // style.height
test('opening and closing 지연 분석 does not change the card height', ...);
test('no milestones: head and the one sentence only', ...);
test('[내보내기…] opens the export window on 마일스톤 · PDF from 공정률, off during a preview', ...);
test('the edit bar shows the chart hint for this widget only', ...);
// os/registry.test.ts
test('the old milestones window resolves to the progress window with the widget shown', () => {
  expect(resolveProgram('milestones', { id: '3' })).toEqual({ id: 'progress', params: { id: '3', show: 'milestones' } });
  expect(resolveProgram('schedule', { tab: 'milestones', id: '3' })).toEqual({ id: 'progress', params: { id: '3', show: 'milestones' } });
  expect(resolveProgram('schedule', { tab: 'gantt' })).toEqual({ id: 'gantt', params: {} }); expect(SCHEDULE_TOOLS).toEqual(['schedule-table', 'gantt', 'cpm', 'progress']); });
// os/windowStore.test.ts — open('milestones', { id: '1' }) 은 programId 'progress' 창 하나를 열고(오류 창 없음), 이미 공정률 창이 있으면 그 창을 앞으로 가져온다
// os/prefs.test.ts — 옛 일정판 자리에 넷만 들어간다(['chat','schedule-table','cpm','progress','conditions','gantt']). 저장된 Dock 차례에 'milestones' 가 있어도 그릴 때 빠진다
// programs/index.test.ts — 등록 목록에 milestones 가 없다
```
```python
# test_first_tools.py
def test_open_window_lists_exactly_the_registered_screen_programs():
    assert sorted(enum) == sorted([*_registered_ids(), *ALIASES])        # 별칭은 화면에 창이 없다
def test_aliases_point_at_registered_programs(): assert set(ALIASES.values()) <= set(_registered_ids()) and "milestones" in OPENABLE
```

- [ ] **Step 2:** `npx vitest run src/programs/progress src/programs/index.test.ts src/os` · `pytest tests/tools/test_first_tools.py -q` → FAIL
- [ ] **Step 3: 구현** — `git mv` 로 옮기고(내용 고침은 그다음 커밋이 아니라 같은 커밋 — 옮긴 것과 고친 것을 리뷰어가 `git diff -M` 로 본다) import 경로를 한 단계 깊게(`../../../shared/…`). `renderWidget` 의 `milestone` 갈래가 `MilestoneWidget` 을 그린다. CSS class 접두어 `ms-` 는 그대로 둔다(`shared/milestones/milestones.css` 와 함께 쓴다) — 카드 틀만 `msw-`.
- [ ] **Step 4:** Step 2 의 명령 → PASS · `npx vitest run src/programs/export src/shared/milestones`(공유 부품 회귀) · `npm run typecheck` · `npx eslint src` · `python scripts/check_lines.py .` · `grep -rn "programs/milestones" frontend/src backend/app --include="*.ts" --include="*.tsx" --include="*.py" | grep -v "/web/"` 가 `backend/app/programs/milestones`(서버)뿐.
- [ ] **Step 5: Commit** — `git add -A frontend/src/programs/milestones frontend/src/programs/progress frontend/src/programs/index.ts frontend/src/programs/index.test.ts frontend/src/os/registry.ts frontend/src/os/registry.test.ts frontend/src/os/windowStore.ts frontend/src/os/windowStore.test.ts frontend/src/os/prefs.test.ts frontend/src/os/tokens.css frontend/src/os/os.css backend/app/tools/ui/open_window.py backend/tests/tools/test_first_tools.py backend/tests/test_milestone_words.py && git commit -m "feat(progress): 마일스톤 창을 공정률의 「마일스톤 추적」 위젯으로 옮김 — 옛 Plan 표와 창 등록을 없애고 옛 이름은 공정률 창으로"`

---

### Task 8: 옛 이름을 받는 길 — `show=milestones` · 창 배치 기억 · 에이전트(도구 · 안내 · 목록) `[opus]`

**Files:**
- Create: `frontend/src/programs/progress/milestones/useShowWidget.ts` · `useShowWidget.test.tsx`
- Modify: `frontend/src/programs/progress/Progress.tsx` · `ProgressTab.tsx` · `widgetLayout.ts` · `milestones/milestone-widget.css`, `frontend/src/os/layoutMemory.ts` · `agentView.ts:76`, `backend/app/tools/ui/open_window.py`(설명 글) · `backend/app/tools/data/read_milestones.py:84` · `backend/app/agent/context.py:161` · `backend/app/agent/prompts/system.md:16` · `guides/milestones.md`
- Test: `frontend/src/programs/progress/Progress.test.tsx`, `frontend/src/os/layoutMemory.test.ts` · `agentView.test.ts` · `windowStore.test.ts`, `frontend/src/programs/workflow/labels.test.ts`, `frontend/src/programs/chat/Chat.test.tsx`, `backend/tests/programs/test_ui_state_api.py` · `tests/agent/test_system_prompt.py` · `tests/tools/test_first_tools.py` · `tests/tools/test_read_milestones.py` · `tests/test_milestone_words.py`

**Interfaces:**
- Consumes: Task 7 의 `resolveProgram` 별칭 · `SHOW_MILESTONES` · `ALIASES`.
- Produces:

```ts
// programs/progress/widgetLayout.ts
export function showWidget(items: WidgetItem[], id: WidgetId): WidgetItem[];   // 숨김이면 켠 새 목록, 이미 보이면 받은 목록 그대로(같은 참조)
// programs/progress/milestones/useShowWidget.ts
export function useShowWidget(request: unknown, ready: boolean, act: () => void): void;   // request(창이 받은 params 객체)마다 한 번 — 같은 값이 다시 와도(새 객체) 다시 한다. ScheduleFrame 의 useActivityParam 과 같은 규칙
// programs/progress/ProgressTab.tsx — props 에 showMilestones?: unknown (Progress.tsx 가 params?.show === 'milestones' ? params : undefined 를 넘긴다)
//   act: ① view 를 'dashboard' 로 ② updateLayout((prev) => showWidget(prev, 'milestone'))(저장된다) ③ 위젯이 보이게 .pg-scroll 의 scrollTop 을 옮기고 ④ data-flash 를 1.6초 붙였다 뗀다(테두리 강조 + 글 없이도 알 수 있게 머리 배경)
// os/layoutMemory.ts — readDesktop: 옛 id 로 풀린 창은 제 id 창이 있으면 진다(자리 · 크기 · params 는 제 id 창의 것). 제 id 창이 없으면 옛 창의 자리 · 크기로 그 프로그램을 연다. show 는 붙이지 않는다(keptParams 가 뺀다)
// os/agentView.ts — TOOL_PROGRAM_FALLBACK['milestones.read'] = 'progress'
```
```python
# tools/data/read_milestones.py — @tool(…, program="progress")
# agent/context.py — ("milestones", ("마일스톤", "기한", "마일스톤 추적", "약속한 날", "약속", "지키고"), ("progress",))
# guides/milestones.md 에 두 줄: 「마일스톤 추적은 공정률 창의 위젯이다. 보여 달라고 하면 `ui__open_window` 의 program `milestones` 로 연다.」
#                              「`progress__read` 의 milestones(Plan 대비 예정·지연·앞섬)와 말이 다르면 이 도구의 상태 글로 답한다.」
```

- [ ] **Step 1: 실패하는 시험** — 별칭마다 하나.

```ts
// useShowWidget.test.tsx
test('acts once per request object, again for a new equal object, and waits until ready', ...);
// Progress.test.tsx
test("open('milestones') shows the widget: turns a hidden one on and saves it", async () => {
  // 저장된 배치에서 milestone 숨김 → params { show: 'milestones' } 로 그림 → 위젯이 보이고 저장값의 visible 이 true, data-flash 가 붙는다 });
test('from the field view it returns to the dashboard', ...);                    // params { view: 'field', show: 'milestones' }
test('a second request shows it again after the user hid it', ...);
test('a plain progress window does not touch a hidden widget', ...);             // show 없음 → 숨김 그대로, 마일스톤 API 호출 0
// os/windowStore.test.ts
test('an old chat record opening milestones opens progress with show', () => { const id = s().open('milestones', { id: '1' }); expect(win(id)).toMatchObject({ programId: 'progress', params: { id: '1', show: 'milestones' } }); });
// os/layoutMemory.test.ts
test('show is never remembered', () => expect(keptParams('progress', { view: 'dashboard', show: 'milestones' })).toEqual({ view: 'dashboard' }));
test('an old milestones window loses to a saved progress window, whichever is behind', () => {
  // [win('milestones', x 10), win('progress', x 500)] 와 그 반대 차례 모두 → 창 하나, programId 'progress', x 500 });
test('an old milestones window alone becomes a progress window in its place, without show', () => { /* x · y · w · h 그대로, params undefined */ });
test('tablet and phone layouts naming milestones fall back to the first screen', () => {
  expect(readTablet({ v: 1, active: 'milestones' }, 'user')).toBeNull(); expect(readPhone({ v: 1, tab: 'more', sub: 'gantt', more: 'milestones' }, 'user')).toBeNull(); });
// os/agentView.test.ts
test('ui.open_window(milestones) targets progress with show; milestones.read targets progress without it', () => {
  expect(resolveToolTarget('ui.open_window', null, '{"program":"milestones","params":{"id":"3"}}')).toEqual({ programId: 'progress', params: { show: 'milestones', id: '3' } });
  expect(resolveToolTarget('milestones.read', 'milestones').params?.show).toBeUndefined();     // 옛 기록의 도구 이벤트
  expect(resolveToolTarget('milestones.read', null).programId).toBe('progress'); });
// workflow/labels.test.ts — programLabel('milestones') === '공정률'
// chat/Chat.test.tsx — 대화 이벤트 open_window { program: 'milestones', params: { id: '1' }, explicit: true } → 공정률 창이 열린다(지금 open_window 이벤트 시험 옆에)
```
```python
# test_ui_state_api.py
def test_a_saved_layout_naming_the_old_window_is_still_accepted(...): ...   # desktop wins[0].program == "milestones" → 200 · tablet active "milestones" → 200
def test_show_is_not_a_storable_param(...): ...                            # params {"show": "milestones"} → 422
# test_system_prompt.py
def test_program_list_names_the_widget(): ...   # system.md 에 「`progress` 공정률(계획·실적 공정률과 S-커브 · 마일스톤 추적 위젯)」 · 「program `milestones`(공정률 창을 열고 그 위젯을 보이게 한다 — 읽기 전용)」
def test_milestones_guide_is_picked(): 
    for q in ("약속한 날 지키고 있어?", "마일스톤 기한 괜찮아?"): assert context.select_guides(q, context.UiContext(), has_files=False) == ["milestones"]
    assert "milestones" in context.select_guides("", context.UiContext(program="progress"), has_files=False)
    assert "ui__open_window" in guide_text("milestones") and "progress__read" in guide_text("milestones")
# test_first_tools.py — 설명에 「milestones(마일스톤 추적: 공정률 창 안의 위젯」
# test_read_milestones.py — 도구 등록의 program == "progress"
# test_milestone_words.py — LINES 의 open_window.py · system.md 를 켜고 test_the_only_old_words_left_are_search_keywords 를 더한다
```

- [ ] **Step 2:** `npx vitest run src/programs/progress src/os src/programs/workflow src/programs/chat/Chat.test.tsx` · `pytest tests/programs/test_ui_state_api.py tests/agent/test_system_prompt.py tests/tools/test_first_tools.py tests/tools/test_read_milestones.py tests/test_milestone_words.py -q` → FAIL
- [ ] **Step 3: 구현** — 위 시그니처 · 용어 표 74~76. `KEEP.progress` 와 서버 `ParamKey` 는 손대지 않는다. 강조 표시는 색만이 아니게(테두리 굵기 + 배경).
- [ ] **Step 4:** Step 2 의 명령 → PASS · `npm run typecheck` · `npx eslint src` · `ruff check app tests`. 이제 `pytest tests/test_milestone_words.py -q` 가 **모든 줄** PASS.
- [ ] **Step 5: Commit** — `git commit -m "feat(progress): 옛 이름 milestones 를 받는 길 — show=milestones 로 위젯 보이기 · 창 배치 기억 · 에이전트 도구와 안내"`

---

### Task 9: PDF — 11칸과 묶음 머리 둘 `[opus]`

**Files:**
- Modify: `frontend/src/programs/export/pdf/MilestonePages.tsx` · `TablePages.tsx` · `frontend/src/programs/export/export.css`
- Test: `frontend/src/programs/export/pdf/MilestonePages.test.tsx` · `paginate.test.ts` · `recheck.test.tsx`

**Interfaces:**
- Consumes: `format.ts` 의 `COL` · `GROUP_HEAD` · `dash`, 응답의 `plan_delta_text`.
- Produces:

```ts
// TablePages.tsx
export interface ColGroup { label: string; from: number; span: number; tone?: string }
export const TG_H = 18;                                  // 묶음 머리 줄 높이
export function TableSheet<T>(p: { cols: Col<T>[]; rows: T[]; k: number; idOf?(row: T): string; empty?: string; groups?: ColGroup[] }): ReactNode;   // groups 가 있으면 머리 위에 한 줄(th colSpan scope="colgroup", 묶음 밖 칸은 빈 th)
// MilestonePages.tsx — COLS 11칸(화면 가 꼴과 같은 차례): 사유 칸 258 → 176, 「Plan 대비 차이」 칸 82 를 더함(합은 그대로 A4 가로 안쪽 1,047px)
export function planMilestonePages(i: { rows: number; innerH: number; flowH: number; why: boolean }): { bands: Band[]; whyOn: number; total: number };   // 머리 높이 = TH_H + TG_H
```

- [ ] **Step 1: 실패하는 시험**

```ts
test('eleven columns in the screen order under the two group heads', () => {
  // columnheader: 상태 · 마일스톤 · 기한 종류 · 실적·예측 · 기한 · 차이 · Plan · 차이 · 잔여일 · 크리티컬 · 사유, colgroup 머리 「◇ 기한 대비」 · 「─ Plan 대비」 });
test('M1 prints dashes under 기한 대비 and +3일 지연 under Plan 대비', ...);
test('the table still fits A4 landscape without scaling', () => expect(k).toBe(1));
test('the group row is counted when rows are split across pages', () => {
  // planMilestonePages({ rows, innerH, flowH, why }) 의 1쪽 줄 수 == floor((innerH − lead − TH_H − TG_H) / TR_H) — 지금 시험의 수를 이 식으로 });
test('a long reason is ellipsised in its narrower column, the box keeps the full text', ...);
```

- [ ] **Step 2:** `npx vitest run src/programs/export/pdf` → FAIL
- [ ] **Step 3: 구현** — 위 시그니처. 다른 대상의 `TableSheet` 호출은 `groups` 없이 그대로다.
- [ ] **Step 4:** 같은 명령 + `npx vitest run src/programs/export` → PASS · `npm run typecheck` · `npx eslint src`.
- [ ] **Step 5: Commit** — `git commit -m "feat(export): 마일스톤 PDF 표를 화면과 같은 11칸 · 묶음 머리 둘로"`

---

### Task 10: 엑셀 11칸 · 도구 줄의 「Plan 대비」 조각 `[sonnet]`

**Files:**
- Modify: `backend/app/programs/export/book_milestones.py`, `backend/app/tools/data/read_milestones.py`
- Test: `backend/tests/programs/test_export_milestones.py`, `backend/tests/tools/test_read_milestones.py`

**Interfaces:**
- Produces: `MILESTONE_HEAD = ("상태", "마일스톤", "기한 종류", "기한", "실적·예측", "기한 대비(근무일)", "잔여일(달력일)", "Plan", "Plan 대비(근무일)", "크리티컬", "사유")` · `WIDTHS` 11개. 「Plan 대비(근무일)」는 수 칸(`number(r.plan_delta)`). 묶음 머리는 두지 않는다(머리가 한 줄이어야 거르기 · 정렬이 된다). 도구 줄: 「기한 대비 …」 조각 다음에 `Plan 대비 {plan_delta:+d}근무일`(Plan 이 없으면 조각 없음).

- [ ] **Step 1: 실패하는 시험**

```python
def test_sheet_has_eleven_columns_and_a_numeric_plan_delta(...):
    assert head == list(MILESTONE_HEAD) and len(head) == 11
    assert row("M1")[8] == 3 and row("M1")[3] is None and row("M1")[5] is None and row("M1")[6] is None     # 수 칸 · 기한 없는 줄의 빈칸
def test_names_starting_with_equals_stay_text(...): ...     # 지금 시험 그대로(칸 번호만)
def test_row_line_carries_both_bases(...):
    assert "기한 대비 +2근무일 | Plan 대비 +3근무일 | 잔여 19일" in line("M2")
    assert "기한 없음(Plan 2027-03-05) | 실적·예측 2027-03-10 | Plan 대비 +3근무일 |" in line("M1")
def test_result_still_fits_the_output_limit(...): ...        # 지금 시험 그대로 — 줄이 길어져도 한도 안, 뺀 수는 note 에
```

- [ ] **Step 2:** `pytest tests/programs/test_export_milestones.py tests/tools/test_read_milestones.py -q` → FAIL
- [ ] **Step 3: 구현** — 위 값 그대로.
- [ ] **Step 4:** 같은 명령 + `pytest tests/test_milestone_words.py tests/programs/test_export_api.py -q` → PASS · `ruff check app tests`.
- [ ] **Step 5: Commit** — `git commit -m "feat(export): 마일스톤 엑셀 11칸(Plan 대비) · 도구 줄에 두 기준"`

---

### Task 11: 화면 검수 — 격리 사본에서 FHD 스크린샷 `[opus]`

**Files:**
- Create(저장소 밖): `~/reports/chronos_마일스톤위젯_20261202/widget.spec.ts` · `shots/` · `results.json` · `검수.md`
- 다시 쓰기만: `~/reports/chronos_마일스톤_20261201/up.sh` · `shots.sh` · `down.sh` · `seed_kit.py` · `playwright.window.config.ts`(고치지 않는다 — `shots.sh` 는 인자로 받은 spec 을 돌린다)

**Interfaces:**
- Consumes: 격리 사본 `WORK=<scratchpad>/msw API=8217 WEB=5607 bash up.sh`(8217·5607 이 쓰이고 있으면 멈추고 controller 에게 알린다 — 실서버 8210·5600 은 어떤 경우에도 쓰지 않는다) · `$WORK/ids` 의 `late= many= quiet= none=`.

- [ ] **Step 1: 실패하는 점검** — `widget.spec.ts`(1920×1080)가 찍고 **수로 견주는** 것. 넘침 점검은 사진마다: 위젯 카드와 그 안의 표 상자 · 판 · 차트 상자에서 `scrollWidth <= clientWidth`, `document.documentElement.scrollWidth <= 1920`, 카드 안 어떤 글 상자도 카드 밖으로 나가지 않는다.

| 사진 | 상태 | 견줄 것 |
|---|---|---|
| `01_기본.png` | late · 기본 배치(S-커브 1/2 + 위젯 1/2) | 다 꼴: 띠 + 7칸 · 묶음 머리 둘 · 한 문장 = `용어_제안.md` 8-1 목업 · KPI 「· 준공 기한까지 여유 7일」 |
| `02_전체.png` | late · 위젯 「전체」 | 가 꼴 11칸 · 범례 넷 · 머리 설명 한 줄 · 카드 높이 ≥ 560 |
| `03_지연분석.png` | late · 1/2 에서 골조 완료를 누름 | 판 제목 「지연 분석 — 골조 완료」 · 표 2칸 300px · 카드 높이가 01 과 같다 |
| `04_좁은너비.png` | late · 1/3 과 1/4 를 나란히(둘째 탭 대신 배치를 바꿔 두 장) | 라 꼴 4칸 + 띠 / 마 꼴 2칸, 차트 없음 · [내보내기…] 가 남는다 |
| `05_많을때.png` | many · 「전체」와 1/2 | 묶음마다 한 줄 차트 / 한 줄 띠 · 표는 묶음 + 찾기 · 위험한 묶음만 펼침 · 1/2 의 카드 높이 440 |
| `06_편집.png` | late · 배치 편집 | 막대의 안내 「차트: 좁으면 모양만 · 넓으면 이름표」 · 알림 띠 없음 |
| `07_모두기한내.png` | quiet | 초록 한 문장 · ▲ 칩 없음 · 빨간 것 없음 |
| `08_없음.png` | none | 머리와 한 문장(용어 표 36)만 |
| `09_열어줘.png` | late · 위젯을 숨긴 뒤 주소 없이 `window` 에서 `open('milestones')` 을 부름(대화의 `open_window` 이벤트와 같은 길) | 공정률 창이 앞으로 오고 위젯이 켜지고 강조된다 |
| `10_PDF.png` · `11_엑셀미리보기.png` | 위젯의 [내보내기…] | PDF 11칸 · 묶음 머리 · 제목 「— 마일스톤 추적」 / 엑셀 11칸 |
| `12_조건창_스케줄표.png` | 조건 창 · 스케줄 창 | 「마일스톤 기한」 · 「시작 지정일」 · 상태 「앞섬 n일」 |

  상태가 색만으로 전달되지 않는지: 사진 01·05 를 흑백으로 바꾼 것도 한 장씩(`01_기본_흑백.png`) — 상태 모양(▲◐●✓)과 묶음 머리 모양(◇ ─)이 읽힌다.

- [ ] **Step 2:** `WORK=<scratchpad>/msw bash ~/reports/chronos_마일스톤_20261201/up.sh` → 「떠 있음: API 8217 · WEB 5607」
- [ ] **Step 3:** `WORK=<scratchpad>/msw SHOTS=~/reports/chronos_마일스톤위젯_20261202/shots bash ~/reports/chronos_마일스톤_20261201/shots.sh ~/reports/chronos_마일스톤위젯_20261202/widget.spec.ts` → 모든 점검 통과, `results.json` 에 사진마다 넘침 수 0. 넘치는 것이 있으면 그 Task(5·6·7·9)의 CSS · 칸 폭을 고치고(고침은 그 파일만 따로 커밋 `fix(progress): …`) 다시 찍는다 — 세 번까지.
- [ ] **Step 4:** `bash ~/reports/chronos_마일스톤_20261201/down.sh`(같은 `WORK`) → pid 가 모두 내려갔는지, `lsof -iTCP:8217 -sTCP:LISTEN` · `:5607` 이 비었는지 확인.
- [ ] **Step 5:** `검수.md` — 사진 목록 · 사진마다 견준 것과 결과 · 시안 B / `용어_제안.md` 8절과 다른 곳(설계가 다르게 정한 것은 그렇다고 적는다) · 남은 흠. 저장소에는 커밋하지 않는다(사진은 저장소 밖). PM 이 볼 것은 이 폴더다.

---

### Task 12: 전체 확인 — 시험 · 화면 묶음 · 업데이트 내역 `[sonnet]`

**Files:**
- Modify: `backend/app/web/`(빌드 산출물 — `scripts/build-web.sh` 만), `deploy/updates.jsonl`(한 줄 더함)

- [ ] **Step 1: 백엔드 전체** — `cd backend && .venv/bin/python -m pytest -q --basetemp=<scratchpad>/pt 2>&1 | tee ~/reports/chronos_마일스톤위젯_20261202/full_backend_<짧은 커밋>.log; rm -rf <scratchpad>/pt` → 실패는 기준선 3건(outreach)뿐. `ruff check app tests` 깨끗.
- [ ] **Step 2: 화면 전체** — `cd frontend && npx vitest run && npm run typecheck && npx eslint src` → 모두 통과(경고는 줄 수 권장뿐). `python scripts/check_lines.py .` · `bash scripts/check_secrets.sh` 통과.
- [ ] **Step 3: 남은 옛 말** — `pytest tests/test_milestone_words.py -q` PASS 를 로그에 남기고, 설계 3-14 의 grep 을 부록 1 의 범위로 한 번 손으로 돌려 결과(주석 · `context.py` 의 찾는 말 · 별칭 설명뿐)를 `검수.md` 에 붙인다.
- [ ] **Step 4: 화면 묶음** — `bash scripts/build-web.sh` → 끝난 뒤 `git status --short backend/app/web | head` 로 산출물만 바뀌었는지 본다. `git add backend/app/web && git commit -m "build(web): 마일스톤 추적 위젯 · 실무 용어를 담은 화면 묶음"`
- [ ] **Step 5: 업데이트 내역** — `deploy/updates.jsonl` 끝에 한 줄(지난 줄은 고치지 않는다). 열쇠는 지금 줄과 같다(`at` · `commit`(Step 4 의 커밋) · `title` · `notice` · `added` · `fixed` · `safety`).
  - `title`: 「마일스톤 창을 공정률 창의 「마일스톤 추적」 위젯으로 합쳤습니다」
  - `added`: 「공정률 창의 「마일스톤 추적」 위젯이 기한 대비와 Plan 대비를 한 표에서 나란히 보입니다. 마일스톤 창은 이 위젯으로 합쳤습니다(위젯 너비를 「전체」로 하면 예전 창과 같은 화면입니다)」
  - `fixed`: 「마일스톤 화면의 말을 실무 용어로 바꿨습니다(약속 → 기한, 기준 계획 → Plan, 늦을 전망 → 지연 전망, 빠듯함 → 여유 부족, 까닭 → 사유). 조건 창의 「시작 못 박기」는 「시작 지정일」, 스케줄표의 「선행 n일」은 「앞섬 n일」입니다」
  - `notice`: 저장해 둔 위젯 배치는 그대로이며(1/3 이던 위젯은 좁은 꼴로 보인다 — 넓히려면 배치 편집), 「마일스톤 창을 열어 줘」는 공정률 창을 열고 위젯을 켠다는 것. `safety`: 빈 목록.
  - `git add deploy/updates.jsonl && git commit -m "docs: 업데이트 내역 — 마일스톤 추적 위젯 · 실무 용어"`
- [ ] **Step 6: 보고** — PR 보고서(`~/reports/pr_YYYYMMDD_HHMM.md` · `.diff` · `_commits.txt`): 요약 · diff 경로 · 영향(바꾼 함수를 부르는 곳의 실제 grep 출력) · 시험 로그 · 검토 요청(아래 「PM 에게 물을 것」 포함). **배포는 하지 않는다** — PM 승인 뒤 따로.

---

## 계획에서 정한 것

- **설계 9절의 3·4 묶음을 부록 2 대로 합치되, 검토 단위로는 셋으로 나눴다:** 제자리에서 꼴 배우기(Task 5·6) → 옮기고 없애기(Task 7) → 옛 이름 받기(Task 8). Task 5·6 뒤의 창은 「전체」 위젯과 같은 화면이라 Task 7 의 차이(diff)는 옮김 · 카드 · 등록뿐이다.
- **남은 옛 말을 잡는 시험을 저장소에 둔다**(`backend/tests/test_milestone_words.py`). 설계 3-14 는 손으로 돌리는 grep 이지만, 다음에 누가 옛 말을 다시 넣는 것을 막으려면 시험이어야 한다. 주석은 빼고 본다(설계가 주석을 허용).
- **화면 시험 자료를 서버 응답과 견주는 시험을 둔다**(`test_milestone_fixtures.py`, 쓰기 겸함). 저장소에 자료를 만드는 스크립트가 없었다.
- **조건 창의 `deadline_label` 은 조건 API 응답에 싣는다**(`ConditionsOut.deadline_label`). 조건 창은 일정 틀(`ScheduleFrame`)을 쓰지 않아 `view.display` 를 읽을 수 없다.
- **`plum` 타일 색은 지운다.** 쓰는 곳이 마일스톤 창의 매니페스트뿐이다(사용자가 고르는 아이콘 색 목록에 없다).
- **도구 목록의 별칭은 상수 `ALIASES` 로 드러낸다.** 「에이전트가 여는 프로그램 = 화면에 등록한 프로그램」을 견주는 시험이 별칭을 알아야 한다.

## 설계와 코드가 어긋나는 곳

1. 설계 머리의 브랜치는 `fix/flow-test-r1` 이지만 지금 체크아웃된 것은 `fix/upload-hardening` 이다(줄 번호는 같다 — 확인함). 계획은 「지금 체크아웃된 브랜치」로 적었다.
2. `os/registry.ts` 의 `SCHEDULE_TABS` 는 옛 주소 풀기와 Dock 옮김(`SCHEDULE_TOOLS`)에 함께 쓰인다. 설계 6절대로 표에서 `milestones` 를 빼면 부록 4 의 `schedule?tab=milestones` 가 「스케줄」로 풀린다 → `resolveProgram` 이 그 탭을 따로 받는다(Task 7).
3. `backend/tests/tools/test_first_tools.py` 가 「도구의 프로그램 목록 = 화면 등록 목록」을 견준다. 설계는 「그런 시험이 있으면 고친다」고만 했다 → `ALIASES`(Task 7).
4. 설계 3-14 의 grep 은 `frontend/src/programs/progress` 를 통째로 훑지만 부록 1 이 막았다. 옮긴 뒤의 범위는 `programs/progress/milestones/` 와 `KpiRow.tsx` 다.
5. 부록 3 의 「지연 n일도 부호 없이」: 지금 화면 · CSV · 엑셀은 「지연 +4일」이다. 계획은 부록대로 「지연 4일」로 맞춘다(Task 4) — 스케줄표의 CSV 내보내기 글도 함께 바뀐다.
6. 설계 5-2 는 폭을 `programs/progress/useWidth.ts` 로 잰다고 했는데 `MilestonesTab.tsx` 안에 같은 이름의 사본이 있다 → 옮길 때 사본을 지우고 공정률의 것을 쓴다(Task 7).

## PM 에게 물을 것

1. 스케줄표의 「지연 +4일」이 「지연 4일」이 된다(위 5번). 부록의 판정대로 가지만 눈에 띄는 변화라 알린다 — 「지연」만 부호를 남기려면 Task 4 의 두 줄이다.
2. Task 11 의 사진 폴더(`~/reports/chronos_마일스톤위젯_20261202/`)를 보고 꼴 경계(1,200 · 860 · 580 · 360)와 위젯 높이 440px 을 확정해 달라 — 설계가 ±40px 을 구현자에게 맡긴 값이다.

## 자기 검토

- **설계 대조:** 1·2절(목표 · 실패 조건) → Review Focus 와 Task 7·8 / 3절(용어 86줄 + 부록 5) → 용어 표 전부에 Task 번호 / 4절(칸 · `days_left` · 이름 안 바꿈) → Task 1·2 / 5절(자리 · 꼴 · 높이 · 판 · 연결 · 머리 · 읽기) → Task 5·6·7 / 6절(없애기 · 옮기기 · 별칭 · 시험) → Task 7·8 / 7절 → Task 9·10 / 9절의 차례 → Task 순서(서버 칸 → 용어 → 위젯 · 창 → 내보내기) / 3-14 · 화면 확인 → 시험 + Task 11·12. 빠진 것: 없음. 설계가 「하지 않는다」고 한 것은 맨 위 「이 계획에 없는 것」에 옮겼다.
- **걸음 훑기:** 모든 시험 걸음에 이름과 단언이 있고, 구현 걸음은 시그니처와 설계가 못 박은 값만 적었다. 본문을 적은 곳은 없다. 구현자에게 남긴 선택은 설계가 맡긴 것뿐이다(칸 폭 · 강조 표시 모양 · 경계 ±40).
- **이름 맞춤:** `deadline_delta_text` · `plan_delta_text` · `kind_label` · `deadline_label_of` · `Shape` · `SHAPE_COLS` · `chartOf` · `panelOf` · `PANEL_COLS` · `scrollRowIntoBox` · `MilestoneWidget` · `showWidget` · `useShowWidget` · `SHOW_MILESTONES` · `ALIASES` · `ColGroup` · `TG_H` 는 처음 정의한 Task 와 쓰는 Task 에서 같은 꼴이다. `format.ts` 의 `SCOPE`(화면 글)와 시험 파일의 `SCOPE`(파일 목록)는 서로 다른 파일의 다른 것이다.
- **Review Focus:** 여섯 줄 모두 시험 이름과 맡은 Task 가 적혀 있다.
- **분량:** 설계 470줄에 계획 880줄 남짓(약 1.9배)이다. 그 가운데 110줄이 요구된 용어 표(설계 3절을 Task 번호와 함께 옮긴 것)이고, 코드 블록은 시그니처와 단언뿐이다 — 본보기 계획 둘(830 · 853줄)과 같은 크기다.
