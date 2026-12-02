import { fireEvent, render, screen } from '@testing-library/react';
import { expect, test, vi } from 'vitest';
import { BAND_H, flowSpan, labelW, LANE_PX, layoutGroups, layoutOne } from './flow';
import { FlowSvg, Legend } from './FlowSvg';
import type { MilestoneRow } from './milestonesApi';
import { M, MANY, row } from './testKit';

const marks = (c: HTMLElement) => [...c.querySelectorAll<SVGGElement>('[data-ms]')];
const risky = (r: MilestoneRow) => r.status === 'late' || r.status === 'tight';

test('one line: a promise diamond and a forecast diamond per row, joined when they differ', () => {
  const { container } = render(<FlowSvg data={M} rows={M.rows} mode="all" width={1200} />);
  expect(container.querySelectorAll('[data-ms]')).toHaveLength(3);
  expect(container.querySelector('[data-ms="M2"] .ms-link')).toHaveClass('ms-late');
  // Task 3: 이름표 끝 조각은 서버 차이 글 · 기준일 선은 「Data Date」(용어 표 54 · 58), 그림 이름은 「마일스톤 차트」(부록 5)
  expect(screen.getByText('▲ 골조 완료')).toBeInTheDocument(); expect(screen.getByText('◇3/22 → ◆3/24 · +2일 초과')).toBeInTheDocument();
  expect(screen.getByText('Data Date 3/3')).toBeInTheDocument();
  expect(container.querySelector('svg')).toHaveAttribute('aria-label', '마일스톤 차트');
  for (const g of marks(container)) {
    expect(g.querySelectorAll('.ms-promise')).toHaveLength(1);
    expect(g.querySelectorAll('.ms-forecast')).toHaveLength(1);
  }
  expect(container.querySelector('[data-ms="M3"] .ms-link')).toHaveClass('ms-tight');
  expect(container.querySelector('svg')).toHaveAttribute('height', '290'); // FLOW_H
});

test('status is said by glyph and title, not colour alone', () => {
  const { container } = render(<FlowSvg data={M} rows={M.rows} mode="all" width={1200} />);
  for (const g of marks(container)) {
    const r = row(g.dataset.ms!);
    expect(g.querySelector('title')?.textContent).toBe(`${r.name} · ${r.status_text}`);
    expect(g).toHaveAttribute('data-status', r.status);
    expect(g.querySelector('.ms-name')?.textContent).toMatch(/^[▲◐●✓○] /);
  }
  expect(container.querySelector('[data-ms="M2"] title')?.textContent).toBe('골조 완료 · 지연 전망 · 2일');
});

test('many: one lane per group with risk counts, labels only on risky rows', () => {
  const { container } = render(<FlowSvg data={MANY} rows={MANY.rows} mode="all" width={1500} />);
  expect(container.querySelector('svg')).toHaveAttribute('aria-label', '마일스톤 차트(묶음마다 한 줄)');
  for (const g of MANY.groups) expect(screen.getByText(g.name)).toBeInTheDocument();
  expect(container.querySelectorAll('.ms-lane')).toHaveLength(5);
  expect(screen.getByText('▲2')).toBeInTheDocument();
  expect(screen.getByText('◐1')).toBeInTheDocument();
  const named = container.querySelectorAll('[data-ms] .ms-name').length;
  const glyphOnly = container.querySelectorAll('[data-ms] .ms-glyph-only').length;
  expect(named + glyphOnly).toBe(MANY.rows.filter(risky).length);
  for (const g of marks(container)) {
    const r = row(g.dataset.ms!, MANY);
    const labelled = g.querySelector('.ms-name, .ms-glyph-only') !== null;
    expect(labelled).toBe(risky(r)); // 위험한 줄은 맨 점으로 그리지 않는다 · 나머지는 이름표 없이
  }
});

test('one line: a risky row with no room left keeps its glyph, never a bare dot', () => {
  const same = Array.from({ length: 6 }, (_, i): MilestoneRow => ({ ...row('M3'), id: `S${i}`, name: `같은 날 ${i + 1}`, promise: '2027-03-31', delta: 0 }));
  const { container } = render(<FlowSvg data={M} rows={same} mode="all" width={1200} />);
  expect(container.querySelectorAll('[data-ms] .ms-name')).toHaveLength(4); // MAX_TIERS
  const glyphs = [...container.querySelectorAll('[data-ms] .ms-glyph-only')];
  expect(glyphs.map((t) => t.textContent)).toEqual(['◐', '◐']);
});

