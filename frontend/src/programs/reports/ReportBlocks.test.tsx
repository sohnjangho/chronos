// 보고서 블록 본문(BlockBody) · 서버 등록부의 고르개 · 옛 보고서 화면 고정.
// 고정 자료(__fixtures__/blocks/*.json)는 서버가 만든 블록 그대로 — 서버 시험(test_report_outputs.py)이 같은 파일을 HTML · Word 로 본다.
import { render, screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { afterEach, beforeEach, describe, expect, it, test, vi } from 'vitest';
import { useCurrentSchedule } from '../../os/currentSchedule';
import { useWindows } from '../../os/windowStore';
import { bindingGroups, bindingLabel, loadBindings, resetBindings } from '../../shared/reports/bindings';
import OLD from '../../shared/reports/__fixtures__/old_report.json';
import type { ReportBlock, TemplateSection } from '../../shared/reports/reportsApi';
import { forgetSchedules } from '../../shared/schedule/scheduleStore';
import { setup } from '../../shared/schedule/testKit';
import { json } from '../../test-helpers';
import { BlockBody, Tables } from './ReportBlockBody';
import Reports from './Reports';

/** 서버가 내보내는 모양 — 손으로 적은 고정 자료(_frame.json)에 빠진 칸은 서버 모델의 기본값(ReportBlock.model_validate 와 같다). */
const served = (b: Partial<ReportBlock>): ReportBlock =>
  ({ text: '', auto_text: false, metrics: [], table: null, chart: null, width: 'full', lead: '', tables: [], ...b }) as ReportBlock;

const files = import.meta.glob<Partial<ReportBlock>>('../../shared/reports/__fixtures__/blocks/*.json', { eager: true, import: 'default' });
const FRAME = served(files['../../shared/reports/__fixtures__/blocks/_frame.json']);

/** 서버 시험의 texts_of 와 같은 목록: lead · caption · note · (줄이 있을 때) 묶음 이름 · 열 · 첫 줄의 칸(「\n」 로 나눔) · 외 n개 ·
 *  카드의 이름 · 값 · (tables · 옛 표의 줄 · kpi 카드가 없을 때) text 의 줄. */
function textsOf(blk: ReportBlock): string[] {
  const out = [blk.lead ?? ''];
  for (const t of blk.tables ?? []) {
    out.push(t.caption, t.note);
    // 줄이 없으면 표 대신 note(또는 빈 글) — 묶음 머리 · 열 머리는 그리지 않는다(R-18)
    if (t.rows.length) out.push(...t.groups.map((g) => g.label), ...t.columns, ...t.rows[0].flatMap((c) => String(c).split('\n')));
    if (t.more) out.push(`외 ${t.more}개`);
  }
  out.push(...blk.metrics.flatMap((m) => [m.label, m.value]));
  if (!blk.tables?.length && !blk.table?.rows.length && !(blk.block_kind === 'kpi' && blk.metrics.length)) {
    out.push(...blk.text.split('\n').map((ln) => ln.trim()));
  }
  return out.filter(Boolean);
}

beforeEach(() => {
  localStorage.clear();
  resetBindings();
  setup();
  useWindows.setState({ open: vi.fn() } as never);
});

afterEach(() => {
  forgetSchedules();
  useCurrentSchedule.setState({ current: null });
  localStorage.clear();
  vi.unstubAllGlobals();
});

describe.each(Object.entries(files))('%s', (_name, raw) => {
  it('lead · 표 제목 · 열 · 첫 줄 · 외 n개 · note · 카드 · 글이 화면에 있다', () => {
    const blk = served(raw);
    render(<BlockBody blk={blk} />);
    expect(textsOf(blk).length).toBeGreaterThan(0);
    for (const t of textsOf(blk)) expect(screen.getAllByText(t, { exact: false }).length, t).toBeGreaterThan(0);
  });
});

// Task 5 의 규칙(PDF · Word 와 같다)
test('줄 없는 표는 열 머리 없이 note 만, note 도 없으면 「해당 자료가 없습니다.」', () => {
  const blk = served({
    id: 'e', heading: '빈 표', block_kind: 'table', data_binding: 'manual_input',
    tables: [
      { caption: '하나', columns: ['열가'], groups: [], rows: [], more: 0, note: '줄이 없습니다', row_links: [] },
      { caption: '둘', columns: ['열나'], groups: [], rows: [], more: 0, note: '', row_links: [] },
    ],
  });
  render(<BlockBody blk={blk} />);
  expect(screen.queryByRole('table')).toBeNull();
  expect(screen.queryByText('열가')).toBeNull();
  expect(screen.getByText('줄이 없습니다')).toBeVisible();
  expect(screen.getByText('해당 자료가 없습니다.')).toBeVisible();
});

// R-18: 표 아래는 표 → 「외 n개」 → note. 줄 없는 표는 caption → note(없으면 빈 글) → 「외 n개」(묶음 · 열 머리 없음)
test('표 아래의 차례는 표 → 외 n개 → note, 줄 없는 표는 제목 → note → 외 n개', () => {
  const blk = served({
    id: 'o', heading: '차례', block_kind: 'table', data_binding: 'manual_input',
    tables: [
      { caption: '줄 있음', columns: ['가'], groups: [], rows: [['하나']], more: 4, note: '크리티컬 3 → 4개', row_links: [] },
      { caption: '줄 없음', columns: ['열나'], groups: [{ label: '묶음나', span: 1 }], rows: [], more: 2, note: '없음 글', row_links: [] },
    ],
  });
  const { container } = render(<BlockBody blk={blk} />);
  const order = (texts: string[]) => texts.map((t) => container.textContent?.indexOf(t) ?? -1);
  const [tbl, more4, note] = order(['하나', '외 4개', '크리티컬 3 → 4개']);
  expect(tbl).toBeGreaterThan(-1);
  expect(more4).toBeGreaterThan(tbl);
  expect(note).toBeGreaterThan(more4);
  const [cap, empty, more2] = order(['줄 없음', '없음 글', '외 2개']);
  expect(empty).toBeGreaterThan(cap);
  expect(more2).toBeGreaterThan(empty);
  expect(screen.queryByText('묶음나')).toBeNull();
  expect(screen.queryByText('열나')).toBeNull();
});

test('「외 n개」는 1 이상의 정수일 때만', () => {
  const tbl = (more: unknown) => ({ caption: '', columns: ['가'], groups: [], rows: [['하나']], more: more as number, note: '', row_links: [] });
  const blk = served({ id: 'm', heading: '수', block_kind: 'table', data_binding: 'manual_input', tables: [true, '3', 0, -2, 2.5, null].map(tbl) });
  render(<BlockBody blk={blk} />);
  expect(screen.queryByText(/외 .*개/)).toBeNull();
});

test('묶음 머리는 칸을 가로로 묶고, 칸의 둘째 줄은 small, 표마다 이름이 있다', () => {
  render(<Tables blk={FRAME} />);
  const table = screen.getByRole('table', { name: '첫 표' });
  const group = within(table).getByRole('columnheader', { name: '기한 기준' });
  expect(group).toHaveAttribute('colspan', '3');
  expect(within(table).getByText('기한 조건').tagName).toBe('SMALL');
});

test('lead 만 있는 블록은 lead 만(빈 글을 덧붙이지 않는다)', () => {
  render(<BlockBody blk={served({ id: 'l', heading: '한 줄', block_kind: 'table', data_binding: 'manual_input', lead: '수가 없습니다' })} />);
  expect(screen.getByText('수가 없습니다')).toBeVisible();
  expect(screen.queryByText('해당 자료가 없습니다.')).toBeNull();
});

test('http(s) 주소만 링크(새 창 · noopener) — javascript: · data: 와 칸의 <script> 는 글', () => {
  const blk = served({
    id: 'x', heading: '근거', block_kind: 'table', data_binding: 'manual_input',
    tables: [{
      caption: '근거 줄', columns: ['제목', '비고'], groups: [], more: 0, note: '',
      rows: [['첫 근거', '<script>alert(1)</script>'], ['둘째 근거', ''], ['셋째 근거', ''], ['넷째 근거', '']],
      row_links: ['https://example.com/a', 'javascript:alert(1)', 'data:text/html,<b>x</b>', 'HTTP://example.com/b'],
    }],
  });
  const { container } = render(<BlockBody blk={blk} />);
  const links = screen.getAllByRole('link');
  expect(links.map((a) => a.getAttribute('href'))).toEqual(['https://example.com/a', 'HTTP://example.com/b']);
  for (const a of links) {
    expect(a).toHaveAttribute('target', '_blank');
    expect(a).toHaveAttribute('rel', 'noopener noreferrer');
  }
  expect(screen.getByText('둘째 근거').closest('a')).toBeNull();
  expect(screen.getByText('셋째 근거').closest('a')).toBeNull();
  expect(screen.getByText('<script>alert(1)</script>')).toBeVisible();
  expect(container.querySelector('script')).toBeNull();
  expect(container.innerHTML).not.toContain('javascript:');
});

test('외 n개 옆 [창에서 보기]는 여는 창이 있을 때만', async () => {
  const { unmount } = render(<Tables blk={FRAME} />);
  expect(screen.getByText('외 3개', { exact: false })).toBeVisible();
  expect(screen.queryByRole('button', { name: /창에서 보기/ })).toBeNull();
  unmount();

  const onOpen = vi.fn();
  render(<Tables blk={FRAME} onOpen={onOpen} />);
  await userEvent.click(screen.getByRole('button', { name: '첫 표 창에서 보기' }));
  expect(onOpen).toHaveBeenCalledOnce();
});

test('kpi 에 카드가 없고 글이 있으면 그 글, 카드가 있으면 글은 그리지 않는다', () => {
  const kpi = served({ id: 'k', heading: '지표', block_kind: 'kpi', data_binding: 'kpi_summary', text: '숨은 글', metrics: [{ label: 'SPI', value: '1.05' }] });
  render(<BlockBody blk={kpi} />);
  expect(screen.getByText('1.05')).toBeVisible();
  expect(screen.queryByText('숨은 글')).toBeNull();
});

// ── 등록부 ──

const REGISTRY = {
  groups: ['요약·지표', '위험·조건', '실적·변경', '그 밖'],
  items: [
    { id: 'summary_prose', label: '요약 문단', group: '요약·지표', kind: 'prose', half: true, window: null },
    { id: 'wbs_table', label: 'WBS 표', group: '실적·변경', kind: 'table', half: false, window: 'progress' },
    { id: 'manual_input', label: '직접 입력', group: '그 밖', kind: 'manual', half: true, window: null },
  ],
};

test('loadBindings 는 여러 곳이 불러도 요청 한 번, 이름표는 서버 것', async () => {
  const fn = vi.fn(async () => json(200, REGISTRY));
  vi.stubGlobal('fetch', fn);
  await Promise.all([loadBindings(), loadBindings()]);
  await loadBindings();
  expect(fn).toHaveBeenCalledTimes(1);
  expect(bindingLabel('wbs_table')).toBe('WBS 표');
  expect(bindingGroups().map((g) => g.group)).toEqual(['요약·지표', '실적·변경', '그 밖']); // 빈 묶음(위험·조건)은 없다
});

test('불러오기 전에도 고르개가 비지 않는다(옛 열 가지)', () => {
  expect(bindingGroups().flatMap((g) => g.items)).toHaveLength(10);
  expect(bindingLabel('kpi_summary')).toBe('핵심 공정 지표 (KPI)');
  expect(bindingLabel(null)).toBe('');
});

const REPORT_BASE = {
  schedule_id: 1, template_id: 11, template_name: '발주처 월간 양식', cadence: 'monthly', status: 'draft',
  updated_at: '2027-03-15T09:00:00Z', style: { ...OLD.style, header_note: '', learned_rules: [] },
};

const tplOf = (sections: TemplateSection[]) => ({
  id: 11, builtin_key: null, schedule_id: 1, project_name: '5층 사무동 신축', cadence: 'monthly', name: '발주처 월간 양식',
  is_default: true, is_builtin: false, source_file_id: null, source_file_name: null, sections,
  style: REPORT_BASE.style, created_by: '김하늘', updated_at: '2027-03-15T09:00:00Z',
});

const SECTIONS: TemplateSection[] = [
  { id: 's1', heading: '1. 요약', block_kind: 'prose', data_binding: 'summary_prose', table_columns: [], section_prompt: '' },
  { id: 's2', heading: '2. 조건 점검', block_kind: 'table', data_binding: 'condition_check', table_columns: [], section_prompt: '' },
];

const smallReport = (blocks: ReportBlock[]) => ({
  ...REPORT_BASE, id: 101, period_label: '2027년 3월', title: '3월 보고서', data_date: '2027-03-15', schedule_version: 1, created_by: '김하늘', blocks,
});

/** 실제 보고서 화면에 줄 가짜 서버: 등록부 · 양식 하나 · 보고서 하나(나머지는 일정 시험 서버). */
function stubServer(registry: () => Response, sections: TemplateSection[], report: { id: number }) {
  const base = globalThis.fetch;
  const fn = vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
    const url = String(input);
    const method = (init?.method ?? 'GET').toUpperCase();
    if (url === '/api/reports/bindings') return registry();
    if (url.startsWith('/api/reports/templates?')) return json(200, { current_project: [tplOf(sections)], other_projects: [], builtins: [] });
    if (url === '/api/reports/templates/11' && method === 'PATCH') return json(200, tplOf(JSON.parse(String(init?.body)).sections));
    if (url === '/api/schedules/1/reports' && method === 'GET') return json(200, { items: [report] });
    if (url === `/api/schedules/1/reports/${report.id}` && method === 'GET') return json(200, report);
    return base(input, init);
  });
  vi.stubGlobal('fetch', fn);
  return fn;
}

