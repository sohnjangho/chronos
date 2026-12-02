// 대상 「마일스톤」의 인쇄용 PDF 쪽(설계 6절 · 시안2_PDF.png): 쪽 나눔 셈 · 넣을 줄 · 「왜」 상자 줄 · 쪽 그림.
import { render, screen, within } from '@testing-library/react';
import { describe, expect, test } from 'vitest';
import { flowSpan, layoutGroups } from '../../../shared/milestones/flow';
import type { MilestonesData } from '../../../shared/milestones/milestonesApi';
import { M, MANY, NONE, QUIET } from '../../../shared/milestones/testKit';
import { initial, type Options, type State } from '../exportState';
import { capsOf, NOT_IMPORTED } from '../testKit';
import { STATUS_LEGEND } from '../../../shared/milestones/format';
import { MS_GAP, MS_LANE_H, MS_LEGEND_H, MS_SENT_H, MS_WHY_H, milestonePages, pdfRows, planMilestonePages, whyRow } from './MilestonePages';
import { TH_H, TR_H } from './TablePages';

const AT = '2026-12-01 10:00';

/** 그 대상 · 인쇄용 PDF 의 ③ 상태(저장소에 stateFor 가 없다 — initial 로 만든다, preflight 표 2 T10). */
function stateFor(target: 'milestones', o: Partial<Options> = {}): State {
  const s = initial({ target, format: 'pdf', scheduleId: 3 }, capsOf({ original: NOT_IMPORTED }));
  return { ...s, options: { ...s.options, ...o } };
}

/** M 의 M3(준공)를 끝난 줄로 바꾼 자료 — 시험 자료에 끝난 줄이 없다. */
const WITH_DONE: MilestonesData = {
  ...M,
  rows: M.rows.map((r) => (r.id === 'M3' ? { ...r, done: true, status: 'done', status_text: '완료 · 기한 당일', glyph: '✓', delta: 0, days_left: null } : r)),
};

const ids = (rows: { id: string }[]) => rows.map((r) => r.id);

describe('planMilestonePages', () => {
  // 상자 높이(MS_WHY_H)는 지시서의 128 에서 172 로(화면 확인: 128 에서는 서버 사슬 최대 6줄 · 지연 최대 5줄이 상자 안에서 잘림).
  // 그래서 한 장에 드는 줄 수를 그 값으로 다시 센다: 1쪽 앞 = 36 + 180 + 16 + 28 = 260 · 꼬리 = 172 + 8 + 20 + 8 = 208 → 634 − 468 = 166 → 7줄.
  test('seven rows and the why box fit one A4 landscape page; the eighth pushes the box to a second page', () => {
    const fixed = MS_SENT_H + 180 + 2 * MS_GAP + TH_H;
    const tail = MS_WHY_H + MS_GAP + MS_LEGEND_H + MS_GAP;
    const fit = Math.floor((634 - fixed - tail) / TR_H);
    expect(fit).toBe(7);
    expect(planMilestonePages({ rows: fit, innerH: 634, flowH: 180, why: true })).toEqual({ bands: [{ first: 0, last: fit - 1 }], whyOn: 1, total: 1 });
    expect(planMilestonePages({ rows: fit + 1, innerH: 634, flowH: 180, why: true })).toMatchObject({ bands: [{ first: 0, last: fit }], whyOn: 2, total: 2 });
    // 상자가 없으면 범례 줄만 꼬리 — 더 많이 든다
    expect(planMilestonePages({ rows: 9, innerH: 634, flowH: 180, why: false })).toEqual({ bands: [{ first: 0, last: 8 }], whyOn: 1, total: 1 });
  });

  test('a long table continues with the box on the last page', () =>
    expect(planMilestonePages({ rows: 19, innerH: 634, flowH: 176, why: true })).toEqual({ bands: [{ first: 0, last: 16 }, { first: 17, last: 18 }], whyOn: 2, total: 2 }));

  test('no rows is one page', () => {
    expect(planMilestonePages({ rows: 0, innerH: 634, flowH: 180, why: false })).toEqual({ bands: [{ first: 0, last: -1 }], whyOn: 1, total: 1 });
  });

  test('a flow too tall for any row on page one starts the table on page two', () => {
    const p = planMilestonePages({ rows: 5, innerH: 634, flowH: 560, why: true });
    expect(p.bands).toEqual([{ first: 0, last: -1 }, { first: 0, last: 4 }]);
    expect(p).toMatchObject({ whyOn: 2, total: 2 });
  });
});

