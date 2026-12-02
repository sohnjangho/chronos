// 고른 줄이 표의 고정 머리 밑에 가려지지 않게 보이는 곳으로 옮긴다(후속 판정 (c)).
// Task 5: 너비별 꼴 다섯(shape) — 칸 꾸러미 · 묶음 머리 「◇ 기한 대비」「─ Plan 대비」 · 좁은 꼴의 둘째 줄 · 칩.
import { render, screen, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { useState } from 'react';
import { afterEach, expect, test, vi } from 'vitest';
import { PLAN_TIP } from '../../../shared/milestones/format';
import type { MilestonesData } from '../../../shared/milestones/milestonesApi';
import { M, MANY } from '../../../shared/milestones/testKit';
import css from './milestone-widget.css?raw';
import MilestoneTable from './MilestoneTable';
import { SHAPE_COLS, type ColKey, type Shape } from './shape';
import { initialTable, type TableState } from './tableState';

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

// Task 6(설계 5-5 · M-4): scrollIntoView 는 보드까지 움직일 수 있어 표 몸통 상자의 scrollTop 만 옮긴다(tableScroll.ts) —
// 그래서 scrollIntoView 가 불렸는지 대신 상자의 scrollTop 을 본다. 고정 머리 높이는 머리(thead)를 재어 넘기므로 CSS 의
// scroll-margin-top 은 지웠다. 꼴이 바뀌어 줄 높이가 달라지면 고른 줄로 다시 옮긴다(M-4).
test('picking a row scrolls the table box only, below the sticky head, and again when the shape changes', () => {
  Element.prototype.scrollIntoView = vi.fn();
  const rect = (top: number, height: number) => ({ top, bottom: top + height, left: 0, right: 0, width: 0, height, x: 0, y: top, toJSON: () => ({}) });
  let m3Top = 400;
  vi.spyOn(HTMLElement.prototype, 'getBoundingClientRect').mockImplementation(function (this: HTMLElement) {
    if (this.classList.contains('ms-table-box')) return rect(100, 200);
    return this.dataset.row === 'M3' ? rect(m3Top, 36) : rect(0, 0);
  });
  const props = { data: M, state: initialTable(M), onState: () => {}, onPick: () => {}, shape: 'a' as const };
  const { container, rerender } = render(<MilestoneTable {...props} selected={null} />);
  const box = container.querySelector<HTMLElement>('.ms-table-box')!;
  Object.defineProperty(box, 'clientHeight', { value: 200 });
  expect(box.scrollTop).toBe(0);
  rerender(<MilestoneTable {...props} selected="M3" />);
  expect(box.scrollTop).toBe(436 - 300);
  rerender(<MilestoneTable {...props} selected="M3" />); // 같은 줄 · 같은 꼴이면 다시 옮기지 않는다
  expect(box.scrollTop).toBe(136);
  m3Top = 500; // 라 꼴: 두 줄 행이 되어 고른 줄이 밀려 내려간다
  rerender(<MilestoneTable {...props} shape="d" selected="M3" />);
  expect(box.scrollTop).toBe(136 + 236);
  expect(Element.prototype.scrollIntoView).not.toHaveBeenCalled();
  expect(css).not.toMatch(/scroll-margin-top/);
  vi.restoreAllMocks();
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
  // Fix round 1(R-18 ①): 줄 title 은 사유만이 아니라 숨은 칸 모두(아래 test.each) — 사유가 그 안에 있다.
  expect(rowOf(/골조 완료/).getAttribute('title')).toContain(`사유: ${M.rows[1].reason_full}`);
});

test('다: seven columns with both group heads', () => {
  show('c');
  expect(colNames()).toEqual(['상태', '마일스톤', '실적·예측', '기한', '차이', 'Plan', '차이']);
  expect(groupHeads().map((g) => g.slice(0, 2))).toEqual([['◇ 기한 대비', 2], ['─ Plan 대비', 2]]);
  // Fix round 1(R-18 ①): 줄 title 은 사유만이 아니라 숨은 칸 모두(아래 test.each) — 사유가 그 안에 있다.
  expect(rowOf(/골조 완료/).getAttribute('title')).toContain(`사유: ${M.rows[1].reason_full}`);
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
  // 사진 r2: 둘째 줄은 값마다 조각(값 가운데서 줄을 바꾸지 않는다) — 글은 둘째 줄 전체로 본다
  expect(rowOf(/골조 완료/).querySelector('.ms-name-sub')).toHaveTextContent('기한 3/22 · 예측 3/24');
});

test('마: two columns, the second line carries both bases', () => {
  show('e');
  expect(colNames()).toEqual(['상태', '마일스톤']);
  expect(groupHeads()).toEqual([]);
  expect(headRows()).toHaveLength(1);
  // 사진 r2: 둘째 줄은 값마다 조각(값 가운데서 줄을 바꾸지 않는다) — 글은 둘째 줄 전체로 본다
  expect(rowOf(/골조 완료/).querySelector('.ms-name-sub')).toHaveTextContent('◇ +2일 초과 · ─ +3일 지연');
  // Task 6 fix round 1(M-2): 기한 없는 줄도 ◇ 조각을 「—」로 남긴다.
  expect(rowOf(/기초 완료/).querySelector('.ms-name-sub')).toHaveTextContent('◇ — · ─ +3일 지연');
});

// 사진 r2: 마 꼴 둘째 줄이 값 가운데서 끊겼다(「+3일 / 지연」 · 「지 / 연」) — 값 하나는 줄바꿈 없는 조각, 줄은 조각 사이에서만 바뀐다.
test('the second line breaks only between values, never inside one', () => {
  for (const [shape, parts] of [['e', ['◇ +2일 초과', '─ +3일 지연']], ['d', ['기한 3/22', '예측 3/24']]] as const) {
    const { unmount } = show(shape);
    const sub = rowOf(/골조 완료/).querySelector('.ms-name-sub')!;
    expect([...sub.querySelectorAll('.ms-name-part')].map((p) => p.textContent)).toEqual(parts);
    unmount();
  }
  expect(css).toMatch(/\.ms-name-part\s*\{[^}]*white-space:\s*nowrap/);
});

test('the note rows cannot widen the table: width 0, at least the cell, wrapping', () => {
  const rule = /\.ms-note\s*\{([^}]*)\}/.exec(css)?.[1] ?? '';
  expect(rule).toMatch(/width:\s*0/);
  expect(rule).toMatch(/min-width:\s*100%/);
  expect(rule).toMatch(/white-space:\s*normal/);
  expect(rule).toMatch(/word-break:\s*keep-all/);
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
  // Task 7 fix round 3(R-34): 라 꼴에서 모두 펼치기/접기는 「거르기」 고르개의 「묶음」 항목이다.
  expect(screen.getByRole('option', { name: '모두 펼치기' })).toBeInTheDocument();
});

