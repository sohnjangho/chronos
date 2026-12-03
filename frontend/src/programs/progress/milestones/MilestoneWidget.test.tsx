// 「마일스톤 추적」 위젯(공정률 보드 안) 시험 — 옛 마일스톤 창 시험(Milestones.test.tsx)을 옮겨 왔다(마일스톤 위젯 Task 7).
// 위젯은 공정률 창의 보드 안에서 그린다(공정률 API + 마일스톤 API). 창 시험(매니페스트 · 창 머리)은 창과 함께 지웠다.
import { act, fireEvent, render, screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { afterEach, beforeEach, expect, test, vi } from 'vitest';
import { useCurrentSchedule } from '../../../os/currentSchedule';
import { useSchedulePreview } from '../../../os/schedulePreview';
import { useWindows } from '../../../os/windowStore';
import { exportParams, PREVIEW_NO_EXPORT } from '../../../shared/export/open';
import { DEADLINE_NOTE, subLabel } from '../../../shared/milestones/format';
import { M, MANY, NONE, QUIET, milestoneUrls, row } from '../../../shared/milestones/testKit';
import type { MilestonesData } from '../../../shared/milestones/milestonesApi';
import { lastUrl } from '../../../shared/progress/testKit';
import { forgetSchedules, scheduleStore } from '../../../shared/schedule/scheduleStore';
import { setup } from '../../../shared/schedule/testKit';
import { json } from '../../../test-helpers';
import boardCss from '../progress.css?raw';
import Progress from '../Progress';
import { stubBoard } from './boardKit';
import { fakeWidth } from './fakeWidth';
import tabCss from './milestone-widget.css?raw';
import whyCss from '../../../shared/milestones/milestones.css?raw';

/** 저장된 위젯 배치(사용자 없음 — 브라우저 저장소). */
const saveLayout = (items: { id: string; span: number; visible: boolean }[]) =>
  localStorage.setItem('chronos.progress.widgets', JSON.stringify(items));

/** 「전체」가 아닌 너비(기본 1/2)로 둔 배치 — 440 카드 · 띠. */
const HALF = [{ id: 'milestone', span: 6, visible: true }];

// Task 7 fix round 1(R-24): 옮겨 온 창 시험은 「전체」 너비(옛 창과 같은 화면 — 이름표 차트 · 표 바닥 240)에서 본다.
// 기본 배치(1/2)의 440 카드는 띠라서, 그 모습을 보는 시험은 HALF 를 저장하고 시작한다.
beforeEach(() => {
  localStorage.clear();
  setup();
  stubBoard();
  saveLayout([{ id: 'milestone', span: 12, visible: true }]);
});
afterEach(() => {
  forgetSchedules();
  useCurrentSchedule.setState({ current: null, delaysToken: 0 });
  useSchedulePreview.getState().reset();
  localStorage.clear();
  vi.restoreAllMocks();
  vi.unstubAllGlobals();
});

const show = (params: Record<string, string> = { id: '1' }) => render(<Progress windowId="w1" params={params} />);
const widget = () => screen.getByRole('region', { name: '마일스톤 추적' });
const table = () => screen.getByRole('table', { name: '마일스톤 표' });
/** 마일스톤 줄(묶음 머리 줄은 뺀다). */
const dataRows = () => [...table().querySelectorAll<HTMLElement>('tr[data-row]')];
const names = () => dataRows().map((r) => within(r).getAllByRole('cell')[1].textContent);
/** 칸 이름 — 머리 맨 아래 줄(Task 5: 위 줄은 묶음 머리). */
const colNames = () => within([...table().querySelectorAll<HTMLElement>('thead tr')].at(-1)!).getAllByRole('columnheader').map((h) => h.textContent);
const marks = () => document.querySelectorAll('svg [data-ms]');
const sentence = () => within(widget()).getByRole('status');
/** 이름 칸 둘째 줄(값마다 조각으로 나뉜다 — 사진 r2) 가운데 글 전체가 text 인 것. */
const subLine = (scope: HTMLElement, text: string) => [...scope.querySelectorAll<HTMLElement>('.ms-name-sub')].find((x) => x.textContent === text) ?? null;

/** 일정 저장소의 보기 몇 칸을 바꾼다(다른 창이 고친 것처럼). */
function setView(over: Record<string, unknown>) {
  const store = scheduleStore(1);
  store.setState({ view: { ...store.getState().view!, ...over } });
}

// Task 3: 머리 · 한 문장 · 칸 글을 실무 용어로(용어 표 1 · 5 · 10 · 15 · 17 · 20 · 22 · 53 · 60) — 서버 글은 자료 그대로.
test('head, sentence, flow and table come from the one response', async () => {
  show();
  await screen.findByRole('table', { name: '마일스톤 표' });
  const head = screen.getByRole('group', { name: '마일스톤 도구' });
  expect(head).toHaveTextContent('마일스톤 추적');
  expect(head).toHaveTextContent('마일스톤 3개');
  expect(head).toHaveTextContent('일정 v2');
  // 최종 검토 F-M: PDF 상태 범례와 같은 낱말로 기한이 무엇인지 밝힌다
  expect(head).toHaveTextContent('기한 = 날짜 조건의 날, 없으면 Plan 과 비교');
  // fix round 1(판정): 기준일은 일정 틀 띠(Data Date)에 이미 있어 머리에서 뺐다.
  expect(head).not.toHaveTextContent('기준일');
  expect(head).not.toHaveTextContent('오늘로 가정');
  expect(sentence()).toHaveTextContent('남은 기한 마일스톤 2개 중 1개 기한 내 전망');
  expect(sentence()).toHaveTextContent('▲ 골조 완료: 기한(3월 22일)보다 2일 지연 전망');
  expect(sentence()).toHaveClass('is-late');
  // Task 5: 가 꼴 11칸(묶음 머리 줄이 하나 더 — 줄은 data-row 로) · 차례 실적·예측 → [기한 · 차이] → [Plan · 차이] → 잔여일 · 크리티컬 · 사유.
  const rows = dataRows();
  expect(rows.map((r) => within(r).getAllByRole('cell')[1].textContent)).toEqual(['기초 완료', '골조 완료', '준공']);
  expect(within(rows[1]).getAllByRole('cell').map((c) => c.textContent)).toEqual([
    '▲ 지연 전망 · 2일', '골조 완료', '마일스톤 기한', '03.24', '03.22', '+2일 초과', '03.19', '+3일 지연', '19일', expect.any(String), M.rows[1].reason,
  ]);
  expect(within(rows[2]).getAllByRole('cell')[9]).toHaveTextContent('크리티컬');
  expect(within(within(rows[2]).getAllByRole('cell')[9]).getByText('크리티컬')).toHaveAttribute('title', '크리티컬 패스 위의 마일스톤 — 늦으면 전체 완료도 늦어집니다');
  expect(screen.getByRole('heading', { name: '마일스톤 차트 — 2027년 3월 ~ 4월' })).toBeVisible();
  expect(marks()).toHaveLength(3);
  // 설계가 뺀 것(Task 7: 보드의 도구줄에는 [그림 내보내기]가 있어 위젯 안만 본다)
  expect(within(widget()).queryByText(/여유\(TF\)|그림 내보내기|처음 계획/)).toBeNull();
});

// Task 7(설계 5-6): 「오늘로 가정」 알림은 위젯에 두지 않는다 — 공정률 도구줄이 같은 날을 같은 글로 보인다(창 머리의 알림을 뺐다).
test('an assumed data date is left to the progress toolbar, not the widget head', async () => {
  stubBoard({ ...M, data_date_assumed: true });
  show();
  await screen.findByRole('table', { name: '마일스톤 표' });
  expect(screen.getByRole('group', { name: '마일스톤 도구' })).not.toHaveTextContent('오늘로 가정');
});

test('status chips carry counts and filter', async () => {
  show();
  await screen.findByRole('table', { name: '마일스톤 표' });
  expect(screen.getByRole('button', { name: '모두 3' })).toHaveAttribute('aria-pressed', 'true');
  await userEvent.click(screen.getByRole('button', { name: '▲ 지연 전망 2' }));
  expect(screen.getByRole('button', { name: '▲ 지연 전망 2' })).toHaveAttribute('aria-pressed', 'true');
  expect(names()).toEqual(['기초 완료', '골조 완료']);
  expect(marks()).toHaveLength(2);
  // 0 개인 칩은 고를 것이 없어 보이지 않는다(모두 기한 내일 때 빨간 ▲ 칩이 없게).
  expect(screen.queryByRole('button', { name: /기한·계획 내 0/ })).toBeNull();
});

// Task 3: 거르기 이름 · 글 「기한 종류로 거르기」 · 「기한 있는 것만」(용어 표 10 · 59).
test('「기한 있는 것만」 hides plan rows; the default is 「모두」', async () => {
  show();
  await screen.findByRole('table', { name: '마일스톤 표' });
  const seg = screen.getByRole('group', { name: '기한 종류로 거르기' });
  expect(within(seg).getByRole('button', { name: '모두' })).toHaveAttribute('aria-pressed', 'true');
  await userEvent.click(within(seg).getByRole('button', { name: '기한 있는 것만' }));
  expect(within(seg).getByRole('button', { name: '기한 있는 것만' })).toHaveAttribute('aria-pressed', 'true');
  expect(names()).toEqual(['골조 완료', '준공']);
});

// fix round 1(판정): 칩 수는 지금 범위의 줄을 센다.
test('in the promised-only scope the chips count promised rows and a chip shows that many rows', async () => {
  show();
  await screen.findByRole('table', { name: '마일스톤 표' });
  await userEvent.click(screen.getByRole('button', { name: '기한 있는 것만' }));
  expect(screen.getByRole('button', { name: '모두 2' })).toBeVisible();
  await userEvent.click(screen.getByRole('button', { name: '▲ 지연 전망 1' }));
  expect(names()).toEqual(['골조 완료']);
  expect(marks()).toHaveLength(1);
});

// fix round 1: 고른 줄이 거르기로 빠지면 고름을 푼다(흐름이 통째로 흐려지지 않게, 「왜」 판이 표에 없는 줄을 띄우지 않게).
test('a picked row that a filter hides is let go', async () => {
  show();
  await screen.findByRole('table', { name: '마일스톤 표' });
  await userEvent.click(dataRows()[2]); // 준공(◐)
  expect(dataRows()[2]).toHaveAttribute('aria-current', 'true');
  await userEvent.click(screen.getByRole('button', { name: '▲ 지연 전망 2' }));
  expect([...marks()].map((g) => g.getAttribute('opacity'))).toEqual(['1', '1']);
  await userEvent.click(screen.getByRole('button', { name: '모두 3' }));
  expect(dataRows().some((r) => r.hasAttribute('aria-current'))).toBe(false);
});

test('search matches name or group', async () => {
  show();
  const box = await screen.findByRole('searchbox', { name: '마일스톤 찾기' });
  expect(box).toHaveAttribute('placeholder', '이름·묶음으로 찾기');
  await userEvent.type(box, '마감');
  expect(names()).toEqual(['준공']);
  await userEvent.clear(box);
  await userEvent.type(box, '없는 이름');
  expect(dataRows()).toHaveLength(0);
  expect(within(table()).getByText('맞는 마일스톤이 없습니다')).toBeVisible();
});

test('many: grouped, risky groups open, fold and unfold all', async () => {
  stubBoard(MANY);
  show();
  await screen.findByRole('table', { name: '마일스톤 표' });
  expect(screen.getByRole('heading', { name: '마일스톤 차트 — 묶음마다 한 줄(19개)' })).toBeVisible();
  const heads = () => within(table()).getAllByRole('button', { expanded: undefined }).filter((b) => b.hasAttribute('aria-expanded'));
  expect(heads().map((b) => [b.textContent, b.getAttribute('aria-expanded')])).toEqual([
    ['골조', 'true'], ['외장', 'true'], ['토공', 'false'], ['기초', 'false'], ['지하', 'false'],
  ]);
  expect(within(table()).getByText('4개 · 지연 전망 3 · 여유 부족 1')).toBeVisible();
  expect(dataRows()).toHaveLength(7);
  expect(marks()).toHaveLength(19); // 흐름은 접기와 상관없이 보이는 줄 모두
  await userEvent.click(screen.getByRole('button', { name: '모두 펼치기' }));
  expect(dataRows()).toHaveLength(19);
  await userEvent.click(screen.getByRole('button', { name: '모두 접기' }));
  expect(dataRows()).toHaveLength(0);
  await userEvent.click(within(table()).getByRole('button', { name: '토공' }));
  expect(dataRows()).toHaveLength(4);
});

// 최종 검토 F-I2: 흐름에서 고른 줄이 접힌 묶음에 있으면 그 묶음을 펼친다([모두 접기] 뒤에도) — 표에서 고른 줄이 보이게.
test('picking a mark in the flow opens its folded group in the table', async () => {
  stubBoard(MANY);
  show();
  await screen.findByRole('table', { name: '마일스톤 표' });
  const expanded = (name: string) => within(table()).getByRole('button', { name }).getAttribute('aria-expanded');
  const mark = (id: string) => document.querySelector(`svg [data-ms="${id}"]`)!;
  expect(expanded('토공')).toBe('false');
  await userEvent.click(mark('K01'));
  expect(expanded('토공')).toBe('true');
  expect(dataRows().find((r) => r.hasAttribute('aria-current'))).toHaveTextContent(MANY.rows.find((r) => r.id === 'K01')!.name);
  await userEvent.click(screen.getByRole('button', { name: '모두 접기' }));
  await userEvent.click(mark('K13'));
  expect(expanded('골조')).toBe('true');
  expect(dataRows().find((r) => r.hasAttribute('aria-current'))).toHaveTextContent(MANY.rows.find((r) => r.id === 'K13')!.name);
});

// fix round 1: 다시 읽은 뒤 새로 위험해진 묶음은 펼치고, 손으로 접은 묶음은 그대로 둔다.
test('a reread opens the groups that became risky and leaves folded ones folded', async () => {
  stubBoard(MANY);
  show();
  await screen.findByRole('table', { name: '마일스톤 표' });
  const expanded = (name: string) => within(table()).getByRole('button', { name }).getAttribute('aria-expanded');
  await userEvent.click(within(table()).getByRole('button', { name: '골조' }));
  expect(expanded('골조')).toBe('false');
  const k01 = MANY.rows.find((r) => r.id === 'K01')!;
  stubBoard({
    ...MANY,
    groups: MANY.groups.map((g) => (g.code === '1' ? { ...g, late: 1 } : g)),
    rows: MANY.rows.map((r) => (r.id === 'K01' ? { ...k01, status: 'late', status_text: '지연 전망 · 1일', glyph: '▲', delta: 1 } : r)),
  });
  act(() => setView({ version: 3 }));
  await waitFor(() => expect(expanded('토공')).toBe('true'));
  expect(expanded('골조')).toBe('false');
  expect(expanded('외장')).toBe('true');
});

test('few milestones have no fold buttons', async () => {
  show();
  await screen.findByRole('table', { name: '마일스톤 표' });
  expect(screen.queryByRole('button', { name: '모두 펼치기' })).toBeNull();
});

test('quiet schedule is calm', async () => {
  stubBoard(QUIET);
  show();
  await screen.findByRole('table', { name: '마일스톤 표' });
  const status = sentence();
  expect(status).toHaveClass('is-ok');
  expect(status).toHaveTextContent('남은 기한 마일스톤 3개 모두 기한 내 전망');
  expect(within(widget()).queryByText(/▲/)).toBeNull();
});

// Task 7(설계 5-6 · R-13): 마일스톤이 없으면 머리(수 없이 「일정 v2」)와 한 문장만 — 단추 · 범례 · 차트 · 표가 없고,
// 높이를 주지 않는 낮은 카드다(같은 줄 다른 위젯 높이에 맞춰 늘어난다 — 보드의 기본 동작).
test('no milestones: head and the one sentence only', async () => {
  stubBoard(NONE);
  show();
  expect(await screen.findByText('이 일정에는 마일스톤이 없습니다 — 기간이 0인 액티비티가 마일스톤입니다')).toBeVisible();
  const head = screen.getByRole('group', { name: '마일스톤 도구' });
  expect(head).toHaveTextContent(/^마일스톤 추적일정 v\d+$/);
  expect(within(widget()).queryByRole('button')).toBeNull();
  expect(screen.queryByRole('table', { name: '마일스톤 표' })).toBeNull();
  expect(screen.queryByRole('heading', { name: /마일스톤 차트/ })).toBeNull();
  expect(widget().querySelector('.ms-legend')).toBeNull();
  expect(widget().style.height).toBe('');
  expect(widget().style.minHeight).toBe('');
});

test('server error shows the message', async () => {
  stubBoard(M, () => Promise.resolve(json(422, { code: 'unprocessable', message: '일정을 계산할 수 없습니다 — 순환 관계', detail: null })));
  show();
  expect(await within(await screen.findByRole('region', { name: '마일스톤 추적' })).findByRole('alert')).toHaveTextContent(
    '일정을 계산할 수 없습니다 — 순환 관계',
  );
  expect(screen.queryByRole('table', { name: '마일스톤 표' })).toBeNull();
});

// Task 7(설계 5-6 · 5-7): 마일스톤 읽기가 실패해도 공정률 보드는 보인다 — 오류는 위젯 카드 안의 alert 하나(높이 그대로).
// Task 7 fix round 1(R-26): 오류일 때는 [내보내기…] 가 없다(자료가 있을 때만).
test('error_stays_inside_the_card', async () => {
  saveLayout(HALF);
  stubBoard(M, () => Promise.resolve(json(500, { code: 'internal', message: '마일스톤 서버 오류(시험)', detail: null })));
  show();
  const alert = await within(await screen.findByRole('region', { name: '마일스톤 추적' })).findByRole('alert');
  expect(alert).toHaveTextContent('마일스톤 서버 오류(시험)');
  expect(screen.getAllByRole('alert')).toEqual([alert]);
  expect(screen.getByRole('region', { name: '진도율 요약' })).toBeVisible();
  expect(screen.getByRole('img', { name: /Data Date 2027\.03\.03, 계획 20\.0%, 실적 10\.0%/ })).toBeInTheDocument();
  // Task 7 fix round 3(R-36): 오류 · 읽는 중 · 없음은 낮은 카드(높이를 주지 않는다) — 440 에 글 한 줄은 빈 카드였다(실측).
  expect([widget().style.height, widget().style.minHeight]).toEqual(['', '']);
  expect(widget()).toHaveClass('is-low');
  expect(within(widget()).queryByRole('button', { name: '내보내기…' })).toBeNull();
  expect(within(widget()).getByRole('button', { name: '다시 시도' })).toBeEnabled();
});

// Task 7 fix round 3(R-36): 오류에는 까닭 한 줄(전체 글은 title)과 [다시 시도] — 누르면 다시 읽고, 되면 표가 나온다.
test('an error offers 다시 시도, which reads again', async () => {
  saveLayout(HALF);
  let fail = true;
  stubBoard(M, () => Promise.resolve(fail ? json(500, { code: 'internal', message: '마일스톤 서버 오류(시험)', detail: null }) : json(200, M)));
  const asked: string[] = [];
  const inner = globalThis.fetch;
  vi.stubGlobal('fetch', vi.fn((input: RequestInfo | URL, init?: RequestInit) => {
    if (String(input).includes('/milestones')) asked.push(String(input));
    return inner(input, init);
  }));
  show();
  const alert = await within(await screen.findByRole('region', { name: '마일스톤 추적' })).findByRole('alert');
  expect(alert).toHaveTextContent(/^마일스톤 서버 오류\(시험\)$/);
  expect(alert).toHaveAttribute('title', '마일스톤 서버 오류(시험)');
  expect(asked).toHaveLength(1);
  fail = false;
  await userEvent.click(within(widget()).getByRole('button', { name: '다시 시도' }));
  await screen.findByRole('table', { name: '마일스톤 표' });
  expect(asked).toHaveLength(2);
  expect(widget().style.height).toBe('440px');
});

// 전체 검토 M-3: [다시 시도]를 누르면 되먹임이 있다 — 다시 읽는 동안 오류 글과 단추 대신 「읽는 중…」을 보이고, 같은 오류가 다시
// 와도 알림(role=alert)이 새로 그려져 다시 읽힌다(전에는 화면이 그대로였다).
test('다시 시도 shows the reading line while it reads again, and a repeated error is announced anew', async () => {
  saveLayout(HALF);
  const waiting: ((r: Response) => void)[] = [];
  stubBoard(M, () => new Promise<Response>((ok) => waiting.push(ok)));
  const fail = () => json(500, { code: 'internal', message: '마일스톤 서버 오류(시험)', detail: null });
  show();
  await waitFor(() => expect(waiting).toHaveLength(1));
  act(() => waiting[0](fail()));
  const first = await within(widget()).findByRole('alert');
  await userEvent.click(within(widget()).getByRole('button', { name: '다시 시도' }));
  await waitFor(() => expect(waiting).toHaveLength(2));
  expect(within(widget()).getByText('마일스톤을 읽는 중…')).toBeVisible();
  expect(within(widget()).queryByRole('alert')).toBeNull();
  expect(within(widget()).queryByRole('button', { name: '다시 시도' })).toBeNull();
  act(() => waiting[1](fail()));
  const second = await within(widget()).findByRole('alert');
  expect(second).toHaveTextContent('마일스톤 서버 오류(시험)');
  expect(second).not.toBe(first);
  expect(within(widget()).getByRole('button', { name: '다시 시도' })).toBeEnabled();
});

// Task 7 fix round 1(R-26): 읽는 중에는 [내보내기…] 가 없다 — 읽은 뒤에 나타난다.
test('reading shows a quiet line first', async () => {
  saveLayout(HALF);
  // 전체 검토 M-2: 대기 요청을 모두 모아 모두 풀고, 요청이 정확히 하나인지 본다(마지막 하나만 풀던 약점). 「읽는 중…」 글은 위젯이
  // 그려진 커밋에 이미 있고 읽기 요청은 그 뒤의 effect 가 보낸다 — 글만 보고 바로 답하면 요청보다 먼저 답해(아무도 받지 않는다)
  // 표가 끝내 안 뜨는 경합이 있었다. 그래서 요청이 나간 것을 기다린 뒤에 답한다.
  const waiting: ((r: Response) => void)[] = [];
  stubBoard(M, () => new Promise<Response>((ok) => waiting.push(ok)));
  const answer = (r: Response) => waiting.forEach((ok) => ok(r));
  show();
  expect(await screen.findByText('마일스톤을 읽는 중…')).toBeVisible();
  await waitFor(() => expect(waiting).toHaveLength(1));
  expect(screen.getByRole('group', { name: '마일스톤 도구' })).toHaveTextContent('마일스톤 추적');
  expect(within(widget()).queryByRole('button', { name: '내보내기…' })).toBeNull();
  // Task 7 fix round 3(R-36): 읽는 중은 낮은 카드 — 「높이 그대로」(설계 5-6)는 실측 뒤 판정으로 바뀌었다.
  expect([widget().style.height, widget().className]).toEqual(['', 'pg-card msw-card is-low']);
  act(() => answer(json(200, M)));
  await screen.findByRole('table', { name: '마일스톤 표' }, { timeout: 3000 }); // 전체 시험으로 바쁠 때 표 그리기가 1초를 넘지 않게 넉넉히
  expect(screen.queryByText('마일스톤을 읽는 중…')).toBeNull();
  expect(within(widget()).getByRole('button', { name: '내보내기…' })).toBeEnabled();
  expect(waiting).toHaveLength(1); // 평소의 읽기는 한 번이다(두 번 읽지 않는다)
});

// Task 7 fix round 1(R-26 · 검토 M-3): 일정이 바뀌면 위젯은 새 일정의 마일스톤을 읽는다(useMilestones 의 의존값 id).
test('changing the schedule reads the new schedule', async () => {
  const one = globalThis.fetch;
  const asked: string[] = [];
  // 일정 2 는 일정 1 의 가짜 자료로 답한다(주소만 바꿔 넘김) — 위젯이 어느 일정을 묻는지만 본다.
  vi.stubGlobal(
    'fetch',
    vi.fn((input: RequestInfo | URL, init?: RequestInit) => {
      const url = String(input);
      if (url.includes('/milestones')) asked.push(url);
      return one(url.replace('/api/schedules/2', '/api/schedules/1'), init);
    }),
  );
  const { rerender } = show();
  await screen.findByRole('table', { name: '마일스톤 표' });
  expect(asked).toEqual(['/api/schedules/1/milestones']);
  rerender(<Progress windowId="w1" params={{ id: '2' }} />);
  await waitFor(() => expect(asked).toEqual(['/api/schedules/1/milestones', '/api/schedules/2/milestones']));
  await screen.findByRole('table', { name: '마일스톤 표' });
});

// Task 7(Review Focus 6 · 설계 5-7): 위젯은 스스로 읽는다 — 일정 버전 · 지연 기록이 바뀔 때만. 공정률의 단위(주/월)와 상관없다.
test('rereads_on_version_and_delays_not_on_unit', async () => {
  show();
  await screen.findByRole('table', { name: '마일스톤 표' });
  expect(milestoneUrls()).toHaveLength(1);
  await userEvent.click(screen.getByRole('button', { name: '월' }));
  await waitFor(() => expect(lastUrl()).toContain('unit=month'));
  await screen.findByText('진도율 — 누적(선)과 월간(막대)');
  expect(milestoneUrls()).toHaveLength(1);
  act(() => setView({ version: 3 }));
  await waitFor(() => expect(milestoneUrls()).toHaveLength(2));
  act(() => useCurrentSchedule.getState().bumpDelays());
  await waitFor(() => expect(milestoneUrls()).toHaveLength(3));
});

// Task 7(설계 5-7): 위젯이 꺼져 있거나 현장 모바일 점검 보기이면 그려지지 않으므로 읽지 않는다. 켜는 순간 한 번 읽는다.
test('hidden_widget_does_not_read', async () => {
  saveLayout([{ id: 'milestone', span: 6, visible: false }]);
  const first = show();
  await screen.findByText('20.0%');
  expect(screen.queryByRole('region', { name: '마일스톤 추적' })).toBeNull();
  expect(milestoneUrls()).toEqual([]);
  await userEvent.click(screen.getByRole('button', { name: '배치 편집 (숨김 1)' }));
  await userEvent.click(screen.getByRole('button', { name: /\+ 마일스톤/ }));
  await screen.findByRole('table', { name: '마일스톤 표' });
  expect(milestoneUrls()).toHaveLength(1);
  first.unmount();
  localStorage.clear();
  stubBoard();
  show({ id: '1', view: 'field' });
  await waitFor(() => expect(lastUrl()).toContain('/api/schedules/1/progress'));
  await screen.findByRole('button', { name: '현장 모바일 점검', pressed: true });
  expect(screen.queryByRole('region', { name: '마일스톤 추적' })).toBeNull();
  expect(milestoneUrls()).toEqual([]);
});

// Task 7: 미리 보기 중에는 머리 아래 한 줄(용어 표 61) — 위젯은 저장된 일정을 보인다(다시 읽지 않는다).
test('preview band says the widget shows the saved schedule', async () => {
  show();
  await screen.findByRole('table', { name: '마일스톤 표' });
  expect(within(widget()).queryByRole('note')).toBeNull();
  act(() => useSchedulePreview.getState().set({ scheduleId: 1, view: {} as never, moved: [], source: 'conditions' }));
  expect(within(widget()).getByRole('note')).toHaveTextContent(/^미리 보기 중입니다 — 이 위젯은 저장된 일정을 보입니다$/);
  expect(milestoneUrls()).toHaveLength(1); // 미리 보기 일정으로 다시 읽지 않는다
});

test('a long reason and name are ellipsised with the full text in title', async () => {
  const name = '가'.repeat(80);
  const full = '나'.repeat(120);
  const long: MilestonesData = { ...M, rows: M.rows.map((r) => (r.id === 'M2' ? { ...r, name, reason: `${'나'.repeat(59)}…`, reason_full: full } : r)) };
  stubBoard(long);
  show();
  await screen.findByRole('table', { name: '마일스톤 표' });
  const cells = within(dataRows()[1]).getAllByRole('cell');
  expect(cells[1]).toHaveAttribute('title', name);
  // Task 5: 가 꼴 11칸 — 사유는 끝 칸(10).
  expect(cells[10]).toHaveTextContent(`${'나'.repeat(59)}…`);
  expect(cells[10]).toHaveAttribute('title', full);
});

test('a row click picks the milestone in the flow; a second click lets go', async () => {
  show();
  await screen.findByRole('table', { name: '마일스톤 표' });
  const mark = (id: string) => document.querySelector(`svg [data-ms="${id}"]`)!;
  await userEvent.click(dataRows()[1]);
  expect(dataRows()[1]).toHaveAttribute('aria-current', 'true');
  expect(mark('M2')).toHaveAttribute('opacity', '1');
  expect(mark('M1')).toHaveAttribute('opacity', '0.28');
  await userEvent.click(dataRows()[1]);
  expect(dataRows()[1]).not.toHaveAttribute('aria-current');
  expect(mark('M1')).toHaveAttribute('opacity', '1');
  await userEvent.click(mark('M3'));
  expect(dataRows()[2]).toHaveAttribute('aria-current', 'true');
});

test('the flow switches between the whole span and the next three months', async () => {
  show();
  await screen.findByRole('table', { name: '마일스톤 표' });
  const seg = screen.getByRole('group', { name: '차트 기간' });
  expect(within(seg).getByRole('button', { name: '전체 기간' })).toHaveAttribute('aria-pressed', 'true');
  await userEvent.click(within(seg).getByRole('button', { name: '앞으로 3달' }));
  expect(within(seg).getByRole('button', { name: '앞으로 3달' })).toHaveAttribute('aria-pressed', 'true');
  expect(screen.getByRole('heading', { name: '마일스톤 차트 — 2027년 3월 ~ 6월' })).toBeVisible();
});

// Task 9 후속(Task 8 검토): 「기한 있는 것만」이면 묶음 머리의 수와 차트의 묶음 이름 칸이 지금 범위의 줄을 센다(서버 상태 그대로).
test('in the promised-only scope the group headers and the flow group names count promised rows', async () => {
  stubBoard(MANY);
  show();
  await screen.findByRole('table', { name: '마일스톤 표' });
  expect(within(table()).getByText('4개 · 지연 전망 3 · 여유 부족 1')).toBeVisible();
  await userEvent.click(screen.getByRole('button', { name: '기한 있는 것만' }));
  expect(within(table()).getByText('3개 · 지연 전망 2 · 여유 부족 1')).toBeVisible(); // 골조: K13·K14·K15
  expect(within(table()).getAllByText('1개')).toHaveLength(3); // 토공 K02 · 기초 K07 · 외장 K19
  expect(within(table()).queryByText('4개 · 지연 전망 3 · 여유 부족 1')).toBeNull();
  const lane = (code: string) => document.querySelector(`g[data-group="${code}"] .ms-group`)?.textContent;
  expect(lane('4')).toBe('골조3개▲2◐1');
  expect(lane('3')).toBe('지하0개'); // 기한 줄이 없는 묶음 — 표식도 없다
  expect(document.querySelector('g[data-group="3"] [data-ms]')).toBeNull();
});

// Task 10: 머리 오른쪽 [내보내기…] — 대상 「마일스톤」 · 인쇄용 PDF 로(③ 미리보기에서 열림). 미리 보기 중에는 꺼짐(다른 일정 창처럼).
// Task 7: 위젯 머리 오른쪽 끝 — 연 곳은 「공정률」(설계 5-6). 누를 때만 연다(저장 · 내보내기는 사용자의 단추로만).
test('[내보내기…] opens the export window on 마일스톤 · PDF from 진도율, off during a preview', async () => {
  const keep = useWindows.getState().open;
  const open = vi.fn(() => 'w9');
  useWindows.setState({ open } as never);
  try {
    show();
    await screen.findByRole('table', { name: '마일스톤 표' });
    expect(open).not.toHaveBeenCalled();
    const head = screen.getByRole('group', { name: '마일스톤 도구' });
    expect(within(head).getAllByRole('button').at(-1)).toHaveTextContent('내보내기…');
    await userEvent.click(within(head).getByRole('button', { name: '내보내기…' }));
    expect(open).toHaveBeenCalledExactlyOnceWith('export', exportParams({ scheduleId: 1, target: 'milestones', format: 'pdf', from: '진도율' }));
    act(() => useSchedulePreview.getState().set({ scheduleId: 1, view: {} as never, moved: [], source: 'conditions' }));
    expect(within(head).getByRole('button', { name: '내보내기…' })).toBeDisabled();
    expect(within(head).getByRole('button', { name: '내보내기…' })).toHaveAttribute('title', PREVIEW_NO_EXPORT);
  } finally {
    useWindows.setState({ open: keep } as never);
  }
});

// Task 3(Review Focus 2 · preflight 12): 기한 없는 줄(M1)의 「기한」 칸은 Plan 날짜가 아니라 「—」. 칸은 머리(columnheader)의 순번으로,
// 줄은 마일스톤 이름으로 집는다 — 사용자가 보는 대로. Task 7: 줄은 마일스톤 표 안에서(보드의 지연 상위 표 머리에 「준공 영향」이 있다).
// Task 5: 칸 이름은 머리 맨 아래 줄(위 줄은 묶음 머리). 「기한 대비」 칸은 이제 「◇ 기한 대비」 묶음 안의 「차이」 —
// 묶음이 「기한」 쪽부터라 첫 「차이」가 기한 대비다. 기한 없는 줄(M1)의 Plan 대비는 차트 끝 조각과 같은 서버 글(task-3 검토 Minor 2).
test('a row without a deadline shows dashes, never the Plan date, under 기한', async () => {
  show();
  await screen.findByRole('table', { name: '마일스톤 표' });
  const heads = colNames();
  const cell = (rowName: RegExp, head: string, nth = 0) =>
    within(within(table()).getByRole('row', { name: rowName })).getAllByRole('cell')[heads.flatMap((h, i) => (h === head ? [i] : []))[nth]];
  for (const head of ['기한', '차이', '잔여일']) expect(cell(/기초 완료/, head)).toHaveTextContent(/^—$/);
  expect(cell(/기초 완료/, 'Plan')).toHaveTextContent('03.05');
  expect(cell(/기초 완료/, '차이', 1)).toHaveTextContent(/^\+3일 지연$/);
  expect(subLabel(row('M1'))).toContain('+3일 지연');
  expect(cell(/골조 완료/, '기한')).toHaveTextContent('03.22');
  expect(cell(/골조 완료/, '차이')).toHaveTextContent('+2일 초과');
  expect(cell(/골조 완료/, '차이')).toHaveClass('is-late'); // 색은 수(deadline_delta)의 부호 — 글은 서버 글
  expect(cell(/준공/, '차이')).toHaveTextContent('여유 7일');
  expect(cell(/준공/, '차이')).toHaveClass('is-early');
});

// Task 5: 창은 표 자리의 폭을 재어(ResizeObserver) 꼴을 고른다 — FHD 기본 창 1,600 은 가 꼴. 폭이 바뀌면 다시 고른다.
// Task 7: 위젯도 같다(고른 너비가 아니라 잰 폭). 머리의 기한 설명 한 줄은 가 꼴에만(설계 5-6).
test('the widget measures its width and picks one of five shapes', async () => {
  const width = fakeWidth(1568);
  show();
  await screen.findByRole('table', { name: '마일스톤 표' });
  expect(colNames()).toHaveLength(11);
  expect(screen.getByRole('group', { name: '마일스톤 도구' })).toHaveTextContent(DEADLINE_NOTE);
  width.resize(1000);
  expect(colNames()).toEqual(['상태', '마일스톤', '기한 종류', '실적·예측', '기한', '차이', 'Plan', '차이', '크리티컬']);
  expect(screen.getByRole('group', { name: '마일스톤 도구' })).not.toHaveTextContent(DEADLINE_NOTE);
  width.resize(700);
  expect(colNames()).toEqual(['상태', '마일스톤', '실적·예측', '기한', '차이', 'Plan', '차이']);
  expect(screen.getByRole('button', { name: '▲ 지연 전망 2' })).toHaveTextContent(/^▲ 2$/);
  width.resize(400);
  expect(colNames()).toEqual(['상태', '마일스톤', '차이', '차이']);
  expect(subLine(table(), '기한 3/22 · 예측 3/24')).toBeVisible();
  width.resize(300);
  expect(colNames()).toEqual(['상태', '마일스톤']);
  expect(subLine(table(), '◇ +2일 초과 · ─ +3일 지연')).toBeVisible();
  expect(screen.getByRole('searchbox', { name: '마일스톤 찾기' })).toBeVisible();
});

// Task 5: 지연 분석 판이 열리면 표는 7칸 — 묶음 머리는 남은 칸을 따른다.
// Task 6(R-19): 1,400 이상(split)의 7칸은 「기한 종류」 대신 「Plan 대비」를 남겨 두 기준이 다 남는다. 차트도 남는다.
// 400 은 이제 판이 표 자리를 대신하는 폭(replace — 설계 5-4)이라 표가 없다(아래 panel_replaces… 시험).
test('an open analysis panel keeps seven columns with both bases at 1,400 and over', async () => {
  const width = fakeWidth(1568);
  show();
  await screen.findByRole('table', { name: '마일스톤 표' });
  await userEvent.click(dataRows()[1]);
  expect(screen.getByRole('complementary', { name: '지연 분석' })).toBeVisible();
  expect(colNames()).toEqual(['상태', '마일스톤', '실적·예측', '기한', '차이', '차이', '크리티컬']);
  expect([...table().querySelectorAll('th[scope="colgroup"]')].map((h) => h.textContent)).toEqual(['◇ 기한 대비', '─ Plan 대비']);
  expect(screen.getByRole('columnheader', { name: 'Plan 대비 차이' })).toBeVisible();
  expect(document.querySelector('svg.ms-svg')).toHaveAttribute('height', '290'); // 이름표 있는 차트가 남는다
  width.resize(1400);
  expect(colNames()).toHaveLength(7);
  width.resize(400);
  expect(screen.queryByRole('table', { name: '마일스톤 표' })).toBeNull();
});

// Fix round 1(M-6): 꼴이 바뀌어도 고른 줄 · 켠 칩 · 「기한만」 · 찾기 글이 그대로다(상태는 창에 있고 꼴은 칸만 바꾼다).
// Task 6: 700 미만(400 · 300)은 판이 표 자리를 대신해 줄이 보이지 않는다 — 그 폭에서는 판 제목으로 같은 줄인지 보고,
// 다시 넓히면 그 줄이 고른 줄 그대로인지 본다.
test('a picked row and the open panel survive a shape change', async () => {
  const width = fakeWidth(1568);
  show();
  await screen.findByRole('table', { name: '마일스톤 표' });
  await userEvent.click(screen.getByRole('row', { name: /골조 완료/ }));
  for (const w of [1000, 700, 400, 300, 1568]) {
    width.resize(w);
    if (w >= 700) expect(screen.getByRole('row', { name: /골조 완료/ })).toHaveAttribute('aria-current', 'true');
    expect(screen.getByRole('complementary', { name: '지연 분석' })).toHaveTextContent('지연 분석 — 골조 완료');
  }
});

// Task 6(설계 5-5 · Review Focus 5): 차트에서 고르면 접힌 묶음을 펼치고 표 몸통 상자만 스크롤한다 — scrollIntoView(보드까지
// 움직일 수 있다)는 부르지 않는다.
test('pick_scrolls_only_the_table_box', async () => {
  const keep = Element.prototype.scrollIntoView;
  Element.prototype.scrollIntoView = vi.fn();
  try {
    stubBoard(MANY);
    show();
    await screen.findByRole('table', { name: '마일스톤 표' });
    expect(within(table()).getByRole('button', { name: '토공' })).toHaveAttribute('aria-expanded', 'false');
    await userEvent.click(document.querySelector('svg [data-ms="K01"]')!);
    expect(within(table()).getByRole('button', { name: '토공' })).toHaveAttribute('aria-expanded', 'true');
    expect(dataRows().find((r) => r.hasAttribute('aria-current'))).toHaveAttribute('data-row', 'K01');
    expect(Element.prototype.scrollIntoView).not.toHaveBeenCalled();
  } finally {
    Element.prototype.scrollIntoView = keep;
  }
});

// Task 6(설계 5-4): 700 미만은 판이 표 자리를 대신한다(도구 줄 아래 전체) — 띠와 범례는 접는다. 판 머리의 단추
// 「표로 돌아가기」(×)로 표가 돌아오고 초점은 그 줄로. 열면 초점은 판으로.
test('panel_replaces_the_table_below_700', async () => {
  fakeWidth(640);
  show();
  await screen.findByRole('table', { name: '마일스톤 표' });
  expect(document.querySelector('svg.ms-svg')).toHaveAttribute('height', '54');
  await userEvent.click(screen.getByRole('row', { name: /골조 완료/ }));
  const panel = screen.getByRole('complementary', { name: '지연 분석' });
  expect(screen.queryByRole('table', { name: '마일스톤 표' })).toBeNull();
  expect(panel).toHaveFocus();
  expect(document.querySelector('svg.ms-svg')).toBeNull();
  expect(document.querySelector('.ms-legend')).toBeNull();
  expect(screen.getByRole('searchbox', { name: '마일스톤 찾기' })).toBeVisible(); // 도구 줄은 남는다
  await userEvent.click(within(panel).getByRole('button', { name: '표로 돌아가기' }));
  expect(screen.queryByRole('complementary', { name: '지연 분석' })).toBeNull();
  expect(screen.getByRole('table', { name: '마일스톤 표' })).toBeVisible();
  expect(screen.getByRole('row', { name: /골조 완료/ })).toHaveFocus();
  expect(document.querySelector('svg.ms-svg')).toHaveAttribute('height', '54');
});

// Task 6(R-14 · preflight 9): 700 ~ 1,399 는 표 옆 — 표는 2칸(상태 · 마일스톤, 이름 칸 둘째 줄에 두 기준). 다 꼴(800)은 띠와
// 범례를 접고, 나 꼴(900)은 이름표 있는 차트가 남는다.
test('side panel at 800 keeps a two-column table and hides the band at 다', async () => {
  const width = fakeWidth(800);
  show();
  await screen.findByRole('table', { name: '마일스톤 표' });
  expect(document.querySelector('svg.ms-svg')).toHaveAttribute('height', '54');
  expect(screen.getByText('◇ 기한 ◆ 예측 ━ 기한 초과 ┅ 여유')).toBeVisible();
  await userEvent.click(screen.getByRole('row', { name: /골조 완료/ }));
  expect(screen.getByRole('complementary', { name: '지연 분석' })).toBeVisible();
  expect(colNames()).toEqual(['상태', '마일스톤']);
  expect(subLine(screen.getByRole('row', { name: /골조 완료/ }), '◇ +2일 초과 · ─ +3일 지연')).toBeVisible();
  expect(document.querySelector('svg.ms-svg')).toBeNull();
  expect(document.querySelector('.ms-legend')).toBeNull();
  width.resize(900);
  expect(colNames()).toEqual(['상태', '마일스톤']);
  expect(document.querySelector('svg.ms-svg')).toHaveAttribute('height', '290');
  expect(document.querySelector('.ms-legend')).not.toBeNull();
});

// Task 6(설계 5-2): 다 · 라 꼴은 띠 + 「마일스톤 차트」 · 「◆를 누르면 지연 분석」, 범례는 짧은 꼴. 한 문장은 줄바꿈(말줄임 대신).
test('다 and 라 draw the band with its hint and the short legend', async () => {
  const width = fakeWidth(800);
  show();
  await screen.findByRole('table', { name: '마일스톤 표' });
  for (const w of [800, 400]) {
    width.resize(w);
    expect(screen.getByRole('heading', { name: '마일스톤 차트' })).toBeVisible();
    expect(screen.getByText('◆를 누르면 지연 분석')).toBeVisible();
    expect(screen.queryByRole('group', { name: '차트 기간' })).toBeNull();
    expect(document.querySelector('svg.ms-svg')).toHaveAttribute('aria-label', '마일스톤 차트');
    expect(document.querySelectorAll('svg [data-ms]')).toHaveLength(3);
    expect(sentence()).toHaveClass('is-wrap');
  }
  await userEvent.click(document.querySelector('svg [data-ms="M3"]')!);
  expect(screen.getByRole('complementary', { name: '지연 분석' })).toHaveTextContent('여유 부족 분석 — 준공');
});

test('마 has no chart and no legend, only the sentence', async () => {
  fakeWidth(300);
  show();
  await screen.findByRole('table', { name: '마일스톤 표' });
  expect(document.querySelector('svg.ms-svg')).toBeNull();
  expect(screen.queryByRole('heading', { name: /마일스톤 차트/ })).toBeNull();
  expect(document.querySelector('.ms-legend')).toBeNull();
  expect(sentence()).toHaveTextContent('남은 기한 마일스톤 2개 중 1개 기한 내 전망');
});

// Task 6: 판은 Escape 로 닫히고 초점은 그 줄로 돌아간다(옆 판 · 나란히 모두). 판을 여닫아도 칩 · 찾기 글은 그대로.
test('Escape closes the panel and gives focus back to the row', async () => {
  for (const w of [1568, 900]) {
    fakeWidth(w);
    const { unmount } = show();
    await screen.findByRole('table', { name: '마일스톤 표' });
    await userEvent.type(screen.getByRole('searchbox', { name: '마일스톤 찾기' }), '완료');
    await userEvent.click(screen.getByRole('row', { name: /골조 완료/ }));
    expect(screen.getByRole('complementary', { name: '지연 분석' })).toHaveFocus();
    await userEvent.keyboard('{Escape}');
    expect(screen.queryByRole('complementary', { name: '지연 분석' })).toBeNull();
    expect(screen.getByRole('row', { name: /골조 완료/ })).toHaveFocus();
    expect(screen.getByRole('searchbox', { name: '마일스톤 찾기' })).toHaveValue('완료');
    unmount();
  }
});

// Task 7 fix round 3(R-34): 라 · 마 꼴은 칩 대신 「거르기」 고르개 — 300(마)에서는 고르개의 지금 값으로 본다.
test('the chip, the scope and the search text survive a shape change', async () => {
  const width = fakeWidth(1568);
  show();
  await screen.findByRole('table', { name: '마일스톤 표' });
  await userEvent.click(screen.getByRole('button', { name: '▲ 지연 전망 2' }));
  await userEvent.click(screen.getByRole('button', { name: '기한 있는 것만' }));
  await userEvent.type(screen.getByRole('searchbox', { name: '마일스톤 찾기' }), '골조');
  expect(names()).toEqual(['골조 완료']);
  for (const w of [700, 300, 1000]) {
    width.resize(w);
    if (w === 300) {
      const pick = screen.getByRole('combobox', { name: '거르기' });
      expect(pick).toHaveValue('f:late');
      expect(within(pick).getByRole('option', { selected: true })).toHaveTextContent('▲ 지연 전망 1 · 기한만');
    } else {
      expect(screen.getByRole('button', { name: '▲ 지연 전망 1' })).toHaveAttribute('aria-pressed', 'true');
      expect(within(screen.getByRole('group', { name: '기한 종류로 거르기' })).getAllByRole('button')[0]).toHaveAttribute('aria-pressed', 'true');
    }
    expect(screen.getByRole('searchbox', { name: '마일스톤 찾기' })).toHaveValue('골조');
    expect(dataRows()).toHaveLength(1);
    expect(dataRows()[0]).toHaveTextContent('골조 완료');
  }
});

test('MANY at 라 keeps grouping, search and risky groups open in the widget', async () => {
  fakeWidth(420);
  stubBoard(MANY);
  show();
  await screen.findByRole('table', { name: '마일스톤 표' });
  expect(colNames()).toHaveLength(4);
  const expanded = (name: string) => within(table()).getByRole('button', { name }).getAttribute('aria-expanded');
  expect([expanded('골조'), expanded('외장'), expanded('토공')]).toEqual(['true', 'true', 'false']);
  await userEvent.type(screen.getByRole('searchbox', { name: '마일스톤 찾기' }), '지하');
  expect(names().every((n) => n?.startsWith('지하'))).toBe(true);
  expect(names()).toHaveLength(4);
});

test('head, chips, scope and chart use the practice words', async () => {
  show();
  await screen.findByRole('table', { name: '마일스톤 표' });
  expect(screen.getByRole('group', { name: '마일스톤 도구' })).toHaveTextContent('마일스톤 추적');
  expect(screen.getByRole('button', { name: '▲ 지연 전망 2' })).toBeVisible();
  expect(screen.getByRole('button', { name: '◐ 여유 부족 1' })).toBeVisible();
  expect(within(screen.getByRole('group', { name: '기한 종류로 거르기' })).getByRole('button', { name: '기한 있는 것만' })).toBeVisible();
  expect(screen.getByRole('group', { name: '차트 기간' })).toBeVisible();
  const chart = document.querySelector<HTMLElement>('svg.ms-svg')!;
  expect(chart).toHaveAttribute('aria-label', '마일스톤 차트');
  expect(within(chart).getByText('Data Date 3/3')).toBeInTheDocument();
  // Task 5: 가 꼴 11칸 · 묶음 머리 둘(용어 표 8 · 9 · 19).
  expect(colNames()).toEqual(['상태', '마일스톤', '기한 종류', '실적·예측', '기한', '차이', 'Plan', '차이', '잔여일', '크리티컬', '사유']);
  expect([...table().querySelectorAll('th[scope="colgroup"]')].map((h) => h.textContent)).toEqual(['◇ 기한 대비', '─ Plan 대비']);
});

// Task 6 fix round 1(I-1): 좁은 꼴일수록 차트가 낮아(차트 → 띠 → 없음) 꼴 경계에서 「넓은 꼴 → 높아져 스크롤 막대 →
// 잰 폭 −막대 → 좁은 꼴 → 낮아져 막대 사라짐 → 넓은 꼴 …」로 꼴이 끝없이 오갈 수 있었다. jsdom 은 배치를 하지 않아 그 되먹임을
// 본뜬다: 스크롤 상자(.ms-cards)가 막대 자리를 늘 비워 두지 않으면(scrollbar-gutter: stable) 내용이 높을 때(이름표 차트) 잰 폭이
// 막대만큼 준다. 막대 자리를 비워 두면 잰 폭은 내용 높이와 상관없이 늘 같다 — 꼴이 한 번 정해지면 그대로다.
test('a scrollbar at a shape boundary does not make the shape flip back and forth', async () => {
  const reserved = /\.ms-cards\s*\{[^}]*scrollbar-gutter:\s*stable/.test(tabCss);
  const BAR = 15;
  for (const outer of [870, 370]) {
    const width = fakeWidth(outer - BAR);
    const { unmount } = show();
    await screen.findByRole('table', { name: '마일스톤 표' });
    const seen: number[] = [];
    for (let i = 0; i < 6; i++) {
      const tall = document.querySelector('svg.ms-svg') !== null && document.querySelector('svg.ms-svg')!.getAttribute('height') !== '54';
      const band = document.querySelector('svg.ms-svg')?.getAttribute('height') === '54';
      // 860 경계: 이름표 차트면 높다 · 360 경계: 띠가 있으면 높다(마 꼴은 차트가 없다)
      const high = outer > 600 ? tall : band;
      width.resize(outer - (reserved || high ? BAR : 0));
      seen.push(colNames().length);
    }
    expect([outer, new Set(seen).size]).toEqual([outer, 1]);
    // 재는 자리(.ms-split)는 막대 자리를 비워 둔 스크롤 상자 바로 안에 있다
    expect(document.querySelector('.ms-cards > .ms-split')).not.toBeNull();
    unmount();
  }
});

// Task 6 fix round 1(M-1): 판으로 · 줄로 초점을 옮길 때 바깥 상자(Task 7 뒤 보드)가 움직이지 않게 preventScroll.
// 줄을 다시 보이게 하는 것은 표 몸통 상자만 옮기는 scrollRowIntoBox 로.
test('moving focus to the panel and back never scrolls the outer box', async () => {
  fakeWidth(640);
  const calls: [string, unknown][] = [];
  const focus = HTMLElement.prototype.focus;
  vi.spyOn(HTMLElement.prototype, 'focus').mockImplementation(function (this: HTMLElement, opts?: FocusOptions) {
    calls.push([this.tagName, opts]);
    focus.call(this, opts);
  });
  const rect = (top: number, height: number) => ({ top, bottom: top + height, left: 0, right: 0, width: 0, height, x: 0, y: top, toJSON: () => ({}) });
  vi.spyOn(HTMLElement.prototype, 'getBoundingClientRect').mockImplementation(function (this: HTMLElement) {
    if (this.classList.contains('ms-table-box')) return rect(100, 200);
    return this.dataset.row === 'M2' ? rect(400, 36) : rect(0, 0);
  });
  vi.spyOn(HTMLElement.prototype, 'clientHeight', 'get').mockImplementation(function (this: HTMLElement) {
    return this.classList.contains('ms-table-box') ? 200 : 0;
  });
  try {
    show();
    await screen.findByRole('table', { name: '마일스톤 표' });
    fireEvent.click(screen.getByRole('row', { name: /골조 완료/ }));
    fireEvent.click(within(screen.getByRole('complementary', { name: '지연 분석' })).getByRole('button', { name: '표로 돌아가기' }));
    expect(screen.getByRole('row', { name: /골조 완료/ })).toHaveFocus();
    expect(calls).toEqual([['ASIDE', { preventScroll: true }], ['TR', { preventScroll: true }]]);
    expect(table().closest<HTMLElement>('.ms-table-box')!.scrollTop).toBe(436 - 300); // 돌아온 줄이 표 몸통 안에 보인다
  } finally {
    vi.restoreAllMocks();
  }
});

// Task 6 fix round 1(M-7): 판이 열린 채 표 옆(side)에서 표 자리(replace)로 바뀌면 판이 다른 자리에 다시 그려진다 —
// 초점이 판에 남아야 한다(usePanelFocus 의 replaced 의존값). 되돌아가도 같다.
test('focus stays in the panel when it moves between beside the table and in its place', async () => {
  const width = fakeWidth(900);
  show();
  await screen.findByRole('table', { name: '마일스톤 표' });
  await userEvent.click(screen.getByRole('row', { name: /골조 완료/ }));
  expect(screen.getByRole('complementary', { name: '지연 분석' })).toHaveFocus();
  width.resize(640);
  expect(screen.queryByRole('table', { name: '마일스톤 표' })).toBeNull();
  expect(screen.getByRole('complementary', { name: '지연 분석' })).toHaveFocus();
  width.resize(900);
  expect(screen.getByRole('complementary', { name: '지연 분석' })).toHaveFocus();
});

// Task 6 fix round 1(M-6): 다~마 꼴의 한 문장은 두 줄까지(설계 5-2) — 넘치면 줄임, 전체 글은 title.
// Task 7(R-21 · task-6 재검토 M-6): 머리는 한 줄(말줄임) + detail 두 줄까지로 조였다.
// 사진 r2(R-41): 결론(머리)이 말줄임으로 잘리면 안 된다 — 머리도 두 줄까지 띄어쓰기에서 접고(keep-all), 그 뒤에 넘치면 말줄임 + title.
test('the sentence wraps its head and its detail to two lines each in narrow shapes, the whole text in title', async () => {
  fakeWidth(300);
  show();
  await screen.findByRole('table', { name: '마일스톤 표' });
  const status = sentence();
  expect(status).toHaveClass('is-wrap');
  expect(within(status).getByText(M.summary.headline)).toHaveAttribute('title', M.summary.headline);
  expect(within(status).getByText(M.summary.detail!)).toHaveAttribute('title', M.summary.detail);
  const head = /\.ms-sum\.is-wrap \.ms-sum-head\s*\{([^}]*)\}/.exec(tabCss)?.[1] ?? '';
  expect(head).toMatch(/white-space:\s*normal/);
  expect(head).toMatch(/word-break:\s*keep-all/);
  expect(head).toMatch(/-webkit-line-clamp:\s*2[^}]*line-clamp:\s*2/);
  expect(head).not.toMatch(/nowrap/);
  // 사진 r3: 접힌 두 줄의 줄 높이가 글꼴과 같아(18/18) 거의 닿았다 — 위젯의 다른 여러 줄 글(지연 분석 본문 .ms-why)과 같은 1.5.
  // 머리가 한 줄을 다 차지해 사이 띄움(.ms-gap)이 셋째 줄로 밀리며 줄 사이 6px 를 더 먹었다 — 접는 꼴에서는 띄움을 두지 않는다.
  expect(head).toMatch(/line-height:\s*1\.5/);
  expect(/\.ms-why\s*\{[^}]*line-height:\s*1\.5/.test(whyCss)).toBe(true);
  expect(tabCss).toMatch(/\.ms-sum\.is-wrap \.ms-gap\s*\{[^}]*display:\s*none/);
  expect(tabCss).toMatch(/\.ms-sum\.is-wrap \.ms-sum-detail\s*\{[^}]*-webkit-line-clamp:\s*2[^}]*line-clamp:\s*2/);
});

