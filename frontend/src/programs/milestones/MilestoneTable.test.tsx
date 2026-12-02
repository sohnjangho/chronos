// 고른 줄이 표의 고정 머리 밑에 가려지지 않게 보이는 곳으로 옮긴다(후속 판정 (c)).
// Task 5: 너비별 꼴 다섯(shape) — 칸 꾸러미 · 묶음 머리 「◇ 기한 대비」「─ Plan 대비」 · 좁은 꼴의 둘째 줄 · 칩.
import { render, screen, within } from '@testing-library/react';
import { afterEach, expect, test, vi } from 'vitest';
import { PLAN_TIP } from '../../shared/milestones/format';
import type { MilestonesData } from '../../shared/milestones/milestonesApi';
import { M, MANY } from '../../shared/milestones/testKit';
import css from './milestones-tab.css?raw';
import MilestoneTable from './MilestoneTable';
import { SHAPE_COLS, type Shape } from './shape';
import { initialTable } from './tableState';

const original = Element.prototype.scrollIntoView;
afterEach(() => {
  Element.prototype.scrollIntoView = original;
});

const show = (shape: Shape, data: MilestonesData = M) =>
  render(<MilestoneTable data={data} state={initialTable(data)} onState={() => {}} selected={null} onPick={() => {}} shape={shape} />);
const table = () => screen.getByRole('table', { name: '마일스톤 표' });
/** 표 머리의 줄들: 묶음 머리가 있으면 [묶음 머리 줄, 칸 이름 줄], 없으면 [칸 이름 줄]. */
const headRows = () => [...table().querySelectorAll('thead tr')] as HTMLElement[];
/** 칸 이름(머리 맨 아래 줄) 차례. */
const colNames = () => within(headRows().at(-1)!).getAllByRole('columnheader').map((h) => h.textContent);
/** 묶음 머리(scope colgroup): 글 · 묶는 칸 수 · 마우스 풀이. */
const groupHeads = () =>
  [...table().querySelectorAll('th[scope="colgroup"]')].map((h) => [h.textContent, (h as HTMLTableCellElement).colSpan, h.getAttribute('title')]);
const rowOf = (name: RegExp) => screen.getByRole('row', { name });
const cellsOf = (name: RegExp) => within(rowOf(name)).getAllByRole('cell').map((c) => c.textContent);

test('picking a row brings it into view below the sticky head', () => {
  const calls: { row: string | null; arg: unknown }[] = [];
  Element.prototype.scrollIntoView = vi.fn(function (this: Element, arg?: unknown) {
    calls.push({ row: this.getAttribute('data-row'), arg });
  });
  const props = { data: M, state: initialTable(M), onState: () => {}, onPick: () => {}, shape: 'a' as const };
  const { rerender } = render(<MilestoneTable {...props} selected={null} />);
  expect(calls).toEqual([]);
  rerender(<MilestoneTable {...props} selected="M3" />);
  expect(calls).toEqual([{ row: 'M3', arg: { block: 'nearest' } }]);
  // Task 5: `narrow` prop 을 지우고 판이 열렸을 때의 칸은 호출자가 `cols` 로 준다.
  rerender(<MilestoneTable {...props} selected="M3" cols={SHAPE_COLS.c} />); // 같은 줄이면 다시 옮기지 않는다
  expect(calls).toHaveLength(1);
  expect(css).toMatch(/\.ms-table tbody tr\s*\{[^}]*scroll-margin-top:/);
});

test('가: eleven columns under two group heads', () => {
  show('a');
  expect(colNames()).toEqual(['상태', '마일스톤', '기한 종류', '실적·예측', '기한', '차이', 'Plan', '차이', '잔여일', '크리티컬', '사유']);
  expect(groupHeads()).toEqual([
    ['◇ 기한 대비', 2, null],
    ['─ Plan 대비', 2, PLAN_TIP],
  ]);
  // 묶음 머리는 칸 이름 줄 위의 한 줄이고 colgroup 이 그 두 칸씩을 묶는다(scope="colgroup" 이 가리킬 묶음).
  expect(headRows()).toHaveLength(2);
  expect([...table().querySelectorAll('colgroup')].map((g) => g.querySelectorAll('col').length)).toEqual([4, 2, 2, 3]);
  expect(table().querySelector('th.ms-gh.is-deadline')).toHaveTextContent('◇ 기한 대비');
  expect(table().querySelector('th.ms-gh.is-plan')).toHaveTextContent('─ Plan 대비');
});

