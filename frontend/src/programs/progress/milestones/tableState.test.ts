import { expect, test } from 'vitest';
import { M, MANY } from '../../../shared/milestones/testKit';
import { chips, initialTable, reopenRisky, sections, visibleRows, type TableState } from './tableState';

const ids = (rows: { id: string }[]) => rows.map((r) => r.id);
const at = (over: Partial<TableState>, d = M): TableState => ({ ...initialTable(d), ...over });

// Task 3: 칩 이름은 format.ts 의 CHIP(용어 표 28).
test('chips carry the server counts in the fixed order', () => {
  expect(chips(M).map((c) => [c.key, c.label, c.n])).toEqual([
    ['all', '모두', 3],
    ['late', '▲ 지연 전망', 2],
    ['tight', '◐ 여유 부족', 1],
    ['ok', '● 기한·계획 내', 0],
    ['done', '✓ 완료', 0],
  ]);
  expect(chips(MANY).map((c) => c.n)).toEqual([19, 5, 1, 13, 0]);
});

test('the first table shows everything and opens the groups that hold a risk', () => {
  expect(initialTable(M)).toEqual({ filter: 'all', promisedOnly: false, query: '', open: ['1', '2', '3'] });
  expect(initialTable(MANY).open).toEqual(['4', '5']);
});

test('visible rows: status chip, then promised only, then search — in the server order', () => {
  expect(ids(visibleRows(M, at({})))).toEqual(['M1', 'M2', 'M3']);
  expect(ids(visibleRows(M, at({ filter: 'late' })))).toEqual(['M1', 'M2']);
  expect(ids(visibleRows(M, at({ filter: 'ok' })))).toEqual([]);
  expect(ids(visibleRows(M, at({ promisedOnly: true })))).toEqual(['M2', 'M3']);
  expect(ids(visibleRows(M, at({ filter: 'late', promisedOnly: true })))).toEqual(['M2']);
});

test('search matches the name or the group name, ignoring case', () => {
  expect(ids(visibleRows(M, at({ query: '골조' })))).toEqual(['M2']);
  expect(ids(visibleRows(M, at({ query: '마감' })))).toEqual(['M3']); // 묶음 이름으로만 맞음
  expect(ids(visibleRows(M, at({ query: '  준공 ' })))).toEqual(['M3']);
  const latin = { ...M, rows: M.rows.map((r) => (r.id === 'M1' ? { ...r, name: 'Core 완료' } : r)) };
  expect(ids(visibleRows(latin, at({ query: 'CORE' }, latin)))).toEqual(['M1']);
});

test('planned rows are only under 「모두」', () => {
  const planned = { ...M, rows: M.rows.map((r) => (r.id === 'M1' ? { ...r, status: 'planned' as const } : r)) };
  expect(ids(visibleRows(planned, at({}, planned)))).toEqual(['M1', 'M2', 'M3']);
  expect(ids(visibleRows(planned, at({ filter: 'late' }, planned)))).toEqual(['M2']);
});

test('a few milestones are one section without a group', () => {
  expect(sections(M, initialTable(M)).map((s) => [s.group, s.shown, ids(s.rows), s.note])).toEqual([[null, true, ['M1', 'M2', 'M3'], '']]);
});

// Task 3: 묶음 머리 글은 format.ts 의 groupNote(용어 표 29).
test('many: risky groups first, open; the rest folded; rows in the server order; notes drop the zero parts', () => {
  const got = sections(MANY, initialTable(MANY));
  expect(got.map((s) => [s.group?.name, s.shown, s.note])).toEqual([
    ['골조', true, '4개 · 지연 전망 3 · 여유 부족 1'],
    ['외장', true, '3개 · 지연 전망 2'],
    ['토공', false, '4개'],
    ['기초', false, '4개'],
    ['지하', false, '4개'],
  ]);
  expect(ids(got[0].rows)).toEqual(['K13', 'K14', 'K16', 'K15']);
  expect(got.reduce((n, s) => n + s.rows.length, 0)).toBe(19);
});

test('many: a search opens the folded groups that match and leaves out groups with nothing to show', () => {
  const got = sections(MANY, at({ query: '지하', open: [] }, MANY));
  expect(got.map((s) => [s.group?.name, s.shown, s.rows.length])).toEqual([['지하', true, 4]]);
  const late = sections(MANY, at({ filter: 'late', open: ['4'] }, MANY));
  expect(late.map((s) => [s.group?.name, s.shown, s.rows.length])).toEqual([['골조', true, 3], ['외장', false, 2]]);
});

// fix round 1(판정): 칩 수는 지금 범위(「조건으로 약속한 것만」|「모두」)의 줄을 센다 — 「▲ 2」를 눌러 1줄이 나오지 않게.
test('chips count the rows in the promised-only scope; the whole scope keeps the server counts', () => {
  expect(chips(M, { promisedOnly: false }).map((c) => c.n)).toEqual([3, 2, 1, 0, 0]);
  expect(chips(M, { promisedOnly: true }).map((c) => c.n)).toEqual([2, 1, 1, 0, 0]);
  expect(chips(MANY, { promisedOnly: true }).map((c) => c.n)).toEqual([6, 2, 1, 3, 0]);
  for (const c of chips(MANY, { promisedOnly: true }))
    expect(visibleRows(MANY, at({ promisedOnly: true, filter: c.key }, MANY))).toHaveLength(c.n);
});

// fix round 1: 다시 읽은 뒤 새로 위험해진 묶음은 펼친다 — 손으로 접은 묶음은 그대로.
test('after a reread the newly risky groups open and the groups folded by hand stay folded', () => {
  const next = { ...MANY, groups: MANY.groups.map((g) => (g.code === '1' ? { ...g, late: 1 } : g)) };
  const folded = at({ open: ['5'], query: '공사' }, MANY); // 골조(4)는 사용자가 접음
  expect(reopenRisky(MANY, next, folded)).toEqual({ ...folded, open: ['5', '1'] });
  expect(reopenRisky(MANY, MANY, folded)).toBe(folded);
});