// Task 7(설계 5-3): 「전체」가 아닌 너비는 440px 고정(표 몸통만 스크롤). 「전체」는 보드의 보이는 높이(위아래 여백 24 를 뺀 것)를
// 채우되 최소 560 — 높이를 바닥값(min-height)으로 주어 차트가 높아 표 몸통이 240 아래로 줄면 카드가 그만큼 커진다(보드가 스크롤).
test('height is 440 unless full width; full fills the board with a floor of 560', async () => {
  saveLayout(HALF);
  const first = show();
  await screen.findByRole('table', { name: '마일스톤 표' });
  expect([widget().style.height, widget().style.minHeight]).toEqual(['440px', '']);
  await userEvent.click(screen.getByRole('button', { name: '배치 편집' }));
  await userEvent.click(within(screen.getByRole('group', { name: '마일스톤 너비' })).getByRole('button', { name: '1/4' }));
  expect([widget().style.height, widget().style.minHeight]).toEqual(['440px', '']);
  await userEvent.click(within(screen.getByRole('group', { name: '마일스톤 너비' })).getByRole('button', { name: '전체' }));
  expect([widget().style.height, widget().style.minHeight]).toEqual(['', '776px']); // 시험 환경의 보드 높이 800 − 24
  first.unmount();

  const width = fakeWidth(1568);
  let board = 0; // 0 은 숨은 보드 — 재지 않고 처음 값(800)을 둔다
  vi.spyOn(HTMLElement.prototype, 'clientHeight', 'get').mockImplementation(function (this: HTMLElement) {
    return this.classList.contains('pg-scroll') ? board : 0;
  });
  show();
  await screen.findByRole('table', { name: '마일스톤 표' });
  expect(widget().style.minHeight).toBe('776px'); // 저장된 배치(위에서 「전체」로 바꿈)를 그대로 읽는다
  board = 500;
  width.resize(1568); // 보드를 다시 잰다
  expect(widget().style.minHeight).toBe('560px');
  board = 1000;
  width.resize(1568);
  expect(widget().style.minHeight).toBe('976px');
});

