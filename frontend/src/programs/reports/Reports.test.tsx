import { render, screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { afterEach, beforeEach, expect, test, vi } from 'vitest';
import { useCurrentSchedule } from '../../os/currentSchedule';
import { useWindows } from '../../os/windowStore';
import { forgetSchedules } from '../../shared/schedule/scheduleStore';
import { setup } from '../../shared/schedule/testKit';
import { json } from '../../test-helpers';
import manifest from './index';
import Reports from './Reports';
import { roParticle } from './RegenConfirm';
import { exportParams } from '../../shared/export/open';

const SAMPLE_TPL_CURRENT = {
  id: 11,
  builtin_key: null,
  schedule_id: 1,
  project_name: '5층 사무동 신축',
  cadence: 'monthly',
  name: '발주처 월간 양식',
  is_default: true,
  is_builtin: false,
  source_file_id: 50,
  source_file_name: 'monthly.docx',
  sections: [
    { id: 's1', heading: '1. 요약', block_kind: 'prose', data_binding: 'summary_prose', table_columns: [], section_prompt: '' },
    { id: 's2', heading: '2. WBS 현황', block_kind: 'table', data_binding: 'wbs_table', table_columns: ['WBS', '계획', '실적'], section_prompt: '' },
  ],
  style: { tone: '~습니다', date_format: 'YYYY.MM.DD', number_precision: 1, header_note: '', learned_rules: ['첫 줄에 SPI 표기'] },
  created_by: '홍길동',
  updated_at: '2026-11-22T09:00:00Z',
};

const SAMPLE_TPL_OTHER = {
  ...SAMPLE_TPL_CURRENT,
  id: 22,
  schedule_id: 2,
  project_name: '배터리 파일럿 라인',
  cadence: 'quarterly',
  name: '배터리 분기 보고 양식',
  is_default: true,
};

const SAMPLE_REPORT = {
  id: 101,
  schedule_id: 1,
  template_id: 11,
  template_name: '발주처 월간 양식',
  cadence: 'monthly',
  period_label: '2027년 6월',
  title: '월간 공정 보고서 — 5층 사무동 신축 (2027년 6월)',
  data_date: '2027.06.01',
  schedule_version: 1,
  status: 'draft',
  created_by: '홍길동',
  updated_at: '2026-11-22T09:05:00Z',
  blocks: [
    {
      id: 's1',
      heading: '1. 요약',
      block_kind: 'prose',
      data_binding: 'summary_prose',
      text: '실적 공정률 28.1%, SPI 0.92입니다.',
      metrics: [],
      table: null,
      chart: null,
    },
    {
      id: 's2',
      heading: '2. WBS 현황',
      block_kind: 'table',
      data_binding: 'wbs_table',
      text: '',
      metrics: [],
      table: { columns: ['WBS', '계획', '실적'], rows: [['1 기초', '100.0', '100.0']] },
      chart: null,
    },
  ],
  style: SAMPLE_TPL_CURRENT.style,
};

function stubReportsFetch(report: typeof SAMPLE_REPORT = SAMPLE_REPORT, extraReports: (typeof SAMPLE_REPORT)[] = []) {
  let current = [SAMPLE_TPL_CURRENT];
  let reports = [{ ...report }, ...extraReports];
  let detail = { ...report };
  const baseFetch = globalThis.fetch;

  const fn = vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
    const url = String(input);
    const method = (init?.method ?? 'GET').toUpperCase();

    if (url.startsWith('/api/reports/templates?')) {
      return json(200, {
        current_project: current,
        other_projects: [SAMPLE_TPL_OTHER],
        builtins: [
          { ...SAMPLE_TPL_CURRENT, id: null, builtin_key: 'monthly', schedule_id: null, project_name: null, name: '기본 월간 공정 보고서', is_default: false, is_builtin: true },
          { ...SAMPLE_TPL_OTHER, id: null, builtin_key: 'quarterly', schedule_id: null, project_name: null, name: '기본 분기별 공정 보고서', is_default: false, is_builtin: true },
        ],
      });
    }
    if (url === '/api/files' && method === 'POST') {
      return json(200, { items: [{ file_id: 99, name: 'sample.md', kind: 'text', status: 'extracted', reason: null }] });
    }
    if (url === '/api/reports/templates/learn' && method === 'POST') {
      return json(200, {
        suggested_name: '신규 학습 월간 양식',
        suggested_cadence: 'monthly',
        source_file_id: 99,
        source_file_name: 'sample.md',
        analysis_summary: '항목 2개를 추출했습니다.',
        sections: SAMPLE_TPL_CURRENT.sections,
        style: SAMPLE_TPL_CURRENT.style,
        saved_template: null,
        notes: ['그림 1개와 머리글·바닥글은 읽지 않았습니다'],
        outline: [
          { order: 1, level: 1, heading: '1. 요약', status: 'bound', data_binding: 'summary_prose', section_id: 's1', table_columns: [], reason: '', decided_by: 'rule', mark: 'heading' },
          { order: 2, level: 1, heading: '2. WBS 현황', status: 'bound', data_binding: 'wbs_table', section_id: 's2', table_columns: ['WBS', '계획', '실적'], reason: '', decided_by: 'rule', mark: 'heading' },
        ],
        coverage: { source: 'text', headings_total: 2, captured: 2, bound: 2, manual: 0, dropped: 0, tables_total: 1, tables_with_columns: 1, order_kept: true, llm: 'skipped' },
      });
    }
    if (url === '/api/reports/templates' && method === 'POST') {
      const body = JSON.parse(String(init?.body));
      const created = { ...SAMPLE_TPL_CURRENT, id: 77, name: body.name, cadence: body.cadence, sections: body.sections, style: body.style };
      current = [created, ...current];
      return json(200, created);
    }
    if (url === '/api/reports/templates/22/adopt' && method === 'POST') {
      const cloned = { ...SAMPLE_TPL_OTHER, id: 88, schedule_id: 1, project_name: '5층 사무동 신축' };
      current = [...current, cloned];
      return json(200, cloned);
    }
    if (url === '/api/schedules/1/reports' && method === 'GET') {
      return json(200, { items: reports });
    }
    if (url === '/api/schedules/1/reports' && method === 'POST') {
      const body = JSON.parse(String(init?.body));
      const created = {
        ...SAMPLE_REPORT,
        id: 202,
        cadence: body.cadence,
        period_label: body.period_label ?? (body.cadence === 'quarterly' ? '2027년 3분기' : '2027년 6월'),
        title: body.cadence === 'quarterly' ? '분기별 공정 보고서 — 5층 사무동 신축' : '신규 월간 보고서',
      };
      reports = [created, ...reports];
      detail = created;
      return json(200, created);
    }
    if (url === '/api/schedules/1/reports/101/regenerate' && method === 'POST') {
      detail = { ...report, blocks: report.blocks.map((blk) => ({ ...blk, auto_text: false, text: 'AI 가 다시 쓴 문단입니다.' })) };
      return json(200, detail);
    }
    if (url.startsWith('/api/schedules/1/reports/') && method === 'DELETE') {
      const id = Number(url.split('/').pop());
      reports = reports.filter((r) => r.id !== id);
      return json(200, { ok: true });
    }
    if (url.startsWith('/api/schedules/1/reports/') && method === 'GET') {
      const id = Number(url.split('/').pop());
      return json(200, detail.id === id ? detail : (reports.find((r) => r.id === id) ?? detail));
    }
    return baseFetch(input, init);
  });

  vi.stubGlobal('fetch', fn);
  return fn;
}

