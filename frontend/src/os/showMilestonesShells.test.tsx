// 마일스톤 위젯 Task 8 고침 1(C-1): 태블릿 · 전화 셸에서도 「열어 줘」(show=milestones) 한 번은 위젯을 한 번만 켜고 저장한다 —
// 셸이 다시 그려지거나(에이전트 사건 · 승인 수) 다시 마운트돼도(화면 형태 전환) 다시 켜지 않는다. 사용자가 끈 위젯은 꺼진 채.
import { act, cleanup, render, screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { afterEach, beforeAll, beforeEach, expect, test, vi } from 'vitest';
import { registerPrograms } from '../programs';
import Progress from '../programs/progress/Progress';
import { DEFAULT_WIDGET_LAYOUT } from '../programs/progress/widgetLayout';
import { mockProgress, P, stubProgressApi } from '../shared/progress/testKit';
import { forgetSchedules } from '../shared/schedule/scheduleStore';
import { setup } from '../shared/schedule/testKit';
import { setAgentViewPacing, setAgentWindowSync, useAgentView } from './agentView';
import { useApprovals } from './approvals';
import { useCurrentSchedule } from './currentSchedule';
import MobileShell from './MobileShell';
import { resetShellState } from './shellReset';
import TabletShell from './TabletShell';
import { useWindows } from './windowStore';

beforeAll(() => registerPrograms());

const KEY = 'chronos.progress.widgets';
let saves: string[] = [];

beforeEach(() => {
  localStorage.clear();
  setup();
  stubProgressApi();
  useWindows.setState({ wins: [] } as never);
  localStorage.setItem(KEY, JSON.stringify(DEFAULT_WIDGET_LAYOUT.map((w) => (w.id === 'milestone' ? { ...w, visible: false } : { ...w }))));
  saves = [];
  const setItem = Storage.prototype.setItem;
  vi.spyOn(Storage.prototype, 'setItem').mockImplementation(function (this: Storage, k: string, v: string) {
    if (k === KEY) saves.push(v);
    return setItem.call(this, k, v);
  });
});
afterEach(() => {
  cleanup();
  resetShellState();
  vi.restoreAllMocks();
  vi.unstubAllGlobals();
  useWindows.getState().reset();
  useAgentView.getState().reset();
  useApprovals.setState({ pending: 0 });
  useCurrentSchedule.setState({ current: null });
  forgetSchedules();
  localStorage.clear();
});

const widget = () => document.querySelector('[data-widget-id="milestone"]');
const visibleSaved = () => (JSON.parse(localStorage.getItem(KEY) ?? '[]') as { id: string; visible: boolean }[]).find((w) => w.id === 'milestone')?.visible;
const openMilestones = () => act(() => void useWindows.getState().open('milestones', { id: '1' }));

/** 셸을 여러 번 다시 그린다: 에이전트 초점 · 도구 사건 · 승인 수. */
function churn() {
  for (let n = 1; n <= 3; n += 1) {
    act(() => useAgentView.setState((s) => ({ focus: { ...s.focus, active: true, programId: 'progress', label: `읽는 중 ${n}`, stepN: n } })));
    act(() => useApprovals.setState({ pending: n }));
  }
  act(() => useAgentView.getState().reset());
}

async function hideByHand() {
  await userEvent.click(screen.getByRole('button', { name: '배치 편집' }));
  await userEvent.click(screen.getByRole('button', { name: '마일스톤 숨기기' }));
  await userEvent.click(screen.getByRole('button', { name: '편집 완료' }));
  expect(widget()).toBeNull();
  expect(visibleSaved()).toBe(false);
}

async function oneRequestActsOnce(Shell: () => React.JSX.Element) {
  const view = render(<Shell />);
  openMilestones();
  await waitFor(() => expect(widget()).not.toBeNull(), { timeout: 3000 });
  expect(visibleSaved()).toBe(true);
  expect(saves).toHaveLength(1);
  churn();
  expect(saves).toHaveLength(1); // 다시 그려도 저장하지 않는다

  await hideByHand();
  churn();
  expect(widget()).toBeNull(); // 사용자가 끈 위젯은 에이전트가 무엇을 해도 꺼진 채
  expect(visibleSaved()).toBe(false);

  view.unmount(); // 화면 형태 전환 = 셸이 다시 마운트된다
  render(<Shell />);
  await screen.findByRole('button', { name: '배치 편집 (숨김 1)' }, { timeout: 3000 });
  churn();
  expect(widget()).toBeNull();
  expect(visibleSaved()).toBe(false);

  openMilestones(); // 두 번째 「열어 줘」는 다시 켠다
  await waitFor(() => expect(widget()).not.toBeNull(), { timeout: 3000 });
  expect(visibleSaved()).toBe(true);
}

test('tablet: one 「열어 줘」 turns the widget on once — re-renders, agent events and a remount do not turn it on again', async () => {
  vi.stubGlobal('innerWidth', 1024);
  vi.stubGlobal('innerHeight', 1366);
  await oneRequestActsOnce(TabletShell);
});

test('phone: one 「열어 줘」 turns the widget on once — re-renders, agent events and a remount do not turn it on again', async () => {
  vi.stubGlobal('innerWidth', 390);
  vi.stubGlobal('innerHeight', 844);
  await oneRequestActsOnce(MobileShell);
});

// 사진 r2(R-44): 전화 대화 탭에서 에이전트가 도는 동안 한 「열어 줘」는 탭을 따라가지 않지만 버려지지도 않는다 — 공정률이 그려질 때
// 한 번 켜고 뗀다. 사용자가 숨긴 뒤에는 꺼진 채, 두 번째 「열어 줘」는 다시 켠다.
async function goToProgress() {
  await userEvent.click(screen.getByRole('button', { name: '일정·현장' }));
  await userEvent.click(screen.getByRole('tab', { name: '공정률' }));
}
function openWhileAgentRuns() {
  act(() => useAgentView.setState((s) => ({ focus: { ...s.focus, active: true, programId: 'progress', label: '여는 중', stepN: 1 } })));
  openMilestones();
  act(() => useAgentView.getState().reset());
}

test('phone: 「열어 줘」 from the chat tab while the agent runs is kept and honoured once when the progress view is drawn', async () => {
  vi.stubGlobal('innerWidth', 390);
  vi.stubGlobal('innerHeight', 844);
  useCurrentSchedule.setState({ current: { id: 1, name: '일정' } }); // 메뉴바에서 고른 일정(탭으로 갈 때 params 가 비므로)
  render(<MobileShell />);
  openWhileAgentRuns();
  expect(screen.queryByRole('tab', { name: '공정률' })).toBeNull(); // 대화 탭에 머문다
  expect(saves).toHaveLength(0);
  await goToProgress();
  await waitFor(() => expect(widget()).not.toBeNull(), { timeout: 3000 });
  expect(visibleSaved()).toBe(true);
  expect(saves).toHaveLength(1);

  await hideByHand();
  await userEvent.click(screen.getByRole('button', { name: '대화' }));
  await goToProgress();
  await screen.findByRole('button', { name: '배치 편집 (숨김 1)' }, { timeout: 3000 });
  expect(widget()).toBeNull(); // 쓴 요청은 다시 켜지 않는다
  expect(visibleSaved()).toBe(false);

  await userEvent.click(screen.getByRole('button', { name: '대화' }));
  openWhileAgentRuns(); // 두 번째 「열어 줘」
  await goToProgress();
  await waitFor(() => expect(widget()).not.toBeNull(), { timeout: 3000 });
  expect(visibleSaved()).toBe(true);
});

// task-8 m-1: 지켜지지 못한 요청이 나중에 켜지 않는다 — 공정률을 못 읽으면 그 자리에서 버린다(늦게 켜지 않는다). 그 뒤 사용자가 직접
// 켰다 숨긴 위젯은 숨긴 채.
test('phone: a kept 「열어 줘」 is dropped when progress fails to load — it never turns the widget on later', async () => {
  vi.stubGlobal('innerWidth', 390);
  vi.stubGlobal('innerHeight', 844);
  useCurrentSchedule.setState({ current: { id: 1, name: '일정' } });
  render(<MobileShell />);
  openWhileAgentRuns();
  mockProgress({ status: 500, body: { detail: '잠시 뒤에 다시' } });
  await goToProgress();
  await waitFor(() => expect(useWindows.getState().wins.some((w) => w.params?.show !== undefined)).toBe(false), { timeout: 3000 });

  await userEvent.click(screen.getByRole('button', { name: '대화' }));
  mockProgress(P);
  await goToProgress();
  await screen.findByRole('button', { name: '배치 편집 (숨김 1)' }, { timeout: 3000 });
  expect(widget()).toBeNull();
  expect(saves).toHaveLength(0);
});

// R-49(task-11 고침 검토 I-1): 같은 턴에 ui.open_window(milestones) 다음 milestones.read 가 오면, 그 도구의 cue 가 공정률 창을
// stageFocus('progress', {id}) 로 앞으로 내며 params 를 바꾼다 — 남겨 둔 「열어 줘」가 그래도 살아남아 공정률에서 한 번 쓰인다.
const toolCue = () => act(() => void useWindows.getState().stageFocus('progress', { id: '1' }));

test('phone: 「열어 줘」 followed by milestones.read in the same turn is still honoured once on the progress view', async () => {
  vi.stubGlobal('innerWidth', 390);
  vi.stubGlobal('innerHeight', 844);
  useCurrentSchedule.setState({ current: { id: 1, name: '일정' } });
  render(<MobileShell />);
  act(() => useAgentView.setState((s) => ({ focus: { ...s.focus, active: true, programId: 'progress', label: '여는 중', stepN: 1 } })));
  openMilestones();
  toolCue();
  act(() => useAgentView.getState().reset());
  expect(screen.queryByRole('tab', { name: '공정률' })).toBeNull(); // 대화 탭에 머문다
  await goToProgress();
  await waitFor(() => expect(widget()).not.toBeNull(), { timeout: 3000 });
  expect(saves).toHaveLength(1);
  await hideByHand();
  toolCue(); // 쓴 뒤의 도구 사건은 꺼진 위젯을 켜지 않는다
  await userEvent.click(screen.getByRole('button', { name: '대화' }));
  await goToProgress();
  await screen.findByRole('button', { name: '배치 편집 (숨김 1)' }, { timeout: 3000 });
  expect(widget()).toBeNull();
  expect(saves).toHaveLength(2); // 켬 1 · 숨김 1 — 다시 켜지 않았다
});

test('tablet: a request carried over by the next tool cue turns the widget on once, and stays off after it is hidden', async () => {
  vi.stubGlobal('innerWidth', 1024);
  vi.stubGlobal('innerHeight', 1366);
  render(<TabletShell />);
  act(() => {
    useWindows.getState().open('milestones', { id: '1' });
    useWindows.getState().stageFocus('progress', { id: '1' }); // 공정률을 읽기 전에 다음 cue
  });
  await waitFor(() => expect(widget()).not.toBeNull(), { timeout: 3000 });
  expect(saves).toHaveLength(1);
  expect(useWindows.getState().wins.some((w) => w.params?.show !== undefined)).toBe(false); // 쓴 뒤 남지 않는다
  await hideByHand();
  toolCue();
  churn();
  expect(widget()).toBeNull();
  expect(visibleSaved()).toBe(false);
  expect(saves).toHaveLength(2);
});

// R-49 · task-11 고침 검토 m-1: 남겨 둔 요청은 공정률 대시보드에서만 쓴다 — 「현장 점검」에서는 보기를 몰래 바꾸지 않고 남겨 두었다가,
// 사용자가 「공정률」로 가면 한 번 쓴다.
test('phone: a kept 「열어 줘」 waits on the 현장 점검 view and is honoured on the dashboard', async () => {
  vi.stubGlobal('innerWidth', 390);
  vi.stubGlobal('innerHeight', 844);
  useCurrentSchedule.setState({ current: { id: 1, name: '일정' } });
  render(<MobileShell />);
  openWhileAgentRuns();
  await userEvent.click(screen.getByRole('button', { name: '일정·현장' }));
  await userEvent.click(screen.getByRole('tab', { name: '현장 점검' }));
  await waitFor(() => expect(document.querySelector('.pg-tab.is-field-view')).not.toBeNull(), { timeout: 3000 });
  await new Promise((r) => setTimeout(r, 300)); // 공정률을 읽을 틈
  expect(document.querySelector('.pg-tab.is-field-view')).not.toBeNull(); // 보기를 바꾸지 않았다
  expect(saves).toHaveLength(0);
  expect(useWindows.getState().wins.some((w) => w.params?.show === 'milestones')).toBe(true); // 남아 있다
  await userEvent.click(screen.getByRole('tab', { name: '공정률' }));
  await waitFor(() => expect(widget()).not.toBeNull(), { timeout: 3000 });
  expect(saves).toHaveLength(1);
  expect(useWindows.getState().wins.some((w) => w.params?.show !== undefined)).toBe(false);
});

// 사진 r3: 태블릿에서 강조(data-flash) 기록이 요청 하나에 2~3번이었다 — 강조를 붙이는 일은 요청마다 한 번이다(확인 스크립트의 기록은
// 강조가 붙은 동안 같은 요소의 다른 속성 바뀜까지 센다).
// 사진 r4(O_tabP_1a_flash): 공정률을 이미 읽은 화면에 온 요청은 붙음 → 9ms 뒤 뗌 → 다시 붙음이었다 — 셸의 따라가기 effect 가 그린 때의
// 옛 wins(쓰기 전 show 가 든 params)를 다시 넘겨, 공정률이 새 사본을 또 하나의 요청으로 썼다. 떼는 것도 세고 두 번째 요청도 본다.
test('tablet: one request sets the highlight exactly once, also when progress is already loaded', async () => {
  vi.stubGlobal('innerWidth', 1024);
  vi.stubGlobal('innerHeight', 1366);
  const set = Element.prototype.setAttribute;
  const remove = Element.prototype.removeAttribute;
  let flashes = 0;
  let removals = 0;
  vi.spyOn(Element.prototype, 'setAttribute').mockImplementation(function (this: Element, k: string, v: string) {
    if (k === 'data-flash') flashes += 1;
    return set.call(this, k, v);
  });
  vi.spyOn(Element.prototype, 'removeAttribute').mockImplementation(function (this: Element, k: string) {
    if (k === 'data-flash' && this.hasAttribute(k)) removals += 1; // 실제로 떼는 것만(확인 스크립트의 속성 기록과 같게)
    return remove.call(this, k);
  });
  render(<TabletShell />);
  openMilestones();
  await waitFor(() => expect(widget()?.hasAttribute('data-flash')).toBe(true), { timeout: 3000 });
  churn();
  await new Promise((r) => setTimeout(r, 200));
  expect([flashes, removals]).toEqual([1, 0]);

  await waitFor(() => expect(widget()?.hasAttribute('data-flash')).toBe(false), { timeout: 3000 }); // 강조가 끝나기를 기다린다
  flashes = 0;
  removals = 0;
  openMilestones(); // 공정률을 다 읽은 화면에 두 번째 요청
  await waitFor(() => expect(widget()?.hasAttribute('data-flash')).toBe(true), { timeout: 3000 });
  churn();
  await new Promise((r) => setTimeout(r, 200));
  expect([flashes, removals]).toEqual([1, 0]);
  expect(saves).toHaveLength(1);
});


// 재검토 N-1: 기본 「열어 줘」는 id 없이 온다(안내가 program 만 넘기게 한다 · open_window 의 params 기본 {}) — 진짜 cue 길로
// ui.open_window(milestones) → open_window 사건 → milestones.read 를 차례로 넣는다. id 없는 요청은 지금 일정의 것이라 이어 붙는다.
function agentTurnOpensThenReads() {
  setAgentWindowSync(true);
  try {
    act(() => useAgentView.getState().onToolStart({ run_id: 1, n: 1, call_id: 'c1', tool: 'ui.open_window', program: null, arguments: JSON.stringify({ program: 'milestones' }) }));
    act(() => void useWindows.getState().open('milestones', {})); // chatStore 의 open_window 사건(params 기본 {})
    act(() => useAgentView.getState().onToolStart({ run_id: 1, n: 2, call_id: 'c2', tool: 'milestones.read', program: 'progress', arguments: '{}' }));
  } finally {
    setAgentWindowSync(false);
  }
}

test('phone: an id-less 「열어 줘」 then milestones.read through the real cues is kept and honoured once', async () => {
  vi.stubGlobal('innerWidth', 390);
  vi.stubGlobal('innerHeight', 844);
  useCurrentSchedule.setState({ current: { id: 1, name: '일정' } });
  render(<MobileShell />);
  agentTurnOpensThenReads();
  expect(useWindows.getState().wins.find((w) => w.programId === 'progress')?.params).toMatchObject({ id: '1', show: 'milestones' });
  act(() => useAgentView.getState().reset());
  await goToProgress();
  await waitFor(() => expect(widget()).not.toBeNull(), { timeout: 3000 });
  expect(saves).toHaveLength(1);
  await hideByHand();
  await userEvent.click(screen.getByRole('button', { name: '대화' }));
  await goToProgress();
  await screen.findByRole('button', { name: '배치 편집 (숨김 1)' }, { timeout: 3000 });
  expect(saves).toHaveLength(2);
});

/** 바탕화면 창처럼: 공정률 창의 params 를 저장소에서 그대로 넘긴다(Window.tsx 의 ProgramView). */
function DesktopProgress() {
  const win = useWindows((s) => s.wins.find((w) => w.programId === 'progress'));
  return win ? <Progress windowId={win.id} params={win.params} /> : null;
}

test('desktop: an id-less 「열어 줘」 then milestones.read is honoured exactly once', async () => {
  useCurrentSchedule.setState({ current: { id: 1, name: '일정' } });
  render(<DesktopProgress />);
  agentTurnOpensThenReads();
  await waitFor(() => expect(widget()).not.toBeNull(), { timeout: 3000 });
  expect(saves).toHaveLength(1);
  expect(useWindows.getState().wins.some((w) => w.params?.show !== undefined)).toBe(false);
  await hideByHand();
  setAgentWindowSync(true);
  act(() => useAgentView.getState().onToolStart({ run_id: 2, n: 1, call_id: 'c3', tool: 'milestones.read', program: 'progress', arguments: '{}' }));
  setAgentWindowSync(false);
  churn();
  expect(widget()).toBeNull();
  expect(saves).toHaveLength(2);
});

// 재검토 N-2: 「현장 점검」을 여는 open(view=field — 메뉴바 · 주의할 일정 · 연락 말풍선)은 남은 요청을 쓰지 않고 남겨 둔다(보기를 바꾸지 않는다).
test('desktop: opening the field view keeps a pending request pending and the field screen stays', async () => {
  useCurrentSchedule.setState({ current: { id: 1, name: '일정' } });
  act(() => void useWindows.getState().open('milestones', {}));
  act(() => void useWindows.getState().open('progress', { view: 'field' })); // MenuBar 의 「현장 모바일 점검」
  render(<DesktopProgress />);
  await waitFor(() => expect(document.querySelector('.pg-tab.is-field-view')).not.toBeNull(), { timeout: 3000 });
  await new Promise((r) => setTimeout(r, 300));
  expect(document.querySelector('.pg-tab.is-field-view')).not.toBeNull();
  expect(saves).toHaveLength(0);
  expect(useWindows.getState().wins.find((w) => w.programId === 'progress')?.params?.show).toBe('milestones');
  act(() => void useWindows.getState().open('progress', { id: '1' })); // 대시보드로 열면 그때 한 번
  await waitFor(() => expect(widget()).not.toBeNull(), { timeout: 3000 });
  expect(saves).toHaveLength(1);
});

// 재검토 N-4: id 없는 「열어 줘」는 지금 일정의 것이다 — 다른 일정 id 의 cue/open 에는 이어 붙이지 않는다(그 일정 판에서 켜지 않는다).
// 지금 일정 id 의 cue 에는 그대로 이어 붙는다.
test('an id-less 「열어 줘」 is not carried onto a cue for another schedule; a cue for the current schedule still carries it', async () => {
  useCurrentSchedule.setState({ current: { id: 1, name: '일정' } });
  const params = () => useWindows.getState().wins.find((w) => w.programId === 'progress')?.params;
  act(() => void useWindows.getState().open('milestones', {}));
  act(() => void useWindows.getState().open('progress', { id: '2' })); // 다른 일정으로의 open
  expect(params()).toEqual({ id: '2' });
  act(() => void useWindows.getState().open('milestones', {}));
  act(() => void useWindows.getState().stageFocus('progress', { id: '2' })); // 다른 일정의 도구 cue
  expect(params()).toEqual({ id: '2' });
  // 일정 2 도 읽히게 해서(일정 1 의 자료로 답한다), 요청이 남았다면 그 판에서 켜졌을 것을 본다
  const served = globalThis.fetch;
  vi.stubGlobal('fetch', (input: RequestInfo | URL, init?: RequestInit) => served(String(input).replace('/api/schedules/2', '/api/schedules/1'), init));
  render(<DesktopProgress />);
  await screen.findByRole('button', { name: '배치 편집 (숨김 1)' }, { timeout: 3000 });
  await new Promise((r) => setTimeout(r, 200));
  expect(widget()).toBeNull();
  expect(saves).toHaveLength(0);
  cleanup();
  act(() => void useWindows.getState().open('milestones', {}));
  act(() => void useWindows.getState().stageFocus('progress', { id: '1' })); // 지금 일정의 cue 는 잇는다
  expect(params()).toEqual({ id: '1', show: 'milestones' });
});

// 재검토 N-5: 바탕화면에서 현장 params 에 실려 기다리던 요청은 창 안 토글로 대시보드에 가면(실제 보기를 따라) 그때 한 번 쓴다.
test('desktop: a request waiting on field-view params is honoured once when the in-window toggle goes to the dashboard', async () => {
  useCurrentSchedule.setState({ current: { id: 1, name: '일정' } });
  act(() => void useWindows.getState().open('milestones', {}));
  act(() => void useWindows.getState().open('progress', { view: 'field' }));
  render(<DesktopProgress />);
  await waitFor(() => expect(document.querySelector('.pg-tab.is-field-view')).not.toBeNull(), { timeout: 3000 });
  await new Promise((r) => setTimeout(r, 300));
  expect(saves).toHaveLength(0);
  await userEvent.click(screen.getByRole('button', { name: '현장 모바일 점검' })); // 창 안 토글 → 대시보드
  await waitFor(() => expect(widget()).not.toBeNull(), { timeout: 3000 });
  expect(saves).toHaveLength(1);
  expect(useWindows.getState().wins.some((w) => w.params?.show !== undefined)).toBe(false);
  churn();
  expect(saves).toHaveLength(1);
});

// 재검토 시험 공백(보호): 「현장 점검」 params 로 그려진 창에 새 「열어 줘」(id 없는 params 가 옛 것을 갈아 끼움)가 오면 대시보드로
// 돌아와 위젯을 한 번 켠다.
test('desktop: a new 「열어 줘」 on a window showing the field view returns to the dashboard and turns the widget on once', async () => {
  useCurrentSchedule.setState({ current: { id: 1, name: '일정' } });
  act(() => void useWindows.getState().open('progress', { view: 'field' }));
  render(<DesktopProgress />);
  await waitFor(() => expect(document.querySelector('.pg-tab.is-field-view')).not.toBeNull(), { timeout: 3000 });
  act(() => void useWindows.getState().open('milestones', {}));
  await waitFor(() => expect(widget()).not.toBeNull(), { timeout: 3000 });
  expect(document.querySelector('.pg-tab.is-field-view')).toBeNull();
  expect(saves).toHaveLength(1);
  churn();
  expect(saves).toHaveLength(1);
});

// 전체 검토 I-2: 기본 모드(stage)에서 ui.open_window(milestones) 하나는 tool_start cue 와 open_window 사건 둘로 온다. show 는 사건만
// 싣는다 — cue 까지 실으면 한 요청이 두 번 들어와, 앞선 도구 cue 가 줄 서 있을 때 늦게 온 cue 가 사용자가 그 사이 숨긴 위젯을 다시 켠다.
const OPEN_CUE = { run_id: 1, call_id: 'c9', tool: 'ui.open_window', program: null, arguments: JSON.stringify({ program: 'milestones' }) };
const openEvent = () => act(() => void useWindows.getState().open('milestones', {})); // chatStore 의 open_window 사건
/** 늦게 온 cue: 진짜 cue 길(onToolStart → resolveToolTarget → stageLayout)로 넣는다. */
function lateOpenCue() {
  setAgentWindowSync(true);
  try {
    act(() => useAgentView.getState().onToolStart({ ...OPEN_CUE, n: 2 }));
  } finally {
    setAgentWindowSync(false);
  }
}

async function lateCueKeepsItHidden() {
  openEvent();
  await waitFor(() => expect(widget()).not.toBeNull(), { timeout: 3000 });
  expect(saves).toHaveLength(1);
  await hideByHand();
  lateOpenCue();
  churn();
  await new Promise((r) => setTimeout(r, 200));
  expect(widget()).toBeNull(); // 사용자가 숨긴 위젯은 늦은 cue 가 와도 꺼진 채
  expect(visibleSaved()).toBe(false);
  expect(saves).toHaveLength(2); // 켬 1 · 숨김 1
}

test('tablet: the delayed cue of the same 「열어 줘」 does not turn a widget the user has hidden back on', async () => {
  vi.stubGlobal('innerWidth', 1024);
  vi.stubGlobal('innerHeight', 1366);
  useCurrentSchedule.setState({ current: { id: 1, name: '일정' } });
  render(<TabletShell />);
  await lateCueKeepsItHidden();
});

test('phone: the delayed cue of the same 「열어 줘」 does not turn a widget the user has hidden back on', async () => {
  vi.stubGlobal('innerWidth', 390);
  vi.stubGlobal('innerHeight', 844);
  useCurrentSchedule.setState({ current: { id: 1, name: '일정' } });
  render(<MobileShell />);
  await goToProgress();
  await lateCueKeepsItHidden();
});

// 바탕화면은 진짜 줄 서기로: 앞선 도구 cue 둘(하나당 1.2초) 뒤에 선 ui.open_window 의 cue 가, 사건이 켠 위젯을 사용자가 숨긴 뒤에 온다.
test('desktop: a 「열어 줘」 cue queued behind earlier tool cues arrives after the user hid the widget — it stays hidden', async () => {
  useCurrentSchedule.setState({ current: { id: 1, name: '일정' } });
  render(<DesktopProgress />);
  setAgentWindowSync(true);
  setAgentViewPacing(true);
  try {
    act(() => {
      const av = useAgentView.getState();
      av.onToolStart({ run_id: 1, n: 1, call_id: 'c1', tool: 'milestones.read', program: 'progress', arguments: '{}' });
      av.onToolStart({ run_id: 1, n: 2, call_id: 'c2', tool: 'progress.read', program: 'progress', arguments: '{}' });
      av.onToolStart({ ...OPEN_CUE, n: 3 }); // 2.4초 뒤에 온다
    });
    openEvent(); // 사건은 바로 온다
    await waitFor(() => expect(widget()).not.toBeNull(), { timeout: 3000 });
    expect(saves).toHaveLength(1);
    await hideByHand();
    expect(useAgentView.getState().focus.stepN).toBeLessThan(3); // 아직 늦은 cue 가 오기 전이다
    await waitFor(() => expect(useAgentView.getState().focus.stepN).toBe(3), { timeout: 5000 });
    await new Promise((r) => setTimeout(r, 200));
    expect(widget()).toBeNull();
    expect(visibleSaved()).toBe(false);
    expect(saves).toHaveLength(2);
  } finally {
    setAgentViewPacing(false);
    setAgentWindowSync(false);
  }
}, 15000);

// 공정률을 읽은 화면에 cue 와 사건이 차례로 와도 강조는 한 번 붙고, 떼였다 다시 붙지 않는다.
test('desktop: the cue and the event of one 「열어 줘」 on a loaded progress window set the highlight exactly once', async () => {
  useCurrentSchedule.setState({ current: { id: 1, name: '일정' } });
  act(() => void useWindows.getState().open('progress', { id: '1' }));
  render(<DesktopProgress />);
  await screen.findByRole('button', { name: '배치 편집 (숨김 1)' }, { timeout: 3000 });
  const set = Element.prototype.setAttribute;
  const remove = Element.prototype.removeAttribute;
  let flashes = 0;
  let removals = 0;
  vi.spyOn(Element.prototype, 'setAttribute').mockImplementation(function (this: Element, k: string, v: string) {
    if (k === 'data-flash') flashes += 1;
    return set.call(this, k, v);
  });
  vi.spyOn(Element.prototype, 'removeAttribute').mockImplementation(function (this: Element, k: string) {
    if (k === 'data-flash' && this.hasAttribute(k)) removals += 1;
    return remove.call(this, k);
  });
  setAgentWindowSync(true);
  try {
    act(() => useAgentView.getState().onToolStart({ ...OPEN_CUE, n: 1 })); // cue 가 먼저(줄이 비어 있을 때)
  } finally {
    setAgentWindowSync(false);
  }
  await new Promise((r) => setTimeout(r, 100));
  openEvent();
  await waitFor(() => expect(widget()?.hasAttribute('data-flash')).toBe(true), { timeout: 3000 });
  await new Promise((r) => setTimeout(r, 200));
  expect([flashes, removals]).toEqual([1, 0]);
  expect(saves).toHaveLength(1);
});

// 전체 검토 I-1 · R-50: 창 안 토글([현장 모바일 점검] 단추)로 현장 보기를 보는 중에 온 새 「열어 줘」는 대시보드로 돌아와 위젯을 한 번
// 켠다 — 기다리는 것은 그 open 자체가 현장 보기를 청한 때(view=field)뿐이다(위의 N-2 · 전화 현장 탭 시험).
const fieldToggle = () => screen.getAllByRole('button', { name: '현장 모바일 점검' }).find((b) => b.hasAttribute('aria-pressed'))!;

async function newRequestLeavesToggledFieldView() {
  await screen.findByRole('button', { name: '배치 편집 (숨김 1)' }, { timeout: 3000 });
  await userEvent.click(fieldToggle());
  await waitFor(() => expect(document.querySelector('.pg-tab.is-field-view')).not.toBeNull(), { timeout: 3000 });
  openEvent();
  await waitFor(() => expect(widget()).not.toBeNull(), { timeout: 3000 });
  expect(document.querySelector('.pg-tab.is-field-view')).toBeNull();
  expect(visibleSaved()).toBe(true);
  expect(saves).toHaveLength(1);
  expect(useWindows.getState().wins.some((w) => w.params?.show !== undefined)).toBe(false);
  churn();
  expect(saves).toHaveLength(1);
}

test('desktop: a new 「열어 줘」 while the in-window toggle shows the field view returns to the dashboard and turns the widget on once', async () => {
  useCurrentSchedule.setState({ current: { id: 1, name: '일정' } });
  act(() => void useWindows.getState().open('progress', { id: '1' }));
  render(<DesktopProgress />);
  await newRequestLeavesToggledFieldView();
});

test('tablet: a new 「열어 줘」 while the in-window toggle shows the field view returns to the dashboard and turns the widget on once', async () => {
  vi.stubGlobal('innerWidth', 1024);
  vi.stubGlobal('innerHeight', 1366);
  useCurrentSchedule.setState({ current: { id: 1, name: '일정' } });
  render(<TabletShell />);
  await userEvent.click(within(screen.getByRole('navigation', { name: '태블릿 탐색' })).getByRole('button', { name: /공정률/ })); // 레일의 「공정률」
  await newRequestLeavesToggledFieldView();
});

// 전체 검토 M-1: 전화 셸의 따라가기도 그린 때의 wins 가 아니라 지금 저장소를 본다(태블릿 r4 와 같은 꼴) — 공정률 탭을 보는 중 온 요청이
// 같은 틱에 쓴 요청의 옛 사본으로 다시 와 강조가 떼였다 다시 붙지 않는다.
test('phone: one request on the loaded progress tab sets the highlight exactly once', async () => {
  vi.stubGlobal('innerWidth', 390);
  vi.stubGlobal('innerHeight', 844);
  useCurrentSchedule.setState({ current: { id: 1, name: '일정' } });
  render(<MobileShell />);
  await goToProgress();
  await screen.findByRole('button', { name: '배치 편집 (숨김 1)' }, { timeout: 3000 });
  const set = Element.prototype.setAttribute;
  const remove = Element.prototype.removeAttribute;
  let flashes = 0;
  let removals = 0;
  vi.spyOn(Element.prototype, 'setAttribute').mockImplementation(function (this: Element, k: string, v: string) {
    if (k === 'data-flash') flashes += 1;
    return set.call(this, k, v);
  });
  vi.spyOn(Element.prototype, 'removeAttribute').mockImplementation(function (this: Element, k: string) {
    if (k === 'data-flash' && this.hasAttribute(k)) removals += 1;
    return remove.call(this, k);
  });
  for (const expectSaves of [1, 1]) {
    flashes = 0;
    removals = 0;
    openMilestones(); // 첫 요청(꺼진 위젯을 켠다) · 두 번째 요청(이미 보이는 위젯)
    await waitFor(() => expect(widget()?.hasAttribute('data-flash')).toBe(true), { timeout: 3000 });
    churn();
    await new Promise((r) => setTimeout(r, 200));
    expect([flashes, removals]).toEqual([1, 0]);
    expect(saves).toHaveLength(expectSaves);
    await waitFor(() => expect(widget()?.hasAttribute('data-flash')).toBe(false), { timeout: 3000 }); // 강조가 끝나기를 기다린다
  }
});
