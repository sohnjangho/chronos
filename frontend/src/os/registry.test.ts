import { lazy } from 'react';
import { expect, test } from 'vitest';
import { getProgram, launcherPrograms, programs, register, type ProgramManifest } from './registry';

const m = (id: string, over: Partial<ProgramManifest> = {}): ProgramManifest => ({
  id,
  name: id,
  icon: null,
  kind: 'system',
  defaultSize: { w: 600, h: 400 },
  component: lazy(() => import('./Placeholder')),
  ...over,
});

test('admin-only programs are hidden from users', () => {
  register(m('dev', { adminOnly: true }));
  expect(programs('user').map((p) => p.id)).not.toContain('dev');
  expect(programs('admin').map((p) => p.id)).toContain('dev');
});

test('registering the same id again replaces the entry and keeps order', () => {
  register(m('one'));
  register(m('two'));
  register(m('one', { name: '하나' }));
  const ids = programs('admin').map((p) => p.id);
  expect(ids.indexOf('one')).toBeLessThan(ids.indexOf('two'));
  expect(getProgram('one')?.name).toBe('하나');
  expect(getProgram('none')).toBeUndefined();
});

test('programs marked noField are hidden from field managers only', () => {
  register(m('book', { noField: true }));
  expect(programs('field').map((p) => p.id)).not.toContain('book');
  expect(programs('user').map((p) => p.id)).toContain('book');
  expect(programs('admin').map((p) => p.id)).toContain('book');
});

test('programs marked noLauncher can still be opened but are not offered in the Dock, the program list or search', () => {
  register(m('side-window', { noLauncher: true }));
  register(m('field-book', { noField: true }));
  expect(programs('user').map((p) => p.id)).toContain('side-window');
  expect(getProgram('side-window')).toBeDefined();
  expect(launcherPrograms('user').map((p) => p.id)).not.toContain('side-window');
  expect(launcherPrograms('user').map((p) => p.id)).toContain('field-book');
  expect(launcherPrograms('field').map((p) => p.id)).not.toContain('field-book');
});