describe('rows and the why box', () => {
  test('options drop plan and finished rows', () => {
    expect(ids(pdfRows(M, stateFor('milestones').options))).toEqual(['M1', 'M2', 'M3']);
    expect(ids(pdfRows(M, stateFor('milestones', { msPlan: false }).options))).toEqual(['M2', 'M3']);
    expect(ids(pdfRows(WITH_DONE, stateFor('milestones', { msDone: false }).options))).toEqual(['M1', 'M2']);
    expect(ids(pdfRows(WITH_DONE, stateFor('milestones', { msPlan: false, msDone: false }).options))).toEqual(['M2']);
  });

  test('the why box is the row the server sentence names (focus_id), or none', () => {
    expect(M.summary.focus_id).toBe('M2');
    expect(whyRow(M, pdfRows(M, stateFor('milestones').options))?.id).toBe('M2'); // 계획 줄 M1(+3)이 아니다
    expect(whyRow(M, pdfRows(M, stateFor('milestones', { msPlan: false }).options))?.id).toBe('M2');
    expect(whyRow(QUIET, QUIET.rows)).toBeNull();
    // 화면은 다시 고르지 않는다: 서버가 다른 줄을 말하면 그 줄
    expect(whyRow({ ...M, summary: { ...M.summary, focus_id: 'M3' } }, M.rows)?.id).toBe('M3');
    // 그 줄이 쪽에 없으면(옵션으로 빠짐) 상자도 없다
    expect(whyRow({ ...M, summary: { ...M.summary, focus_id: 'M1' } }, pdfRows(M, stateFor('milestones', { msPlan: false }).options))).toBeNull();
  });
});