beforeEach(() => {
  localStorage.clear();
  setup();
  useWindows.setState({ open: vi.fn() } as never);
});

afterEach(() => {
  forgetSchedules();
  useCurrentSchedule.setState({ current: null });
  localStorage.clear();
  vi.unstubAllGlobals();
});

test('manifest registers 보고서 in work group with emerald tone', () => {
  expect(manifest).toMatchObject({ id: 'reports', name: '보고서', tone: 'emerald', kind: 'work', defaultSize: { w: 1400, h: 860 } });
});

test('shows current project templates, other project templates, report sheet, and adopts cross-project template', async () => {
  const fetchMock = stubReportsFetch();
  render(<Reports windowId="w1" params={{ id: '1' }} />);

  const sidebar = await screen.findByRole('complementary', { name: '보고서와 양식 목록' });
  expect(await screen.findByText('실적 공정률 28.1%, SPI 0.92입니다.')).toBeVisible();
  expect(within(sidebar).getByText('발주처 월간 양식')).toBeVisible();
  expect(within(sidebar).getByText('배터리 분기 보고 양식')).toBeVisible();
  expect(within(sidebar).getByText('기본 월간 공정 보고서')).toBeVisible();
  expect(within(sidebar).getByText('기본 분기별 공정 보고서')).toBeVisible();

  // 다른 프로젝트 양식 클릭 -> 복사·기억 배너 및 버튼 표시
  await userEvent.click(within(sidebar).getByRole('button', { name: /배터리 분기 보고 양식/ }));
  expect(await screen.findByText(/다른 프로젝트\(배터리 파일럿 라인\)에서 학습된 양식/)).toBeVisible();
  await userEvent.click(screen.getByRole('button', { name: '이 프로젝트 양식으로 복사·기억' }));
  await waitFor(() =>
    expect(fetchMock.mock.calls.some(([u, init]) => String(u) === '/api/reports/templates/22/adopt' && init?.method === 'POST')).toBe(true),
  );
});

test('uploads template file, learns sections, saves for project, and generates quarterly report', async () => {
  const fetchMock = stubReportsFetch();
  render(<Reports windowId="w1" params={{ id: '1' }} />);
  const sidebar = await screen.findByRole('complementary', { name: '보고서와 양식 목록' });
  await within(sidebar).findByText('발주처 월간 양식');

  await userEvent.click(screen.getByRole('button', { name: '+ 양식 등록 (파일 올리기)' }));
  const file = new File(['# 1. 요약\n보고합니다.'], 'sample.md', { type: 'text/markdown' });
  await userEvent.upload(screen.getByLabelText('양식 파일 선택'), file);
  await userEvent.click(screen.getByRole('button', { name: '양식 분석 · 학습' }));

  expect(await screen.findByText(/항목 2개를 추출했습니다/)).toBeVisible();
  await userEvent.click(screen.getByRole('button', { name: '이 프로젝트에 양식 기억' }));
  await waitFor(() =>
    expect(fetchMock.mock.calls.some(([u, init]) => String(u) === '/api/reports/templates' && init?.method === 'POST')).toBe(true),
  );

  // 분기별 보고서 생성 (일간 버튼 없음)
  await userEvent.click(screen.getByRole('button', { name: '+ 보고서 만들기' }));
  const creator = screen.getByRole('region', { name: '새 보고서 설정' });
  expect(within(creator).queryByRole('button', { name: /일간/ })).toBeNull();
  await userEvent.click(within(creator).getByRole('button', { name: '분기별 보고서' }));
  await userEvent.click(within(creator).getByRole('button', { name: '작성 시작' }));

  expect(await screen.findByDisplayValue('분기별 공정 보고서 — 5층 사무동 신축')).toBeVisible();
});

test('auto-made prose shows a notice with 다시 만들기, plain AI prose does not (R4)', async () => {
  const auto = {
    ...SAMPLE_REPORT,
    blocks: SAMPLE_REPORT.blocks.map((blk) => (blk.block_kind === 'prose' ? { ...blk, auto_text: true } : blk)),
  };
  const fetchMock = stubReportsFetch(auto);
  render(<Reports windowId="w1" params={{ id: '1' }} />);

  const note = await screen.findByRole('note', { name: '1. 요약 자동 문안 안내' });
  // 버린 까닭이 둘(응답 없음 · 수 대조) — 두 경우 모두 참인 글(R-38-4)
  expect(note).toHaveTextContent('AI 서술 대신 코드가 쓴 자동 문안입니다 — AI 응답이 없었거나, 글의 수가 계산값과 맞지 않았습니다.');
  // Task 12(R-8): 안내 안의 [다시 만들기]도 확인 줄을 거친다 — 누른 뒤 확인 줄의 [다시 만들기]로 다시 만든다.
  await userEvent.click(within(note).getByRole('button', { name: '다시 만들기' }));
  await userEvent.click(within(screen.getByRole('group', { name: '다시 만들기 확인' })).getByRole('button', { name: '다시 만들기' }));
  await waitFor(() =>
    expect(
      fetchMock.mock.calls.some(([u, init]) => String(u) === '/api/schedules/1/reports/101/regenerate' && init?.method === 'POST'),
    ).toBe(true),
  );
  expect(await screen.findByText('AI 가 다시 쓴 문단입니다.')).toBeVisible();
  expect(screen.queryByRole('note', { name: '1. 요약 자동 문안 안내' })).toBeNull();
});