// Fix round 1(R-20): 고정 칸 폭의 합 시험을 바꿨다 — 수가 든 칸은 고정 폭 대신 내용 폭(줄바꿈 없음)이고, 줄어드는 것은
// 이름 칸(남는 폭 100% · 안쪽 상자가 폭 셈에 끼지 않아 말줄임)이다. 폭을 가진 칸은 이름(100%)과 사유(260)뿐. 표의 최소 폭은 없다.
// Task 7 fix round 3(R-32): 사유 칸이 있는 꼴(가)에서는 사유 칸이 남는 폭(100% · .ms-fill)을 갖고 이름 칸은 내용 폭(상한 320 ·
// .ms-capped 말줄임 + title) — 이름 칸이 100% 를 가져 사유가 36px 로 눌렸다(실측). 사유 칸이 없는 꼴은 이름 칸이 남는 폭.
test('only the column that fills carries a width; the others size to their content', () => {
  for (const shape of ['a', 'b', 'c', 'd', 'e'] as const) {
    const { unmount } = show(shape);
    const fill: ColKey = SHAPE_COLS[shape].includes('reason') ? 'reason' : 'name';
    const widths = Object.fromEntries([...table().querySelectorAll('col')].map((c, i) => [SHAPE_COLS[shape][i], (c as HTMLElement).style.width]));
    for (const [k, w] of Object.entries(widths)) expect([shape, k, w]).toEqual([shape, k, k === fill ? '100%' : '']);
    const cells = within(rowOf(/골조 완료/)).getAllByRole('cell');
    const at = (k: ColKey) => cells[SHAPE_COLS[shape].indexOf(k)].firstElementChild;
    expect(at(fill)).toHaveClass('ms-fill');
    if (fill === 'reason') expect(at('name')).toHaveClass('ms-capped');
    unmount();
  }
  expect(css).toMatch(/\.ms-capped\s*\{[^}]*max-width:\s*320px[^}]*text-overflow:\s*ellipsis/);
  expect(css).not.toMatch(/\.ms-table\s*\{[^}]*min-width:\s*\d/);
  expect(css).not.toMatch(/\.ms-table\s*\{[^}]*table-layout:\s*fixed/);
  expect(css).toMatch(/\.ms-fill\s*\{[^}]*width:\s*0[^}]*min-width:\s*100%/);
  expect(css).toMatch(/\.ms-table th\s*\{[^}]*white-space:\s*nowrap/);
});