test('고르개는 서버 묶음대로 optgroup 으로 나뉜다(빈 묶음은 없다)', async () => {
  stubServer(() => json(200, REGISTRY), SECTIONS.slice(0, 1), smallReport([]));
  render(<Reports windowId="w1" params={{ id: '1' }} />);
  const select = await screen.findByRole('combobox', { name: '1. 요약 연결 자료' });
  expect(Array.from(select.querySelectorAll('optgroup')).map((g) => g.label)).toEqual(['요약·지표', '실적·변경', '그 밖']);
  expect(within(select).getAllByRole('option').map((o) => o.textContent)).toEqual(['요약 문단', 'WBS 표', '직접 입력']);
});

test('등록부를 못 받으면 옛 열 가지가 보인다', async () => {
  stubServer(() => json(500, { code: 'boom', message: '서버 오류', detail: null }), SECTIONS.slice(0, 1), smallReport([]));
  render(<Reports windowId="w1" params={{ id: '1' }} />);
  const select = await screen.findByRole('combobox', { name: '1. 요약 연결 자료' });
  expect(within(select).getAllByRole('option')).toHaveLength(10);
  expect(within(select).getByRole('option', { name: '마일스톤 달성·예측 표' })).toBeInTheDocument();
});

test('모르는 연결 자료는 「알 수 없는 연결 자료」 · 직접 입력으로 다룸을 글로 알리고, 저장해도 값을 바꾸지 않는다', async () => {
  const blk = served({ id: 's2', heading: '2. 조건 점검', block_kind: 'table', data_binding: 'condition_check', text: '조건이 없습니다.' });
  const fetchMock = stubServer(() => json(200, REGISTRY), SECTIONS, smallReport([blk]));
  render(<Reports windowId="w1" params={{ id: '1' }} />);

  const select = (await screen.findByRole('combobox', { name: '2. 조건 점검 연결 자료' })) as HTMLSelectElement;
  expect(select.value).toBe('condition_check');
  expect(within(select).getByRole('option', { name: '? 알 수 없는 연결 자료' })).toBeInTheDocument();
  const inspector = screen.getByRole('complementary', { name: '양식 연결 및 말투 기억' });
  expect(within(inspector).getByText('? 알 수 없는 연결 자료(condition_check) — 직접 입력으로 다룹니다')).toBeVisible();

  const sheet = screen.getByRole('article', { name: '보고서 본문' });
  expect(within(sheet).getByText('? 알 수 없는 연결 자료(condition_check) — 직접 입력으로 다룹니다')).toBeVisible();
  expect(within(sheet).getByText('조건이 없습니다.')).toBeVisible();

  await userEvent.click(screen.getByRole('button', { name: '양식 변경 저장' }));
  await waitFor(() => expect(fetchMock.mock.calls.some(([u, i]) => String(u) === '/api/reports/templates/11' && i?.method === 'PATCH')).toBe(true));
  const call = fetchMock.mock.calls.find(([u, i]) => String(u) === '/api/reports/templates/11' && i?.method === 'PATCH');
  expect(JSON.parse(String(call?.[1]?.body)).sections[1]).toMatchObject({ data_binding: 'condition_check', block_kind: 'table' });
});