test('editing auto-made prose by hand drops the notice (R4)', async () => {
  const auto = {
    ...SAMPLE_REPORT,
    blocks: SAMPLE_REPORT.blocks.map((blk) => (blk.block_kind === 'prose' ? { ...blk, auto_text: true } : blk)),
  };
  stubReportsFetch(auto);
  render(<Reports windowId="w1" params={{ id: '1' }} />);
  await screen.findByRole('note', { name: '1. 요약 자동 문안 안내' });
  await userEvent.type(screen.getByLabelText('1. 요약 본문'), ' 보탬');
  expect(screen.queryByRole('note', { name: '1. 요약 자동 문안 안내' })).toBeNull();
});

test('AI-written prose has no auto-text notice (R4)', async () => {
  stubReportsFetch();
  render(<Reports windowId="w1" params={{ id: '1' }} />);
  await screen.findByText('실적 공정률 28.1%, SPI 0.92입니다.');
  expect(screen.queryByRole('note', { name: /자동 문안 안내/ })).toBeNull();
});

// 전체 검토 I-6 · R-42 ⑥: 만들개가 읽지 못한 블록(서버가 failed 칸을 싣는다 — 글자 비교가 아니다)은 그 블록에 「읽지 못함」
// 꼬리표(모양 글자 + 글)와 보고서 머리에 「읽지 못한 항목 n개 — [다시 만들기]」 한 줄(role=status). 옛 블록(칸 없음)은 그대로.
test('blocks the server could not read are tagged, and the head counts them with 다시 만들기', async () => {
  const broken = {
    ...SAMPLE_REPORT,
    blocks: [
      ...SAMPLE_REPORT.blocks,
      { id: 's3', heading: '3. 조건 점검', block_kind: 'table', data_binding: 'condition_check', text: '자료를 읽지 못했습니다 — 알 수 없는 오류',
        metrics: [], table: null, chart: null, failed: true },
    ],
  };
  stubReportsFetch(broken as typeof SAMPLE_REPORT);
  render(<Reports windowId="w1" params={{ id: '1' }} />);
  // 재검토 m-2: 이름에 수가 든다(읽기 프로그램이 「읽지 못한 항목 1개」로 읽는다)
  const line = await screen.findByRole('status', { name: '읽지 못한 항목 1개' });
  expect(line).toHaveTextContent('읽지 못한 항목 1개 —');
  const head = screen.getByRole('heading', { name: /3\. 조건 점검/ });
  expect(head).toHaveTextContent('3. 조건 점검⚠ 읽지 못함');
  expect(screen.getByRole('heading', { name: '2. WBS 현황' })).not.toHaveTextContent('읽지 못함');
  await userEvent.click(within(line).getByRole('button', { name: '다시 만들기' }));   // 다시 만드는 길은 하나 — 확인 줄을 거친다(R-8)
  expect(screen.getByRole('group', { name: '다시 만들기 확인' })).toBeVisible();
});

test('a report with no unread block has no unread line', async () => {
  stubReportsFetch();
  render(<Reports windowId="w1" params={{ id: '1' }} />);
  await screen.findByText('실적 공정률 28.1%, SPI 0.92입니다.');
  expect(screen.queryByRole('status', { name: /읽지 못한 항목/ })).toBeNull();
  expect(screen.queryByText(/읽지 못함/)).toBeNull();
});

// 재검토 m-3: 읽지 못한 직접 입력 블록에 사람이 글을 적으면 「읽지 못함」을 떼고, 저장 본문에도 실패 표시가 없다.
test('typing into an unread block clears its tag, and the save carries no failed mark', async () => {
  const broken = {
    ...SAMPLE_REPORT,
    blocks: [
      ...SAMPLE_REPORT.blocks,
      { id: 's3', heading: '3. 직접 입력', block_kind: 'manual', data_binding: 'weather_notes', text: '자료를 읽지 못했습니다 — 알 수 없는 오류',
        metrics: [], table: null, chart: null, failed: true },
    ],
  };
  const real = stubReportsFetch(broken as typeof SAMPLE_REPORT);
  const sent: { blocks: { failed?: boolean }[] }[] = [];
  vi.stubGlobal('fetch', async (u: RequestInfo | URL, i?: RequestInit) => {
    if ((i?.method ?? 'GET').toUpperCase() === 'PATCH') {
      const body = JSON.parse(String(i?.body));
      sent.push(body);
      return json(200, { ...broken, ...body });
    }
    return real(u, i);
  });
  render(<Reports windowId="w1" params={{ id: '1' }} />);
  await screen.findByRole('status', { name: '읽지 못한 항목 1개' });
  await userEvent.type(screen.getByLabelText('3. 직접 입력 본문'), ' 손으로 적음');
  expect(screen.getByRole('heading', { name: '3. 직접 입력' })).not.toHaveTextContent('읽지 못함');
  expect(screen.queryByRole('status', { name: /읽지 못한 항목/ })).toBeNull();
  await userEvent.click(screen.getByRole('button', { name: '내용 저장' }));
  await waitFor(() => expect(sent).toHaveLength(1));
  expect(sent[0].blocks.some((b) => b.failed)).toBe(false);
});

// Task 16: [내보내기…] — 보고서·Word, 보고 있는 보고서 id. [PDF 인쇄]·[Word (.docx)]는 그대로.
test('[내보내기…] opens the export window with the report being viewed, next to the kept [PDF 인쇄]·[Word (.docx)]', async () => {
  const open = vi.fn(() => 'w9');
  useWindows.setState({ open } as never);
  stubReportsFetch();
  render(<Reports windowId="w1" params={{ id: '1' }} />);
  await screen.findByText('실적 공정률 28.1%, SPI 0.92입니다.');
  expect(screen.getByRole('button', { name: 'PDF 인쇄' })).toBeVisible();
  expect(screen.getByRole('button', { name: 'Word (.docx)' })).toBeVisible();
  await userEvent.click(screen.getByRole('button', { name: '내보내기…' }));
  expect(open).toHaveBeenCalledExactlyOnceWith('export', exportParams({ scheduleId: 1, target: 'report', format: 'docx', report: 101, from: '보고서' }));
});

