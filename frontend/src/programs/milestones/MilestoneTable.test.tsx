// 고른 줄이 표의 고정 머리 밑에 가려지지 않게 보이는 곳으로 옮긴다(후속 판정 (c)).
import { render } from '@testing-library/react';
import { afterEach, expect, test, vi } from 'vitest';
import { M } from '../../shared/milestones/testKit';
import css from './milestones-tab.css?raw';
import MilestoneTable from './MilestoneTable';
import { initialTable } from './tableState';

const original = Element.prototype.scrollIntoView;
afterEach(() => {
  Element.prototype.scrollIntoView = original;
});

test('picking a row brings it into view below the sticky head', () => {
  const calls: { row: string | null; arg: unknown }[] = [];
  Element.prototype.scrollIntoView = vi.fn(function (this: Element, arg?: unknown) {
    calls.push({ row: this.getAttribute('data-row'), arg });
  });
  const props = { data: M, state: initialTable(M), onState: () => {}, onPick: () => {} };
  const { rerender } = render(<MilestoneTable {...props} selected={null} />);
  expect(calls).toEqual([]);
  rerender(<MilestoneTable {...props} selected="M3" />);
  expect(calls).toEqual([{ row: 'M3', arg: { block: 'nearest' } }]);
  rerender(<MilestoneTable {...props} selected="M3" narrow />); // 같은 줄이면 다시 옮기지 않는다
  expect(calls).toHaveLength(1);
  expect(css).toMatch(/\.ms-table tbody tr\s*\{[^}]*scroll-margin-top:/);
});