// Task 7(설계 5-3): 「지연 분석」을 열고 닫아도 위젯 높이는 그대로 — 보드가 출렁이지 않는다.
test('opening and closing 지연 분석 does not change the card height', async () => {
  for (const w of [1568, 900, 640]) {
    fakeWidth(w);
    const { unmount } = show();
    await screen.findByRole('table', { name: '마일스톤 표' });
    const size = () => [widget().style.height, widget().style.minHeight, widget().className];
    const before = size();
    await userEvent.click(screen.getByRole('row', { name: /골조 완료/ }));
    expect(screen.getByRole('complementary', { name: '지연 분석' })).toBeVisible();
    expect(size()).toEqual(before);
    await userEvent.keyboard('{Escape}');
    expect(size()).toEqual(before);
    unmount();
  }
});

// Task 7(설계 5-6): 편집 모드 — 다른 위젯과 같은 막대에 이 위젯만 안내 한 줄. 본문은 평소처럼 보인다(알림 띠 · 「새」 표시 없음).
test('the edit bar shows the chart hint for this widget only', async () => {
  const { container } = show();
  await screen.findByRole('table', { name: '마일스톤 표' });
  await userEvent.click(screen.getByRole('button', { name: '배치 편집' }));
  const bar = (id: string) => container.querySelector<HTMLElement>(`[data-widget-id="${id}"] .pg-widget-bar`)!;
  expect(bar('milestone')).toHaveTextContent('차트: 「전체」면 이름표 · 넓으면 띠 · 좁으면 없음');
  for (const id of ['kpi', 'scurve', 'wbs', 'spi', 'delay', 'lookahead']) expect(bar(id)).not.toHaveTextContent('차트:');
  expect(screen.getAllByText('차트: 「전체」면 이름표 · 넓으면 띠 · 좁으면 없음')).toHaveLength(1);
  expect(screen.getByRole('table', { name: '마일스톤 표' })).toBeVisible();
  expect(within(widget()).queryByText(/새|위젯이 바뀌었습니다/)).toBeNull();
});

