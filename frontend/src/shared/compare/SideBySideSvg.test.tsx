import { render, screen } from '@testing-library/react';
import { expect, it } from 'vitest';
import { SideBySideSvg } from './SideBySideSvg';
import { C } from './testKit';

// width 는 판 하나의 폭: 이름 칸(넓으면 180px) + 차트 칸 = width. 두 판은 같은 폭이다.
it('주어진 폭으로 그린다', () => {
  render(<SideBySideSvg data={C} rows={C.rows} width={900} />);
  const panes = screen.getAllByTestId('pane');
  expect(panes).toHaveLength(2);
  for (const pane of panes) {
    const rows = [...pane.querySelectorAll<HTMLElement>('.cmp-pane-row')];
    expect(rows).toHaveLength(C.rows.length);
    for (const row of rows) expect(row.style.gridTemplateColumns).toBe('180px 720px');
    for (const svg of pane.querySelectorAll('svg.cmp-rowsvg')) expect(svg.getAttribute('width')).toBe('720');
  }
  expect(screen.getByTestId('bar-B-base')).toBeTruthy();
  expect(screen.getByTestId('bar-B-other')).toBeTruthy();
});