// Fix round 1(R-20 · I-3): 세 자리 수도 칸에 다 있고 그 칸의 title 에도 있다(자료는 손대지 않고 시험 안에서 줄을 만든다).
test('three-digit numbers are whole in the cell and in its title', () => {
  const big: MilestonesData = {
    ...M,
    rows: M.rows.map((r) =>
      r.id === 'M2' ? { ...r, status_text: '지연 전망 · 120일', deadline_delta_text: '+120일 초과', plan_delta_text: '+123일 지연', days_left: 120 } : r,
    ),
  };
  for (const shape of ['a', 'd'] as const) {
    const { unmount } = show(shape, big);
    const heads = colNames();
    const cells = within(rowOf(/골조 완료/)).getAllByRole('cell');
    const at = (k: ColKey) => cells[SHAPE_COLS[shape].indexOf(k)];
    expect(heads.length).toBe(cells.length);
    for (const [k, text] of [['status', '▲ 지연 전망 · 120일'], ['deadlineDelta', '+120일 초과'], ['planDelta', '+123일 지연'], ['left', '120일']] as const) {
      if (!SHAPE_COLS[shape].includes(k)) continue;
      expect(at(k)).toHaveTextContent(new RegExp(`^${text.replace('+', '\\+')}$`));
      expect(at(k)).toHaveAttribute('title', text);
    }
    unmount();
  }
});

// Fix round 1(R-18 ① · I-1 · I-2): 지금 칸(cols)에 없는 칸은 줄 title 에 「칸 이름: 값」으로(가의 차례, 서버 글, null 은 「—」).
// 보이는 칸은 되풀이하지 않는다. 이름 칸이 줄의 대부분을 덮으므로 이름 칸 title 도 「이름」 다음 줄에 같은 글을 싣는다.
test.each([
  ['a', undefined, ''],
  ['b', undefined, `잔여일: 19일\n사유: ${M.rows[1].reason_full}`],
  ['c', undefined, `기한 종류: 마일스톤 기한\n잔여일: 19일\n크리티컬: —\n사유: ${M.rows[1].reason_full}`],
  ['d', undefined, `기한 종류: 마일스톤 기한\n실적·예측: 03.24\n기한: 03.22\nPlan: 03.19\n잔여일: 19일\n크리티컬: —\n사유: ${M.rows[1].reason_full}`],
  ['e', undefined, `기한 종류: 마일스톤 기한\n실적·예측: 03.24\n기한: 03.22\n기한 대비: +2일 초과\nPlan: 03.19\nPlan 대비: +3일 지연\n잔여일: 19일\n크리티컬: —\n사유: ${M.rows[1].reason_full}`],
  ['a', SHAPE_COLS.c, `기한 종류: 마일스톤 기한\n잔여일: 19일\n크리티컬: —\n사유: ${M.rows[1].reason_full}`],
] as const)('%s with cols %j: hidden columns go to the row and name titles', (shape, cols, hidden) => {
  render(<MilestoneTable data={M} state={initialTable(M)} onState={() => {}} selected={null} onPick={() => {}} shape={shape} cols={cols} />);
  const tr = rowOf(/골조 완료/);
  const name = within(tr).getAllByRole('cell')[1];
  if (!hidden) {
    expect(tr).not.toHaveAttribute('title');
    expect(name).toHaveAttribute('title', '골조 완료');
    return;
  }
  expect(tr).toHaveAttribute('title', hidden);
  expect(name).toHaveAttribute('title', `골조 완료\n${hidden}`);
  expect(tr).toHaveAccessibleDescription(hidden); // title 이 줄의 접근 설명이 된다(이름은 칸 내용 그대로)
});

test('a critical row says 크리티컬 in the hidden columns; a plan row shows dashes', () => {
  show('e');
  expect(rowOf(/준공/).getAttribute('title')).toContain('\n크리티컬\n');
  expect(rowOf(/기초 완료/).getAttribute('title')).toContain('기한: —\n기한 대비: —\nPlan: 03.05\nPlan 대비: +3일 지연\n잔여일: —');
});

