// 「열어 줘」(공정률 창의 show=milestones): 받은 params 마다 한 번 · 다 읽은 뒤에 · 보이게 스크롤하고 잠깐 강조.
import { act, renderHook } from '@testing-library/react';
import { afterEach, expect, test, vi } from 'vitest';
import { FLASH_MS, useRevealWidget, useShowWidget } from './useShowWidget';

afterEach(() => {
  vi.useRealTimers();
  vi.restoreAllMocks();
  document.body.innerHTML = '';
});

test('acts once per request object, again for a new equal object, and waits until ready', () => {
  const act1 = vi.fn();
  const first = { show: 'milestones' };
  const { rerender } = renderHook(({ request, ready }) => useShowWidget(request, ready, act1), {
    initialProps: { request: first as unknown, ready: false },
  });
  expect(act1).not.toHaveBeenCalled(); // 공정률을 읽기 전에는 기다린다
  rerender({ request: first, ready: true });
  expect(act1).toHaveBeenCalledTimes(1);
  rerender({ request: first, ready: true }); // 같은 객체로 다시 그려도
  expect(act1).toHaveBeenCalledTimes(1);
  rerender({ request: { show: 'milestones' }, ready: true }); // 같은 값의 새 객체 = 새 요청
  expect(act1).toHaveBeenCalledTimes(2);
  rerender({ request: undefined, ready: true }); // 요청 없음
  expect(act1).toHaveBeenCalledTimes(2);
});

const rect = (top: number, bottom: number) => ({ top, bottom, left: 0, right: 800, width: 800, height: bottom - top, x: 0, y: top, toJSON: () => ({}) }) as DOMRect;

function board(widgetTop: number, widgetBottom: number) {
  const scroller = document.createElement('div');
  const widget = document.createElement('div');
  widget.dataset.widgetId = 'milestone';
  scroller.append(widget);
  document.body.append(scroller);
  scroller.scrollTop = 40;
  vi.spyOn(scroller, 'getBoundingClientRect').mockReturnValue(rect(100, 700));
  vi.spyOn(widget, 'getBoundingClientRect').mockReturnValue(rect(widgetTop, widgetBottom));
  return { scroller, widget };
}

test('reveal scrolls the board so the widget sits at its top and flashes it for a moment', () => {
  vi.useFakeTimers();
  const { scroller, widget } = board(900, 1340);
  const { result } = renderHook(() => useRevealWidget({ current: scroller }, 'milestone'));
  act(() => result.current());
  expect(scroller.scrollTop).toBe(40 + 900 - 100 - 8);
  expect(widget).toHaveAttribute('data-flash');
  act(() => void vi.advanceTimersByTime(FLASH_MS));
  expect(widget).not.toHaveAttribute('data-flash');
  expect(FLASH_MS).toBe(1600);
});

test('a widget already in view is not moved, but still flashes', () => {
  const { scroller, widget } = board(200, 640);
  const { result } = renderHook(() => useRevealWidget({ current: scroller }, 'milestone'));
  act(() => result.current());
  expect(scroller.scrollTop).toBe(40);
  expect(widget).toHaveAttribute('data-flash');
});

test('nothing happens before it is asked, or when the widget is not on the board', () => {
  const { scroller, widget } = board(900, 1340);
  renderHook(() => useRevealWidget({ current: scroller }, 'milestone'));
  expect(scroller.scrollTop).toBe(40);
  expect(widget).not.toHaveAttribute('data-flash');
  widget.remove();
  const { result } = renderHook(() => useRevealWidget({ current: scroller }, 'milestone'));
  expect(() => act(() => result.current())).not.toThrow();
  expect(scroller.scrollTop).toBe(40);
});