// Task 7(R-22): 꼴을 정하는 폭은 .ms-split 에서 잰다. 그 바깥의 세로 스크롤 상자 둘 — 위젯 몸통(.ms-cards)과 공정률 보드(.pg-scroll) —
// 모두 막대 자리를 늘 비워 두어, 어느 막대가 서고 사라져도(내용 높이에 따라) 잰 폭이 바뀌지 않는다. 창 몸통(.os-win-body)은 보드가
// min-height 0 의 스크롤 상자라 위젯 내용 높이가 닿지 않는다(보고서).
test('no scrolling ancestor of the measured box can change its width with content height', async () => {
  show();
  await screen.findByRole('table', { name: '마일스톤 표' });
  const split = document.querySelector<HTMLElement>('.ms-split')!;
  expect(split.parentElement).toHaveClass('ms-cards');
  expect(split.closest('.pg-scroll')).not.toBeNull();
  expect(tabCss).toMatch(/\.ms-cards\s*\{[^}]*scrollbar-gutter:\s*stable/);
  expect(boardCss).toMatch(/\.pg-scroll\s*\{[^}]*scrollbar-gutter:\s*stable both-edges/); // R-37: 좌우 여백이 같게
});

// Task 7(R-22): 가장 좁은 자리 — 1/4 너비가 1/4 로 남는 가장 좁은 보드(1,181)에서 표 자리는 약 241px(카드 테두리 2 · 몸통 여백 28 ·
// 막대 자리 15 를 뺀 값, 덮개형 막대면 약 256). 시험은 그보다 좁은 209px 로 본다. 마 꼴 2칸 · 이름 칸 둘째 줄에 두 기준 · 찾기 칸 ·
// 머리의 [내보내기…](머리가 줄을 바꾼다)가 남는다. 잰 폭은 200 아래로 잡지 않는다.
test('the narrowest slot draws 마 with both bases, the search box and the export button', async () => {
  saveLayout([{ id: 'milestone', span: 3, visible: true }]);
  fakeWidth(209);
  show();
  await screen.findByRole('table', { name: '마일스톤 표' });
  expect(colNames()).toEqual(['상태', '마일스톤']);
  expect(subLine(table(), '◇ +2일 초과 · ─ +3일 지연')).toBeVisible();
  expect(screen.getByRole('searchbox', { name: '마일스톤 찾기' })).toBeVisible();
  expect(within(screen.getByRole('group', { name: '마일스톤 도구' })).getByRole('button', { name: '내보내기…' })).toBeEnabled();
  expect(document.querySelector('svg.ms-svg')).toBeNull();
  expect(tabCss).toMatch(/\.ms-head\s*\{[^}]*flex-wrap:\s*wrap/);
});