// 고침 1회차: 작업 중(busy)에는 [PDF 인쇄]·[Word] 처럼 꺼진다. 같은 묶음 [PDF 인쇄]·[Word] 가 한 덩어리로 붙어 있다.
test('[내보내기…] is off while busy, and [PDF 인쇄]·[Word] stay in one group', async () => {
  const real = stubReportsFetch();
  vi.stubGlobal('fetch', (u: RequestInfo | URL, i?: RequestInit) => (String(u).endsWith('/regenerate') ? new Promise(() => {}) : real(u, i)));
  render(<Reports windowId="w1" params={{ id: '1' }} />);
  await screen.findByText('실적 공정률 28.1%, SPI 0.92입니다.');
  expect(screen.getByRole('button', { name: 'PDF 인쇄' }).parentElement).toBe(screen.getByRole('button', { name: 'Word (.docx)' }).parentElement);
  expect(screen.getByRole('button', { name: 'PDF 인쇄' }).parentElement).toHaveClass('rp-tb-group');
  const bar = document.querySelector('.rp-toolbar') as HTMLElement;
  // Task 12(A7): 도구 줄의 [다시 만들기]는 확인 줄을 열 뿐이다 — 확인 줄의 [다시 만들기]를 눌러야 작업 중이 된다.
  await userEvent.click(within(bar).getByRole('button', { name: '다시 만들기' }));
  await userEvent.click(within(screen.getByRole('group', { name: '다시 만들기 확인' })).getByRole('button', { name: '다시 만들기' }));
  await waitFor(() => expect(within(bar).getByRole('button', { name: '내보내기…' })).toBeDisabled());
});

// Task 12: [다시 만들기]는 확인 줄을 먼저 보인다(도구 줄 밖, 이름 있는 묶음). 쓸 양식을 이름으로 말하고, 고친 글 · 직접 입력 글이
// 사라짐을 말한다. [취소] · Esc 는 아무것도 바꾸지 않고 연 단추로 초점을 돌린다.
test('다시 만들기는 확인 글을 먼저 보인다', async () => {
  const fetchMock = stubReportsFetch();
  render(<Reports windowId="w1" params={{ id: '1' }} />);
  await screen.findByText('실적 공정률 28.1%, SPI 0.92입니다.');
  const regenCalls = () =>
    fetchMock.mock.calls.filter(([u, init]) => String(u) === '/api/schedules/1/reports/101/regenerate' && init?.method === 'POST').length;
  const bar = document.querySelector('.rp-toolbar') as HTMLElement;
  const opener = within(bar).getByRole('button', { name: '다시 만들기' });

  await userEvent.click(opener);
  const confirm = screen.getByRole('group', { name: '다시 만들기 확인' });
  expect(bar.contains(confirm)).toBe(false);
  // 고침 1(R-22): 확인 글을 짧게 · 추가 메모도 사라짐을 말한다. 읽기 프로그램은 묶음의 설명으로 그 글을 듣는다(I-3).
  const warning =
    '지금 일정과 양식 「발주처 월간 양식」으로 다시 만듭니다. 고친 글, 직접 입력한 글, 만들 때 적은 추가 메모는 사라집니다. 제목·기간은 그대로입니다.';
  expect(confirm).toHaveTextContent(warning);
  expect(confirm).toHaveAccessibleDescription(warning);
  expect(within(confirm).getByRole('button', { name: '취소' })).toHaveFocus();
  expect(regenCalls()).toBe(0);

  await userEvent.click(within(confirm).getByRole('button', { name: '취소' }));
  expect(screen.queryByRole('group', { name: '다시 만들기 확인' })).toBeNull();
  expect(opener).toHaveFocus();
  expect(screen.getByText('실적 공정률 28.1%, SPI 0.92입니다.')).toBeVisible();
  expect(regenCalls()).toBe(0);

  await userEvent.click(opener);
  await userEvent.click(within(screen.getByRole('group', { name: '다시 만들기 확인' })).getByRole('button', { name: '다시 만들기' }));
  await waitFor(() => expect(regenCalls()).toBe(1));
  expect(screen.queryByRole('group', { name: '다시 만들기 확인' })).toBeNull();
  expect(await screen.findAllByText('AI 가 다시 쓴 문단입니다.')).not.toHaveLength(0);
  await waitFor(() => expect(opener).toHaveFocus()); // 다 만든 뒤(단추가 다시 켜지면) 연 단추로
});

test('확인 줄은 키보드로 — Esc 는 취소하고 연 단추로 돌아가며, 확인 단추는 Enter 로 누른다', async () => {
  const auto = {
    ...SAMPLE_REPORT,
    blocks: SAMPLE_REPORT.blocks.map((blk) => (blk.block_kind === 'prose' ? { ...blk, auto_text: true } : blk)),
  };
  const fetchMock = stubReportsFetch(auto);
  render(<Reports windowId="w1" params={{ id: '1' }} />);
  const note = await screen.findByRole('note', { name: '1. 요약 자동 문안 안내' });
  const opener = within(note).getByRole('button', { name: '다시 만들기' });
  const regenCalls = () => fetchMock.mock.calls.filter(([u]) => String(u).endsWith('/regenerate')).length;

  await userEvent.click(opener);
  expect(screen.getByRole('group', { name: '다시 만들기 확인' })).toBeVisible();
  await userEvent.keyboard('{Escape}');
  expect(screen.queryByRole('group', { name: '다시 만들기 확인' })).toBeNull();
  expect(opener).toHaveFocus();
  expect(regenCalls()).toBe(0);

  await userEvent.click(opener);
  within(screen.getByRole('group', { name: '다시 만들기 확인' })).getByRole('button', { name: '다시 만들기' }).focus();
  await userEvent.keyboard('{Enter}');
  await waitFor(() => expect(regenCalls()).toBe(1));
  // 고침 1(I-1): 다 만들어 안내(연 단추)가 사라지면 초점은 도구 줄의 [다시 만들기]로 간다(body 로 떨어지지 않는다)
  await waitFor(() => expect(screen.queryByRole('note', { name: '1. 요약 자동 문안 안내' })).toBeNull());
  const bar = document.querySelector('.rp-toolbar') as HTMLElement;
  await waitFor(() => expect(document.activeElement).toBe(within(bar).getByRole('button', { name: '다시 만들기' })));
});

// 고침 1(Minor 1): 보고서의 양식이 목록에 없으면(지워짐) 404 가 날 요청을 보내지 않는다 — 사실만 말하고 [닫기]만.
test('양식이 지워진 보고서는 다시 만들 수 없다고 말하고 [닫기]만 보인다', async () => {
  const orphan = { ...SAMPLE_REPORT, template_id: 999, template_name: '지워진 양식' };
  const fetchMock = stubReportsFetch(orphan);
  render(<Reports windowId="w1" params={{ id: '1' }} />);
  const sidebar = await screen.findByRole('complementary', { name: '보고서와 양식 목록' });
  await within(sidebar).findByText('기본 월간 공정 보고서');
  const bar = document.querySelector('.rp-toolbar') as HTMLElement;
  const opener = within(bar).getByRole('button', { name: '다시 만들기' });
  await userEvent.click(opener);
  const confirm = screen.getByRole('group', { name: '다시 만들기 확인' });
  expect(confirm).toHaveTextContent('이 보고서의 양식이 지워져 다시 만들 수 없습니다.');
  expect(confirm).toHaveAccessibleDescription('이 보고서의 양식이 지워져 다시 만들 수 없습니다.');
  expect(within(confirm).queryByRole('button', { name: '다시 만들기' })).toBeNull();
  expect(within(confirm).getByRole('button', { name: '닫기' })).toHaveFocus();
  await userEvent.click(within(confirm).getByRole('button', { name: '닫기' }));
  expect(screen.queryByRole('group', { name: '다시 만들기 확인' })).toBeNull();
  expect(opener).toHaveFocus();
  expect(fetchMock.mock.calls.some(([u]) => String(u).endsWith('/regenerate'))).toBe(false);
});

