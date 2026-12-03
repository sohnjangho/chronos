// 자료함 좁은 창 배치 시험: 측정 폭(창 폭)에 따라 칸이 접히고, 저장된 폭은 그대로 둔다.
import { cleanup, render, screen } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { afterEach, beforeEach, expect, test, vi } from 'vitest';
import Library from './Library';
import { SPEC, stubLibrary } from './testKit';

let mockWidth = 1600;
vi.mock('./useWidth', () => ({
  useWidth: () => ({ ref: { current: null }, width: mockWidth }),
}));

beforeEach(() => {
  localStorage.clear();
  mockWidth = 1600;
});
afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
  vi.restoreAllMocks();
});

const pane = () => document.querySelector('.lib-detail-pane') as HTMLElement | null;

test('820 wide: detail is clamped, saved preference is untouched', async () => {
  localStorage.setItem('chronos.library.detailWidth.1', '440');
  mockWidth = 820;
  stubLibrary();
  render(<Library />);
  await screen.findByRole('option', { name: new RegExp(SPEC.name) });
  expect(pane()!.style.width).toBe('345px');
  expect(screen.getByRole('complementary', { name: '분류 필터' })).toBeVisible();
  expect(localStorage.getItem('chronos.library.detailWidth.1')).toBe('440');
});

test('700 wide: facet column folds automatically', async () => {
  mockWidth = 700;
  stubLibrary();
  render(<Library />);
  await screen.findByRole('option', { name: new RegExp(SPEC.name) });
  expect(screen.queryByRole('complementary', { name: '분류 필터' })).toBeNull();
  expect(pane()!.style.width).toBe('435px');
  expect(screen.getByRole('button', { name: '분류 접힘' })).toBeVisible();
});

test('390 wide: detail replaces the list and 목록으로 goes back', async () => {
  mockWidth = 390;
  stubLibrary();
  render(<Library />);
  const opt = await screen.findByRole('option', { name: new RegExp(SPEC.name) });
  expect(pane()).toBeNull();
  await userEvent.click(opt);
  expect(pane()).not.toBeNull();
  expect(screen.queryByRole('option', { name: new RegExp(SPEC.name) })).toBeNull();
  await userEvent.click(screen.getByRole('button', { name: /목록으로/ }));
  expect(await screen.findByRole('option', { name: new RegExp(SPEC.name) })).toBeVisible();
});

test('wide again: the full preferred width returns', async () => {
  localStorage.setItem('chronos.library.detailWidth.1', '500');
  mockWidth = 820;
  stubLibrary();
  const { rerender } = render(<Library />);
  await screen.findByRole('option', { name: new RegExp(SPEC.name) });
  expect(pane()!.style.width).toBe('345px');
  mockWidth = 1600;
  rerender(<Library />);
  expect(pane()!.style.width).toBe('500px');
});

test('toolbar toggle tells the truth while the facet column is auto-folded', async () => {
  mockWidth = 700;
  stubLibrary();
  const { rerender } = render(<Library />);
  await screen.findByRole('option', { name: new RegExp(SPEC.name) });
  const folded = screen.getByRole('button', { name: '분류 접힘' });
  expect(folded).toBeDisabled();
  expect(folded).toHaveAttribute('title', '창이 좁아 분류를 접었습니다 — 창을 넓히면 다시 보입니다');
  mockWidth = 1600;
  rerender(<Library />);
  const normal = screen.getByRole('button', { name: '분류 접기' });
  expect(normal).toBeEnabled();
  expect(screen.getByRole('complementary', { name: '분류 필터' })).toBeVisible();
});

test('single-pane mode: toggle is disabled with the same words', async () => {
  mockWidth = 390;
  stubLibrary();
  render(<Library />);
  await userEvent.click(await screen.findByRole('option', { name: new RegExp(SPEC.name) }));
  expect(screen.getByRole('button', { name: '분류 접힘' })).toBeDisabled();
});
