import { expect, test } from 'vitest';
import {
  CHIP, chartTitle, chipShort, COL, CRITICAL_TIP, dash, daysLeftText, DEADLINE_NOTE, EXPORT_OPTIONS, forecastText, forecastWord, GROUP_HEAD,
  BAND_HINT, groupNote, LEGEND, LEGEND_SHORT, md, mdDot, openDelays, PLAN_TIP, promiseWord, rowSub, SCOPE, STATUS_LEGEND, subLabel, TONE, WHY, whyBoxTitle, whyTitle,
} from './format';
import type { MilestoneRow } from './milestonesApi';
import { M, row } from './testKit';

/** 끝난 줄 — 서버 status_text 그대로(R3: Plan 줄은 「완료 · Plan 대로」). */
const done = (status_text: string, forecast = '2027-03-10'): MilestoneRow => ({
  ...row('M1'), done: true, status: 'done', glyph: '✓', forecast, days_left: null, status_text,
});

// Task 3: 차이 글은 서버 글(deadline_delta_text · plan_delta_text) — 화면은 deltaText 로 다시 만들지 않고 null 만 「—」로.
test('the table draws the server texts and a dash for null', () => {
  expect(dash(row('M1').deadline_delta_text)).toBe('—');
  expect(dash(row('M2').deadline_delta_text)).toBe('+2일 초과');
  expect(dash(row('M3').deadline_delta_text)).toBe('여유 7일');
  expect(dash(row('M1').plan_delta_text)).toBe('+3일 지연');
});

// Task 3: 끝 조각은 표의 차이 글과 같은 서버 글(기한 줄은 기한 대비, 기한 없는 줄은 Plan 대비).
test('the chart sub label ends with the same server text as the table', () => {
  expect(subLabel(row('M2'))).toBe('◇3/22 → ◆3/24 · +2일 초과');
  expect(subLabel(row('M1'))).toContain('+3일 지연');
  expect(subLabel(row('M3'))).toBe('◆3/31 · ◇4/9 · 여유 7일');
});

test('titles', () => {
  expect(whyTitle(row('M2'))).toBe('지연 분석 — 골조 완료');
  expect(whyTitle(row('M3'))).toBe('여유 부족 분석 — 준공');
  expect(whyTitle({ ...row('M3'), status: 'ok' })).toBe('준공');
  expect(whyBoxTitle(row('M2'))).toBe('▲ 골조 완료 — 지연 분석');
  expect(whyBoxTitle(row('M3'))).toBe('◐ 준공 — 여유 부족 분석');
  expect(chartTitle(true, 19, '')).toBe('마일스톤 차트 — 묶음마다 한 줄(19개)');
  expect(chartTitle(false, 3, '2027년 3월 ~ 4월')).toBe('마일스톤 차트 — 2027년 3월 ~ 4월');
  expect(groupNote({ code: '4', name: '골조', total: 4, late: 3, tight: 1 })).toBe('4개 · 지연 전망 3 · 여유 부족 1');
  expect(groupNote({ code: '1', name: '토공', total: 4, late: 0, tight: 0 })).toBe('4개');
});

// Task 5: 묶음 안 칸 이름 「차이」(용어 표 19)를 COL 끝에 더했다 — 10 → 11. Fix round 1: 숨은 칸 풀이 · 「차이」 접근 이름에 쓰는 「Plan 대비」 — 12.
test('screen-only words live here', () => {
  expect(Object.values(COL)).toEqual(['상태', '마일스톤', '기한 종류', '실적·예측', '기한', '기한 대비', 'Plan', '잔여일', '크리티컬', '사유', '차이', 'Plan 대비']);
  expect(CHIP).toEqual({ all: '모두', late: '▲ 지연 전망', tight: '◐ 여유 부족', ok: '● 기한·계획 내', done: '✓ 완료' });
  expect(LEGEND).toEqual(['기한(없으면 Plan)', '예측(완료는 실적)', '기한 초과', '기한까지 여유']);
  expect(DEADLINE_NOTE).toBe('기한 = 날짜 조건의 날, 없으면 Plan 과 비교');
  expect(STATUS_LEGEND).toBe('▲ 지연 전망 · ◐ 여유 부족(기한까지 여유 7근무일 이하) · ● 기한·계획 내 · ✓ 완료 — 기한 = 날짜 조건의 날, 없으면 Plan 과 비교');
  expect(CRITICAL_TIP).toBe('크리티컬 패스 위의 마일스톤 — 늦으면 전체 완료도 늦어집니다');
  expect(openDelays(1, ['골조 공사'])).toBe('열린 지연 사건 1건(골조 공사) — 예측에 아직 반영 안 됨');
});

test('dates are only reshaped', () => {
  expect([md('2027-03-22'), md('2027-12-01')]).toEqual(['3/22', '12/1']);
  expect([mdDot('2027-03-22'), mdDot(null)]).toEqual(['03.22', '—']);
});

// Task 2·3: 기한 없는 줄(M1)은 서버가 잔여일을 주지 않는다(null → 「—」).
test('days left and forecast come from the server row', () => {
  expect(daysLeftText(row('M2'))).toBe('19일');
  expect(daysLeftText(row('M1'))).toBe('—');
  expect(daysLeftText({ ...row('M2'), days_left: -3 })).toBe('3일 지남');
  expect(daysLeftText(done('완료 · 3일 지연'))).toBe('—');
  expect(daysLeftText({ ...row('M2'), days_left: null })).toBe('—');
  expect(forecastText(row('M3'))).toBe('03.31');
  expect(forecastText(done('완료 · 3일 지연', '2027-03-24'))).toBe('03.24 실적');
});

