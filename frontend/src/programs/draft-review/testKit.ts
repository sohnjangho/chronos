// 초안 검토 시험 전용 도우미. 화면 코드는 이 파일을 import하지 않는다. 과제·사람은 모두 가상이다.
import { vi } from 'vitest';
import { useWindows } from '../../os/windowStore';
import { json, signInAsDemo, stubFetch } from '../../test-helpers';
import type { Edits, Review, Row } from './reviewApi';

const row = (over: Partial<Row> & Pick<Row, 'id' | 'name' | 'wbs'>): Row => ({
  kind: 'task',
  removed: false,
  removable: true,
  required: false,
  critical: false,
  base_start: '2027-01-04',
  base_finish: '2027-01-04',
  start: '2027-01-04',
  finish: '2027-01-04',
  shift: 0,
  start_pin: null,
  finish_pin: null,
  start_late: null,
  finish_late: null,
  start_note: null,
  read: null,
  proposed: false,
  ...over,
});

/**
 * 초안 7(대화 3): 액티비티 6개(마일스톤 2 · 작업 4). 「실증 설비 설계 확정」을 뺐고(고침), 「실증특례 심의」 시작을
 * 못 박았고(고침), 「완성검사」 종료는 초안이 못 박았는데 지킬 수 없다. 「스택 설계」는 생성 때 꼭 넣으라고 한 작업.
 */
export const REVIEW: Review = {
  draft_id: 7,
  status: 'open',
  schedule_id: null,
  chat_session_id: 3,
  domain: 'rnd',
  level: 'L3',
  title: '초안 #7',
  wbs: [
    { code: '1', name: '연구개발', parent: null },
    { code: '2', name: '인허가·실증', parent: null },
  ],
  rows: [
    row({ id: 'MS-START', name: '과제 착수', wbs: '1', kind: 'start_ms', removable: false, critical: true }),
    row({ id: 'A1', name: '스택 설계', wbs: '1', required: true, critical: true, base_finish: '2027-03-26', finish: '2027-03-26' }),
    row({
      id: 'A2', name: '실증 설비 설계 확정 및 협력사 사양 검토 회의(1차·2차 합동)', wbs: '1', removed: true,
      base_start: '2027-11-15', base_finish: '2027-11-19', start: null, finish: null,
    }),
    row({
      id: 'A3', name: '실증특례 심의', wbs: '2', base_start: '2027-03-01', base_finish: '2027-07-16',
      start: '2027-03-15', finish: '2027-07-30', shift: 10, start_pin: '2027-03-15',
    }),
    row({
      id: 'A4', name: '완성검사·사용전 검사', wbs: '2', critical: true, base_start: '2028-01-14', base_finish: '2028-01-18',
      start: '2028-01-14', finish: '2028-01-18', finish_pin: '2028-01-14', finish_late: 2,
    }),
    row({
      id: 'MS-END', name: '과제 종료', wbs: '2', kind: 'finish_ms', removable: false, critical: true,
      base_start: '2029-01-18', base_finish: '2029-01-18', start: '2029-01-11', finish: '2029-01-11', shift: -5,
    }),
  ],
  summary: { base_finish: '2029-01-18', finish: '2029-01-11', finish_shift: -5, base_count: 6, count: 5, pinned: 2, unmet: 1, critical: 3 },
  violations: ['완성검사·사용전 검사: 2028-01-14 까지 끝내도록 못 박았지만 2028-01-18 에 끝납니다.'],
  notes: ['「실증 설비 설계 확정 및 협력사 사양 검토 회의(1차·2차 합동)」 작업을 빼고 앞·뒤 작업을 바로 이었습니다.'],
  edits: { removed: ['A2'], start_pins: { A3: '2027-03-15' }, finish_pins: {}, relations_off: [], activities_on: [] },
  newer_draft_id: null,
  chat_running: false,
  imported: false,
  proposals: null,
  links: [],
};

/** 고침이 하나도 없는 edits(제안 칸 포함). */
export const NO_EDITS: Edits = { removed: [], start_pins: {}, finish_pins: {}, relations_off: [], activities_on: [] };

const relation = (id: string, pred: [string, string], succ: [string, string], on: boolean, usable: boolean) =>
  ({ id, pred: pred[0], succ: succ[0], pred_name: pred[1], succ_name: succ[1], type: 'FS', lag: 0, reason: '앞 작업이 끝나야 시작', on, usable });

