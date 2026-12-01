import { expect, test } from 'vitest';
import { daysLeftText, deltaText, forecastText, md, mdDot, subLabel, TONE } from './format';
import type { MilestoneRow } from './milestonesApi';
import { M, row } from './testKit';

/** 끝난 줄 — 서버 status_text 그대로(R3: 기준 계획 줄은 「계획대로」). */
const done = (status_text: string, forecast = '2027-03-10'): MilestoneRow => ({
  ...row('M1'), done: true, status: 'done', glyph: '✓', forecast, days_left: null, status_text,
});

test('format', () => {
  expect([deltaText(null), deltaText(0), deltaText(2), deltaText(-7)]).toEqual(['—', '그날', '+2일 늦음', '7일 일찍']);
  expect(subLabel(row('M2'))).toBe('◇3/22 → ◆3/24 · 2일 늦음');
  expect(subLabel(row('M3'))).toBe('◆3/31 · ◇4/9 · 여유 7일');
});

test('dates are only reshaped', () => {
  expect([md('2027-03-22'), md('2027-12-01')]).toEqual(['3/22', '12/1']);
  expect([mdDot('2027-03-22'), mdDot(null)]).toEqual(['03.22', '—']);
});

test('days left and forecast come from the server row', () => {
  expect(daysLeftText(row('M2'))).toBe('19일');
  expect(daysLeftText({ ...row('M2'), days_left: -3 })).toBe('3일 지남');
  expect(daysLeftText(done('끝남 · 3일 늦게'))).toBe('—');
  expect(daysLeftText({ ...row('M2'), days_left: null })).toBe('—');
  expect(forecastText(row('M3'))).toBe('03.31');
  expect(forecastText(done('끝남 · 3일 늦게', '2027-03-24'))).toBe('03.24 실적');
});

test('second label line for every kind of row', () => {
  expect(subLabel(done('끝남 · 3일 늦게'))).toBe('3/10 3일 늦게');
  expect(subLabel(done('끝남 · 계획대로'))).toBe('3/10 계획대로'); // R3
  expect(subLabel(done('끝남'))).toBe('3/10'); // 약속일 없이 끝남 — 날짜만
  expect(subLabel({ ...row('M1'), promise: null, delta: null, status: 'planned', status_text: '예정' })).toBe('◆3/10');
  expect(subLabel({ ...row('M3'), promise: '2027-03-31', delta: 0 })).toBe('◇◆ 3/31 그날');
});

test('"그날" follows the server delta, not the date text', () => { // 약속일이 쉬는 날(토 4/3) · 예상 금 4/2 → 근무일 대비 0
  expect(subLabel({ ...row('M3'), promise: '2027-04-03', forecast: '2027-04-02', delta: 0 })).toBe('◆4/2 · ◇4/3 · 그날');
  expect(deltaText(0)).toBe('그날'); // 표의 약속 대비 칸과 같은 말
});

test('every status has a tone class', () => {
  expect(TONE).toEqual({ late: 'is-late', tight: 'is-tight', ok: 'is-ok', done: 'is-done', planned: 'is-planned' });
  expect(M.rows.map((r) => TONE[r.status])).toEqual(['is-late', 'is-late', 'is-tight']);
});
