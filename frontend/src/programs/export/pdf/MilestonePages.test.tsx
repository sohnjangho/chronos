// 대상 「마일스톤」의 인쇄용 PDF 쪽(설계 6절 · 시안2_PDF.png): 쪽 나눔 셈 · 넣을 줄 · 「왜」 상자 줄 · 쪽 그림.
import { render, screen, within } from '@testing-library/react';
import { describe, expect, test } from 'vitest';
import { flowSpan, layoutGroups } from '../../../shared/milestones/flow';
import type { MilestoneRow, MilestonesData } from '../../../shared/milestones/milestonesApi';
import { M, MANY, NONE, QUIET } from '../../../shared/milestones/testKit';
import { initial, type Options, type State } from '../exportState';
import { capsOf, NOT_IMPORTED } from '../testKit';
import { STATUS_LEGEND } from '../../../shared/milestones/format';
import css from '../export.css?raw';
import { MS_GAP, MS_LANE_H, MS_LEGEND_H, MS_SENT_H, MS_WHY_H, milestonePages, msRowHeights, msTextW, pdfRows, planMilestonePages, whyRow } from './MilestonePages';
import { TG_H, TH_H, TR_H } from './TablePages';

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
/** 칸 이름 = 맨 아래 머리 줄(위 줄은 묶음 머리). */
const colNames = (table: HTMLElement) => [...table.querySelectorAll('thead tr:last-child th')].map((h) => h.textContent);
const cells = (tr: HTMLElement) => [...within(tr).getAllByRole('cell')].map((c) => c.textContent);

