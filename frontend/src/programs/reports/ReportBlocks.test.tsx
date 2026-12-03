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
import { BlockBody, Tables, isNumCell, safeHref } from './ReportBlockBody';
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
    // 정확히 같은 글의 요소(부분 일치가 아니다 — 짧은 열 이름이 다른 글에 걸려 거짓 통과하지 않게)
    for (const t of textsOf(blk)) expect(screen.getAllByText(t).length, t).toBeGreaterThan(0);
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

// 서버 safe_href 시험의 12가지 + 서버(Python strip)와 JS trim 이 달랐던 넷(BOM · \x1f · \x85 앞, \x1f 뒤)
test.each([
  ['http://example.com/x', 'http://example.com/x'],
  ['https://example.com/x?a=1&b=2', 'https://example.com/x?a=1&b=2'],
  ['HTTPS://example.com/X', 'HTTPS://example.com/X'],
  ['  https://example.com/  ', 'https://example.com/'],
  ['javascript:alert(1)', null],
  [' JavaScript:alert(1)', null],
  ['data:text/html,x', null],
  ['vbscript:x', null],
  ['//example.com/x', null],
  ['ftp://example.com/x', null],
  ['example.com', null],
  ['', null],
  ['\ufeffhttps://example.com/b', null],
  ['\x1fhttps://example.com/c', 'https://example.com/c'],
  ['\x85https://example.com/d', 'https://example.com/d'],
  ['https://example.com/e\x1f', 'https://example.com/e'],
])('safeHref(%j) 는 서버와 같게 %j', (url, out) => {
  expect(safeHref(url)).toBe(out);
});

test('글이 아닌 묶음 이름 · 칸 · lead · note · 제목 · 열도 화면을 멈추지 않고 글로 보인다', () => {
  const odd = (v: unknown) => v as string;
  const blk = served({
    id: 'n', heading: '이상한 값', block_kind: 'table', data_binding: 'manual_input', lead: odd(42),
    tables: [
      { caption: odd(7), columns: [odd(3), '나'], groups: [{ label: odd({ a: 1 }), span: 1 }, { label: odd(5), span: 1 }], rows: [[odd({ b: 2 }), odd(9)]], more: 0, note: odd({ c: 3 }), row_links: [] },
      { caption: '빈 표', columns: [], groups: [], rows: [], more: 0, note: odd(8), row_links: [] },
    ],
  });
  render(<BlockBody blk={blk} />);
  expect(screen.getByText('42')).toBeVisible();
  expect(screen.getByText('7')).toBeVisible();
  expect(screen.getByRole('columnheader', { name: '5' })).toBeVisible();
  expect(screen.getByRole('columnheader', { name: '3' })).toBeVisible();
  expect(screen.getByRole('cell', { name: '9' })).toBeVisible();
  expect(screen.getByText('8')).toBeVisible();
  expect(screen.getAllByText('[object Object]')).toHaveLength(3); // 묶음 이름 · 칸 · note
});

test('옛 KPI 카드 · 옛 표의 글이 아닌 값도 화면을 멈추지 않고 글로 보인다(빈 칸은 그대로 —)', () => {
  const odd = (v: unknown) => v as string;
  const kpi = served({ id: 'k', heading: '옛 지표', block_kind: 'kpi', data_binding: 'kpi_summary', metrics: [{ label: odd({ a: 1 }), value: odd(1.05), sub: odd({ b: 2 }) }] });
  const { unmount } = render(<BlockBody blk={kpi} />);
  expect(screen.getByText('1.05')).toBeVisible();
  expect(screen.getAllByText('[object Object]')).toHaveLength(2); // 이름 · 밑글
  unmount();

  const old = served({
    id: 't', heading: '옛 표', block_kind: 'table', data_binding: 'wbs_table',
    table: { columns: [odd({ c: 3 }), '나'], rows: [[odd({ d: 4 }), odd(null)]] },
  });
  render(<BlockBody blk={old} />);
  const table = screen.getByRole('table', { name: '옛 표' });
  expect(within(table).getAllByText('[object Object]')).toHaveLength(2); // 열 · 칸
  expect(within(table).getByRole('cell', { name: '—' })).toBeVisible();
});