/**
 * 사진에서 가져온 초안 7(대화 3, 5층 사무동 신축 · 가상건설): 판독 줄 2(기초 타설 — 값 셋 · 지상 1층 골조 — 시작만) ·
 * 「내부 마감」을 뺐다 · 제안 관계 3(r1 켜짐 → links · r2 끔 · r3 켜졌지만 뺀 작업에 닿아 쓸 수 없음) ·
 * 제안 작업 2(P1 「사용승인 검사」 켬 → 줄 · P2 꺼짐).
 */
export const importedReview: Review = {
  ...REVIEW,
  domain: 'construction',
  level: 'L2',
  wbs: [
    { code: '1', name: '골조', parent: null },
    { code: '2', name: '마감', parent: null },
  ],
  rows: [
    row({ id: 'A1', name: '기초 타설', wbs: '1', critical: true, read: { od: 5, start: '2027-03-02', finish: '2027-03-08' } }),
    row({ id: 'A2', name: '지상 1층 골조', wbs: '1', read: { od: null, start: '2027-03-09', finish: null } }),
    row({ id: 'A3', name: '창호 설치', wbs: '2' }),
    row({ id: 'A4', name: '내부 마감', wbs: '2', removed: true, start: null, finish: null }),
    row({ id: 'P1', name: '사용승인 검사', wbs: '2', removable: false, proposed: true, base_start: '2027-04-05', base_finish: '2027-04-09', start: '2027-04-05', finish: '2027-04-09' }),
  ],
  summary: { base_finish: '2027-04-02', finish: '2027-04-09', finish_shift: 5, base_count: 4, count: 4, pinned: 0, unmet: 0, critical: 1 },
  violations: [],
  notes: ['「내부 마감」 작업을 빼고 앞·뒤 작업을 바로 이었습니다.', '제안한 「사용승인 검사」 작업을 넣었습니다.'],
  edits: { removed: ['A4'], start_pins: {}, finish_pins: {}, relations_off: ['r2'], activities_on: ['P1'] },
  imported: true,
  proposals: {
    relations: [
      relation('r1', ['A1', '기초 타설'], ['A2', '지상 1층 골조'], true, true),
      relation('r2', ['A2', '지상 1층 골조'], ['A3', '창호 설치'], false, true),
      relation('r3', ['A3', '창호 설치'], ['A4', '내부 마감'], true, false),
    ],
    activities: [
      { id: 'P1', name: '사용승인 검사', wbs: '2', od: 5, anchor: 'after', anchor_id: 'A3', where: '창호 설치 뒤', reason: '준공 전 법정 절차', on: true, effect: null },
      { id: 'P2', name: '소방 완비 검사', wbs: '1', od: 3, anchor: 'after', anchor_id: 'A2', where: '지상 1층 골조 뒤', reason: '사용승인 전 필요', on: false, effect: 3 },
    ],
    discarded: 0,
  },
  links: [{ id: 'r1', pred: 'A1', succ: 'A2', type: 'FS', lag: 0 }],
};

type Routes = Parameters<typeof stubFetch>[0];
export let fetchMock: ReturnType<typeof stubFetch>;
export let openSpy: ReturnType<typeof vi.fn>;

/** 서버가 돌려줄 다음 PUT 응답(없으면 받은 고침을 edits 에 넣은 지금 보기). */
export let putReply: (() => Response) | null = null;
export const replyToPut = (fn: (() => Response) | null) => void (putReply = fn);

/** 가짜 초안 서버(초안 7) + 로그인(가상 사람) + 창 store 의 open 엿보기. state 는 시험이 바꿀 수 있다. */
export function setup(over: Partial<Review> = {}, extra: Routes = {}) {
  signInAsDemo('user');
  const state = { view: { ...REVIEW, ...over } as Review };
  putReply = null;
  fetchMock = stubFetch({
    '/api/drafts/7/review': () => json(200, state.view),
    'PUT /api/drafts/7/review': (init?: RequestInit) => {
      if (putReply) return putReply();
      state.view = { ...state.view, edits: JSON.parse(String(init?.body)) as Edits };
      return json(200, state.view);
    },
    ...extra,
  });
  openSpy = vi.fn(() => 'w9');
  useWindows.setState({ open: openSpy } as never);
  return state;
}

/** 보낸 PUT 본문들(차례대로). */
export const puts = (): Edits[] =>
  fetchMock.mock.calls.filter(([, init]) => init?.method === 'PUT').map(([, init]) => JSON.parse(String(init?.body)) as Edits);

export const gets = () => fetchMock.mock.calls.filter(([url, init]) => String(url) === '/api/drafts/7/review' && !init?.method).length;
