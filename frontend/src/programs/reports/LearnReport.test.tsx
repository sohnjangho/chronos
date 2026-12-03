import { render, screen, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { afterEach, expect, test, vi } from 'vitest';
import { loadBindings, resetBindings } from '../../shared/reports/bindings';
import type { LearnCoverage, LearnOutlineItem, TemplateLearnOut } from '../../shared/reports/reportsApi';
import { json } from '../../test-helpers';
import LearnReport from './LearnReportPanel'; // 「./LearnReport」는 대소문자를 가리지 않는 맥에서 learnReport.ts 로 풀린다
import { filterOutline, headline, learnInfoOf, type LearnInfo } from './learnReport';

const COV: LearnCoverage = {
  source: 'docx',
  headings_total: 4,
  captured: 4,
  bound: 2,
  manual: 2,
  dropped: 2,
  tables_total: 2,
  tables_with_columns: 2,
  order_kept: true,
  llm: 'used',
};

const row = (o: Partial<LearnOutlineItem> & Pick<LearnOutlineItem, 'order' | 'heading' | 'status'>): LearnOutlineItem => ({
  level: 1,
  data_binding: null,
  section_id: null,
  table_columns: [],
  reason: '',
  decided_by: 'rule',
  mark: 'heading',
  ...o,
});

// 견본 월간의 응답을 줄인 것: 이음 2 · 직접 입력 2 · 싣지 않음 2 + 알림 3.
// (계획의 「굵은 글 — 제목 스타일이 있는 문서라…」 까닭은 Task 3 에서 없어졌다 — 서버의 실제 까닭 글로 바꿨다.)
const OUTLINE: LearnOutlineItem[] = [
  row({ order: 3, heading: '3. 공종별 진도 현황', status: 'bound', data_binding: 'wbs_table', section_id: 's3', table_columns: ['공종', '비중', '계획(%)', '실적(%)', '편차'] }),
  row({ order: 4, level: 2, heading: '3.1 토목 공사', status: 'dropped', reason: '아래 단계 — 큰 제목만 항목으로 삼고 그 절의 본문으로 접었습니다' }),
  row({ order: 6, heading: '4. 금월 추진 실적', status: 'manual', data_binding: 'manual_input', section_id: 's5', table_columns: ['구분', '작업'], reason: '맞는 연결 자료가 없습니다 — 원본 표 열을 항목 지시에 남겼습니다' }),
  row({ order: 7, heading: '5. 품질 관리', status: 'manual', data_binding: 'manual_input', section_id: 's6', reason: '에이전트가 항목으로 올렸습니다 — 품질은 따로 보고한다', decided_by: 'agent' }),
  row({ order: 8, heading: '6. 마일스톤', status: 'bound', data_binding: 'milestone_table', section_id: 's7' }),
  row({ order: 9, heading: '가) 자재 반입', status: 'dropped', reason: '목록 — 번호 목록으로 보아 제목으로 삼지 않았습니다', mark: 'list' }),
];
const NOTES = [
  '표 안의 표 1개는 바깥 칸의 글로만 읽었습니다',
  '그림 1개와 머리글·바닥글은 읽지 않았습니다',
  '에이전트가 초안에서 1개를 올리고 0개를 뺐습니다',
];
const INFO: LearnInfo = { summary: '요약', notes: NOTES, outline: OUTLINE, coverage: COV, fileName: 'monthly_sample.docx' };

// outline 14줄 · 싣지 않음 3 · 「기상」은 한 줄에만 · 에이전트 판단 없음
const MANY: LearnInfo = {
  ...INFO,
  outline: Array.from({ length: 14 }, (_, i) =>
    row({
      order: i + 1,
      heading: i === 9 ? `${i + 1}. 기상 현황` : `${i + 1}. 절 ${i + 1}`,
      status: i < 3 ? 'dropped' : i < 8 ? 'bound' : 'manual',
      data_binding: i < 3 ? null : i < 8 ? 'kpi_summary' : 'manual_input',
      reason: i < 3 ? '목차 — 목차 줄이라 항목으로 삼지 않았습니다' : '',
    }),
  ),
};

const OLD_LEARNED = {
  suggested_name: '옛 양식',
  suggested_cadence: 'monthly',
  source_file_id: 1,
  source_file_name: 'old.md',
  analysis_summary: '항목 2개를 추출했습니다.',
  sections: [],
  style: { tone: '', date_format: 'YYYY.MM.DD', number_precision: 1, header_note: '', learned_rules: [] },
  saved_template: null,
} as TemplateLearnOut;

afterEach(() => {
  vi.unstubAllGlobals();
  resetBindings();
});

const outlineRows = () => within(screen.getByRole('list', { name: '원본 절 목록' })).queryAllByRole('listitem');

// ── 순수 함수 ──
test('learnInfoOf reads the new fields and leaves them empty on an old response', () => {
  expect(learnInfoOf(OLD_LEARNED)).toEqual({ summary: '항목 2개를 추출했습니다.', notes: [], outline: [], coverage: null, fileName: 'old.md' });
  const fresh = learnInfoOf({ ...OLD_LEARNED, notes: NOTES, outline: OUTLINE, coverage: COV });
  expect(fresh.outline).toBe(OUTLINE);
  expect(fresh.coverage).toBe(COV);
  expect(fresh.notes).toBe(NOTES);
});

// 최종 고침 U2: 싣지 않은 줄이 있으면 머리 문장 끝에 그 수 — 「전체」 단추(원본 줄 수)와 이어지게. 아래 기대값은 그래서 바뀌었다.
test('headline says the counts as the server gave them', () => {
  expect(headline(COV)).toBe('원본의 절 4개 가운데 4개를 항목으로 — 자료와 이음 2 · 직접 입력 2 · 소제목·목록 등 2줄은 싣지 않음');
  expect(headline({ ...COV, dropped: 0 })).toBe('원본의 절 4개 가운데 4개를 항목으로 — 자료와 이음 2 · 직접 입력 2');
  expect(headline({ ...COV, dropped: 0, headings_total: 5, captured: 3 })).toMatch(/ · 빠진 절 2개$/);
  expect(headline({ ...COV, dropped: 0, order_kept: false })).toMatch(/직접 입력 2 · 순서가 원본과 다릅니다$/);
  expect(headline({ ...COV, source: 'builtin' })).toBe('원본에서 제목을 찾지 못했습니다 — 기본 양식으로 초안을 만들었습니다');
  expect(headline(null)).toBe('');
});

test('filterOutline narrows by kind, by agent decision, and by text in heading · reason · data name', () => {
  expect(filterOutline(OUTLINE, 'all', '')).toHaveLength(6);
  expect(filterOutline(OUTLINE, 'bound', '')).toHaveLength(2);
  expect(filterOutline(OUTLINE, 'manual', '')).toHaveLength(2);
  expect(filterOutline(OUTLINE, 'dropped', '')).toHaveLength(2);
  expect(filterOutline(OUTLINE, 'agent', '').map((r) => r.order)).toEqual([7]);
  expect(filterOutline(OUTLINE, 'all', '  마일스톤 달성 ').map((r) => r.order)).toEqual([8]);
  expect(filterOutline(OUTLINE, 'all', '번호 목록').map((r) => r.order)).toEqual([9]);
  expect(filterOutline(OUTLINE, 'dropped', '토목').map((r) => r.order)).toEqual([4]);
});

// ── 화면 ──
test('says how many of the original sections were kept, and shows every section with a shape and a word', () => {
  render(<LearnReport info={INFO} />);
  expect(screen.getByText('원본의 절 4개 가운데 4개를 항목으로 — 자료와 이음 2 · 직접 입력 2 · 소제목·목록 등 2줄은 싣지 않음')).toBeVisible();
  expect(screen.getByText('자료와 잇지 못한 항목 2개 — 직접 입력으로 두었습니다')).toBeVisible();
  // 알림 목록도 <li> 라서 원본 절 목록 안에서만 센다(preflight 표 1 #18)
  const rows = outlineRows();
  expect(rows).toHaveLength(6);
  expect(within(rows[0]).getByText('● 자료와 이음')).toBeVisible();
  expect(within(rows[0]).getByText('WBS 작업 분류별 진도율 표')).toBeVisible();
  expect(within(rows[0]).getByText('표 열: 공종 · 비중 · 계획(%) · 실적(%) · 편차')).toHaveAttribute('title');
  expect(within(rows[0]).getByText('3. 공종별 진도 현황')).toHaveAttribute('title', '3. 공종별 진도 현황');
  expect(within(rows[2]).getByText('○ 직접 입력')).toBeVisible();
  expect(within(rows[5]).getByText('× 싣지 않음')).toBeVisible();
  expect(within(rows[5]).getByText('목록 — 번호 목록으로 보아 제목으로 삼지 않았습니다')).toBeVisible();
});

test('lines the agent decided carry a word tag, and can be picked out', async () => {
  render(<LearnReport info={INFO} />);
  const rows = outlineRows();
  expect(within(rows[3]).getByText('에이전트 판단')).toBeVisible();
  expect(within(rows[0]).queryByText('에이전트 판단')).toBeNull();
  await userEvent.click(screen.getByRole('button', { name: /에이전트 판단 1/ }));
  expect(screen.getByRole('button', { name: /에이전트 판단 1/ })).toHaveAttribute('aria-pressed', 'true');
  expect(outlineRows()).toHaveLength(1);
});

test('filters by kind and finds by text when the list is long', async () => {
  render(<LearnReport info={MANY} />);
  expect(screen.queryByRole('button', { name: /에이전트 판단/ })).toBeNull();
  await userEvent.click(screen.getByRole('button', { name: /싣지 않음 3/ }));
  expect(outlineRows()).toHaveLength(3);
  await userEvent.click(screen.getByRole('button', { name: /원본 줄 14/ })); // 최종 고침 U2: 「전체」 → 「원본 줄」
  await userEvent.type(screen.getByLabelText('원본 절 찾기'), '기상');
  expect(outlineRows()).toHaveLength(1);
});

// 고침 1회차 M-1: 알림에는 에이전트 · AI 알림도 들어오므로 「읽지 않은 것」이 아니라 「알림」
test('a short list has no search box, and notes are folded into one line', async () => {
  render(<LearnReport info={INFO} />);
  expect(screen.queryByLabelText('원본 절 찾기')).toBeNull();
  expect(screen.getByText('알림 3가지')).toBeVisible();
  expect(screen.queryByText(/읽지 않은 것/)).toBeNull();
  expect(screen.getByText(NOTES[2])).not.toBeVisible();
  await userEvent.click(screen.getByText('알림 3가지'));
  expect(screen.getByText(NOTES[2])).toBeVisible();
});

test('says so when no heading was found, when sections are missing, and when the AI was not used', () => {
  render(<LearnReport info={{ ...INFO, outline: [], coverage: { ...COV, source: 'builtin', headings_total: 0, captured: 0, llm: 'failed' } }} />);
  expect(screen.getByText(/원본에서 제목을 찾지 못했습니다 — 기본 양식으로 초안을 만들었습니다/)).toHaveTextContent(/^▲/);
  // 판정(preflight-rulings [T7]): 계획의 「AI 분석 실패 — 규칙으로만」 대신 이 글
  expect(screen.getByText(/AI 분석을 쓰지 못함 — 규칙으로만/)).toBeVisible();
  // 최종 고침 U2: 싣지 않은 줄의 수가 머리 문장 끝에 붙으므로 그 수가 없는(dropped 0) 응답으로 본다
  expect(headline({ ...COV, dropped: 0, headings_total: 5, captured: 3, order_kept: false })).toMatch(/빠진 절 2개 · 순서가 원본과 다릅니다$/);
});

test('skipped AI says rules only, without calling it a demo', () => {
  render(<LearnReport info={{ ...MANY, coverage: { ...COV, llm: 'skipped' } }} />); // 에이전트 판단 줄이 없는 목록(U6 글이 붙지 않게)
  expect(screen.getByText('AI 분석 없이 규칙으로 · 표 2개 중 2개의 열 이름을 읽음')).toBeVisible();
  expect(screen.queryByText(/시연용/)).toBeNull();
});

test('the head folds the panel and names the file in full', async () => {
  render(<LearnReport info={INFO} />);
  const head = screen.getByRole('button', { name: /원본 읽기 결과/ });
  expect(head).toHaveAttribute('aria-expanded', 'true');
  expect(within(head).getByText('monthly_sample.docx')).toHaveAttribute('title', 'monthly_sample.docx');
  await userEvent.click(head);
  expect(head).toHaveAttribute('aria-expanded', 'false');
  expect(screen.queryByRole('list', { name: '원본 절 목록' })).toBeNull();
});

test('an old response without the new fields draws nothing', () => {
  const { container } = render(<LearnReport info={learnInfoOf(OLD_LEARNED)} />);
  expect(container).toBeEmptyDOMElement();
});

// ── 고침 1회차 ──
// I-1: 찾는 동안에는 단추 수(찾기 글 무시)와 보이는 줄 수가 어긋나므로 「{n}개 중 {m}개」를 보인다.
test('while searching, a line says how many of the filtered lines are shown', async () => {
  render(<LearnReport info={MANY} />);
  expect(screen.queryByText(/개 중 \d+개$/)).toBeNull();
  await userEvent.type(screen.getByLabelText('원본 절 찾기'), '기상');
  expect(screen.getByText('14개 중 1개')).toBeVisible();
  await userEvent.click(screen.getByRole('button', { name: /싣지 않음 3/ }));
  expect(screen.getByText('3개 중 0개')).toBeVisible();
  await userEvent.clear(screen.getByLabelText('원본 절 찾기'));
  expect(screen.queryByText(/개 중 \d+개$/)).toBeNull();
});

// M-3: 머리를 접었다 펴도 고른 분류와 찾기 글이 남는다.
test('folding and unfolding keeps the chosen filter and the search text', async () => {
  render(<LearnReport info={MANY} />);
  await userEvent.click(screen.getByRole('button', { name: /싣지 않음 3/ }));
  await userEvent.type(screen.getByLabelText('원본 절 찾기'), '목차');
  const head = screen.getByRole('button', { name: /원본 읽기 결과/ });
  await userEvent.click(head);
  await userEvent.click(head);
  expect(screen.getByRole('button', { name: /싣지 않음 3/ })).toHaveAttribute('aria-pressed', 'true');
  expect(screen.getByLabelText('원본 절 찾기')).toHaveValue('목차');
  expect(outlineRows()).toHaveLength(3);
});

// M-4: 화면으로 까닭 · 연결 자료 이름에서 찾기
test('the search box finds by reason and by the bound data name', async () => {
  const many = { ...MANY, outline: MANY.outline.map((r, i) => (i === 5 ? { ...r, data_binding: 'milestone_table' as const } : r)) };
  render(<LearnReport info={many} />);
  await userEvent.type(screen.getByLabelText('원본 절 찾기'), '목차 줄');
  expect(outlineRows()).toHaveLength(3);
  await userEvent.clear(screen.getByLabelText('원본 절 찾기'));
  await userEvent.type(screen.getByLabelText('원본 절 찾기'), '마일스톤 달성');
  const rows = outlineRows();
  expect(rows).toHaveLength(1);
  expect(within(rows[0]).getByText('6. 절 6')).toBeVisible();
});

// M-4: coverage 가 없고 outline 만 있으면 — 머리 문장 · 작은 글 없이 목록만
test('without coverage the list still shows, with no headline or small print', () => {
  render(<LearnReport info={{ ...INFO, coverage: null }} />);
  expect(screen.queryByText(/원본의 절/)).toBeNull();
  expect(screen.queryByText(/AI 분석/)).toBeNull();
  expect(screen.queryByText(/자료와 잇지 못한 항목/)).toBeNull();
  expect(outlineRows()).toHaveLength(6);
});

// M-4: 알림만 있으면 — 알림 접힘 줄만, 분류 단추 · 목록 없음
test('with notes only, just the folded notes line shows', () => {
  render(<LearnReport info={{ ...INFO, outline: [], coverage: null }} />);
  expect(screen.getByRole('region', { name: '원본 읽기 결과' })).toBeVisible();
  expect(screen.getByText('알림 3가지')).toBeVisible();
  expect(screen.queryByRole('group', { name: '원본 절 분류' })).toBeNull();
  expect(screen.queryByRole('list', { name: '원본 절 목록' })).toBeNull();
});

// ── 최종 고침(FHD 사진 확인 — U1~U6 · builtin) ──
test('the all button names the original lines, and the headline says how many were left out', () => {
  render(<LearnReport info={INFO} />);
  const group = screen.getByRole('group', { name: '원본 절 분류' });
  expect(group).toHaveClass('rp-learn-seg');
  expect(within(group).getByRole('button', { name: '원본 줄 6' })).toHaveAttribute('aria-pressed', 'true');
  expect(within(group).queryByRole('button', { name: /^전체/ })).toBeNull();
  expect(screen.getByText(/ · 소제목·목록 등 2줄은 싣지 않음$/)).toBeVisible();
});

test('lines left out are dimmed with a dashed badge, the rest are not', () => {
  render(<LearnReport info={INFO} />);
  const rows = outlineRows();
  expect(rows[5]).toHaveClass('is-dropped');
  expect(within(rows[5]).getByText('× 싣지 않음')).toHaveClass('rp-learn-status');
  expect(rows[0]).not.toHaveClass('is-dropped');
  expect(rows[2]).not.toHaveClass('is-dropped');
  expect(within(rows[2]).getByText('○ 직접 입력')).toHaveClass('rp-learn-status');
});

test('headings and column lines keep their full text in a tooltip', () => {
  render(<LearnReport info={INFO} />);
  const rows = outlineRows();
  expect(within(rows[0]).getByText('3. 공종별 진도 현황')).toHaveClass('rp-learn-heading');
  expect(within(rows[0]).getByText('표 열: 공종 · 비중 · 계획(%) · 실적(%) · 편차')).toHaveAttribute('title', '표 열: 공종 · 비중 · 계획(%) · 실적(%) · 편차');
});

test('the small print counts the agent decisions when there are any', () => {
  render(<LearnReport info={INFO} />);
  expect(screen.getByText('AI 분석 사용 · 표 2개 중 2개의 열 이름을 읽음 · 에이전트 판단 1건')).toBeVisible();
});

test('the built-in fallback does not show a table count', () => {
  render(<LearnReport info={{ ...INFO, outline: [], coverage: { ...COV, source: 'builtin', tables_total: 0, tables_with_columns: 0, llm: 'failed' } }} />);
  expect(screen.queryByText(/표 0개 중 0개/)).toBeNull();
  expect(screen.getByText('AI 분석을 쓰지 못함 — 규칙으로만')).toBeVisible();
});

// Task 28: 새 연결 자료에 이어진 절은 서버 등록부의 이름으로 보인다(이름을 화면에 베껴 적지 않는다 — 등록부 응답을 흉내 낸다).
test('a section bound to a new data source shows the name the server registry gives', async () => {
  const outline = [
    row({ order: 5, heading: '5. 전월 대비 변경 사항', status: 'bound', data_binding: 'changes_since', section_id: 's5' }),
    row({ order: 6, heading: '6. 금월 실적 요약', status: 'bound', data_binding: 'period_actuals', section_id: 's6', decided_by: 'agent', reason: '에이전트가 항목으로 올렸습니다' }),
  ];
  const registry = {
    groups: ['실적·변경'],
    items: [
      { id: 'changes_since', label: '지난 보고 이후 달라진 것', group: '실적·변경', kind: 'table', half: false, window: 'compare' },
      { id: 'period_actuals', label: '기간 안의 실적', group: '실적·변경', kind: 'table', half: false, window: 'progress' },
    ],
  };
  vi.stubGlobal('fetch', vi.fn(async (input: RequestInfo | URL) => (String(input) === '/api/reports/bindings' ? json(200, registry) : json(404, {}))));
  await loadBindings();
  render(<LearnReport info={{ ...INFO, outline, coverage: { ...COV, headings_total: 2, captured: 2, bound: 2, manual: 0, dropped: 0 } }} />);
  const rows = outlineRows();
  expect(within(rows[0]).getByText('● 자료와 이음')).toBeVisible();
  expect(within(rows[0]).getByText('지난 보고 이후 달라진 것')).toBeVisible();
  expect(within(rows[1]).getByText('기간 안의 실적')).toBeVisible();
  expect(within(rows[1]).getByText('에이전트 판단')).toBeVisible();
  expect(screen.queryByText('알 수 없는 연결 자료')).toBeNull();
  expect(filterOutline(outline, 'all', '달라진').map((r) => r.order)).toEqual([5]); // 찾기도 등록부의 이름으로
});

test('before the registry is read a new data source is named as unknown, not as another one', () => {
  render(<LearnReport info={{ ...INFO, outline: [row({ order: 5, heading: '5. 전월 대비 변경 사항', status: 'bound', data_binding: 'changes_since', section_id: 's5' })] }} />);
  expect(within(outlineRows()[0]).getByText('알 수 없는 연결 자료')).toBeVisible();
});

// 고침 2(R-41): 에이전트가 초안과 다르게 이은 줄은 자료 이름 아래에 그 까닭을 글로 보인다(길면 줄이고 전체는 title).
test('a bound row the agent decided shows its reason in words under the data name', () => {
  const why = '에이전트가 연결 자료를 정했습니다 — 기한 대비를 함께 본다';
  const outline = [
    row({ order: 8, heading: '6. 마일스톤', status: 'bound', data_binding: 'milestone_table', section_id: 's7', decided_by: 'agent', reason: why }),
    row({ order: 3, heading: '3. 공종별 진도 현황', status: 'bound', data_binding: 'wbs_table', section_id: 's3' }),
  ];
  render(<LearnReport info={{ ...INFO, outline }} />);
  const rows = outlineRows();
  expect(within(rows[0]).getByText('마일스톤 달성·예측 표')).toBeVisible();
  expect(within(rows[0]).getByText(why)).toHaveAttribute('title', why);
  expect(within(rows[0]).getByText('에이전트 판단')).toBeVisible();
  expect(within(rows[1]).queryByText(/에이전트/)).toBeNull(); // 규칙의 줄에는 까닭이 없다
});
