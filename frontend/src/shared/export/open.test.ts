import { afterEach, expect, it, vi } from 'vitest';
import { useWindows } from '../../os/windowStore';
import { exportParams, openExport, readExportParams, type ExportOpen } from './open';

afterEach(() => vi.restoreAllMocks());

const FULL: ExportOpen = {
  scheduleId: 3,
  target: 'gantt',
  format: 'pdf',
  step: 1,
  draft: 7,
  session: 4,
  report: 12,
  base: 'current',
  other: 's:5',
  unit: 'month',
  columns: ['id', 'name', 'plan_start'],
  groupBy: 'resource',
  collapsed: ['1', '2.1'],
  from: '간트',
};

it('인자를 글로 바꿨다 되돌리면 같다', () => {
  const p = exportParams(FULL);
  expect(Object.values(p).every((v) => typeof v === 'string')).toBe(true);
  expect(p.id).toBe('3'); // 일정은 다른 일정 창과 같은 열쇠(id)
  expect(JSON.parse(p.columns)).toEqual(['id', 'name', 'plan_start']);
  expect(readExportParams(p)).toEqual(FULL);
  expect(readExportParams(exportParams({ target: 'table' }))).toEqual({ target: 'table' });
  expect(exportParams({})).toEqual({});
});

it('모르는 대상·형식·깨진 목록은 버린다', () => {
  expect(
    readExportParams({
      id: 'x', target: 'pptx', format: 'csv', step: '2', draft: '0', session: '-1', report: '1.5',
      base: 'v:0', other: 'drop table', unit: 'day', columns: '[1,2]', groupBy: 'phase', collapsed: '{broken', from: '',
    }),
  ).toEqual({});
  expect(readExportParams({ columns: '{"a":1}', collapsed: 'null' })).toEqual({});
  expect(readExportParams(undefined)).toEqual({});
  expect(readExportParams({ target: 'cpm', format: 'docx', base: 'plan', other: 'v:2' })).toEqual({ target: 'cpm', format: 'docx', base: 'plan', other: 'v:2' });
});

it('openExport 는 내보내기 창을 글 인자로 연다', () => {
  const open = vi.fn(() => 'w5');
  useWindows.setState({ open } as never);
  expect(openExport({ scheduleId: 2, target: 'cpm', format: 'pdf', from: 'CPM' })).toBe('w5');
  expect(open).toHaveBeenCalledWith('export', { id: '2', target: 'cpm', format: 'pdf', from: 'CPM' });
});