// Task 7 fix round 1(R-24 · 검토 C-1): 「전체」가 아닌 너비(440 카드)는 꼴이 가 · 나여도 차트를 띠로 그린다(시안 B 「1/2: 띠 + 표」).
// 몸통(.ms-cards)은 스크롤하지 않고 표 카드가 남는 높이를 받아 표 몸통만 스크롤한다 — 표 카드의 240 바닥은 「전체」에만.
test('at half width a wide shape draws the band and the table sits in the card', async () => {
  saveLayout(HALF);
  fakeWidth(1000);
  show();
  await screen.findByRole('table', { name: '마일스톤 표' });
  expect(widget()).not.toHaveClass('is-full');
  expect(colNames()).toEqual(['상태', '마일스톤', '기한 종류', '실적·예측', '기한', '차이', 'Plan', '차이', '크리티컬']); // 나 꼴 칸
  expect(document.querySelector('svg.ms-svg')).toHaveAttribute('height', '54');
  // Task 7 fix round 3(R-33): 440 카드의 띠는 제목 줄이 없다(이름은 접근 이름으로만) · 범례는 띠와 같은 줄 오른쪽(한 문장 줄에서 뺀다).
  expect(screen.queryByRole('heading', { name: /마일스톤 차트/ })).toBeNull();
  const band = screen.getByRole('region', { name: '마일스톤 차트' });
  expect(band).toHaveAttribute('title', '◆를 누르면 지연 분석');
  expect(within(band).getByText('◇ 기한 ◆ 예측 ━ 기한 초과 ┅ 여유')).toBeVisible(); // 짧은 범례
  expect(sentence().querySelector('.ms-legend')).toBeNull();
  expect(screen.queryByRole('group', { name: '차트 기간' })).toBeNull();
  expect(within(widget()).getByRole('table', { name: '마일스톤 표' })).toBeVisible();
  expect(tabCss).toMatch(/\.msw-card:not\(\.is-full\) \.ms-cards\s*\{[^}]*overflow-y:\s*hidden/);
  expect(tabCss).toMatch(/\n\.ms-table-card\s*\{[^}]*flex:\s*1 1 0;[^}]*min-height:\s*0/);
  expect(tabCss).not.toMatch(/\n\.ms-table-card\s*\{[^}]*240px/);
});

