import { render } from '@testing-library/react';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import type { ScheduleView } from '../../../shared/schedule/scheduleApi';
import { activity, makeView } from '../../../shared/schedule/testKit';
import { stubFetch } from '../../../test-helpers';
import type { State } from '../exportState';
import { pdfState } from '../testKit';
import { useGanttPages, useGanttSet } from './GanttPages';
import { labelWidth, ROW_H } from '../../../shared/gantt/Bars';
import { HEADER_H } from '../../../shared/gantt/Header';
import { exportRows, leftWidth } from './ganttModel';
import { PAGE_FOOT, type GanttPages } from './paginate';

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
  return <>{Array.from({ length: set.total }, (_, i) => <div key={i}>{set.render(i + 1, '2027-07-16 09:00')}</div>)}</>;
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

// 고침 1회차(검토 Important 2·3, 지시 5·7)
describe('쪽 경계 · 머리', () => {
  /** 차트 상자 안 이름표(글 · 왼쪽 끝 · 오른쪽 끝)와 상자 폭. */
  const labels = (page: HTMLElement) => {
    const chart = page.querySelector<SVGSVGElement>('svg.xp-chart')!;
    const w = Number(chart.getAttribute('width'));
    const all = [...chart.querySelectorAll('text.gantt-label')].map((t) => {
      const text = t.textContent!;
      const x = Number(t.getAttribute('x'));
      const left = t.getAttribute('text-anchor') === 'end' ? x - labelWidth(text) : x;
      return { text, left, right: left + labelWidth(text) };
    });
    return { w, all };
  };

  it('쪽 밖 막대의 이름표는 그리지 않고, 걸친 막대의 이름표는 쪽 폭 안에 쓴다', () => {
    for (const range of [{ start: '2027-03-01', end: '2027-03-10' }, { start: '2027-04-01', end: '2027-04-30' }]) {
      const { container, unmount } = render(<All view={makeView()} s={pdfState({ range })} />);
      for (const page of pages(container)) {
        const { w, all } = labels(page);
        expect(all.length).toBeGreaterThan(0);
        for (const l of all) {
          expect(l.left, `${range.start} ${l.text}`).toBeGreaterThanOrEqual(0);
          expect(l.right, `${range.start} ${l.text}`).toBeLessThanOrEqual(w);
        }
        const texts = all.map((l) => l.text);
        expect(texts).not.toContain('내부 마감'); // 9월 작업 — 막대가 쪽에 없다
        if (range.start === '2027-03-01') expect(texts).toContain('터파기·흙막이'); // 3/2~3/19 — 쪽 끝에 걸침
        if (range.start === '2027-04-01') {
          expect(texts).not.toContain('터파기·흙막이'); // 3월에 끝남
          expect(texts).toContain('기초 철근·타설'); // 3/22~4/10 — 쪽 앞에 걸침
        }
      }
      unmount();
    }
  });

  it('작업 0개 일정은 빈 쪽 한 장', () => {
    const { container } = render(<All view={makeView({ activities: [], relations: [], wbs: [] })} s={pdfState()} />);
    expect(pagesOf().pages).toHaveLength(1);
    const all = pages(container);
    expect(all).toHaveLength(1);
    expect(all[0].querySelectorAll('.xp-left [data-row]')).toHaveLength(0);
    expect(all[0].querySelector('.gantt-header')).not.toBeNull();
    expect(all[0].querySelector('.xp-page-foot')!.textContent).toContain('쪽 1 / 1');
  });

  it('줄 방향으로 이어지는 쪽의 머리에 「{묶음 길} 부터」, 첫 줄이 묶음 머리 줄이면 없다', () => {
    const day = (i: number) => new Date(Date.UTC(2027, 2, 2 + i)).toISOString().slice(0, 10);
    const acts = Array.from({ length: 70 }, (_, i) => activity([`C${i + 100}`, `층 공정 ${i + 1}`, 'task', '2.2', 3, null, day(i), day(i + 2), null, null, 0, 'on_plan', 1, 0]));
    const view = makeView({
      wbs: [{ code: '2', name: '골조', parent: null }, { code: '2.2', name: '지상층 골조', parent: '2' }],
      activities: acts, relations: [], finish: day(80), plan_finish: day(80),
    });
    const { container } = render(<All view={view} s={pdfState()} />);
    const rows = plan!.rows;
    const all = pages(container);
    for (const p of pagesOf().pages) {
      const cont = all[p.n - 1].querySelector('.xp-page-cont');
      if (p.rows.first === 0 || rows[p.rows.first].kind === 'group') expect(cont).toBeNull();
      else expect(cont!.textContent).toBe(`${rows[0].label} › ${rows[1].label} 부터`);
    }
    expect(pagesOf().pages.some((p) => p.rows.first > 0)).toBe(true);
  });

  it('좁은 쪽(A4 세로)은 범례를 부제 아래 줄에 — 머리 높이와 쪽 나누기가 맞는다', () => {
    for (const [o, legendLine] of [[{ paper: 'A4' as const, landscape: false }, 3], [{}, 2]] as const) {
      const { container, unmount } = render(<All view={makeView()} s={pdfState(o)} />);
      const { box } = plan!;
      const head = pages(container)[0].querySelector<HTMLElement>('.xp-page-head')!;
      expect(head.querySelector(`.xp-page-h${legendLine} .xp-legend`)).not.toBeNull();
      expect(head.querySelector('.xp-page-h2 .xp-page-sub')!.textContent).toContain('기준일 2027.06.01');
      // 머리 + 안쪽 + 꼬리 = 종이 − 여백, 한 쪽의 줄이 안쪽에 든다
      expect(parseFloat(head.style.height) + box.innerH + PAGE_FOOT).toBeCloseTo(box.h - 2 * box.margin, 3);
      expect(HEADER_H + pagesOf().perPage * ROW_H).toBeLessThanOrEqual(box.innerH);
      unmount();
    }
  });
});
