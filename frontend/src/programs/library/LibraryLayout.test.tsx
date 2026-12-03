// 자료함 좁은 창 배치 시험: 측정 폭(창 폭)에 따라 칸이 접히고, 저장된 폭은 그대로 둔다.
import { cleanup, fireEvent, render, screen, within } from '@testing-library/react';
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
  expect(screen.getByRole('button', { name: '분류 보기' })).toBeVisible();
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

const toggle = (name: string) => screen.getByRole('button', { name });

test('700 wide: 분류 보기 stays enabled and opens an overlay with focus inside; Escape returns focus', async () => {
  mockWidth = 700;
  stubLibrary();
  render(<Library />);
  await screen.findByRole('option', { name: new RegExp(SPEC.name) });
  const btn = toggle('분류 보기');
  expect(btn).toBeEnabled();
  expect(btn).toHaveAttribute('aria-expanded', 'false');
  expect(btn).not.toHaveAttribute('title');
  await userEvent.click(btn);
  expect(screen.getByRole('complementary', { name: '분류 필터' })).toBeVisible();
  expect(toggle('분류 닫기')).toHaveAttribute('aria-expanded', 'true');
  expect(screen.getByRole('button', { name: '닫기' })).toHaveFocus();
  // 값을 골라도 닫히지 않는다
  await userEvent.click(within(screen.getByRole('complementary', { name: '분류 필터' })).getByLabelText(/시방서/));
  expect(screen.getByRole('complementary', { name: '분류 필터' })).toBeVisible();
  await userEvent.keyboard('{Escape}');
  expect(screen.queryByRole('complementary', { name: '분류 필터' })).toBeNull();
  expect(toggle('분류 보기')).toHaveFocus();
});

test('overlay closes on backdrop tap and on the button, and is dropped when the window widens', async () => {
  mockWidth = 700;
  stubLibrary();
  const { rerender } = render(<Library />);
  await screen.findByRole('option', { name: new RegExp(SPEC.name) });
  await userEvent.click(toggle('분류 보기'));
  await userEvent.click(document.querySelector('.lib-facets-backdrop') as HTMLElement);
  expect(screen.queryByRole('complementary', { name: '분류 필터' })).toBeNull();
  await userEvent.click(toggle('분류 보기'));
  await userEvent.click(toggle('분류 닫기'));
  expect(screen.queryByRole('complementary', { name: '분류 필터' })).toBeNull();
  await userEvent.click(toggle('분류 보기'));
  mockWidth = 1600;
  rerender(<Library />);
  expect(document.querySelector('.lib-facets-backdrop')).toBeNull();
  expect(toggle('분류 접기')).toBeEnabled();
  expect(screen.getAllByRole('complementary', { name: '분류 필터' })).toHaveLength(1);
});

test('single pane: toggle opens the overlay over the detail view too', async () => {
  mockWidth = 390;
  stubLibrary();
  render(<Library />);
  await userEvent.click(await screen.findByRole('option', { name: new RegExp(SPEC.name) }));
  expect(toggle('분류 보기')).toBeEnabled();
  await userEvent.click(toggle('분류 보기'));
  expect(screen.getByRole('complementary', { name: '분류 필터' })).toBeVisible();
});

test('list rows are keyboard operable and 목록으로 returns focus to the open row', async () => {
  mockWidth = 390;
  stubLibrary();
  render(<Library />);
  const opt = await screen.findByRole('option', { name: new RegExp(SPEC.name) });
  expect(opt).toHaveAttribute('tabindex', '0');
  opt.focus();
  await userEvent.keyboard('{Enter}');
  expect(pane()).not.toBeNull();
  await userEvent.click(screen.getByRole('button', { name: /목록으로/ }));
  expect(await screen.findByRole('option', { name: new RegExp(SPEC.name) })).toHaveFocus();
});

test('dragging while clamped saves at most the width that is shown', async () => {
  localStorage.setItem('chronos.library.detailWidth.1', '440');
  mockWidth = 820;
  stubLibrary();
  render(<Library />);
  await screen.findByRole('option', { name: new RegExp(SPEC.name) });
  const sep = screen.getByRole('separator');
  fireEvent.pointerDown(sep, { clientX: 500 });
  fireEvent.pointerUp(window, { clientX: 200 });
  expect(localStorage.getItem('chronos.library.detailWidth.1')).toBe('345');
});