// Task 7 fix round 1(R-24 · 설계 5-5): 440 카드에서 띠의 ◆ 를 누르면 그 줄을 고르고(접힌 묶음은 펼친다) 표 몸통 상자 안에서만
// 보이게 옮긴다 — 표 몸통이 카드 안에 있으니 고른 줄이 보인다. scrollIntoView(보드까지 움직임)는 부르지 않는다.
test('a mark in the band picks the row and scrolls it into view inside the table body', async () => {
  saveLayout(HALF);
  stubBoard(MANY);
  fakeWidth(1000);
  const keep = Element.prototype.scrollIntoView;
  Element.prototype.scrollIntoView = vi.fn();
  const rect = (top: number, height: number) => ({ top, bottom: top + height, left: 0, right: 0, width: 0, height, x: 0, y: top, toJSON: () => ({}) });
  vi.spyOn(HTMLElement.prototype, 'getBoundingClientRect').mockImplementation(function (this: HTMLElement) {
    if (this.classList.contains('ms-table-box')) return rect(100, 200);
    return this.dataset.row === 'K01' ? rect(400, 30) : rect(0, 0);
  });
  vi.spyOn(HTMLElement.prototype, 'clientHeight', 'get').mockImplementation(function (this: HTMLElement) {
    return this.classList.contains('ms-table-box') ? 200 : 0;
  });
  try {
    show();
    await screen.findByRole('table', { name: '마일스톤 표' });
    expect(document.querySelector('svg.ms-svg')).toHaveAttribute('height', '54');
    expect(within(table()).getByRole('button', { name: '토공' })).toHaveAttribute('aria-expanded', 'false');
    fireEvent.click(document.querySelector('svg [data-ms="K01"]')!);
    expect(within(table()).getByRole('button', { name: '토공' })).toHaveAttribute('aria-expanded', 'true');
    expect(dataRows().find((r) => r.hasAttribute('aria-current'))).toHaveAttribute('data-row', 'K01');
    expect(table().closest<HTMLElement>('.ms-table-box')!.scrollTop).toBe(430 - 300); // 줄 아랫끝을 표 몸통 아랫끝에
    expect(Element.prototype.scrollIntoView).not.toHaveBeenCalled();
  } finally {
    Element.prototype.scrollIntoView = keep;
  }
});

