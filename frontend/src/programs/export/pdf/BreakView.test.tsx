import { fireEvent, render, screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { useMemo, useState } from 'react';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { useCurrentSchedule } from '../../../os/currentSchedule';
import { ROW_H } from '../../../shared/gantt/Bars';
import { HEADER_H } from '../../../shared/gantt/Header';
import { NO_MARKS } from '../../../shared/gantt/marks';
import { makeView } from '../../../shared/schedule/testKit';
import Export from '../Export';
import StepOptions from '../StepOptions';
import { pdfState, setup } from '../testKit';
import exportCss from '../export.css?raw';
import { BreakView } from './BreakView';
import { exportRows, leftWidth } from './ganttModel';
import { planGantt, type GanttPages, type PageBox } from './paginate';

// 가상 일정 「5층 사무동 신축」(줄 15개) · 기간 2027-03-01(월) ~ 2027-09-30 · 주 단위(12px/일).
// 차트 자리 1100px → 한 쪽 91일(13주): 3.1~5.30 · 5.31~8.29 · 8.30~9.30 — 쪽 경계는 월요일이라 쪽은 일요일에 끝난다.
const view = makeView();
const rows = exportRows(view, { groupBy: 'wbs', collapsed: [], expandAll: false });
const RANGE = { start: '2027-03-01', end: '2027-09-30' };
const PX = 12;
const boxOf = (perPage: number): PageBox => {
  const innerW = leftWidth([]) + 1100, innerH = HEADER_H + perPage * ROW_H;
  return { w: innerW, h: innerH, margin: 0, innerW, innerH };
};
const TALL = boxOf(20); // 줄 15개가 한 쪽에 — 쪽 3장(가로로만 나뉨)
const SHORT = boxOf(4); // 한 쪽 4줄 — 줄 띠 4개 × 기간 띠 3개

let last: GanttPages;
let calls: { rows: number[][]; dates: string[][]; auto: number };

/** 창의 옵션처럼 옮긴 경계를 쥐고 planGantt 로 다시 나눠 BreakView 에 넘긴다. */
function Harness({ box, range = RANGE }: { box: PageBox; range?: { start: string; end: string } }) {
  const [rowCuts, setRowCuts] = useState<number[]>([]);
  const [dateCuts, setDateCuts] = useState<string[]>([]);
  const plan = useMemo(
    () => planGantt({ rowCount: rows.length, range, box, leftW: leftWidth([]), headH: HEADER_H, rowH: ROW_H, unit: 'week', fitWidth: false, rowCuts, dateCuts }) as GanttPages,
    [box, range, rowCuts, dateCuts],
  );
  last = plan;
  return (
    <>
    {/* 창의 옵션이 바뀌어 경계가 비워진 것처럼(BreakView 밖에서) */}
    <button type="button" onClick={() => (setRowCuts([]), setDateCuts([]))}>
      밖에서 비우기
    </button>
    <BreakView
      view={view}
      rows={rows}
      marks={NO_MARKS}
      plan={plan}
      box={box}
      onRowCuts={(c) => {
        calls.rows.push(c);
        setRowCuts(c);
      }}
      onDateCuts={(c) => {
        calls.dates.push(c);
        setDateCuts(c);
      }}
      onAuto={() => {
        calls.auto += 1;
        setRowCuts([]);
        setDateCuts([]);
      }}
    />
    </>
  );
}

const labels = () => [...document.querySelectorAll('.xp-brk-label')].map((l) => l.textContent);
const attrs = (el: HTMLElement, ...names: string[]) => names.map((n) => el.getAttribute(n));
const sep = (name: string) => screen.getByRole('separator', { name });
/** 경계 손잡이를 끈다(창 전체의 pointermove·pointerup 으로 따라간다 — 보기 배율은 jsdom 에서 1). */
function drag(el: HTMLElement, dx: number, dy: number) {
  fireEvent.pointerDown(el, { clientX: 500, clientY: 300, button: 0 });
  fireEvent.pointerMove(document.body, { clientX: 500 + dx / 2, clientY: 300 + dy / 2 });
  fireEvent.pointerMove(document.body, { clientX: 500 + dx, clientY: 300 + dy });
  fireEvent.pointerUp(document.body, { clientX: 500 + dx, clientY: 300 + dy });
}

beforeEach(() => {
  calls = { rows: [], dates: [], auto: 0 };
});

describe('쪽 나눔 보기', () => {
  it('쪽 경계선과 쪽 이름표를 그린다', () => {
    render(<Harness box={TALL} />);
    expect(last.pages).toHaveLength(3);
    const seps = screen.getAllByRole('separator');
    expect(seps).toHaveLength(2); // 세로 경계 2개, 줄 경계 없음
    expect(seps.map((s) => s.getAttribute('aria-label'))).toEqual(['1쪽과 2쪽 사이 주 경계', '2쪽과 3쪽 사이 주 경계']);
    seps.forEach((s) => {
      expect(s.getAttribute('aria-orientation')).toBe('vertical');
      expect(s.tabIndex).toBe(0);
    });
    expect(labels()).toEqual(['1쪽 · 3.1 ~ 5.30', '2쪽 · 5.31 ~ 8.29', '3쪽 · 8.30 ~ 9.30']);
    // 전체 간트는 한 번(왼쪽 표 + 날짜 머리 + 모든 줄)
    expect(document.querySelectorAll('.xp-brk-draw .xp-left [data-row]')).toHaveLength(rows.length);
    expect(document.querySelectorAll('.xp-brk-draw .gantt-header')).toHaveLength(1);
  });

  it('세로 경계를 한 주 앞으로 옮기면 쪽이 다시 나뉜다', () => {
    render(<Harness box={TALL} />);
    fireEvent.keyDown(sep('1쪽과 2쪽 사이 주 경계'), { key: 'ArrowLeft' });
    expect(calls.dates).toEqual([['2027-05-24']]);
    expect(labels()).toEqual(['1쪽 · 3.1 ~ 5.23', '2쪽 · 5.24 ~ 8.22', '3쪽 · 8.23 ~ 9.30']);
    // 끌어서: 둘째 경계(8.23)를 2주 앞으로 — 앞 경계는 그대로 남는다
    drag(sep('2쪽과 3쪽 사이 주 경계'), -14 * PX, 0);
    expect(calls.dates.at(-1)).toEqual(['2027-05-24', '2027-08-09']);
    expect(labels()).toEqual(['1쪽 · 3.1 ~ 5.23', '2쪽 · 5.24 ~ 8.8', '3쪽 · 8.9 ~ 9.30']);
    // 월요일 사이에 놓으면 가까운 월요일로(5.24 + 4일 = 금 5.28 → 5.31) — 그 뒤의 옮긴 경계(8.9)는 자동으로
    drag(sep('1쪽과 2쪽 사이 주 경계'), 4 * PX, 0);
    expect(calls.dates.at(-1)).toEqual(['2027-05-31']);
    expect(screen.getByRole('status')).toHaveTextContent('이 뒤의 옮긴 경계 1개는 자동으로 돌아갔습니다');
  });

  it('가로 경계를 옮겨도 줄이 빠지지 않는다', () => {
    render(<Harness box={SHORT} />);
    expect(last.rows).toEqual([{ first: 0, last: 3 }, { first: 4, last: 7 }, { first: 8, last: 11 }, { first: 12, last: 14 }]);
    expect(screen.getAllByRole('separator', { name: /줄 경계/ })).toHaveLength(3);
    // 1쪽 띠 → 2쪽 띠(기간 띠가 셋이라 4쪽): 「1쪽과 4쪽 사이 줄 경계」
    const first = sep('1쪽과 4쪽 사이 줄 경계');
    expect(first.getAttribute('aria-orientation')).toBe('horizontal');
    drag(first, 0, -2 * ROW_H); // 두 줄 위로
    expect(calls.rows).toEqual([[2]]);
    const flat = last.rows.flatMap((b) => Array.from({ length: b.last - b.first + 1 }, (_, k) => b.first + k));
    expect(flat).toEqual(Array.from({ length: rows.length }, (_, k) => k));
    fireEvent.keyDown(sep('1쪽과 4쪽 사이 줄 경계'), { key: 'ArrowDown' });
    expect(calls.rows.at(-1)).toEqual([3]);
    const flat2 = last.rows.flatMap((b) => Array.from({ length: b.last - b.first + 1 }, (_, k) => b.first + k));
    expect(flat2).toEqual(Array.from({ length: rows.length }, (_, k) => k));
  });

  it('경계를 옮기면 그 뒤의 옮긴 경계는 자동으로 돌아가고 그것을 알린다', () => {
    render(<Harness box={SHORT} />);
    fireEvent.keyDown(sep('4쪽과 7쪽 사이 줄 경계'), { key: 'ArrowUp' }); // 둘째 경계 8 → 7
    expect(calls.rows).toEqual([[4, 7]]);
    expect(screen.queryByText(/자동으로 돌아갔습니다/)).toBeNull();
    // 끄는 동안 뒤 경계들은 흐리게(옮기면 다시 나뉜다)
    const firstSep = sep('1쪽과 4쪽 사이 줄 경계');
    fireEvent.pointerDown(firstSep, { clientX: 500, clientY: 300, button: 0 });
    fireEvent.pointerMove(document.body, { clientX: 500, clientY: 300 - ROW_H });
    expect(sep('4쪽과 7쪽 사이 줄 경계')).toHaveClass('is-after');
    expect(firstSep).not.toHaveClass('is-after');
    fireEvent.pointerUp(document.body, { clientX: 500, clientY: 300 - ROW_H });
    expect(calls.rows.at(-1)).toEqual([3]);
    expect(screen.getByRole('status')).toHaveTextContent('이 뒤의 옮긴 경계 1개는 자동으로 돌아갔습니다');
    expect(sep('4쪽과 7쪽 사이 줄 경계')).not.toHaveClass('is-after');
    // 고침 1회차: 같은 경계를 이어서 옮기는 동안은 알림이 남고, 다른 경계를 옮기면 내린다
    fireEvent.keyDown(sep('1쪽과 4쪽 사이 줄 경계'), { key: 'ArrowUp' });
    expect(calls.rows.at(-1)).toEqual([2]);
    expect(screen.getByRole('status')).toHaveTextContent('이 뒤의 옮긴 경계 1개는 자동으로 돌아갔습니다');
    fireEvent.keyDown(sep('1쪽과 2쪽 사이 주 경계'), { key: 'ArrowLeft' });
    expect(screen.getByRole('status')).toHaveTextContent('');
  });

  it('한 쪽에 들어가는 데보다 뒤로는 옮겨지지 않는다', () => {
    render(<Harness box={SHORT} />);
    // 꽉 찬 띠의 경계는 뒤로 가지 않는다(부르지도 않는다)
    fireEvent.keyDown(sep('1쪽과 4쪽 사이 줄 경계'), { key: 'ArrowDown' });
    fireEvent.keyDown(sep('1쪽과 2쪽 사이 주 경계'), { key: 'ArrowRight' });
    expect(calls).toEqual({ rows: [], dates: [], auto: 0 });
    // 2주 앞으로 옮긴 뒤 10주 뒤로 끌면 — 끄는 동안 안내선은 놓일 자리(5.31)에 달라붙고, 놓으면 거기로
    fireEvent.keyDown(sep('1쪽과 2쪽 사이 주 경계'), { key: 'ArrowLeft' });
    fireEvent.keyDown(sep('1쪽과 2쪽 사이 주 경계'), { key: 'ArrowLeft' });
    expect(calls.dates.at(-1)).toEqual(['2027-05-17']);
    const s = sep('1쪽과 2쪽 사이 주 경계');
    fireEvent.pointerDown(s, { clientX: 500, clientY: 300, button: 0 });
    fireEvent.pointerMove(document.body, { clientX: 500 + 70 * PX, clientY: 300 });
    expect(document.querySelector('.xp-brk-guide')!.getAttribute('data-at')).toBe('2027-05-31');
    fireEvent.pointerUp(document.body, { clientX: 500 + 70 * PX, clientY: 300 });
    expect(calls.dates.at(-1)).toEqual(['2027-05-31']);
    expect(labels().slice(0, 2)).toEqual(['1쪽 · 3.1 ~ 5.30', '2쪽 · 5.31 ~ 8.29']);
    expect(document.querySelector('.xp-brk-guide')).toBeNull();
    // 줄: 한 줄 위로 옮긴 뒤 5줄 아래로 끌어도 한 쪽 4줄까지
    drag(sep('1쪽과 4쪽 사이 줄 경계'), 0, -ROW_H);
    drag(sep('1쪽과 4쪽 사이 줄 경계'), 0, 5 * ROW_H);
    expect(calls.rows.at(-1)).toEqual([4]);
    expect(last.rows[0]).toEqual({ first: 0, last: 3 });
  });

  it('[자동으로] 는 처음 나눔으로 되돌린다', async () => {
    render(<Harness box={SHORT} />);
    const before = labels();
    const auto = screen.getByRole('button', { name: '자동으로' });
    expect(auto).toBeDisabled(); // 옮긴 경계가 없다
    fireEvent.keyDown(sep('1쪽과 2쪽 사이 주 경계'), { key: 'ArrowLeft' });
    fireEvent.keyDown(sep('1쪽과 4쪽 사이 줄 경계'), { key: 'ArrowUp' });
    expect(labels()).not.toEqual(before);
    expect(auto).toBeEnabled();
    await userEvent.click(auto);
    expect(calls.auto).toBe(1);
    expect(labels()).toEqual(before);
    expect(last.rows[1].first).toBe(4);
  });
});

// 고침 1회차(검토 Minor 2·4·5·6·7)
describe('쪽 나눔 보기 · 고침', () => {
  it('경계는 지금 자리와 옮길 수 있는 범위를 읽어 준다(aria-valuenow·valuetext)', () => {
    render(<Harness box={SHORT} />);
    const d = sep('1쪽과 2쪽 사이 주 경계'); // 5.31 = 3.1 부터 91일 · 앞 경계 + 1주 ~ 한 쪽(13주)
    expect(attrs(d, 'aria-valuenow', 'aria-valuemin', 'aria-valuemax', 'aria-valuetext')).toEqual(['91', '7', '91', '2027.05.31 부터']);
    const r = sep('1쪽과 4쪽 사이 줄 경계'); // 5번째 줄 · 2~5번째 줄
    expect(attrs(r, 'aria-valuenow', 'aria-valuemin', 'aria-valuemax', 'aria-valuetext')).toEqual(['5', '2', '5', `5번째 줄(${rows[4].activity?.name ?? rows[4].label})부터`]);
    fireEvent.keyDown(r, { key: 'ArrowUp' });
    expect(sep('1쪽과 4쪽 사이 줄 경계').getAttribute('aria-valuenow')).toBe('4');
  });

  it('잡는 띠는 16px 이상', () => {
    render(<Harness box={SHORT} />);
    expect(parseFloat(sep('1쪽과 4쪽 사이 줄 경계').style.height)).toBeGreaterThanOrEqual(16);
    expect(parseFloat(sep('1쪽과 2쪽 사이 주 경계').style.width)).toBeGreaterThanOrEqual(16);
  });

  it('작게 그린 상태(배율 1 미만)에서도 끈 만큼 옮겨진다', () => {
    const real = Object.getOwnPropertyDescriptor(Element.prototype, 'clientWidth')!;
    Object.defineProperty(Element.prototype, 'clientWidth', {
      configurable: true,
      get(this: HTMLElement) {
        return this.classList.contains('xp-brk-scroll') ? 600 : 0;
      },
    });
    try {
      render(<Harness box={TALL} />);
      const k = Number(/scale\(([\d.]+)\)/.exec(document.querySelector<HTMLElement>('.xp-brk-draw')!.style.transform)![1]);
      expect(k).toBeCloseTo((600 - 32) / (leftWidth([]) + 214 * PX), 5);
      drag(sep('1쪽과 2쪽 사이 주 경계'), -14 * PX * k, 0);
      expect(calls.dates).toEqual([['2027-05-17']]);
    } finally {
      Object.defineProperty(Element.prototype, 'clientWidth', real);
    }
  });

  it('좁은 쪽 칸에서는 이름표를 쪽 번호만', () => {
    render(<Harness box={TALL} range={{ start: '2027-03-01', end: '2027-09-03' }} />); // 마지막 띠 8.30 ~ 9.3(5일 · 60px)
    expect(labels()).toEqual(['1쪽 · 3.1 ~ 5.30', '2쪽 · 5.31 ~ 8.29', '3쪽']);
    expect(document.querySelectorAll('.xp-brk-label')[2].getAttribute('title')).toBe('3쪽 · 8.30 ~ 9.3');
  });

  it('「자동으로 돌아갔습니다」 알림은 경계가 밖에서 바뀌면 내려간다', async () => {
    render(<Harness box={SHORT} />);
    fireEvent.keyDown(sep('4쪽과 7쪽 사이 줄 경계'), { key: 'ArrowUp' });
    fireEvent.keyDown(sep('1쪽과 4쪽 사이 줄 경계'), { key: 'ArrowUp' });
    expect(screen.getByRole('status')).toHaveTextContent('이 뒤의 옮긴 경계 1개는 자동으로 돌아갔습니다');
    await userEvent.click(screen.getByRole('button', { name: '밖에서 비우기' }));
    expect(screen.getByRole('status')).toHaveTextContent('');
  });
});

describe('쪽 나눔 보기 · 창', () => {
  beforeEach(() => {
    setup();
    vi.stubGlobal('print', vi.fn());
  });
  afterEach(() => {
    vi.unstubAllGlobals();
    useCurrentSchedule.setState({ current: null });
  });

  const foot = () => screen.getByRole('group', { name: '내보내기 단추' });
  const subOfShown = () => document.querySelector('.xp-pv-main .xp-page-sub')!.textContent;

  it('옮긴 경계는 쪽 미리보기에도 쓰이고, 용지를 바꾸면 옮긴 경계가 비워진다', async () => {
    render(<Export windowId="w1" params={{ id: '3', target: 'gantt', format: 'pdf' }} />);
    await waitFor(() => expect(foot()).toHaveTextContent(/A3 가로 \d+쪽/));
    const pagesBefore = foot().textContent;
    const firstSub = subOfShown();
    const viewSeg = screen.getByRole('group', { name: '보기' });
    await userEvent.click(within(viewSeg).getByRole('button', { name: '쪽 나눔' }));
    fireEvent.keyDown(sep('1쪽과 2쪽 사이 주 경계'), { key: 'ArrowLeft' });
    // 쪽별로 돌아가면 1쪽이 한 주 짧다
    await userEvent.click(within(screen.getByRole('group', { name: '보기' })).getByRole('button', { name: '쪽별' }));
    expect(subOfShown()).not.toBe(firstSub);
    const end = (t: string) => /~ (\d{4}\.\d{2}\.\d{2})/.exec(t)![1];
    const day = (d: string) => Date.parse(d.replace(/\./g, '-'));
    expect((day(end(firstSub!)) - day(end(subOfShown()!))) / 86_400_000).toBe(7);
    const movedSub = subOfShown();
    const movedFoot = foot().textContent;
    // 용지를 바꾸면 옮긴 경계를 비우고 한 줄로 알린다
    await userEvent.click(within(screen.getByRole('group', { name: '용지' })).getByRole('button', { name: 'A4' }));
    expect(screen.getByText(/옮긴 쪽 경계를 비웠습니다/)).toBeInTheDocument();
    expect(foot()).toHaveTextContent('A4 가로');
    // [경계와 방금 바꾼 옵션을 되돌리기] — 용지도 A3 로, 옮긴 경계도 그대로
    await userEvent.click(screen.getByRole('button', { name: '경계와 방금 바꾼 옵션을 되돌리기' }));
    expect(within(screen.getByRole('group', { name: '용지' })).getByRole('button', { name: 'A3' })).toHaveAttribute('aria-pressed', 'true');
    expect(screen.queryByText(/옮긴 쪽 경계를 비웠습니다/)).toBeNull();
    expect(foot().textContent).toBe(movedFoot);
    expect(subOfShown()).toBe(movedSub);
    // 다시 비우고 다른 옵션을 또 바꾸면 되돌리기는 사라진다
    await userEvent.click(within(screen.getByRole('group', { name: '용지' })).getByRole('button', { name: 'A4' }));
    await userEvent.click(within(screen.getByRole('group', { name: '용지' })).getByRole('button', { name: 'A3' }));
    expect(screen.queryByRole('button', { name: '경계와 방금 바꾼 옵션을 되돌리기' })).toBeNull();
    expect(foot().textContent).toBe(pagesBefore);
    expect(subOfShown()).toBe(firstSub);
  });

  it('여백은 입력이 끝났을 때(blur·Enter) 반영한다', async () => {
    const set = vi.fn();
    render(<StepOptions state={pdfState()} label="간트" set={set} onRange={() => {}} />);
    const box = screen.getByRole('spinbutton', { name: '여백(mm)' });
    await userEvent.clear(box);
    await userEvent.type(box, '15');
    expect(box).toHaveValue(15);
    expect(set).not.toHaveBeenCalled();
    await userEvent.tab();
    expect(set).toHaveBeenCalledTimes(1);
    expect(set).toHaveBeenLastCalledWith({ marginMm: 15 });
    await userEvent.clear(box);
    await userEvent.type(box, '40{Enter}');
    expect(set).toHaveBeenLastCalledWith({ marginMm: 30 }); // 0~30 으로 자른다
    expect(box).toHaveValue(30);
  });
});

// Task 18 전체 확인: 어두운 테마에서 쪽별 미리보기의 종이는 밝은데 쪽 나눔 보기의 그림은 어두웠다 — 쪽 나눔 보기도 종이(인쇄와 같은 색)를 보인다.
describe('쪽 나눔 보기 · 어두운 테마', () => {
  it('쪽 나눔 보기의 판(.xp-brk-sheet)도 쪽(.xp-page)과 같은 밝은 토큰을 받는다', () => {
    const rule = /:root\[data-theme='dark'\] \.xp-page,\s*:root\[data-theme='dark'\] \.xp-brk-sheet \{([^}]*)\}/.exec(exportCss);
    expect(rule).not.toBeNull();
    expect(rule![1]).toContain('--bg-panel: #ffffff;');
    expect(rule![1]).toContain('color-scheme: light;');
  });
});