// 고침 1(Minor 2): 다른 일(내용 저장)이 도는 동안에는 확인 단추도 꺼진다 — 두 번째 다시 만들기를 보낼 수 없다.
test('창이 다른 일로 바쁜 동안에는 확인 줄의 [다시 만들기]가 꺼진다', async () => {
  const real = stubReportsFetch();
  vi.stubGlobal('fetch', (u: RequestInfo | URL, i?: RequestInit) =>
    (i?.method ?? 'GET').toUpperCase() === 'PATCH' ? new Promise<Response>(() => {}) : real(u, i),
  );
  render(<Reports windowId="w1" params={{ id: '1' }} />);
  await screen.findByText('실적 공정률 28.1%, SPI 0.92입니다.');
  const bar = document.querySelector('.rp-toolbar') as HTMLElement;
  await userEvent.click(within(bar).getByRole('button', { name: '다시 만들기' }));
  const confirm = screen.getByRole('group', { name: '다시 만들기 확인' });
  expect(within(confirm).getByRole('button', { name: '다시 만들기' })).toBeEnabled();
  await userEvent.click(within(bar).getByRole('button', { name: '내용 저장' }));
  await waitFor(() => expect(within(confirm).getByRole('button', { name: '다시 만들기' })).toBeDisabled());
});

// 고침 1(Minor 3): 다른 보고서를 열면 확인 줄은 닫힌다 — 돌아와도 다시 뜨지 않는다.
test('다른 보고서를 열면 확인 줄이 닫히고, 돌아와도 다시 뜨지 않는다', async () => {
  const second = { ...SAMPLE_REPORT, id: 102, title: '둘째 월간 보고서' };
  stubReportsFetch(SAMPLE_REPORT, [second]);
  render(<Reports windowId="w1" params={{ id: '1' }} />);
  const sidebar = await screen.findByRole('complementary', { name: '보고서와 양식 목록' });
  await screen.findByDisplayValue(SAMPLE_REPORT.title);
  const bar = document.querySelector('.rp-toolbar') as HTMLElement;
  await userEvent.click(within(bar).getByRole('button', { name: '다시 만들기' }));
  expect(screen.getByRole('group', { name: '다시 만들기 확인' })).toBeVisible();
  const rowOf = (title: string) => within(sidebar).getByRole('button', { name: (n) => n.startsWith(title) && !n.endsWith('삭제') });
  await userEvent.click(rowOf('둘째 월간 보고서'));
  expect(await screen.findByDisplayValue('둘째 월간 보고서')).toBeVisible();
  expect(screen.queryByRole('group', { name: '다시 만들기 확인' })).toBeNull();
  await userEvent.click(rowOf(SAMPLE_REPORT.title));
  expect(await screen.findByDisplayValue(SAMPLE_REPORT.title)).toBeVisible();
  expect(screen.queryByRole('group', { name: '다시 만들기 확인' })).toBeNull();
});

// 받침 없는 이름은 「로」(a-fix-1 ⑪) — 「…보고서」으로 → 「…보고서」로
test('확인 글은 다시 만들 때 쓸 양식을 말한다 — 양식 없이 만든 보고서는 이 일정의 기본 양식, 없으면 기본 제공 양식', async () => {
  const quarterly = { ...SAMPLE_REPORT, template_id: null, template_name: '기본 분기별 공정 보고서', cadence: 'quarterly' };
  stubReportsFetch(quarterly as unknown as typeof SAMPLE_REPORT);
  render(<Reports windowId="w1" params={{ id: '1' }} />);
  await screen.findByText('실적 공정률 28.1%, SPI 0.92입니다.');
  const bar = document.querySelector('.rp-toolbar') as HTMLElement;
  await userEvent.click(within(bar).getByRole('button', { name: '다시 만들기' }));
  expect(screen.getByRole('group', { name: '다시 만들기 확인' })).toHaveTextContent('지금 일정과 양식 「기본 분기별 공정 보고서」로 다시 만듭니다.');
});

test.each([
  ['발주처 월간 양식', '으로'], // 받침 ㄱ
  ['기본 분기별 공정 보고서', '로'], // 받침 없음
  ['현장 메일', '로'], // ㄹ 받침은 「로」
  ['월간 계획', '으로'],
  ['Monthly', '으로'], // 한글이 아닌 끝 글자는 「으로」
  ['양식 2', '으로'],
  ['발주처 양식(최종)', '으로'], // 닫는 괄호 · 따옴표로 끝나면 한글이 아니라 「으로」
  ['월간 「A」', '으로'],
  ['"월간 보고서"', '으로'],
  ["'분기 보고서'", '으로'],
  ['', '으로'],
])('양식 이름 %j 뒤의 조사는 %j', (name, particle) => {
  expect(roParticle(name)).toBe(particle);
});

test('월간 보고서를 양식 없이 만들었어도 이 일정에 기본 월간 양식이 있으면 그 양식으로 다시 만든다고 말한다', async () => {
  const monthly = { ...SAMPLE_REPORT, template_id: null, template_name: '기본 월간 공정 보고서' };
  stubReportsFetch(monthly as unknown as typeof SAMPLE_REPORT);
  render(<Reports windowId="w1" params={{ id: '1' }} />);
  await screen.findByText('실적 공정률 28.1%, SPI 0.92입니다.');
  const bar = document.querySelector('.rp-toolbar') as HTMLElement;
  await userEvent.click(within(bar).getByRole('button', { name: '다시 만들기' }));
  expect(screen.getByRole('group', { name: '다시 만들기 확인' })).toHaveTextContent('지금 일정과 양식 「발주처 월간 양식」으로 다시 만듭니다.');
});