// Task 7 fix round 1(R-24): 「전체」 너비는 옛 창과 같은 화면 — 가 · 나 꼴은 이름표 차트와 기간 전환, 표 카드의 240 바닥이 남는다.
test('at full width the labelled chart and the 240px table floor remain', async () => {
  fakeWidth(1000);
  show();
  await screen.findByRole('table', { name: '마일스톤 표' });
  expect(widget()).toHaveClass('is-full');
  expect(document.querySelector('svg.ms-svg')).toHaveAttribute('height', '290');
  expect(screen.getByRole('group', { name: '차트 기간' })).toBeVisible();
  expect(tabCss).toMatch(/\.msw-card\.is-full \.ms-table-card\s*\{[^}]*flex:\s*1 0 240px;[^}]*min-height:\s*240px/);
  expect(tabCss).not.toMatch(/\.msw-card\.is-full \.ms-cards\s*\{[^}]*overflow-y:\s*hidden/);
});

// Task 7 fix round 1(R-25): 높이는 고른 너비(span)로 정한다 — 그려진 폭이 아니라. 보드가 좁아(≤760) 어느 너비든 한 줄에 하나씩
// 놓여 같은 폭으로 그려져도 「전체」를 고른 위젯만 560 바닥(여기서는 보드 800 − 24), 그 밖은 440 · 띠.
test('the height follows the chosen width even when the board stacks widgets one per row', async () => {
  const cases = [
    [3, '440px', '', false],
    [6, '440px', '', false],
    [8, '440px', '', false],
    [12, '', '776px', true],
  ] as const;
  for (const [span, height, minHeight, full] of cases) {
    saveLayout([{ id: 'milestone', span, visible: true }]);
    fakeWidth(700); // 좁은 보드에서 한 줄 전체로 그려진 폭 — 어느 span 이든 같다
    const { unmount } = show();
    await screen.findByRole('table', { name: '마일스톤 표' });
    expect([span, widget().style.height, widget().style.minHeight, widget().classList.contains('is-full')]).toEqual([span, height, minHeight, full]);
    unmount();
  }
});

// Task 7 fix round 2(R-28 · 재검토 I-A): 440 카드의 다 · 라 · 마 꼴은 차트 없이 — 띠(≈102px)가 표 몸통 자리를 먹어 라 꼴에서 표가
// 0~1줄이 되었다. 범례도 없다. 「전체」에서는 다 · 라가 띠 그대로.
test('at half width the narrow shapes draw no chart, so the table keeps the room', async () => {
  saveLayout(HALF);
  const width = fakeWidth(700);
  show();
  for (const w of [700, 400, 300]) {
    width.resize(w);
    await screen.findByRole('table', { name: '마일스톤 표' });
    expect([w, document.querySelector('svg.ms-svg')]).toEqual([w, null]);
    expect(screen.queryByRole('heading', { name: /마일스톤 차트/ })).toBeNull();
    expect(widget().querySelector('.ms-legend')).toBeNull();
  }
  width.resize(1000);
  expect(document.querySelector('svg.ms-svg')).toHaveAttribute('height', '54'); // 나 꼴은 띠
});

test('at full width 다 and 라 keep the band', async () => {
  const width = fakeWidth(700);
  show();
  for (const w of [700, 400]) {
    width.resize(w);
    await screen.findByRole('table', { name: '마일스톤 표' });
    expect([w, document.querySelector('svg.ms-svg')?.getAttribute('height')]).toEqual([w, '54']);
  }
});

// Task 7 fix round 2(재검토 m-1): 440 카드에서 판이 표 옆(side)에 열리면 띠와 범례를 접어 판에 높이를 준다 — 닫으면 돌아온다.
test('in a 440 card the side panel folds the band and its legend', async () => {
  saveLayout(HALF);
  fakeWidth(1000);
  show();
  await screen.findByRole('table', { name: '마일스톤 표' });
  expect(document.querySelector('svg.ms-svg')).toHaveAttribute('height', '54');
  await userEvent.click(within(table()).getByRole('row', { name: /골조 완료/ }));
  expect(screen.getByRole('complementary', { name: '지연 분석' })).toBeVisible();
  expect(colNames()).toEqual(['상태', '마일스톤']); // side
  expect(document.querySelector('svg.ms-svg')).toBeNull();
  expect(widget().querySelector('.ms-legend')).toBeNull();
  await userEvent.keyboard('{Escape}');
  expect(document.querySelector('svg.ms-svg')).toHaveAttribute('height', '54');
  expect(widget().querySelector('.ms-legend')).not.toBeNull();
});

