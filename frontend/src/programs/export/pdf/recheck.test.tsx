// 최종 검토 F-I2: 인쇄용 PDF·보고서는 [인쇄](보고서는 [내려받기]도) 때 미리보기의 자료를 다시 읽어 견준다 —
// 창을 연 뒤 일정·초안·보고서가 바뀌었으면 인쇄하지 않고 새 자료로 다시 그린 뒤 엑셀과 같은 글을 보인다. 같으면 인쇄한다.
import { render, screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { useCurrentSchedule } from '../../../os/currentSchedule';
import { M } from '../../../shared/milestones/testKit';
import { json } from '../../../test-helpers';
import { STALE_LINE } from '../BookPreview';
import Export from '../Export';
import { fetchMock, SCHEDULE_VIEW, setup } from '../testKit';

const foot = () => screen.getByRole('group', { name: '내보내기 단추' });
const press = (name: string) => userEvent.click(within(foot()).getByRole('button', { name }));
const printedCalls = (path: string) => fetchMock.mock.calls.filter(([u, i]) => u === path && i?.method === 'POST').length;

let printSpy: ReturnType<typeof vi.fn>;
beforeEach(() => {
  printSpy = vi.fn();
  vi.stubGlobal('print', printSpy);
});
afterEach(() => {
  window.dispatchEvent(new Event('afterprint'));
  vi.unstubAllGlobals();
  useCurrentSchedule.setState({ current: null });
});

/** 처음 읽을 때는 first, 그 뒤로는 next(바뀐 자료)를 주는 길. */
function changing(first: unknown, next: () => unknown) {
  let n = 0;
  return () => json(200, n++ === 0 ? first : next());
}

describe('인쇄 전 다시 확인', () => {
  it('간트: 창을 연 뒤 일정 이름이 바뀌면(버전은 그대로) 인쇄하지 않고 다시 불러온 뒤 안내 — 다시 누르면 인쇄', async () => {
    const renamed = { ...SCHEDULE_VIEW, name: '△△ 새 이름' };
    setup(undefined, {
      '/api/schedules/3': changing(SCHEDULE_VIEW, () => renamed),
      'POST /api/schedules/3/export/printed': () => new Response(null, { status: 204 }),
    });
    render(<Export windowId="w1" params={{ id: '3', target: 'gantt', format: 'pdf' }} />);
    await waitFor(() => expect(document.querySelector('.xp-pv-main .xp-page')).toHaveTextContent('○○ 근린생활시설 신축공사 — 간트'));
    await press('인쇄…');
    expect(await screen.findByRole('alert')).toHaveTextContent(STALE_LINE);
    expect(printSpy).not.toHaveBeenCalled();
    expect(printedCalls('/api/schedules/3/export/printed')).toBe(0);
    await waitFor(() => expect(document.querySelector('.xp-pv-main .xp-page')).toHaveTextContent('△△ 새 이름 — 간트'));
    await press('인쇄…');
    await waitFor(() => expect(printSpy).toHaveBeenCalledTimes(1));
    expect(screen.queryByRole('alert')).toBeNull();
    expect(printedCalls('/api/schedules/3/export/printed')).toBe(1);
  });

  it('간트: 바뀐 것이 없으면 한 번에 인쇄한다', async () => {
    setup(undefined, { 'POST /api/schedules/3/export/printed': () => new Response(null, { status: 204 }) });
    render(<Export windowId="w1" params={{ id: '3', target: 'gantt', format: 'pdf' }} />);
    await waitFor(() => expect(document.querySelector('.xp-pv-main .xp-page')).not.toBeNull());
    await press('인쇄…');
    await waitFor(() => expect(printSpy).toHaveBeenCalledTimes(1));
    expect(screen.queryByRole('alert')).toBeNull();
  });

  it('초안: 검토 고침으로 작업 날짜가 바뀌면 인쇄하지 않는다', async () => {
    const draft = { ...SCHEDULE_VIEW, id: 0, version: 0, name: '초안 #7' };
    const moved = { ...draft, activities: draft.activities.map((a, i) => (i === 0 ? { ...a, es: '2027-03-09' } : a)) };
    setup(undefined, {
      '/api/drafts/7/export/view': changing(draft, () => moved),
      '/api/drafts/7/review': () => json(200, { newer_draft_id: null }),
      'POST /api/drafts/7/export/printed': () => new Response(null, { status: 204 }),
    });
    render(<Export windowId="w1" params={{ draft: '7', target: 'draft', format: 'pdf' }} />);
    await waitFor(() => expect(document.querySelector('.xp-pv-main .xp-page')).not.toBeNull());
    await press('인쇄…');
    expect(await screen.findByRole('alert')).toHaveTextContent(STALE_LINE);
    expect(printSpy).not.toHaveBeenCalled();
  });

  it('스케줄표: 가중치 방식만 바뀌어도(버전 그대로) 인쇄하지 않는다', async () => {
    setup(undefined, { '/api/schedules/3': changing(SCHEDULE_VIEW, () => ({ ...SCHEDULE_VIEW, weight_mode: 'manual' })) });
    render(<Export windowId="w1" params={{ id: '3', target: 'table', format: 'pdf' }} />);
    await waitFor(() => expect(document.querySelector('.xp-pv-main .xp-page')).not.toBeNull());
    await press('인쇄…');
    expect(await screen.findByRole('alert')).toHaveTextContent(STALE_LINE);
    expect(printSpy).not.toHaveBeenCalled();
  });

  // 마일스톤 창 Task 10(Review Focus 4): 미리보기 뒤 마일스톤 응답이 달라지면 인쇄하지 않는다
  it('마일스톤: 미리보기 뒤 /milestones 응답이 달라지면 인쇄하지 않고 다시 그린 뒤 안내', async () => {
    setup(undefined, {
      '/api/schedules/3/milestones': changing(M, () => ({ ...M, summary: { ...M.summary, headline: '남은 기한 마일스톤 2개 모두 기한 내 전망' } })),
      'POST /api/schedules/3/export/printed': () => new Response(null, { status: 204 }),
    });
    render(<Export windowId="w1" params={{ id: '3', target: 'milestones', format: 'pdf' }} />);
    await waitFor(() => expect(document.querySelector('.xp-pv-main .xp-page')).toHaveTextContent('남은 기한 마일스톤 2개 중 1개 기한 내 전망'));
    await press('인쇄…');
    expect(await screen.findByRole('alert')).toHaveTextContent(STALE_LINE);
    expect(printSpy).not.toHaveBeenCalled();
    expect(printedCalls('/api/schedules/3/export/printed')).toBe(0);
    await waitFor(() => expect(document.querySelector('.xp-pv-main .xp-page')).toHaveTextContent('남은 기한 마일스톤 2개 모두 기한 내 전망'));
    // Task 9: 다시 그린 쪽도 같은 11칸 표 — 묶음 머리 둘과 서버의 Plan 대비 글
    const page = document.querySelector<HTMLElement>('.xp-pv-main .xp-page')!;
    expect([...page.querySelectorAll('.xp-tbl th[scope="colgroup"]')].map((h) => h.textContent)).toEqual(['◇ 기한 대비', '─ Plan 대비']);
    expect(page.querySelector('tr[data-id="M1"]')).toHaveTextContent('+3일 지연');
    await press('인쇄…');
    await waitFor(() => expect(printSpy).toHaveBeenCalledTimes(1));
    expect(printedCalls('/api/schedules/3/export/printed')).toBe(1);
  });

  it('보고서: 본문이 바뀌면 인쇄 창을 열지 않고 새 본문을 보인 뒤 안내', async () => {
    const page = (t: string) => () => new Response(`<html><body><h1>${t}</h1></body></html>`, { status: 200, headers: { 'Content-Type': 'text/html' } });
    let n = 0;
    setup(undefined, {
      '/api/schedules/3/reports/12/export?format=html': () => (n++ === 0 ? page('6월 보고')() : page('6월 보고 고침')()),
      'POST /api/schedules/3/export/printed': () => new Response(null, { status: 204 }),
    });
    const open = vi.fn();
    vi.stubGlobal('open', open);
    render(<Export windowId="w1" params={{ id: '3', target: 'report', format: 'pdf', report: '12' }} />);
    const frame = await screen.findByTitle('보고서 본문');
    await waitFor(() => expect(frame.getAttribute('srcdoc')).toContain('6월 보고'));
    await press('인쇄…');
    expect(await screen.findByRole('alert')).toHaveTextContent(STALE_LINE);
    expect(open).not.toHaveBeenCalled();
    expect(printedCalls('/api/schedules/3/export/printed')).toBe(0);
    await waitFor(() => expect(screen.getByTitle('보고서 본문').getAttribute('srcdoc')).toContain('6월 보고 고침'));
  });
});
