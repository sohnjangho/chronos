import { act, fireEvent, render, screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { afterEach, describe, expect, test, vi } from 'vitest';
import { useApprovals } from '../../os/approvals';
import { ROW_H } from '../../shared/gantt/Bars';
import { json } from '../../test-helpers';
import DraftReview from './DraftReview';
import manifest from './index';
import { fetchMock, gets, importedReview, NO_EDITS, openSpy, puts, replyToPut, REVIEW, setup } from './testKit';
import { exportParams } from '../../shared/export/open';

const PARAMS = { id: '7', session: '3' };

async function renderReview(params: Record<string, string> = PARAMS) {
  const view = render(<DraftReview windowId="w1" params={params} />);
  await screen.findByRole('list', { name: '작업 목록' });
  return view;
}

const box = (name: string) => screen.getByRole('checkbox', { name });
const summary = () => screen.getByRole('group', { name: '요약' });
const list = () => screen.getByRole('list', { name: '작업 목록' });
/** 보이는 액티비티 줄의 id(WBS 묶음 줄은 data-id 가 없다). */
const shown = () => within(list()).queryAllByRole('listitem').flatMap((li) => li.getAttribute('data-id') ?? []);

afterEach(() => {
  vi.useRealTimers();
  vi.unstubAllGlobals();
});

describe('지시서 시험', () => {
  test('요약 띠에 완료 전→후와 수가 보인다', async () => {
    setup();
    await renderReview();
    expect(summary()).toHaveTextContent('완료 예정 2029-01-18 2029-01-11 (5일 당겨짐)');
    expect(summary()).toHaveTextContent('작업 5/6');
    expect(summary()).toHaveTextContent('못 박은 날짜 2');
    expect(summary()).toHaveTextContent('크리티컬 3');
    expect(within(summary()).getByText('지킬 수 없는 날짜 1')).toHaveClass('is-danger');
    expect(within(summary()).getByText('2029-01-18').tagName).toBe('S');
  });

  test('체크를 끄면 PUT 에 removed 가 실린다', async () => {
    setup();
    await renderReview();
    await userEvent.click(box('실증특례 심의'));
    await waitFor(() => expect(puts()).toEqual([{ removed: ['A2', 'A3'], start_pins: { A3: '2027-03-15' }, finish_pins: {}, relations_off: [], activities_on: [] }]));
  });

  test('뺀 줄의 체크를 켜면 되돌리고, 마일스톤은 뺄 수 없다', async () => {
    setup();
    await renderReview();
    expect(box('과제 착수')).toBeDisabled();
    expect(box('과제 착수').closest('label')).toHaveAttribute('title', '시작·종료 마일스톤은 뺄 수 없습니다');
    await userEvent.click(box(REVIEW.rows[2].name));
    await waitFor(() => expect(puts()).toEqual([{ removed: [], start_pins: { A3: '2027-03-15' }, finish_pins: {}, relations_off: [], activities_on: [] }]));
  });

  test('남은 작업이 하나뿐이면 체크가 꺼지고 까닭이 보인다', async () => {
    setup({ rows: REVIEW.rows.map((r) => (r.id === 'A1' ? { ...r, removable: false } : r)) });
    await renderReview();
    expect(box('스택 설계')).toBeDisabled();
    expect(box('스택 설계').closest('label')).toHaveAttribute('title', '작업을 모두 뺄 수는 없습니다');
  });

  test('시작 칸에서 날짜를 못 박으면 PUT 에 start_pins', async () => {
    setup();
    await renderReview();
    await userEvent.click(screen.getByRole('button', { name: '스택 설계 시작' }));
    const pop = screen.getByRole('dialog', { name: '스택 설계 시작 못 박기' });
    expect(within(pop).queryByRole('button', { name: '풀기' })).toBeNull();
    fireEvent.change(within(pop).getByLabelText('날짜'), { target: { value: '2027-02-01' } });
    await userEvent.click(within(pop).getByRole('button', { name: '못 박기' }));
    await waitFor(() => expect(puts()).toEqual([{ removed: ['A2'], start_pins: { A3: '2027-03-15', A1: '2027-02-01' }, finish_pins: {}, relations_off: [], activities_on: [] }]));
    expect(screen.queryByRole('dialog')).toBeNull();
  });

  test('못 박힌 칸의 [풀기]는 null 을 보낸다', async () => {
    setup();
    await renderReview();
    await userEvent.click(screen.getByRole('button', { name: '완성검사·사용전 검사 종료' }));
    const pop = screen.getByRole('dialog', { name: '완성검사·사용전 검사 종료 못 박기' });
    expect(within(pop).getByLabelText('날짜')).toHaveValue('2028-01-14');
    expect(within(pop).getByLabelText('날짜')).toHaveAttribute('id', 'dr-pin-date');
    await userEvent.click(within(pop).getByRole('button', { name: '풀기' }));
    await waitFor(() => expect(puts()).toEqual([{ removed: ['A2'], start_pins: { A3: '2027-03-15' }, finish_pins: { A4: null }, relations_off: [], activities_on: [] }]));
  });

  test('요청한 작업은 확인 띠를 거쳐야 빠진다', async () => {
    setup();
    await renderReview();
    await userEvent.click(box('스택 설계'));
    const ask = screen.getByRole('group', { name: '빼기 확인' });
    expect(ask).toHaveTextContent('생성 때 꼭 넣으라고 한 작업입니다. 뺄까요?');
    await userEvent.click(within(ask).getByRole('button', { name: '그대로 두기' }));
    expect(screen.queryByRole('group', { name: '빼기 확인' })).toBeNull();
    expect(box('스택 설계')).toBeChecked();
    expect(puts()).toEqual([]);
    await userEvent.click(box('스택 설계'));
    await userEvent.click(within(screen.getByRole('group', { name: '빼기 확인' })).getByRole('button', { name: '빼기' }));
    await waitFor(() => expect(puts()).toEqual([{ removed: ['A2', 'A1'], start_pins: { A3: '2027-03-15' }, finish_pins: {}, relations_off: [], activities_on: [] }]));
  });

  test('고친 것만 을 켜면 바뀐 줄만 남는다', async () => {
    setup();
    await renderReview();
    expect(shown()).toEqual(['MS-START', 'A1', 'A2', 'A3', 'A4', 'MS-END']);
    await userEvent.click(screen.getByRole('checkbox', { name: '고친 것만' }));
    expect(shown()).toEqual(['A2', 'A3', 'A4', 'MS-END']);
  });

  test('찾기', async () => {
    setup();
    await renderReview();
    await userEvent.type(screen.getByRole('searchbox', { name: '작업 찾기' }), '심의');
    expect(shown()).toEqual(['A3']);
    expect(within(list()).queryByRole('button', { name: /연구개발/ })).toBeNull(); // 보일 줄이 없는 WBS 는 빠진다
    expect(within(list()).getByRole('button', { name: /인허가·실증/ })).toHaveTextContent('1');
  });

  test('WBS 접기', async () => {
    setup();
    await renderReview();
    const group = within(list()).getByRole('button', { name: /연구개발/ });
    expect(group).toHaveAttribute('aria-expanded', 'true');
    await userEvent.click(group);
    expect(group).toHaveAttribute('aria-expanded', 'false');
    expect(shown()).toEqual(['A3', 'A4', 'MS-END']);
  });

  test('waiting 이면 입력이 꺼지고 「승인함에서 보기」가 있다', async () => {
    setup({ status: 'waiting' });
    await renderReview();
    expect(box('실증특례 심의')).toBeDisabled();
    expect(screen.getByRole('button', { name: '스택 설계 시작' })).toBeDisabled();
    expect(screen.queryByRole('button', { name: '저장 요청' })).toBeNull();
    expect(screen.queryByRole('button', { name: '처음 초안으로 되돌리기' })).toBeNull();
    await userEvent.click(screen.getByRole('button', { name: '승인함에서 보기' }));
    expect(openSpy).toHaveBeenCalledWith('approvals');
  });

  test('PUT 409 면 읽기 전용으로 바뀐다', async () => {
    const state = setup();
    await renderReview();
    replyToPut(() => {
      state.view = { ...state.view, status: 'waiting' };
      return json(409, { code: 'draft_closed', message: '이미 저장을 요청한 초안입니다.', detail: null });
    });
    await userEvent.click(box('실증특례 심의'));
    expect(await screen.findByText('이미 저장을 요청한 초안입니다.')).toBeVisible();
    await waitFor(() => expect(box('실증특례 심의')).toBeDisabled());
    expect(screen.getByRole('button', { name: '승인함에서 보기' })).toBeVisible();
  });

  test('저장 요청은 대화로 단추 글을 보낸다', async () => {
    setup();
    await renderReview();
    await userEvent.click(screen.getByRole('button', { name: '저장 요청' }));
    expect(openSpy).toHaveBeenCalledWith('chat', { session: '3', ask: '초안(#7)을 이대로 저장 요청해 줘.' });
    await waitFor(() => expect(box('실증특례 심의')).toBeDisabled());
    expect(screen.queryByRole('button', { name: '저장 요청' })).toBeNull();
  });
});

/** 그 초안의 대화에서 턴이 도는 중(오래 기다리는 시험은 턴이 계속 도는 것으로 둔다). */
const RUNNING = { chat_running: true };
const NOT_RECEIVED = '저장 요청이 접수되지 않았습니다. 대화 창을 확인하고 다시 눌러 주세요.';
const NOT_MADE = '새 초안이 만들어지지 않았습니다. 대화 창을 확인해 주세요.';

describe('저장 요청이 접수됐는지 서버 상태로 확인한다', () => {
  const tick = (ms: number) => act(async () => void (await vi.advanceTimersByTimeAsync(ms)));

  test('턴이 돌다가 끝났는데 아직 open 이면 한도를 기다리지 않고 곧바로 풀고 안내 글', async () => {
    const state = setup(RUNNING);
    await renderReview();
    vi.useFakeTimers();
    fireEvent.click(screen.getByRole('button', { name: '저장 요청' }));
    await tick(6000);
    expect(box('실증특례 심의')).toBeDisabled(); // 턴이 도는 동안은 기다린다
    state.view = { ...state.view, chat_running: false };
    const before = gets();
    await tick(3000);
    expect(box('실증특례 심의')).toBeEnabled();
    expect(screen.getByRole('button', { name: '저장 요청' })).toBeEnabled();
    expect(screen.getByRole('alert')).toHaveTextContent(NOT_RECEIVED);
    await tick(60000);
    expect(gets()).toBe(before + 1);
  });

  test('보낸 뒤 처음 두 번의 읽기에 턴이 돌지 않으면(요청이 턴을 시작하지 못했다) 곧바로 풀고 안내 글', async () => {
    setup();
    await renderReview();
    vi.useFakeTimers();
    fireEvent.click(screen.getByRole('button', { name: '저장 요청' }));
    const before = gets();
    await tick(3000);
    expect(box('실증특례 심의')).toBeDisabled(); // 한 번으로는 풀지 않는다
    expect(screen.queryByRole('alert')).toBeNull();
    await tick(3000);
    expect(box('실증특례 심의')).toBeEnabled();
    expect(screen.getByRole('alert')).toHaveTextContent(NOT_RECEIVED);
    await tick(60000);
    expect(gets()).toBe(before + 2);
  });

  test('첫 읽기에는 돌지 않다가 다음 읽기에 턴이 돌면 계속 기다리고, 그 턴이 끝나면 푼다', async () => {
    const state = setup();
    await renderReview();
    vi.useFakeTimers();
    fireEvent.click(screen.getByRole('button', { name: '저장 요청' }));
    await tick(3000);
    state.view = { ...state.view, chat_running: true };
    await tick(30000);
    expect(box('실증특례 심의')).toBeDisabled();
    expect(screen.queryByRole('alert')).toBeNull();
    state.view = { ...state.view, chat_running: false };
    await tick(3000);
    expect(box('실증특례 심의')).toBeEnabled();
    expect(screen.getByRole('alert')).toHaveTextContent(NOT_RECEIVED);
  });

  test('턴이 끝난 읽기에 이미 waiting 이면 안내 글 없이 승인 대기 화면', async () => {
    const state = setup(RUNNING);
    await renderReview();
    vi.useFakeTimers();
    fireEvent.click(screen.getByRole('button', { name: '저장 요청' }));
    await tick(3000);
    state.view = { ...state.view, chat_running: false, status: 'waiting' };
    await tick(3000);
    expect(screen.getByRole('button', { name: '승인함에서 보기' })).toBeVisible();
    expect(screen.queryByRole('alert')).toBeNull();
  });

  test('보낸 뒤 확인하는 중에는 입력이 꺼지고, waiting 이 오면 그 읽기 전용 화면으로 바뀌고 다시 읽기를 멈춘다', async () => {
    const state = setup();
    await renderReview();
    vi.useFakeTimers();
    fireEvent.click(screen.getByRole('button', { name: '저장 요청' }));
    expect(screen.getByText('저장 요청을 보냈습니다 — 확인하는 중')).toBeVisible();
    expect(box('실증특례 심의')).toBeDisabled();
    const before = gets();
    state.view = { ...state.view, status: 'waiting' };
    await tick(3000);
    expect(gets()).toBe(before + 1);
    expect(screen.getByRole('button', { name: '승인함에서 보기' })).toBeVisible();
    expect(screen.queryByText('저장 요청을 보냈습니다 — 확인하는 중')).toBeNull();
    await tick(9000);
    expect(gets()).toBe(before + 1);
  });

  test('60초 동안 open 이면 다시 고칠 수 있고 아래 띠에 안내 글', async () => {
    setup(RUNNING);
    await renderReview();
    vi.useFakeTimers();
    fireEvent.click(screen.getByRole('button', { name: '저장 요청' }));
    const before = gets();
    await tick(30000);
    expect(gets()).toBe(before + 10);
    expect(box('실증특례 심의')).toBeDisabled();
    await tick(30000);
    expect(box('실증특례 심의')).toBeEnabled();
    expect(screen.getByRole('button', { name: '저장 요청' })).toBeEnabled();
    expect(within(screen.getByRole('region', { name: '알림' })).getByText('저장 요청이 접수되지 않았습니다. 대화 창을 확인하고 다시 눌러 주세요.')).toBeVisible();
    const after = gets();
    await tick(9000);
    expect(gets()).toBe(after);
  });

  test('확인 중 다시 읽기가 한 번 실패해도, 다음 읽기가 되면 오류 글은 남지 않는다', async () => {
    let fail = false;
    const state = setup({}, { '/api/drafts/7/review': () => (fail ? json(500, { code: 'x', message: '요청을 처리할 수 없습니다.', detail: null }) : json(200, state.view)) });
    await renderReview();
    vi.useFakeTimers();
    fireEvent.click(screen.getByRole('button', { name: '저장 요청' }));
    fail = true;
    await tick(3000);
    expect(screen.getByRole('alert')).toHaveTextContent('요청을 처리할 수 없습니다.');
    fail = false;
    state.view = { ...state.view, status: 'waiting' };
    await tick(3000);
    expect(screen.getByRole('button', { name: '승인함에서 보기' })).toBeVisible();
    expect(screen.queryByRole('alert')).toBeNull();
  });

  test('늦게 도착한 옛 GET 은 그 뒤에 보낸 PUT 결과를 덮지 않는다', async () => {
    let hold: ((r: Response) => void) | null = null;
    const state = setup(RUNNING, { '/api/drafts/7/review': () => (hold ? new Promise<Response>((res) => void (hold = res)) : json(200, state.view)) });
    await renderReview();
    vi.useFakeTimers();
    fireEvent.click(screen.getByRole('button', { name: '저장 요청' }));
    await tick(57000);
    hold = () => {}; // 다음(60초 때) GET 은 응답을 붙잡아 둔다
    const stale = state.view;
    await tick(3000);
    expect(box('실증특례 심의')).toBeEnabled();
    const removed = { ...stale, rows: stale.rows.map((r) => (r.id === 'A3' ? { ...r, removed: true, start: null, finish: null } : r)) };
    replyToPut(() => json(200, removed));
    fireEvent.click(box('실증특례 심의'));
    await tick(0);
    expect(box('실증특례 심의')).not.toBeChecked();
    act(() => hold!(json(200, stale)));
    await tick(0);
    expect(box('실증특례 심의')).not.toBeChecked();
  });

  test('창이 닫히면 더 부르지 않는다', async () => {
    setup();
    const view = await renderReview();
    vi.useFakeTimers();
    fireEvent.click(screen.getByRole('button', { name: '저장 요청' }));
    const before = gets();
    view.unmount();
    await tick(9000);
    expect(gets()).toBe(before);
  });
});

describe('에이전트에게 맞춰 달라고 하기', () => {
  const tick = (ms: number) => act(async () => void (await vi.advanceTimersByTimeAsync(ms)));
  const FIT = '에이전트에게 맞춰 달라고 하기';
  const fitButton = () => screen.getByRole('button', { name: FIT });
  const NOTHING = { summary: { ...REVIEW.summary, unmet: 0 }, violations: [] };

  test('지킬 수 없는 날짜가 있을 때만 [에이전트에게 맞춰 달라고 하기]가 켜진다', async () => {
    setup();
    const view = await renderReview();
    expect(fitButton()).toBeEnabled();
    const names = within(view.container.querySelector('.dr-foot') as HTMLElement).getAllByRole('button').map((b) => b.textContent);
    // Task 16: 바닥 줄 맨 앞에 [내보내기…] 가 늘었다(나머지 단추 차례는 그대로).
    expect(names).toEqual(['내보내기…', '처음 초안으로 되돌리기', FIT, '저장 요청']);
    view.unmount();
    setup(NOTHING);
    await renderReview();
    expect(fitButton()).toBeDisabled();
    expect(fitButton()).toHaveAttribute('title', '지킬 수 없는 날짜나 남은 위반이 없습니다');
  });

  test('지킬 수 없는 날짜가 없어도 남은 위반이 있으면 켜진다', async () => {
    setup({ ...NOTHING, violations: ['준공이 기한보다 3일 늦습니다.'] });
    await renderReview();
    expect(fitButton()).toBeEnabled();
  });

  test('저장을 요청한 초안이나 대화가 없는 초안에서는 맞춰 달라고 할 수 없다', async () => {
    setup({ status: 'waiting' });
    const view = await renderReview();
    expect(screen.queryByRole('button', { name: FIT })).toBeNull();
    view.unmount();
    setup({ chat_session_id: null });
    await renderReview({ id: '7' });
    expect(fitButton()).toBeDisabled();
    expect(fitButton()).toHaveAttribute('title', '이 초안을 만든 대화가 없습니다');
  });

  test('누르면 정해진 글을 대화로 보낸다', async () => {
    setup();
    await renderReview();
    vi.useFakeTimers();
    fireEvent.click(fitButton());
    expect(openSpy).toHaveBeenCalledWith('chat', { session: '3', ask: '초안(#7)의 지킬 수 없는 날짜와 남은 위반을 맞춰 줘.' });
    expect(screen.getByRole('status')).toHaveTextContent('에이전트가 맞추는 중입니다');
    expect(box('실증특례 심의')).toBeDisabled();
    expect(screen.queryByRole('button', { name: FIT })).toBeNull();
    expect(screen.queryByRole('button', { name: '저장 요청' })).toBeNull();
  });

  test('턴이 돌다가 끝났는데 새 초안이 없으면 20분을 기다리지 않고 곧바로 풀고 안내 글', async () => {
    const state = setup(RUNNING);
    await renderReview();
    vi.useFakeTimers();
    fireEvent.click(fitButton());
    await tick(60000);
    expect(screen.getByText('에이전트가 맞추는 중입니다')).toBeVisible();
    state.view = { ...state.view, chat_running: false };
    const before = gets();
    await tick(5000);
    expect(screen.queryByText('에이전트가 맞추는 중입니다')).toBeNull();
    expect(box('실증특례 심의')).toBeEnabled();
    expect(fitButton()).toBeEnabled();
    expect(within(screen.getByRole('region', { name: '알림' })).getByRole('alert')).toHaveTextContent(NOT_MADE);
    expect(screen.queryByText('새 초안이 만들어졌습니다')).toBeNull();
    await tick(1200000);
    expect(gets()).toBe(before + 1);
  });

  test('보낸 뒤 처음 두 번의 읽기에 턴이 돌지 않으면(대화가 요청을 받지 못했다) 곧바로 풀고 안내 글', async () => {
    setup();
    await renderReview();
    vi.useFakeTimers();
    fireEvent.click(fitButton());
    const before = gets();
    await tick(5000);
    expect(screen.getByText('에이전트가 맞추는 중입니다')).toBeVisible();
    await tick(5000);
    expect(box('실증특례 심의')).toBeEnabled();
    expect(screen.getByRole('alert')).toHaveTextContent(NOT_MADE);
    await tick(1200000);
    expect(gets()).toBe(before + 2);
  });

  test('턴이 끝난 읽기에 새 초안이 함께 오면 안내 글 없이 새 초안 띠', async () => {
    const state = setup(RUNNING);
    await renderReview();
    vi.useFakeTimers();
    fireEvent.click(fitButton());
    await tick(5000);
    state.view = { ...state.view, chat_running: false, newer_draft_id: 9 };
    await tick(5000);
    expect(screen.getByText('새 초안이 만들어졌습니다')).toBeVisible();
    expect(screen.queryByRole('alert')).toBeNull();
    expect(box('실증특례 심의')).toBeEnabled();
  });

  test('턴이 끝나 풀린 뒤 다시 맞춰 달라고 하면 처음부터 다시 센다', async () => {
    const state = setup(RUNNING);
    await renderReview();
    vi.useFakeTimers();
    fireEvent.click(fitButton());
    await tick(5000);
    state.view = { ...state.view, chat_running: false };
    await tick(5000);
    expect(screen.getByRole('alert')).toHaveTextContent(NOT_MADE);
    fireEvent.click(fitButton());
    expect(screen.queryByRole('alert')).toBeNull();
    await tick(5000);
    expect(box('실증특례 심의')).toBeDisabled(); // 앞 기다림에서 본 「돌았다」를 이어 쓰지 않는다
    await tick(5000);
    expect(screen.getByRole('alert')).toHaveTextContent(NOT_MADE);
  });

  test('새 초안이 생기면 다시 읽기를 멈추고 띠의 [새 초안 보기]가 그 초안으로 창을 바꾼다', async () => {
    const state = setup(RUNNING);
    await renderReview();
    expect(screen.queryByText('새 초안이 만들어졌습니다')).toBeNull();
    vi.useFakeTimers();
    fireEvent.click(fitButton());
    const before = gets();
    await tick(9000);
    expect(gets()).toBe(before + 1); // 5초마다
    await tick(1000);
    expect(gets()).toBe(before + 2);
    state.view = { ...state.view, newer_draft_id: 9 };
    await tick(5000);
    expect(gets()).toBe(before + 3);
    expect(screen.getByText('새 초안이 만들어졌습니다')).toBeVisible();
    expect(screen.queryByText('에이전트가 맞추는 중입니다')).toBeNull();
    expect(box('실증특례 심의')).toBeEnabled();
    expect(fitButton()).toBeEnabled();
    await tick(15000);
    expect(gets()).toBe(before + 3);
    fireEvent.click(screen.getByRole('button', { name: '새 초안 보기' }));
    expect(openSpy).toHaveBeenLastCalledWith('draft-review', { id: '9', session: '3' });
  });

  test('20분 동안 새 초안이 없으면 다시 고칠 수 있고 아래 띠에 안내 글', async () => {
    setup(RUNNING);
    await renderReview();
    vi.useFakeTimers();
    fireEvent.click(fitButton());
    const before = gets();
    await tick(1195000);
    expect(gets()).toBe(before + 239);
    expect(box('실증특례 심의')).toBeDisabled();
    await tick(5000);
    expect(box('실증특례 심의')).toBeEnabled();
    expect(fitButton()).toBeEnabled();
    expect(within(screen.getByRole('region', { name: '알림' })).getByText('새 초안이 만들어지지 않았습니다. 대화 창을 확인해 주세요.')).toBeVisible();
    expect(screen.queryByText('새 초안이 만들어졌습니다')).toBeNull();
    const after = gets();
    await tick(15000);
    expect(gets()).toBe(after);
  });

  test('20분 뒤에야 생긴 새 초안이 다음 읽기에 보이면 띠가 뜨고 「만들어지지 않았습니다」 글은 사라진다', async () => {
    const state = setup(RUNNING);
    await renderReview();
    vi.useFakeTimers();
    fireEvent.click(fitButton());
    await tick(1200000);
    const band = () => screen.queryByRole('region', { name: '알림' });
    expect(within(band()!).getByRole('alert')).toHaveTextContent('새 초안이 만들어지지 않았습니다.');
    state.view = { ...state.view, newer_draft_id: 9 };
    fireEvent.click(box('실증특례 심의'));
    await tick(0);
    expect(screen.getByText('새 초안이 만들어졌습니다')).toBeVisible();
    expect(screen.queryByRole('alert')).toBeNull();
  });

  test('맞추는 중에 [그만 기다리기]를 누르면 안내 글 없이 곧바로 다시 고칠 수 있고 더 읽지 않는다', async () => {
    setup(RUNNING);
    await renderReview();
    vi.useFakeTimers();
    fireEvent.click(fitButton());
    await tick(5000);
    const before = gets();
    fireEvent.click(screen.getByRole('button', { name: '그만 기다리기' }));
    expect(screen.queryByText('에이전트가 맞추는 중입니다')).toBeNull();
    expect(screen.queryByRole('button', { name: '그만 기다리기' })).toBeNull();
    expect(box('실증특례 심의')).toBeEnabled();
    expect(fitButton()).toBeEnabled();
    await tick(1200000);
    expect(gets()).toBe(before);
    expect(screen.queryByRole('alert')).toBeNull();
  });

  test('저장 요청을 확인하는 중에는 [그만 기다리기]가 없다', async () => {
    setup();
    await renderReview();
    vi.useFakeTimers();
    fireEvent.click(screen.getByRole('button', { name: '저장 요청' }));
    expect(screen.getByText('저장 요청을 보냈습니다 — 확인하는 중')).toBeVisible();
    expect(screen.queryByRole('button', { name: '그만 기다리기' })).toBeNull();
  });

  test('저장 요청이 한도에 걸린 뒤 맞춰 달라고 하면 저장 안내 글은 지워지고, 맞춤도 한도에 걸리면 맞춤 안내 글이 보인다', async () => {
    setup(RUNNING);
    await renderReview();
    vi.useFakeTimers();
    fireEvent.click(screen.getByRole('button', { name: '저장 요청' }));
    await tick(60000);
    expect(screen.getByRole('alert')).toHaveTextContent(NOT_RECEIVED);
    fireEvent.click(fitButton());
    expect(screen.queryByRole('alert')).toBeNull();
    await tick(1200000);
    expect(screen.getByRole('alert')).toHaveTextContent(NOT_MADE);
    expect(screen.queryByText(NOT_RECEIVED)).toBeNull();
  });

  test('맞춤이 한도에 걸린 뒤 저장 요청이 접수되면 승인 대기 화면에 맞춤 안내 글이 남지 않는다', async () => {
    const state = setup(RUNNING);
    await renderReview();
    vi.useFakeTimers();
    fireEvent.click(fitButton());
    await tick(1200000);
    expect(screen.getByRole('alert')).toHaveTextContent(NOT_MADE);
    fireEvent.click(screen.getByRole('button', { name: '저장 요청' }));
    expect(screen.queryByRole('alert')).toBeNull();
    state.view = { ...state.view, status: 'waiting' };
    await tick(3000);
    expect(screen.getByRole('button', { name: '승인함에서 보기' })).toBeVisible();
    expect(screen.queryByRole('alert')).toBeNull();
  });

  test('맞추는 중에 초안이 저장 요청되면(open 이 아니게 되면) 다시 읽기를 멈춘다', async () => {
    const state = setup();
    await renderReview();
    vi.useFakeTimers();
    fireEvent.click(fitButton());
    const before = gets();
    state.view = { ...state.view, status: 'waiting' };
    await tick(5000);
    expect(gets()).toBe(before + 1);
    expect(screen.getByRole('button', { name: '승인함에서 보기' })).toBeVisible();
    expect(screen.queryByText('에이전트가 맞추는 중입니다')).toBeNull();
    await tick(60000);
    expect(gets()).toBe(before + 1);
    expect(screen.queryByRole('alert')).toBeNull();
  });

  test('맞추는 중에 창이 닫히면 더 부르지 않는다', async () => {
    setup();
    const view = await renderReview();
    vi.useFakeTimers();
    fireEvent.click(fitButton());
    const before = gets();
    view.unmount();
    await tick(15000);
    expect(gets()).toBe(before);
  });

  test('열 때 이미 더 새로운 초안이 있으면 띠가 바로 보이고, 다시 맞춰 달라고 하면 그보다 새 초안을 기다린다', async () => {
    const state = setup({ newer_draft_id: 8 });
    await renderReview({ id: '7' });
    expect(screen.getByText('새 초안이 만들어졌습니다')).toBeVisible();
    fireEvent.click(screen.getByRole('button', { name: '새 초안 보기' }));
    expect(openSpy).toHaveBeenLastCalledWith('draft-review', { id: '8', session: '3' });
    vi.useFakeTimers();
    fireEvent.click(fitButton());
    expect(screen.queryByText('새 초안이 만들어졌습니다')).toBeNull();
    await tick(5000);
    expect(box('실증특례 심의')).toBeDisabled();
    state.view = { ...state.view, newer_draft_id: 9 };
    await tick(5000);
    expect(box('실증특례 심의')).toBeEnabled();
    fireEvent.click(screen.getByRole('button', { name: '새 초안 보기' }));
    expect(openSpy).toHaveBeenLastCalledWith('draft-review', { id: '9', session: '3' });
  });
});

describe('그 밖', () => {
  test('PUT 422 면 그 글을 아래 띠에 보이고 화면 값은 서버의 마지막 상태로 둔다', async () => {
    setup();
    await renderReview();
    replyToPut(() => json(422, { code: 'invalid_review', message: '못 박을 날짜는 1900~2199 년 안이어야 합니다.', detail: null }));
    await userEvent.click(box('실증특례 심의'));
    const alert = await within(screen.getByRole('region', { name: '알림' })).findByRole('alert');
    expect(alert).toHaveTextContent('못 박을 날짜는 1900~2199 년 안이어야 합니다.');
    expect(box('실증특례 심의')).toBeChecked();
    expect(box('실증특례 심의')).toBeEnabled();
  });

  test('처음 읽기가 실패한 뒤 [다시 읽기]가 되면 오류 글은 남지 않는다', async () => {
    let fail = true;
    const state = setup({}, { '/api/drafts/7/review': () => (fail ? json(404, { code: 'not_found', message: '초안을 찾을 수 없습니다.', detail: null }) : json(200, state.view)) });
    render(<DraftReview windowId="w1" params={PARAMS} />);
    await screen.findByText('초안을 찾을 수 없습니다.');
    fail = false;
    await userEvent.click(screen.getByRole('button', { name: '다시 읽기' }));
    await screen.findByRole('list', { name: '작업 목록' });
    expect(screen.queryByRole('alert')).toBeNull();
    expect(screen.queryByText('초안을 찾을 수 없습니다.')).toBeNull();
  });

  test('이미 못 박힌 날과 같은 날짜로는 [못 박기]가 꺼져 PUT 을 보내지 않는다', async () => {
    setup();
    await renderReview();
    await userEvent.click(screen.getByRole('button', { name: '완성검사·사용전 검사 종료' }));
    const pop = screen.getByRole('dialog', { name: '완성검사·사용전 검사 종료 못 박기' });
    const pin = within(pop).getByRole('button', { name: '못 박기' });
    expect(pin).toBeDisabled();
    await userEvent.click(pin);
    expect(puts()).toEqual([]);
    fireEvent.change(within(pop).getByLabelText('날짜'), { target: { value: '2028-01-20' } });
    expect(pin).toBeEnabled();
  });

  test('WBS 목록에 없는 묶음의 줄은 맨 끝 「기타」 묶음에 보인다', async () => {
    setup({ rows: [...REVIEW.rows, { ...REVIEW.rows[1], id: 'X9', name: '묶음 밖 작업', wbs: '9', required: false }] });
    await renderReview();
    expect(shown().at(-1)).toBe('X9');
    expect(within(list()).getByRole('button', { name: /기타/ })).toHaveTextContent('1');
  });

  test('[처음 초안으로 되돌리기]는 확인 띠에서 한 번 묻고, [되돌리기]를 눌러야 빈 고침을 보낸다', async () => {
    setup();
    await renderReview();
    await userEvent.click(screen.getByRole('button', { name: '처음 초안으로 되돌리기' }));
    const ask = screen.getByRole('group', { name: '되돌리기 확인' });
    expect(ask).toHaveTextContent('검토에서 고친 것을 모두 지웁니다. 되돌릴까요?');
    expect(puts()).toEqual([]);
    await userEvent.click(within(ask).getByRole('button', { name: '그대로 두기' }));
    expect(screen.queryByRole('group', { name: '되돌리기 확인' })).toBeNull();
    expect(puts()).toEqual([]);
    await userEvent.click(screen.getByRole('button', { name: '처음 초안으로 되돌리기' }));
    await userEvent.click(within(screen.getByRole('group', { name: '되돌리기 확인' })).getByRole('button', { name: '되돌리기' }));
    await waitFor(() => expect(puts()).toEqual([{ removed: [], start_pins: {}, finish_pins: {}, relations_off: [], activities_on: [] }]));
    expect(screen.queryByRole('group', { name: '되돌리기 확인' })).toBeNull();
  });

  test('고친 것이 없으면 [처음 초안으로 되돌리기]가 꺼져 있어 묻지도 않는다', async () => {
    setup({ edits: NO_EDITS });
    await renderReview();
    expect(screen.getByRole('button', { name: '처음 초안으로 되돌리기' })).toBeDisabled();
    expect(screen.queryByRole('group', { name: '되돌리기 확인' })).toBeNull();
  });

  test('다시 열린 창이 이미 저장된 초안이면 읽기 전용이고 간트차트를 연다', async () => {
    setup({ status: 'saved', schedule_id: 12, title: '수소 연료전지 실증' });
    await renderReview();
    expect(box('실증특례 심의')).toBeDisabled();
    expect(screen.queryByRole('button', { name: '저장 요청' })).toBeNull();
    await userEvent.click(screen.getByRole('button', { name: '간트차트 열기' }));
    expect(openSpy).toHaveBeenCalledWith('gantt', { id: '12' });
  });

  test('알림이 3줄을 넘으면 접고, 펼치면 모두 보인다', async () => {
    setup({ violations: ['위반 1', '위반 2'], notes: ['고침 1', '고침 2'] });
    await renderReview();
    const band = screen.getByRole('region', { name: '알림' });
    expect(within(band).getAllByRole('listitem')).toHaveLength(3);
    await userEvent.click(within(band).getByRole('button', { name: '모두 보기 (4)' }));
    expect(within(band).getAllByRole('listitem')).toHaveLength(4);
    expect(within(band).getByText('지킬 수 없는 날짜·위반 2')).toBeVisible();
    expect(within(band).getByText('고친 내용 2')).toBeVisible();
  });

  test('줄 높이는 간트 줄과 같고, 날짜는 YY.M.D, 긴 이름은 title 로 다 보인다', async () => {
    setup();
    await renderReview();
    const li = within(list()).getAllByRole('listitem')[1];
    expect(li).toHaveStyle({ height: `${ROW_H}px` });
    expect(screen.getByRole('button', { name: '스택 설계 종료' })).toHaveTextContent('27.3.26');
    expect(screen.getByText(REVIEW.rows[2].name)).toHaveAttribute('title', REVIEW.rows[2].name);
  });

  test('상태 칩: 뺌 · 시작 고정 · 종료 고정 · 지킬 수 없음 · 밀림/당겨짐 · 크리티컬 · 요청한 작업', async () => {
    setup();
    await renderReview();
    const chips = (id: string) => within(list()).getAllByRole('listitem').find((li) => li.getAttribute('data-id') === id)!.querySelector('.dr-chips')!;
    expect(chips('A2')).toHaveAttribute('title', '뺌');
    expect(chips('A3')).toHaveAttribute('title', '시작 고정 · 10일 밀림');
    expect(chips('A4')).toHaveAttribute('title', '종료 고정 · 지킬 수 없음 · 크리티컬');
    expect(chips('MS-END')).toHaveAttribute('title', '5일 당겨짐 · 크리티컬');
    expect(chips('A1')).toHaveAttribute('title', '크리티컬 · 요청한 작업');
  });

  test('읽기에 실패하면 까닭과 [다시 읽기]', async () => {
    setup({}, { '/api/drafts/7/review': () => json(404, { code: 'not_found', message: '초안을 찾을 수 없습니다.', detail: null }) });
    render(<DraftReview windowId="w1" params={PARAMS} />);
    expect(await screen.findByText('초안을 찾을 수 없습니다.')).toBeVisible();
    expect(screen.getByRole('button', { name: '다시 읽기' })).toBeVisible();
    expect(gets()).toBe(1);
  });

  test('manifest: Dock 에 올리지 않는 시스템 창', () => {
    expect([manifest.id, manifest.name, manifest.kind, manifest.noLauncher, manifest.defaultSize]).toEqual(['draft-review', '초안 검토', 'system', true, { w: 1400, h: 860 }]);
  });
});

describe('승인 결정 뒤·다시 열 때 서버 상태를 다시 읽는다', () => {
  const decided = () => act(() => useApprovals.setState((s) => ({ ticks: s.ticks + 1 })));

  test('승인 대기 창은 승인 건을 다시 읽을 때(결정 직후·30초마다) 다시 읽어, 거부됐으면 다시 고칠 수 있다', async () => {
    const state = setup({ status: 'waiting' });
    await renderReview();
    expect(box('실증특례 심의')).toBeDisabled();
    const before = gets();
    state.view = { ...state.view, status: 'open' };
    decided();
    await waitFor(() => expect(box('실증특례 심의')).toBeEnabled());
    expect(gets()).toBe(before + 1);
    expect(screen.getByRole('button', { name: '저장 요청' })).toBeEnabled();
    expect(screen.queryByRole('button', { name: '승인함에서 보기' })).toBeNull();
  });

  test('승인 대기 창은 승인되면 저장된 초안 화면으로 바뀐다', async () => {
    const state = setup({ status: 'waiting' });
    await renderReview();
    state.view = { ...state.view, status: 'saved', schedule_id: 12 };
    decided();
    expect(await screen.findByRole('button', { name: '간트차트 열기' })).toBeVisible();
  });

  test('저장 전(open)·저장된(saved) 창은 승인 건이 바뀌어도 다시 읽지 않는다', async () => {
    setup();
    const view = await renderReview();
    const before = gets();
    decided();
    decided();
    expect(gets()).toBe(before);
    view.unmount();
    setup({ status: 'saved', schedule_id: 12 });
    await renderReview();
    const saved = gets();
    decided();
    expect(gets()).toBe(saved);
  });

  test('같은 초안으로 창을 다시 열면(새 params 객체) 다시 읽는다 — 같은 객체로 다시 그릴 때는 읽지 않는다', async () => {
    const state = setup({ status: 'waiting' });
    const view = await renderReview();
    const before = gets();
    view.rerender(<DraftReview windowId="w1" params={PARAMS} />);
    expect(gets()).toBe(before);
    state.view = { ...state.view, status: 'open' };
    view.rerender(<DraftReview windowId="w1" params={{ ...PARAMS }} />);
    await waitFor(() => expect(box('실증특례 심의')).toBeEnabled());
    expect(gets()).toBe(before + 1);
  });

  test('고침을 보내는 중에 같은 초안으로 다시 열리면 따로 읽지 않는다(돌아올 PUT 결과가 가장 새것이다)', async () => {
    const state = setup();
    const view = await renderReview();
    let release: (r: Response) => void = () => {};
    replyToPut((() => new Promise<Response>((res) => void (release = res))) as never);
    fireEvent.click(box('실증특례 심의'));
    await waitFor(() => expect(puts()).toHaveLength(1));
    const before = gets();
    view.rerender(<DraftReview windowId="w1" params={{ ...PARAMS }} />);
    await act(async () => {});
    expect(gets()).toBe(before);
    const removed = { ...state.view, rows: state.view.rows.map((r) => (r.id === 'A3' ? { ...r, removed: true, start: null, finish: null } : r)) };
    await act(async () => release(json(200, removed)));
    await waitFor(() => expect(box('실증특례 심의')).not.toBeChecked());
  });

  test('다른 초안으로 바뀔 때는 한 번만 읽는다', async () => {
    setup({}, { '/api/drafts/8/review': () => json(200, { ...REVIEW, draft_id: 8 }) });
    const view = await renderReview();
    const reads = () => fetchMock.mock.calls.filter(([url]) => String(url) === '/api/drafts/8/review').length;
    view.rerender(<DraftReview windowId="w1" params={{ id: '8', session: '3' }} />);
    await waitFor(() => expect(reads()).toBe(1));
    await act(async () => {});
    expect(reads()).toBe(1);
  });
});

describe('날짜 고르개 자리', () => {
  const POP_MIN_H = 160; // FHD 에서 잰 날짜 고르개 높이(163px)보다 조금 작게
  /** 목록 상자(.dr-main)는 화면 y 0~boxH, 목록 몸통은 머리줄(HEADER_H 60) 아래에서 시작. 「스택 설계」 줄은 몸통 위에서 90px. */
  function layout(boxH: number) {
    vi.spyOn(HTMLElement.prototype, 'getBoundingClientRect').mockImplementation(function (this: HTMLElement) {
      const r = (top: number, bottom: number) => ({ top, bottom, left: 0, right: 600, width: 600, height: bottom - top, x: 0, y: top, toJSON: () => ({}) });
      if (this.classList.contains('dr-main')) return r(0, boxH) as DOMRect;
      if (this.classList.contains('dr-list-body')) return r(60, 60 + 6 * ROW_H) as DOMRect;
      return r(0, 0) as DOMRect;
    });
    vi.spyOn(HTMLElement.prototype, 'offsetTop', 'get').mockImplementation(function (this: HTMLElement) {
      return this.dataset.id === 'A1' ? 90 : 0;
    });
  }
  const popTop = () => parseFloat(screen.getByRole('dialog', { name: '스택 설계 시작 못 박기' }).style.top);

  afterEach(() => vi.restoreAllMocks());

  test('넉넉한 창에서는 그 줄 바로 아래에 연다', async () => {
    layout(800);
    setup();
    await renderReview();
    await userEvent.click(screen.getByRole('button', { name: '스택 설계 시작' }));
    expect(popTop()).toBe(90 + ROW_H);
  });

  test('낮은 창(1280×800)에서 위·아래 어느 쪽에도 다 들어가지 않으면 보이는 칸 안으로 당겨 단추가 잘리지 않는다', async () => {
    layout(300); // 몸통에서 보이는 칸은 0~240
    setup();
    await renderReview();
    await userEvent.click(screen.getByRole('button', { name: '스택 설계 시작' }));
    expect(popTop()).toBeGreaterThanOrEqual(0);
    expect(popTop() + POP_MIN_H).toBeLessThanOrEqual(240);
  });
});

describe('가져온 초안: 판독·제안 칩 · 맞춤 끔', () => {
  const rowOf = (id: string) => within(list()).getAllByRole('listitem').find((li) => li.getAttribute('data-id') === id)!;
  const READ_TITLE = '판독한 값(사진·PDF 에서 읽었거나 눈금 머리글 기준) — ';

  test('판독 줄에 「판독」 칩과 읽은 값 title', async () => {
    setup(importedReview);
    await renderReview();
    expect(within(rowOf('A1')).getByText('판독').closest('[title]')).toHaveAttribute('title', `${READ_TITLE}기간 5일 · 시작 27.3.2 · 종료 27.3.8`);
    expect(within(rowOf('A2')).getByText('판독').closest('[title]')).toHaveAttribute('title', `${READ_TITLE}기간 없음 · 시작 27.3.9 · 종료 없음`);
    expect(within(rowOf('A3')).queryByText('판독')).toBeNull();
    expect(within(rowOf('A1')).getByText('크리티컬')).toBeVisible(); // 판독 칩이 다른 칩을 밀어내지 않는다(두 개까지)
  });

  test('표 파일의 LLM 해석 줄은 「LLM 해석」 칩과 원본 칸 글 title(판독 칩 없음)', async () => {
    const solved = { od: null, start: '2027-03-02', finish: '2027-03-06', interpreted: { start: '3/2', finish: '27.03.06' } };
    setup({ ...importedReview, rows: importedReview.rows.map((r) => (r.id === 'A2' ? { ...r, read: solved } : r)) });
    await renderReview();
    const chip = within(rowOf('A2')).getByText('LLM 해석').closest('[title]');
    expect(chip).toHaveAttribute('title', "LLM 이 해석한 값 — 원본 칸: 시작 '3/2' → 27.3.2 · 종료 '27.03.06' → 27.3.6");
    expect(within(rowOf('A2')).queryByText('판독')).toBeNull();
    expect(within(rowOf('A1')).getByText('판독')).toBeVisible(); // 사진·PDF 판독 줄은 그대로
  });

  test('제안으로 넣은 줄은 「제안」 칩이고 빼기 체크가 꺼져 있다', async () => {
    setup(importedReview);
    await renderReview();
    expect(within(rowOf('P1')).getByText('제안')).toBeVisible();
    expect(box('사용승인 검사')).toBeDisabled();
    expect(box('사용승인 검사')).toBeChecked();
    expect(box('사용승인 검사').closest('label')).toHaveAttribute('title', '위 제안 목록에서 끕니다');
    expect(screen.getByRole('button', { name: '사용승인 검사 시작' })).toBeDisabled(); // 서버가 켠 제안 작업의 못 박기를 받지 않는다
    expect(within(rowOf('A3')).queryByText('제안')).toBeNull();
  });

  test('제안으로 넣은 줄의 시작·종료 칸은 꺼져 있고 「위 제안 목록에서 끕니다」 title', async () => {
    setup(importedReview);
    await renderReview();
    for (const side of ['시작', '종료']) {
      const cell = screen.getByRole('button', { name: `사용승인 검사 ${side}` });
      expect(cell).toBeDisabled();
      expect(cell).toHaveAttribute('title', '제안으로 넣은 작업은 위 제안 목록에서 끕니다');
    }
  });

  test('「고친 것만」에 제안으로 넣은 줄이 남는다', async () => {
    setup(importedReview);
    await renderReview();
    await userEvent.click(screen.getByRole('checkbox', { name: '고친 것만' }));
    expect(shown()).toEqual(['A4', 'P1']);
  });

  test('요약의 작업 수는 초안 작업 중 남은 수/초안 작업 수, 켠 제안은 따로', async () => {
    setup(importedReview);
    const view = await renderReview();
    expect(summary()).toHaveTextContent('작업 3/4 + 제안 1');
    view.unmount();
    setup();
    await renderReview();
    expect(summary()).toHaveTextContent('작업 5/6');
    expect(summary()).not.toHaveTextContent('제안');
  });

  test('가져온 초안은 [에이전트에게 맞춰 달라고 하기]가 꺼져 있다', async () => {
    setup({ ...importedReview, violations: ['준공이 기한보다 3일 늦습니다.'], summary: { ...importedReview.summary, unmet: 1 } });
    await renderReview();
    const fit = screen.getByRole('button', { name: '에이전트에게 맞춰 달라고 하기' });
    expect(fit).toBeDisabled();
    expect(fit).toHaveAttribute('title', '파일에서 가져온 초안은 맞춰 달라고 할 수 없습니다 — 파일의 기간을 바꾸지 않습니다');
    expect(screen.getByRole('button', { name: '저장 요청' })).toBeEnabled();
  });

  test('제안을 고친 것이 있으면 [처음 초안으로 되돌리기]가 켜진다', async () => {
    for (const edits of [{ ...NO_EDITS, relations_off: ['r2'] }, { ...NO_EDITS, activities_on: ['P1'] }]) {
      setup({ ...importedReview, edits });
      const view = await renderReview();
      expect(screen.getByRole('button', { name: '처음 초안으로 되돌리기' })).toBeEnabled();
      view.unmount();
    }
    setup({ ...importedReview, edits: NO_EDITS });
    await renderReview();
    expect(screen.getByRole('button', { name: '처음 초안으로 되돌리기' })).toBeDisabled();
  });

  test('되돌리기는 제안 칸도 비운다', async () => {
    setup(importedReview);
    await renderReview();
    await userEvent.click(screen.getByRole('button', { name: '처음 초안으로 되돌리기' }));
    await userEvent.click(within(screen.getByRole('group', { name: '되돌리기 확인' })).getByRole('button', { name: '되돌리기' }));
    await waitFor(() => expect(puts()).toEqual([NO_EDITS]));
  });

  test('줄을 빼도 제안 칸은 그대로 보낸다', async () => {
    setup(importedReview);
    await renderReview();
    await userEvent.click(box('창호 설치'));
    await waitFor(() => expect(puts()).toEqual([{ ...importedReview.edits, removed: ['A4', 'A3'] }]));
  });
});

// Task 16: 바닥 줄의 [내보내기…] — 초안·인쇄용 PDF(초안 id · 대화). 저장된 초안이면 꺼지고 까닭을 말한다.
describe('내보내기 창 열기', () => {
  test('[내보내기…] opens the export window for the draft', async () => {
    setup();
    await renderReview();
    await userEvent.click(screen.getByRole('button', { name: '내보내기…' }));
    // 최종 검토 뒤 고침(M-9): 내보내기 창이 읽지 않는 session 인자는 싣지 않는다
    expect(openSpy).toHaveBeenCalledWith('export', exportParams({ target: 'draft', format: 'pdf', draft: REVIEW.draft_id, from: '초안 검토' }));
  });

  test('is off with a reason for a saved draft', async () => {
    setup({ status: 'saved', schedule_id: 12 });
    await renderReview();
    const b = screen.getByRole('button', { name: '내보내기…' });
    expect(b).toBeDisabled();
    expect(b).toHaveAttribute('title', '이미 저장된 초안입니다 — 저장된 일정에서 내보내세요');
  });
});
