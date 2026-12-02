import { fireEvent, render, screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { afterEach, describe, expect, test, vi } from 'vitest';
import { useCurrentSchedule } from '../../os/currentSchedule';
import Export from './Export';
import manifest from './index';
import { M } from '../../shared/milestones/testKit';
import { json } from '../../test-helpers';
import { capsOf, fetchMock, IMPORTED, NOT_IMPORTED, REPORTS, setup, titleSpy, WHY } from './testKit';

afterEach(() => {
  vi.unstubAllGlobals();
  useCurrentSchedule.setState({ current: null });
});

async function renderExport(params?: Record<string, string>) {
  const view = render(<Export windowId="w1" params={params} />);
  await screen.findByRole('navigation', { name: '단계' });
  return view;
}

const steps = () => screen.getByRole('navigation', { name: '단계' });
const chip = (n: 1 | 2 | 3) => within(steps()).getByRole('button', { name: new RegExp(`^${n} `) });
const formats = () => screen.getByRole('group', { name: '형식' });
const targets = () => screen.getByRole('group', { name: '대상' });
const formatCard = (name: RegExp) => within(formats()).getByRole('button', { name });

describe('지시서 시험', () => {
  test('창 제목은 「내보내기 — {일정 이름}」', async () => {
    setup();
    await renderExport({ id: '3' });
    await waitFor(() => expect(titleSpy).toHaveBeenLastCalledWith('w1', '내보내기 — ○○ 근린생활시설 신축공사'));
    expect(manifest).toMatchObject({ id: 'export', name: '내보내기', kind: 'system', noLauncher: true, defaultSize: { w: 1500, h: 900 } });
  });

  test('꺼진 형식 카드에 까닭이 보인다', async () => {
    setup();
    await renderExport({ id: '3' });
    const original = formatCard(/^원본 양식/);
    expect(original).toBeDisabled();
    expect(original).toHaveTextContent('쓸 수 없음');
    expect(original).toHaveTextContent(WHY.notImported);
    expect(formatCard(/^엑셀/)).toHaveAttribute('aria-pressed', 'true');
    // 대상을 CPM 으로 바꾸면 엑셀이 꺼지고 그 까닭(서버 글 그대로), 형식은 PDF 로 옮겨진다
    await userEvent.click(within(targets()).getByRole('button', { name: /CPM 네트워크/ }));
    expect(formatCard(/^엑셀/)).toHaveTextContent(WHY.cpm);
    expect(formatCard(/^인쇄용 PDF/)).toHaveAttribute('aria-pressed', 'true');
  });

  test('초안 카드는 꺼져 있고 「초안 검토 창에서 여세요」', async () => {
    setup();
    await renderExport({ id: '3' });
    const draft = within(targets()).getByRole('button', { name: /초안/ });
    expect(draft).toBeDisabled();
    expect(draft).toHaveTextContent(WHY.draftElsewhere);
    // 대상은 묶음(일정 / 진행·보고 / 검토)으로
    expect(within(targets()).getAllByRole('heading').map((h) => h.textContent)).toEqual(['일정', '진행·보고', '검토']);
  });

  test('단계 칩으로 오간다 · ③ 에서 형식을 바꿔도 대상은 그대로', async () => {
    setup(IMPORTED);
    await renderExport({ id: '3', target: 'gantt', format: 'pdf', from: '간트' });
    expect(chip(3)).toHaveAttribute('aria-current', 'step');
    // Task 12: 간트 · PDF 는 「준비 중」 대신 쪽 미리보기가 놓인다
    expect(await screen.findByRole('group', { name: '쪽 넘기기' })).toBeInTheDocument();
    await userEvent.click(chip(1));
    expect(screen.getByRole('heading', { name: /무엇을 내보낼까요/ })).toBeInTheDocument();
    expect(within(targets()).getByRole('button', { name: /간트/ })).toHaveTextContent('간트에서 엶');
    await userEvent.click(chip(2));
    expect(chip(2)).toHaveAttribute('aria-current', 'step');
    expect(screen.getByRole('group', { name: '용지' })).toBeInTheDocument();
    await userEvent.click(chip(3));
    const bar = screen.getByRole('group', { name: '고른 것' });
    expect(bar).toHaveTextContent('간트');
    await userEvent.click(within(screen.getByRole('group', { name: '형식 바꾸기' })).getByRole('button', { name: '원본 양식' }));
    expect(bar).toHaveTextContent('간트');
    expect(bar).toHaveTextContent('원본 양식');
    expect(chip(3)).toHaveAttribute('aria-current', 'step');
    // ③ 의 형식 바꾸기에서 꺼진 형식은 누를 수 없다(까닭은 title)
    const word = within(screen.getByRole('group', { name: '형식 바꾸기' })).getByRole('button', { name: 'Word' });
    expect(word).toBeDisabled();
    expect(word).toHaveAttribute('title', WHY.wordReport);
  });

  test('아래 줄의 단추는 스크롤 영역 밖에 있다', async () => {
    setup();
    const { container } = await renderExport({ id: '3', target: 'gantt', format: 'xlsx' });
    const foot = screen.getByRole('group', { name: '내보내기 단추' });
    const scroll = container.querySelector('.xp-body')!;
    expect(foot.parentElement).toBe(scroll.parentElement); // footer 가 스크롤 상자의 형제
    expect(scroll.contains(foot)).toBe(false);
    expect(within(foot).getByRole('button', { name: '내려받기 (.xlsx)' })).toBeInTheDocument();
  });
});

describe('여는 곳과 고르기', () => {
  test('인자가 없으면 지금 일정으로 ① 에서 연다', async () => {
    setup();
    await renderExport();
    expect(chip(1)).toHaveAttribute('aria-current', 'step');
    expect(fetchMock).toHaveBeenCalledWith('/api/schedules/3/export/options', expect.anything());
  });

  test('초안 인자가 있으면 초안의 길로 묻고 대상은 초안이다', async () => {
    setup(IMPORTED);
    await renderExport({ draft: '7', session: '3', target: 'draft', format: 'pdf', from: '초안 검토 창' });
    expect(fetchMock).toHaveBeenCalledWith('/api/drafts/7/export/options', expect.anything());
    await waitFor(() => expect(titleSpy).toHaveBeenLastCalledWith('w1', '내보내기 — 초안 #7'));
    expect(screen.getByRole('group', { name: '고른 것' })).toHaveTextContent('초안');
    expect(within(screen.getByRole('group', { name: '내보내기 단추' })).getByRole('button', { name: '인쇄…' })).toBeInTheDocument();
  });

  test('보고서를 고르면 이 일정의 보고서 목록에서 하나를 고른다(연 곳의 보고서가 골라져 있다)', async () => {
    setup();
    await renderExport({ id: '3', target: 'report', format: 'docx', step: '1', report: '13' });
    const select = await screen.findByRole('combobox', { name: '보고서' });
    await waitFor(() => expect(select).toHaveValue('13'));
    expect(within(select).getAllByRole('option').map((o) => o.textContent)).toEqual(REPORTS.map((r) => `${r.title} · ${r.period_label}`));
  });

  test('비교를 고르면 견줄 두 안을 고른다', async () => {
    setup();
    await renderExport({ id: '3', target: 'compare', format: 'pdf', step: '1', base: 'current', other: 'v:4' });
    const other = await screen.findByRole('combobox', { name: '비교' });
    await waitFor(() => expect(other).toHaveValue('v:4'));
    expect(screen.getByRole('combobox', { name: '기준' })).toHaveValue('current');
  });

  test('일정이 없으면 고르라고 한다', async () => {
    setup();
    useCurrentSchedule.setState({ current: null });
    render(<Export windowId="w1" />);
    expect(await screen.findByText('메뉴바에서 일정을 먼저 고르세요.')).toBeInTheDocument();
  });
});

describe('고침 1회차', () => {
  const optionCalls = () => fetchMock.mock.calls.filter(([url]) => String(url).endsWith('/export/options')).length;

  test('보고서·비교를 고른 것 없이 열면 ① 에서, 고른 것과 함께 열면 ③ 에서 시작한다', async () => {
    setup();
    const cases: [Record<string, string>, 1 | 3][] = [
      [{ id: '3', target: 'report', format: 'docx' }, 1],
      [{ id: '3', target: 'report', format: 'docx', report: '12' }, 3],
      [{ id: '3', target: 'compare', format: 'pdf' }, 1],
      [{ id: '3', target: 'compare', format: 'pdf', base: 'current', other: 'plan' }, 3],
    ];
    for (const [params, step] of cases) {
      const view = await renderExport(params);
      expect(chip(step)).toHaveAttribute('aria-current', 'step');
      view.unmount();
    }
  });

  test('③ 에서 [← 이전]·[② 옵션 바꾸기]·칩으로 오간다(고른 것과 함께 연 보고서)', async () => {
    setup();
    await renderExport({ id: '3', target: 'report', format: 'pdf', report: '12' });
    await userEvent.click(screen.getByRole('button', { name: '② 옵션 바꾸기' }));
    expect(chip(2)).toHaveAttribute('aria-current', 'step');
    await userEvent.click(chip(3));
    await userEvent.click(within(screen.getByRole('group', { name: '내보내기 단추' })).getByRole('button', { name: '← 이전' }));
    expect(chip(2)).toHaveAttribute('aria-current', 'step');
  });

  test('③ 의 꺼진 형식은 까닭이 글로 보인다', async () => {
    setup();
    await renderExport({ id: '3', target: 'gantt', format: 'pdf' });
    const off = screen.getByRole('note', { name: '쓸 수 없는 형식' });
    expect(off).toHaveTextContent(`원본 양식: ${WHY.notImported}`);
    // 최종 검토 F-M4: 까닭이 형식 이름으로 시작하면 이름을 앞에 다시 붙이지 않는다(「Word: Word 는 …」 → 「Word 는 …」)
    expect(off).toHaveTextContent(WHY.wordReport);
    expect(off).not.toHaveTextContent(`Word: ${WHY.wordReport}`);
  });

  test('비교 고르기에서 견줄 안을 읽지 못하면 안내 글', async () => {
    setup(undefined, { '/api/schedules/3/compare/summary': () => json(500, { code: 'x', message: '오류', detail: null }) });
    await renderExport({ id: '3', target: 'compare', format: 'pdf', step: '1' });
    expect(await screen.findByText('견줄 안을 읽지 못했습니다.')).toBeInTheDocument();
  });

  test('일정의 길에서 target=draft 로 열면 꺼진 초안 카드에 「에서 엶」을 붙이지 않는다', async () => {
    setup();
    await renderExport({ id: '3', target: 'draft', format: 'pdf', from: '대화' });
    expect(within(targets()).getByRole('button', { name: /초안/ })).not.toHaveTextContent('에서 엶');
    expect(screen.queryByText('대화에서 엶')).toBeNull();
    expect(screen.queryByText('대화에서 열 때 기본')).toBeNull(); // 대상이 간트로 바뀌었으니 형식 배지도 없다
  });

  // 최종 검토 F-I1: 스케줄표의 보이는 칸(많다)이 간트 왼쪽 표로 따라가 쪽을 만들 수 없던 것
  test('스케줄표에서 열고 간트 · 인쇄용 PDF 로 바꾸면 간트의 칸으로 쪽이 만들어진다', async () => {
    setup();
    const all = ['id', 'name', 'kind', 'wbs', 'weight', 'od', 'rd', 'plan_start', 'plan_finish', 'actual_start', 'actual_finish', 'progress', 'tf', 'ff', 'preds', 'es', 'ef', 'resources'];
    await renderExport({ id: '3', target: 'table', format: 'xlsx', step: '1', columns: JSON.stringify(all), from: '스케줄표' });
    await userEvent.click(within(targets()).getByRole('button', { name: /간트/ }));
    await userEvent.click(formatCard(/^인쇄용 PDF/));
    await userEvent.click(chip(3));
    expect(await screen.findByRole('group', { name: '쪽 넘기기' })).toBeInTheDocument();
    expect(screen.queryByText('쪽을 만들 수 없습니다')).toBeNull();
  });

  test('「직접 고르기」를 누르면 기간이 일정의 시작·완료일로 채워진다', async () => {
    setup();
    await renderExport({ id: '3', target: 'gantt', format: 'pdf' });
    await userEvent.click(within(screen.getByRole('group', { name: '기간 범위' })).getByRole('button', { name: '직접 고르기' }));
    expect(await screen.findByLabelText('기간 시작')).toHaveValue('2027-03-02');
    expect(screen.getByLabelText('기간 끝')).toHaveValue('2027-11-26');
  });

  test('options 를 읽지 못하면 글과 [다시 읽기], 다시 읽으면 그려진다', async () => {
    let fail = true;
    setup(undefined, {
      '/api/schedules/3/export/options': () => (fail ? json(500, { code: 'x', message: '서버 오류입니다.', detail: null }) : json(200, capsOf({ original: NOT_IMPORTED }))),
    });
    render(<Export windowId="w1" params={{ id: '3' }} />);
    expect(await screen.findByRole('alert')).toHaveTextContent('서버 오류입니다.');
    fail = false;
    await userEvent.click(screen.getByRole('button', { name: '다시 읽기' }));
    expect(await screen.findByRole('navigation', { name: '단계' })).toBeInTheDocument();
  });

  test('같은 인자로 창을 다시 열면 처음 상태로 시작하고, options 는 열 때·다시 열 때만 부른다', async () => {
    setup();
    const params = { id: '3', target: 'gantt', format: 'pdf' };
    const view = await renderExport(params);
    expect(optionCalls()).toBe(1);
    await userEvent.click(chip(1));
    await userEvent.click(within(targets()).getByRole('button', { name: /공정률/ }));
    await userEvent.click(within(targets()).getByRole('button', { name: /CPM 네트워크/ }));
    await userEvent.click(chip(2));
    expect(optionCalls()).toBe(1); // 대상·단계를 바꿔도 다시 묻지 않는다
    // windowStore.open 은 이미 열린 창이면 새 params 객체를 넘긴다 → 처음 상태로
    view.rerender(<Export windowId="w1" params={{ ...params }} />);
    await waitFor(() => expect(chip(3)).toHaveAttribute('aria-current', 'step'));
    expect(screen.getByRole('group', { name: '고른 것' })).toHaveTextContent('간트');
    expect(optionCalls()).toBe(2);
    // 닫았다(unmount) 다시 열어도 처음 상태
    view.unmount();
    await renderExport(params);
    await waitFor(() => expect(chip(3)).toHaveAttribute('aria-current', 'step'));
    expect(optionCalls()).toBe(3);
  });

  test('바닥 줄 단추 글은 형식을 따른다', async () => {
    setup(IMPORTED);
    await renderExport({ id: '3', target: 'table', format: 'original' });
    expect(within(screen.getByRole('group', { name: '내보내기 단추' })).getByRole('button', { name: '내려받기 (.xlsx)' })).toBeDisabled();
    fireEvent.click(within(screen.getByRole('group', { name: '형식 바꾸기' })).getByRole('button', { name: '인쇄용 PDF' }));
    expect(within(screen.getByRole('group', { name: '내보내기 단추' })).getByRole('button', { name: '인쇄…' })).toBeDisabled();
  });
});


// 마일스톤 창 Task 10: 여덟째 대상 「마일스톤」(서버 Task 5 — 묶음 「진행·보고」 · 원본 양식·Word 꺼짐)
describe('대상 「마일스톤」', () => {
  test('① 에 대상 카드 여덟 · 「마일스톤」은 진행·보고 · 원본 양식 카드에 까닭', async () => {
    setup();
    await renderExport({ id: '3', step: '1' });
    expect(within(targets()).getAllByRole('button')).toHaveLength(8);
    const group = within(targets()).getByRole('region', { name: '진행·보고' });
    expect(within(group).getAllByRole('button').map((b) => b.querySelector('b')?.textContent)).toEqual(['공정률', '보고서', '마일스톤']);
    await userEvent.click(within(group).getByRole('button', { name: /마일스톤/ }));
    expect(formatCard(/^원본 양식/)).toBeDisabled();
    expect(formatCard(/^원본 양식/)).toHaveTextContent(WHY.milestonesOnly);
    expect(formatCard(/^Word/)).toHaveTextContent(WHY.milestonesOnly);
    expect(formatCard(/^엑셀/)).toBeEnabled();
  });

  test('② 인쇄용 PDF 의 넣을 것 셋(기본 켬)과 A4', async () => {
    setup();
    await renderExport({ id: '3', target: 'milestones', format: 'pdf', step: '1' });
    await userEvent.click(chip(2));
    expect(within(screen.getByRole('group', { name: '용지' })).getByRole('button', { name: 'A4' })).toHaveAttribute('aria-pressed', 'true');
    // Task 3: 옵션 글을 실무 용어로(용어 표 66 · 67)
    for (const name of ['기한 없는 마일스톤(Plan 비교)도 넣기', '완료한 것 넣기', '지연 분석 상자 넣기']) expect(screen.getByRole('checkbox', { name })).toBeChecked();
    await userEvent.click(screen.getByRole('checkbox', { name: '지연 분석 상자 넣기' }));
    expect(screen.getByRole('checkbox', { name: '지연 분석 상자 넣기' })).not.toBeChecked();
  });

  test('창에서 열면 ③ 쪽 미리보기에 마일스톤 쪽', async () => {
    setup(undefined, { '/api/schedules/3/milestones': () => json(200, M) });
    await renderExport({ id: '3', target: 'milestones', format: 'pdf', from: '마일스톤' });
    expect(chip(3)).toHaveAttribute('aria-current', 'step');
    await waitFor(() => expect(document.querySelector('.xp-pv-main .xp-page')).toHaveTextContent('시험 일정 — 마일스톤 추적'));
    expect(screen.getByRole('group', { name: '고른 것' })).toHaveTextContent('마일스톤');
  });
});
