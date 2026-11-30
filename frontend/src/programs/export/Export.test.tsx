import { render, screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { afterEach, describe, expect, test, vi } from 'vitest';
import { useCurrentSchedule } from '../../os/currentSchedule';
import Export from './Export';
import manifest from './index';
import { fetchMock, IMPORTED, REPORTS, setup, titleSpy, WHY } from './testKit';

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
    expect(screen.getByRole('status', { name: '미리보기' })).toHaveTextContent('미리보기 준비 중');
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
