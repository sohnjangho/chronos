import { fireEvent, render, screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { useCurrentSchedule } from '../../../os/currentSchedule';
import { json } from '../../../test-helpers';
import Export from '../Export';
import { fetchMock, pdfState, setup } from '../testKit';
import { PageFrame } from './PageFrame';
import { pageBox, STOP_TEXT } from './paginate';
import { PdfPreview, type PageSet } from './PdfPreview';

const box = pageBox('A3', true, 10, true);
let renders: number[] = [];
const setOf = (total: number, extra: Partial<PageSet> = {}): PageSet => ({
  total,
  box,
  render: (n, printedAt) => {
    renders.push(n);
    return (
      <PageFrame box={box} meta={{ title: '5층 사무동 신축 — 간트', sub: '', n, total, printedAt }} mono={false} headFoot>
        {`쪽 본문 ${n}`}
      </PageFrame>
    );
  },
  ...extra,
});
const SRC = { kind: 'schedule', id: 3 } as const;
const foot = () => screen.getByRole('group', { name: '내보내기 단추' });
const printBtn = () => within(foot()).getByRole('button', { name: '인쇄…' });

let printSpy: ReturnType<typeof vi.fn>;
beforeEach(() => {
  renders = [];
  printSpy = vi.fn();
  setup();
  vi.stubGlobal('print', printSpy);
});
afterEach(() => {
  window.dispatchEvent(new Event('afterprint'));
  vi.unstubAllGlobals();
  useCurrentSchedule.setState({ current: null });
});

describe('쪽 미리보기', () => {
  it('쪽 수와 안내 글이 아래 줄에 보인다', async () => {
    render(<PdfPreview set={setOf(3)} state={pdfState()} src={SRC} label="간트" onBack={() => {}} />);
    expect(foot()).toHaveTextContent('대상 간트 · A3 가로 3쪽');
    expect(foot()).toHaveTextContent('[인쇄] → 브라우저 인쇄 창 → 「PDF로 저장」');
    expect(printBtn()).toBeEnabled();
    // 쪽 넘기기: 1 / 3쪽 → 다음 쪽 → 2 / 3쪽
    const nav = screen.getByRole('group', { name: '쪽 넘기기' });
    expect(nav).toHaveTextContent('1 / 3쪽');
    expect(within(nav).getByRole('button', { name: '‹ 이전 쪽' })).toBeDisabled();
    await userEvent.click(within(nav).getByRole('button', { name: '다음 쪽 ›' }));
    expect(nav).toHaveTextContent('2 / 3쪽');
    expect(document.querySelector('.xp-pv-main .xp-page')).toHaveTextContent('쪽 본문 2');
  });

  it('200쪽을 넘으면 안내를 보이고 [인쇄]가 꺼진다', () => {
    const { unmount } = render(<PdfPreview set={setOf(0, { tooMany: 240 })} state={pdfState()} src={SRC} label="간트" onBack={() => {}} />);
    expect(screen.getByRole('status', { name: '미리보기' })).toHaveTextContent('240쪽이 됩니다 — 범위를 줄이거나 한 장 폭에 맞춤을 켜세요');
    expect(printBtn()).toBeDisabled();
    expect(document.querySelector('.xp-page')).toBeNull();
    unmount();
    // 그릴 수 없음(좁음): 그 글을 보이고 잘린 쪽을 그리지 않는다
    render(<PdfPreview set={setOf(0, { cannot: 'narrow' })} state={pdfState()} src={SRC} label="간트" onBack={() => {}} />);
    expect(screen.getByRole('status', { name: '미리보기' })).toHaveTextContent(STOP_TEXT.narrow);
    expect(printBtn()).toBeDisabled();
    expect(renders).toEqual([]);
  });

  it('쪽 그림은 보이는 것만 그린다', () => {
    const { container } = render(<PdfPreview set={setOf(120)} state={pdfState()} src={SRC} label="간트" onBack={() => {}} />);
    const drawn = container.querySelectorAll('.xp-thumb-page');
    expect(drawn.length).toBeGreaterThan(0);
    expect(drawn.length).toBeLessThanOrEqual(10);
    expect(container.querySelectorAll('.xp-thumb')).toHaveLength(120); // 자리는 모두(스크롤 길이), 그림은 보이는 것만
    expect(new Set(renders).size).toBeLessThanOrEqual(11);
  });

  it('[인쇄]를 누르면 printed 를 알린다', async () => {
    fetchMock.mockImplementation(async (input) => (String(input).endsWith('/printed') ? new Response(null, { status: 204 }) : json(404, {})));
    render(<PdfPreview set={setOf(2)} state={pdfState()} src={SRC} label="간트" onBack={() => {}} />);
    fireEvent.click(printBtn());
    expect(printSpy).toHaveBeenCalledTimes(1);
    const call = fetchMock.mock.calls.find(([u]) => u === '/api/schedules/3/export/printed')!;
    expect(call[1]?.method).toBe('POST');
    expect(JSON.parse(String(call[1]?.body))).toEqual({ target: 'gantt', format: 'pdf' });
  });

  it('용지를 바꾸면 쪽 수가 다시 계산된다', async () => {
    render(<Export windowId="w1" params={{ id: '3', target: 'gantt', format: 'pdf' }} />);
    await waitFor(() => expect(foot()).toHaveTextContent(/대상 간트 · A3 가로 \d+쪽/));
    const a3 = Number(/A3 가로 (\d+)쪽/.exec(foot().textContent!)![1]);
    await userEvent.click(within(screen.getByRole('group', { name: '용지' })).getByRole('button', { name: 'A4' }));
    await waitFor(() => expect(foot()).toHaveTextContent(/대상 간트 · A4 가로 \d+쪽/));
    const a4 = Number(/A4 가로 (\d+)쪽/.exec(foot().textContent!)![1]);
    expect(a4).toBeGreaterThan(a3);
    expect(screen.getByRole('group', { name: '쪽 넘기기' })).toHaveTextContent(`1 / ${a4}쪽`);
  });

  // 고침 1회차(지시 4): 출력 일시는 [인쇄] 를 누른 때 — 미리보기와 인쇄용 판이 같은 값
  it('출력 일시는 [인쇄] 를 누른 때로 바뀐다', () => {
    vi.useFakeTimers({ toFake: ['Date'] });
    try {
      vi.setSystemTime(new Date(2027, 6, 16, 9, 0));
      render(<PdfPreview set={setOf(2)} state={pdfState()} src={SRC} label="간트" onBack={() => {}} />);
      const shownFoot = () => document.querySelector('.xp-pv-main .xp-page-foot')!.textContent;
      expect(shownFoot()).toBe('ChronOS · 쪽 1 / 2 · 출력 2027-07-16 09:00');
      let printed = '';
      printSpy.mockImplementation(() => (printed = document.querySelector('#xp-print .xp-page-foot')!.textContent!));
      vi.setSystemTime(new Date(2027, 6, 16, 10, 25));
      fireEvent.click(printBtn());
      expect(printed).toBe('ChronOS · 쪽 1 / 2 · 출력 2027-07-16 10:25');
      expect(shownFoot()).toBe('ChronOS · 쪽 1 / 2 · 출력 2027-07-16 10:25');
    } finally {
      vi.useRealTimers();
    }
  });
});