test('the group lane height is a parameter and the picture takes the layout height', () => {
  const { container } = render(<FlowSvg data={MANY} rows={MANY.rows} mode="all" width={1500} laneH={28} />);
  // task-6 후속 고침: 높이가 바뀌어 고정 수 216 을 함수 값으로
  const h = layoutGroups(MANY, MANY.rows, flowSpan(MANY, 'all'), 1500, 28).height;
  expect(container.querySelector('svg')).toHaveAttribute('height', String(h));
});

test('a given height lowers the one-line axis', () => {
  const { container } = render(<FlowSvg data={M} rows={M.rows} mode="all" width={1200} height={180} />);
  expect(container.querySelector('svg')).toHaveAttribute('height', '180');
  expect(container.querySelector('.ms-axis')).toHaveAttribute('y1', '152');
});

test('focus dims the others', () => {
  const { container } = render(<FlowSvg data={M} rows={M.rows} mode="all" width={1200} focus="M2" />);
  expect(container.querySelector('[data-ms="M2"]')).toHaveAttribute('opacity', '1');
  expect(container.querySelector('[data-ms="M1"]')).toHaveAttribute('opacity', '0.28');
  expect(container.querySelector('[data-ms="M3"]')).toHaveAttribute('opacity', '0.28');
  expect(container.querySelectorAll('.ms-focus')).toHaveLength(1);
  expect(container.querySelector('[data-ms="M2"] .ms-focus')).not.toBeNull();
});

test('finished rows are faded when nothing is focused', () => {
  const done: MilestoneRow = { ...row('M1'), status: 'done', done: true, status_text: '완료 · 3일 지연', glyph: '✓' };
  const { container } = render(<FlowSvg data={M} rows={[done, row('M2')]} mode="all" width={1200} />);
  expect(container.querySelector('[data-ms="M1"]')).toHaveAttribute('opacity', '0.55');
  expect(container.querySelector('[data-ms="M2"]')).toHaveAttribute('opacity', '1');
});

test('picking a mark calls onPick', () => {
  const onPick = vi.fn();
  const { container } = render(<FlowSvg data={M} rows={M.rows} mode="all" width={1200} onPick={onPick} />);
  fireEvent.click(container.querySelector('[data-ms="M3"]')!);
  expect(onPick).toHaveBeenCalledWith('M3');
  fireEvent.keyDown(container.querySelector('[data-ms="M2"]')!, { key: 'Enter' });
  expect(onPick).toHaveBeenLastCalledWith('M2');
});

test('a 80-character name is ellipsised inside the picture', () => {
  const long: MilestoneRow = { ...row('M2'), name: '가'.repeat(80) };
  for (const width of [1200, 600]) {
    const { container, unmount } = render(<FlowSvg data={M} rows={[long, row('M3')]} mode="all" width={width} />);
    const name = container.querySelector('[data-ms="M2"] .ms-name')!.textContent!;
    expect(name.length).toBeLessThanOrEqual(43);
    expect(name.endsWith('…')).toBe(true);
    for (const t of container.querySelectorAll('svg text')) {
      const x = Number(t.getAttribute('x'));
      expect(x).toBeGreaterThanOrEqual(0);
      expect(x).toBeLessThanOrEqual(width);
    }
    // 줄인 글의 어림 폭이 flow.ts 가 준 자리(오른쪽이면 R − tx, 왼쪽이면 tx − L) 안 — 그림 밖으로 나가지 않는다
    const mark = layoutOne([long, row('M3')], flowSpan(M, 'all'), width).marks.find((m) => m.row.id === 'M2')!;
    const room = mark.side === 'right' ? mark.R - mark.tx : mark.tx - mark.L;
    for (const t of container.querySelectorAll<SVGTextElement>('[data-ms="M2"] .ms-name, [data-ms="M2"] .ms-sub')) {
      expect(labelW(t.textContent!, Number(t.getAttribute('font-size')))).toBeLessThanOrEqual(room);
    }
    unmount();
  }
});