test('보고서의 「외 n개」 옆 [창에서 보기]는 등록부의 창을 같은 일정으로 연다', async () => {
  const open = vi.fn(() => 'w9');
  useWindows.setState({ open } as never);
  const blk = served({ ...FRAME, id: 's2', heading: '2. WBS', data_binding: 'wbs_table' });
  stubServer(() => json(200, REGISTRY), SECTIONS.slice(0, 1), smallReport([blk]));
  render(<Reports windowId="w1" params={{ id: '1' }} />);
  await userEvent.click(await screen.findByRole('button', { name: '첫 표 창에서 보기' }));
  expect(open).toHaveBeenCalledExactlyOnceWith('progress', { id: '1' });
});

// ── 옛 보고서(Task 1 의 old_report.json · 블록 17개)는 화면에서도 그대로 보인다 ──

test('옛 보고서 17블록이 이 작업 전과 같게 보인다', async () => {
  const blocks = OLD.blocks as unknown as ReportBlock[];
  const report = { ...REPORT_BASE, ...OLD.report, id: 301, blocks };
  stubServer(() => json(404, { code: 'not_found', message: '찾을 수 없습니다.', detail: null }), OLD.sections as TemplateSection[], report);
  render(<Reports windowId="w1" params={{ id: '1' }} />);
  const sheet = await screen.findByRole('article', { name: '보고서 본문' });
  await within(sheet).findByText('1. 월간 공정 요약');

  const heads = within(sheet).getAllByRole('heading', { level: 2 });
  expect(heads.map((h) => h.textContent)).toEqual(blocks.map((b) => b.heading));
  expect(within(sheet).queryByText(/알 수 없는 연결 자료/)).toBeNull();
  blocks.forEach((blk, i) => expectOldBlock(blk, heads[i].closest('section') as HTMLElement));
});

