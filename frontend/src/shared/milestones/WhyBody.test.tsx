import { render, screen, within } from '@testing-library/react';
import { expect, test } from 'vitest';
import css from './milestones.css?raw';
import type { MilestoneRow } from './milestonesApi';
import { NO_DELAYS } from './format';
import { M, QUIET, row } from './testKit';
import { WhyBody } from './WhyBody';

/** 막대 칸 안의 자리(%) — 부품이 CSS 변수 --at(0~1)로 준다. */
const at = (e: Element) => Number((e as HTMLElement).style.getPropertyValue('--at')) * 100;

// Task 3: 날짜 줄 · 소제목 · 지연 표 머리를 실무 용어로(용어 표 45 · 47~51), 괄호 속은 서버 차이 글.
test('date line and section names', () => {
  render(<WhyBody row={row('M2')} dataDate="2027-03-03" />);
  expect(screen.getByText('기한 3/22 → 예측 3/24(+2일 초과) · Plan 3/19')).toBeInTheDocument();
  expect(screen.getByRole('heading', { name: '선행 작업 경로' })).toBeInTheDocument();
  expect(screen.getByRole('heading', { name: '반영된 지연 사건' })).toBeInTheDocument();
  const head = screen.getByRole('table', { name: '반영된 지연 사건' }).querySelectorAll('th');
  expect([...head].map((h) => h.textContent)).toEqual(['대상 액티비티', '일수', '사건(원인)', '발생']);
  expect(screen.getByText('열린 지연 사건 1건(골조 공사) — 예측에 아직 반영 안 됨')).toBeInTheDocument();
  expect(screen.getByText('◇ 기한 3/22 · ◆ 예측 3/24')).toBeInTheDocument();
});

test('why: dates, chain, delay facts', () => {
  render(<WhyBody row={row('M2')} dataDate="2027-03-03" />);
  expect(screen.getByText(/기한 3\/22 → 예측 3\/24\(\+2일 초과\) · Plan 3\/19/)).toBeInTheDocument();
  expect(screen.getByText('조건 위반')).toBeInTheDocument(); expect(screen.getByText('선행 작업 경로')).toBeInTheDocument();
  expect(within(screen.getByRole('table', { name: '반영된 지연 사건' })).getByText('비로 타설 중지')).toBeInTheDocument();
  const table = screen.getByRole('table', { name: '반영된 지연 사건' });
  expect(within(table).getByText('기초 공사')).toBeInTheDocument();
  expect(within(table).getByText('+3일')).toBeInTheDocument();
  expect(within(table).getByText('3/3')).toBeInTheDocument();
  const chain = screen.getByRole('list', { name: '선행 작업 경로' });
  expect(within(chain).getAllByRole('listitem').map((li) => li.dataset.chain)).toEqual(['A', 'B']); // 이른 것부터 — 막대가 ◆ 로 이어진다
  expect(within(chain).getByText('3/11~3/24')).toBeInTheDocument();
  expect(document.querySelector('.ms-chain [data-mark="promise"]')).not.toBeNull();
  expect(document.querySelector('.ms-chain [data-mark="forecast"]')).not.toBeNull();
  expect(document.querySelector('.ms-chain [data-mark="data-date"]')).not.toBeNull();
});

test('why without delay records says only that', () => {
  const { container } = render(<WhyBody row={row('M1', QUIET)} dataDate="2027-03-03" />);
  expect(screen.getByText(NO_DELAYS)).toBeInTheDocument();
  expect(screen.queryByRole('table')).toBeNull();
  expect(container.textContent).not.toMatch(/원인|때문/);
  expect(screen.queryByText('조건 위반')).toBeNull();
  expect(screen.queryByText(/열린 지연 사건/)).toBeNull();
});

test('open delays are a separate line', () => {
  render(<WhyBody row={row('M2')} dataDate="2027-03-03" />);
  expect(screen.getByText('열린 지연 사건 1건(골조 공사) — 예측에 아직 반영 안 됨')).toBeInTheDocument();
});

test('missing values drop their piece of the date line', () => {
  const r = row('M3');
  const planned: MilestoneRow = { ...r, promise: null, delta: null, why: { ...r.why, promise: null, delta: null, plan: null } };
  render(<WhyBody row={planned} dataDate="2027-03-03" />);
  expect(screen.getByText('예측 3/31')).toBeInTheDocument();
  expect(document.querySelector('.ms-chain [data-mark="promise"]')).toBeNull();
});

// Task 3: 기한 없는 줄은 「Plan … → 예측 …(Plan 대비 서버 글)」, 「기한」이라는 말이 없다.
test('a plan row says Plan, not 기한', () => {
  render(<WhyBody row={row('M1')} dataDate="2027-03-03" />);
  expect(screen.getByText('Plan 3/5 → 예측 3/10(+3일 지연)')).toBeInTheDocument();
  expect(screen.getByText('◇ Plan 3/5 · ◆ 예측 3/10')).toBeInTheDocument();
  expect(screen.queryByText(/기한/)).toBeNull();
});

