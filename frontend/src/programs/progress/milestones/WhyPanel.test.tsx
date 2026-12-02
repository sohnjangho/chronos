import { render, screen, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { afterEach, beforeEach, expect, test, vi } from 'vitest';
import { useCurrentSchedule } from '../../../os/currentSchedule';
import { useSchedulePreview } from '../../../os/schedulePreview';
import { useWindows } from '../../../os/windowStore';
import { QUIET, milestoneUrls } from '../../../shared/milestones/testKit';
import { forgetSchedules } from '../../../shared/schedule/scheduleStore';
import { setup } from '../../../shared/schedule/testKit';
import Progress from '../Progress';
import { stubBoard } from './boardKit';
import { fakeWidth } from './fakeWidth';

beforeEach(() => {
  localStorage.clear();
  setup();
  stubBoard();
});
afterEach(() => {
  forgetSchedules();
  useCurrentSchedule.setState({ current: null, delaysToken: 0 });
  useSchedulePreview.getState().reset();
  localStorage.clear();
  vi.restoreAllMocks();
  vi.unstubAllGlobals();
});

// Task 7: 판은 공정률 창의 「마일스톤 추적」 위젯 안에서 열린다(옛 마일스톤 창 대신 공정률 창을 그린다).
const show = () => render(<Progress windowId="w1" params={{ id: '1' }} />);
const grid = () => screen.getByRole('table', { name: '마일스톤 표' });
/** 마일스톤 표의 줄(Task 7: 보드의 다른 표 — 지연 상위의 「준공 영향」 머리 등 — 와 섞이지 않게 표 안에서 찾는다). */
const milestoneRow = async (name: RegExp) => within(await screen.findByRole('table', { name: '마일스톤 표' })).getByRole('row', { name });
// Task 3: 판 이름 「왜」 → 「지연 분석」(용어 표 41).
const panel = () => screen.getByRole('complementary', { name: '지연 분석' });

test('picking a risky row opens the panel with facts', async () => {
  show();
  await userEvent.click(await screen.findByRole('row', { name: /골조 완료/ }));
  expect(panel()).toHaveTextContent('지연 분석 — 골조 완료');
  expect(panel()).toHaveTextContent('선행 작업 경로');
  expect(panel()).toHaveTextContent('조건 위반');
  expect(panel()).toHaveTextContent('기초 공사 3일 지연(비로 타설 중지)'); // reason_full 한 줄
});

test('a tight row opens with its own title', async () => {
  show();
  await userEvent.click(await milestoneRow(/준공/));
  expect(panel()).toHaveTextContent('여유 부족 분석 — 준공');
});

test('a row with no delay record shows only its name and what exists', async () => {
  stubBoard(QUIET);
  show();
  await userEvent.click(await screen.findByRole('row', { name: /골조 완료/ }));
  const title = within(panel()).getByRole('heading', { level: 3 });
  expect(title).toHaveTextContent(/^골조 완료/);
  expect(title).not.toHaveTextContent('분석');
  expect(panel()).toHaveTextContent('반영된 지연 사건이 없습니다');
});

test('a critical row carries the 크리티컬 badge in the panel title', async () => {
  show();
  await userEvent.click(await milestoneRow(/준공/));
  expect(within(panel()).getByText('크리티컬')).toBeVisible();
  expect(within(panel()).getByText('크리티컬')).toHaveAttribute('title', '크리티컬 패스 위의 마일스톤 — 늦으면 전체 완료도 늦어집니다');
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
  expect(within(grid()).queryByRole('columnheader', { name: '사유' })).toBeNull();
  expect(within(grid()).getByRole('columnheader', { name: '크리티컬' })).toBeVisible();
  await userEvent.click(screen.getByRole('button', { name: '닫기' }));
  expect(screen.queryByRole('complementary', { name: '지연 분석' })).toBeNull();
  expect(within(grid()).getByRole('columnheader', { name: '사유' })).toBeVisible();
  expect(screen.getByRole('row', { name: /골조 완료/ })).not.toHaveAttribute('aria-current');
});

test('a filter that hides the picked row takes the panel away', async () => {
  show();
  await userEvent.click(await milestoneRow(/준공/));
  await userEvent.click(screen.getByRole('button', { name: '▲ 지연 전망 2' }));
  expect(screen.queryByRole('complementary', { name: '지연 분석' })).toBeNull();
});

test('the panel never calls the chat or an LLM route', async () => {
  show();
  await userEvent.click(await screen.findByRole('row', { name: /골조 완료/ }));
  await userEvent.click(screen.getByRole('button', { name: '간트에서 보기' }));
  expect(milestoneUrls().every((u) => u.startsWith('/api/schedules/1/milestones'))).toBe(true);
  const called = (fetch as unknown as ReturnType<typeof vi.fn>).mock.calls.map((c) => String(c[0]));
  expect(called.filter((u) => /chat|llm|agent|message/i.test(u))).toEqual([]);
});

// Task 6(R-18 ②): 판 머리 아래 한 줄에 그 줄의 기한 종류 · 기한 · 잔여일 · 기한 대비 · Plan 대비 — 서버 글 그대로, 없으면 「—」.
// 표가 2칸으로 줄거나 판이 표를 대신해도 볼 수 있게 세 방식 모두에서.
test.each([1568, 900, 640])('the panel head line carries the hidden columns at %ipx', async (w) => {
  fakeWidth(w);
  show();
  await userEvent.click(await screen.findByRole('row', { name: /골조 완료/ }));
  const pairs = () => [...panel().querySelectorAll('.ms-why-facts > li')].map((li) => li.textContent);
  expect(pairs()).toEqual(['기한 종류: 마일스톤 기한', '기한: 03.22', '잔여일: 19일', '기한 대비: +2일 초과', 'Plan 대비: +3일 지연']);
  await userEvent.click(within(panel()).getByRole('button', { name: w < 700 ? '표로 돌아가기' : '닫기' }));
  await userEvent.click(screen.getByRole('row', { name: /기초 완료/ }));
  expect(pairs()).toEqual(['기한 종류: Plan', '기한: —', '잔여일: —', '기한 대비: —', 'Plan 대비: +3일 지연']);
});

// Task 6 fix round 1(M-3): 판의 이름은 「지연 분석」(용어 41) — 어느 마일스톤인지는 판 제목이 접근 설명으로 함께 읽힌다.
test('the panel is described by its title', async () => {
  show();
  await userEvent.click(await screen.findByRole('row', { name: /골조 완료/ }));
  expect(panel()).toHaveAccessibleDescription('지연 분석 — 골조 완료');
});