describe('planMilestonePages', () => {
  // 상자 높이(MS_WHY_H)는 지시서의 128 에서 172 로(화면 확인: 128 에서는 서버 사슬 최대 6줄 · 지연 최대 5줄이 상자 안에서 잘림).
  // 그래서 한 장에 드는 줄 수를 그 값으로 다시 센다: 1쪽 앞 = 36 + 180 + 16 + 28 = 260 · 꼬리 = 172 + 8 + 20 + 8 = 208 → 634 − 468 = 166 → 7줄.
  // Task 9: 표 머리에 묶음 머리 줄(TG_H 18)이 더해져 1쪽 앞 = 278 → 634 − 486 = 148 → 6줄(일곱째가 상자를 둘째 쪽으로).
  test('six rows and the why box fit one A4 landscape page; the seventh pushes the box to a second page', () => {
    const fixed = MS_SENT_H + 180 + 2 * MS_GAP + TH_H + TG_H;
    const tail = MS_WHY_H + MS_GAP + MS_LEGEND_H + MS_GAP;
    const fit = Math.floor((634 - fixed - tail) / TR_H);
    expect(fit).toBe(6);
    expect(planMilestonePages({ rows: fit, innerH: 634, flowH: 180, why: true })).toEqual({ bands: [{ first: 0, last: fit - 1 }], whyOn: 1, total: 1 });
    expect(planMilestonePages({ rows: fit + 1, innerH: 634, flowH: 180, why: true })).toMatchObject({ bands: [{ first: 0, last: fit }], whyOn: 2, total: 2 });
    // 상자가 없으면 범례 줄만 꼬리 — 더 많이 든다
    expect(planMilestonePages({ rows: 9, innerH: 634, flowH: 180, why: false })).toEqual({ bands: [{ first: 0, last: 8 }], whyOn: 1, total: 1 });
  });

  // Task 9: 묶음 머리 줄만큼 1쪽 줄이 하나 준다(17 → 16)
  test('a long table continues with the box on the last page', () =>
    expect(planMilestonePages({ rows: 19, innerH: 634, flowH: 176, why: true })).toEqual({ bands: [{ first: 0, last: 15 }, { first: 16, last: 18 }], whyOn: 2, total: 2 }));

  test('the group row is counted when rows are split across pages', () => {
    const innerH = 634, flowH = 176;
    const lead = MS_SENT_H + flowH + 2 * MS_GAP;
    const per1 = Math.floor((innerH - lead - TH_H - TG_H) / TR_H);
    const perN = Math.floor((innerH - TH_H - TG_H) / TR_H);
    expect(TG_H).toBe(18);
    const p = planMilestonePages({ rows: per1 + perN + 1, innerH, flowH, why: false });
    expect(p.bands).toEqual([{ first: 0, last: per1 - 1 }, { first: per1, last: per1 + perN - 1 }, { first: per1 + perN, last: per1 + perN }]);
  });

  // Fix round 1(R-31): 줄 높이는 줄마다(heights) — 접힌 줄만 높게 센다
  test('taller rows are what every page counts with', () => {
    const innerH = 634, flowH = 176, rowH = 30;
    const per1 = Math.floor((innerH - MS_SENT_H - flowH - 2 * MS_GAP - TH_H - TG_H) / rowH);
    const perN = Math.floor((innerH - TH_H - TG_H) / rowH);
    const heights = Array.from({ length: per1 + perN }, () => rowH);
    expect(planMilestonePages({ rows: per1 + perN, innerH, flowH, why: false, heights }).bands).toEqual([
      { first: 0, last: per1 - 1 }, { first: per1, last: per1 + perN - 1 },
    ]);
    // 한 줄만 높으면 그 줄만 자리를 더 쓴다: 1쪽 자리 = 16 × 22 + 8 → 높은 줄(30) 하나 + 22 줄 15개
    const mixed = [30, ...Array.from({ length: 20 }, () => TR_H)];
    expect(planMilestonePages({ rows: 21, innerH, flowH, why: false, heights: mixed }).bands[0]).toEqual({ first: 0, last: 15 });
  });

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

  // Task 9: 칸은 화면 가 꼴과 같은 11칸 · 같은 차례(실적·예측 다음에 ◇ 기한 · 차이 · ─ Plan · 차이, 그 뒤 잔여일) — 칸 이름은 맨 아래 머리 줄
  test('the table has the window columns and server texts', () => {
    const set = milestonePages(M, stateFor('milestones'));
    render(<>{set.render(1, AT)}</>);
    const table = document.querySelector<HTMLElement>('.xp-tbl')!;
    expect(colNames(table)).toEqual(['상태', '마일스톤', '기한 종류', '실적·예측', '기한', '차이', 'Plan', '차이', '잔여일', '크리티컬', '사유']);
    const m2 = table.querySelector<HTMLElement>('tr[data-id="M2"]')!;
    expect(cells(m2)).toEqual([
      '▲ 지연 전망 · 2일', '골조 완료', '마일스톤 기한', '03.24', '03.22', '+2일 초과', '03.19', '+3일 지연', '19일', '', M.rows[1].reason,
    ]);
    // 기한 없는 줄(M1)은 기한 · 기한 대비 · 잔여일이 「—」 — Plan 날짜를 기한 칸에 쓰지 않는다
    const m1 = table.querySelector<HTMLElement>('tr[data-id="M1"]')!;
    expect(cells(m1).slice(2, 9)).toEqual(['Plan', '03.10', '—', '—', '03.05', '+3일 지연', '—']);
    // A4 가로에서 줄이지 않는다(칸 폭 합 ≤ 안쪽 폭)
    expect(table.closest<HTMLElement>('.xp-fit')!.style.transform).toBe('scale(1)');
  });

  test('eleven columns in the screen order under the two group heads', () => {
    render(<>{milestonePages(M, stateFor('milestones')).render(1, AT)}</>);
    const table = document.querySelector<HTMLElement>('.xp-tbl')!;
    const [groupRow, nameRow] = [...table.querySelectorAll<HTMLTableRowElement>('thead tr')];
    expect(nameRow.querySelectorAll('th')).toHaveLength(11);
    // 묶음 머리: 「◇ 기한 대비」는 기한 · 차이(5·6번째) 위, 「─ Plan 대비」는 Plan · 차이(7·8번째) 위 — 나머지 칸 위는 빈 머리
    const at: { text: string; from: number; span: number; scope: string | null }[] = [];
    let i = 0;
    for (const th of groupRow.querySelectorAll('th')) {
      at.push({ text: th.textContent ?? '', from: i, span: th.colSpan, scope: th.getAttribute('scope') });
      i += th.colSpan;
    }
    expect(i).toBe(11);
    expect(at.filter((g) => g.text)).toEqual([
      { text: '◇ 기한 대비', from: 4, span: 2, scope: 'colgroup' },
      { text: '─ Plan 대비', from: 6, span: 2, scope: 'colgroup' },
    ]);
    expect(groupRow.style.height).toBe(`${TG_H}px`);
    // 두 「차이」는 접근 이름이 묶음을 말한다(화면 표와 같다)
    expect(within(table).getByRole('columnheader', { name: '기한 대비 차이' })).toHaveTextContent('차이');
    expect(within(table).getByRole('columnheader', { name: 'Plan 대비 차이' })).toHaveTextContent('차이');
  });

  test('M1 prints dashes under 기한 대비 and +3일 지연 under Plan 대비', () => {
    const first = render(<>{milestonePages(M, stateFor('milestones')).render(1, AT)}</>);
    const table = document.querySelector<HTMLElement>('.xp-tbl')!;
    const m1 = cells(table.querySelector<HTMLElement>('tr[data-id="M1"]')!);
    const col = (n: number) => m1[n];
    // 서버 글 그대로: 기한 · 차이 = null → 「—」(kind 를 보지 않는다), Plan 대비 = plan_delta_text
    expect(M.rows[0].deadline_delta_text).toBeNull();
    expect([col(4), col(5)]).toEqual(['—', '—']);
    expect([col(6), col(7)]).toEqual(['03.05', M.rows[0].plan_delta_text]);
    expect(col(7)).toBe('+3일 지연');
    // 서버가 null 을 주면 「—」 — kind 가 plan 이 아니어도(다시 셈하지 않는다)
    const odd: MilestonesData = { ...M, rows: M.rows.map((r) => (r.id === 'M2' ? { ...r, plan: null, plan_delta: null, plan_delta_text: null } : r)) };
    first.unmount();
    render(<>{milestonePages(odd, stateFor('milestones')).render(1, AT)}</>);
    expect(cells(document.querySelector<HTMLElement>('tr[data-id="M2"]')!).slice(6, 8)).toEqual(['—', '—']);
  });

  test('the table still fits A4 landscape without scaling', () => {
    const set = milestonePages(M, stateFor('milestones'));
    render(<>{set.render(1, AT)}</>);
    const fit = document.querySelector<HTMLElement>('.xp-fit')!;
    const k = Number(/scale\(([\d.]+)\)/.exec(fit.style.transform)![1]);
    expect(k).toBe(1);
    const widths = [...fit.querySelectorAll('col')].map((c) => parseFloat(c.style.width));
    expect(widths).toHaveLength(11);
    expect(widths.reduce((a, b) => a + b, 0)).toBeLessThanOrEqual(set.box.innerW);
    // Fix round 1(R-31): 사유도 접게 되어 남는 폭을 이름 150 · 사유 186 으로 나눴다(brief 의 176 → 186)
    expect(widths.at(-1)).toBe(186);
  });

  // Fix round 1(R-31): 종이에는 풀이가 없어 사유도 끝까지 읽혀야 한다 — 말줄임(한 줄)이 아니라 띄어쓰기에서 접는다
  test('a 60-character reason is printed whole, wrapped at spaces', () => {
    const reason = '골조 공사 종료가 Plan 보다 3일 늦음 · 기초 공사 3일 지연(비로 타설 중지) · 자재 반입 지연(…';
    expect([...reason]).toHaveLength(60);
    // 사진 r2: 종이는 전문(reason_full)을 그린다 — 자료의 전문도 같은 글로
    const long: MilestonesData = { ...M, rows: M.rows.map((r) => (r.id === 'M2' ? { ...r, reason, reason_full: reason } : r)) };
    render(<>{milestonePages(long, stateFor('milestones')).render(1, AT)}</>);
    const cell = document.querySelector<HTMLElement>('tr[data-id="M2"] td:last-child')!;
    // 서버 글 그대로(화면이 자르거나 다시 쓰지 않는다), 접는 칸(is-wrap — 말줄임 없음 · 줄 수 제한 없음)
    expect(cell.textContent).toBe(reason);
    expect(cell).toHaveClass('is-wrap');
    expect(cell.style.webkitLineClamp).toBe('');
    // 사유의 바탕(반영된 지연 사건 · 선행 작업 경로)은 지연 분석 상자에 다 있다
    const box = document.querySelector<HTMLElement>('.xp-ms-box')!;
    expect(box).toHaveTextContent('비로 타설 중지');
    expect(box).toHaveTextContent('기초 공사');
  });

  // R-20 · R-31(종이): 이름 · 기한 종류 · 사유는 자르지 않고 띄어쓰기에서 접는다(keep-all). 쪽 나눔이 그 높이를 센다
  // Fix round 1: 수 · 상태 · 날짜 · 크리티컬 칸은 접지 않는다(nowrap — 낱말 가운데서 끊기지 않게) — 폭은 세 자리 일수가 드는 만큼
  // 사진 r2(R-31): 종이의 사유는 서버가 60자로 자른 reason 이 아니라 전문 reason_full 이다(엑셀과 같다)
  test('the full reason (reason_full) is printed, not the 60-character cut', () => {
    const full = '골조 공사 종료가 Plan 보다 3일 늦음 · 기초 공사 3일 지연(비로 타설 중지) · 자재 반입 지연(설계 변경 승인 미정임(시공사 확인 중))';
    expect([...full].length).toBeGreaterThan(60);
    const cut = `${[...full].slice(0, 59).join('')}…`;
    const long: MilestonesData = { ...M, rows: M.rows.map((r) => (r.id === 'M2' ? { ...r, reason: cut, reason_full: full } : r)) };
    render(<>{milestonePages(long, stateFor('milestones')).render(1, AT)}</>);
    expect(document.querySelector('tr[data-id="M2"] td:last-child')!.textContent).toBe(full);
  });

  // 사진 r2(R-31): 접힌 줄도 한 줄 줄과 같은 위아래 여백(TR_H − 줄 높이 14) — 줄 높이는 접힌 줄 수로 자라고, 그린 줄(tr)이 그 높이다
  test('a wrapped row is as tall as its line count plus the one-line padding, and is drawn at that height', () => {
    const full = '골조 공사 종료가 Plan 보다 3일 늦음 · 기초 공사 3일 지연(비로 타설 중지)';
    const data: MilestonesData = { ...M, rows: M.rows.map((r) => (r.id === 'M2' ? { ...r, reason: full, reason_full: full } : r)) };
    const heights = msRowHeights(data.rows);
    // 줄 수 n 이면 n × 14 + (TR_H − 14) — 한 줄(n = 1)이 TR_H
    for (const h of heights) expect((h - (TR_H - 14)) % 14, `${h}`).toBe(0);
    expect(heights[1]).toBeGreaterThanOrEqual(2 * 14 + (TR_H - 14));
    render(<>{milestonePages(data, stateFor('milestones')).render(1, AT)}</>);
    const drawn = data.rows.map((r) => parseFloat(document.querySelector<HTMLElement>(`tr[data-id="${r.id}"]`)!.style.height));
    expect(drawn).toEqual(heights);
  });

  test('names, kinds and reasons wrap; number-bearing and single-word cells stay on one line', () => {
    render(<>{milestonePages(M, stateFor('milestones')).render(1, AT)}</>);
    const m2 = document.querySelector<HTMLElement>('tr[data-id="M2"]')!;
    const wraps = [...m2.querySelectorAll('td')].map((c) => c.classList.contains('is-wrap'));
    expect(wraps).toEqual([false, true, true, false, false, false, false, false, false, false, true]);
    const rule = /\.xp-tbl td\.is-wrap\s*\{([^}]*)\}/.exec(css)?.[1] ?? '';
    expect(rule).toMatch(/white-space:\s*normal/);
    expect(rule).toMatch(/word-break:\s*keep-all/);
    expect(rule).toMatch(/text-overflow:\s*clip/);
  });

  // Fix round 1: 접지 않는 칸은 세 자리 일수 글이 어림(상한)으로 칸 안쪽(폭 − 여백 12)에 든다
  test('three-digit days fit their one-line columns by the upper-bound estimate', () => {
    const big = (r: MilestoneRow): MilestoneRow => ({
      ...r, status_text: '지연 전망 · 123일', deadline_delta_text: '+123일 초과', plan_delta_text: '+123일 지연', days_left: -123, critical: true,
    });
    const done = (r: MilestoneRow): MilestoneRow => ({ ...big(r), status_text: '완료 · 123일 지연', glyph: '✓', deadline_delta_text: '여유 123일', plan_delta_text: '123일 앞섬' });
    for (const make of [big, done]) {
      const { unmount } = render(<>{milestonePages({ ...M, rows: M.rows.map(make) }, stateFor('milestones')).render(1, AT)}</>);
      const widths = [...document.querySelectorAll<HTMLElement>('.xp-tbl col')].map((c) => parseFloat(c.style.width));
      for (const tr of document.querySelectorAll('tr[data-id]')) {
        [...tr.querySelectorAll('td')].forEach((td, i) => {
          if (!td.classList.contains('is-wrap')) expect(msTextW(td.textContent ?? ''), `${td.textContent}`).toBeLessThanOrEqual(widths[i] - 12);
        });
      }
      expect(document.querySelector('tr[data-id="M2"]')).toHaveTextContent('123일 지남');
      unmount();
    }
    expect(msTextW('크리티컬')).toBeLessThanOrEqual(60 - 12);
  });

  // Fix round 1 Minor 2: 어림은 상한 — 대문자 영문 30자 이름은 0.8em 으로 센 줄 수보다 적게 세지 않는다
  test('an upper-case 30-character name is counted at least as wide as 0.8em per letter', () => {
    const name = 'WWMMWWMMWWMMWWMMWWMMWWMMWWMMWW';
    expect(name).toHaveLength(30);
    render(<>{milestonePages(M, stateFor('milestones')).render(1, AT)}</>);
    const nameW = parseFloat(document.querySelectorAll<HTMLElement>('.xp-tbl col')[1].style.width);
    const lines = Math.ceil((30 * 0.8 * 11) / (nameW - 12));
    expect(lines).toBeGreaterThan(1);
    expect(msRowHeights([{ ...M.rows[1], name }])[0]).toBeGreaterThanOrEqual(lines * 14 + 2);
  });

  // Fix round 1(R-31): 긴 사유 · 긴 이름은 그 줄만 높이고, 쪽마다 든 줄의 높이 합이 표 자리를 넘지 않는다
  test('long reasons make taller rows and every page holds only what fits', () => {
    const reason = '골조 공사 종료가 Plan 보다 3일 늦음 · 기초 공사 3일 지연(비로 타설 중지) · 자재 반입 지연(…';
    const name = '지하 2층 기계실 및 전기실 골조 공사 완료 후 방수층 시공 검측';
    // 사진 r2: 종이는 전문(reason_full)을 그린다 — 자료의 전문도 같은 글로
    expect(msRowHeights(MANY.rows.slice(0, 1).map((r) => ({ ...r, reason: '자재', reason_full: '자재' })))).toEqual([TR_H]);
    const data: MilestonesData = { ...MANY, rows: MANY.rows.map((r, n) => ({ ...r, reason, reason_full: reason, name: n === 0 ? name : r.name })) };
    const heights = msRowHeights(data.rows);
    expect(Math.min(...heights)).toBeGreaterThanOrEqual(3 * 14 + 2); // 60자 사유는 186 칸에서 세 줄 이상
    const set = milestonePages(data, stateFor('milestones'));
    const flowH = layoutGroups(data, data.rows, flowSpan(data, 'all'), set.box.innerW, MS_LANE_H).height;
    const room1 = set.box.innerH - MS_SENT_H - flowH - 2 * MS_GAP - TH_H - TG_H, roomN = set.box.innerH - TH_H - TG_H;
    const { container } = render(<>{Array.from({ length: set.total }, (_, n) => <div key={n}>{set.render(n + 1, AT)}</div>)}</>);
    const pages = [...container.querySelectorAll<HTMLElement>('.xp-page')];
    const onPage = pages.map((p) => [...p.querySelectorAll('tr[data-id]')].map((r) => data.rows.findIndex((x) => x.id === r.getAttribute('data-id'))));
    expect(onPage.flat()).toEqual(data.rows.map((_, n) => n));
    onPage.forEach((idx, n) => {
      const used = idx.reduce((a, i) => a + heights[i], 0);
      expect(used).toBeLessThanOrEqual(n === 0 ? room1 : roomN);
      // 다음 줄 하나가 더 들어갈 자리는 없었다(쪽을 낭비하지 않는다)
      const next = idx.length ? idx[idx.length - 1] + 1 : 0;
      if (next < heights.length && idx.length) expect(used + heights[next]).toBeGreaterThan(n === 0 ? room1 : roomN);
    });
    expect(pages[0].querySelector('tr[data-id] td:nth-child(2)')).toHaveTextContent(name);
    expect(pages[0].querySelector('tr[data-id] td:last-child')!.textContent).toBe(reason);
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
    // Task 9: 머리가 묶음 머리 줄(TG_H)만큼 높다. Fix round 1(R-31): 줄 높이는 줄마다(사유가 접히면 높다)
    const body = msRowHeights(M.rows).reduce((a, h) => a + h, 0);
    expect(parseFloat(fit.parentElement!.style.height)).toBeCloseTo((TH_H + TG_H + body) * k, 3);
  });

  // controller 판정: 묶음 줄 높이는 화면 값 44(MS_LANE_H) · 흐름 높이는 layoutGroups 가 돌려준 값 — 1쪽 줄 수는 그 값으로 센다.
  test('the 19-milestone schedule: page one holds what fits under the grouped flow, every row once in table order', () => {
    const s = stateFor('milestones');
    const set = milestonePages(MANY, s);
    const flowH = layoutGroups(MANY, MANY.rows, flowSpan(MANY, 'all'), set.box.innerW, MS_LANE_H).height;
    expect(MS_LANE_H).toBe(44);
    // Task 9: 머리 = 칸 이름 줄 + 묶음 머리 줄. Fix round 1(R-31): 줄 높이는 줄마다(접히는 사유) — 높이 합이 1쪽 자리에 드는 데까지
    const room1 = set.box.innerH - MS_SENT_H - flowH - 2 * MS_GAP - TH_H - TG_H;
    let per1 = 0;
    for (let sum = 0, hs = msRowHeights(MANY.rows); per1 < hs.length && sum + hs[per1] <= room1; per1++) sum += hs[per1];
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
    // 이어지는 쪽도 머리 줄을 되풀이한다 — Task 9: 묶음 머리 줄도 쪽마다(칸 이름은 맨 아래 머리 줄)
    for (const p of pages) {
      const head = [...p.querySelectorAll('.xp-tbl thead tr')].map((r) => [...r.querySelectorAll('th')].map((h) => h.textContent).filter(Boolean));
      expect(head).toEqual([['◇ 기한 대비', '─ Plan 대비'], ['상태', '마일스톤', '기한 종류', '실적·예측', '기한', '차이', 'Plan', '차이', '잔여일', '크리티컬', '사유']]);
    }
  });
});