// Fix round 1(M-2): 두 「차이」 머리는 보이는 글은 같고 접근 이름이 묶음을 말한다.
test('the two 차이 heads are named after their group', () => {
  show('a');
  expect(screen.getByRole('columnheader', { name: '기한 대비 차이' })).toHaveTextContent(/^차이$/);
  expect(screen.getByRole('columnheader', { name: 'Plan 대비 차이' })).toHaveTextContent(/^차이$/);
});

// Task 6: 지연 분석 판이 표 자리를 대신하는 꼴(700 미만) — 도구 줄(칩 · 거르기 · 찾기)은 남고 표 대신 호출자가 준 판.
test('a given panel takes the place of the table below the tools', () => {
  render(
    <MilestoneTable data={M} state={initialTable(M)} onState={() => {}} selected="M2" onPick={() => {}} shape="c" panel={<aside aria-label="지연 분석" />} />,
  );
  expect(screen.queryByRole('table', { name: '마일스톤 표' })).toBeNull();
  expect(screen.getByRole('complementary', { name: '지연 분석' })).toBeInTheDocument();
  expect(screen.getByRole('searchbox', { name: '마일스톤 찾기' })).toBeInTheDocument();
  expect(screen.getByRole('group', { name: '상태로 거르기' })).toBeInTheDocument();
});

// Task 6(설계 5-3 · 5-4): 배치는 jsdom 이 하지 않아 규칙을 본다 — 판 옆 표 300px · 판 390px 이상(700 = 300 + 10 + 390) ·
// 표 자리의 높이 바탕은 판이 열려도 닫혀도 240px(표 카드 최소와 같다 — 여닫아도 출렁이지 않는다) · 판 안쪽만 세로 스크롤.
// Task 7 fix round 1(R-24): 표 자리 바탕 240 은 「전체」 너비 카드(.msw-card.is-full)에만 — 440 카드는 남는 높이를 받는다.
test('the panel layout rules keep the sizes of the design', () => {
  expect(css).toMatch(/\.msw-card\.is-full \.ms-table-card\s*\{[^}]*flex:\s*1 0 240px;[^}]*min-height:\s*240px/);
  expect(css).toMatch(/\.msw-card\.is-full \.ms-split\.is-split, \.msw-card\.is-full \.ms-split\.is-side\s*\{[^}]*flex:\s*1 0 240px/);
  expect(css).toMatch(/\.ms-split\.is-side\s*\{\s*gap:\s*10px/);
  expect(css).toMatch(/\.ms-split\.is-side \.ms-table-card\s*\{[^}]*flex:\s*0 0 300px/);
  expect(css).toMatch(/\.ms-split\.is-side \.ms-why-panel\s*\{[^}]*min-width:\s*390px/);
  expect(css).toMatch(/\.ms-why-scroll\s*\{[^}]*overflow-y:\s*auto/);
});

// 사진 r2: 「모두 접기」 뒤 고르개는 「▲ 지연 전망 5」(지금 거르기)인데 표에 줄이 없었다. 동작 항목은 고른 값이 되지 않는다 — 보이는 값은
// 지금 거르기 그대로. 줄이 있던 자리에는 묶음 머리(수)가 남고, 모두 접혔다는 것을 글로 한 줄 보인다.
function Stateful({ shape }: { shape: Shape }) {
  const [state, setState] = useState<TableState>({ ...initialTable(MANY), filter: 'late' });
  return <MilestoneTable data={MANY} state={state} onState={setState} selected={null} onPick={() => {}} shape={shape} />;
}
test('after 모두 접기 the select still shows the filter, the group heads stay and the fold is said in words', async () => {
  for (const shape of ['e', 'd', 'b'] as const) {
    const { unmount } = render(<Stateful shape={shape} />);
    if (shape !== 'b') {
      const pick = screen.getByRole('combobox', { name: '거르기' });
      await userEvent.selectOptions(pick, 'a:close');
      expect(pick).toHaveValue('f:late');
      expect(within(pick).getByRole('option', { selected: true })).toHaveTextContent('▲ 지연 전망 5');
    } else {
      await userEvent.click(screen.getByRole('button', { name: '모두 접기' }));
    }
    expect(table().querySelectorAll('tr[data-row]')).toHaveLength(0);
    expect([...table().querySelectorAll('.ms-group-row')].map((r) => r.textContent)).toEqual(['골조4개 · 지연 전망 3 · 여유 부족 1', '외장3개 · 지연 전망 2']);
    expect(within(table()).getByText('묶음을 모두 접었습니다 — 묶음 이름을 누르면 펼칩니다')).toBeInTheDocument();
    // 사진 r3: 마 250 에서 이 글이 표를 가로로 넓혔다 — 글은 표 폭에 끼지 않는 안쪽 상자(.ms-note — 폭 0 · 최소 100% · 접힘)에, 칸은 모든 칸에 걸친다
    const note = within(table()).getByText('묶음을 모두 접었습니다 — 묶음 이름을 누르면 펼칩니다');
    expect(note).toHaveClass('ms-note');
    expect(note.closest('td')!.colSpan).toBe(headRows().at(-1)!.querySelectorAll('th').length);
    await userEvent.click(within(table()).getByRole('button', { name: '골조' }));
    expect(within(table()).queryByText('묶음을 모두 접었습니다 — 묶음 이름을 누르면 펼칩니다')).toBeNull();
    unmount();
  }
});