// 설계 1절의 문제: 한 줄에서 두 기준을 함께 — 기한 대비와 Plan 대비가 나란히. 기한 없는 줄(M1)은 기한 쪽만 「—」(kind 를 보지 않는다).
test('both deltas side by side: M2 +2일 초과 / +3일 지연, M1 — / +3일 지연', () => {
  show('a');
  expect(cellsOf(/골조 완료/).slice(4, 8)).toEqual(['03.22', '+2일 초과', '03.19', '+3일 지연']);
  expect(cellsOf(/기초 완료/).slice(4, 8)).toEqual(['—', '—', '03.05', '+3일 지연']);
  expect(cellsOf(/준공/).slice(4, 8)).toEqual(['04.09', '여유 7일', '03.26', '+3일 지연']);
  // 색은 기한 쪽만 수의 부호로(Plan 쪽은 회색 기준) — 글이 늘 함께 간다.
  expect(within(rowOf(/골조 완료/)).getAllByRole('cell')[5]).toHaveClass('is-late');
  expect(within(rowOf(/골조 완료/)).getAllByRole('cell')[7]).not.toHaveClass('is-late');
});

test('나: nine columns without 잔여일 and 사유; the row title carries the whole reason', () => {
  show('b');
  expect(colNames()).toEqual(['상태', '마일스톤', '기한 종류', '실적·예측', '기한', '차이', 'Plan', '차이', '크리티컬']);
  expect(groupHeads().map((g) => g[0])).toEqual(['◇ 기한 대비', '─ Plan 대비']);
  expect(rowOf(/골조 완료/)).toHaveAttribute('title', M.rows[1].reason_full);
});

test('다: seven columns with both group heads', () => {
  show('c');
  expect(colNames()).toEqual(['상태', '마일스톤', '실적·예측', '기한', '차이', 'Plan', '차이']);
  expect(groupHeads().map((g) => g.slice(0, 2))).toEqual([['◇ 기한 대비', 2], ['─ Plan 대비', 2]]);
  expect(rowOf(/골조 완료/)).toHaveAttribute('title', M.rows[1].reason_full);
});

test('라: four columns and a second line with the dates', () => {
  show('d');
  expect(colNames()).toEqual(['상태', '마일스톤', '차이', '차이']);
  expect(groupHeads()).toEqual([
    ['◇ 기한', 1, null],
    ['─ Plan', 1, PLAN_TIP],
  ]);
  expect(cellsOf(/골조 완료/)).toEqual(['▲ 지연 전망 · 2일', '골조 완료기한 3/22 · 예측 3/24', '+2일 초과', '+3일 지연']);
  expect(cellsOf(/기초 완료/)).toEqual(['▲ 지연 전망 · 3일', '기초 완료Plan 3/5 · 예측 3/10', '—', '+3일 지연']);
  expect(within(rowOf(/골조 완료/)).getByText('기한 3/22 · 예측 3/24')).toHaveClass('ms-name-sub');
});

test('마: two columns, the second line carries both bases', () => {
  show('e');
  expect(colNames()).toEqual(['상태', '마일스톤']);
  expect(groupHeads()).toEqual([]);
  expect(headRows()).toHaveLength(1);
  expect(within(rowOf(/골조 완료/)).getByText('◇ +2일 초과 · ─ +3일 지연')).toHaveClass('ms-name-sub');
  expect(within(rowOf(/기초 완료/)).getByText('─ +3일 지연')).toHaveClass('ms-name-sub');
});