test('a row with no promise date has no promise diamond and no joining line', () => {
  const planned: MilestoneRow = { ...row('M1'), promise: null, delta: null, plan_delta_text: null, status: 'planned', status_text: 'Plan 없음', glyph: '○' };
  const { container } = render(<FlowSvg data={M} rows={[planned, row('M2')]} mode="all" width={1200} />);
  const g = container.querySelector('[data-ms="M1"]')!;
  expect(g.querySelector('.ms-promise, [data-cut="promise"]')).toBeNull();
  expect(g.querySelector('.ms-link')).toBeNull();
  expect(g.querySelector('.ms-forecast')).not.toBeNull();
  expect(container.querySelector('[data-ms="M2"] .ms-promise')).not.toBeNull();
});

test('a marker outside the window is drawn as an arrow at the edge, not a diamond at a false date', () => {
  const far: MilestoneRow = { ...row('M3'), promise: '2027-10-20', forecast: '2027-06-10', delta: -90 };
  const { container } = render(<FlowSvg data={M} rows={[far]} mode="next3" width={1200} />);
  const g = container.querySelector('[data-ms="M3"]')!;
  expect(g.querySelector('.ms-promise')).toBeNull();
  expect(g.querySelector('[data-cut="promise"]')).not.toBeNull();
  expect(g.querySelector('.ms-forecast')).not.toBeNull();
});

test('the data date line is not drawn outside the window', () => {
  render(<FlowSvg data={{ ...M, data_date: '2028-01-05' }} rows={M.rows} mode="all" width={1200} />);
  expect(screen.queryByText(/Data Date/)).toBeNull();
});

// 최종 검토 F-M: Plan 줄도 같은 ◇ 로 그리므로 범례가 「기한(없으면 Plan)」이라고 밝힌다(Task 3: 용어 표 55~57).
test('legend says each mark in words', () => {
  render(<Legend />);
  for (const t of ['기한(없으면 Plan)', '예측(완료는 실적)', '기한 초과', '기한까지 여유']) expect(screen.getByText(t)).toBeInTheDocument();
});

// Task 8 화면 확인: 묶음 줄 그림에서 「오늘(기준일)」 글이 첫 줄의 ◇ 위에 겹쳤다(MANY — 기준일 3/1, 토공 3/2 표식).
// 첫 줄의 표식·그 위 이름표·묶음 이름에 닿으면 기준일 선의 왼쪽에 쓴다(한 줄 흐름은 그대로 오른쪽).
test('group lanes put the today label where it does not cover the first lane', () => {
  const { container } = render(<FlowSvg data={MANY} rows={MANY.rows} mode="all" width={1500} />);
  const label = container.querySelector('.ms-today-label')!;
  const line = Number(container.querySelector('.ms-today')!.getAttribute('x1'));
  expect(label.getAttribute('text-anchor')).toBe('end');
  const right = Number(label.getAttribute('x'));
  const left = right - labelW(label.textContent!, Number(label.getAttribute('font-size')));
  expect(right).toBe(line - 5);
  const firstLane = container.querySelector('.ms-lane')!;
  const xs = [...firstLane.querySelectorAll('.ms-promise, .ms-forecast')].map((p) => Number(p.getAttribute('d')!.split(' ')[1]));
  expect(xs.every((x) => x - 8 >= right || x + 8 <= left)).toBe(true);
  expect(left).toBeGreaterThan(4 + labelW('토공', 13) + labelW('4개', 11));
  const one = render(<FlowSvg data={M} rows={M.rows} mode="all" width={1200} />).container;
  expect(one.querySelector('.ms-today-label')).toHaveAttribute('text-anchor', 'start');
});

// Task 8 fix round 1: 첫 묶음 줄이 위 둘째 단까지 쓰면(골조 줄을 맨 위로) 그 이름표가 그림 위로 잘리지 않는가.
// layoutGroups 는 둘째 단을 쓴 줄을 LANE_STEP 만큼 내리므로 가장 높은 이름표 글도 그림 안이다.
test('labels of the first lane, second tier included, stay inside the top of the picture', () => {
  const only = { ...MANY, groups: MANY.groups.filter((g) => g.code === '4'), rows: MANY.rows.filter((r) => r.group === '4') };
  for (const width of [1028, 1500, 1836]) {
    const { container, unmount } = render(<FlowSvg data={only} rows={only.rows} mode="all" width={width} />);
    const ys = [...container.querySelectorAll('.ms-lane .ms-name')].map((t) => Number(t.getAttribute('y')));
    expect(ys.length).toBeGreaterThan(2);
    expect(Math.min(...ys) - LANE_PX).toBeGreaterThanOrEqual(0); // 글 윗끝(글 크기만큼 위) ≥ 0
    unmount();
  }
});

