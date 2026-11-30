import { fireEvent, render, screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { afterEach, describe, expect, it, vi } from 'vitest';
import { useCurrentSchedule } from '../../os/currentSchedule';
import { saveBlob } from '../../shared/gantt/exportImage';
import { json } from '../../test-helpers';
import Export from './Export';
import { IMPORTED, fetchMock, originalPreview, otherSheet, previewBodies, setup } from './testKit';

vi.mock('../../shared/gantt/exportImage', () => ({ saveBlob: vi.fn() }));

afterEach(() => {
  vi.unstubAllGlobals();
  vi.mocked(saveBlob).mockClear();
  useCurrentSchedule.setState({ current: null });
});

const PREVIEW = 'POST /api/schedules/3/export/original/preview';
const FILE = 'POST /api/schedules/3/export/original/file';
const PATH = '/api/schedules/3/export/original/preview';
const ROW_H = 22;

async function open(routes: Record<string, unknown>, params: Record<string, string> = { id: '3', target: 'gantt', format: 'original' }) {
  setup(IMPORTED, routes as never);
  render(<Export windowId="w1" params={params} />);
  await screen.findByRole('navigation', { name: '단계' });
}

const table = () => screen.getByRole('table', { name: /^원본 시트/ });
const panel = () => screen.getByRole('complementary', { name: '바뀌는 것' });
const downloadButton = () => within(screen.getByRole('group', { name: '내보내기 단추' })).getByRole('button', { name: /^내려받기/ });
const loaded = () => waitFor(() => expect(downloadButton()).toBeEnabled());
/** 표의 n 행(줄 번호 칸의 글이 n). */
const row = (n: number) => within(table()).getAllByRole('row').find((r) => r.querySelector('th')?.textContent === String(n));
/** n 행의 칸(열 글자 A=1). */
const cellAt = (n: number, col: number) => row(n)!.querySelector(`[data-col="${col}"]`) as HTMLElement;
const bodyOf = (i: number) => previewBodies(PATH)[i];

describe('원본 양식 미리보기(지시서 시험)', () => {
  it('요약 글은 서버가 센 것을 그대로 보인다', async () => {
    await open({ [PREVIEW]: () => json(200, originalPreview()) });
    await loaded();
    expect(screen.getByRole('status', { name: '바뀌는 것 요약' })).toHaveTextContent('날짜·기간 칸 5개 바뀜 · 끝에 덧붙는 작업 2개 · 일정에서 찾지 못한 줄 1개');
    // 아래 줄도 서버의 수(counts)
    const foot = screen.getByRole('group', { name: '내보내기 단추' });
    expect(foot).toHaveTextContent('원본 사본에 5칸 덮어 적기 · 2줄 덧붙임');
    expect(foot).toHaveTextContent('올린 원본 파일은 바뀌지 않음');
    expect(downloadButton()).toHaveTextContent('내려받기 (.xlsx)');
    // 처음 요청: 연결된 시트(null) · 덧붙임 켬 · 지금 일정
    expect(bodyOf(0)).toEqual({ target: 'gantt', options: { use_plan: false, append: true }, sheet: null });
  });

  it('바뀌는 칸에 이전 → 새 값을 보인다', async () => {
    await open({ [PREVIEW]: () => json(200, originalPreview()) });
    await loaded();
    const d8 = cellAt(8, 4);
    expect(d8).toHaveTextContent('2027.03.22 → 2027.03.29');
    expect(d8).toHaveClass('is-change');
    expect(d8.querySelector('s')).toHaveTextContent('2027.03.22');
    // 바뀌지 않는 칸은 그대로
    expect(cellAt(8, 3)).toHaveTextContent('터파기 및 잔토처리');
    expect(cellAt(8, 3)).not.toHaveClass('is-change');
    // 열 글자 머리
    expect(within(table()).getByRole('columnheader', { name: 'D' })).toBeInTheDocument();
  });

  it('수식 칸은 새 값을 적지 않고 「수식 — 엑셀이 다시 계산」', async () => {
    await open({ [PREVIEW]: () => json(200, originalPreview()) });
    await loaded();
    const e9 = cellAt(9, 5);
    expect(e9).toHaveClass('is-formula');
    expect(e9).toHaveTextContent('수식 — 엑셀이 다시 계산');
    expect(e9).toHaveTextContent('2027.03.11'); // 원래 값
    expect(e9).not.toHaveTextContent('→');
    // 나눌 수 없는 기간은 그대로 둠(까닭은 title)
    expect(cellAt(10, 6)).toHaveClass('is-kept');
    expect(cellAt(10, 6)).toHaveAttribute('title', '그대로 둠 — 10일을 주 단위로 나눌 수 없습니다');
  });

  it('덧붙는 줄은 초록, 못 찾은 줄은 빨강과 안내 글', async () => {
    await open({ [PREVIEW]: () => json(200, originalPreview()) });
    await loaded();
    expect(row(29)).toHaveClass('is-append');
    expect(row(30)).toHaveClass('is-append');
    expect(row(29)).toHaveTextContent('지하 외벽 방수·되메우기');
    expect(row(6)).toHaveClass('is-missing');
    expect(row(6)).toHaveTextContent('일정에서 찾지 못함 — 그대로 둠');
    expect(row(7)).not.toHaveClass('is-missing');
    // 범례
    expect(screen.getByRole('list', { name: '범례' })).toHaveTextContent(/바뀌는 칸.*덧붙음.*못 찾음/);
  });

  // 까닭: 검토(고침 1회차) — 수에 단위(「n / m줄」), 짚는 차례는 행 번호 차례(6 → 7 → 8 → 9 → 10 → 204 → 205)
  it('[다음]을 누르면 표가 그 줄로 간다', async () => {
    await open({ [PREVIEW]: () => json(200, originalPreview({ tasks: 200 })) });
    await loaded();
    const nav = within(panel()).getByRole('group', { name: '줄 이동' });
    const next = () => userEvent.click(within(nav).getByRole('button', { name: /다음/ }));
    expect(nav).toHaveTextContent('0 / 7줄');
    await next();
    expect(nav).toHaveTextContent('1 / 7줄');
    expect(row(6)).toHaveClass('is-current');
    await next();
    expect(row(7)).toHaveClass('is-current');
    expect(row(6)).not.toHaveClass('is-current');
    await next();
    expect(cellAt(8, 4)).toHaveClass('is-focus'); // 그 줄의 첫 바뀌는 칸
    // 덧붙는 줄(204행)까지: 표 상자가 그 줄 자리로 내려간다(줄 높이 고정 — 위에 세 줄 남김)
    await next();
    await next();
    await next();
    expect(nav).toHaveTextContent('6 / 7줄');
    const box = table().closest('.xp-og-box') as HTMLElement;
    expect(box.scrollTop).toBe((204 - 1 - 3) * ROW_H);
    fireEvent.scroll(box);
    expect(row(204)).toHaveClass('is-current');
    // 판의 그 항목이 지금 것
    expect(within(panel()).getByRole('button', { name: /^204행/ })).toHaveAttribute('aria-current', 'true');
    // [다음]은 끝에서 처음으로, [이전]은 처음에서 끝으로 돈다
    await next();
    await next();
    expect(nav).toHaveTextContent('1 / 7줄');
    await userEvent.click(within(nav).getByRole('button', { name: /이전/ }));
    expect(nav).toHaveTextContent('7 / 7줄');
  });

  it('판의 묶음은 접고 펼 수 있고 찾기로 줄어든다', async () => {
    await open({ [PREVIEW]: () => json(200, originalPreview()) });
    await loaded();
    const p = panel();
    const toggle = (name: RegExp) => within(p).getByRole('button', { name });
    // 알림은 접힌 채 시작한다
    expect(toggle(/^알림 1줄/)).toHaveAttribute('aria-expanded', 'false');
    expect(within(p).queryByText(/수식 칸의 값은/)).toBeNull();
    await userEvent.click(toggle(/^알림 1줄/));
    expect(within(p).getByText(/수식 칸의 값은/)).toBeInTheDocument();
    // 바뀌는 칸 묶음 접기
    expect(toggle(/^날짜·기간 칸 5개/)).toHaveAttribute('aria-expanded', 'true');
    await userEvent.click(toggle(/^날짜·기간 칸 5개/));
    expect(within(p).queryByRole('button', { name: /^8행/ })).toBeNull();
    await userEvent.click(toggle(/^날짜·기간 칸 5개/));
    expect(within(p).getByRole('button', { name: /^8행/ })).toHaveTextContent('D·E·F');
    // 찾기: 작업 이름 · 줄 번호
    const find = within(p).getByRole('searchbox', { name: '행 번호·작업 이름 찾기' });
    await userEvent.type(find, '잔토');
    expect(within(p).getAllByRole('button', { name: /^\d+행/ }).map((b) => b.getAttribute('aria-label')?.split(' ')[0])).toEqual(['8행']);
    expect(within(p).getByRole('group', { name: '줄 이동' })).toHaveTextContent('0 / 1줄');
    await userEvent.clear(find);
    await userEvent.type(find, '6');
    expect(within(p).getAllByRole('button', { name: /^\d+행/ }).map((b) => b.getAttribute('aria-label')?.split(' ')[0])).toEqual(['6행']);
    await userEvent.clear(find);
    await userEvent.type(find, '없는 작업');
    expect(within(p).getByText('찾는 줄이 없습니다')).toBeInTheDocument();
  });

  // 까닭: 검토(고침 1회차) — 「첫 표시 줄 위 10줄」 어림이 바뀌지 않은 작업 줄(4·5행)을 머리로 남겼다. 머리는 서버의 자료 시작 줄(data_start) 위 줄만.
  it('바뀐 줄만 보기', async () => {
    await open({ [PREVIEW]: () => json(200, originalPreview()) });
    await loaded();
    expect(row(5)).toBeDefined();
    await userEvent.click(within(screen.getByRole('group', { name: '자주 바꾸는 옵션' })).getByRole('checkbox', { name: '바뀐 줄만 보기' }));
    // 머리(자료 시작 4행 위) · 바뀌는 · 덧붙는 · 못 찾은 · 그대로 두는 칸이 있는 줄만 — 숨긴 줄 자리에 「… n줄」
    const shown = within(table()).getAllByRole('row').map((r) => r.querySelector('th')?.textContent).filter((t) => t && /^\d+$/.test(t));
    expect(shown).toEqual(['1', '2', '3', '6', '7', '8', '9', '10', '29', '30']);
    expect(row(4)).toBeUndefined();
    expect(row(11)).toBeUndefined();
    expect(within(table()).getAllByRole('row').filter((r) => r.classList.contains('xp-og-skip')).map((r) => r.textContent)).toEqual(['… 2줄', '… 18줄']);
    // 미리보기는 다시 부르지 않는다(화면만의 옵션)
    await new Promise((r) => setTimeout(r, 400));
    expect(previewBodies(PATH)).toHaveLength(1);
  });

  it('2,000줄 원본도 보이는 줄만 그린다', async () => {
    await open({ [PREVIEW]: () => json(200, originalPreview({ tasks: 2000 })) });
    await loaded();
    const drawn = () => within(table()).getAllByRole('row').filter((r) => r.querySelector('th[scope="row"]')).length;
    expect(drawn()).toBeLessThan(80);
    const box = table().closest('.xp-og-box') as HTMLElement;
    box.scrollTop = 1500 * ROW_H;
    fireEvent.scroll(box);
    expect(row(1501)).toBeDefined();
    expect(row(7)).toBeUndefined();
    expect(drawn()).toBeLessThan(80);
  });

  it('바뀌는 칸이 없으면 그렇게 말한다', async () => {
    await open({ [PREVIEW]: () => json(200, originalPreview({ empty: true })) });
    await loaded();
    const foot = screen.getByRole('group', { name: '내보내기 단추' });
    expect(foot).toHaveTextContent('바뀌는 칸이 없습니다 — 원본과 같은 사본이 내려갑니다');
    expect(downloadButton()).toBeEnabled(); // 단추는 켜 둔다
    expect(within(panel()).getByText('바뀌는 칸이 없습니다')).toBeInTheDocument();
  });

  it('다른 시트 탭을 누르면 그 시트를 부른다', async () => {
    await open({ [PREVIEW]: (init?: RequestInit) => json(200, JSON.parse(String(init!.body)).sheet === '표지' ? otherSheet('표지') : originalPreview()) });
    await loaded();
    const tabs = screen.getByRole('tablist', { name: '시트' });
    expect(within(tabs).getAllByRole('tab').map((t) => t.textContent)).toEqual(['표지', '전체공정', '공종별 집계']);
    expect(within(tabs).getByRole('tab', { name: '전체공정' })).toHaveAttribute('aria-selected', 'true');
    await userEvent.click(within(tabs).getByRole('tab', { name: '표지' }));
    await waitFor(() => expect(within(tabs).getByRole('tab', { name: '표지' })).toHaveAttribute('aria-selected', 'true'));
    await waitFor(() => expect(within(table()).getByText('전체 공정표')).toBeInTheDocument());
    expect(previewBodies(PATH).at(-1)).toMatchObject({ sheet: '표지' });
    // 판은 연결된 시트의 것 그대로 — 항목을 누르면 연결된 시트로 돌아가 그 줄로
    await userEvent.click(within(panel()).getByRole('button', { name: /^8행/ }));
    await waitFor(() => expect(within(tabs).getByRole('tab', { name: '전체공정' })).toHaveAttribute('aria-selected', 'true'));
    await waitFor(() => expect(row(8)).toHaveClass('is-current'));
  });
});

describe('원본 양식 미리보기(넘겨받은 것)', () => {
  it('표 밖의 칸은 판에 「미리보기 표 밖」 — 누르면 표를 옮기지 않고 알린다', async () => {
    const far = { row: 2500, col: 4, field: 'start', kind: 'change' as const, old: '27.09.01', new: '27.09.08', activity_id: '99', name: '먼 작업', note: '' };
    await open({ [PREVIEW]: () => json(200, originalPreview({ extraEdits: [far] })) });
    await loaded();
    const item = within(panel()).getByRole('button', { name: /^2500행/ });
    expect(item).toHaveTextContent('미리보기 표 밖');
    const box = table().closest('.xp-og-box') as HTMLElement;
    box.scrollTop = 44;
    await userEvent.click(item);
    expect(box.scrollTop).toBe(44);
    expect(within(panel()).getByRole('status')).toHaveTextContent('2500행은 미리보기 표 밖에 있습니다 — 파일에는 적힙니다');
  });

  it('병합은 격자에 맞춰 잘라 그린다', async () => {
    await open({ [PREVIEW]: () => json(200, originalPreview({ merges: [[1, 1, 1, 8], [2, 1, 2, 70]] })) });
    await loaded();
    expect(cellAt(1, 1)).toHaveAttribute('colspan', '8');
    expect(cellAt(2, 1)).toHaveAttribute('colspan', '8'); // 70열까지 뻗은 병합 → 8열(격자 폭)
    expect(row(2)!.querySelectorAll('td')).toHaveLength(1);
  });

  it('초안이면 요약 위에 띠 — 알림 묶음에는 다시 넣지 않는다', async () => {
    const draft = originalPreview({ notes: ['초안 · 저장 전 — 확정된 일정이 아닙니다', '숨긴 시트 1개는 미리보기에 보이지 않습니다'] });
    setup(IMPORTED, { 'POST /api/drafts/7/export/original/preview': () => json(200, { ...draft, file_name: '공정표_v2_최종_ChronOS_초안_2027-07-16.xlsx' }) });
    render(<Export windowId="w1" params={{ draft: '7', target: 'draft', format: 'original' }} />);
    await loaded();
    expect(screen.getByRole('note', { name: '초안' })).toHaveTextContent('초안 · 저장 전 — 확정된 일정이 아닙니다');
    expect(within(panel()).getByRole('button', { name: /^알림 1줄/ })).toBeInTheDocument();
    expect(screen.getByRole('group', { name: '내보내기 단추' })).toHaveTextContent('공정표_v2_최종_ChronOS_초안_2027-07-16.xlsx');
    expect(previewBodies('/api/drafts/7/export/original/preview')[0]).toMatchObject({ target: 'draft' });
  });

  it('옵션(덧붙임 · 계획 값)을 바꾸면 묶어서 다시 부른다', async () => {
    await open({ [PREVIEW]: () => json(200, originalPreview()) });
    await loaded();
    const quick = screen.getByRole('group', { name: '자주 바꾸는 옵션' });
    await userEvent.click(within(quick).getByRole('checkbox', { name: '없는 작업 끝에 덧붙임' }));
    await userEvent.click(within(within(quick).getByRole('group', { name: '시작·종료' })).getByRole('button', { name: '계획(Plan)' }));
    await waitFor(() => expect(previewBodies(PATH)).toHaveLength(2));
    expect(bodyOf(1)).toEqual({ target: 'gantt', options: { use_plan: true, append: false }, sheet: null });
  });

  it('내려받기는 본 미리보기의 token 을 싣고, 409 이면 다시 부르고 한 줄로 알린다', async () => {
    await open({ [PREVIEW]: () => json(200, originalPreview()) });
    await loaded();
    fetchMock.mockImplementationOnce(async () => json(409, { code: 'export_stale', message: '미리보기와 내용이 달라졌습니다 — 다시 불러옵니다', detail: null }));
    await userEvent.click(downloadButton());
    expect(await screen.findByRole('alert')).toHaveTextContent('미리보기와 내용이 달라졌습니다 — 다시 불러옵니다. 확인하고 다시 눌러 주세요.');
    const [url, init] = fetchMock.mock.calls.find(([u]) => u === FILE.split(' ')[1])!;
    expect(url).toBe('/api/schedules/3/export/original/file');
    expect(JSON.parse(String(init!.body))).toEqual({ target: 'gantt', options: { use_plan: false, append: true }, sheet: null, token: 'otok-1' });
    await waitFor(() => expect(previewBodies(PATH)).toHaveLength(2));
    expect(saveBlob).not.toHaveBeenCalled();
    // 다시 누르면 받는다
    await loaded();
    const name = '공정표_v2_최종_ChronOS_2027-07-16.xlsx';
    fetchMock.mockImplementationOnce(async () => new Response(new Uint8Array([80, 75, 3, 4]), { status: 200, headers: { 'Content-Disposition': `attachment; filename*=UTF-8''${encodeURIComponent(name)}` } }));
    await userEvent.click(downloadButton());
    await waitFor(() => expect(saveBlob).toHaveBeenCalledWith(expect.any(Blob), name));
  });

  it('미리보기를 낼 수 없으면(형식이 꺼짐) 미리보기 자리에 그 까닭', async () => {
    await open({ [PREVIEW]: () => json(409, { code: 'export_unavailable', message: '원본 파일이 자료함에서 완전히 지워져 덮어 적을 수 없습니다', detail: null }) });
    await waitFor(() => expect(screen.getByRole('alert')).toHaveTextContent('원본 파일이 자료함에서 완전히 지워져 덮어 적을 수 없습니다'));
    expect(downloadButton()).toBeDisabled();
  });

  it('옵션을 바꾼 뒤 다시 부르기가 실패하면 낡은 요약·판·수를 남기지 않는다', async () => {
    let fail = false;
    await open({ [PREVIEW]: () => (fail ? json(500, { code: 'x', message: '서버 오류입니다.', detail: null }) : json(200, originalPreview())) });
    await loaded();
    fail = true;
    await userEvent.click(within(screen.getByRole('group', { name: '자주 바꾸는 옵션' })).getByRole('checkbox', { name: '없는 작업 끝에 덧붙임' }));
    await waitFor(() => expect(screen.getByRole('alert')).toHaveTextContent('서버 오류입니다.'));
    expect(screen.queryByRole('status', { name: '바뀌는 것 요약' })).toBeNull();
    expect(screen.queryByRole('complementary', { name: '바뀌는 것' })).toBeNull();
    expect(screen.getByRole('group', { name: '내보내기 단추' })).not.toHaveTextContent('덮어 적기');
    expect(downloadButton()).toBeDisabled();
    // [다시 불러오기] 가 되면 돌아온다
    fail = false;
    await userEvent.click(screen.getByRole('button', { name: '다시 불러오기' }));
    await loaded();
    expect(screen.getByRole('status', { name: '바뀌는 것 요약' })).toBeInTheDocument();
  });

  it('덧붙이지 못한 작업이 있으면 요약 옆에 그 수(목록으로 정한다)', async () => {
    await open({ [PREVIEW]: () => json(200, originalPreview({ notAppended: [{ activity_id: 'N9', name: '준공 청소' }] })) });
    await loaded();
    expect(screen.getByRole('status', { name: '바뀌는 것 요약' })).toHaveTextContent('덧붙이지 못한 작업 1개');
    expect(within(panel()).getByRole('button', { name: '준공 청소 — 덧붙이지 못함' })).toBeInTheDocument();
  });

  it('칸의 글은 글로만 그린다', async () => {
    const p = originalPreview();
    p.rows[5].cells[2] = '<b>굵게</b>';
    await open({ [PREVIEW]: () => json(200, p) });
    await loaded();
    expect(within(table()).getByText('<b>굵게</b>')).toBeInTheDocument();
    expect(table().querySelector('td b:not(.xp-og-new)')).toBeNull();
  });
});