function expectOldBlock(blk: ReportBlock, sec: HTMLElement) {
  const box = within(sec);
  if (blk.block_kind === 'prose' || blk.block_kind === 'manual') {
    const area = box.getByRole('textbox', { name: `${blk.heading} 본문` }) as HTMLTextAreaElement;
    expect(area.value, blk.id).toBe(blk.text);
    expect(area.placeholder).toBe(blk.block_kind === 'manual' ? '직접 입력할 내용을 적어 주세요.' : '');
    expect(box.queryByRole('note', { name: `${blk.heading} 자동 문안 안내` }) !== null, blk.id).toBe(blk.auto_text === true);
  } else if (blk.block_kind === 'kpi') {
    const cards = Array.from(sec.querySelectorAll('.rp-kpi-card')).map((c) => c.textContent);
    expect(cards).toEqual(blk.metrics.map((m) => `${m.label}${m.value}${m.sub ?? ''}`));
  } else if (blk.block_kind === 'table') {
    expectOldTable(blk, sec);
  } else {
    const name = blk.chart?.kind === 'spi_trend' ? 'SPI 추이 차트' : '월간 공정률 S-커브';
    const points = blk.chart?.points.length ?? 0;
    expect(box.queryByRole('img', { name }) !== null, blk.id).toBe(points > 0);
    if (points === 0) expect(box.getByText('표시할 차트 데이터가 없습니다.')).toBeVisible();
    if (blk.chart?.kind === 'spi_trend' && points) expect(sec.querySelectorAll('circle')).toHaveLength(points);
    if (blk.text) expect(box.getByText(blk.text)).toBeVisible();
  }
}

function expectOldTable(blk: ReportBlock, sec: HTMLElement) {
  const box = within(sec);
  if (!blk.table?.rows.length) {
    expect(box.queryByRole('table'), blk.id).toBeNull();
    expect(box.getByText(blk.text || '해당 자료가 없습니다.')).toBeVisible();
    return;
  }
  const table = box.getByRole('table');
  expect(within(table).getAllByRole('columnheader').map((th) => th.textContent)).toEqual(blk.table.columns);
  expect(within(table).getAllByRole('cell').map((td) => td.textContent)).toEqual(blk.table.rows.flat().map((c) => String(c ?? '—')));
}