test('a finished row shows its actual date and the plan note', () => {
  const r = row('M3');
  const done: MilestoneRow = { ...r, done: true, status: 'done', why: { ...r.why, plan_note: 'Plan 이 기한보다 2일 늦게 잡혀 있습니다' } };
  render(<WhyBody row={done} dataDate="2027-03-03" />);
  expect(screen.getByText(/기한 4\/9 → 실적 3\/31\(여유 7일\)/)).toBeInTheDocument();
  expect(screen.getByText('Plan 이 기한보다 2일 늦게 잡혀 있습니다')).toBeInTheDocument();
});

test('a promise before the earliest chain start stays inside the bar column', () => {
  // 많이 늦어 사슬이 가까운 6개로 잘린 줄: 약속일(2/20)이 보이는 사슬의 첫 시작(3/1)보다 앞
  const r = row('M2');
  render(<WhyBody row={{ ...r, why: { ...r.why, promise: '2027-02-20' } }} dataDate="2027-03-03" />);
  const lefts = [
    at(document.querySelector('.ms-chain [data-mark="promise"]')!.parentElement!),
    at(document.querySelector('.ms-chain-due')!),
    at(document.querySelector('.ms-chain [data-mark="forecast"]')!.parentElement!),
    at(document.querySelector('.ms-chain [data-mark="data-date"]')!),
    ...[...document.querySelectorAll('.ms-chain-bar')].map(at),
  ];
  for (const l of lefts) {
    expect(l).toBeGreaterThanOrEqual(0);
    expect(l).toBeLessThanOrEqual(100);
  }
  expect(lefts[0]).toBe(0); // 약속일이 기간의 시작
});

test('a data date far before the chain is left out of the span — the bars spread out', () => {
  // 후속 판정 (a): 기준일은 기간에 넣지 않는다(「많을 때」 3/1 처럼 한참 앞이면 막대가 오른쪽 끝에 몰렸다)
  render(<WhyBody row={row('M2')} dataDate="2026-12-31" />); // 사슬 첫 시작 3/1 보다 60일 앞
  const lefts = [...document.querySelectorAll('.ms-chain-bar')].map(at);
  expect(lefts[0]).toBeLessThan(30);
  expect(lefts[lefts.length - 1]).toBeGreaterThan(30);
  expect(document.querySelector('.ms-chain [data-mark="data-date"]')).toBeNull();
});

test('a data date inside the span draws its line', () => {
  render(<WhyBody row={row('M2')} dataDate="2027-03-03" />);
  const dd = document.querySelector<HTMLElement>('.ms-chain [data-mark="data-date"]')!;
  expect(at(dd)).toBeGreaterThan(0);
});

test('the bar column keeps half a mark of inset so marks at 0% and 100% are whole', () => {
  // 후속 판정 (b): 막대·덮개 선·◇◆ 가 모두 같은 calc(칸 양끝 6px 여백 안의 --at) — 0%·100% 의 표식이 칸 밖으로 넘치지 않는다
  expect(css).toMatch(/--ms-chain-inset: 6px/);
  const rule = css.match(/([^}]*)\{ left: calc\(var\(--ms-chain-inset\) \+ \(100% - 2 \* var\(--ms-chain-inset\)\) \* var\(--at, 0\)\); \}/);
  expect(rule).not.toBeNull();
  for (const sel of ['.ms-chain-bar', '.ms-chain-dd', '.ms-chain-due', '.ms-chain-marks > span']) expect(rule![1]).toContain(sel);
  render(<WhyBody row={row('M2')} dataDate="2027-03-03" />);
  const fc = document.querySelector('.ms-chain [data-mark="forecast"]')!.parentElement!;
  expect(at(fc)).toBe(100); // 예상일이 칸의 끝 — 여백 덕에 온전히 보인다
});

test('an empty chain says so', () => {
  const r = row('M2');
  render(<WhyBody row={{ ...r, why: { ...r.why, chain: [] } }} dataDate="2027-03-03" />);
  expect(screen.getByText('선행 작업이 없습니다')).toBeInTheDocument();
});

test('finished chain work is faded and ticked', () => {
  const r = row('M2', M);
  const chain = r.why.chain.map((c) => (c.id === 'A' ? { ...c, done: true } : c));
  render(<WhyBody row={{ ...r, why: { ...r.why, chain } }} dataDate="2027-03-03" />);
  const a = document.querySelector('[data-chain="A"]')!;
  expect(a).toHaveClass('is-done');
  expect(a.textContent).toContain('✓');
});

test('compact lays the three parts side by side', () => {
  const { container } = render(<WhyBody row={row('M2')} dataDate="2027-03-03" compact />);
  expect(container.firstElementChild).toHaveClass('ms-why', 'is-compact');
  expect(container.querySelectorAll('.ms-why > section')).toHaveLength(3);
});
