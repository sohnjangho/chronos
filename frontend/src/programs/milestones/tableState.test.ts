import { expect, test } from 'vitest';
import { M, MANY } from '../../shared/milestones/testKit';
import { chips, initialTable, sections, visibleRows, type TableState } from './tableState';

const ids = (rows: { id: string }[]) => rows.map((r) => r.id);
const at = (over: Partial<TableState>, d = M): TableState => ({ ...initialTable(d), ...over });

test('chips carry the server counts in the fixed order', () => {
  expect(chips(M).map((c) => [c.key, c.label, c.n])).toEqual([
    ['all', '모두', 3],
    ['late', '▲ 늦을 전망', 2],
    ['tight', '◐ 빠듯함', 1],
    ['ok', '● 지킬 전망', 0],
    ['done', '✓ 끝남', 0],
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

test('many: risky groups first, open; the rest folded; rows in the server order; notes drop the zero parts', () => {
  const got = sections(MANY, initialTable(MANY));
  expect(got.map((s) => [s.group?.name, s.shown, s.note])).toEqual([
    ['골조', true, '4개 · 늦을 전망 3 · 빠듯함 1'],
    ['외장', true, '3개 · 늦을 전망 2'],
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
