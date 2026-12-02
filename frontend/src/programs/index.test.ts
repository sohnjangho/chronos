import type { ReactElement } from 'react';
import { expect, test } from 'vitest';
import { renderToStaticMarkup } from 'react-dom/server';
import { getProgram, launcherPrograms, programs } from '../os/registry';
import { registerPrograms } from './index';

// 마일스톤 위젯 Task 7: 마일스톤 창은 공정률 창의 위젯이 되어 등록 목록에서 빠졌다.
test('every program is registered with its id, name, kind and size', () => {
  registerPrograms();
  const rows = programs('user').map((p) => [p.id, p.name, p.kind, p.defaultSize.w, p.defaultSize.h]);
  expect(rows).toEqual([
    ['chat', '에이전트 대화', 'system', 480, 760],
    ['questionnaire', '질문지', 'system', 1180, 860],
    ['draft-review', '초안 검토', 'system', 1400, 860],
    ['export', '내보내기', 'system', 1500, 900],
    ['workflow', '워크플로우', 'system', 1400, 860],
    ['approvals', '승인함', 'system', 1200, 760],
    ['explorer', '탐색기', 'system', 1100, 720],
    ['settings', '설정', 'system', 1300, 860],
    ['schedule-table', '스케줄', 'work', 1600, 900],
    ['gantt', '간트차트', 'work', 1600, 900],
    ['cpm', 'CPM', 'work', 1600, 900],
    ['progress', '공정률', 'work', 1400, 860],
    ['compare', '비교판', 'work', 1600, 900],
    ['conditions', '조건·규칙', 'work', 1400, 860],
    ['delays', '지연 기록', 'work', 1400, 860],
    ['points', '관리 포인트', 'work', 1500, 880],
    ['reports', '보고서', 'work', 1400, 860],
    ['projects', '프로젝트 관리', 'work', 1100, 720],
    ['contacts', '연락처', 'work', 1280, 820],
    ['library', '자료함', 'work', 1400, 860],
  ]);
  expect(programs('user').filter((p) => p.badge === 'approvals').map((p) => p.id)).toEqual(['approvals']);
  expect(programs('user').some((p) => p.adminOnly)).toBe(false);
});

test('the schedule board is gone: its four tool programs each have their own icon and tone', () => {
  registerPrograms();
  expect(getProgram('schedule')).toBeUndefined();
  const tools = ['schedule-table', 'gantt', 'cpm', 'progress'].map((id) => getProgram(id)!);
  expect(new Set(tools.map((p) => p.tone)).size).toBe(4);
  const drawings = tools.map((p) => renderToStaticMarkup(p.icon as ReactElement));
  expect(new Set(drawings).size).toBe(4);
  expect(drawings.every((d) => d.startsWith('<svg'))).toBe(true);
});

// 마일스톤 위젯 Task 7: 마일스톤 창이 빠졌다.
test('devconsole is registered after settings and shows for admins only', () => {
  registerPrograms();
  const ids = (role: 'admin' | 'user') => programs(role).map((p) => p.id);
  expect(ids('admin')).toEqual([
    'chat', 'questionnaire', 'draft-review', 'export', 'workflow', 'approvals', 'explorer', 'settings', 'devconsole',
    'schedule-table', 'gantt', 'cpm', 'progress', 'compare', 'conditions', 'delays', 'points', 'reports', 'projects', 'contacts', 'library',
  ]);
  expect(ids('user')).not.toContain('devconsole');
  const dev = getProgram('devconsole')!;
  expect([dev.name, dev.kind, dev.adminOnly, dev.defaultSize]).toEqual(['개발 콘솔', 'system', true, { w: 1600, h: 900 }]);
});

// 타일(아이콘)은 Dock·전체 목록·찾기에만 보인다 — 거기 없는 프로그램(noLauncher)은 타일 색을 따지지 않는다.
test('every program has its own tile tone', () => {
  registerPrograms();
  const tones = launcherPrograms('admin').map((p) => p.tone);
  expect(new Set(tones).size).toBe(tones.length);
});

test('contacts is hidden from field managers', () => {
  registerPrograms();
  expect(programs('field').map((p) => p.id)).not.toContain('contacts');
  expect(programs('user').map((p) => p.id)).toContain('contacts');
});

test('the export window opens only from other windows and chat cards: it is not offered in the Dock, the program list or search', () => {
  registerPrograms();
  expect(getProgram('export')?.noLauncher).toBe(true);
  expect(launcherPrograms('admin').map((p) => p.id)).not.toContain('export');
});

test('the draft review window opens only from a result card: it is not offered in the Dock, the program list or search', () => {
  registerPrograms();
  expect(getProgram('draft-review')?.noLauncher).toBe(true);
  expect(launcherPrograms('admin').map((p) => p.id)).not.toContain('draft-review');
  // 내보내기 창(Task 9)도 noLauncher 라 Dock 밖 프로그램이 둘이 됐다.
  expect(launcherPrograms('admin')).toHaveLength(programs('admin').length - 2);
});

// 마일스톤 위젯 Task 7: 마일스톤은 공정률 창의 「마일스톤 추적」 위젯이다 — 등록된 창이 아니다.
test('the milestones window is not registered', () => {
  registerPrograms();
  expect(getProgram('milestones')).toBeUndefined();
  expect(programs('admin').map((p) => p.id)).not.toContain('milestones');
});
