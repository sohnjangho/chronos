import { render, renderHook, screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { useCurrentSchedule } from '../../../os/currentSchedule';
import { C } from '../../../shared/compare/testKit';
import type { CompareOut } from '../../../shared/compare/compareApi';
import type { ExportOpen, Target } from '../../../shared/export/open';
import type { Activity, ScheduleView } from '../../../shared/schedule/scheduleApi';
import { layoutNetwork } from '../../../shared/cpm/layout';
import { P } from '../../../shared/progress/testKit';
import { activity, makeView } from '../../../shared/schedule/testKit';
import { json } from '../../../test-helpers';
import Export from '../Export';
import { initial, type Options, type State } from '../exportState';
import { capsOf, fetchMock, NOT_IMPORTED, setup } from '../testKit';
import type { PageSet } from './PdfPreview';
import { cpmPages } from './CpmPages';
import { comparePages, progressPages } from './OtherPages';
import { useOtherSet } from './OtherPdf';
import { DRAFT_TEXT } from './PageFrame';
import { pageBox, tiles } from './paginate';
import { SMALL_TEXT, tablePages } from './TablePages';
import { exportRows } from './ganttModel';

const AT = '2027-07-16 09:00';

/** 그 대상 · 인쇄용 PDF 의 상태(옵션·여는 인자만 바꿔서). */
function stateOf(target: Target, o: Partial<Options> = {}, open: ExportOpen = {}): State {
  const s = initial({ target, format: 'pdf', scheduleId: 3, ...open }, capsOf({ original: NOT_IMPORTED }));
  return { ...s, options: { ...s.options, ...o } };
}

function All({ set }: { set: PageSet }) {
  return <>{Array.from({ length: set.total }, (_, i) => <div key={i}>{set.render(i + 1, AT)}</div>)}</>;
}
const pagesIn = (c: HTMLElement) => [...c.querySelectorAll<HTMLElement>('.xp-page')];

/** n 개 작업의 가상 일정(WBS 묶음 10개, 하루씩 미룬 모양만). */
function bigView(n: number): ScheduleView {
  const day = (i: number) => new Date(Date.UTC(2027, 2, 2 + i)).toISOString().slice(0, 10);
  const acts = Array.from({ length: n }, (_, i) =>
    activity([`B${String(i + 1).padStart(4, '0')}`, `가상 공정 ${i + 1}`, 'task', String((i % 10) + 1), 5, null, day(i), day(i + 6), null, null, 0, 'on_plan', i % 3, 0]),
  );
  return makeView({
    wbs: Array.from({ length: 10 }, (_, i) => ({ code: String(i + 1), name: `구역 ${i + 1}`, parent: null })),
    activities: acts, relations: acts.slice(1).map((a, i) => ({ pred: acts[i].id, succ: a.id, type: 'FS' as const, lag: 0 })),
    finish: day(n + 6), plan_finish: day(n + 6),
  });
}

/** 넓고 높은 그물: 시작 S → 여덟 갈래(갈래마다 여섯 작업) → 끝 E. 열 8개 · 한 열에 8줄 — A3 가로에서 가로 2 × 세로 2 장. */
function wideNet(): ScheduleView {
  const base = activity(['S', '착수', 'task', '1', 1, null, '2027-03-01', '2027-03-01', null, null, 0, 'on_plan', 0, 0]);
  const acts: Activity[] = [base];
  const rels: ScheduleView['relations'] = [];
  for (let b = 1; b <= 8; b += 1) {
    for (let k = 1; k <= 6; k += 1) {
      const id = `L${b}${k}`;
      acts.push({ ...base, id, name: `갈래 ${b} 작업 ${k}` });
      rels.push({ pred: k === 1 ? 'S' : `L${b}${k - 1}`, succ: id, type: 'FS', lag: 0 });
    }
    rels.push({ pred: `L${b}6`, succ: 'E', type: 'FS', lag: 0 });
  }
  acts.push({ ...base, id: 'E', name: '준공' });
  return makeView({ activities: acts, relations: rels });
}

beforeEach(() => setup());
afterEach(() => {
  window.dispatchEvent(new Event('afterprint'));
  vi.unstubAllGlobals();
  useCurrentSchedule.setState({ current: null });
});

describe('CPM', () => {
  it('CPM 한 장에 맞춤은 쪽이 하나', () => {
    const view = wideNet();
    const set = cpmPages(view, stateOf('cpm', { cpmMode: 'fit' }));
    expect(set.total).toBe(1);
    const { container } = render(<All set={set} />);
    const [page] = pagesIn(container);
    expect(page.querySelectorAll('[data-node]')).toHaveLength(view.activities.length);
    // 줄인 그림이 쪽 안쪽에 든다
    const fit = page.querySelector<HTMLElement>('.xp-fit')!;
    const k = Number(/scale\(([\d.]+)\)/.exec(fit.style.transform)![1]);
    const g = layoutNetwork(view, { mode: 'all' });
    expect(k).toBeLessThan(1);
    expect(g.width * k).toBeLessThanOrEqual(set.box.innerW + 0.5);
    expect(g.height * k).toBeLessThanOrEqual(set.box.innerH + 0.5);
  });

  it('CPM 이어 붙이기는 타일 수만큼 쪽이고 쪽 이름이 이어진다', () => {
    const view = wideNet();
    const set = cpmPages(view, stateOf('cpm', { cpmMode: 'tile' }));
    const g = layoutNetwork(view, { mode: 'all' });
    const ts = tiles(g.width, g.height, { w: set.box.innerW, h: set.box.innerH }, 24);
    expect(set.total).toBe(ts.length);
    expect(set.total).toBe(4);
    const { container } = render(<All set={set} />);
    const all = pagesIn(container);
    expect(all).toHaveLength(4);
    expect(all[1].querySelector('.xp-page-sub')).toHaveTextContent('세로 1 · 가로 2');
    expect(all[1].querySelector('.xp-page-foot')).toHaveTextContent('쪽 2 / 4');
    expect(all[2].querySelector('.xp-page-sub')).toHaveTextContent('세로 2 · 가로 1');
    // 겹치는 띠: 둘째 열은 왼쪽, 둘째 줄은 위쪽 · 다음 쪽 번호
    expect(all[1].querySelector('.xp-tile-band.is-left')).not.toBeNull();
    expect(all[2].querySelector('.xp-tile-band.is-top')).not.toBeNull();
    expect(all[0].querySelector('.xp-tile-band')).toBeNull();
    expect(all[0]).toHaveTextContent('→ 2쪽');
    expect(all[0]).toHaveTextContent('↓ 3쪽');
  });
});

describe('스케줄표', () => {
  it('스케줄표는 쪽마다 머리줄을 되풀이하고 줄이 빠지지 않는다', () => {
    const view = bigView(95);
    const set = tablePages(view, stateOf('table', {}, { columns: ['id', 'name', 'od', 'tf'] }));
    const { container } = render(<All set={set} />);
    const all = pagesIn(container);
    expect(all.length).toBeGreaterThan(1);
    const ids: string[] = [];
    for (const p of all) {
      expect([...p.querySelectorAll('thead th')].map((t) => t.textContent)).toEqual(['ID', '이름', 'OD', 'TF']);
      ids.push(...[...p.querySelectorAll('tbody tr[data-id]')].map((r) => r.getAttribute('data-id')!));
    }
    expect(ids).toHaveLength(95);
    expect(new Set(ids).size).toBe(95);
    // 스케줄표(서버 표 책)처럼 WBS 차례의 작업 줄만
    expect(ids).toEqual(exportRows(view, { groupBy: 'wbs', collapsed: [], expandAll: true }).flatMap((r) => (r.activity ? [r.activity.id] : [])));
  });

  it('스케줄표가 폭을 넘으면 줄여 맞춘다', () => {
    for (const [o, small] of [[{ paper: 'A3', landscape: true }, false], [{ paper: 'A4', landscape: false }, true]] as const) {
      const set = tablePages(bigView(30), stateOf('table', o));
      const { container, unmount } = render(<All set={set} />);
      const wrap = pagesIn(container)[0].querySelector<HTMLElement>('.xp-fit')!;
      const k = Number(/scale\(([\d.]+)\)/.exec(wrap.style.transform)![1]);
      expect(k).toBeLessThan(1);
      expect(parseFloat(wrap.style.width) * k).toBeLessThanOrEqual(set.box.innerW + 0.01);
      expect(set.note).toBe(small ? SMALL_TEXT : undefined);
      unmount();
    }
    expect(SMALL_TEXT).toBe('칸이 많아 글이 작습니다 — 칸을 줄이거나 A3 를 쓰세요');
  });
});

describe('공정률', () => {
  it('공정률은 첫 쪽이 S-커브, 다음부터 표', () => {
    const set = progressPages(P, '5층 사무동 신축', stateOf('progress'));
    expect(set.total).toBe(2);
    const { container } = render(<All set={set} />);
    const [first, second] = pagesIn(container);
    expect(first.querySelector('svg.pg-curve')).not.toBeNull();
    expect(first.querySelector('table')).toBeNull();
    expect(second.querySelector('svg.pg-curve')).toBeNull();
    expect([...second.querySelectorAll('thead th')].map((t) => t.textContent)).toEqual(['기간', '계획 누계(%)', '실적 누계(%)', '차이(%p)']);
    const rows = [...second.querySelectorAll('tbody tr')].map((r) => [...r.querySelectorAll('td')].map((td) => td.textContent));
    expect(rows).toHaveLength(P.curve.length);
    expect(rows[1]).toEqual(['2027.03.03', '20.0', '10.0', '−10.0']);
    expect(rows[2]).toEqual(['2027.03.08', '50.0', '', '']);
  });
});

describe('비교', () => {
  // A 는 날짜가 같지만 크리티컬에서 빠짐 — 서버 비교 책과 같은 줄 집합에 든다
  const data = {
    ...C,
    rows: C.rows.map((r) => ({ ...r, base: r.base && { ...r.base, critical: true }, other: r.other && { ...r.other, critical: r.activity_id !== 'A' } })),
  } as CompareOut;

  it('비교는 간트 쪽 뒤에 달라진 작업 표 쪽', () => {
    const s = stateOf('compare', {}, { base: 'current', other: 's:5' });
    const set = comparePages(data, '5층 사무동 신축', s);
    const { container } = render(<All set={set} />);
    const all = pagesIn(container);
    expect(all).toHaveLength(set.total);
    const kinds = all.map((p) => (p.querySelector('.cmp-sbs') ? 'sbs' : p.querySelector('table.xp-tbl') ? 'table' : '?'));
    expect(kinds).toEqual(['sbs', 'table']);
    // 나란한 간트는 판 하나의 폭 = (안쪽 폭 − 8) / 2
    const paneW = (set.box.innerW - 8) / 2;
    const row = all[0].querySelector<HTMLElement>('.cmp-pane-row')!;
    const [label, chart] = row.style.gridTemplateColumns.split(' ').map(parseFloat);
    expect(label).toBe(180);
    expect(chart).toBeCloseTo(paneW - 180, 2);
    // 달라진 작업 표: 날짜나 크리티컬이 달라진 줄(같음 A 도 크리티컬이 바뀌어 든다) · 시작 차이 · 종료 차이
    const table = all[1];
    expect([...table.querySelectorAll('thead th')].map((t) => t.textContent)).toContain('시작 차이');
    expect([...table.querySelectorAll('tbody tr[data-id]')].map((r) => r.getAttribute('data-id'))).toEqual(['A', 'B', 'E', 'C', 'M']);
    expect(table.querySelector('tr[data-id="A"]')).toHaveTextContent('크리티컬에서 빠짐');
    expect(table.querySelector('tr[data-id="B"]')).toHaveTextContent('−2일');
  });

  it('견줄 안이 없으면 고르라고 말한다', () => {
    const s = stateOf('compare', {}, { base: 'current' });
    const { result } = renderHook(() => useOtherSet({ kind: 'schedule', id: 3 }, s, { report: null, base: 'current', other: null }, '5층 사무동 신축', true));
    expect(result.current.set).toBeNull();
    expect(result.current.note).toBe('견줄 안을 ① 에서 고르세요');
  });
});

describe('보고서 · 초안(창에서)', () => {
  const BODY = '<html><body><h1>6월 월간 공정 보고</h1><p>본문</p></body></html>';
  const html = () => new Response(BODY, { status: 200, headers: { 'Content-Type': 'text/html; charset=utf-8' } });

  it('보고서는 쪽 틀 안에 본문을 보이고 [인쇄]는 지금의 보고서 인쇄를 부른다', async () => {
    setup(undefined, { '/api/schedules/3/reports/12/export?format=html': html, 'POST /api/schedules/3/export/printed': () => new Response(null, { status: 204 }) });
    const win = { document: { open: vi.fn(), write: vi.fn(), close: vi.fn() }, focus: vi.fn(), print: vi.fn() };
    vi.stubGlobal('open', vi.fn(() => win));
    render(<Export windowId="w1" params={{ id: '3', target: 'report', format: 'pdf', report: '12' }} />);
    const frame = await screen.findByTitle('보고서 본문');
    await waitFor(() => expect(frame.getAttribute('srcdoc')).toContain('6월 월간 공정 보고'));
    expect(frame.closest('.xp-page')).not.toBeNull();
    const foot = screen.getByRole('group', { name: '내보내기 단추' });
    expect(foot).toHaveTextContent('쪽 수는 인쇄 창에서 정해집니다');
    await userEvent.click(within(foot).getByRole('button', { name: '인쇄…' }));
    await waitFor(() => expect(win.print).toHaveBeenCalled());
    expect(win.document.write).toHaveBeenCalledWith(BODY);
    const printed = fetchMock.mock.calls.find(([u, i]) => u === '/api/schedules/3/export/printed' && i?.method === 'POST');
    expect(JSON.parse(String(printed![1]!.body))).toEqual({ target: 'report', format: 'pdf' });
  });

  it('목록에 없는 보고서로 열리면 ① 에서 다시 고르라고 말한다', async () => {
    render(<Export windowId="w1" params={{ id: '3', target: 'report', format: 'pdf', report: '99' }} />);
    expect(await screen.findByText('보고서를 찾을 수 없습니다 — ① 에서 다시 고르세요')).toBeInTheDocument();
    expect(within(screen.getByRole('group', { name: '내보내기 단추' })).getByRole('button', { name: '인쇄…' })).toBeDisabled();
  });

  it('보고서 Word 는 지금의 내려받기를 부르고 인쇄 기록을 보내지 않는다', async () => {
    const docx = vi.fn(() => new Response(new Blob(['x']), { status: 200 }));
    setup(undefined, { '/api/schedules/3/reports/12/export?format=html': html, '/api/schedules/3/reports/12/export?format=docx': docx });
    vi.stubGlobal('URL', Object.assign(URL, { createObjectURL: vi.fn(() => 'blob:x'), revokeObjectURL: vi.fn() }));
    render(<Export windowId="w1" params={{ id: '3', target: 'report', format: 'docx', report: '12' }} />);
    await screen.findByTitle('보고서 본문');
    const foot = screen.getByRole('group', { name: '내보내기 단추' });
    await userEvent.click(await within(foot).findByRole('button', { name: '내려받기 (.docx)' }));
    await waitFor(() => expect(docx).toHaveBeenCalled());
    expect(fetchMock.mock.calls.some(([u]) => String(u).endsWith('/printed'))).toBe(false);
  });

  it('초안은 쪽마다 「초안 · 저장 전」이고 초안의 길로 알린다', async () => {
    setup(undefined, {
      'POST /api/drafts/7/export/printed': () => new Response(null, { status: 204 }),
      '/api/drafts/7/review': () => json(200, { newer_draft_id: 9 }),
    });
    vi.stubGlobal('print', vi.fn());
    render(<Export windowId="w1" params={{ draft: '7', target: 'draft', format: 'pdf' }} />);
    await waitFor(() => expect(document.querySelectorAll('.xp-pv-main .xp-page').length).toBe(1));
    for (const p of document.querySelectorAll('.xp-page')) {
      expect(p.querySelector('.xp-page-draft')).toHaveTextContent(DRAFT_TEXT);
      expect(p.querySelector('.xp-page-water')).toHaveTextContent(DRAFT_TEXT);
    }
    expect(await screen.findByText('더 새 초안이 있습니다 — 초안 #9')).toBeInTheDocument();
    await userEvent.click(within(screen.getByRole('group', { name: '내보내기 단추' })).getByRole('button', { name: '인쇄…' }));
    await waitFor(() => expect(fetchMock.mock.calls.some(([u, i]) => u === '/api/drafts/7/export/printed' && i?.method === 'POST')).toBe(true));
    expect(fetchMock.mock.calls.some(([u]) => u === '/api/schedules/3/export/printed')).toBe(false);
  });
});

it('쪽 틀 크기는 고른 용지 그대로(대상마다 같은 쪽 틀)', () => {
  const s = stateOf('progress', { paper: 'A4', landscape: false });
  expect(progressPages(P, 'x', s).box.w).toBeCloseTo(pageBox('A4', false, 10, true).w);
});
