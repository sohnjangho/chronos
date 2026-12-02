// 마일스톤 위젯 Task 8 고침 1(M-1): 없어진 창(옛 마일스톤 창)의 배율 설정은 어디에도 쓰이지 않는다 — 목록에 내지 않고 저장값은 그대로 둔다.
import { render, screen, within } from '@testing-library/react';
import { lazy } from 'react';
import { afterEach, beforeAll, expect, test } from 'vitest';
import { register } from '../../os/registry';
import { useZoom } from '../../os/zoom';
import AppearanceSection from './AppearanceSection';

beforeAll(() => {
  register({ id: 'gantt', name: '간트차트', icon: null, kind: 'work', defaultSize: { w: 800, h: 600 }, component: lazy(() => import('../../os/Placeholder')) });
});
afterEach(() => useZoom.setState({ levels: {} }));

test('a zoom kept for the removed milestones window is not listed, and is left as it is', () => {
  useZoom.setState({ levels: { milestones: 120, gantt: 150 } });
  render(<AppearanceSection />);
  const list = screen.getByRole('list', { name: '배율이 변경된 프로그램' });
  expect(within(list).getAllByRole('listitem').map((li) => li.textContent)).toEqual(['간트차트: 150%100%']);
  expect(within(list).queryByText(/milestones/)).toBeNull();
  expect(useZoom.getState().levels).toEqual({ milestones: 120, gantt: 150 });
});

test('only the removed window has a zoom: nothing to list or reset', () => {
  useZoom.setState({ levels: { milestones: 120 } });
  render(<AppearanceSection />);
  expect(screen.getByText('모든 프로그램 창이 기본 배율(100%)로 열립니다.')).toBeVisible();
  expect(screen.getByRole('button', { name: '모든 창 배율 100%로 초기화' })).toBeDisabled();
});