// Task 7 fix round 2(재검토 m-4): 440 카드의 몸통(.ms-cards)과 표 카드는 overflow hidden 이어도 스크롤 상자라, 브라우저가 초점 받은
// 줄을 보이려 그것들을 움직일 수 있다(되돌릴 막대가 없다). 움직이면 곧 맨 위로 되돌리고 그 줄은 표 몸통 상자 안에서만 보이게 한다.
test('a focused row never leaves the widget body scrolled; only the table body moves', async () => {
  saveLayout(HALF);
  fakeWidth(400);
  const rect = (top: number, height: number) => ({ top, bottom: top + height, left: 0, right: 0, width: 0, height, x: 0, y: top, toJSON: () => ({}) });
  vi.spyOn(HTMLElement.prototype, 'getBoundingClientRect').mockImplementation(function (this: HTMLElement) {
    if (this.classList.contains('ms-table-box')) return rect(100, 60);
    // 줄은 표 몸통이 스크롤한 만큼 위로 간다
    return this.dataset.row === 'M3' ? rect(200 - document.querySelector<HTMLElement>('.ms-table-box')!.scrollTop, 40) : rect(0, 0);
  });
  vi.spyOn(HTMLElement.prototype, 'clientHeight', 'get').mockImplementation(function (this: HTMLElement) {
    return this.classList.contains('ms-table-box') ? 60 : 0;
  });
  show();
  await screen.findByRole('table', { name: '마일스톤 표' });
  const row = within(table()).getByRole('row', { name: /준공/ });
  const body = widget().querySelector<HTMLElement>('.ms-cards')!;
  const card = widget().querySelector<HTMLElement>('.ms-table-card')!;
  row.focus({ preventScroll: true });
  // 브라우저가 초점 줄을 보이려 바깥 상자 둘을 움직인 것처럼
  body.scrollTop = 80;
  card.scrollTop = 30;
  fireEvent.scroll(card);
  fireEvent.scroll(body);
  expect([body.scrollTop, card.scrollTop]).toEqual([0, 0]);
  expect(table().closest<HTMLElement>('.ms-table-box')!.scrollTop).toBe(240 - 160); // 줄 아랫끝을 표 몸통 아랫끝에
});

// Task 7 fix round 2(R-27 · 재검토 X-1): 공정률 카드의 표 규칙(table-layout: fixed · 줄 높이 · 첫 칸 줄바꿈)이 위젯 안의 마일스톤 표에
// 닿으면 이름 칸이 표 폭을 다 가져 수 칸이 사라진다(R-20). jsdom 은 계산된 스타일을 만들지 않으므로, 보드 CSS · 위젯 CSS 의 규칙을
// 읽어 실제로 그린 마일스톤 표 · 머리 칸 · 첫 칸에 맞는 선택자가 있는지 element.matches 로 본다. 다른 위젯(WBS)의 표는 그대로 맞는다.
test('no progress board rule reaches the milestone table, and no fixed table layout either', async () => {
  const rules = (css: string) =>
    [...css.replace(/\/\*[\s\S]*?\*\//g, '').matchAll(/([^{}]+)\{([^{}]*)\}/g)].map(([, sel, body]) => ({
      sels: sel.split(',').map((x) => x.trim()).filter(Boolean),
      body,
    }));
  saveLayout(HALF);
  const { container } = show();
  await screen.findByRole('table', { name: '마일스톤 표' });
  const ms = table();
  const targets = [ms, ms.querySelector('th')!, ms.querySelector('tr[data-row] td')!, ms.querySelector('tr[data-row] td:first-child')!];
  const hits = (css: string, only?: RegExp) =>
    rules(css).flatMap((r) => (only && !only.test(r.body) ? [] : r.sels.filter((sel) => targets.some((t) => t.matches(sel)))));
  expect(hits(boardCss)).toEqual([]);
  expect(hits(tabCss, /table-layout:\s*fixed/)).toEqual([]);
  // 다른 위젯의 표는 공정률 카드 규칙을 그대로 받는다
  const wbs = within(container.querySelector<HTMLElement>('[data-widget-id="wbs"]')!).getByRole('table');
  expect(rules(boardCss).some((r) => /table-layout:\s*fixed/.test(r.body) && r.sels.some((sel) => wbs.matches(sel)))).toBe(true);
});

// Task 7 fix round 3(R-35): 440 카드에서 판이 표 자리를 대신하면(replace) 한 문장 줄과 도구 줄을 감춰 판이 몸통을 다 쓴다 —
// 닫으면 돌아온다. 「전체」 너비의 replace 는 그대로 둘 다 보인다.
test('in a 440 card the replacing panel hides the sentence and the toolbar while it is open', async () => {
  for (const [layout, hides] of [[HALF, true], [[{ id: 'milestone', span: 12, visible: true }], false]] as const) {
    saveLayout([...layout]);
    fakeWidth(640);
    const { unmount } = show();
    await screen.findByRole('table', { name: '마일스톤 표' });
    expect(sentence()).toBeVisible();
    await userEvent.click(within(table()).getByRole('row', { name: /골조 완료/ }));
    const panel = screen.getByRole('complementary', { name: '지연 분석' });
    expect([hides, within(widget()).queryByRole('status') === null]).toEqual([hides, hides]);
    expect(screen.queryByRole('searchbox', { name: '마일스톤 찾기' }) === null).toBe(hides);
    expect(panel).toHaveFocus();
    await userEvent.click(within(panel).getByRole('button', { name: '표로 돌아가기' }));
    expect(sentence()).toBeVisible();
    expect(screen.getByRole('searchbox', { name: '마일스톤 찾기' })).toBeVisible();
    unmount();
  }
  // 판 제목은 두 줄까지(말줄임 + title) · 다섯 값 줄은 값 사이에서 줄을 바꾼다
  expect(tabCss).toMatch(/\.ms-why-title\s*\{[^}]*-webkit-line-clamp:\s*2/);
  expect(tabCss).toMatch(/\.ms-why-facts\s*\{[^}]*flex-wrap:\s*wrap/);
});

// Task 7 fix round 3(R-34): 라 · 마 꼴의 도구 줄은 한 줄 — 상태 칩 · 기한 종류 · 모두 펼치기/접기를 「거르기」 고르개 하나로 접고 찾기 칸과
// 나란히. 찾기 칸은 어느 꼴에서도 줄어들 수 있다(min-width 0 — 카드 밖으로 잘리지 않게).
test('at 라 and 마 the filters fold into one 거르기 select beside the search box', async () => {
  saveLayout(HALF);
  stubBoard(MANY);
  const width = fakeWidth(1000);
  show();
  await screen.findByRole('table', { name: '마일스톤 표' });
  expect(screen.queryByRole('combobox', { name: '거르기' })).toBeNull(); // 나 꼴은 칩
  for (const w of [400, 300]) {
    width.resize(w);
    expect(screen.queryByRole('group', { name: '상태로 거르기' })).toBeNull();
    expect(screen.queryByRole('button', { name: '모두 펼치기' })).toBeNull();
    const pick = screen.getByRole('combobox', { name: '거르기' });
    expect(pick.closest('.ms-tools')!.querySelector('.ms-search')).not.toBeNull();
  }
  const pick = screen.getByRole('combobox', { name: '거르기' });
  expect([...pick.querySelectorAll('optgroup')].map((g) => g.getAttribute('label'))).toEqual(['상태', '기한 종류로 거르기', '묶음']);
  expect([...pick.querySelectorAll('option')].map((o) => o.textContent)).toEqual([
    '모두 19', '▲ 지연 전망 5', '◐ 여유 부족 1', '● 기한·계획 내 13', '✓ 기한 있는 것만', '모두', '모두 펼치기', '모두 접기',
  ].map((t) => (t === '✓ 기한 있는 것만' ? '기한 있는 것만' : t === '모두' ? '✓ 모두' : t)));
  await userEvent.selectOptions(pick, 'f:late');
  expect(pick).toHaveValue('f:late');
  await userEvent.selectOptions(pick, 's:only');
  expect(pick).toHaveValue('f:late');
  expect(within(pick).getByRole('option', { selected: true })).toHaveTextContent('▲ 지연 전망 2 · 기한만');
  await userEvent.selectOptions(pick, 'a:open');
  expect(pick).toHaveValue('f:late');
  expect(within(table()).getAllByRole('button').filter((b) => b.getAttribute('aria-expanded') === 'false')).toEqual([]);
  width.resize(1000); // 칩으로 돌아가도 같은 거르기
  expect(screen.getByRole('button', { name: '▲ 지연 전망 2' })).toHaveAttribute('aria-pressed', 'true');
  expect(within(screen.getByRole('group', { name: '기한 종류로 거르기' })).getAllByRole('button')[0]).toHaveAttribute('aria-pressed', 'true');
  expect(tabCss).toMatch(/\.ms-search\s*\{[^}]*min-width:\s*0/);
});

// 사진 r2(R-43): 기본 배치(FHD 1/2, 나 꼴 881px)에서 19개 일정도 표가 온전히 3줄 이상 — 도구 줄이 두 줄(79px · 찾기 칸이 둘째 줄)이면
// 표 상자가 173px 이라 머리 55.5 + 묶음 31 + 줄 31 × 3 = 179.5 에 모자랐다. 440 카드의 고정 부분을 16px 줄인다: 몸통 위아래 여백
// 10 · 12 → 8 · 8 과 사이 10 → 8(+8) · 도구 줄 위아래 8 → 6(+4) · 띠 아래 여백 6 → 2(+4) → 표 상자 189(도구 한 줄이면 223).
test('a 440 card spends 16px less on padding so the table box keeps three full rows under a two-line toolbar', () => {
  const body = (sel: string) => new RegExp(`${sel.replace(/[.():]/g, (c) => `\\${c}`)}\\s*\\{([^}]*)\\}`).exec(tabCss)?.[1] ?? '';
  expect(body('.msw-card:not(.is-full) .ms-cards')).toMatch(/padding-top:\s*8px;\s*padding-bottom:\s*8px;\s*gap:\s*8px/);
  expect(body('.msw-card:not(.is-full) .ms-tools')).toMatch(/padding-top:\s*6px;\s*padding-bottom:\s*6px/);
  expect(body('.ms-flow-card.is-inline .ms-flow-box')).toMatch(/padding-bottom:\s*2px/);
  // 「전체」 카드의 여백은 그대로
  expect(body('.ms-cards')).toMatch(/padding:\s*10px 14px 12px/);
});

// 사진 r2(R-35): 마 꼴의 판 제목이 [간트에서 보기] · × 옆에서 「지연 분석 — 골조 …」로 잘렸다 — 판이 표를 대신할 때는 제목이 머리 한 줄을
// 다 쓰고(두 줄까지 · 띄어쓰기에서 접음) 단추들은 그 아래 줄로.
test('a replacing panel gives its title the whole head line, the buttons go below', async () => {
  saveLayout(HALF);
  fakeWidth(300);
  show();
  await userEvent.click(within(await screen.findByRole('table', { name: '마일스톤 표' })).getByRole('row', { name: /골조 완료/ }));
  expect(screen.getByRole('complementary', { name: '지연 분석' })).toHaveClass('is-back');
  const body = (sel: string) => new RegExp(`${sel.replace(/[.]/g, '\\.')}\\s*\\{([^}]*)\\}`).exec(tabCss)?.[1] ?? '';
  expect(body('.ms-why-panel.is-back .ms-why-head')).toMatch(/flex-wrap:\s*wrap/);
  expect(body('.ms-why-panel.is-back .ms-why-title')).toMatch(/flex:\s*1 1 100%/);
  expect(body('.ms-why-title')).toMatch(/word-break:\s*keep-all/);
});