// task-6 후속 고침 2: 묶음 사이에 옅은 구분선 — flow.ts 가 준 dividers 그대로(이웃 묶음 글 사이 빈 띠의 가운데).
test('group lanes draw a faint divider between groups where the layout says', () => {
  const { container } = render(<FlowSvg data={MANY} rows={MANY.rows} mode="all" width={1500} />);
  const ys = [...container.querySelectorAll('.ms-lane-divider')].map((l) => Number(l.getAttribute('y1')));
  expect(ys).toEqual(layoutGroups(MANY, MANY.rows, flowSpan(MANY, 'all'), 1500).dividers);
  expect(ys).toHaveLength(4);
});

// Task 6: 다 · 라 꼴의 띠 — 높이 54(BAND_H) · 이름표 없음 · 「지난 기간」 글 없음 · 많아도 묶음 줄이 아니라 한 줄.
// 같은 ◇ · ◆ · 모양 글자로 그리고 그림 이름은 「마일스톤 차트」, ◆ 는 눌러 고를 수 있다.
test('band: 54px, no labels, one line even for many', () => {
  const onPick = vi.fn();
  for (const data of [M, MANY]) {
    const { container, unmount } = render(<FlowSvg data={data} rows={data.rows} mode="all" width={560} band onPick={onPick} />);
    const svg = container.querySelector('svg')!;
    expect(svg).toHaveAttribute('height', String(BAND_H));
    expect(svg).toHaveAttribute('aria-label', '마일스톤 차트');
    expect(container.querySelector('.ms-label, .ms-name, .ms-sub')).toBeNull();
    expect(container.querySelector('.ms-lane')).toBeNull();
    expect(screen.queryByText('지난 기간')).toBeNull();
    expect(marks(container)).toHaveLength(data.rows.filter((r) => layoutOne([r], flowSpan(data, 'all'), 560).marks.length).length);
    for (const g of marks(container)) {
      expect(g).toHaveAttribute('role', 'button');
      expect(g.querySelector('title')).not.toBeNull(); // 이름 · 상태 글은 표식의 title
      expect(g.querySelector('.ms-glyph-only') !== null).toBe(risky(row(g.dataset.ms!, data)));
    }
    unmount();
  }
  const { container } = render(<FlowSvg data={M} rows={M.rows} mode="all" width={560} band onPick={onPick} />);
  fireEvent.click(container.querySelector('[data-ms="M2"]')!);
  expect(onPick).toHaveBeenCalledWith('M2');
});

test('the short legend keeps the glyphs and gives the whole legend as its title', () => {
  render(<Legend short />);
  const legend = screen.getByText('◇ 기한 ◆ 예측 ━ 기한 초과 ┅ 여유');
  expect(legend).toHaveAttribute('title', '◇ 기한(없으면 Plan) · ◆ 예측(완료는 실적) · ━ 기한 초과 · ┅ 기한까지 여유');
});

// 사진 r2: 띠에서 「Data Date 3/3」 글 위에 ▲ 가 겹쳤다(「3▲3」) — 왼쪽에 자리가 없어도 모양 글자를 덮지 않는다(글을 모양 글자 뒤로 민다).
test('band: the data date label never covers a glyph, even when it cannot go left', () => {
  for (let width = 480; width <= 900; width += 12) {
    const { container, unmount } = render(<FlowSvg data={M} rows={M.rows} mode="all" width={width} band />);
    const label = container.querySelector('.ms-today-label');
    if (label) {
      const x = Number(label.getAttribute('x'));
      const w = labelW(label.textContent!, Number(label.getAttribute('font-size')));
      const [l, r] = label.getAttribute('text-anchor') === 'end' ? [x - w, x] : [x, x + w];
      const glyphs = [...container.querySelectorAll('.ms-glyph-only')].map((g) => Number(g.getAttribute('x')));
      expect(glyphs.filter((g) => g + 8 > l && g - 8 < r), `width ${width}`).toEqual([]);
      expect(r, `width ${width}`).toBeLessThanOrEqual(width);
    }
    unmount();
  }
});

