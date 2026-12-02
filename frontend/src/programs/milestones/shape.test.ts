// 너비별 꼴 다섯(설계 5-2 의 가 · 나 · 다 · 라 · 마)과 꼴마다의 칸 꾸러미 · 묶음 머리 둘.
import { expect, test } from 'vitest';
import { GROUPS, SHAPE_COLS, SHAPE_MIN, shapeOf, type ColKey } from './shape';

test.each([[1200, 'a'], [1199, 'b'], [860, 'b'], [859, 'c'], [580, 'c'], [579, 'd'], [360, 'd'], [359, 'e']])('shapeOf(%i) is %s', (w, s) => expect(shapeOf(w)).toBe(s));

// 경계마다 −1 · 그대로 · +1(경계 값은 SHAPE_MIN 에서 읽는다 — 옮기면 이 시험이 함께 따라간다).
test.each([
  ['a', 'b'], ['b', 'c'], ['c', 'd'], ['d', 'e'],
] as const)('around SHAPE_MIN.%s: one pixel below is %s', (s, below) => {
  const at = SHAPE_MIN[s];
  expect([shapeOf(at - 1), shapeOf(at), shapeOf(at + 1)]).toEqual([below, s, s]);
});

test('the thresholds are the design values', () => expect(SHAPE_MIN).toEqual({ a: 1200, b: 860, c: 580, d: 360 }));

test('very wide and very narrow ends', () => {
  expect(shapeOf(3840)).toBe('a');
  expect(shapeOf(0)).toBe('e');
});

test('column sets', () => expect(Object.values(SHAPE_COLS).map((c) => c.length)).toEqual([11, 9, 7, 4, 2]));

test('every shape but 마 keeps both delta columns', () => {
  for (const s of ['a', 'b', 'c', 'd'] as const) expect(SHAPE_COLS[s]).toEqual(expect.arrayContaining(['deadlineDelta', 'planDelta']));
  expect(SHAPE_COLS.e).toEqual(['status', 'name']);
});

test('each shape lists its columns in the order of 가', () => {
  expect(SHAPE_COLS.a).toEqual(['status', 'name', 'kind', 'forecast', 'deadline', 'deadlineDelta', 'plan', 'planDelta', 'left', 'critical', 'reason']);
  expect(SHAPE_COLS.b).toEqual(['status', 'name', 'kind', 'forecast', 'deadline', 'deadlineDelta', 'plan', 'planDelta', 'critical']);
  expect(SHAPE_COLS.c).toEqual(['status', 'name', 'forecast', 'deadline', 'deadlineDelta', 'plan', 'planDelta']);
  expect(SHAPE_COLS.d).toEqual(['status', 'name', 'deadlineDelta', 'planDelta']);
  for (const cols of Object.values(SHAPE_COLS)) {
    const at = cols.map((k: ColKey) => SHAPE_COLS.a.indexOf(k));
    expect(at).toEqual([...at].sort((x, y) => x - y));
  }
});

test('two groups: 기한 · 차이 under the deadline, Plan · 차이 under the plan', () => {
  expect(GROUPS).toEqual([
    { key: 'deadline', cols: ['deadline', 'deadlineDelta'] },
    { key: 'plan', cols: ['plan', 'planDelta'] },
  ]);
});
