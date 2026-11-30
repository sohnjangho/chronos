import { render } from '@testing-library/react';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { useCurrentSchedule } from '../../../os/currentSchedule';
import type { ExportOpen, Target } from '../../../shared/export/open';
import type { ScheduleView } from '../../../shared/schedule/scheduleApi';
import { activity, makeView } from '../../../shared/schedule/testKit';
import { initial, type Options, type State } from '../exportState';
import { capsOf, NOT_IMPORTED, setup } from '../testKit';
import type { PageSet } from './PdfPreview';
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

beforeEach(() => setup());
afterEach(() => {
  window.dispatchEvent(new Event('afterprint'));
  vi.unstubAllGlobals();
  useCurrentSchedule.setState({ current: null });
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