// 사진 r4(Z4_G4_마250_note_x3): 좁은 꼴(.is-d · .is-e)의 칸 여백 규칙(padding: 0 4px)이 안내 줄 칸의 위아래 여백 8px 을 지웠다 — 두 줄로
// 접힌 안내가 위아래 선에 붙었다. jsdom 은 계산된 스타일을 만들지 않으므로 위젯 CSS 의 규칙 가운데 안내 칸에 맞는 것을 element.matches 로 본다.
/** 선택자 목록을 맨 바깥 쉼표에서만 나눈다(「:is(.is-d, .is-e)」 안의 쉼표는 두고). */
const splitTop = (list: string) => {
  const out = [''];
  let depth = 0;
  for (const ch of list) {
    depth += ch === '(' ? 1 : ch === ')' ? -1 : 0;
    if (ch === ',' && depth === 0) out.push('');
    else out[out.length - 1] += ch;
  }
  return out.map((x) => x.trim()).filter(Boolean);
};
const cssRules = () =>
  [...css.replace(/\/\*[\s\S]*?\*\//g, '').matchAll(/([^{}]+)\{([^{}]*)\}/g)].map(([, sel, body]) => ({ sels: splitTop(sel), body }));
const matches = (el: Element, sel: string) => {
  if (/::/.test(sel)) return false; // 가상 요소(::before 등)는 칸이 아니다
  return el.matches(sel);
};
const bodiesFor = (el: Element) => cssRules().filter((r) => r.sels.some((s) => matches(el, s))).map((r) => r.body);

test('in every shape the note cell keeps 8px above and below — no shorthand padding rule reaches it', async () => {
  for (const shape of ['e', 'd', 'b'] as const) {
    const { unmount } = render(<Stateful shape={shape} />);
    if (shape !== 'b') await userEvent.selectOptions(screen.getByRole('combobox', { name: '거르기' }), 'a:close');
    else await userEvent.click(screen.getByRole('button', { name: '모두 접기' }));
    const cell = within(table()).getByText('묶음을 모두 접었습니다 — 묶음 이름을 누르면 펼칩니다').closest('td')!;
    const bodies = bodiesFor(cell);
    expect([shape, bodies.filter((b) => /(^|[;\s])padding:/.test(b))]).toEqual([shape, []]);
    expect([shape, bodies.some((b) => /padding-top:\s*8px/.test(b) && /padding-bottom:\s*8px/.test(b))]).toEqual([shape, true]);
    unmount();
  }
});

// 사진 r4(W_late_vp1270_1-4): 마 250 의 3줄 표(머리 30.5 + 줄 43 · 60 · 60 = 193.5)가 표 상자 193 에서 1px 넘쳐 세로 막대 15px 가 서고
// 칸이 127 → 112 로 좁아졌다. 넘친 1px 은 마지막 줄의 아래 선이다 — border-collapse 에서 바깥 선은 반은 표 안, 반은 표 밖으로 삐진다.
// 마지막 줄(데이터 줄 · 묶음 머리 줄 · 안내 줄 모두)의 칸은 아래 선을 그리지 않는다.
test('the last row of the table draws no bottom rule, so a table that fits makes no scroll bar', () => {
  for (const shape of ['e', 'a'] as const) {
    const { unmount } = show(shape);
    const last = [...table().querySelectorAll('tbody tr')].at(-1)!;
    for (const cell of last.children) expect([shape, bodiesFor(cell).some((b) => /border-bottom:\s*0/.test(b))]).toEqual([shape, true]);
    unmount();
  }
});
