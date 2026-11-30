import { render } from '@testing-library/react';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { useCurrentSchedule } from '../../../os/currentSchedule';
import type { ExportOpen, Target } from '../../../shared/export/open';
import type { Activity, ScheduleView } from '../../../shared/schedule/scheduleApi';
import { layoutNetwork } from '../../../shared/cpm/layout';
import { P } from '../../../shared/progress/testKit';
import { activity, makeView } from '../../../shared/schedule/testKit';
import { initial, type Options, type State } from '../exportState';
import { capsOf, NOT_IMPORTED, setup } from '../testKit';
import type { PageSet } from './PdfPreview';
import { cpmPages } from './CpmPages';
import { progressPages } from './OtherPages';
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

it('쪽 틀 크기는 고른 용지 그대로(대상마다 같은 쪽 틀)', () => {
  const s = stateOf('progress', { paper: 'A4', landscape: false });
  expect(progressPages(P, 'x', s).box.w).toBeCloseTo(pageBox('A4', false, 10, true).w);
});
