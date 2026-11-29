import { render, screen, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { afterEach, describe, expect, it, vi } from 'vitest';
import { makeScale, x } from '../../shared/gantt/scale';
import DraftReview from './DraftReview';
import { rangeOf, ReviewGantt } from './ReviewGantt';
import { visibleRows } from './rows';
import { REVIEW, setup } from './testKit';

const W = 800;
const ALL = visibleRows(REVIEW, { collapsed: new Set(), query: '', changedOnly: false });
/** 시험 자료(REVIEW) 전체의 날짜 범위: 가장 이른 2027-01-04 ~ 가장 늦은 2029-01-18. */
const SCALE = makeScale('2027-01-04', '2029-01-18', W);

const RANGE = rangeOf(REVIEW.rows);
const chart = () => render(<ReviewGantt rows={ALL} range={RANGE} width={W} />).container;
const line = (c: Element, id: string) => c.querySelector(`[data-row="${id}"]`)!;

afterEach(() => vi.unstubAllGlobals());

describe('지시서 시험', () => {
  it('줄 수와 순서가 목록과 같다', () => {
    const c = chart();
    const ids = [...c.querySelectorAll('[data-row]')].map((g) => g.getAttribute('data-row'));
    expect(ids).toEqual(ALL.map((v) => (v.type === 'group' ? `g-${v.code}` : v.row.id)));
  });

  it('바뀐 줄에 고치기 전 점선 막대가 있다', () => {
    const c = chart();
    const ghosts = line(c, 'A3').querySelectorAll('.gantt-ghost');
    expect(ghosts).toHaveLength(1);
    expect(Number(ghosts[0].getAttribute('x'))).toBeCloseTo(x(SCALE, '2027-03-01'));
    expect(line(c, 'A1').querySelectorAll('.gantt-ghost')).toHaveLength(0);
    // 날짜가 바뀐 마일스톤은 고치기 전 ◇
    expect(line(c, 'MS-END').querySelectorAll('.gantt-ghost')).toHaveLength(1);
  });

  it('뺀 줄은 점선 막대만', () => {
    const c = chart();
    const row = line(c, 'A2');
    expect(row.querySelectorAll('.gantt-ghost')).toHaveLength(1);
    expect(row.querySelectorAll('[data-forecast], [data-ms-track], [data-pin]')).toHaveLength(0);
    expect(Number(row.querySelector('.gantt-ghost')!.getAttribute('x'))).toBeCloseTo(x(SCALE, '2027-11-15'));
  });

  it('못 박은 날 표시의 x 는 scale 의 그 날짜 자리', () => {
    const c = chart();
    const pin = line(c, 'A3').querySelector('[data-pin="start"]')!;
    expect(Number(pin.getAttribute('x1'))).toBeCloseTo(x(SCALE, '2027-03-15'));
    expect(pin).not.toHaveClass('is-late');
    expect(pin.querySelector('title')).toHaveTextContent('시작 못 박음 27.3.15');
  });

  it('지킬 수 없는 못 박기는 danger', () => {
    const c = chart();
    const pin = line(c, 'A4').querySelector('[data-pin="finish"]')!;
    expect(pin).toHaveClass('dr-pin', 'is-late');
    expect(pin.querySelector('title')).toHaveTextContent('종료 기한 28.1.14 — 2일 늦음');
    // 종료 기한은 그 날 끝(막대 끝과 같은 자리)
    expect(Number(pin.getAttribute('x1'))).toBeCloseTo(x(SCALE, '2028-01-14') + SCALE.pxPerDay);
  });
});

describe('더 시험', () => {
  it('크리티컬 줄은 크리티컬 막대, 아니면 여유 막대 · 묶음 줄은 바탕 띠만', () => {
    const c = chart();
    expect(line(c, 'A4').querySelector('[data-forecast]')).toHaveClass('critical');
    expect(line(c, 'A3').querySelector('[data-forecast]')).not.toHaveClass('critical');
    expect(line(c, 'A3').querySelector('[data-forecast] title')).toHaveTextContent('실증특례 심의 27.3.15~27.7.30');
    expect(line(c, 'MS-START').querySelector('[data-ms-track]')).toHaveClass('critical');
    const group = line(c, 'g-1');
    expect(group.querySelector('.gantt-band')).toHaveClass('is-group');
    expect(group.querySelectorAll('[data-forecast], .gantt-ghost, [data-pin]')).toHaveLength(0);
  });

  it('줄이 없으면 아무 줄도 그리지 않는다', () => {
    const { container } = render(<ReviewGantt rows={[]} range={RANGE} width={W} />);
    expect(container.querySelectorAll('[data-row]')).toHaveLength(0);
  });

  it('창에서 간트 줄은 목록 줄과 같고, 찾기로 줄이 없으면 간트도 비며, 범례가 바닥에 있다', async () => {
    setup();
    const { container } = render(<DraftReview windowId="w1" params={{ id: '7', session: '3' }} />);
    const list = await screen.findByRole('list', { name: '작업 목록' });
    const rows = () => container.querySelectorAll('.dr-gantt [data-row]');
    expect(rows()).toHaveLength(within(list).getAllByRole('listitem').length);
    const legend = container.querySelector('.dr-foot .dr-legend')!;
    expect(legend).toHaveTextContent('크리티컬여유 있음고치기 전·뺀 작업못 박은 날');
    await userEvent.type(screen.getByRole('searchbox', { name: '작업 찾기' }), '없는 작업');
    expect(await screen.findByText('보일 작업이 없습니다.')).toBeInTheDocument();
    expect(rows()).toHaveLength(0);
  });

  it('「고친 것만」으로 줄을 줄여도 막대·못 박은 날의 가로 자리는 그대로다(눈금 = 초안 전체 기간)', async () => {
    setup();
    const { container } = render(<DraftReview windowId="w1" params={{ id: '7', session: '3' }} />);
    await screen.findByRole('list', { name: '작업 목록' });
    const spot = () => {
      const bar = container.querySelector('.dr-gantt [data-row="A3"] [data-forecast]')!;
      const pin = container.querySelector('.dr-gantt [data-row="A3"] [data-pin="start"]')!;
      return { x: bar.getAttribute('x'), w: bar.getAttribute('width'), pin: pin.getAttribute('x1') };
    };
    const before = spot();
    await userEvent.click(screen.getByRole('checkbox', { name: '고친 것만' }));
    expect(container.querySelector('.dr-gantt [data-row="A1"]')).toBeNull();
    expect(spot()).toEqual(before);
  });
});