test('다시 만드는 동안에는 두 번 보낼 수 없다 — 확인 줄은 닫히고 [다시 만들기]는 꺼진다', async () => {
  const real = stubReportsFetch();
  const hang = vi.fn(() => new Promise<Response>(() => {}));
  vi.stubGlobal('fetch', (u: RequestInfo | URL, i?: RequestInit) => (String(u).endsWith('/regenerate') ? hang() : real(u, i)));
  render(<Reports windowId="w1" params={{ id: '1' }} />);
  await screen.findByText('실적 공정률 28.1%, SPI 0.92입니다.');
  const bar = document.querySelector('.rp-toolbar') as HTMLElement;
  const opener = within(bar).getByRole('button', { name: '다시 만들기' });
  await userEvent.click(opener);
  await userEvent.click(within(screen.getByRole('group', { name: '다시 만들기 확인' })).getByRole('button', { name: '다시 만들기' }));
  await waitFor(() => expect(opener).toBeDisabled());
  expect(screen.queryByRole('group', { name: '다시 만들기 확인' })).toBeNull();
  await userEvent.click(opener);
  expect(screen.queryByRole('group', { name: '다시 만들기 확인' })).toBeNull();
  expect(hang).toHaveBeenCalledTimes(1);
});

// 목록 제목이 길어도 왼쪽 칸 너비는 CSS 로 고정이고, 잘린 제목은 title 로 전체를 보여 준다.
test('long report titles in the list carry the full text in a title attribute', async () => {
  const longTitle = '아주 긴 보고서 제목 '.repeat(8).trim();
  stubReportsFetch({ ...SAMPLE_REPORT, title: longTitle });
  render(<Reports windowId="w1" params={{ id: '1' }} />);
  const sidebar = await screen.findByRole('complementary', { name: '보고서와 양식 목록' });
  expect((await within(sidebar).findAllByTitle(longTitle)).length).toBeGreaterThan(0);
});

// 열린 보고서를 지우면 목록의 다음 보고서가 열리고, 하나도 안 남으면 빈 화면이 나온다.
test('deleting the open report opens the next one, and shows the empty state when none are left', async () => {
  const second = { ...SAMPLE_REPORT, id: 102, title: '둘째 월간 보고서' };
  stubReportsFetch(SAMPLE_REPORT, [second]);
  render(<Reports windowId="w1" params={{ id: '1' }} />);
  const sidebar = await screen.findByRole('complementary', { name: '보고서와 양식 목록' });
  await screen.findByDisplayValue(SAMPLE_REPORT.title);

  await userEvent.click(within(sidebar).getByRole('button', { name: `${SAMPLE_REPORT.title} 삭제` }));
  expect(await screen.findByDisplayValue('둘째 월간 보고서')).toBeVisible();
  expect(screen.queryByText('아직 선택된 보고서가 없습니다')).toBeNull();

  await userEvent.click(within(sidebar).getByRole('button', { name: '둘째 월간 보고서 삭제' }));
  expect(await screen.findByText('아직 선택된 보고서가 없습니다')).toBeVisible();
});

// 새 보고서 설정: 보고 주기에 맞는 양식만 고를 수 있고, 주기를 바꾸면 안 맞는 양식 선택은 「자동」으로 돌아간다.
test('create form only offers templates of the chosen cadence and resets a mismatching choice', async () => {
  stubReportsFetch();
  render(<Reports windowId="w1" params={{ id: '1' }} />);
  const sidebar = await screen.findByRole('complementary', { name: '보고서와 양식 목록' });
  await within(sidebar).findByText('발주처 월간 양식');
  await userEvent.click(screen.getByRole('button', { name: '+ 보고서 만들기' }));
  const creator = screen.getByRole('region', { name: '새 보고서 설정' });
  const select = within(creator).getByLabelText('적용할 양식') as HTMLSelectElement;

  expect(within(select).getByRole('option', { name: /발주처 월간 양식/ })).toBeInTheDocument();
  expect(within(select).queryByRole('option', { name: /배터리 분기 보고 양식/ })).toBeNull();
  await userEvent.selectOptions(select, within(select).getByRole('option', { name: /발주처 월간 양식/ }));
  expect(select.value).toBe('id:11');

  await userEvent.click(within(creator).getByRole('button', { name: '분기별 보고서' }));
  expect(select.value).toBe('');
  expect(within(select).queryByRole('option', { name: /발주처 월간 양식/ })).toBeNull();
  expect(within(select).getByRole('option', { name: /배터리 분기 보고 양식/ })).toBeInTheDocument();
});

// 검토 I2: 왼쪽 칸 너비가 고정이라 제목 끝의 기간이 잘린다 — 보조 줄에 기간을 넣어 줄끼리 구별한다.
test('each report row names its period in the second line', async () => {
  stubReportsFetch(SAMPLE_REPORT, [{ ...SAMPLE_REPORT, id: 102, period_label: '2027년 5월', title: '월간 공정 보고서 — 5층 사무동 신축 (2027년 5월)' }]);
  render(<Reports windowId="w1" params={{ id: '1' }} />);
  const sidebar = await screen.findByRole('complementary', { name: '보고서와 양식 목록' });
  expect(await within(sidebar).findByText('월간 · 2027년 6월 · 발주처 월간 양식 · v1')).toBeVisible();
  expect(within(sidebar).getByText('월간 · 2027년 5월 · 발주처 월간 양식 · v1')).toBeVisible();
});

// 양식 학습 Task 7: 학습 뒤 「원본 읽기 결과」가 보이고, 저장한 뒤에도 그 양식을 보는 동안 남고, 다른 양식을 고르면 사라진다(서버에 저장하지 않는다).
test('after learning, the panel shows the read result and keeps it after saving', async () => {
  const fetchMock = stubReportsFetch();
  render(<Reports windowId="w1" params={{ id: '1' }} />);
  const sidebar = await screen.findByRole('complementary', { name: '보고서와 양식 목록' });
  await within(sidebar).findByText('발주처 월간 양식');
  expect(screen.queryByRole('region', { name: '원본 읽기 결과' })).toBeNull();

  await userEvent.click(screen.getByRole('button', { name: '+ 양식 등록 (파일 올리기)' }));
  await userEvent.upload(screen.getByLabelText('양식 파일 선택'), new File(['# 1. 요약\n보고합니다.'], 'sample.md', { type: 'text/markdown' }));
  await userEvent.click(screen.getByRole('button', { name: '양식 분석 · 학습' }));

  const panel = await screen.findByRole('region', { name: '원본 읽기 결과' });
  expect(within(panel).getByText('원본의 절 2개 가운데 2개를 항목으로 — 자료와 이음 2 · 직접 입력 0')).toBeVisible();
  expect(screen.getByText('항목 2개를 추출했습니다. 오른쪽 「원본 읽기 결과」에서 빠진 절을 확인한 뒤 저장하세요.')).toBeVisible();

  await userEvent.click(screen.getByRole('button', { name: '이 프로젝트에 양식 기억' }));
  await waitFor(() =>
    expect(fetchMock.mock.calls.some(([u, init]) => String(u) === '/api/reports/templates' && init?.method === 'POST')).toBe(true),
  );
  expect(await screen.findByRole('button', { name: '양식 변경 저장' })).toBeVisible();
  expect(screen.getByRole('region', { name: '원본 읽기 결과' })).toBeVisible();

  await userEvent.click(within(sidebar).getByRole('button', { name: /기본 월간 공정 보고서/ }));
  expect(screen.queryByRole('region', { name: '원본 읽기 결과' })).toBeNull();
});

