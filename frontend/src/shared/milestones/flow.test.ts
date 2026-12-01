import { expect, test } from 'vitest';
import {
  AXIS_Y, flowSpan, GROUP_NAME_W, GROUP_ROW, labelW, layoutGroups, layoutOne, MAX_TIERS, monthTicks, PAD, TOP, xOf,
  type Mark, type Span,
} from './flow';
import type { MilestoneRow } from './milestonesApi';
import { M, MANY, NONE, row } from './testKit';

const SPAN = { start: '2027-03-01', end: '2027-12-31' };

/** 같은 날(약속·예상 모두 3/31)의 줄 n개 — 이름표가 모두 겹친다. */
const sameDay = (n: number): MilestoneRow[] =>
  Array.from({ length: n }, (_, i) => ({ ...row('M3'), id: `S${i}`, name: `같은 날 ${i + 1}`, promise: '2027-03-31', delta: 0 }));

/** 약속·예상이 모두 day 인 줄. */
const rowAt = (day: string): MilestoneRow => ({ ...row('M3'), promise: day, forecast: day, delta: 0 });

/** 모든 좌표가 유한하고 [lo, hi] 안. */
function inRange(marks: Mark[], lo: number, hi: number) {
  for (const m of marks) {
    for (const x of [m.xf, m.xp]) {
      if (x === null) continue;
      expect(Number.isFinite(x)).toBe(true);
      expect(x).toBeGreaterThanOrEqual(lo);
      expect(x).toBeLessThanOrEqual(hi);
    }
  }
}

test('x is linear between the pads', () => {
  expect(xOf(SPAN, 1028, '2027-03-01')).toBe(14);
  expect(xOf(SPAN, 1028, '2027-12-31')).toBe(1014);
  expect(xOf(SPAN, 1028, '2027-06-30')).toBeCloseTo(14 + (121 / 305) * 1000, 3);
  expect(xOf(SPAN, 1028, '2027-03-01', GROUP_NAME_W)).toBe(GROUP_NAME_W + PAD);
});

test('a one-day span does not divide by zero', () => { // Review Focus 5
  expect(Number.isFinite(xOf({ start: '2027-03-01', end: '2027-03-01' }, 800, '2027-03-01'))).toBe(true);
  const one: Span = { start: '2027-03-31', end: '2027-03-31' };
  const { marks, tierGap } = layoutOne(sameDay(2), one, 800);
  expect(marks).toHaveLength(2);
  inRange(marks, PAD, 800 - PAD);
  expect(Number.isFinite(tierGap)).toBe(true);
});

test('span modes', () => {
  expect(flowSpan({ span: { start: '2027-03-01', finish: '2027-04-09' }, data_date: '2027-03-03' }, 'all')).toEqual({ start: '2027-03-01', end: '2027-04-30' });
  expect(flowSpan({ span: { start: '2027-03-01', finish: '2027-12-17' }, data_date: '2027-06-30' }, 'next3')).toEqual({ start: '2027-06-01', end: '2027-09-30' });
  expect(flowSpan({ span: { start: '2027-03-15', finish: '2028-02-03' }, data_date: '2027-11-30' }, 'next3')).toEqual({ start: '2027-11-01', end: '2028-02-29' });
});

test('month ticks', () => {
  expect(monthTicks({ start: '2027-11-01', end: '2028-01-31' }).map((t) => t.label)).toEqual(['11월', '12월', '2028.1월']);
  expect(monthTicks({ start: '2027-11-01', end: '2028-01-31' }).map((t) => t.date)).toEqual(['2027-11-01', '2027-12-01', '2028-01-01']);
});

test('label width counts hangul as one em and the rest as 0.6', () => {
  expect(labelW('골조 완료', 10)).toBeCloseTo(4 * 10 + 6, 6);
  expect(labelW('3/22', 12)).toBeCloseTo(4 * 12 * 0.6, 6);
});

test('overlapping labels step down and the fifth has no label', () => { // Review Focus 5
  const { marks, tiers, tierGap } = layoutOne(sameDay(6), SPAN, 1028);
  expect(marks.map((m) => m.tier)).toEqual([0, 1, 2, 3, null, null]);
  expect(tiers).toBe(MAX_TIERS);
  expect(tierGap).toBe(Math.min(60, (AXIS_Y - TOP - 36) / 3));
  inRange(marks, PAD, 1028 - PAD);
});

