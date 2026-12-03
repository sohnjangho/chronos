// 묶음 2 카드(Task 39). 사건 모양은 서버 도구(backend/app/tools/**)가 내는 그대로. 사람·현장은 가상.
import { act, render, screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { afterEach, beforeEach, describe, expect, test, vi } from 'vitest';
import { useApprovals } from '../../../os/approvals';
import { json } from '../../../test-helpers';
import { useChat } from '../chatStore';
import { emptyThread } from '../thread';
import { callsTo, fetchMock, openSpy, routes, setup } from '../testKit';
import { NoteLines, won } from './Card';
import { CARDS, CardView, type CardCtx } from './index';

let sendText = vi.fn<CardCtx['sendText']>();

function renderCard(event: string, data: Record<string, unknown>) {
  sendText = vi.fn<CardCtx['sendText']>(async () => true);
  const ctx: CardCtx = { sessionId: 1, sendText, failedQuestionnaire: null, retryResume: () => {} };
  return render(<CardView event={event} data={data} ctx={ctx} />);
}

const opt = (key: string, id: number, recommended: boolean) => ({
  scenario_id: id,
  key,
  name: `${key}안 병행 작업`,
  finish: '2027-11-20',
  gain: 3,
  reached: key === 'B',
  moves: ['A2020 → A2030 병행(SS+5)', '골조 기간 20% 압축'],
  violations: key === 'A' ? 1 : 0,
  uncheckable: 0,
  recommended,
  note: '병행으로 크리티컬을 줄입니다.',
});
const optionRow = (key: string) => screen.getByRole('group', { name: new RegExp(`^안 ${key}`) });

beforeEach(() => setup());
afterEach(() => vi.unstubAllGlobals());

describe('evidence', () => {
  test('evidence card links open in a new tab', () => {
    renderCard('card', { kind: 'evidence', query: '층당 골조 공기', mode: 'web', results: [{ evidence_id: 1, title: '골조 공기 기준', url: 'https://example.com/a', hostname: 'example.com', date: '2026-03-01' }] });
    expect(screen.getByRole('link', { name: '골조 공기 기준 (새 탭)' })).toHaveAttribute('target', '_blank');
    expect(screen.getByText('[근거 1]')).toBeVisible();
    expect(screen.getByText('웹')).toBeVisible();
    expect(screen.getByText(/example\.com/)).toBeVisible();
  });

  test('field search badge and the fallback note', () => {
    renderCard('card', { kind: 'evidence', query: '건축법 공사기간', mode: 'legal', results: [], note: '분야 검색 실패 → 웹 검색' });
    expect(screen.getByText('법령 검색')).toBeVisible(); // 검색 방식 이름표(A8)
    expect(screen.getByText('분야 검색 실패 → 웹 검색')).toBeVisible();
  });

  test('weather evidence shows the 날씨 badge', () => {
    renderCard('card', { kind: 'evidence', query: '서울 12월 평균기온', mode: 'weather', results: [] });
    expect(screen.getByText('날씨')).toBeVisible();
  });

  test('generic info-API evidence shows the 정보 API badge', () => {
    renderCard('card', { kind: 'evidence', query: '2026년 12월 공휴일', mode: 'info', results: [] });
    expect(screen.getByText('정보 API')).toBeVisible();
  });
});

describe('actual recorded', () => {
  const ACTUAL = { kind: 'actual_recorded', schedule_id: 1, activity_id: 'A2020', name: '지상 골조', progress: 0.6, assumed: ['실제 시작일을 2027-05-06로 두었습니다(계획 시작일).'], delay: { activity_id: 'A2020', late_days: 3, finish_delta: 2 }, version: 4, before_version: 3 };

  test('actual card shows assumptions and delay', async () => {
    renderCard('card', ACTUAL);
    expect(screen.getByText(/진도 60%로 넣었습니다\(자동 적용 · 버전 4\)/)).toBeVisible();
    expect(screen.getByText(/실제 시작일을 2027-05-06로 두었습니다/)).toBeVisible();
    expect(screen.getByText(/Plan보다 3일 늦어졌습니다 · 완료일 \+2일/)).toBeVisible();
    await userEvent.click(screen.getByRole('button', { name: '지연 기록 열기' }));
    expect(openSpy).toHaveBeenCalledWith('delays', { id: '1', activity: 'A2020', days: '3', before: '3' });
  });

  test('an older card without before_version opens without before', async () => {
    renderCard('card', { ...ACTUAL, before_version: undefined });
    await userEvent.click(screen.getByRole('button', { name: '지연 기록 열기' }));
    expect(openSpy).toHaveBeenCalledWith('delays', { id: '1', activity: 'A2020', days: '3' });
  });

  test('no delay, no delay line', () => {
    renderCard('card', { ...ACTUAL, delay: null });
    expect(screen.queryByText(/늦어졌습니다/)).toBeNull();
    expect(screen.queryByRole('button', { name: '지연 기록 열기' })).toBeNull();
  });
});

describe('delay impact', () => {
  const IMPACT = {
    kind: 'delay_impact', schedule_id: 1, event_id: 2, activity_id: 'A2020', name: '지상 골조', status: 'open', days: 3,
    impact: {
      applied: true, note: '', finish_before: '2027-11-24', finish_after: '2027-11-29', finish_delta: 3, absorbed: 0, milestones: [],
      critical_added: [{ id: 'A2030', name: '지붕 방수' }], critical_removed: [], affected: ['A2030'],
      new_clashes: [{ resource_id: 'crane', name: '타워크레인', first: '2027-06-02', days: 4, over: 1 }], cost: 9_300_000,
    },
    totals: {},
  };

  test('delay impact card', () => {
    renderCard('card', { kind: 'delay_impact', schedule_id: 1, event_id: 2, status: 'open', days: 3, impact: { finish_delta: 3, absorbed: 0, critical_added: [], critical_removed: [], new_clashes: [], cost: 9_300_000 } });
    expect(screen.getByText('+3일')).toBeVisible();
    expect(screen.getByText('930만 원')).toBeVisible();
    expect(screen.getByRole('button', { name: '만회 계획 요청' })).toBeVisible();
  });

  test('critical change and new clashes use the server names; recovery request goes to the chat', async () => {
    renderCard('card', IMPACT);
    expect(screen.getByText(/지붕 방수/)).toBeVisible();
    expect(screen.getByText(/타워크레인/)).toBeVisible();
    expect(screen.getByText('0일')).toBeVisible();
    await userEvent.click(screen.getByRole('button', { name: '만회 계획 요청' }));
    expect(sendText).toHaveBeenCalledWith('지연 기록을 반영한 만회 계획을 만들어 줘');
  });

  test('the recovery request button waits while the request is sent', async () => {
    renderCard('card', IMPACT);
    let done!: (ok: boolean) => void;
    sendText.mockImplementation(() => new Promise<boolean>((r) => (done = r)));
    await userEvent.click(screen.getByRole('button', { name: '만회 계획 요청' }));
    expect(screen.getByRole('button', { name: '만회 계획 요청' })).toBeDisabled();
    done(true);
    await waitFor(() => expect(screen.getByRole('button', { name: '만회 계획 요청' })).toBeEnabled());
    expect(sendText).toHaveBeenCalledTimes(1);
  });

  test('missing impact: no critical or clash lines (not 「없음」)', () => {
    renderCard('card', { ...IMPACT, impact: null });
    expect(screen.queryByText('크리티컬 변화')).toBeNull();
    expect(screen.queryByText('새 자원 겹침')).toBeNull();
  });

  test('compare asks the server for a copy with this event only', async () => {
    routes['POST /api/schedules/1/delays/scenario'] = () => json(200, { scenario_id: 7 });
    renderCard('card', IMPACT);
    await userEvent.click(screen.getByRole('button', { name: '비교판에서 보기' }));
    await waitFor(() => expect(openSpy).toHaveBeenCalledWith('compare', { id: '1', base: 'current', other: 's:7' }));
    const calls = callsTo('/api/schedules/1/delays/scenario', 'POST');
    expect(calls).toHaveLength(1);
    expect(JSON.parse(String(calls[0][1]!.body))).toEqual({ event_ids: [2] });
  });

  test('reflected delay: no recovery button, compare shows the server refusal, open the log', async () => {
    routes['POST /api/schedules/1/delays/scenario'] = () => json(422, { code: 'no_open_delays', message: '열린 지연 사건이 없습니다.', detail: null });
    renderCard('card', { ...IMPACT, status: 'reflected' });
    expect(screen.queryByRole('button', { name: '만회 계획 요청' })).toBeNull();
    await userEvent.click(screen.getByRole('button', { name: '비교판에서 보기' }));
    expect(await screen.findByRole('alert')).toHaveTextContent('열린 지연 사건이 없습니다.');
    expect(openSpy).not.toHaveBeenCalledWith('compare', expect.anything());
    await userEvent.click(screen.getByRole('button', { name: '지연 기록 열기' }));
    expect(openSpy).toHaveBeenCalledWith('delays', { id: '1', event: '2' });
  });

  test('won: under 10,000, 만 원, and 억', () => {
    expect(won(9_000)).toBe('9,000원');
    expect(won(9_300_000)).toBe('930만 원');
    expect(won(12_400_000)).toBe('1,240만 원');
    expect(won(120_000_000)).toBe('1억 2,000만 원');
    expect(won(100_000_000)).toBe('1억 원');
    expect(won(1_234_567_890)).toBe('12억 3,457만 원');
  });
});

describe('shorten options', () => {
  test('shorten card marks the recommendation and opens compare', async () => {
    renderCard('card', { kind: 'shorten_options', schedule_id: 1, base: 's:3', options: [opt('A', 4, false), opt('B', 5, true)] });
    expect(within(optionRow('B')).getByText('추천')).toBeVisible();
    expect(within(optionRow('A')).queryByText('추천')).toBeNull();
    expect(within(optionRow('B')).getByText('−3일')).toBeVisible();
    expect(within(optionRow('A')).getByText(/위반 1/)).toBeVisible();
    await userEvent.click(within(optionRow('B')).getByRole('button', { name: '비교판에서 보기' }));
    expect(openSpy).toHaveBeenCalledWith('compare', { id: '1', base: 's:3', other: 's:5' });
  });

  test('moves are folded under 「바꾸는 것」', () => {
    renderCard('card', { kind: 'shorten_options', schedule_id: 1, base: 'current', options: [opt('A', 4, true)] });
    expect(within(optionRow('A')).getByText('바꾸는 것 2개')).toBeVisible();
    expect(within(optionRow('A')).getByText('골조 기간 20% 압축')).not.toBeVisible();
  });

  test('broken data does not throw', () => {
    renderCard('card', { kind: 'shorten_options' });
    expect(screen.queryByText(/보일 수 없는 카드/)).toBeNull();
  });
});

describe('scenario, rule and additions', () => {
  test('scenario card: name, finish, against Plan and compare', async () => {
    renderCard('card', { kind: 'scenario_created', scenario_id: 9, schedule_id: 1, name: '크레인 2대면?', summary: { finish: '2027-11-19', finish_delta: -3, plan_delta: 2, violations: [], uncheckable: 0 } });
    expect(screen.getByText('크레인 2대면?')).toBeVisible();
    expect(screen.getByText(/2027\.11\.19/)).toBeVisible();
    expect(screen.getByText('+2일')).toBeVisible();
    await userEvent.click(screen.getByRole('button', { name: '비교판에서 보기' }));
    expect(openSpy).toHaveBeenCalledWith('compare', { id: '1', base: 'current', other: 's:9' });
  });

  test('rule saved card', () => {
    renderCard('card', { kind: 'rule_saved', approval_id: 3, rule: { scope: 'domain', domain: 'construction', schedule_id: null, condition: { text: '동절기 양생 7일 이상' } } });
    expect(screen.getByText('내 규칙 저장: 동절기 양생 7일 이상 (분야 전체)')).toBeVisible();
  });

  test('result card shows evidence numbers on assumptions', () => {
    renderCard('card', { kind: 'generation_result', ok: true, finish: '2027-11-24', activity_count: 10, critical_count: 3, assumptions: [{ label: '층당 골조', value: '7일', source: '근거 검색', evidence_ids: [1, 3] }] });
    expect(screen.getByText('[근거 1]')).toBeVisible();
    expect(screen.getByText('[근거 3]')).toBeVisible();
  });

  describe('draft result card (Task 9)', () => {
    const RESULT = { kind: 'generation_result', ok: true, finish: '2029-01-11', activity_count: 6, critical_count: 3, draft_id: 7, reviewable: true };
    const review = (over: object = {}) => ({ draft_id: 7, status: 'open', schedule_id: null, chat_session_id: 1, title: '수소 연료전지 실증', ...over });
    const draftReads = () => fetchMock.mock.calls.filter(([url]) => String(url) === '/api/drafts/7/review').length;

    test('reviewable 초안 카드는 open 에서 두 단추', async () => {
      routes['/api/drafts/7/review'] = review();
      renderCard('card', RESULT);
      await userEvent.click(await screen.findByRole('button', { name: '초안 검토' }));
      expect(openSpy).toHaveBeenCalledWith('draft-review', { id: '7', session: '1' });
      await userEvent.click(screen.getByRole('button', { name: '이대로 저장 요청' }));
      expect(sendText).toHaveBeenCalledWith('초안(#7)을 이대로 저장 요청해 줘.');
    });

    test('가져오기 카드(reviewable 없음)는 단추가 없다', async () => {
      routes['/api/drafts/7/review'] = review();
      renderCard('card', { ...RESULT, reviewable: undefined });
      expect(screen.getByText(/액티비티/)).toBeVisible();
      expect(screen.queryByRole('button', { name: '초안 검토' })).toBeNull();
      expect(draftReads()).toBe(0);
    });

    test('saved 면 간트차트 열기', async () => {
      routes['/api/drafts/7/review'] = review({ status: 'saved', schedule_id: 12 });
      renderCard('card', RESULT);
      await userEvent.click(await screen.findByRole('button', { name: '간트차트 열기' }));
      expect(openSpy).toHaveBeenCalledWith('gantt', { id: '12' });
      expect(screen.queryByRole('button', { name: '초안 검토' })).toBeNull();
    });

    test('waiting 이면 승인함에서 보기', async () => {
      routes['/api/drafts/7/review'] = review({ status: 'waiting' });
      renderCard('card', RESULT);
      await userEvent.click(await screen.findByRole('button', { name: '승인함에서 보기' }));
      expect(openSpy).toHaveBeenCalledWith('approvals');
      expect(screen.queryByRole('button', { name: '이대로 저장 요청' })).toBeNull();
    });

    test('대화 턴이 끝날 때마다 상태를 다시 읽는다', async () => {
      routes['/api/drafts/7/review'] = review();
      renderCard('card', RESULT);
      await screen.findByRole('button', { name: '초안 검토' });
      expect(draftReads()).toBe(1);
      routes['/api/drafts/7/review'] = review({ status: 'waiting' });
      act(() => useChat.setState({ threads: { 1: { ...emptyThread(), streaming: true } } }));
      act(() => useChat.setState({ threads: { 1: { ...emptyThread(), streaming: false } } }));
      expect(await screen.findByRole('button', { name: '승인함에서 보기' })).toBeVisible();
      expect(draftReads()).toBe(2);
    });

    test('에이전트가 답하는 중이면 [이대로 저장 요청]은 꺼지고 까닭이 보인다([초안 검토]는 켜 둔다)', async () => {
      routes['/api/drafts/7/review'] = review();
      renderCard('card', RESULT);
      await screen.findByRole('button', { name: '초안 검토' });
      act(() => useChat.setState({ threads: { 1: { ...emptyThread(), streaming: true } } }));
      const save = screen.getByRole('button', { name: '이대로 저장 요청' });
      expect(save).toBeDisabled();
      expect(save).toHaveAttribute('title', '에이전트가 답하는 중입니다. 끝난 뒤 눌러 주세요.');
      expect(screen.getByRole('button', { name: '초안 검토' })).toBeEnabled();
      act(() => useChat.setState({ threads: { 1: { ...emptyThread(), streaming: false } } }));
      await waitFor(() => expect(screen.getByRole('button', { name: '이대로 저장 요청' })).toBeEnabled());
    });

    test('답하는 중이라 초안 상태를 아직 못 읽었으면 두 단추를 꺼진 채 보인다(끝나면 켜진다)', async () => {
      routes['/api/drafts/7/review'] = review();
      act(() => useChat.setState({ threads: { 1: { ...emptyThread(), streaming: true } } })); // 제안을 만드는 동안 — 카드는 이미 떴다
      renderCard('card', RESULT);
      const open = screen.getByRole('button', { name: '초안 검토' });
      const save = screen.getByRole('button', { name: '이대로 저장 요청' });
      for (const b of [open, save]) {
        expect(b).toBeDisabled();
        expect(b).toHaveAttribute('title', '에이전트가 답하는 중입니다. 끝난 뒤 눌러 주세요.');
      }
      expect(draftReads()).toBe(0);
      act(() => useChat.setState({ threads: { 1: { ...emptyThread(), streaming: false } } }));
      await waitFor(() => expect(screen.getByRole('button', { name: '이대로 저장 요청' })).toBeEnabled());
      expect(screen.getByRole('button', { name: '초안 검토' })).toBeEnabled();
    });

    test('답하는 중이어도 초안이 아닌 카드에는 꺼진 단추가 없다', () => {
      act(() => useChat.setState({ threads: { 1: { ...emptyThread(), streaming: true } } }));
      renderCard('card', { ...RESULT, reviewable: undefined });
      expect(screen.queryByRole('button', { name: '초안 검토' })).toBeNull();
      act(() => useChat.setState({ threads: { 1: { ...emptyThread(), streaming: false } } }));
    });

    describe('가져온 초안의 제안', () => {
      const rel = (id: string, on: boolean, usable: boolean) => ({ id, pred: 'A', succ: 'B', pred_name: '가', succ_name: '나', type: 'FS', lag: 0, reason: '', on, usable });
      const act1 = (id: string, on: boolean) => ({ id, name: '검사', wbs: '1', od: 2, anchor: 'after', anchor_id: 'A', where: '가 뒤', reason: '', on, effect: on ? null : 1 });
      const imported = (over: object = {}) =>
        review({
          imported: true,
          summary: { base_finish: '2029-01-11', finish: '2029-01-11', finish_shift: 0, base_count: 6, count: 6, pinned: 0, unmet: 0, critical: 5 },
          proposals: { relations: [rel('r1', true, true), rel('r2', true, true), rel('r3', true, false), rel('r4', false, true)], activities: [act1('P1', false), act1('P2', false)], discarded: 0 },
          ...over,
        });
      const result = () => screen.getByRole('region', { name: '결과' });

      test('크리티컬 수는 검토 계산의 값이고, 켜진 제안이 저장에 함께 들어간다는 줄이 붙는다', async () => {
        routes['/api/drafts/7/review'] = imported();
        renderCard('card', RESULT); // 카드의 critical_count 는 제안을 넣기 전 값(3)
        await screen.findByRole('button', { name: '초안 검토' });
        expect(result()).toHaveTextContent('크리티컬 5개');
        expect(result()).not.toHaveTextContent('크리티컬 3개');
        // 켜짐은 쓸 수 있는 것만(r3 은 뺀 작업에 닿아 저장에 들어가지 않는다)
        expect(within(result()).getByText('선후 관계 제안 2개 켜짐 · 빠진 작업 제안 2개 — 저장하면 켜진 제안이 함께 들어갑니다')).toBeVisible();
      });

      test('검토 요약의 완료일·작업 수가 카드의 값과 다르면 검토 요약 값이 보인다(검토 창·승인과 같게)', async () => {
        routes['/api/drafts/7/review'] = imported({
          summary: { base_finish: '2029-01-11', finish: '2029-01-14', finish_shift: 3, base_count: 6, count: 7, pinned: 0, unmet: 0, critical: 5 },
        });
        renderCard('card', RESULT); // 카드의 finish·activity_count 는 처음 값(2029-01-11 · 6개)
        await screen.findByRole('button', { name: '초안 검토' });
        expect(result()).toHaveTextContent('완료일 2029.01.14');
        expect(result()).toHaveTextContent('액티비티 7개');
        expect(result()).not.toHaveTextContent('2029.01.11');
        expect(result()).not.toHaveTextContent('액티비티 6개');
      });

      test('검토를 아직 못 읽었으면 완료일·작업 수·크리티컬은 카드의 값이다', async () => {
        routes['/api/drafts/7/review'] = imported({
          summary: { base_finish: '2029-01-11', finish: '2029-01-14', finish_shift: 3, base_count: 6, count: 7, pinned: 0, unmet: 0, critical: 5 },
        });
        act(() => useChat.setState({ threads: { 1: { ...emptyThread(), streaming: true } } })); // 답하는 중 — 아직 읽지 않는다
        renderCard('card', RESULT);
        expect(draftReads()).toBe(0);
        expect(result()).toHaveTextContent('완료일 2029.01.11');
        expect(result()).toHaveTextContent('액티비티 6개 · 크리티컬 3개');
        act(() => useChat.setState({ threads: { 1: { ...emptyThread(), streaming: false } } }));
        await waitFor(() => expect(result()).toHaveTextContent('액티비티 7개 · 크리티컬 5개'));
        expect(result()).toHaveTextContent('완료일 2029.01.14');
      });

      test('제안이 없는 가져온 초안과 만든 초안은 카드의 수 그대로이고 제안 줄이 없다', async () => {
        routes['/api/drafts/7/review'] = imported({ proposals: { relations: [], activities: [], discarded: 2 } });
        const view = renderCard('card', RESULT);
        await screen.findByRole('button', { name: '초안 검토' });
        expect(result()).toHaveTextContent('크리티컬 3개');
        expect(within(result()).queryByText(/저장하면 켜진 제안/)).toBeNull();
        view.unmount();
        routes['/api/drafts/7/review'] = review({ imported: false, proposals: null, summary: { critical: 9 } });
        renderCard('card', RESULT);
        await screen.findByRole('button', { name: '초안 검토' });
        expect(result()).toHaveTextContent('크리티컬 3개');
        expect(within(result()).queryByText(/저장하면 켜진 제안/)).toBeNull();
      });
    });

    test('읽기에 실패하면 [다시 확인]만 보이고, 눌러 다시 읽히면 상태에 맞는 단추가 뜬다', async () => {
      routes['/api/drafts/7/review'] = () => json(500, { code: 'internal_error', message: '처리 중 문제가 생겼습니다.', detail: null });
      renderCard('card', RESULT);
      const retry = await screen.findByRole('button', { name: '다시 확인' });
      expect(screen.getAllByRole('button')).toEqual([retry]);
      expect(screen.getByText(/액티비티/)).toBeVisible();
      await userEvent.click(retry);
      await waitFor(() => expect(draftReads()).toBe(2));
      expect(screen.getByRole('button', { name: '다시 확인' })).toBeVisible(); // 또 실패하면 그대로
      routes['/api/drafts/7/review'] = review();
      await userEvent.click(screen.getByRole('button', { name: '다시 확인' }));
      expect(await screen.findByRole('button', { name: '초안 검토' })).toBeVisible();
      expect(screen.queryByRole('button', { name: '다시 확인' })).toBeNull();
      expect(draftReads()).toBe(3);
    });

    test('읽히는 카드와 초안이 아닌 카드에는 [다시 확인]이 없다', async () => {
      routes['/api/drafts/7/review'] = review();
      const view = renderCard('card', RESULT);
      await screen.findByRole('button', { name: '초안 검토' });
      expect(screen.queryByRole('button', { name: '다시 확인' })).toBeNull();
      view.unmount();
      renderCard('card', { ...RESULT, reviewable: undefined });
      expect(screen.queryByRole('button', { name: '다시 확인' })).toBeNull();
    });

    const decided = () => act(() => useApprovals.setState((s) => ({ ticks: s.ticks + 1 })));

    test('승인 대기 카드는 승인 건을 다시 읽을 때(결정 직후·30초마다) 다시 읽어, 거부됐으면 다시 두 단추', async () => {
      routes['/api/drafts/7/review'] = review({ status: 'waiting' });
      renderCard('card', RESULT);
      await screen.findByRole('button', { name: '승인함에서 보기' });
      expect(draftReads()).toBe(1);
      decided(); // 아직 결정 전 — 다시 읽어도 그대로
      await waitFor(() => expect(draftReads()).toBe(2));
      expect(screen.getByRole('button', { name: '승인함에서 보기' })).toBeVisible();
      routes['/api/drafts/7/review'] = review();
      decided();
      expect(await screen.findByRole('button', { name: '초안 검토' })).toBeVisible();
      expect(screen.getByRole('button', { name: '이대로 저장 요청' })).toBeEnabled();
      expect(screen.queryByRole('button', { name: '승인함에서 보기' })).toBeNull();
      expect(draftReads()).toBe(3);
    });

    test('승인 대기 카드는 승인되면 [간트차트 열기]로 바뀐다', async () => {
      routes['/api/drafts/7/review'] = review({ status: 'waiting' });
      renderCard('card', RESULT);
      await screen.findByRole('button', { name: '승인함에서 보기' });
      routes['/api/drafts/7/review'] = review({ status: 'saved', schedule_id: 12 });
      decided();
      await userEvent.click(await screen.findByRole('button', { name: '간트차트 열기' }));
      expect(openSpy).toHaveBeenCalledWith('gantt', { id: '12' });
      expect(screen.queryByRole('button', { name: '승인함에서 보기' })).toBeNull();
    });

    test('저장 전(open)·저장된(saved) 카드는 승인 건이 바뀌어도 다시 읽지 않는다', async () => {
      routes['/api/drafts/7/review'] = review();
      const view = renderCard('card', RESULT);
      await screen.findByRole('button', { name: '초안 검토' });
      decided();
      decided();
      expect(draftReads()).toBe(1);
      view.unmount();
      routes['/api/drafts/7/review'] = review({ status: 'saved', schedule_id: 12 });
      renderCard('card', RESULT);
      await screen.findByRole('button', { name: '간트차트 열기' });
      decided();
      expect(draftReads()).toBe(2);
    });
  });

  const RULE = { scope: 'domain', domain: 'construction', text: '동절기 양생 7일 이상', kind: 'min_gap', params: {} };

  test('rule approval card does not repeat the title: only the scope', () => {
    renderCard('approval', { id: 5, title: '내 규칙 저장 — 동절기 양생 7일 이상', reasons: ['rule_save'], summary: { rule: RULE } });
    expect(screen.getByText('내 규칙 범위: 분야 전체')).toBeVisible();
    expect(screen.queryByText(/내 규칙 저장: /)).toBeNull();
  });

  test('approval card with another title shows the whole rule line', () => {
    renderCard('approval', { id: 5, title: '5층 사무동 신축 일정', reasons: ['rule_save'], summary: { rule: RULE } });
    expect(screen.getByText('내 규칙 저장: 동절기 양생 7일 이상 (분야 전체)')).toBeVisible();
  });

  test('auto applied card shows the schedule rule line', () => {
    renderCard('card', { kind: 'auto_applied', schedule_id: 1, version: 5, count: 0, summary: { changed_count: 0, rule: { ...RULE, scope: 'schedule' } } });
    expect(screen.getByText('내 규칙 저장: 동절기 양생 7일 이상 (이 일정)')).toBeVisible();
  });

  test.each(['evidence', 'actual_recorded', 'delay_impact', 'scenario_created', 'rule_saved'])('broken %s data does not throw', (kind) => {
    renderCard('card', { kind });
    expect(screen.queryByText(/보일 수 없는 카드/)).toBeNull();
  });
});

// 공정표 파일 요약 카드(Task 53 서버 사건). 제대로 된 그림은 Task 55 — 지금은 흐린 줄 대신 제목만 보이는 자리.
test('schedule file card shows its title instead of the muted unknown line', () => {
  renderCard('card', { kind: 'schedule_file', file_id: 12, sheet: '공정표', rows: 120, columns_found: ['작업명'], missing: ['기간'] });
  expect(screen.getByRole('region', { name: '일정표 파일' })).toBeVisible();
  expect(screen.queryByText(/보일 수 없는 카드/)).toBeNull();
});

// I1(재확인): 단추로 가져올 때 쓸 기본 분야·정밀도를 카드에 보인다(서버가 모델이 뺀 값을 이 값으로 채운다).
test('schedule file card shows the domain and level the import button will use', () => {
  renderCard('card', { kind: 'schedule_file', file_id: 1, sheet: null, rows: 5, columns_found: ['작업명'], missing: [], domain: 'construction', level: 'L1' });
  expect(screen.getByText('가져올 때: 분야 건설 · 정밀도 L1')).toBeVisible();
});

// 가져오기 확인 카드 두 꼴(표·판독)과 결과 카드 알림. 모양은 backend/app/tools/generate/import_schedule.py 의 카드 그대로.
describe('schedule file card (표·판독)', () => {
  const TABLE = {
    kind: 'schedule_file', file_id: 7, sheet: '공정표', rows: 8, columns_found: ['작업명', '기간', '선행'], missing: ['시작일'],
    columns: {}, over_limit: false, blank_rows: 0, blank_limit: 150, domain: 'construction', level: 'L1', read_by: 'file',
    method: '표에서 읽음 · 머리줄 4행', notes: [], skipped: [{ reason: 'B열이 빈 줄', count: 1 }], reading_id: 3,
  };
  const LONG = '지상 3층 골조 타설 및 양생(5층 사무동 신축 · 가상건설 — 협력사 합동 검측 포함, 이름이 아주 긴 작업)';
  const preview = (n: number) =>
    Array.from({ length: n }, (_, i) => ({ name: i === 0 ? LONG : `작업 ${i + 1}`, od: i === 0 ? null : 5, start: '2027-03-02', finish: i === 1 ? null : '2027-03-08' }));
  const READ = {
    kind: 'schedule_file', file_id: 7, sheet: null, rows: 12, columns_found: ['이름', '기간', '시작일', '종료일'], missing: ['선행'],
    domain: 'construction', level: 'L1', read_by: 'llm', method: '사진에서 읽음', skipped: [],
    notes: ['사진에서 읽은 날짜입니다 — 가져오기 전에 아래 값을 확인하세요(가져온 뒤 초안 검토에서는 시작을 늦추기만 할 수 있습니다)'], preview: preview(12), reading_id: 4,
    over_limit: false, blank_rows: 0, blank_limit: 150,
  };
  const card = () => screen.getByRole('region', { name: '일정표 파일' });
  const notes = () => within(card()).getByRole('list', { name: '알림' });

  test('표 확인 카드에 읽은 방법·건너뛴 줄이 보인다', () => {
    renderCard('card', TABLE);
    expect(within(card()).getByText('표에서 읽음 · 머리줄 4행 · 작업 8개')).toBeVisible();
    expect(within(card()).getByText('찾은 칸: 작업명, 기간, 선행')).toBeVisible();
    expect(within(card()).getByText('빠진 칸: 시작일')).toBeVisible();
    expect(within(card()).getByText('B열이 빈 줄 1개 건너뜀')).toBeVisible();
    expect(within(card()).getByText('가져올 때: 분야 건설 · 정밀도 L1')).toBeVisible();
    expect(within(card()).queryByText('판독')).toBeNull();
    expect(within(card()).queryByRole('table')).toBeNull();
    expect(within(card()).queryByText(/찾은 열|비어 있는 열/)).toBeNull();
  });

  test('건너뛴 줄의 까닭이 여럿이면 까닭마다 수를 적어 한 줄로 묶는다', () => {
    renderCard('card', { ...TABLE, skipped: [{ reason: 'B열이 빈 줄', count: 2 }, { reason: '이름 없는 줄', count: 3 }] });
    expect(within(card()).getByText('B열이 빈 줄 2개 건너뜀 · 이름 없는 줄 3개 건너뜀')).toBeVisible();
  });

  test('묶음 제목 줄은 건너뛴 줄이 아니다 — WBS 이름으로 썼다고 따로 적는다', () => {
    renderCard('card', { ...TABLE, skipped: [{ reason: 'B열이 빈 줄', count: 2 }, { reason: '묶음 제목 줄', count: 3 }] });
    expect(within(card()).getByText('B열이 빈 줄 2개 건너뜀 · 묶음 제목 줄 3개는 WBS 이름으로 씀')).toBeVisible();
    expect(within(card()).queryByText(/건너뛴 줄 5개/)).toBeNull();
  });

  test('긴 시트 이름은 한 줄 말줄임이고 title 에 다 있다', () => {
    const sheet = '5층 사무동 신축 공정표(가상건설 — 2027년 3월 기준 협력사 배포본 최종의 최종)';
    renderCard('card', { ...TABLE, sheet });
    const line = within(card()).getByText(`시트 「${sheet}」`);
    expect(line).toHaveClass('ch-ellipsis');
    expect(line).toHaveAttribute('title', sheet);
  });

  test('판독 카드에 배지·미리 보기 10줄·안내 글이 보인다', () => {
    renderCard('card', READ);
    expect(within(card()).getByText('판독')).toHaveClass('ui-badge');
    expect(within(card()).getByText('사진에서 읽음 · 작업 12개')).toBeVisible(); // 「판독」은 배지 하나뿐
    expect(within(card()).getAllByText(/판독/).filter((el) => !el.closest('table') && !el.classList.contains('ch-muted'))).toHaveLength(1);
    const table = within(card()).getByRole('table', { name: '판독 미리 보기' });
    expect(within(table).getAllByRole('columnheader').map((th) => th.textContent)).toEqual(['이름', '기간', '시작', '종료']);
    const body = within(table).getAllByRole('rowgroup')[1];
    const lines = within(body).getAllByRole('row');
    expect(lines).toHaveLength(10);
    const first = within(lines[0]).getAllByRole('cell');
    expect(first.map((td) => td.textContent)).toEqual([LONG, '–', '2027.03.02', '2027.03.08']);
    expect(first[0]).toHaveAttribute('title', LONG);
    expect(first[0]).toHaveClass('ch-ellipsis');
    expect(within(lines[1]).getAllByRole('cell').map((td) => td.textContent)).toEqual(['작업 2', '5일', '2027.03.02', '–']);
    expect(within(card()).getByText('판독한 값입니다 — 가져오기 전에 아래 값을 확인하세요')).toBeVisible();
  });

  test('미리 보기가 작업 수보다 적으면 표 아래에 「외 n줄」(흐린 글), 다 보이면 없다', () => {
    const { unmount } = renderCard('card', { ...READ, preview: preview(10) }); // 서버는 앞 10줄만 보낸다
    expect(within(card()).getByText('외 2줄')).toHaveClass('ch-muted');
    unmount();
    renderCard('card', { ...READ, rows: 8, preview: preview(8) });
    expect(within(card()).queryByText(/^외 \d+줄$/)).toBeNull();
  });

  test('서버가 묶어 보낸 알림(5줄 + 「외 n개」)은 다시 접지 않고 다 보인다', () => {
    const six = ['3행 기간 \'삼일\' — 읽지 못해 비웠습니다', '원본 날짜와 같습니다(날짜 8개 대조)', '알림 셋', '알림 넷', '알림 다섯', '외 2개'];
    renderCard('card', { ...TABLE, notes: six });
    expect(within(notes()).getAllByRole('listitem').map((li) => li.textContent)).toEqual(six);
    expect(within(notes()).getAllByRole('listitem')[0]).toHaveAttribute('title', six[0]);
    expect(within(card()).queryByRole('button', { name: /알림 모두 보기/ })).toBeNull(); // 펼쳐도 더 볼 것이 없는 단추를 두지 않는다
  });

  test('알림이 6줄을 넘으면(옛 카드) 접힌다', async () => {
    const eight = Array.from({ length: 8 }, (_, i) => `알림 ${i + 1}`);
    renderCard('card', { ...TABLE, notes: eight });
    expect(within(notes()).getAllByRole('listitem')).toHaveLength(6);
    await userEvent.click(within(card()).getByRole('button', { name: '알림 모두 보기 (8)' }));
    expect(within(notes()).getAllByRole('listitem').map((li) => li.textContent)).toEqual(eight);
    await userEvent.click(within(card()).getByRole('button', { name: '접기' }));
    expect(within(notes()).getAllByRole('listitem')).toHaveLength(6);
  });

  test('파일·LLM 에서 온 글은 글로만 보인다(HTML·링크가 아니다)', () => {
    const view = renderCard('card', {
      ...READ,
      notes: ['<b>굵게</b> https://example.com 을 보세요'],
      preview: [{ name: '<img src=x onerror=alert(1)>', od: 1, start: null, finish: null }],
    });
    expect(within(card()).getByText('<b>굵게</b> https://example.com 을 보세요')).toBeVisible();
    expect(within(card()).getByText('<img src=x onerror=alert(1)>')).toBeVisible();
    expect(view.container.querySelector('img, b')).toBeNull();
    expect(within(card()).queryByRole('link')).toBeNull();
  });

  test('옛 카드(method 없음)는 지금 모양', () => {
    renderCard('card', { kind: 'schedule_file', file_id: 12, sheet: '공정표', rows: 120, columns_found: ['작업명'], missing: ['기간'] });
    expect(within(card()).getByText('시트 「공정표」 · 120행')).toBeVisible();
    expect(within(card()).getByText('찾은 열: 작업명')).toBeVisible();
    expect(within(card()).getByText('비어 있는 열: 기간')).toBeVisible();
    expect(within(card()).queryByText(/찾은 칸|빠진 칸|건너뛴 줄/)).toBeNull();
    expect(within(card()).queryByRole('list', { name: '알림' })).toBeNull();
  });

  test('단추 글은 그대로다', async () => {
    const send = vi.spyOn(useChat.getState(), 'send').mockResolvedValue(true);
    renderCard('card', READ);
    await userEvent.click(within(card()).getByRole('button', { name: '일정 초안으로 가져오기' }));
    expect(send).toHaveBeenCalledWith('네, 확인했으니 이 파일(#7)을 일정 초안으로 가져와 줘.');
  });

  const INTERPRETED = {
    count: 25,
    lines: [...Array.from({ length: 20 }, (_, i) => `${8 + i}행 종료일 '3/${6 + i}' → 2027-03-${String(6 + i).padStart(2, '0')}`), '외 5개'],
  };
  const importButton = () => within(card()).getByRole('button', { name: '일정 초안으로 가져오기' });

  test('답하는 중이면 [일정 초안으로 가져오기]는 꺼지고 까닭이 보인다', () => {
    act(() => useChat.setState({ threads: { 1: { ...emptyThread(), streaming: true } } }));
    renderCard('card', TABLE);
    expect(importButton()).toBeDisabled();
    expect(importButton()).toHaveAttribute('title', '에이전트가 답하는 중입니다. 끝난 뒤 눌러 주세요.');
    act(() => useChat.setState({ threads: { 1: { ...emptyThread(), streaming: false } } }));
  });

  test('답이 끝나면 단추가 켜지고 누르면 가져오기 글을 보낸다', async () => {
    const send = vi.spyOn(useChat.getState(), 'send').mockResolvedValue(true);
    act(() => useChat.setState({ threads: { 1: { ...emptyThread(), streaming: true } } }));
    renderCard('card', TABLE);
    expect(importButton()).toBeDisabled();
    act(() => useChat.setState({ threads: { 1: { ...emptyThread(), streaming: false } } }));
    expect(importButton()).toBeEnabled();
    expect(importButton()).not.toHaveAttribute('title');
    await userEvent.click(importButton());
    expect(send).toHaveBeenCalledWith('네, 확인했으니 이 파일(#7)을 일정 초안으로 가져와 줘.');
  });

  test('LLM 이 해석한 칸은 수와 앞 3줄만 보이고 펴면 다 보인다', async () => {
    renderCard('card', { ...TABLE, interpreted: INTERPRETED });
    expect(within(card()).getByText('LLM 이 해석한 칸 25개 — 가져오기 전에 값을 확인하세요')).toBeVisible();
    const list = () => within(card()).getByRole('list', { name: '해석한 칸' });
    expect(list().children).toHaveLength(3);
    await userEvent.click(within(card()).getByRole('button', { name: '해석한 칸 모두 보기 (21)' }));
    expect(list().children).toHaveLength(21);
    expect(within(list()).getByText('외 5개')).toBeVisible();
  });

  test('해석한 칸이 없으면 그 묶음이 없다', () => {
    renderCard('card', TABLE);
    expect(within(card()).queryByText(/LLM 이 해석한 칸/)).toBeNull();
    expect(within(card()).queryByRole('list', { name: '해석한 칸' })).toBeNull();
  });

  test('건너뛴 줄에 글 예시가 붙는다', () => {
    renderCard('card', {
      ...TABLE,
      skipped: [
        { reason: 'B열이 빈 줄', count: 1, examples: ['※ 우천 시 순연'] },
        { reason: '묶음 제목 줄', count: 5, examples: ['1. 가설 및 토공사', '2. 기초 및 골조공사', '3. 마감공사'] },
      ],
    });
    const line = within(card()).getByText("B열이 빈 줄 1개 건너뜀: '※ 우천 시 순연' · 묶음 제목 줄 5개는 WBS 이름으로 씀: '1. 가설 및 토공사' 외");
    expect(line).toBeVisible();
    expect(line).toHaveAttribute('title', '※ 우천 시 순연, 1. 가설 및 토공사, 2. 기초 및 골조공사, 3. 마감공사');
  });

  test('결과 카드에 notes 가 보인다', () => {
    const lines = ['원본 날짜와 같습니다(날짜 8개 대조)', '선후 관계 제안 2개 · 빠진 작업 제안 1개 — 초안 검토에서 고릅니다'];
    renderCard('card', { kind: 'generation_result', ok: true, finish: '2027-04-09', activity_count: 8, critical_count: 3, notes: lines });
    const result = screen.getByRole('region', { name: '결과' });
    const list = within(result).getByRole('list', { name: '알림' });
    expect(within(list).getAllByRole('listitem').map((li) => li.textContent)).toEqual(lines);
    expect(within(list).getAllByRole('listitem')[0]).toHaveClass('ch-muted');
  });

  test('결과 카드의 notes 도 서버가 보낸 6줄(5줄 + 「외 n개」)까지는 접지 않는다', () => {
    const six = ['알림 1', '알림 2', '알림 3', '알림 4', '알림 5', '외 3개'];
    renderCard('card', { kind: 'generation_result', ok: true, finish: '2027-04-09', activity_count: 8, critical_count: 3, notes: six });
    const result = screen.getByRole('region', { name: '결과' });
    expect(within(within(result).getByRole('list', { name: '알림' })).getAllByRole('listitem')).toHaveLength(6);
    expect(within(result).queryByRole('button', { name: /알림 모두 보기/ })).toBeNull();
  });

  test('notes 가 없는 결과 카드에는 알림 줄이 없다', () => {
    renderCard('card', { kind: 'generation_result', ok: true, finish: '2027-04-09', activity_count: 8, critical_count: 3 });
    expect(within(screen.getByRole('region', { name: '결과' })).queryByRole('list', { name: '알림' })).toBeNull();
  });
});

// 서버 원본을 맥에서 직접 읽는다(vite 는 frontend 밖 파일을 import 하지 못하고, 이 저장소에는 node 형 정의가 없어 이름을 글로 넘긴다).
// Docker 의 frontend 컨테이너에는 backend 폴더가 없다 — 그때는 건너뛴다.
interface Fs {
  existsSync(p: string): boolean;
  readdirSync(p: string, o: { recursive: true }): string[];
  readFileSync(p: string, e: 'utf8'): string;
}
const fs = (await import(/* @vite-ignore */ ['node', 'fs'].join(':'))) as Fs;
// new URL(…, import.meta.url) 은 vite 가 /@fs/ 경로로 바꾸므로 글로 자른다.
const BACKEND = `${decodeURIComponent(import.meta.url.replace(/^file:\/\//, '')).split('/frontend/src/')[0]}/backend/app/`;

test.skipIf(!fs.existsSync(BACKEND))('every card kind the backend emits has a card here', () => {
  const kinds = new Set<string>();
  for (const file of fs.readdirSync(BACKEND, { recursive: true }).filter((f) => f.endsWith('.py'))) {
    const code = fs.readFileSync(BACKEND + file, 'utf8');
    if (!code.includes('AgentEvent("card"')) continue;
    for (const m of code.matchAll(/"kind":\s*"(\w+)"/g)) kinds.add(m[1]);
    for (const m of code.matchAll(/kind:\s*Literal\["(\w+)"\]/g)) kinds.add(m[1]);
  }
  expect(kinds.size).toBeGreaterThanOrEqual(11);
  const missing = [...kinds].filter((k) => !CARDS[`card:${k}`]).sort();
  expect(missing).toEqual([]);
});

// 재확인 2(#45): 현장 관리자의 답으로 닫힌 새 일정 질문 카드는 닫힌 까닭을 보이고 답을 받지 않는다.
test('a closed mini question card shows why and takes no answer', () => {
  const closed = '현장 관리자는 일정을 고치거나 승인·거부할 수 없습니다.';
  renderCard('card', { kind: 'mini_questions', title: '새 프로젝트 — 분야와 범위', questions: [{ id: 'kind', question: '어떤 일정인가요?', options: [], assumption: '건설' }], closed });
  expect(screen.getByText(`닫힌 질문입니다 — ${closed}`)).toBeVisible();
  expect(screen.queryByRole('button', { name: '답 보내기' })).toBeNull();
});

test('알림 줄(NoteLines)은 공용 카드 부품 — limit 줄까지 보이고 넘으면 [알림 모두 보기 (n)]', async () => {
  const notes = ['첫째 알림', '둘째 알림', '셋째 알림'];
  render(<NoteLines notes={notes} limit={2} />);
  expect(within(screen.getByRole('list', { name: '알림' })).getAllByRole('listitem')).toHaveLength(2);
  await userEvent.click(screen.getByRole('button', { name: '알림 모두 보기 (3)' }));
  expect(within(screen.getByRole('list', { name: '알림' })).getAllByRole('listitem')).toHaveLength(3);
});

// 내보내기 준비 카드(out.prepare_export 의 export_ready) — 파일은 아직 나가지 않았다. [미리보기 열기]는 창만 연다.
describe('export ready', () => {
  const READY = {
    kind: 'export_ready', schedule_id: 3, draft_id: null, name: 'OO 근린생활시설 신축공사', version: 5, target: 'gantt', format: 'xlsx',
    target_label: '간트', format_label: '엑셀', ready: true, reason: null, available: ['xlsx', 'pdf'], activities: 31, changed_cells: null, report_id: null,
  };

  test('내보내기 준비 카드에 대상·형식·요약과 [미리보기 열기]', async () => {
    renderCard('card', READY);
    const card = screen.getByRole('region', { name: '내보내기 준비' });
    expect(within(card).getByText('간트 · 엑셀')).toBeVisible();
    expect(within(card).getByText('OO 근린생활시설 신축공사 · v5')).toBeVisible();
    expect(within(card).getByText('작업 31개')).toBeVisible();
    expect(within(card).getByText('아직 나가지 않았습니다 — 미리보기를 보고 내려받으세요')).toBeVisible();
    expect(within(card).getByText('대상·형식은 창에서 바꿀 수 있습니다')).toBeVisible();
    await userEvent.click(within(card).getByRole('button', { name: '미리보기 열기' }));
    expect(openSpy).toHaveBeenCalledWith('export', { id: '3', target: 'gantt', format: 'xlsx', from: '대화' });
    expect(sendText).not.toHaveBeenCalled();
  });

  test('못 하는 조합이면 까닭과 되는 형식을 보인다', async () => {
    const reason = 'CPM 네트워크는 그림이라 인쇄용 PDF 로만 냅니다';
    renderCard('card', { ...READY, target: 'cpm', target_label: 'CPM 네트워크', ready: false, reason, available: ['pdf'] });
    const card = screen.getByRole('region', { name: '내보내기 준비' });
    expect(within(card).getByText(reason)).toBeVisible();
    expect(within(card).getByText('되는 형식: 인쇄용 PDF')).toBeVisible();
    expect(within(card).queryByRole('button', { name: '미리보기 열기' })).toBeNull();
    // 못 하는 조합에서는 「미리보기를 보고 내려받으세요」 줄을 보이지 않는다(Task 17 검토 Minor 10)
    expect(within(card).queryByText('아직 나가지 않았습니다 — 미리보기를 보고 내려받으세요')).toBeNull();
    await userEvent.click(within(card).getByRole('button', { name: '인쇄용 PDF로 열기' }));
    expect(openSpy).toHaveBeenCalledWith('export', { id: '3', target: 'cpm', format: 'pdf', from: '대화' });
  });

  test('원본 양식이면 바뀌는 칸 수를 보인다', () => {
    renderCard('card', { ...READY, format: 'original', format_label: '원본 양식', available: ['xlsx', 'pdf', 'original'], changed_cells: 22 });
    expect(screen.getByText('작업 31개 · 바뀌는 칸 22개')).toBeVisible();
  });

  test('되는 형식이 여럿이면 차례대로 · 로 잇고, 되는 형식이 없으면 단추가 없다', () => {
    const reason = '이 일정은 가져온 일정이 아닙니다';
    const { unmount } = renderCard('card', { ...READY, format: 'original', format_label: '원본 양식', ready: false, reason });
    expect(screen.getByText('되는 형식: 엑셀 · 인쇄용 PDF')).toBeVisible();
    expect(screen.getByRole('button', { name: '엑셀로 열기' })).toBeVisible();
    unmount();
    renderCard('card', { ...READY, schedule_id: null, draft_id: 9, name: '초안 #9', version: null, target: 'draft', target_label: '초안', ready: false, reason: '이미 저장된 초안입니다 — 저장된 일정에서 내보내세요', available: [] });
    expect(screen.queryByRole('button')).toBeNull();
    expect(screen.queryByText(/되는 형식/)).toBeNull();
  });

  test('초안은 초안 id 를, 보고서는 보고서 id 를 싣는다', async () => {
    const { unmount } = renderCard('card', { ...READY, schedule_id: null, draft_id: 9, name: '초안 #9', version: null, target: 'draft', target_label: '초안' });
    expect(screen.getByText('초안 #9')).toBeVisible();
    await userEvent.click(screen.getByRole('button', { name: '미리보기 열기' }));
    expect(openSpy).toHaveBeenLastCalledWith('export', { target: 'draft', format: 'xlsx', draft: '9', from: '대화' });
    unmount();
    renderCard('card', { ...READY, target: 'report', target_label: '보고서', format: 'docx', format_label: 'Word', report_id: 4 });
    await userEvent.click(screen.getByRole('button', { name: '미리보기 열기' }));
    expect(openSpy).toHaveBeenLastCalledWith('export', { id: '3', target: 'report', format: 'docx', report: '4', from: '대화' });
  });

  test('일정 이름·까닭은 글로만 그린다', () => {
    renderCard('card', { ...READY, name: '<img src=x onerror=alert(1)>', ready: false, reason: '<b>까닭</b>', available: ['pdf'] });
    expect(screen.getByText('<img src=x onerror=alert(1)> · v5')).toBeVisible();
    expect(screen.getByText('<b>까닭</b>')).toBeVisible();
    expect(document.querySelector('img')).toBeNull();
  });

  test('에이전트가 답하는 중에도 [미리보기 열기]는 눌린다(창을 열 뿐 메시지를 보내지 않는다)', () => {
    useChat.setState({ threads: { 1: { ...emptyThread(), streaming: true } } });
    renderCard('card', READY);
    expect(screen.getByRole('button', { name: '미리보기 열기' })).toBeEnabled();
  });
});