// 검토 m4: 필터 [분기]에서 마지막 보고서를 지우면 필터 밖(월간) 보고서를 열지 않고 빈 화면이다.
test('deleting the last report under a cadence filter shows the empty state, not a report outside the filter', async () => {
  const quarterly = { ...SAMPLE_REPORT, id: 103, cadence: 'quarterly', period_label: '2027년 3분기', title: '3분기 공정 보고서' };
  stubReportsFetch(SAMPLE_REPORT, [quarterly]);
  render(<Reports windowId="w1" params={{ id: '1' }} />);
  const sidebar = await screen.findByRole('complementary', { name: '보고서와 양식 목록' });
  await screen.findByDisplayValue(SAMPLE_REPORT.title);
  await userEvent.click(within(sidebar).getByRole('button', { name: '분기' }));
  await userEvent.click(within(sidebar).getByRole('button', { name: (n) => n.startsWith('3분기 공정 보고서') && !n.endsWith('삭제') }));
  expect(await screen.findByDisplayValue('3분기 공정 보고서')).toBeVisible();

  await userEvent.click(within(sidebar).getByRole('button', { name: '3분기 공정 보고서 삭제' }));
  expect(await screen.findByText('아직 선택된 보고서가 없습니다')).toBeVisible();
  expect(screen.queryByDisplayValue(SAMPLE_REPORT.title)).toBeNull();
});

// Task 15: 새 보고서 설정의 기간 칸 둘 — 비워 두면 아무것도 보내지 않는다(서버 기본값).
const generatePosts = (fetchMock: ReturnType<typeof stubReportsFetch>) =>
  fetchMock.mock.calls.filter(([u, init]) => String(u) === '/api/schedules/1/reports' && init?.method === 'POST');

async function openCreator() {
  render(<Reports windowId="w1" params={{ id: '1' }} />);
  const sidebar = await screen.findByRole('complementary', { name: '보고서와 양식 목록' });
  await within(sidebar).findByText('발주처 월간 양식');
  await userEvent.click(screen.getByRole('button', { name: '+ 보고서 만들기' }));
  return screen.getByRole('region', { name: '새 보고서 설정' });
}

test('period fields: labelled, empty by default, and an untouched form sends the same body as before', async () => {
  const fetchMock = stubReportsFetch();
  const creator = await openCreator();
  expect(within(creator).getByLabelText('기간 시작')).toHaveValue('');
  expect(within(creator).getByLabelText('기간 끝')).toHaveValue('');
  await userEvent.click(within(creator).getByRole('button', { name: '작성 시작' }));
  await waitFor(() => expect(generatePosts(fetchMock)).toHaveLength(1));
  expect(generatePosts(fetchMock)[0]![1]!.body).toBe(
    JSON.stringify({ cadence: 'monthly', template_id: null, use_builtin: false, period_label: '2027년 6월', extra_note: '' }),
  );
});

test('period fields: typed dates go to the request as period_start and period_end', async () => {
  const fetchMock = stubReportsFetch();
  const creator = await openCreator();
  await userEvent.type(within(creator).getByLabelText('기간 시작'), '2027-06-03');
  await userEvent.type(within(creator).getByLabelText('기간 끝'), '2027-06-20');
  await userEvent.click(within(creator).getByRole('button', { name: '작성 시작' }));
  await waitFor(() => expect(generatePosts(fetchMock)).toHaveLength(1));
  expect(JSON.parse(String(generatePosts(fetchMock)[0]![1]!.body))).toMatchObject({ period_start: '2027-06-03', period_end: '2027-06-20' });
});

test('period fields: an end before the start is said in words, and [작성 시작] is off', async () => {
  const fetchMock = stubReportsFetch();
  const creator = await openCreator();
  await userEvent.type(within(creator).getByLabelText('기간 시작'), '2027-06-20');
  await userEvent.type(within(creator).getByLabelText('기간 끝'), '2027-06-10');
  expect(within(creator).getByText('끝이 시작보다 앞입니다')).toBeVisible();
  expect(within(creator).getByLabelText('기간 끝')).toHaveAccessibleDescription(/끝이 시작보다 앞입니다/);
  expect(within(creator).getByRole('button', { name: '작성 시작' })).toBeDisabled();
  expect(generatePosts(fetchMock)).toHaveLength(0);
});

test('period fields: the server 422 message shows next to the fields', async () => {
  const real = stubReportsFetch();
  vi.stubGlobal('fetch', (u: RequestInfo | URL, i?: RequestInit) =>
    String(u) === '/api/schedules/1/reports' && i?.method === 'POST'
      ? Promise.resolve(json(422, { code: 'invalid_period', message: '보고 기간의 끝이 시작보다 앞입니다.', detail: null }))
      : real(u, i),
  );
  const creator = await openCreator();
  await userEvent.type(within(creator).getByLabelText('기간 시작'), '2027-06-20');
  await userEvent.click(within(creator).getByRole('button', { name: '작성 시작' }));
  expect(await within(creator).findByText('보고 기간의 끝이 시작보다 앞입니다.')).toBeVisible();
  expect(within(creator).getByLabelText('기간 끝')).toHaveAccessibleDescription(/보고 기간의 끝이 시작보다 앞입니다/);
});