// 사진 r2: 범례의 「기한까지 여유」는 초록 점선인데 차트의 여유 부족 줄은 주황 점선이었다 — 범례 견본은 차트 선과 같은 상태 토큰을
// 쓴다(여유 선은 기한 내 ms-ok · 여유 부족 ms-tight 두 색, 기한 초과는 ms-late).
test('the legend samples use the same status classes as the chart lines', () => {
  const { container } = render(<FlowSvg data={M} rows={M.rows} mode="all" width={1200} />);
  const drawn = new Set([...container.querySelectorAll('line.ms-link')].map((l) => l.getAttribute('class')));
  const legend = render(<Legend />).container;
  const items = [...legend.querySelectorAll('.ms-legend-item')];
  const sample = (i: number) => [...items[i].querySelectorAll('line')].map((l) => l.getAttribute('class'));
  expect(sample(2)).toEqual(['ms-link ms-late']);
  expect(sample(3)).toEqual(['ms-link ms-ok', 'ms-link ms-tight']);
  for (const c of drawn) expect([...sample(2), ...sample(3)]).toContain(c); // 차트에 그린 선의 색은 모두 범례에 있다
});

// 검토 m-5: 오른쪽에 들 폭이 없어(기준일이 띠 오른쪽 끝 가까이) 왼쪽에 쓰는 글도 모양 글자를 덮지 않는다 — 기준일을 기간 곳곳에 두고 본다.
test('band: the data date label covers no glyph wherever the data date falls, on either side', () => {
  // 끝 가까이 ▲ 하나(4/24 예측)를 두어 기준일이 띠 오른쪽 끝(4/30)에 가까울 때 왼쪽 글이 그 ▲ 에 닿는 자리를 만든다
  const rows = M.rows.map((r) => (r.id === 'M3' ? { ...r, status: 'late' as const, glyph: '▲', forecast: '2027-04-24' } : r));
  for (let day = 0; day <= 60; day += 1) {
    const d = new Date(Date.UTC(2027, 2, 1 + day)).toISOString().slice(0, 10);
    for (const width of [420, 560, 700]) {
      const { container, unmount } = render(<FlowSvg data={{ ...M, rows, data_date: d }} rows={rows} mode="all" width={width} band />);
      const label = container.querySelector('.ms-today-label');
      if (label) {
        const x = Number(label.getAttribute('x'));
        const w = labelW(label.textContent!, Number(label.getAttribute('font-size')));
        const [l, r] = label.getAttribute('text-anchor') === 'end' ? [x - w, x] : [x, x + w];
        const glyphs = [...container.querySelectorAll('.ms-glyph-only')].map((g) => Number(g.getAttribute('x')));
        expect(glyphs.filter((g) => g + 8 > l && g - 8 < r), `${d} width ${width}`).toEqual([]);
        expect(l >= 0 && r <= width, `${d} width ${width}`).toBe(true);
      }
      unmount();
    }
  }
});

// 사진 r3: 민 「Data Date」 글이 ▲ 바로 뒤에 붙어 「▲ Data Date 3/3」 하나로 읽혔다 — 민 글은 모양 글자 상자(±8)에서 10px 더 떨어진다.
test('band: a label pushed past a glyph keeps a clear gap from it', () => {
  const rows = M.rows.map((r) => (r.id === 'M3' ? { ...r, status: 'late' as const, glyph: '▲', forecast: '2027-04-24' } : r));
  let pushed = 0;
  for (let day = 0; day <= 60; day += 1) {
    const d = new Date(Date.UTC(2027, 2, 1 + day)).toISOString().slice(0, 10);
    for (const width of [420, 560, 672, 700]) {
      const { container, unmount } = render(<FlowSvg data={{ ...M, rows, data_date: d }} rows={rows} mode="all" width={width} band />);
      const label = container.querySelector('.ms-today-label');
      const line = Number(container.querySelector('.ms-today')?.getAttribute('x1'));
      if (label) {
        const x = Number(label.getAttribute('x'));
        const glyphs = [...container.querySelectorAll('.ms-glyph-only')].map((g) => Number(g.getAttribute('x')));
        if (label.getAttribute('text-anchor') === 'start' && x !== line + 5) {
          pushed += 1;
          expect(x - Math.max(...glyphs.filter((g) => g < x)), `${d} ${width}`).toBeGreaterThanOrEqual(8 + 10);
        }
        if (label.getAttribute('text-anchor') === 'end' && x !== line - 5) {
          pushed += 1;
          expect(Math.min(...glyphs.filter((g) => g > x)) - x, `${d} ${width}`).toBeGreaterThanOrEqual(8 + 10);
        }
      }
      unmount();
    }
  }
  expect(pushed).toBeGreaterThan(0);
});