test('빈 줄 [] 은 인쇄처럼 빈 칸 하나', () => {
  const blk = served({
    id: 'r', heading: '빈 줄', block_kind: 'table', data_binding: 'manual_input',
    tables: [{ caption: '표', columns: ['가', '나'], groups: [], rows: [['하나', '둘'], []], more: 0, note: '', row_links: [] }],
  });
  render(<BlockBody blk={blk} />);
  const rows = within(screen.getByRole('table', { name: '표' })).getAllByRole('row');
  expect(rows.map((r) => within(r).queryAllByRole('cell').length)).toEqual([0, 2, 1]);
});

// 실행 확인 7(abc-fix 8a): 좁은 칸에서 날짜가 「2027.03.2 / 2」로 끊겼다 — 날짜 · 수 칸은 줄바꿈하지 않는다(서버 export_blocks.is_num 과
// 같은 경우들, 인쇄의 td.num 과 같은 규칙). 낱말이 든 칸은 전처럼 접힌다.
test.each([
  ['2027.03.22', true], ['03.22', true], ['2027.03.04~2027.03.31', true], ['34.6%', true], ['−6.9%p', true], ['+2', true],
  ['1,200', true], ['7일', true], ['−3.2℃', true], ['2027.03.22\n실적', true],
  ['+2일 초과', false], ['여유 7일', false], ['골조 완료', false], ['—', false], ['', false], ['v3', false],
])('날짜 · 수 칸은 줄바꿈하지 않는다: %j → %s', (cell, num) => {
  expect(isNumCell(cell)).toBe(num);
  const blk = served({
    id: 'n', heading: '수 칸', block_kind: 'table', data_binding: 'manual_input',
    tables: [{ caption: '표', columns: ['가'], groups: [], rows: [[cell]], more: 0, note: '', row_links: [] }],
  });
  render(<BlockBody blk={blk} />);
  expect(within(screen.getByRole('table', { name: '표' })).getAllByRole('cell')[0].classList.contains('is-num')).toBe(num);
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
  expect(bindingLabel('kpi_summary')).toBe('핵심 일정 지표 (KPI)');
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
    if (url === `/api/schedules/1/reports/${report.id}/regenerate` && method === 'POST') return json(200, report);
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

test('등록부를 한 번 못 받아도 다음에 열 때 다시 묻는다(500 → 200)', async () => {
  let calls = 0;
  const fetchMock = stubServer(() => (++calls === 1 ? json(500, { code: 'boom', message: '서버 오류', detail: null }) : json(200, REGISTRY)), SECTIONS.slice(0, 1), smallReport([]));
  const first = render(<Reports windowId="w1" params={{ id: '1' }} />);
  expect(within(await screen.findByRole('combobox', { name: '1. 요약 연결 자료' })).getAllByRole('option')).toHaveLength(10);
  first.unmount();

  render(<Reports windowId="w1" params={{ id: '1' }} />);
  await waitFor(() => {
    const select = screen.getByRole('combobox', { name: '1. 요약 연결 자료' });
    expect(Array.from(select.querySelectorAll('optgroup')).map((g) => g.label)).toEqual(['요약·지표', '실적·변경', '그 밖']);
  });
  expect(fetchMock.mock.calls.filter(([u]) => String(u) === '/api/reports/bindings')).toHaveLength(2);
});

const UNKNOWN_TPL_NOTE = '? 이 화면이 모르는 연결 자료(condition_check) — 연결 자료 목록을 읽지 못했거나 목록에 없습니다. 저장하면 그대로 남습니다';
const UNKNOWN_BLOCK_NOTE = '? 이 화면이 모르는 연결 자료(condition_check) — 저장된 모양대로 보입니다';
const patchBodies = (fetchMock: ReturnType<typeof stubServer>) =>
  fetchMock.mock.calls.filter(([u, i]) => String(u) === '/api/reports/templates/11' && i?.method === 'PATCH').map(([, i]) => JSON.parse(String(i?.body)));

test('모르는 연결 자료는 사실대로 알리고(뱃지 「알 수 없음」), 그대로 저장한다', async () => {
  const blk = served({ id: 's2', heading: '2. 조건 점검', block_kind: 'table', data_binding: 'condition_check', text: '조건이 없습니다.' });
  const fetchMock = stubServer(() => json(200, REGISTRY), SECTIONS, smallReport([blk]));
  render(<Reports windowId="w1" params={{ id: '1' }} />);

  const select = (await screen.findByRole('combobox', { name: '2. 조건 점검 연결 자료' })) as HTMLSelectElement;
  expect(select.value).toBe('condition_check');
  expect(within(select).getByRole('option', { name: '? 알 수 없는 연결 자료(condition_check)' })).toBeInTheDocument();
  const inspector = screen.getByRole('complementary', { name: '양식 연결 및 말투 기억' });
  const card = select.closest('.rp-sec-card') as HTMLElement;
  expect(within(card).getByText('? 알 수 없음')).toBeVisible();
  expect(within(card).queryByText('직접 입력', { ignore: 'option, script, style' })).toBeNull(); // 뱃지(고르개의 옵션 「직접 입력」은 뺀다)
  expect(within(inspector).getByText(UNKNOWN_TPL_NOTE)).toBeVisible();
  expect(within(inspector).queryByText(/직접 입력으로 다룹니다/)).toBeNull();

  const sheet = screen.getByRole('article', { name: '보고서 본문' });
  expect(within(sheet).getByText(UNKNOWN_BLOCK_NOTE)).toBeVisible();
  expect(within(sheet).getByText('조건이 없습니다.')).toBeVisible();

  await userEvent.click(screen.getByRole('button', { name: '양식 변경 저장' }));
  await waitFor(() => expect(patchBodies(fetchMock)).toHaveLength(1));
  expect(patchBodies(fetchMock)[0].sections[1]).toMatchObject({ data_binding: 'condition_check', block_kind: 'table' });
});

test('모르는 값에서 다른 값으로 바꿀 때는 확인 한 줄 — [그대로 두기]면 그대로', async () => {
  stubServer(() => json(200, REGISTRY), SECTIONS, smallReport([]));
  render(<Reports windowId="w1" params={{ id: '1' }} />);
  const select = (await screen.findByRole('combobox', { name: '2. 조건 점검 연결 자료' })) as HTMLSelectElement;
  await userEvent.selectOptions(select, 'wbs_table');
  const confirm = screen.getByRole('group', { name: '연결 자료 바꾸기 확인' });
  expect(confirm).toHaveTextContent('「WBS 표」(으)로 바꿉니다 — 저장하면 원래 연결 자료(condition_check)는 이 양식에서 빠집니다');
  expect(select.value).toBe('condition_check');
  await userEvent.click(within(confirm).getByRole('button', { name: '그대로 두기' }));
  expect(screen.queryByRole('group', { name: '연결 자료 바꾸기 확인' })).toBeNull();
  expect(select.value).toBe('condition_check');
});

test('바꾼 뒤에도 원래 값을 고를 수 있고, 저장 본문은 마지막 고른 값', async () => {
  const fetchMock = stubServer(() => json(200, REGISTRY), SECTIONS, smallReport([]));
  render(<Reports windowId="w1" params={{ id: '1' }} />);
  const select = (await screen.findByRole('combobox', { name: '2. 조건 점검 연결 자료' })) as HTMLSelectElement;
  await userEvent.selectOptions(select, 'wbs_table');
  await userEvent.click(within(screen.getByRole('group', { name: '연결 자료 바꾸기 확인' })).getByRole('button', { name: '바꾸기' }));
  expect(select.value).toBe('wbs_table');
  expect(screen.queryByText(UNKNOWN_TPL_NOTE)).toBeNull();
  const back = within(select).getByRole('option', { name: '? 알 수 없는 연결 자료(condition_check)' });

  await userEvent.click(screen.getByRole('button', { name: '양식 변경 저장' }));
  await waitFor(() => expect(patchBodies(fetchMock)).toHaveLength(1));
  expect(patchBodies(fetchMock)[0].sections[1]).toMatchObject({ data_binding: 'wbs_table', block_kind: 'table' });

  const select2 = screen.getByRole('combobox', { name: '2. 조건 점검 연결 자료' }) as HTMLSelectElement;
  expect(within(select2).getByRole('option', { name: back.textContent ?? '' })).toBeInTheDocument();
  await userEvent.selectOptions(select2, 'condition_check');
  expect(screen.queryByRole('group', { name: '연결 자료 바꾸기 확인' })).toBeNull(); // 원래 값으로 돌아갈 때는 묻지 않는다
  expect(select2.value).toBe('condition_check');
  await userEvent.click(screen.getByRole('button', { name: '양식 변경 저장' }));
  await waitFor(() => expect(patchBodies(fetchMock)).toHaveLength(2));
  expect(patchBodies(fetchMock)[1].sections[1]).toMatchObject({ data_binding: 'condition_check', block_kind: 'table' });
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

/** 첫 등록부 요청은 실패(FALLBACK 으로 그림), 다음부터는 받는다 — 같은 창에서 [다시 만들기]가 목록을 다시 읽을 때 도착한다. */
const failOnce = (registry: object) => {
  let calls = 0;
  return () => (++calls === 1 ? json(500, { code: 'boom', message: '서버 오류', detail: null }) : json(200, registry));
};

async function regenerate() {
  const bar = document.querySelector('.rp-toolbar') as HTMLElement;
  await userEvent.click(within(bar).getByRole('button', { name: '다시 만들기' }));
  await userEvent.click(within(screen.getByRole('group', { name: '다시 만들기 확인' })).getByRole('button', { name: '다시 만들기' }));
}

test('등록부가 늦게 와도(FALLBACK 으로 그린 뒤) 같은 창에서 [창에서 보기]가 나타난다', async () => {
  const blk = served({ ...FRAME, id: 's2', heading: '2. WBS', data_binding: 'wbs_table' });
  stubServer(failOnce(REGISTRY), SECTIONS.slice(0, 1), smallReport([blk]));
  render(<Reports windowId="w1" params={{ id: '1' }} />);
  await screen.findByRole('table', { name: '첫 표' });
  expect(screen.queryByRole('button', { name: '첫 표 창에서 보기' })).toBeNull(); // 옛 열 가지에는 여는 창이 없다
  await regenerate();
  expect(await screen.findByRole('button', { name: '첫 표 창에서 보기' })).toBeVisible();
});

test('FALLBACK 중에 연 카드도 등록부가 오면 같은 값의 옵션은 하나', async () => {
  const withCond = { ...REGISTRY, items: [...REGISTRY.items, { id: 'condition_check', label: '조건 점검', group: '위험·조건', kind: 'table', half: true, window: 'conditions' }] };
  stubServer(failOnce(withCond), SECTIONS, smallReport([]));
  render(<Reports windowId="w1" params={{ id: '1' }} />);
  const select = await screen.findByRole('combobox', { name: '2. 조건 점검 연결 자료' });
  expect(select.querySelectorAll('option[value="condition_check"]')).toHaveLength(1); // 모르는 값 하나
  await regenerate();
  await waitFor(() => expect(within(select).getByRole('option', { name: '조건 점검' })).toBeInTheDocument());
  expect(select.querySelectorAll('option[value="condition_check"]')).toHaveLength(1);
  expect(within(select).queryByRole('option', { name: '? 알 수 없는 연결 자료(condition_check)' })).toBeNull();
});

test('글 블록에 칠 때 다른 블록의 표는 다시 그리지 않는다(memo · [창에서 보기] 함수 고정)', async () => {
  const prose = served({ id: 's1', heading: '1. 요약', block_kind: 'prose', data_binding: 'summary_prose', text: '요약' });
  const table = served({ ...FRAME, id: 's2', heading: '2. WBS', data_binding: 'wbs_table' }); // wbs_table 은 등록부에서 창이 있다
  stubServer(() => json(200, REGISTRY), SECTIONS.slice(0, 1), smallReport([prose, table]));
  render(<Reports windowId="w1" params={{ id: '1' }} />);
  await screen.findByRole('table', { name: '첫 표' });
  const cells = new Set(FRAME.tables?.flatMap((t) => t.rows.flat()));
  const split = vi.spyOn(String.prototype, 'split');
  await userEvent.type(screen.getByRole('textbox', { name: '1. 요약 본문' }), '가');
  const cellSplits = split.mock.contexts.filter((ctx) => cells.has(String(ctx))).length; // 칸을 그릴 때마다 칸 글을 「\n」 로 나눈다
  split.mockRestore();
  expect(cellSplits).toBe(0);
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
  expect(within(sheet).queryByText(/모르는 연결 자료|알 수 없/)).toBeNull();
  blocks.forEach((blk, i) => expectOldBlock(blk, heads[i].closest('section') as HTMLElement));

  // 더해진 글도 잡는다: 블록마다 보이는 글 전체(textContent, 공백은 하나로)를 고정 파일과 견준다.
  const seen = Object.fromEntries(blocks.map((b, i) => [b.id, flat((heads[i].closest('section') as HTMLElement).textContent)]));
  expect(seen).toEqual(await screenGolden(seen));
});

const flat = (s: string | null) => (s ?? '').replace(/\s+/g, ' ').trim();

// 옛 보고서 화면 글의 고정 파일. 다시 쓰기(의도한 화면 변경일 때만):
//   cd frontend && CHRONOS_WRITE_GOLDEN=1 npx vitest run src/programs/reports/ReportBlocks.test.tsx -t '옛 보고서'
// 스위치를 켜면 파일을 쓰고 시험은 일부러 실패한다(켠 채로 통과할 수 없다). 이 프로젝트에는 node 형 정의가 없어 꼴을 적어 둔다.
const fsModule = 'node:fs';
const GOLDEN = '../../shared/reports/__fixtures__/old_report.screen.json';
async function screenGolden(seen: Record<string, string>): Promise<Record<string, string>> {
  const fs = (await import(/* @vite-ignore */ fsModule)) as {
    readFileSync(p: URL, e: 'utf8'): string;
    writeFileSync(p: URL, d: string, e: 'utf8'): void;
    existsSync(p: URL): boolean;
  };
  const here = import.meta.url;
  const file = new URL(GOLDEN, here);
  const env = (globalThis as unknown as { process?: { env: Record<string, string | undefined> } }).process?.env ?? {};
  if (env.CHRONOS_WRITE_GOLDEN === '1') {
    fs.writeFileSync(file, `${JSON.stringify(seen, null, 1)}\n`, 'utf8');
    throw new Error(`${GOLDEN} 를 다시 썼습니다 — 스위치를 끄고 다시 돌리세요`);
  }
  if (!fs.existsSync(file)) throw new Error(`${GOLDEN} 가 없습니다 — CHRONOS_WRITE_GOLDEN=1 로 한 번 만드세요`);
  return JSON.parse(fs.readFileSync(file, 'utf8')) as Record<string, string>;
}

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
