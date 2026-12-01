// 대화 목록을 지금 프로젝트로 거르기(PM: 「프로젝트를 고르면 그 프로젝트 대화만」). 사람·현장은 모두 가상이다.
import { act, screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { afterEach, beforeAll, beforeEach, describe, expect, test, vi } from 'vitest';
import { useAiChat } from '../../os/aiChat';
import { useCurrentSchedule } from '../../os/currentSchedule';
import { useUiContext } from '../../os/uiContext';
import { useChat } from './chatStore';
import { callsTo, feed, feedPending, lastBody, registerFakePrograms, renderAt, routes, send, SESSION, setup, SID, sse } from './testKit';

const now = new Date().toISOString();
const A = { id: 1, name: '5층 사무동 신축' };
const B = { id: 2, name: '부품 공장 3라인' };
const sched = (s: { id: number; name: string }) => ({ ...s, domain: 'construction', level: 'L3', version: 1, finish: null });
const row = (id: number, title: string, schedule_id: number | null, pending_retries = 0) => ({ id, title, schedule_id, created_at: now, pending_retries });
const detail = (id: number, schedule_id: number | null, text: string) => ({
  id,
  title: text,
  schedule_id,
  created_at: now,
  running: false,
  pending_retries: [],
  messages: [{ id: 1, role: 'user', content: { kind: 'text', text }, created_at: 'x' }],
});

// 서버는 새것부터 준다: B 의 대화 2개, A 의 대화 1개(SID), 프로젝트 없는 대화 1개, 지워진 프로젝트(7)의 대화 1개.
function seed() {
  routes['/api/schedules'] = [sched(A), sched(B)];
  routes['/api/chat/sessions'] = [
    row(12, 'B 공장 라인 일정', B.id),
    row(11, 'B 고장 대응', B.id, 2),
    row(SID, 'A 공정표 만들기', A.id),
    row(10, '묶이지 않은 질문', null),
    row(13, '옛 현장 질문', 7),
  ];
  routes[`/api/chat/sessions/${SID}`] = detail(SID, A.id, 'A 의 첫 질문');
  routes['/api/chat/sessions/12'] = detail(12, B.id, 'B 의 새 질문');
}

const list = () => screen.findByRole('complementary', { name: '대화 목록' });
const titles = (el: HTMLElement) => within(el).queryAllByRole('button', { name: /질문|공정표|대응|일정/ }).map((b) => b.textContent);
const choose = (p: { id: number; name: string } | null) => act(() => useCurrentSchedule.getState().setCurrent(p));

beforeAll(() => registerFakePrograms());
beforeEach(() => {
  localStorage.clear();
  useCurrentSchedule.getState().setCurrent(null);
  setup();
  seed();
});
afterEach(() => {
  useChat.getState().reset();
  useAiChat.getState().reset();
  useUiContext.getState().reset();
  useCurrentSchedule.setState({ creatingNewProject: false });
  vi.unstubAllGlobals();
});

describe('the conversation list follows the current project', () => {
  test('with a project selected only that project\'s conversations are listed', async () => {
    choose(A);
    renderAt(1560);
    const side = await list();
    expect(await within(side).findByRole('button', { name: /A 공정표 만들기/ })).toBeVisible();
    expect(titles(side)).toEqual(['A 공정표 만들기']);
    expect(within(side).getByRole('button', { name: '이 프로젝트' })).toHaveAttribute('aria-pressed', 'true');
  });

  test('「모든 대화」 lists everything and names each row\'s project', async () => {
    choose(A);
    renderAt(1560);
    const side = await list();
    await within(side).findByRole('button', { name: /A 공정표 만들기/ });
    await userEvent.click(within(side).getByRole('button', { name: /모든 대화/ }));
    expect(within(side).getByRole('button', { name: /모든 대화/ })).toHaveAttribute('aria-pressed', 'true');
    expect(await within(side).findByRole('button', { name: 'B 공장 라인 일정 부품 공장 3라인' })).toBeVisible();
    expect(within(side).getByRole('button', { name: 'A 공정표 만들기 5층 사무동 신축' })).toBeVisible();
    expect(within(side).getByRole('button', { name: '묶이지 않은 질문 프로젝트 없음' })).toBeVisible();
    expect(within(side).getByRole('button', { name: '옛 현장 질문 지워진 프로젝트' })).toBeVisible();
    await userEvent.click(within(side).getByRole('button', { name: '이 프로젝트' }));
    expect(titles(side)).toEqual(['A 공정표 만들기']);
  });

  test('with no project selected the list shows conversations without a project', async () => {
    renderAt(1560);
    const side = await list();
    expect(await within(side).findByRole('button', { name: /묶이지 않은 질문/ })).toBeVisible();
    expect(titles(side)).toEqual(['묶이지 않은 질문']);
    expect(within(side).getByRole('button', { name: /모든 대화/ })).toBeVisible();
  });

  test('a project without conversations says so in one line', async () => {
    choose({ id: 3, name: '빈 현장' });
    renderAt(1560);
    const side = await list();
    expect(await within(side).findByText('이 프로젝트의 대화가 없습니다. 요청을 적으면 새 대화가 시작됩니다.')).toBeVisible();
  });

  test('a pending 「다시 짜기」 in a hidden conversation shows as a count on 「모든 대화」', async () => {
    choose(A);
    renderAt(1560);
    const side = await list();
    expect(await within(side).findByRole('button', { name: '모든 대화, 다른 프로젝트 다시 짜기 대기 2건' })).toBeVisible();
    choose(B);
    expect(within(side).getByRole('button', { name: /B 고장 대응/ })).toHaveTextContent('다시 짜기 2');
    expect(within(side).getByRole('button', { name: '모든 대화' })).toBeVisible();
  });

  test('the small window\'s picker shows the same filtered list', async () => {
    choose(B);
    renderAt(480);
    await userEvent.click(screen.getByRole('button', { name: /대화 고르기/ }));
    expect(await screen.findByRole('button', { name: /B 고장 대응/ })).toBeVisible();
    expect(screen.queryByRole('button', { name: /A 공정표 만들기/ })).toBeNull();
  });
});

describe('switching the project while the chat is open', () => {
  test('opens the new project\'s newest conversation, or the empty new chat when it has none', async () => {
    choose(A);
    renderAt(1560, { session: String(SID) });
    expect(await screen.findByText('A 의 첫 질문')).toBeVisible();
    choose(B);
    expect(await screen.findByText('B 의 새 질문')).toBeVisible();
    expect(useChat.getState().currentId).toBe(12);
    expect(screen.queryByText('A 의 첫 질문')).toBeNull();
    choose({ id: 3, name: '빈 현장' });
    await waitFor(() => expect(useChat.getState().currentId).toBeNull());
    expect(screen.getByRole('heading', { name: '무엇을 도와드릴까요?' })).toBeVisible();
  });

  test('a conversation that is still answering stays on screen with its project named, and moves after the turn ends', async () => {
    choose(A);
    renderAt(1560, { session: String(SID) });
    await screen.findByText('A 의 첫 질문');
    const live = feedPending();
    await send('A 에 묻기');
    choose(B);
    await act(async () => {});
    expect(useChat.getState().currentId).toBe(SID);
    expect(screen.getByRole('button', { name: '중단' })).toBeVisible();
    expect(screen.getByText('다른 프로젝트의 대화 · 「5층 사무동 신축」. 보내면 「부품 공장 3라인」의 대화가 됩니다.')).toBeVisible();
    act(() => live.push([['text', { text: 'A 의 답' }]]));
    expect(await screen.findByText('A 의 답')).toBeVisible();
    act(() => live.close());
    expect(await screen.findByText('B 의 새 질문')).toBeVisible();
    expect(useChat.getState().currentId).toBe(12);
  });

  test('a conversation rebound to a newly created project stays selected without flicking to a new chat', async () => {
    choose(A);
    renderAt(1560, { session: String(SID) });
    await screen.findByText('A 의 첫 질문');
    const seen: (number | null)[] = [];
    const stop = useChat.subscribe((s) => seen.push(s.currentId));
    const live = feedPending();
    await send('새 프로젝트로 만들어 줘');
    // 생성 도구가 돌면 새 프로젝트 생성 격리(지금 프로젝트 없음)로 들어간다.
    act(() => useCurrentSchedule.getState().enterNewProjectMode());
    routes['/api/chat/sessions'] = [row(SID, 'A 공정표 만들기', 5), ...(routes['/api/chat/sessions'] as { id: number }[]).filter((s) => s.id !== SID)];
    routes['/api/schedules'] = [sched(A), sched(B), sched({ id: 5, name: '새 물류센터' })];
    act(() => live.push([['card', { kind: 'project_created', schedule_id: 5, name: '새 물류센터' }]]));
    await waitFor(() => expect(useCurrentSchedule.getState().current?.id).toBe(5));
    act(() => live.push([['done', {}]]));
    act(() => live.close());
    await waitFor(() => expect(useChat.getState().threads[SID].streaming).toBe(false));
    await act(async () => {});
    stop();
    expect(seen).not.toContain(null);
    expect(useChat.getState().currentId).toBe(SID);
    const side = await list();
    expect(within(side).getByRole('button', { name: /A 공정표 만들기/ })).toHaveAttribute('aria-current', 'true');
    expect(screen.queryByText(/다른 프로젝트의 대화/)).toBeNull();
  });

  test('「새 대화」 creates the conversation in the current project and lists it there', async () => {
    choose(B);
    routes['POST /api/chat/sessions'] = () => {
      routes['/api/chat/sessions'] = [row(20, '', B.id), ...(routes['/api/chat/sessions'] as object[])];
      return new Response(JSON.stringify({ ...SESSION, id: 20, title: '', schedule_id: B.id }), { status: 200 });
    };
    feed([['done', {}]], 20);
    renderAt(1560);
    const side = await list();
    await within(side).findByRole('button', { name: /B 고장 대응/ });
    await userEvent.click(within(side).getByRole('button', { name: '새 대화' }));
    await send('B 에 새로 묻기');
    expect(JSON.parse(String(callsTo('/api/chat/sessions', 'POST')[0][1]!.body))).toEqual({ schedule_id: B.id });
    expect(within(side).getByRole('button', { name: /제목 없는 대화/ })).toHaveAttribute('aria-current', 'true');
  });
});

describe('fix round 1', () => {
  test('C1 · approving in the approval inbox keeps the conversation it rebinds selected (list answers later)', async () => {
    choose(A);
    renderAt(1560, { session: String(SID) });
    await screen.findByText('A 의 첫 질문');
    await waitFor(() => expect(useChat.getState().sessions).toHaveLength(5));
    const seen: (number | null)[] = [];
    const stop = useChat.subscribe((s) => seen.push(s.currentId));
    // 서버는 승인 때 이 대화를 새 일정 5 에 묶었다. 목록 응답은 늦게 온다.
    let open = () => {};
    const gate = new Promise<void>((r) => (open = r));
    const after = [row(SID, 'A 공정표 만들기', 5), ...(routes['/api/chat/sessions'] as { id: number }[]).filter((s) => s.id !== SID)];
    routes['/api/chat/sessions'] = () => gate.then(() => new Response(JSON.stringify(after), { status: 200 }));
    routes['/api/schedules'] = [sched(A), sched(B), sched({ id: 5, name: '새 물류센터' })];
    // 승인함 decide 와 같은 순서: bumpReload 와 setCurrent 를 같은 틱에.
    act(() => {
      useCurrentSchedule.getState().bumpReload();
      useCurrentSchedule.getState().setCurrent({ id: 5, name: '새 물류센터' });
    });
    await act(async () => {});
    expect(useChat.getState().currentId).toBe(SID);
    await act(async () => open());
    await waitFor(() => expect(useChat.getState().sessions.find((s) => s.id === SID)?.schedule_id).toBe(5));
    await act(async () => {});
    stop();
    expect(seen).not.toContain(null);
    expect(useChat.getState().currentId).toBe(SID);
    expect(within(await list()).getByRole('button', { name: /A 공정표 만들기/ })).toHaveAttribute('aria-current', 'true');
  });

  test('I1 · a move put off for an answering conversation is dropped when the user opens another one meanwhile', async () => {
    routes['/api/chat/sessions/10'] = detail(10, null, '묶이지 않은 질문 본문');
    choose(A);
    renderAt(1560, { session: String(SID) });
    await screen.findByText('A 의 첫 질문');
    const live = feedPending();
    await send('A 에 묻기');
    choose(B);
    await act(async () => {});
    expect(useChat.getState().currentId).toBe(SID);
    const side = await list();
    await userEvent.click(within(side).getByRole('button', { name: /모든 대화/ }));
    await userEvent.click(await within(side).findByRole('button', { name: /묶이지 않은 질문/ }));
    expect(await screen.findByText('묶이지 않은 질문 본문')).toBeVisible();
    act(() => live.close());
    await waitFor(() => expect(useChat.getState().threads[SID].streaming).toBe(false));
    await act(async () => {});
    expect(useChat.getState().currentId).toBe(10);
    expect(screen.getByText('묶이지 않은 질문 본문')).toBeVisible();
  });

  test('I2 · while a new project is being made from project A\'s conversation, that conversation stays listed and selected', async () => {
    choose(A);
    renderAt(1560, { session: String(SID) });
    await screen.findByText('A 의 첫 질문');
    const live = feedPending();
    await send('새 공정표 만들어 줘');
    // 생성 도구가 새 프로젝트 생성 격리로 들어가고, 질문지에서 턴이 멈춘다.
    act(() => useCurrentSchedule.getState().enterNewProjectMode());
    act(() => live.push([['questionnaire', { id: 7 }], ['done', {}]]));
    act(() => live.close());
    await waitFor(() => expect(useChat.getState().threads[SID].streaming).toBe(false));
    await act(async () => {});
    expect(useChat.getState().currentId).toBe(SID);
    const side = await list();
    const rowA = await within(side).findByRole('button', { name: 'A 공정표 만들기 5층 사무동 신축' });
    expect(rowA).toHaveAttribute('aria-current', 'true');
    expect(within(side).getByRole('button', { name: '새 프로젝트' })).toHaveAttribute('aria-pressed', 'true');
    expect(screen.queryByText(/다른 프로젝트의 대화/)).toBeNull();
  });

  test('I3(나) · picking another project\'s conversation opens it but keeps the menu-bar project, and the note says where a reply goes', async () => {
    choose(A);
    renderAt(1560);
    const side = await list();
    await userEvent.click(within(side).getByRole('button', { name: /모든 대화/ }));
    await userEvent.click(await within(side).findByRole('button', { name: /B 공장 라인 일정/ }));
    expect(await screen.findByText('B 의 새 질문')).toBeVisible();
    expect(await screen.findByText('다른 프로젝트의 대화 · 「부품 공장 3라인」. 보내면 「5층 사무동 신축」의 대화가 됩니다.')).toBeVisible();
    await act(async () => {});
    expect(useCurrentSchedule.getState().current).toEqual(A);
    expect(useChat.getState().currentId).toBe(12);
  });

  test('I3(나) · picking a conversation without a project keeps the current project and says where a reply goes', async () => {
    routes['/api/chat/sessions/10'] = detail(10, null, '묶이지 않은 질문 본문');
    choose(A);
    renderAt(1560);
    const side = await list();
    await userEvent.click(within(side).getByRole('button', { name: /모든 대화/ }));
    await userEvent.click(await within(side).findByRole('button', { name: /묶이지 않은 질문/ }));
    expect(await screen.findByText('묶이지 않은 질문 본문')).toBeVisible();
    expect(await screen.findByText('다른 프로젝트의 대화 · 프로젝트 없음. 보내면 「5층 사무동 신축」의 대화가 됩니다.')).toBeVisible();
    expect(useCurrentSchedule.getState().current).toEqual(A);
    expect(useChat.getState().currentId).toBe(10);
  });

  test('I3(나) · with no project selected, the note says a reply keeps the conversation where it is', async () => {
    renderAt(1560, { session: '12' });
    expect(await screen.findByText('B 의 새 질문')).toBeVisible();
    expect(await screen.findByText('다른 프로젝트의 대화 · 「부품 공장 3라인」. 고른 프로젝트가 없어 보내도 그 프로젝트에 남습니다.')).toBeVisible();
    expect(useCurrentSchedule.getState().current).toBeNull();
  });

  test('I3(나) · after a reply the server binds the conversation to the current project: its row joins this project and the note goes', async () => {
    choose(A);
    renderAt(1560, { session: '12' });
    expect(await screen.findByText(/다른 프로젝트의 대화 · 「부품 공장 3라인」/)).toBeVisible();
    // 서버는 턴마다 보낸 ui 의 일정(지금 프로젝트 A)으로 대화를 다시 묶는다(backend agent/loop.py).
    routes['POST /api/chat/sessions/12/messages'] = () => {
      routes['/api/chat/sessions'] = (routes['/api/chat/sessions'] as { id: number }[]).map((s) => (s.id === 12 ? { ...s, schedule_id: A.id } : s));
      return sse([['text', { text: '네' }], ['done', {}]]);
    };
    await send('이어서 물어볼게');
    expect(lastBody().ui.schedule_id).toBe(A.id);
    await waitFor(() => expect(screen.queryByText(/다른 프로젝트의 대화/)).toBeNull());
    const side = await list();
    expect(within(side).getByRole('button', { name: 'B 공장 라인 일정' })).toHaveAttribute('aria-current', 'true');
    expect(useCurrentSchedule.getState().current).toEqual(A);
  });

  test('item 2 · a 「다시 짜기」 opened from the approval inbox into another project\'s conversation runs there and is not pushed out when it ends', async () => {
    feed([['text', { text: '다시 짠 계획입니다.' }], ['done', {}]], 12);
    choose(A);
    renderAt(1560, { session: '12', resume_approval: '5' });
    expect(await screen.findByText('다시 짠 계획입니다.')).toBeVisible();
    await waitFor(() => expect(useChat.getState().threads[12].streaming).toBe(false));
    await act(async () => {});
    expect(useChat.getState().currentId).toBe(12);
    expect(useCurrentSchedule.getState().current).toEqual(A);
    expect(within(await list()).getByRole('button', { name: /B 공장 라인 일정/ })).toHaveAttribute('aria-current', 'true');
  });

  test('item 2 · a conversation another window opens while a project switch is still reading the list is not pushed out', async () => {
    choose(A);
    renderAt(1560, { session: String(SID) });
    await screen.findByText('A 의 첫 질문');
    let open = () => {};
    const gate = new Promise<void>((r) => (open = r));
    const now = routes['/api/chat/sessions'];
    routes['/api/chat/sessions'] = () => gate.then(() => new Response(JSON.stringify(now), { status: 200 }));
    choose(B);
    await act(async () => {});
    // 다른 창이 params.session 으로 연 것과 같다(useFollowParams 가 openSession 을 부른다).
    routes['/api/chat/sessions/13'] = detail(13, 7, '옛 현장 질문 본문');
    await act(async () => void (await useChat.getState().openSession(13)));
    await act(async () => open());
    await act(async () => {});
    expect(useChat.getState().currentId).toBe(13);
    expect(screen.getByText('옛 현장 질문 본문')).toBeVisible();
  });

  test('M1 · a stale schedule list never shows a new project\'s conversation as 「지워진 프로젝트」', async () => {
    choose(A);
    renderAt(1560);
    const side = await list();
    await userEvent.click(within(side).getByRole('button', { name: /모든 대화/ }));
    await within(side).findByRole('button', { name: 'A 공정표 만들기 5층 사무동 신축' });
    let open = () => {};
    const gate = new Promise<void>((r) => (open = r));
    routes['/api/schedules'] = () => gate.then(() => new Response(JSON.stringify([sched(A), sched(B), sched({ id: 5, name: '새 물류센터' })]), { status: 200 }));
    routes['/api/chat/sessions'] = [row(SID, 'A 공정표 만들기', 5), ...(routes['/api/chat/sessions'] as { id: number }[]).filter((s) => s.id !== SID)];
    act(() => useCurrentSchedule.getState().bumpReload());
    await waitFor(() => expect(useChat.getState().sessions.find((s) => s.id === SID)?.schedule_id).toBe(5));
    expect(within(side).getByRole('button', { name: /A 공정표 만들기/ })).not.toHaveTextContent('지워진 프로젝트');
    // m1: 이름을 모르는 동안에도 이름 줄 자리를 지킨다(줄 높이가 튀지 않게).
    expect(within(side).getByRole('button', { name: /A 공정표 만들기/ }).querySelector('.ch-th-proj')).not.toBeNull();
    await act(async () => open());
    expect(await within(side).findByRole('button', { name: 'A 공정표 만들기 새 물류센터' })).toBeVisible();
  });

  test('m2 · during new-project creation only the creating conversation hides the note; another one picked meanwhile shows it', async () => {
    choose(A);
    renderAt(1560, { session: String(SID) });
    await screen.findByText('A 의 첫 질문');
    const live = feedPending();
    await send('새 공정표 만들어 줘');
    act(() => useCurrentSchedule.getState().enterNewProjectMode());
    act(() => live.push([['questionnaire', { id: 7 }], ['done', {}]]));
    act(() => live.close());
    await waitFor(() => expect(useChat.getState().threads[SID].streaming).toBe(false));
    expect(screen.queryByText(/다른 프로젝트의 대화/)).toBeNull();
    await act(async () => void (await useChat.getState().openSession(12)));
    expect(await screen.findByText('다른 프로젝트의 대화 · 「부품 공장 3라인」. 고른 프로젝트가 없어 보내도 그 프로젝트에 남습니다.')).toBeVisible();
    await act(async () => void (await useChat.getState().openSession(SID)));
    await waitFor(() => expect(screen.queryByText(/다른 프로젝트의 대화/)).toBeNull());
  });

  test('n1 · starting an AI project from a new chat does not hide the note of the conversation that was open before', async () => {
    choose(A);
    renderAt(1560, { session: String(SID) });
    await screen.findByText('A 의 첫 질문');
    // 빠른 시작 「AI 일정 생성」: 생성 격리에 들어간 뒤 새 대화(newChat(null))에서 시작한다.
    act(() => {
      useCurrentSchedule.getState().enterNewProjectMode();
      useChat.getState().newChat(null);
    });
    await act(async () => void (await useChat.getState().openSession(SID)));
    expect(await screen.findByText('다른 프로젝트의 대화 · 「5층 사무동 신축」. 고른 프로젝트가 없어 보내도 그 프로젝트에 남습니다.')).toBeVisible();
  });

  test('m3 · the user\'s [새 대화] during new-project creation keeps the creating conversation\'s note hidden when going back to it', async () => {
    choose(A);
    renderAt(1560, { session: String(SID) });
    await screen.findByText('A 의 첫 질문');
    const live = feedPending();
    await send('새 공정표 만들어 줘');
    act(() => useCurrentSchedule.getState().enterNewProjectMode());
    act(() => live.push([['questionnaire', { id: 7 }], ['done', {}]]));
    act(() => live.close());
    await waitFor(() => expect(useChat.getState().threads[SID].streaming).toBe(false));
    act(() => useChat.getState().newChat()); // 사용자가 누른 [새 대화](생성 모드에 들어가며 부른 newChat(null) 이 아니다)
    await act(async () => void (await useChat.getState().openSession(SID)));
    await screen.findByText('A 의 첫 질문');
    expect(screen.queryByText(/다른 프로젝트의 대화/)).toBeNull();
  });

  test('n3 · a 「다시 짜기」 resumed from the approval inbox goes out with the conversation\'s own project, not the menu-bar one', async () => {
    feed([['text', { text: '다시 짠 계획입니다.' }], ['done', {}]], 12);
    choose(A);
    renderAt(1560, { session: '12', resume_approval: '5' });
    await waitFor(() => expect(callsTo('/api/chat/sessions/12/messages', 'POST')).toHaveLength(1));
    expect(lastBody()).toMatchObject({ approval_id: 5 });
    expect(lastBody().ui.schedule_id).toBe(B.id);
    expect(useCurrentSchedule.getState().current).toEqual(A);
  });

  test('n3 · resuming a conversation without a project sends no schedule, so the server leaves it unbound', async () => {
    routes['/api/chat/sessions/10'] = detail(10, null, '묶이지 않은 질문 본문');
    feed([['done', {}]], 10);
    choose(A);
    renderAt(1560, { session: '10', resume_approval: '6' });
    await waitFor(() => expect(callsTo('/api/chat/sessions/10/messages', 'POST')).toHaveLength(1));
    expect(lastBody().ui.schedule_id).toBeUndefined();
  });

  test('M3 · an older list answer that arrives late does not overwrite a newer one', async () => {
    const answers: ((r: Response) => void)[] = [];
    routes['/api/chat/sessions'] = () => new Promise<Response>((r) => answers.push(r));
    const first = useChat.getState().loadSessions();
    const second = useChat.getState().loadSessions();
    await waitFor(() => expect(answers).toHaveLength(2));
    answers[1](new Response(JSON.stringify([row(2, '새 목록', null)]), { status: 200 }));
    await second;
    answers[0](new Response(JSON.stringify([row(1, '옛 목록', null)]), { status: 200 }));
    await first;
    expect(useChat.getState().sessions.map((s) => s.title)).toEqual(['새 목록']);
  });
});
