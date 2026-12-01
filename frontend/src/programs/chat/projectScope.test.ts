import { expect, test } from 'vitest';
import type { SessionItem } from './chatApi';
import { followProject, hiddenRetries, projectLabel, sessionsInScope } from './projectScope';

const at = '2026-12-01T00:00:00Z';
// 서버는 새것부터 준다.
const LIST: SessionItem[] = [
  { id: 9, title: 'B 둘째', schedule_id: 2, created_at: at, pending_retries: 1 },
  { id: 8, title: 'A 둘째', schedule_id: 1, created_at: at, pending_retries: 0 },
  { id: 7, title: '묶이지 않음', schedule_id: null, created_at: at, pending_retries: 2 },
  { id: 6, title: 'A 첫째', schedule_id: 1, created_at: at, pending_retries: 0 },
  { id: 5, title: 'B 첫째', schedule_id: 2, created_at: at },
];

test('「이 프로젝트」 keeps only that project\'s conversations, newest first', () => {
  expect(sessionsInScope(LIST, 'project', 1).map((s) => s.id)).toEqual([8, 6]);
  expect(sessionsInScope(LIST, 'project', 3)).toEqual([]);
});

test('with no project selected, 「이 프로젝트」 means conversations without a project', () => {
  expect(sessionsInScope(LIST, 'project', null).map((s) => s.id)).toEqual([7]);
});

test('the open conversation stays in 「이 프로젝트」 even when it belongs elsewhere', () => {
  expect(sessionsInScope(LIST, 'project', 1, 9).map((s) => s.id)).toEqual([9, 8, 6]);
  expect(sessionsInScope(LIST, 'project', 1, null).map((s) => s.id)).toEqual([8, 6]);
});

test('「모든 대화」 keeps everything', () => {
  expect(sessionsInScope(LIST, 'all', 1)).toBe(LIST);
});

test('hidden conversations\' pending retries are counted for the 「모든 대화」 switch', () => {
  expect(hiddenRetries(LIST, 1)).toBe(3);
  expect(hiddenRetries(LIST, 2)).toBe(2);
  expect(hiddenRetries(LIST, null)).toBe(1);
});

test('project label: its name, 「프로젝트 없음」, or 「지워진 프로젝트」', () => {
  const schedules = [{ id: 1, name: '5층 사무동 신축' }];
  expect(projectLabel(1, schedules)).toBe('5층 사무동 신축');
  expect(projectLabel(null, schedules)).toBe('프로젝트 없음');
  expect(projectLabel(4, schedules)).toBe('지워진 프로젝트');
});

test('after a project switch: keep a conversation of that project, else open its newest one, else a new chat', () => {
  expect(followProject(LIST, 8, 1)).toBeUndefined();
  expect(followProject(LIST, 8, 2)).toBe(9);
  expect(followProject(LIST, 8, null)).toBe(7);
  expect(followProject(LIST, 8, 3)).toBeNull();
});

test('a new chat or a conversation not in the list yet is left alone', () => {
  expect(followProject(LIST, null, 2)).toBeUndefined();
  expect(followProject(LIST, 42, 2)).toBeUndefined();
});