describe('milestonePages', () => {
  test('page one has title, sentence, flow, table and the box', () => {
    const set = milestonePages(M, stateFor('milestones'));
    render(<>{set.render(1, AT)}</>);
    expect(set.total).toBe(1);
    expect(set.box.w).toBeCloseTo(1122.5, 0); // A4 가로
    // Task 3: 쪽 제목 · 범례 · 상자 제목을 실무 용어로(용어 표 2 · 30 · 44)
    expect(screen.getByText('시험 일정 — 마일스톤 추적')).toBeInTheDocument();
    expect(screen.getByText('기준일 2027.03.03 · v2 · A4 가로')).toBeInTheDocument();
    expect(screen.getByText('남은 기한 마일스톤 2개 중 1개 기한 내 전망')).toBeInTheDocument();
    expect(screen.getByText(M.summary.detail!)).toBeInTheDocument();
    expect(document.querySelectorAll('[data-ms]')).toHaveLength(3);
    expect(screen.getByText(STATUS_LEGEND)).toBeInTheDocument();
    expect(STATUS_LEGEND).toBe('▲ 지연 전망 · ◐ 여유 부족(기한까지 여유 7근무일 이하) · ● 기한·계획 내 · ✓ 완료 — 기한 = 날짜 조건의 날, 없으면 Plan 과 비교');
    expect(screen.getByText(/지연 분석/)).toHaveTextContent('▲ 골조 완료 — 지연 분석');
    for (const t of ['기한(없으면 Plan)', '예측(완료는 실적)', '기한 초과', '기한까지 여유']) expect(screen.getByText(t)).toBeInTheDocument();
    expect(screen.getByText('ChronOS · 쪽 1 / 1 · 출력 2026-12-01 10:00')).toBeInTheDocument();
  });

  test('the table has the window columns and server texts', () => {
    const set = milestonePages(M, stateFor('milestones'));
    render(<>{set.render(1, AT)}</>);
    const table = document.querySelector<HTMLElement>('.xp-tbl')!;
    expect([...table.querySelectorAll('th')].map((h) => h.textContent)).toEqual([
      '상태', '마일스톤', '기한 종류', '기한', '실적·예측', '기한 대비', '잔여일', 'Plan', '크리티컬', '사유',
    ]);
    const m2 = table.querySelector<HTMLElement>('tr[data-id="M2"]')!;
    expect([...within(m2).getAllByRole('cell')].map((c) => c.textContent)).toEqual([
      '▲ 지연 전망 · 2일', '골조 완료', '마일스톤 기한', '03.22', '03.24', '+2일 초과', '19일', '03.19', '', M.rows[1].reason,
    ]);
    // 기한 없는 줄(M1)은 기한 · 기한 대비 · 잔여일이 「—」 — Plan 날짜를 기한 칸에 쓰지 않는다
    const m1 = table.querySelector<HTMLElement>('tr[data-id="M1"]')!;
    expect([...within(m1).getAllByRole('cell')].map((c) => c.textContent).slice(2, 8)).toEqual(['Plan', '—', '03.10', '—', '—', '03.05']);
    // A4 가로에서 줄이지 않는다(칸 폭 합 ≤ 안쪽 폭)
    expect(table.closest<HTMLElement>('.xp-fit')!.style.transform).toBe('scale(1)');
  });

  test('a finished plan row reads 완료 · Plan 대로 and is never 여유 부족', () => {
    const done: MilestonesData = { ...M, rows: M.rows.map((r) => (r.id === 'M1' ? { ...r, done: true, status: 'done', status_text: '완료 · Plan 대로', glyph: '✓', days_left: null } : r)) };
    render(<>{milestonePages(done, stateFor('milestones')).render(1, AT)}</>);
    expect(document.querySelector('tr[data-id="M1"] td')).toHaveTextContent('✓ 완료 · Plan 대로');
    expect(document.querySelector('tr[data-id="M1"]')).not.toHaveTextContent('여유 부족');
  });

  test('msWhy off removes the box', () => {
    render(<>{milestonePages(M, stateFor('milestones', { msWhy: false })).render(1, AT)}</>);
    expect(screen.queryByText(/지연 분석/)).toBeNull();
    expect(screen.getByText(STATUS_LEGEND)).toBeInTheDocument();
  });

  test('the quiet schedule has no box', () => {
    const set = milestonePages(QUIET, stateFor('milestones'));
    render(<>{set.render(1, AT)}</>);
    expect(document.querySelector('.ms-legend')).not.toBeNull(); // 흐름이 있으면 머리에 흐름 범례
    expect(set.total).toBe(1);
    expect(screen.queryByText(/분석/)).toBeNull();
    expect(screen.getByText('남은 기한 마일스톤 3개 모두 기한 내 전망')).toBeInTheDocument();
  });

  test('schedule without milestones prints the sentence and an empty table', () => {
    const set = milestonePages(NONE, stateFor('milestones'));
    render(<>{set.render(1, AT)}</>);
    expect(set.total).toBe(1);
    expect(screen.getByText(NONE.summary.headline)).toBeInTheDocument();
    expect(screen.getByText('넣을 마일스톤이 없습니다')).toBeInTheDocument();
    expect(screen.getByText('기준일 2026.12.01 (오늘로 가정) · v1 · A4 가로')).toBeInTheDocument();
    // 화면 확인: 놓을 표식이 없는 흐름은 빈 축만 남아 깨진 그림처럼 보인다 — 그리지 않는다(창도 한 문장만)
    expect(document.querySelector('svg.ms-svg')).toBeNull();
    // 최종 검토 F-M(PDF): 흐름이 없으면 머리의 흐름 범례도 없다
    expect(document.querySelector('.ms-legend')).toBeNull();
  });

  // 화면 확인(A4 세로): 표를 폭에 맞춰 줄이면(transform) 자리는 줄지 않아 표와 상자 사이가 빈다 — 표 자리도 같은 배율로
  test('a table scaled to a narrow page takes only its scaled height', () => {
    const set = milestonePages(M, stateFor('milestones', { landscape: false }));
    render(<>{set.render(1, AT)}</>);
    const fit = document.querySelector<HTMLElement>('.xp-fit')!;
    const k = Number(/scale\(([\d.]+)\)/.exec(fit.style.transform)![1]);
    expect(k).toBeLessThan(1);
    expect(parseFloat(fit.parentElement!.style.height)).toBeCloseTo((TH_H + 3 * TR_H) * k, 3);
  });

  // controller 판정: 묶음 줄 높이는 화면 값 44(MS_LANE_H) · 흐름 높이는 layoutGroups 가 돌려준 값 — 1쪽 줄 수는 그 값으로 센다.
  test('the 19-milestone schedule: page one holds what fits under the grouped flow, every row once in table order', () => {
    const s = stateFor('milestones');
    const set = milestonePages(MANY, s);
    const flowH = layoutGroups(MANY, MANY.rows, flowSpan(MANY, 'all'), set.box.innerW, MS_LANE_H).height;
    expect(MS_LANE_H).toBe(44);
    const per1 = Math.floor((set.box.innerH - MS_SENT_H - flowH - 2 * MS_GAP - TH_H) / TR_H);
    expect(per1).toBeGreaterThan(0);
    expect(per1).toBeLessThan(MANY.rows.length);
    const { container } = render(<>{Array.from({ length: set.total }, (_, i) => <div key={i}>{set.render(i + 1, AT)}</div>)}</>);
    const pages = [...container.querySelectorAll<HTMLElement>('.xp-page')];
    expect(pages).toHaveLength(set.total);
    const rowsOn = pages.map((p) => [...p.querySelectorAll('tr[data-id]')].map((r) => r.getAttribute('data-id')));
    expect(rowsOn[0]).toHaveLength(per1);
    expect(rowsOn.flat()).toEqual(MANY.rows.map((r) => r.id));
    // 흐름 그림은 1쪽에만, 그 높이는 함수 값
    expect(pages[0].querySelector('svg.ms-svg')!.getAttribute('height')).toBe(String(flowH));
    expect(pages.slice(1).some((p) => p.querySelector('svg.ms-svg'))).toBe(false);
    // 「왜」 상자(서버 focus K13)와 범례는 마지막 쪽에 한 번
    const box = pages.map((p) => p.querySelectorAll('.xp-ms-box').length);
    expect(box.reduce((a, b) => a + b, 0)).toBe(1);
    expect(pages.at(-1)!.querySelector('.xp-ms-box')).toHaveTextContent(`${MANY.rows[0].glyph} ${MANY.rows[0].name} — 지연 분석`);
    expect(pages.at(-1)).toHaveTextContent(STATUS_LEGEND);
    // 이어지는 쪽도 머리 줄을 되풀이한다
    expect(pages[1].querySelector('.xp-tbl th')).toHaveTextContent('상태');
  });
});
