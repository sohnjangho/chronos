import { render, screen, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { afterEach, beforeEach, expect, test, vi } from 'vitest';
import { useCurrentSchedule } from '../../os/currentSchedule';
import { useSchedulePreview } from '../../os/schedulePreview';
import { useWindows } from '../../os/windowStore';
import { QUIET, milestoneUrls, stubMilestonesApi } from '../../shared/milestones/testKit';
import { forgetSchedules } from '../../shared/schedule/scheduleStore';
import { setup } from '../../shared/schedule/testKit';
import Milestones from './Milestones';

beforeEach(() => {
  localStorage.clear();
  setup();
  stubMilestonesApi();
});
afterEach(() => {
  forgetSchedules();
  useCurrentSchedule.setState({ current: null, delaysToken: 0 });
  useSchedulePreview.getState().reset();
  localStorage.clear();
  vi.restoreAllMocks();
  vi.unstubAllGlobals();
});

const show = () => render(<Milestones windowId="w1" params={{ id: '1' }} />);
const grid = () => screen.getByRole('table', { name: '마일스톤 표' });
const panel = () => screen.getByRole('complementary', { name: '왜' });

test('picking a risky row opens the panel with facts', async () => {
  show();
  await userEvent.click(await screen.findByRole('row', { name: /골조 완료/ }));
  expect(panel()).toHaveTextContent('왜 늦을 전망인가 — 골조 완료');
  expect(panel()).toHaveTextContent('이 날짜에 이르는 작업');
  expect(panel()).toHaveTextContent('조건 위반');
  expect(panel()).toHaveTextContent('기초 공사 3일 지연 — 비로 타설 중지'); // reason_full 한 줄
});

test('a tight row opens with its own title', async () => {
  show();
  await userEvent.click(await screen.findByRole('row', { name: /준공/ }));
  expect(panel()).toHaveTextContent('왜 빠듯한가 — 준공');
});

test('a row with no delay record shows only its name and what exists', async () => {
  stubMilestonesApi(QUIET);
  show();
  await userEvent.click(await screen.findByRole('row', { name: /골조 완료/ }));
  const title = within(panel()).getByRole('heading', { level: 3 });
  expect(title).toHaveTextContent(/^골조 완료/);
  expect(title).not.toHaveTextContent('왜');
  expect(panel()).toHaveTextContent('기록된 지연이 없습니다');
});

test('a critical row carries the 크리티컬 badge in the panel title', async () => {
  show();
  await userEvent.click(await screen.findByRole('row', { name: /준공/ }));
  expect(within(panel()).getByText('크리티컬')).toBeVisible();
});

test('[간트에서 보기] opens the gantt on that milestone', async () => {
  const open = vi.fn();
  vi.spyOn(useWindows, 'getState').mockReturnValue({ ...useWindows.getState(), open } as never);
  show();
  await userEvent.click(await screen.findByRole('row', { name: /골조 완료/ }));
  await userEvent.click(screen.getByRole('button', { name: '간트에서 보기' }));
  expect(open).toHaveBeenCalledWith('gantt', { id: '1', activity: 'M2' });
});

test('closing returns the full table', async () => {
  show();
  await userEvent.click(await screen.findByRole('row', { name: /골조 완료/ }));
  expect(within(grid()).queryByRole('columnheader', { name: '까닭' })).toBeNull();
  expect(within(grid()).getByRole('columnheader', { name: '크리티컬' })).toBeVisible();
  await userEvent.click(screen.getByRole('button', { name: '닫기' }));
  expect(screen.queryByRole('complementary', { name: '왜' })).toBeNull();
  expect(within(grid()).getByRole('columnheader', { name: '까닭' })).toBeVisible();
  expect(screen.getByRole('row', { name: /골조 완료/ })).not.toHaveAttribute('aria-current');
});

test('a filter that hides the picked row takes the panel away', async () => {
  show();
  await userEvent.click(await screen.findByRole('row', { name: /준공/ }));
  await userEvent.click(screen.getByRole('button', { name: '▲ 늦을 전망 2' }));
  expect(screen.queryByRole('complementary', { name: '왜' })).toBeNull();
});

test('the panel never calls the chat or an LLM route', async () => {
  show();
  await userEvent.click(await screen.findByRole('row', { name: /골조 완료/ }));
  await userEvent.click(screen.getByRole('button', { name: '간트에서 보기' }));
  expect(milestoneUrls().every((u) => u.startsWith('/api/schedules/1/milestones'))).toBe(true);
  const called = (fetch as unknown as ReturnType<typeof vi.fn>).mock.calls.map((c) => String(c[0]));
  expect(called.filter((u) => /chat|llm|agent|message/i.test(u))).toEqual([]);
});
