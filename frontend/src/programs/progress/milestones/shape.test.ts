// 너비별 꼴 다섯(설계 5-2 의 가 · 나 · 다 · 라 · 마)과 꼴마다의 칸 꾸러미 · 묶음 머리 둘.
import { expect, test } from 'vitest';
import { chartOf, GROUPS, PANEL_COLS, PANEL_MIN, panelOf, SHAPE_COLS, SHAPE_MIN, shapeOf, type ColKey } from './shape';

// 사진 r2(R-42): 가 꼴 경계 1,200 → 1,180 — FHD 에서 창을 2/3 로 두면 위젯이 1,194px(막대 자리 15px)라 가 꼴(11칸)이어야 한다
test.each([[1194, 'a'], [1180, 'a'], [1179, 'b'], [860, 'b'], [859, 'c'], [580, 'c'], [579, 'd'], [360, 'd'], [359, 'e']])('shapeOf(%i) is %s', (w, s) => expect(shapeOf(w)).toBe(s));

// 경계마다 −1 · 그대로 · +1(경계 값은 SHAPE_MIN 에서 읽는다 — 옮기면 이 시험이 함께 따라간다).
test.each([
  ['a', 'b'], ['b', 'c'], ['c', 'd'], ['d', 'e'],
] as const)('around SHAPE_MIN.%s: one pixel below is %s', (s, below) => {
  const at = SHAPE_MIN[s];
  expect([shapeOf(at - 1), shapeOf(at), shapeOf(at + 1)]).toEqual([below, s, s]);
});

// 사진 r2(R-42): 가 꼴 경계를 설계 값 1,200 에서 ±40 안의 1,180 으로 옮겼다
test('the thresholds are the design values 1,180 · 860 · 580 · 360', () => expect(SHAPE_MIN).toEqual({ a: 1180, b: 860, c: 580, d: 360 }));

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

// Task 6: 지연 분석 판의 세 방식(설계 5-4 — 경계 1,400 · 700, 위젯 안쪽 폭)과 꼴마다의 차트(5-2).
test.each([[1400, 'split'], [1399, 'side'], [700, 'side'], [699, 'replace']])('panelOf(%i) is %s', (w, m) => expect(panelOf(w)).toBe(m));

test.each([['split', 'side'], ['side', 'replace']] as const)('around PANEL_MIN.%s: one pixel below is %s', (m, below) => {
  const at = PANEL_MIN[m];
  expect([panelOf(at - 1), panelOf(at), panelOf(at + 1)]).toEqual([below, m, m]);
});

test('the panel thresholds are the design values', () => expect(PANEL_MIN).toEqual({ split: 1400, side: 700 }));

// Task 7 fix round 1(R-24) · fix round 2(R-28): 차트는 꼴과 「전체」 너비인가로 정한다. 「전체」는 설계 5-2 그대로(가 · 나 이름표 차트,
// 다 · 라 띠, 마 없음). 「전체」가 아닌 너비(440 카드)는 띠를 가 · 나 꼴에서만 — 다 · 라 · 마는 차트 없이 표에 자리를 준다.
const SHAPES = ['a', 'b', 'c', 'd', 'e'] as const;
test('chart per shape at full width', () => expect(SHAPES.map((s) => chartOf(s, true))).toEqual(['full', 'full', 'band', 'band', 'none']));
test('chart per shape below full width: the band at 가 and 나 only', () =>
  expect(SHAPES.map((s) => chartOf(s, false))).toEqual(['band', 'band', 'none', 'none', 'none']));
test('around SHAPE_MIN.b and SHAPE_MIN.d the chart follows the width and the chosen width', () => {
  const at = (w: number, full: boolean) => chartOf(shapeOf(w), full);
  expect([at(SHAPE_MIN.b - 1, true), at(SHAPE_MIN.b, true), at(SHAPE_MIN.b - 1, false), at(SHAPE_MIN.b, false)]).toEqual(['band', 'full', 'none', 'band']);
  expect([at(SHAPE_MIN.d - 1, true), at(SHAPE_MIN.d, true), at(SHAPE_MIN.d - 1, false), at(SHAPE_MIN.d, false)]).toEqual(['none', 'band', 'none', 'none']);
});

// R-19: 판이 열린 때의 7칸은 「기한 종류」 대신 「Plan 대비」를 남긴다 — 두 기준이 표에서 사라지지 않는다. 옆 판의 표는 2칸(300px = 마 꼴).
test('columns beside an open panel keep both bases', () => {
  expect(PANEL_COLS.split).toEqual(['status', 'name', 'forecast', 'deadline', 'deadlineDelta', 'planDelta', 'critical']);
  expect(PANEL_COLS.side).toEqual(['status', 'name']);
  expect(PANEL_COLS.side).toEqual(SHAPE_COLS.e);
});