test('names carry the glyph and the second line is the sub label', () => {
  const { marks } = layoutOne(M.rows, flowSpan(M, 'all'), 1200);
  expect(marks.map((m) => m.row.id)).toEqual(['M1', 'M2', 'M3']); // min(◇, ◆) 차례
  expect(marks.map((m) => m.name)).toEqual(['▲ 기초 완료', '▲ 골조 완료', '◐ 준공']);
  expect(marks[1].sub).toBe('◇3/22 → ◆3/24 · 2일 늦음');
});

test('a mark at the right edge puts its label on the left', () => {
  expect(layoutOne([rowAt('2027-12-30')], SPAN, 1028).marks[0].side).toBe('left');
  expect(layoutOne([rowAt('2027-03-02')], SPAN, 1028).marks[0].side).toBe('right');
});

test('the axis height is a parameter and the gap shrinks with it', () => { // P5
  expect(layoutOne(sameDay(4), SPAN, 1028, 200).tierGap).toBe(Math.min(60, (200 - TOP - 36) / 3));
  expect(layoutOne(sameDay(4), SPAN, 1028, 40).tierGap).toBe(0); // 축이 아주 낮아도 음수 간격 없음
});

test('rows outside the span are not laid out', () => { // Review Focus 5
  const next3 = flowSpan(MANY, 'next3'); // 기준일 3/1 → 3/1 ~ 6/30
  const ids = layoutOne(MANY.rows, next3, 1028).marks.map((m) => m.row.id);
  expect(ids).toHaveLength(17);
  expect(ids).not.toContain('K18');
  expect(ids).not.toContain('K19');
  // 약속일이 완료일 1년 뒤 — ◇ 은 기간 밖이라 놓지 않고, 좌표는 모두 기간 안·유한
  const far = { ...row('M3'), promise: '2028-04-09', delta: -260 };
  const { marks } = layoutOne([far], flowSpan(M, 'all'), 1028);
  expect(marks).toHaveLength(1);
  expect(marks[0].xp).toBeNull();
  inRange(marks, PAD, 1028 - PAD);
});

test('group lanes label only the risky rows', () => {
  const { lanes, height } = layoutGroups(MANY, MANY.rows, flowSpan(MANY, 'all'), 1200);
  expect(lanes.map((l) => l.group.name)).toEqual(['토공', '기초', '지하', '골조', '외장']);
  expect(lanes.map((l) => l.y)).toEqual([20, 64, 108, 152, 196]);
  expect(lanes.map((l) => l.marks.length)).toEqual([4, 4, 4, 4, 3]);
  const labelled = lanes.flatMap((l) => l.marks).filter((m) => m.tier !== null);
  expect(labelled.length).toBeGreaterThan(0);
  expect(labelled.every((m) => m.row.status === 'late' || m.row.status === 'tight')).toBe(true);
  expect(height).toBe(20 + 5 * GROUP_ROW + 28);
  for (const l of lanes) inRange(l.marks, GROUP_NAME_W + PAD, 1200 - PAD);
});

test('labels in a lane that would overlap go below, then become dots', () => {
  const lane = (rows: MilestoneRow[]) => layoutGroups({ ...M, groups: [M.groups[0]] }, rows, SPAN, 1028).lanes[0].marks;
  const late = (id: string): MilestoneRow => ({ ...row('M1'), id, promise: '2027-06-01', forecast: '2027-06-04' });
  expect(lane([late('a'), late('b'), late('c')]).map((m) => [m.tier, m.below])).toEqual([[0, false], [0, true], [null, false]]);
});

test('the lane height is a parameter', () => { // P5 — PDF 는 묶음 줄을 낮게
  const { lanes, height } = layoutGroups(MANY, MANY.rows, flowSpan(MANY, 'all'), 1200, 28);
  expect(lanes.map((l) => l.y)).toEqual([20, 48, 76, 104, 132]);
  expect(height).toBe(20 + 5 * 28 + 28);
});

test('no milestones lays out nothing', () => {
  expect(layoutOne(NONE.rows, flowSpan(NONE, 'all'), 1028).marks).toEqual([]);
  expect(layoutGroups(NONE, NONE.rows, flowSpan(NONE, 'all'), 1028)).toEqual({ lanes: [], height: 48 });
});
