import { render, renderHook, screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { useCurrentSchedule } from '../../../os/currentSchedule';
import { C } from '../../../shared/compare/testKit';
import type { CompareOut } from '../../../shared/compare/compareApi';
import type { ExportOpen, Target } from '../../../shared/export/open';
import type { Activity, ScheduleView } from '../../../shared/schedule/scheduleApi';
import { layoutNetwork } from '../../../shared/cpm/layout';
import { nodesIn } from '../../../shared/cpm/NetworkSvg';
import { P } from '../../../shared/progress/testKit';
import { activity, makeView } from '../../../shared/schedule/testKit';
import { json } from '../../../test-helpers';
import Export from '../Export';
import { initial, type Options, type State } from '../exportState';
import { capsOf, fetchMock, NOT_IMPORTED, setup } from '../testKit';
import { stopText, type PageSet } from './PdfPreview';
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
    // 이어지는 쪽 번호는 쪽 머리에(그림을 덮지 않게)
    expect(all.map((p) => p.querySelector('.xp-page-cont')?.textContent)).toEqual([
      '이어지는 쪽: → 2쪽 · ↓ 3쪽', '이어지는 쪽: ← 1쪽 · ↓ 4쪽', '이어지는 쪽: → 4쪽 · ↑ 1쪽', '이어지는 쪽: ← 3쪽 · ↑ 2쪽',
    ]);
    expect(container.querySelector('.xp-tile-next')).toBeNull(); // 그림 위에 얹는 표시는 없다
    // 쪽마다 그 범위(겹치는 띠 포함)에 걸치는 카드만 넘긴다 — 인쇄용 판의 카드 수가 「쪽 수 × 작업 수」가 아니다
    const counts = all.map((p) => p.querySelectorAll('[data-node]').length);
    ts.forEach((t, i) => expect(counts[i]).toBe(nodesIn(g, t).length));
    expect(Math.max(...counts)).toBeLessThan(g.nodes.length);
    expect(counts.reduce((a, b) => a + b, 0)).toBeLessThan(4 * g.nodes.length);
  });

  it('CPM 한 장에 맞춤이 0.6배 아래로 줄면 미리보기 위와 쪽 머리에 알린다(막지는 않는다)', () => {
    const set = cpmPages(wideNet(), stateOf('cpm', { cpmMode: 'fit' }));
    const k = Number(/scale\(([\d.]+)\)/.exec(render(<All set={set} />).container.querySelector<HTMLElement>('.xp-fit')!.style.transform)![1]);
    const text = `작게 줄였습니다(${Math.round(k * 100)}%) — 글을 읽으려면 『여러 장으로 이어 붙이기』를 쓰세요`;
    expect(k).toBeLessThan(0.6);
    expect(set.total).toBe(1);
    expect(set.notice).toBe(text);
    expect(document.querySelector('.xp-page-warn')).toHaveTextContent(text);
    // 작은 그물은 알림 없음
    const small = cpmPages(makeView({ activities: wideNet().activities.slice(0, 2), relations: [] }), stateOf('cpm', { cpmMode: 'fit' }));
    expect(small.notice).toBeUndefined();
  });

  it('CPM 이어 붙이기는 카드도 관계선도 걸치지 않는 쪽을 빼고 쪽 번호·이어지는 쪽을 남은 쪽에 맞춘다', () => {
    // S → 갈래 1(여섯 작업 → E) · 갈래 2~8(한 작업씩): 오른쪽 아래 타일에는 카드가 없다
    const v = wideNet();
    const keep = new Set(['S', 'E', 'L11', 'L12', 'L13', 'L14', 'L15', 'L16', ...[2, 3, 4, 5, 6, 7, 8].map((b) => `L${b}1`)]);
    const view = makeView({ activities: v.activities.filter((a) => keep.has(a.id)), relations: v.relations.filter((r) => keep.has(r.pred) && keep.has(r.succ)) });
    const set = cpmPages(view, stateOf('cpm', { cpmMode: 'tile' }));
    const g = layoutNetwork(view, { mode: 'all' });
    expect(tiles(g.width, g.height, { w: set.box.innerW, h: set.box.innerH }, 24)).toHaveLength(4);
    expect(set.total).toBe(3);
    expect(set.notice).toBe('빈 쪽 1장을 뺐습니다');
    const all = pagesIn(render(<All set={set} />).container);
    expect(all.map((p) => p.querySelector('.xp-page-sub')!.textContent!.split(' · ').slice(0, 2).join(' · '))).toEqual(['세로 1 · 가로 1', '세로 1 · 가로 2', '세로 2 · 가로 1']);
    expect(all.map((p) => p.querySelector('.xp-page-foot')!.textContent!.split(' · ')[1])).toEqual(['쪽 1 / 3', '쪽 2 / 3', '쪽 3 / 3']);
    expect(all.map((p) => p.querySelector('.xp-page-cont')?.textContent)).toEqual(['이어지는 쪽: → 2쪽 · ↓ 3쪽', '이어지는 쪽: ← 1쪽', '이어지는 쪽: ↑ 1쪽']);
  });

  it('CPM 이어 붙이기는 카드 없이 관계선만 지나는 쪽을 남기고 이웃 쪽이 그 쪽을 가리킨다', () => {
    // 사슬 S → L11…L18 → Z1~Z7(열 9) · S → L21~L81(열 1 아래로) · L81 → Z7: 세로 2 · 가로 2 타일에는 카드 없이 L81 → Z7 선만 지난다
    const base = wideNet().activities[0];
    const chain = ['S', ...Array.from({ length: 8 }, (_, i) => `L1${i + 1}`)];
    const side = [2, 3, 4, 5, 6, 7, 8].map((b) => `L${b}1`);
    const zs = Array.from({ length: 7 }, (_, i) => `Z${i + 1}`);
    const pairs = [...chain.slice(1).map((id, i) => [chain[i], id]), ...side.map((id) => ['S', id]), ...zs.map((z) => ['L18', z]), ['L81', 'Z7']];
    const view = makeView({
      activities: [...chain, ...side, ...zs].map((id) => ({ ...base, id, name: id })),
      relations: pairs.map(([pred, succ]) => ({ pred, succ, type: 'FS' as const, lag: 0 })),
    });
    const set = cpmPages(view, stateOf('cpm', { cpmMode: 'tile' }));
    expect(set.total).toBe(6);
    expect(set.notice).toBeUndefined();
    const all = pagesIn(render(<All set={set} />).container);
    const lineOnly = all[4];
    expect(lineOnly.querySelector('.xp-page-sub')).toHaveTextContent('세로 2 · 가로 2');
    expect(lineOnly.querySelectorAll('[data-node]')).toHaveLength(0);
    expect(lineOnly.querySelectorAll('[data-edge]').length).toBeGreaterThan(0);
    expect([all[3], all[4], all[5]].map((p) => p.querySelector('.xp-page-cont')?.textContent)).toEqual([
      '이어지는 쪽: → 5쪽 · ↑ 1쪽', '이어지는 쪽: ← 4쪽 · → 6쪽 · ↑ 2쪽', '이어지는 쪽: ← 5쪽 · ↑ 3쪽',
    ]);
  });

  it('CPM 이어 붙이기가 200쪽을 넘으면 그 대상의 옵션으로 안내한다', () => {
    const base = wideNet().activities[0];
    const acts = Array.from({ length: 450 }, (_, i) => ({ ...base, id: `C${i}`, name: `사슬 ${i}` }));
    const view = makeView({ activities: acts, relations: acts.slice(1).map((a, i) => ({ pred: acts[i].id, succ: a.id, type: 'FS' as const, lag: 0 })) });
    const set = cpmPages(view, stateOf('cpm', { cpmMode: 'tile', paper: 'A4', landscape: false }));
    expect(set.total).toBe(0);
    expect(set.tooMany).toBeGreaterThan(200);
    expect(stopText(set)).toBe('쪽이 너무 많습니다 — 『한 장에 맞춤』을 쓰세요');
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
      // 작게 줄인 경고는 종이의 쪽 머리에도(인쇄물에 남는다)
      for (const p of pagesIn(container)) expect(p.querySelector('.xp-page-warn')?.textContent).toBe(small ? SMALL_TEXT : undefined);
      unmount();
    }
    expect(SMALL_TEXT).toBe('칸이 많아 글이 작습니다 — 칸을 줄이거나 A3 를 쓰세요');
  });

  it('작업이 없으면 「작업이 없습니다」 빈 쪽 한 장', () => {
    const set = tablePages(makeView({ activities: [], relations: [] }), stateOf('table'));
    expect(set.total).toBe(1);
    const [page] = pagesIn(render(<All set={set} />).container);
    expect(page.querySelector('tbody')).toHaveTextContent('작업이 없습니다');
    expect(page.querySelectorAll('thead th').length).toBeGreaterThan(0);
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

  it('두 안에 작업이 없으면 나란한 간트 한 쪽 · 빈 표 한 쪽', () => {
    const set = comparePages({ ...data, rows: [], changed_count: 0 }, '5층 사무동 신축', stateOf('compare', {}, { base: 'current', other: 's:5' }));
    expect(set.total).toBe(2);
    const [sbs, table] = pagesIn(render(<All set={set} />).container);
    expect(sbs).toHaveTextContent('액티비티가 없습니다.');
    expect(table.querySelector('tbody')).toHaveTextContent('날짜나 크리티컬이 달라진 작업이 없습니다');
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

  it('보고서 목록을 읽지 못하면 서버 글을 보이고 [인쇄]는 꺼진다', async () => {
    setup(undefined, { '/api/schedules/3/reports': () => json(500, { code: 'x', message: '보고서 목록 오류입니다.', detail: null }) });
    render(<Export windowId="w1" params={{ id: '3', target: 'report', format: 'pdf', report: '12' }} />);
    expect(await screen.findByText('보고서 목록 오류입니다.')).toBeInTheDocument();
    expect(within(screen.getByRole('group', { name: '내보내기 단추' })).getByRole('button', { name: '인쇄…' })).toBeDisabled();
  });

  it('보고서 Word 는 지금의 내려받기를 부르고 인쇄 기록을 보내지 않는다', async () => {
    const docx = vi.fn(() => new Response(new Blob(['x']), { status: 200 }));
    setup(undefined, { '/api/schedules/3/reports/12/export?format=html': html, '/api/schedules/3/reports/12/export?format=docx': docx });
    vi.stubGlobal('URL', Object.assign(URL, { createObjectURL: vi.fn(() => 'blob:x'), revokeObjectURL: vi.fn() }));
    render(<Export windowId="w1" params={{ id: '3', target: 'report', format: 'docx', report: '12' }} />);
    await screen.findByTitle('보고서 본문');
    const foot = screen.getByRole('group', { name: '내보내기 단추' });
    expect(foot).not.toHaveTextContent('쪽 수는 인쇄 창에서 정해집니다'); // Word 에는 인쇄 창이 없다
    await userEvent.click(await within(foot).findByRole('button', { name: '내려받기 (.docx)' }));
    await waitFor(() => expect(docx).toHaveBeenCalled());
    expect(fetchMock.mock.calls.some(([u]) => String(u).endsWith('/printed'))).toBe(false);
  });

  // 최종 검토 뒤 고침(M-7): 보고서 [내려받기]·[인쇄] 연타 막기 — 누른 일이 끝날 때까지 단추가 꺼진다
  it('보고서 [내려받기 (.docx)] 는 받는 동안 꺼져 연타해도 한 번만 부른다', async () => {
    let finish: (r: Response) => void = () => {};
    const docx = vi.fn(() => new Promise<Response>((res) => (finish = res)));
    setup(undefined, { '/api/schedules/3/reports/12/export?format=html': html, '/api/schedules/3/reports/12/export?format=docx': docx });
    vi.stubGlobal('URL', Object.assign(URL, { createObjectURL: vi.fn(() => 'blob:x'), revokeObjectURL: vi.fn() }));
    render(<Export windowId="w1" params={{ id: '3', target: 'report', format: 'docx', report: '12' }} />);
    await screen.findByTitle('보고서 본문');
    const button = await within(screen.getByRole('group', { name: '내보내기 단추' })).findByRole('button', { name: '내려받기 (.docx)' });
    await waitFor(() => expect(button).toBeEnabled());
    await userEvent.click(button);
    await waitFor(() => expect(docx).toHaveBeenCalledTimes(1));
    expect(button).toBeDisabled();
    await userEvent.click(button);
    finish(new Response(new Blob(['x']), { status: 200 }));
    await waitFor(() => expect(button).toBeEnabled());
    expect(docx).toHaveBeenCalledTimes(1);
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
