// R10: 200 액티비티 — 보이는 줄만 그린다(표 줄·막대 모두). 스크롤하면 그 줄이 그려진다.
import { fireEvent, waitFor } from '@testing-library/react';
import { afterEach, expect, test } from 'vitest';
import { forgetSchedules } from '../../shared/schedule/scheduleStore';
import { bar, bigView, chartBody, clashView, ganttGrid, leftRow, renderGantt, setupGantt } from './testKit';

afterEach(() => forgetSchedules());

test('200 activities: only the visible rows are drawn on both sides', async () => {
  setupGantt(bigView(200));
  await renderGantt();
  expect(ganttGrid()).toHaveAttribute('aria-rowcount', '210');
  expect(ganttGrid().querySelectorAll('[data-row]').length).toBeLessThan(60);
  expect(document.querySelectorAll('[data-bar]').length).toBeLessThan(60);
  expect(leftRow('wbs:1')).toBeInTheDocument();
});

test('scrolling the chart draws the rows that come into view', async () => {
  setupGantt(bigView(200));
  await renderGantt();
  expect(leftRow('wbs:10')).toBeNull();
  const body = chartBody();
  body.scrollTop = 190 * 30;
  fireEvent.scroll(body);
  expect(leftRow('wbs:10')).toBeInTheDocument();
  expect(bar('B0200')).toBeInTheDocument();
  expect(leftRow('wbs:1')).toBeNull();
});

test('params.activity opens the gantt on that row far down', async () => {
  setupGantt(bigView(200));
  await renderGantt({ id: '1', tab: 'gantt', activity: 'B0200' });
  await waitFor(() => expect(leftRow('B0200')).toHaveAttribute('aria-selected', 'true'));
  expect(bar('B0200')).toBeInTheDocument();
});

// WBS 코드 = 액티비티 ID(「1」~「4」)인 일정: 스크롤로 그리는 범위가 바뀌어도 옛 줄이 남지 않는다(같은 React key 로 DOM 이 남던 결함).
test('scrolling a schedule whose wbs codes equal activity ids leaves no stale rows behind', async () => {
  setupGantt(clashView());
  await renderGantt();
  const body = chartBody();
  for (const top of [240, 0]) {
    body.scrollTop = top;
    fireEvent.scroll(body);
  }
  // 맨 위: first 0, last = ceil(600/30) + 6 = 26 → 27줄.
  for (const id of ['1', '2', '3', '4']) expect(document.querySelectorAll(`[data-bar="${id}"]`)).toHaveLength(1);
  expect(document.querySelectorAll('svg.gt-rows > rect.gantt-band')).toHaveLength(27);
  expect(document.querySelectorAll('.gt-left-spacer > .gt-row')).toHaveLength(27);
});

test('the wheel over the left grid scrolls the chart body', async () => {
  setupGantt(bigView(200));
  await renderGantt();
  fireEvent.wheel(document.querySelector('.gt-left-body')!, { deltaY: 300 });
  expect(chartBody().scrollTop).toBe(300);
});
