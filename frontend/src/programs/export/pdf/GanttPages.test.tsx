import { render } from '@testing-library/react';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import type { ScheduleView } from '../../../shared/schedule/scheduleApi';
import { activity, makeView } from '../../../shared/schedule/testKit';
import { stubFetch } from '../../../test-helpers';
import type { State } from '../exportState';
import { pdfState } from '../testKit';
import { useGanttPages, useGanttSet } from './GanttPages';
import { exportRows, leftWidth } from './ganttModel';
import type { GanttPages } from './paginate';

beforeEach(() => {
  stubFetch({});
});
afterEach(() => vi.unstubAllGlobals());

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

let plan: ReturnType<typeof useGanttPages> | null = null;

/** 모든 쪽을 그린다(쪽 나누기 결과는 plan 에 남긴다). */
function All({ view, s }: { view: ScheduleView; s: State }) {
  plan = useGanttPages(view, s);
  const set = useGanttSet(view, s);
  return <>{Array.from({ length: set.total }, (_, i) => <div key={i}>{set.render(i + 1)}</div>)}</>;
}

const pages = (c: HTMLElement) => [...c.querySelectorAll<HTMLElement>('.xp-page')];
const pagesOf = () => plan!.plan as GanttPages;

describe('간트 쪽', () => {
  it('쪽마다 왼쪽 표와 날짜 머리가 있다', () => {
    const { container } = render(<All view={makeView()} s={pdfState({}, { columns: ['od', 'tf'] })} />);
    const all = pages(container);
    expect(all.length).toBe(pagesOf().pages.length);
    expect(all.length).toBeGreaterThan(1);
    for (const p of all) {
      const left = p.querySelector('.xp-left')!;
      expect([...left.querySelectorAll('.xp-left-head')].map((t) => t.textContent)).toEqual(['WBS / ID', '이름', 'OD', 'TF']);
      expect(left.textContent).toContain('착공');
      expect(p.querySelector('.gantt-header')).not.toBeNull();
      expect(p.querySelectorAll('.gantt-week').length).toBeGreaterThan(0);
    }
    expect(leftWidth(['od', 'tf'])).toBe(120 + 240 + 52 + 48);
    expect(leftWidth(['id', 'name'])).toBe(360); // WBS/ID·이름은 늘 있다
  });

  it('쪽의 줄은 그 쪽의 줄 띠와 같다', () => {
    const view = bigView(80);
    const { container } = render(<All view={view} s={pdfState()} />);
    const { pages: ps } = pagesOf();
    const second = ps.find((p) => p.rows.first > 0)!;
    const row = plan!.rows[second.rows.first];
    const page = pages(container)[second.n - 1];
    const firstName = page.querySelector('.xp-left [data-row]')!;
    expect(firstName.getAttribute('data-row')).toBe(row.key);
    expect(firstName.textContent).toContain(row.activity?.name ?? row.label);
    expect(page.querySelectorAll('.xp-left [data-row]').length).toBe(second.rows.last - second.rows.first + 1);
  });

  it('접힌 묶음은 접힌 채로, 「펼쳐서」면 모든 줄이 나온다', () => {
    const view = makeView();
    const all = exportRows(view, { groupBy: 'wbs', collapsed: [], expandAll: false }).length;
    const folded = exportRows(view, { groupBy: 'wbs', collapsed: ['2'], expandAll: false }).length;
    expect(folded).toBeLessThan(all);
    expect(exportRows(view, { groupBy: 'wbs', collapsed: ['2'], expandAll: true }).length).toBe(all);
    const { container, rerender } = render(<All view={view} s={pdfState({}, { collapsed: ['2'] })} />);
    const keys = () => [...pages(container)[0].querySelectorAll('.xp-left [data-row]')].map((r) => r.getAttribute('data-row'));
    expect(keys()).not.toContain('A2010');
    expect(keys()).toHaveLength(folded);
    rerender(<All view={view} s={pdfState({ expandAll: true }, { collapsed: ['2'] })} />);
    expect(keys()).toContain('A2010');
    expect(keys()).toHaveLength(all);
  });

  it('기간 범위를 좁히면 범위 밖 막대는 그 쪽에 그려지지 않는다', () => {
    const { container } = render(<All view={makeView()} s={pdfState({ range: { start: '2027-03-01', end: '2027-03-31' } })} />);
    expect(pagesOf().spans).toEqual([{ start: '2027-03-01', end: '2027-03-31' }]);
    const chart = pages(container)[0].querySelector<SVGSVGElement>('svg.xp-chart')!;
    const w = Number(chart.getAttribute('width'));
    expect(w).toBe(31 * 12);
    expect(chart.getAttribute('overflow')).toBe('hidden'); // 차트 상자 밖은 잘린다
    const xOf = (aid: string) => Number(chart.querySelector(`[data-bar="${aid}"]`)!.getAttribute('x'));
    expect(xOf('A1020')).toBeGreaterThanOrEqual(0); // 3월 작업은 쪽 안
    expect(xOf('A1020')).toBeLessThan(w);
    expect(xOf('A4010')).toBeGreaterThanOrEqual(w); // 9월 작업은 차트 상자 밖(보이지 않음)
  });

  it('쉬는 날 줄무늬는 쪽마다 그 기간의 것만', () => {
    const { container } = render(<All view={makeView()} s={pdfState()} />);
    const { pages: ps } = pagesOf();
    expect(ps.length).toBeGreaterThan(1);
    ps.forEach((p, i) => {
      const days = [...pages(container)[i].querySelectorAll('[data-weekend]')].map((r) => r.getAttribute('data-weekend')!);
      expect(days.length).toBeGreaterThan(0);
      expect(days.every((d) => d >= p.span.start && d <= p.span.end)).toBe(true);
      const want: string[] = [];
      for (let t = Date.parse(`${p.span.start}T00:00:00Z`); t <= Date.parse(`${p.span.end}T00:00:00Z`); t += 86_400_000) {
        const d = new Date(t);
        if (d.getUTCDay() === 0 || d.getUTCDay() === 6) want.push(d.toISOString().slice(0, 10));
      }
      expect(days).toEqual(want);
    });
  });

  it('초안이면 쪽마다 「초안 · 저장 전」', () => {
    const { container } = render(<All view={{ ...makeView(), id: 0, version: 0, name: '초안 #7' }} s={pdfState({}, {}, true)} />);
    const all = pages(container);
    expect(all.length).toBeGreaterThan(0);
    for (const p of all) {
      expect(p.querySelector('.xp-page-head')!.textContent).toContain('초안 · 저장 전');
      expect(p.querySelector('.xp-page-water')!.textContent).toBe('초안 · 저장 전');
    }
    // 저장된 일정의 쪽에는 없다
    const { container: saved } = render(<All view={makeView()} s={pdfState()} />);
    expect(saved.textContent).not.toContain('초안 · 저장 전');
  });

  it('쪽 머리·꼬리: 제목 · 쪽 n / N · 출력 일시(머리·꼬리를 끄면 없다)', () => {
    const { container, rerender } = render(<All view={makeView()} s={pdfState()} />);
    const all = pages(container);
    const n = all.length;
    expect(all[0].querySelector('.xp-page-head')!.textContent).toContain('5층 사무동 신축 — 간트');
    expect(all[n - 1].querySelector('.xp-page-foot')!.textContent).toMatch(new RegExp(`^ChronOS · 쪽 ${n} / ${n} · 출력 \\d{4}-\\d{2}-\\d{2} \\d{2}:\\d{2}$`));
    rerender(<All view={makeView()} s={pdfState({ headFoot: false })} />);
    expect(pages(container)[0].querySelector('.xp-page-head')).toBeNull();
    expect(pages(container)[0].querySelector('.xp-page-foot')).toBeNull();
  });
});