test('the caller may hand its own columns (an open panel) and the group heads follow them', () => {
  render(<MilestoneTable data={M} state={initialTable(M)} onState={() => {}} selected={null} onPick={() => {}} shape="a" cols={SHAPE_COLS.c} />);
  expect(colNames()).toEqual(['상태', '마일스톤', '실적·예측', '기한', '차이', 'Plan', '차이']);
  expect(groupHeads().map((g) => g.slice(0, 2))).toEqual([['◇ 기한 대비', 2], ['─ Plan 대비', 2]]);
});

test('narrow shapes show glyph-and-count chips with the full words as the accessible name', () => {
  show('c');
  const chip = screen.getByRole('button', { name: '▲ 지연 전망 2' });
  expect(chip).toHaveTextContent(/^▲ 2$/);
  expect(chip).toHaveAttribute('title', '▲ 지연 전망 2');
  expect(screen.getByRole('button', { name: '◐ 여유 부족 1' })).toHaveTextContent(/^◐ 1$/);
  expect(screen.getByRole('button', { name: '모두 3' })).toHaveTextContent(/^모두 3$/);
  const seg = screen.getByRole('group', { name: '기한 종류로 거르기' });
  expect(within(seg).getAllByRole('button').map((b) => b.textContent)).toEqual(['기한만', '모두']);
  expect(within(seg).getByRole('button', { name: '기한만' })).toHaveAttribute('title', '기한 있는 것만');
  expect(screen.getByRole('searchbox', { name: '마일스톤 찾기' })).toBeInTheDocument();
});

test('wide shapes keep the whole chip words', () => {
  show('b');
  expect(screen.getByRole('button', { name: '▲ 지연 전망 2' })).toHaveTextContent(/^▲ 지연 전망 2$/);
  expect(within(screen.getByRole('group', { name: '기한 종류로 거르기' })).getAllByRole('button').map((b) => b.textContent)).toEqual(['기한 있는 것만', '모두']);
});

// 긴 목록 = 묶음 + 찾기: 좁은 꼴에서도 묶음 머리 줄 · 위험한 묶음 펼침 · 찾기 칸 · 모두 펼치기/접기가 남는다.
test('MANY at 라 keeps grouping, search and risky groups open', () => {
  show('d', MANY);
  const heads = within(table()).getAllByRole('button').filter((b) => b.hasAttribute('aria-expanded'));
  expect(heads.map((b) => [b.textContent, b.getAttribute('aria-expanded')])).toEqual([
    ['골조', 'true'], ['외장', 'true'], ['토공', 'false'], ['기초', 'false'], ['지하', 'false'],
  ]);
  expect(table().querySelectorAll('tr[data-row]')).toHaveLength(7);
  expect(within(table()).getByText('4개 · 지연 전망 3 · 여유 부족 1').closest('th')).toHaveAttribute('colspan', '4');
  expect(screen.getByRole('searchbox', { name: '마일스톤 찾기' })).toBeInTheDocument();
  expect(screen.getByRole('button', { name: '모두 펼치기' })).toBeInTheDocument();
});

// 넘침 없음: 꼴마다 고정 칸 폭의 합이 그 꼴의 가장 좁은 폭(경계) 안 — 이름 칸이 남는 폭을 받는다. 표 자체의 최소 폭은 없다.
test('fixed widths of each shape fit inside its narrowest width and leave room for the name', () => {
  for (const [shape, min, room] of [['a', 1200, 160], ['b', 860, 160], ['c', 580, 80], ['d', 360, 60], ['e', 200, 60]] as const) {
    const { unmount } = show(shape);
    const widths = [...table().querySelectorAll('col')].map((c) => parseFloat((c as HTMLElement).style.width) || 0);
    const nameAt = SHAPE_COLS[shape].indexOf('name');
    expect(widths[nameAt]).toBe(0); // 이름 칸은 폭을 주지 않는다(남는 폭)
    expect(widths.reduce((a, b) => a + b, 0)).toBeLessThanOrEqual(min - 2 - room);
    unmount();
  }
  expect(css).not.toMatch(/\.ms-table\s*\{[^}]*min-width:\s*\d/);
});