test('period fields: typed dates survive a cadence change; the hint follows the data date only while the label is the default', async () => {
  const creator = await (async () => {
    stubReportsFetch();
    return openCreator();
  })();
  await userEvent.type(within(creator).getByLabelText('기간 시작'), '2027-06-03');
  expect(within(creator).getByText('비워 두면 2027-06-01~2027-06-30')).toBeVisible();
  await userEvent.click(within(creator).getByRole('button', { name: '분기별 보고서' }));
  expect(within(creator).getByLabelText('기간 시작')).toHaveValue('2027-06-03');
  expect(within(creator).getByText('비워 두면 2027-04-01~2027-06-30')).toBeVisible();
  await userEvent.clear(within(creator).getByLabelText('보고 기간'));
  await userEvent.type(within(creator).getByLabelText('보고 기간'), '2027년 2월');
  // 전체 검토 M-15: 화면에 개발자 말(「서버가」)을 쓰지 않는다
  expect(within(creator).getByText('비워 두면 보고 기간 이름에 맞춰 정해집니다')).toBeVisible();
  expect(within(creator).getByLabelText('기간 시작')).toHaveValue('2027-06-03');
});

test('[월간 보고서 바로 만들기] sends no dates when the fields are untouched, and the typed dates when they are not', async () => {
  const fetchMock = stubReportsFetch();
  render(<Reports windowId="w1" params={{ id: '1' }} />);
  await screen.findByText('실적 공정률 28.1%, SPI 0.92입니다.');
  await userEvent.click(screen.getByRole('button', { name: '월간 공정 보고서 — 5층 사무동 신축 (2027년 6월) 삭제' }));
  await userEvent.click(await screen.findByRole('button', { name: '월간 보고서 바로 만들기' }));
  await waitFor(() => expect(generatePosts(fetchMock)).toHaveLength(1));
  expect(generatePosts(fetchMock)[0]![1]!.body).toBe(
    JSON.stringify({ cadence: 'monthly', template_id: null, use_builtin: false, period_label: '2027년 6월', extra_note: '' }),
  );
  await userEvent.click(await screen.findByRole('button', { name: '+ 보고서 만들기' }));
  await userEvent.type(screen.getByLabelText('기간 시작'), '2027-06-03');
  await userEvent.click(screen.getByRole('button', { name: '작성 시작' }));
  await waitFor(() => expect(generatePosts(fetchMock)).toHaveLength(2));
  expect(JSON.parse(String(generatePosts(fetchMock)[1]![1]!.body))).toEqual({
    cadence: 'monthly', template_id: null, use_builtin: false, period_label: '2027년 6월', extra_note: '', period_start: '2027-06-03',
  });
});

test('direct create sends the dates typed in the settings, and the fields clear only after success', async () => {
  const real = stubReportsFetch();
  let fail = true;
  const posts: string[] = [];
  vi.stubGlobal('fetch', (u: RequestInfo | URL, i?: RequestInit) => {
    if (String(u) === '/api/schedules/1/reports' && i?.method === 'POST') {
      posts.push(String(i.body));
      if (fail) return Promise.resolve(json(500, { code: 'x', message: '실패', detail: null }));
    }
    return real(u, i);
  });
  render(<Reports windowId="w1" params={{ id: '1' }} />);
  await screen.findByText('실적 공정률 28.1%, SPI 0.92입니다.');
  await userEvent.click(screen.getByRole('button', { name: '+ 보고서 만들기' }));
  await userEvent.type(screen.getByLabelText('기간 끝'), '2027-06-20');
  await userEvent.click(screen.getByRole('button', { name: '월간 공정 보고서 — 5층 사무동 신축 (2027년 6월) 삭제' }));
  await userEvent.click(await screen.findByRole('button', { name: '월간 보고서 바로 만들기' }));
  await waitFor(() => expect(posts).toHaveLength(1));
  expect(JSON.parse(posts[0]!)).toMatchObject({ period_end: '2027-06-20' });
  expect(posts[0]).not.toContain('period_start');
  expect(screen.getByLabelText('기간 끝')).toHaveValue('2027-06-20');
  fail = false;
  await userEvent.click(await screen.findByRole('button', { name: '월간 보고서 바로 만들기' }));
  await waitFor(() => expect(posts).toHaveLength(2));
  await userEvent.click(await screen.findByRole('button', { name: '+ 보고서 만들기' }));
  expect(screen.getByLabelText('기간 끝')).toHaveValue('');
});

test('typing only the start sends only period_start', async () => {
  const fetchMock = stubReportsFetch();
  const creator = await openCreator();
  await userEvent.type(within(creator).getByLabelText('기간 시작'), '2027-06-03');
  await userEvent.click(within(creator).getByRole('button', { name: '작성 시작' }));
  await waitFor(() => expect(generatePosts(fetchMock)).toHaveLength(1));
  const body = JSON.parse(String(generatePosts(fetchMock)[0]![1]!.body));
  expect(body.period_start).toBe('2027-06-03');
  expect('period_end' in body).toBe(false);
});

test('the period error is announced (role=alert) and both date fields carry it', async () => {
  stubReportsFetch();
  const creator = await openCreator();
  await userEvent.type(within(creator).getByLabelText('기간 시작'), '2027-06-20');
  await userEvent.type(within(creator).getByLabelText('기간 끝'), '2027-06-10');
  expect(within(creator).getByRole('alert')).toHaveTextContent('끝이 시작보다 앞입니다');
  for (const n of ['기간 시작', '기간 끝']) {
    expect(within(creator).getByLabelText(n)).toBeInvalid();
    expect(within(creator).getByLabelText(n)).toHaveAccessibleDescription(/끝이 시작보다 앞입니다/);
    expect(within(creator).getByLabelText(n)).toHaveAttribute('min', '1900-01-01');
    expect(within(creator).getByLabelText(n)).toHaveAttribute('max', '2999-12-31');
  }
});

test('[취소] clears the typed dates and the period error', async () => {
  const creator = await (async () => {
    stubReportsFetch();
    return openCreator();
  })();
  await userEvent.type(within(creator).getByLabelText('기간 시작'), '2027-06-20');
  await userEvent.type(within(creator).getByLabelText('기간 끝'), '2027-06-10');
  await userEvent.click(within(creator).getByRole('button', { name: '취소' }));
  await userEvent.click(screen.getByRole('button', { name: '+ 보고서 만들기' }));
  const again = screen.getByRole('region', { name: '새 보고서 설정' });
  expect(within(again).getByLabelText('기간 시작')).toHaveValue('');
  expect(within(again).getByLabelText('기간 끝')).toHaveValue('');
  expect(within(again).queryByRole('alert')).toBeNull();
});

test('the report head shows the stored period after the label', async () => {
  stubReportsFetch({ ...SAMPLE_REPORT, period_start: '2027-06-01', period_end: '2027-06-30' } as typeof SAMPLE_REPORT);
  render(<Reports windowId="w1" params={{ id: '1' }} />);
  expect(await screen.findByText(/2027년 6월\(2027\.06\.01~2027\.06\.30\)/)).toBeVisible();
});
