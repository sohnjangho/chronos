import { act, fireEvent, render, screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { afterEach, beforeEach, expect, test, vi } from 'vitest';
import { useCurrentSchedule } from '../../os/currentSchedule';
import { useWindows } from '../../os/windowStore';
import { forgetSchedules, scheduleStore } from '../../shared/schedule/scheduleStore';
import { makeView, server, setup } from '../../shared/schedule/testKit';
import manifest from './index';
import Progress from './Progress';
import { json } from '../../test-helpers';
import { lastUrl, mockProgress, P, progressUrls, stubProgressApi } from '../../shared/progress/testKit';
import { exportParams } from '../../shared/export/open';
import { DEFAULT_WIDGET_LAYOUT, WIDGET_META, loadWidgetLayout } from './widgetLayout';

const downloadSvgImage = vi.hoisted(() => vi.fn(async () => 'png' as const));
vi.mock('../../shared/gantt/exportImage', () => ({ downloadSvgImage }));

let openSpy: ReturnType<typeof vi.fn>;

beforeEach(() => {
  localStorage.clear();
  setup();
  stubProgressApi();
  openSpy = vi.fn();
  useWindows.setState({ open: openSpy } as never);
});
afterEach(() => {
  forgetSchedules();
  useCurrentSchedule.setState({ current: null });
  localStorage.clear();
  vi.unstubAllGlobals();
  downloadSvgImage.mockClear();
});

const show = () => render(<Progress windowId="w1" params={{ id: '1' }} />);
const wbsTable = () => screen.getByRole('table', { name: 'WBS 묶음별' });

test('the manifest opens 공정률 at 1400×860 in the work group', () => {
  expect(manifest).toMatchObject({ id: 'progress', name: '진도율', kind: 'work', tone: 'rose', defaultSize: { w: 1400, h: 860 } });
});

test('kpis show plan, actual, gap and spi', async () => {
  mockProgress(P);
  show();
  expect(await screen.findByText('20.0%')).toBeVisible();
  expect(screen.getByText('10.0%')).toBeVisible();
  expect(screen.getByText('−10.0%p')).toBeVisible();
  expect(screen.getByText('0.50')).toBeVisible();
  expect(screen.getByText('1.00 이상이면 계획대로')).toBeVisible();
  expect(screen.getByText('진행 1 · 지연 2')).toBeVisible();
});

test('late status banner', async () => {
  show();
  expect(await screen.findByText(/계획보다 늦음/)).toBeVisible();
  expect(screen.getByText('완료일 +1일')).toBeVisible();
  expect(screen.queryByText(/까지 여유/)).toBeNull(); // 기한이 없으면 여유도 없다
});

const withDeadlineWord = (word: string) => {
  server.view = makeView({ display: { gantt_group_by: 'wbs', deadline_label: word, extra_columns: [] } });
};

test('on or ahead of plan the banner says so with the deadline float', async () => {
  mockProgress({ ...P, spi: 1.05, finish: { ...P.finish, delta: 0, deadline: '2027-03-19', deadline_float: 4 } });
  withDeadlineWord('준공 기한'); // 건설 일정의 기한 낱말(마일스톤 위젯 Task 4 — 용어 표 83)
  show();
  expect(await screen.findByText('계획대로')).toBeVisible();
  expect(screen.queryByText(/계획보다 늦음/)).toBeNull();
  expect(screen.getByText('완료일 Plan 대로')).toBeVisible();
  expect(screen.getByText('· 준공 기한까지 여유 4일')).toBeVisible();
});

test('the float line takes the schedule domain word, and 「완료 기한」 when the view has none', async () => {
  mockProgress({ ...P, spi: 1.05, finish: { ...P.finish, delta: 0, deadline: '2027-03-19', deadline_float: 4 } });
  withDeadlineWord('납기');
  const { unmount } = show();
  expect(await screen.findByText('· 납기까지 여유 4일')).toBeVisible();
  unmount();
  forgetSchedules();
  server.view = makeView(); // display 가 없는 일정(판정 R-7)
  show();
  expect(await screen.findByText('· 완료 기한까지 여유 4일')).toBeVisible();
});

test('a deadline passed reads 「기한 초과 n일」', async () => {
  mockProgress({ ...P, finish: { ...P.finish, deadline: '2027-03-19', deadline_float: -2 } });
  show();
  expect(await screen.findByText('· 기한 초과 2일')).toBeVisible();
});

test('a late finish is late even when the spi is on plan', async () => {
  mockProgress({ ...P, spi: 1.05 }); // finish.delta 1
  show();
  expect(await screen.findByText('계획보다 늦음')).toBeVisible();
  expect(screen.queryByText('계획대로')).toBeNull();
  expect(screen.getByText('완료일 +1일')).toBeVisible();
});

test('the toolbar shows the unit and weight mode but leaves the data date to the window header', async () => {
  mockProgress({ ...P, weight_mode: 'manual' });
  show();
  expect(await screen.findByText('가중치: 직접 입력')).toBeVisible();
  expect(screen.getByRole('button', { name: '주' })).toHaveAttribute('aria-pressed', 'true');
  const toolbar = screen.getByRole('group', { name: '진도율 도구' });
  expect(toolbar).not.toHaveTextContent('Data Date');
  expect(toolbar).not.toHaveTextContent('2027.03.03');
  expect(screen.getAllByText('Data Date')).toHaveLength(1); // 창 머리줄의 것 하나
});

test('the S-curve names the data date and both percents for screen readers', async () => {
  show();
  expect(await screen.findByRole('img', { name: /Data Date 2027\.03\.03, 계획 20\.0%, 실적 10\.0%/ })).toBeInTheDocument();
});

test('unit switch refetches by month', async () => {
  show();
  await screen.findByText('20.0%');
  await userEvent.click(screen.getByRole('button', { name: '월' }));
  expect(lastUrl()).toContain('unit=month');
  expect(screen.getByRole('button', { name: '월' })).toHaveAttribute('aria-pressed', 'true');
  expect(await screen.findByText('진도율 — 누적(선)과 월간(막대)')).toBeVisible();
});

test('a new schedule version or weight mode refetches', async () => {
  show();
  await screen.findByText('20.0%');
  const before = progressUrls().length;
  act(() => setView({ version: 2 }));
  await waitFor(() => expect(progressUrls().length).toBe(before + 1));
  act(() => setView({ weight_mode: 'manual' }));
  await waitFor(() => expect(progressUrls().length).toBe(before + 2));
});

// 마일스톤 위젯 Task 7(R-23): 옛 Plan 기준 마일스톤 표(「지연 +1일」)는 「마일스톤 추적」 위젯으로 바뀌어 사라졌다 —
// 그 자리 시험은 아래 「the old Plan table is gone…」. WBS 표 단언은 그대로.
test('wbs table', async () => {
  show();
  await screen.findByText('20.0%');
  expect(within(wbsTable()).getByText('−20.0')).toBeVisible();
  expect(within(wbsTable()).getByText('1 기초')).toBeVisible();
});

test('the old Plan table is gone and the widget takes its place', async () => {
  const { container } = show();
  await screen.findByText('20.0%');
  expect(screen.queryByText('Plan 대비 실적 · 아직 안 온 것은 예측(승인·반영된 지연만)')).toBeNull();
  expect(screen.queryByText('지연 +1일')).toBeNull();
  expect(container.querySelector('.pg-ms-card')).toBeNull();
  const slot = container.querySelector<HTMLElement>('[data-widget-id="milestone"]')!;
  expect(within(slot).getByRole('region', { name: '마일스톤 추적' })).toBeVisible();
});

test('lookahead marks blocked starts', async () => {
  show();
  expect(await screen.findByText('선행 미완료: A')).toBeVisible();
  expect(screen.getByText('03.03 ~ 03.23')).toBeVisible();
});

test('buttons open the delay window and the chat', async () => {
  show();
  await userEvent.click(await screen.findByRole('button', { name: '만회 계획 요청' }));
  expect(openSpy).toHaveBeenCalledWith('chat', { ask: '지연을 만회할 계획을 만들어 줘' });
  await userEvent.click(screen.getByRole('button', { name: '지연 기록 열기' }));
  expect(openSpy).toHaveBeenCalledWith('delays', { id: '1' });
});

test('assumed data date is labeled', async () => {
  mockProgress({ ...P, data_date_assumed: true });
  show();
  expect(await screen.findByText('오늘로 가정 2027.03.03')).toBeVisible();
  expect(screen.getByText('일정에 Data Date 가 없어 오늘 날짜로 계산했습니다')).toBeVisible();
});

test('activities without a plan are noted only when there are some', async () => {
  show();
  await screen.findByText('20.0%');
  expect(screen.queryByText(/Plan 이 없는 액티비티/)).toBeNull();
  mockProgress({ ...P, added_after_plan: { count: 3, actual_pct: 12.5 } });
  await userEvent.click(screen.getByRole('button', { name: '월' }));
  expect(await screen.findByText(/Plan 이 없는 액티비티 3개/)).toBeVisible();
});

test('a server refusal is shown in Korean', async () => {
  mockProgress({ status: 422, body: { code: 'schedule_invalid', message: '선후 관계가 고리를 이룹니다.', detail: null } });
  show();
  expect(await screen.findByRole('alert')).toHaveTextContent('선후 관계가 고리를 이룹니다.');
});

test('image export draws the S-curve sheet and downloads it', async () => {
  show();
  await screen.findByText('20.0%');
  await userEvent.click(screen.getByRole('button', { name: '그림 내보내기' }));
  await waitFor(() => expect(downloadSvgImage).toHaveBeenCalledTimes(1));
  const [svg, name] = downloadSvgImage.mock.calls[0] as unknown as [SVGSVGElement, string];
  expect(name).toBe('5층 사무동 신축 v1 진도율');
  expect(svg.textContent).toContain('Data Date 03.03 · 계획 20.0% · 실적 10.0%');
});

/** 일정 저장소의 보기 몇 칸을 바꾼다(다른 창이 고치거나 가중치 방식을 바꾼 것처럼). */
function setView(over: Record<string, unknown>) {
  const store = scheduleStore(1);
  store.setState({ view: { ...store.getState().view!, ...over } });
}

test('the report visual button asks for the s_curve picture of the shown version and unit', async () => {
  show();
  await screen.findByText('20.0%');
  await userEvent.click(screen.getByRole('button', { name: '월' }));
  await waitFor(() => expect(lastUrl()).toContain('unit=month'));
  await userEvent.click(screen.getByRole('button', { name: '보고서용 그림' }));
  expect(screen.getByRole('dialog', { name: '보고서용 그림' })).toBeVisible();
  const call = vi.mocked(fetch).mock.calls.find(([u]) => String(u) === '/api/schedules/1/visuals');
  expect(JSON.parse(String(call?.[1]?.body))).toEqual({ kind: 's_curve', version: 1, unit: 'month' });
});

test('an old version on screen disables the report visual button', async () => {
  mockProgress({ ...P, version: 0 });
  show();
  await screen.findByText('20.0%');
  expect(screen.getByRole('button', { name: '보고서용 그림' })).toBeDisabled();
  expect(screen.getByText('지금 버전으로만 만들 수 있습니다')).toBeVisible();
});

test('toggles into 현장 모바일 점검 and switches among the 4 field collaboration tabs', async () => {
  const sampleField = {
    schedule_id: 1,
    schedule_name: '5층 사무동 신축',
    activities: [{ id: 'A1010', name: '1층 철근', progress: 45, rd: 3 }],
    summary: { checkin_total: 2, checkin_responded: 1, photo_total: 1, poll_total: 1, poll_feasible: 0, poll_conditional: 1, poll_infeasible: 0, handoff_total: 1, handoff_ready: 0 },
    items: [
      { id: 1, schedule_id: 1, kind: 'checkin', activity_id: 'A1010', activity_name: '1층 철근', trade: '골조팀 박반장', status: 'pending', title: '[오늘 체크인] A1010', prompt_text: '진행 회신', response_choice: null, reported_progress: 45, reported_rd: 3, response_note: '', payload_json: {}, approval_id: null, created_at: '2026-11-21T00:00:00Z', updated_at: '2026-11-21T00:00:00Z' },
    ],
  };
  const baseFetch = globalThis.fetch;
  vi.stubGlobal(
    'fetch',
    vi.fn((input: RequestInfo | URL, init?: RequestInit) => {
      if (String(input).startsWith('/api/schedules/1/field')) {
        return Promise.resolve(
          new Response(JSON.stringify(sampleField), {
            status: 200,
            headers: { 'Content-Type': 'application/json' },
          }),
        );
      }
      return baseFetch(input, init);
    }),
  );
  show();
  await screen.findByText('20.0%');
  await userEvent.click(screen.getByRole('button', { name: '현장 모바일 점검' }));
  expect(await screen.findByRole('region', { name: '현장 모바일 협업 허브' })).toBeVisible();
  expect(screen.getByText('골조팀 박반장')).toBeVisible();
  expect(screen.getByRole('tab', { name: '사진 AI 판독' })).toBeVisible();
  expect(screen.getByRole('tab', { name: '만회안 의견 조회' })).toBeVisible();
  expect(screen.getByRole('tab', { name: 'D-3 핸드오프 점검' })).toBeVisible();
  expect(screen.getByRole('button', { name: '현장 보고 제출 (저장·승인 반영)' })).toBeVisible();
  expect(screen.queryByLabelText('예상 잔여일 (RD)')).toBeNull();
  await userEvent.click(screen.getByRole('button', { name: '⚠ 지연 우려' }));
  expect(screen.getByLabelText('예상 잔여일 (RD)')).toBeVisible();
});

const widgetLayout = (container: HTMLElement) =>
  Array.from(container.querySelectorAll<HTMLElement>('[data-widget-id]')).map((el) => [
    el.dataset.widgetId,
    el.dataset.span,
  ]);

// 마일스톤 위젯 Task 7: 기본 배치는 S-커브 1/2 + 마일스톤 추적 1/2(설계 5-1 — 8 · 4 에서 6 · 6).
test('default widget order and spans match the dashboard layout', async () => {
  const { container } = show();
  await screen.findByText('20.0%');
  expect(widgetLayout(container)).toEqual([
    ['kpi', '12'],
    ['scurve', '6'],
    ['milestone', '6'],
    ['wbs', '3'],
    ['spi', '3'],
    ['delay', '3'],
    ['lookahead', '3'],
  ]);
});

test('edit mode reorders widgets by buttons and drag-and-drop', async () => {
  const { container } = show();
  await screen.findByText('20.0%');

  await userEvent.click(screen.getByRole('button', { name: '배치 편집' }));
  expect(screen.getByRole('region', { name: '위젯 배치 도구' })).toBeVisible();

  // S-커브를 한 칸 앞으로 이동 (kpi 와 자리 바꿈). 마일스톤 위젯 Task 7: 기본 너비 S-커브 6 · 마일스톤 6.
  await userEvent.click(screen.getByRole('button', { name: 'S-커브 앞으로 이동' }));
  expect(widgetLayout(container).slice(0, 3)).toEqual([
    ['scurve', '6'],
    ['kpi', '12'],
    ['milestone', '6'],
  ]);

  // WBS 카드를 S-커브 위치로 드래그해 맨 앞으로 이동
  const wbs = container.querySelector<HTMLElement>('[data-widget-id="wbs"]')!;
  const scurve = container.querySelector<HTMLElement>('[data-widget-id="scurve"]')!;
  fireEvent.dragStart(wbs);
  fireEvent.dragOver(scurve);
  fireEvent.drop(scurve);
  expect(widgetLayout(container)[0]).toEqual(['wbs', '3']);
});

test('widget width, visibility toggle and order persist across remount', async () => {
  const first = show();
  await screen.findByText('20.0%');

  // 마일스톤 위젯 Task 7: 기본 너비가 1/2 라 바뀌는 것이 보이게 1/3 으로 고른다(S-커브 기본도 6).
  await userEvent.click(screen.getByRole('button', { name: '배치 편집' }));
  await userEvent.click(within(screen.getByRole('group', { name: '마일스톤 너비' })).getByRole('button', { name: '1/3' }));
  expect(first.container.querySelector('[data-widget-id="milestone"]')).toHaveAttribute('data-span', '4');

  await userEvent.click(screen.getByRole('button', { name: '마일스톤 숨기기' }));
  expect(first.container.querySelector('[data-widget-id="milestone"]')).toBeNull();

  await userEvent.click(screen.getByRole('button', { name: 'S-커브 앞으로 이동' }));
  await userEvent.click(screen.getByRole('button', { name: '편집 완료' }));
  expect(screen.getByRole('button', { name: '배치 편집 (숨김 1)' })).toBeVisible();
  first.unmount();

  // 다시 열어도 숨김 · 너비 · 순서가 유지된다.
  const second = show();
  await screen.findByText('20.0%');
  expect(second.container.querySelector('[data-widget-id="milestone"]')).toBeNull();
  expect(screen.getByRole('button', { name: '배치 편집 (숨김 1)' })).toBeVisible();
  expect(widgetLayout(second.container)[0]).toEqual(['scurve', '6']);

  // 숨긴 위젯을 배치 도구에서 다시 켠다(바뀐 너비 1/3=4 유지).
  await userEvent.click(screen.getByRole('button', { name: '배치 편집 (숨김 1)' }));
  await userEvent.click(screen.getByRole('button', { name: /\+ 마일스톤/ }));
  expect(second.container.querySelector('[data-widget-id="milestone"]')).toHaveAttribute('data-span', '4');
});

// 마일스톤 위젯 Task 7: 기본 배치 값이 S-커브 6 · 마일스톤 6 으로 바뀌었다.
test('reset restores default order, spans and visibility even when all widgets were hidden', async () => {
  const { container } = show();
  await screen.findByText('20.0%');

  await userEvent.click(screen.getByRole('button', { name: '배치 편집' }));
  for (const label of ['요약 KPI', 'S-커브', '마일스톤', 'WBS', 'SPI 추이', '지연 상위', '앞으로 3주']) {
    await userEvent.click(screen.getByRole('button', { name: `${label} 숨기기` }));
  }
  expect(screen.getByText('표시된 위젯이 없습니다.')).toBeVisible();

  await userEvent.click(screen.getAllByRole('button', { name: '기본 배치 복원' })[0]);
  expect(widgetLayout(container)).toEqual([
    ['kpi', '12'],
    ['scurve', '6'],
    ['milestone', '6'],
    ['wbs', '3'],
    ['spi', '3'],
    ['delay', '3'],
    ['lookahead', '3'],
  ]);
});

// W2(11-23, PM 결정 1): 열린 지연은 곡선·SPI·마일스톤에 넣지 않는다 — 위 띠로 알리고, 점선은 보이는 그대로 부른다.
test('open delays show as a band, and the dotted line says it holds only approved delays', async () => {
  const inner = vi.mocked(fetch).getMockImplementation()!;
  vi.mocked(fetch).mockImplementation(async (input, init) =>
    String(input) === '/api/schedules/1/delays'
      ? json(200, { events: [{ status: 'open', days: 3 }, { status: 'reflected', days: 2 }] })
      : inner(input, init),
  );
  show();
  expect(await screen.findByRole('note', { name: '기록된 지연' })).toHaveTextContent('기록된 지연 1건 · 지연 일수 합 3일 · 승인 전');
  expect(screen.getByText('예측(승인·반영된 지연만)')).toBeVisible();
  // 마일스톤 위젯 Task 7: 옛 Plan 기준 마일스톤 표의 밑글(「…예측(승인·반영된 지연만)」)은 표와 함께 사라졌다.
  expect(screen.queryByText(/지연 영향 반영/)).toBeNull();
});

// W5(11-23): 공정률은 작업만 센다(스케줄·간트의 액티비티 수에는 마일스톤도 들어 있다).
test('the count card says it counts tasks without milestones', async () => {
  show();
  expect(await screen.findByText('작업 (마일스톤 제외)')).toBeVisible();
  expect(within(screen.getByRole('region', { name: '진도율 요약' })).queryByText('액티비티')).toBeNull();
});

// Task 16: [내보내기…] — 공정률·인쇄용 PDF, 보고 있는 단위. [그림 내보내기]는 그대로.
test('[내보내기…] opens the export window with the unit being viewed, next to the kept [그림 내보내기]', async () => {
  mockProgress(P);
  show();
  await screen.findByText('20.0%');
  expect(screen.getByRole('button', { name: '그림 내보내기' })).toBeEnabled();
  // 마일스톤 위젯 Task 7: 「마일스톤 추적」 위젯 머리에도 [내보내기…](대상 마일스톤)가 있어 도구줄의 것을 집는다.
  const toolbar = screen.getByRole('group', { name: '진도율 도구' });
  await userEvent.click(within(toolbar).getByRole('button', { name: '내보내기…' }));
  expect(openSpy).toHaveBeenLastCalledWith('export', exportParams({ scheduleId: 1, target: 'progress', format: 'pdf', unit: 'week', from: '진도율' }));
  await userEvent.click(screen.getByRole('button', { name: '월' }));
  await userEvent.click(within(toolbar).getByRole('button', { name: '내보내기…' }));
  expect(openSpy).toHaveBeenLastCalledWith('export', exportParams({ scheduleId: 1, target: 'progress', format: 'pdf', unit: 'month', from: '진도율' }));
});

// 고침 1회차: 자료가 없으면([그림 내보내기] 처럼) 꺼진다.
test('[내보내기…] is off when there is no progress data', async () => {
  mockProgress({ status: 500, body: { code: 'x', message: '읽지 못했습니다' } });
  show();
  expect(await screen.findByRole('button', { name: '내보내기…' })).toBeDisabled();
  expect(screen.getByRole('button', { name: '그림 내보내기' })).toBeDisabled();
});

// 마일스톤 위젯 Task 7(Review Focus 1): 위젯 id 는 milestone 그대로라 저장된 배치(차례 · 너비 · 숨김)가 옮김 없이 그대로 읽힌다.
test('saved_layout_survives', async () => {
  const saved = [
    { id: 'kpi', span: 12, visible: true },
    { id: 'milestone', span: 4, visible: false },
    { id: 'scurve', span: 8, visible: true },
    { id: 'wbs', span: 3, visible: true },
    { id: 'spi', span: 3, visible: true },
    { id: 'delay', span: 3, visible: true },
    { id: 'lookahead', span: 3, visible: true },
  ];
  localStorage.setItem('chronos.progress.widgets', JSON.stringify(saved));
  expect(loadWidgetLayout(null)).toEqual(saved);
  const { container } = show();
  await screen.findByText('20.0%');
  expect(container.querySelector('[data-widget-id="milestone"]')).toBeNull();
  expect(widgetLayout(container).slice(0, 2)).toEqual([['kpi', '12'], ['scurve', '8']]);
  await userEvent.click(screen.getByRole('button', { name: '배치 편집 (숨김 1)' }));
  await userEvent.click(screen.getByRole('button', { name: /\+ 마일스톤/ }));
  expect(container.querySelector('[data-widget-id="milestone"]')).toHaveAttribute('data-span', '4');
  expect(widgetLayout(container).map(([id]) => id).slice(0, 3)).toEqual(['kpi', 'milestone', 'scurve']);
});

// 마일스톤 위젯 Task 7(설계 5-1): 기본 배치는 KPI 전체 / S-커브 1/2 + 마일스톤 추적 1/2 / 나머지 넷 1/4 — 그 밖은 그대로.
test('the default layout puts the S-curve and 마일스톤 추적 side by side at half width', () => {
  expect(DEFAULT_WIDGET_LAYOUT.map((w) => [w.id, w.span, w.visible])).toEqual([
    ['kpi', 12, true],
    ['scurve', 6, true],
    ['milestone', 6, true],
    ['wbs', 3, true],
    ['spi', 3, true],
    ['delay', 3, true],
    ['lookahead', 3, true],
  ]);
  // Task 7 fix round 3(R-37): 편집 막대 안내를 실제 동작(「전체」 이름표 · 440 카드의 넓은 꼴 띠 · 좁으면 없음)에 맞췄다.
  expect(WIDGET_META.milestone).toEqual({ label: '마일스톤 추적', shortLabel: '마일스톤', editHint: '차트: 「전체」면 이름표 · 넓으면 띠 · 좁으면 없음' });
});

// ── 마일스톤 위젯 Task 8: 「열어 줘」(공정률 창의 show=milestones — 옛 마일스톤 창 이름 · 에이전트 ui.open_window(milestones)) ──

const HIDDEN = DEFAULT_WIDGET_LAYOUT.map((w) => (w.id === 'milestone' ? { ...w, visible: false } : { ...w }));
const savedMilestone = () =>
  (JSON.parse(localStorage.getItem('chronos.progress.widgets') ?? '[]') as { id: string; visible: boolean }[]).find((w) => w.id === 'milestone');
const milestoneCalls = () => vi.mocked(fetch).mock.calls.filter(([u]) => String(u).includes('/milestones')).length;
const showWith = (params: Record<string, string>) => <Progress windowId="w1" params={{ id: '1', ...params }} />;
const slot = (container: HTMLElement) => container.querySelector<HTMLElement>('[data-widget-id="milestone"]');

test("open('milestones') shows the widget: turns a hidden one on and saves it", async () => {
  localStorage.setItem('chronos.progress.widgets', JSON.stringify(HIDDEN));
  const { container } = render(showWith({ show: 'milestones' }));
  await screen.findByText('20.0%');
  await waitFor(() => expect(slot(container)).not.toBeNull());
  expect(within(slot(container)!).getByRole('region', { name: '마일스톤 추적' })).toBeVisible();
  expect(savedMilestone()?.visible).toBe(true); // 사용자의 배치에 저장된다
  expect(slot(container)).toHaveAttribute('data-flash');
  expect(screen.getByRole('button', { name: '배치 편집' })).toBeVisible(); // 숨김 0
});

// R-49 · 재검토 N-2: 기대값이 바뀜 — 「현장 점검」을 여는 params(view=field)에 남은 요청이 실려 와도 보기를 몰래 대시보드로 바꾸지 않는다
// (요청은 쓰지 않고 남겨 두고, 대시보드로 열릴 때 쓴다). 「열어 줘」 자체는 view 없이 온다.
test('in the field view a request waits: the field screen stays and nothing is turned on', async () => {
  localStorage.setItem('chronos.progress.widgets', JSON.stringify(HIDDEN));
  const { container } = render(showWith({ view: 'field', show: 'milestones' }));
  await screen.findByRole('button', { name: '현장 모바일 점검' });
  await new Promise((r) => setTimeout(r, 200)); // 공정률을 읽고 요청을 쓸 틈
  expect(screen.getByRole('button', { name: '현장 모바일 점검' })).toHaveAttribute('aria-pressed', 'true');
  expect(container.querySelector('.pg-tab.is-field-view')).not.toBeNull();
  expect(slot(container)).toBeNull();
  expect(savedMilestone()?.visible).toBe(false);
});

test('a second request shows it again after the user hid it', async () => {
  const { container, rerender } = render(showWith({ show: 'milestones' }));
  await screen.findByText('20.0%');
  await userEvent.click(screen.getByRole('button', { name: '배치 편집' }));
  await userEvent.click(screen.getByRole('button', { name: '마일스톤 숨기기' }));
  await userEvent.click(screen.getByRole('button', { name: '편집 완료' }));
  expect(slot(container)).toBeNull();
  expect(savedMilestone()?.visible).toBe(false);
  rerender(showWith({ show: 'milestones' })); // 같은 값의 새 params = 새 요청(「열어 줘」를 다시)
  await waitFor(() => expect(slot(container)).not.toBeNull());
  expect(savedMilestone()?.visible).toBe(true);
});

test('a plain progress window does not touch a hidden widget', async () => {
  localStorage.setItem('chronos.progress.widgets', JSON.stringify(HIDDEN));
  const { container } = show();
  await screen.findByText('20.0%');
  expect(slot(container)).toBeNull();
  expect(savedMilestone()?.visible).toBe(false);
  expect(screen.getByRole('button', { name: '배치 편집 (숨김 1)' })).toBeVisible();
  expect(milestoneCalls()).toBe(0);
});

test('the same request object drawn again (window refocused, schedule re-read) does not show it again', async () => {
  const params = { id: '1', show: 'milestones' };
  const { container, rerender } = render(<Progress windowId="w1" params={params} />);
  await screen.findByText('20.0%');
  await waitFor(() => expect(slot(container)).not.toBeNull());
  await userEvent.click(screen.getByRole('button', { name: '배치 편집' }));
  await userEvent.click(screen.getByRole('button', { name: '마일스톤 숨기기' }));
  rerender(<Progress windowId="w1" params={params} />);
  expect(slot(container)).toBeNull();
  expect(savedMilestone()?.visible).toBe(false);
});

test('the board scrolls the widget into view', async () => {
  const original = HTMLElement.prototype.getBoundingClientRect;
  const box = (top: number, bottom: number) => ({ top, bottom, left: 0, right: 900, width: 900, height: bottom - top, x: 0, y: top, toJSON: () => ({}) }) as DOMRect;
  const spy = vi.spyOn(HTMLElement.prototype, 'getBoundingClientRect').mockImplementation(function (this: HTMLElement) {
    if (this.dataset.widgetId === 'milestone') return box(1200, 1640);
    if (this.classList.contains('pg-scroll')) return box(100, 800);
    return original.call(this);
  });
  const { container } = render(showWith({ show: 'milestones' }));
  await screen.findByText('20.0%');
  await waitFor(() => expect(slot(container)).toHaveAttribute('data-flash'));
  expect(container.querySelector<HTMLElement>('.pg-scroll')!.scrollTop).toBe(1200 - 100 - 8);
  spy.mockRestore();
});

// 마일스톤 위젯 Task 8 고침 1(C-1): 한 번 쓴 요청은 창 저장소에서 뗀다 — 다시 그리거나 다시 마운트해도(태블릿 · 전화 셸 · 화면 형태 전환)
// 다시 켜지 않는다. M-5: 공정률을 못 읽으면 요청을 버린다(나중에 읽혀도 늦게 켜지 않는다).
const progressWin = (params: Record<string, string>) =>
  useWindows.setState({ wins: [{ id: 'w7', programId: 'progress', title: '진도율', x: 0, y: 48, w: 1400, h: 860, z: 1, minimized: false, maximized: false, params }] } as never);
const storedParams = () => useWindows.getState().wins.find((w) => w.id === 'w7')?.params;

test('the request is taken off the window once it is acted on', async () => {
  const params = { id: '1', show: 'milestones' };
  progressWin(params);
  const { container } = render(<Progress windowId="w7" params={params} />);
  await waitFor(() => expect(slot(container)).not.toBeNull());
  expect(storedParams()).toEqual({ id: '1' });
});

test('when the progress data cannot be read the request is dropped, not acted on later', async () => {
  localStorage.setItem('chronos.progress.widgets', JSON.stringify(HIDDEN));
  mockProgress({ status: 500, body: { code: 'x', message: '읽지 못했습니다' } });
  const params = { id: '1', show: 'milestones' };
  progressWin(params);
  const { container } = render(<Progress windowId="w7" params={params} />);
  expect(await screen.findByText('읽지 못했습니다')).toBeVisible();
  expect(storedParams()).toEqual({ id: '1' });
  mockProgress(P);
  await userEvent.click(screen.getByRole('button', { name: '월' })); // 다시 읽어 자료가 와도
  await screen.findByText('20.0%');
  expect(slot(container)).toBeNull();
  expect(savedMilestone()?.visible).toBe(false);
});
