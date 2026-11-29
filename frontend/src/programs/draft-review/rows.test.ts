import { expect, test } from 'vitest';
import { visibleRows } from './rows';
import { REVIEW } from './testKit';

const ids = (v: ReturnType<typeof visibleRows>) => v.map((r) => (r.type === 'group' ? `#${r.code}:${r.count}` : r.row.id));
const all = { collapsed: new Set<string>(), query: '', changedOnly: false };

test('groups follow the WBS order and count the activities shown under them', () => {
  expect(ids(visibleRows(REVIEW, all))).toEqual(['#1:3', 'MS-START', 'A1', 'A2', '#2:3', 'A3', 'A4', 'MS-END']);
  expect(visibleRows(REVIEW, all)[0]).toEqual({ type: 'group', code: '1', name: '연구개발', count: 3 });
});

test('a collapsed group keeps its line but hides its activities', () => {
  expect(ids(visibleRows(REVIEW, { ...all, collapsed: new Set(['2']) }))).toEqual(['#1:3', 'MS-START', 'A1', 'A2', '#2:3']);
});

test('changed = removed, pinned or shifted; a group with nothing left is left out', () => {
  expect(ids(visibleRows(REVIEW, { ...all, changedOnly: true }))).toEqual(['#1:1', 'A2', '#2:3', 'A3', 'A4', 'MS-END']);
  expect(ids(visibleRows(REVIEW, { ...all, query: '검사' }))).toEqual(['#2:1', 'A4']);
  expect(ids(visibleRows(REVIEW, { ...all, query: 'a1' }))).toEqual(['#1:1', 'A1']);
});

test('rows whose WBS code is not in the WBS list come last under 「기타」', () => {
  const data = { ...REVIEW, rows: [{ ...REVIEW.rows[1], id: 'X9', wbs: '9' }, ...REVIEW.rows] };
  expect(ids(visibleRows(data, all))).toEqual(['#1:3', 'MS-START', 'A1', 'A2', '#2:3', 'A3', 'A4', 'MS-END', '#:1', 'X9']);
  expect(visibleRows(data, all).at(-2)).toEqual({ type: 'group', code: '', name: '기타', count: 1 });
  expect(ids(visibleRows(data, { ...all, collapsed: new Set(['']) })).slice(-1)).toEqual(['#:1']);
});