// Task 3: 끝난 줄은 서버 상태 글의 「완료 · 」 뒤 조각(용어 표 26 — DONE_HEAD).
test('second label line for every kind of row', () => {
  expect(subLabel(done('완료 · 3일 지연'))).toBe('3/10 3일 지연');
  expect(subLabel(done('완료 · Plan 대로'))).toBe('3/10 Plan 대로'); // R3
  expect(subLabel(done('완료'))).toBe('3/10'); // 기한 없이 완료 — 날짜만
  expect(subLabel({ ...row('M1'), promise: null, delta: null, plan_delta_text: null, status: 'planned', status_text: 'Plan 없음' })).toBe('◆3/10');
  expect(subLabel({ ...row('M3'), promise: '2027-03-31', delta: 0, deadline_delta_text: '당일' })).toBe('◇◆ 3/31 당일');
});

// Task 3: 「당일」도 서버 글 — 날짜 글이 아니라 서버 근무일 대비로 정해진 글을 그대로 쓴다.
test('"당일" follows the server text, not the date text', () => { // 기한이 쉬는 날(토 4/3) · 예측 금 4/2 → 근무일 대비 0
  expect(subLabel({ ...row('M3'), promise: '2027-04-03', forecast: '2027-04-02', delta: 0, deadline_delta_text: '당일' })).toBe('◆4/2 · ◇4/3 · 당일');
});

// Task 5: 묶음 머리 둘(모양 + 글) · 묶음 안 「차이」 · Plan 풀이 · 좁은 거르기(용어 표 8 · 9 · 19 · 59 · 62).
test('group heads, the in-group delta name, the Plan tip and the short scope', () => {
  expect(GROUP_HEAD).toEqual({ deadline: '◇ 기한 대비', plan: '─ Plan 대비', deadlineShort: '◇ 기한', planShort: '─ Plan' });
  expect(COL.delta).toBe('차이');
  expect(PLAN_TIP).toBe('Plan = 승인된 기준 일정(계획 변경을 승인할 때마다 다시 고정)');
  expect(SCOPE.onlyShort).toBe('기한만');
});

// Task 5: 라 꼴 둘째 줄(날짜) — 기한이 있으면 기한, 없으면 Plan. 값이 없는 조각은 뺀다. 완료한 줄은 「실적」(용어 표 45 와 같은 낱말).
test('rowSub dates: deadline or Plan, then the forecast', () => {
  expect(rowSub(row('M2'), 'dates')).toBe('기한 3/22 · 예측 3/24');
  expect(rowSub(row('M1'), 'dates')).toBe('Plan 3/5 · 예측 3/10');
  expect(rowSub(row('M3'), 'dates')).toBe('기한 4/9 · 예측 3/31');
  expect(rowSub(done('완료 · 3일 지연', '2027-03-24'), 'dates')).toBe('Plan 3/5 · 실적 3/24');
  expect(rowSub({ ...row('M1'), plan: null }, 'dates')).toBe('예측 3/10');
});

// Task 5: 마 꼴 둘째 줄(두 기준) — 서버 차이 글에 모양 ◇ · ─ 를 붙이기만 한다. 값이 없는 조각은 뺀다.
// Task 6 fix round 1(M-2 · R-19): 값이 없는 기준도 빼지 않고 「—」로 — 두 기준이 줄마다 늘 남는다(가~라 표의 「—」 칸과 같다).
test('rowSub deltas: both bases with their glyphs, a missing one as a dash', () => {
  expect(rowSub(row('M2'), 'deltas')).toBe('◇ +2일 초과 · ─ +3일 지연');
  expect(rowSub(row('M1'), 'deltas')).toBe('◇ — · ─ +3일 지연');
  expect(rowSub(row('M3'), 'deltas')).toBe('◇ 여유 7일 · ─ +3일 지연');
  expect(rowSub({ ...row('M1'), plan_delta_text: null }, 'deltas')).toBe('◇ — · ─ —');
});

test('a narrow chip keeps the glyph only; 모두 stays a word', () => {
  expect(Object.values(CHIP).map(chipShort)).toEqual(['모두', '▲', '◐', '●', '✓']);
});

// Task 5(R-16): 부품에 직접 적혀 있던 낱말을 여기로 — 지연 분석 날짜 줄 · 여유 부족 분석 · PDF 옵션 글.
test('date words, analysis titles and the PDF option labels live here', () => {
  expect([promiseWord(row('M1')), promiseWord(row('M2'))]).toEqual(['Plan', '기한']);
  expect([forecastWord(row('M2')), forecastWord(done('완료 · 3일 지연'))]).toEqual(['예측', '실적']);
  expect(WHY.tight).toBe('여유 부족 분석');
  expect(EXPORT_OPTIONS).toEqual({ plan: '기한 없는 마일스톤(Plan 비교)도 넣기', done: '완료한 것 넣기', why: '지연 분석 상자 넣기' });
});

test('every status has a tone class', () => {
  expect(TONE).toEqual({ late: 'is-late', tight: 'is-tight', ok: 'is-ok', done: 'is-done', planned: 'is-planned' });
  expect(M.rows.map((r) => TONE[r.status])).toEqual(['is-late', 'is-late', 'is-tight']);
});

// Task 6: 좁은 꼴의 범례(용어 표 57) · 띠 안내(용어 표 53) · 판을 닫는 단추 이름(표를 대신할 때는 표로 돌아간다는 말).
test('band words: the short legend, the hint and the way back to the table', () => {
  expect(LEGEND_SHORT).toBe('◇ 기한 ◆ 예측 ━ 기한 초과 ┅ 여유');
  expect(BAND_HINT).toBe('◆를 누르면 지연 분석');
  expect([WHY.close, WHY.back]).toEqual(['닫기', '표로 돌아가기']);
});
