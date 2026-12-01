import { cleanup, render, screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { afterEach, describe, expect, it, vi } from 'vitest';
import { useCurrentSchedule } from '../../os/currentSchedule';
import { saveBlob } from '../../shared/gantt/exportImage';
import { json } from '../../test-helpers';
import { fileNameOf } from './download';
import Export from './Export';
import { fetchMock, ganttBook, previewBodies, setup } from './testKit';

// 파일 저장(a[download] 누르기)만 바꿔 끼운다 — 무엇을 어떤 이름으로 저장하는지 본다.
vi.mock('../../shared/gantt/exportImage', () => ({ saveBlob: vi.fn() }));

afterEach(() => {
  vi.unstubAllGlobals();
  vi.mocked(saveBlob).mockClear();
  useCurrentSchedule.setState({ current: null });
});

const PREVIEW = 'POST /api/schedules/3/export/book/preview';
const FILE = 'POST /api/schedules/3/export/book/file';
const XLSX_NAME = '○○ 근린생활시설 신축공사_v5_간트_2027-07-16.xlsx';
const xlsx = (name = XLSX_NAME) =>
  new Response(new Uint8Array([80, 75, 3, 4]), { status: 200, headers: { 'Content-Disposition': `attachment; filename*=UTF-8''${encodeURIComponent(name)}` } });

async function open(params: Record<string, string> = { id: '3', target: 'gantt', format: 'xlsx' }) {
  render(<Export windowId="w1" params={params} />);
  await screen.findByRole('navigation', { name: '단계' });
}

const sheet = () => screen.getByRole('table', { name: /^시트/ });
const downloadButton = () => within(screen.getByRole('group', { name: '내보내기 단추' })).getByRole('button', { name: '내려받기 (.xlsx)' });
const loaded = () => waitFor(() => expect(downloadButton()).toBeEnabled());

/** 손으로 풀어 주는 응답(늦게 오는 답). */
function deferred() {
  let resolve!: (r: Response) => void;
  const promise = new Promise<Response>((r) => (resolve = r));
  return { promise, resolve };
}

describe('엑셀 미리보기(지시서 시험)', () => {
  it('시트 탭과 칸의 칠·굵기를 그린다', async () => {
    setup(undefined, { [PREVIEW]: () => json(200, ganttBook()) });
    await open();
    await loaded();
    const tabs = screen.getByRole('tablist', { name: '시트' });
    expect(within(tabs).getAllByRole('tab').map((t) => t.textContent)).toEqual(['일정', '선후 관계', '요약']);
    expect(within(tabs).getByRole('tab', { name: '일정' })).toHaveAttribute('aria-selected', 'true');
    // 머리줄: 칠 DCE3EE · 굵게
    const wbs = within(sheet()).getByRole('columnheader', { name: 'WBS' });
    expect(wbs).toHaveStyle({ backgroundColor: '#DCE3EE', fontWeight: '700' });
    // 작업 줄: 크리티컬 막대 칸은 빨강 칠, 칠이 없는 칸은 칠 없음
    const row = within(sheet()).getByRole('row', { name: /착공·가설 울타리/ });
    const cells = within(row).getAllByRole('cell');
    expect(cells[3]).toHaveStyle({ backgroundColor: '#E5484D' });
    expect(cells[4].style.backgroundColor).toBe('');
    expect(cells[2]).not.toHaveStyle({ fontWeight: '700' });
    // 칸의 글은 글로만(HTML 로 넣지 않는다)
    expect(within(sheet()).getByText('<b>작업 2</b>')).toBeInTheDocument();
    expect(sheet().querySelector('td b')).toBeNull();
    // 다른 시트 탭
    await userEvent.click(within(tabs).getByRole('tab', { name: '선후 관계' }));
    expect(within(sheet()).getByRole('columnheader', { name: '후행' })).toBeInTheDocument();
    expect(within(sheet()).getByText('A1020')).toBeInTheDocument();
  });

  it('줄이 더 있으면 「외 n줄」을 말한다', async () => {
    setup(undefined, { [PREVIEW]: () => json(200, ganttBook({ body: 48, total: 81 })) });
    await open();
    await loaded();
    expect(screen.getByText('앞 50줄까지 보임 — 외 31줄')).toBeInTheDocument();
    // 줄이 다 보이는 시트에는 없다
    await userEvent.click(screen.getByRole('tab', { name: '요약' }));
    expect(screen.queryByText(/외 \d+줄/)).toBeNull();
  });

  it('옵션을 바꾸면 미리보기를 다시 부른다', async () => {
    setup(undefined, { [PREVIEW]: () => json(200, ganttBook()) });
    await open();
    await loaded();
    expect(previewBodies()).toHaveLength(1);
    expect(previewBodies()[0]).toMatchObject({ target: 'gantt', options: { bar_unit: 'week', sheets: null } });
    // 잇달아 바꾸면 묶어서 한 번(마지막 값)
    const unit = screen.getByRole('group', { name: '칸 단위' });
    await userEvent.click(within(unit).getByRole('button', { name: '일' }));
    await userEvent.click(within(unit).getByRole('button', { name: '월' }));
    await waitFor(() => expect(previewBodies()).toHaveLength(2));
    expect(previewBodies()[1].options.bar_unit).toBe('month');
    // ② 의 옵션(계획 값 · 파일 이름)도 싣는다
    await userEvent.click(screen.getByRole('button', { name: '② 옵션 바꾸기' }));
    await userEvent.click(within(screen.getByRole('group', { name: '시작·종료' })).getByRole('button', { name: '계획(Plan)' }));
    await waitFor(() => expect(previewBodies()).toHaveLength(3));
    expect(previewBodies()[2].options).toMatchObject({ bar_unit: 'month', use_plan: true, file_name: null });
  });

  it('늦게 온 옛 답은 버린다', async () => {
    const first = deferred();
    const second = deferred();
    const answers = [() => json(200, ganttBook({ token: 'tok-0' })), () => first.promise, () => second.promise];
    setup(undefined, { [PREVIEW]: () => answers.shift()!() });
    await open();
    await loaded();
    const unit = screen.getByRole('group', { name: '칸 단위' });
    await userEvent.click(within(unit).getByRole('button', { name: '월' }));
    await waitFor(() => expect(previewBodies()).toHaveLength(2));
    // 부르는 동안: 앞 미리보기는 흐리게 남고 「불러오는 중」, 내려받기는 꺼짐
    expect(screen.getByRole('status', { name: '미리보기' })).toHaveTextContent('불러오는 중');
    expect(sheet()).toBeInTheDocument();
    expect(downloadButton()).toBeDisabled();
    await userEvent.click(within(unit).getByRole('button', { name: '일' }));
    await waitFor(() => expect(previewBodies()).toHaveLength(3));
    second.resolve(json(200, ganttBook({ token: 'tok-day', sheets: ['요약'] })));
    await waitFor(() => expect(screen.getAllByRole('tab').map((t) => t.textContent)).toEqual(['요약']));
    first.resolve(json(200, ganttBook({ token: 'tok-month' })));
    await new Promise((r) => setTimeout(r, 50));
    expect(screen.getAllByRole('tab').map((t) => t.textContent)).toEqual(['요약']);
    // 내려받기는 마지막 답(일)의 token
    fetchMock.mockImplementationOnce(async () => xlsx());
    await userEvent.click(downloadButton());
    await waitFor(() => expect(saveBlob).toHaveBeenCalled());
    const [, init] = fetchMock.mock.calls.at(-1)!;
    expect(JSON.parse(String(init!.body))).toMatchObject({ token: 'tok-day', options: { bar_unit: 'day' } });
  });

  it('[내려받기]는 본 미리보기의 token 을 보낸다', async () => {
    const files: Record<string, unknown>[] = [];
    setup(undefined, {
      [PREVIEW]: () => json(200, ganttBook({ token: 'tok-1' })),
      [FILE]: (init?: RequestInit) => (files.push(JSON.parse(String(init!.body))), xlsx()),
    });
    await open();
    await loaded();
    await userEvent.click(downloadButton());
    await waitFor(() => expect(saveBlob).toHaveBeenCalledTimes(1));
    expect(files).toEqual([{ ...previewBodies()[0], token: 'tok-1' }]);
    // 파일 이름은 Content-Disposition 의 filename*(UTF-8)에서
    expect(vi.mocked(saveBlob).mock.calls[0][1]).toBe(XLSX_NAME);
    // 인증은 다른 API 와 같이 Bearer 토큰
    const [, init] = fetchMock.mock.calls.find(([u]) => u === '/api/schedules/3/export/book/file')!;
    expect(new Headers(init!.headers).get('Authorization')).toBe('Bearer tok');
    // 아래 줄 요약: 파일 이름 · 시트 수 · 줄 수
    expect(screen.getByRole('group', { name: '내보내기 단추' })).toHaveTextContent(`${XLSX_NAME} · 시트 3 · 줄 9`);
  });

  it('일정이 바뀌어 409 면 받지 않고 미리보기를 다시 부른다', async () => {
    const tokens = ['tok-old', 'tok-new'];
    const sent: string[] = [];
    let stale = true;
    setup(undefined, {
      [PREVIEW]: () => json(200, ganttBook({ token: tokens.shift() ?? 'tok-new' })),
      [FILE]: (init?: RequestInit) => {
        sent.push(JSON.parse(String(init!.body)).token);
        if (stale) return ((stale = false), json(409, { code: 'export_stale', message: '미리보기와 내용이 달라졌습니다 — 다시 불러옵니다.', detail: null }));
        return xlsx();
      },
    });
    await open();
    await loaded();
    await userEvent.click(downloadButton());
    await waitFor(() => expect(previewBodies()).toHaveLength(2));
    expect(saveBlob).not.toHaveBeenCalled();
    expect(await screen.findByRole('alert')).toHaveTextContent('미리보기와 내용이 달라졌습니다 — 다시 불러옵니다. 확인하고 다시 눌러 주세요.');
    // 말없이 다시 받지 않는다 — 다시 눌러야 새 token 으로
    await loaded();
    expect(sent).toEqual(['tok-old']);
    await userEvent.click(downloadButton());
    await waitFor(() => expect(saveBlob).toHaveBeenCalledTimes(1));
    expect(sent).toEqual(['tok-old', 'tok-new']);
  });

  it('알림이 3줄을 넘으면 접힌다', async () => {
    const three = ['막대 칸이 400개를 넘어 주 단위로 바꿨습니다.', '모르는 칸은 뺐습니다: zz', '더 새 초안이 있습니다'];
    const books = [ganttBook({ notes: three }), ganttBook({ notes: [...three, '넷째 알림'] })];
    setup(undefined, { [PREVIEW]: () => json(200, books.shift() ?? ganttBook()) });
    await open();
    await loaded();
    const notes = () => screen.getByRole('group', { name: '알림' });
    for (const n of three) expect(within(notes()).getByText(n)).toBeVisible();
    expect(within(notes()).queryByRole('button')).toBeNull();
    await userEvent.click(within(screen.getByRole('group', { name: '칸 단위' })).getByRole('button', { name: '월' }));
    await waitFor(() => expect(screen.getByText('넷째 알림')).not.toBeVisible());
    for (const n of three) expect(within(notes()).getByText(n)).toBeVisible(); // 3줄까지는 보인다
    await userEvent.click(within(notes()).getByRole('button', { name: '알림 1개 더 보기' }));
    expect(screen.getByText('넷째 알림')).toBeVisible();
  });

  it('초안이면 초안의 길을 부른다', async () => {
    const draftPreview = '/api/drafts/7/export/book/preview';
    setup(undefined, { [`POST ${draftPreview}`]: () => json(200, ganttBook()) });
    await open({ draft: '7', session: '3', target: 'draft', format: 'xlsx' });
    await loaded();
    expect(previewBodies(draftPreview)).toHaveLength(1);
    expect(previewBodies(draftPreview)[0].target).toBe('gantt'); // 초안 길은 target 을 보지 않는다(BookIn 의 값 하나)
    expect(previewBodies()).toHaveLength(0);
  });

  // 최종 검토 뒤 고침: 엑셀 ③ 에도 원본 양식과 같은 자리·모습의 초안 띠(시트 첫 줄의 글만으로는 창 위에 표시가 없었다)
  it('초안이면 ③ 위에 초안 띠, 일정이면 없다', async () => {
    setup(undefined, { 'POST /api/drafts/7/export/book/preview': () => json(200, ganttBook()) });
    await open({ draft: '7', session: '3', target: 'draft', format: 'xlsx' });
    await loaded();
    const band = screen.getByRole('note', { name: '초안' });
    expect(band).toHaveTextContent('초안 · 저장 전 — 확정된 일정이 아닙니다');
    expect(band).toHaveClass('xp-og-draft');
    cleanup();
    setup(undefined, { [PREVIEW]: () => json(200, ganttBook()) });
    await open({ id: '3', target: 'gantt', format: 'xlsx' });
    await loaded();
    expect(screen.queryByRole('note', { name: '초안' })).toBeNull();
  });
});

describe('엑셀 미리보기(더)', () => {
  it('시트 고르기는 미리보기가 준 이 대상의 시트 목록을 쓴다', async () => {
    const book = { ...ganttBook(), all_sheets: ['일정', '선후 관계', '요약', '새 시트'] };
    setup(undefined, { [PREVIEW]: () => json(200, book) });
    await open();
    await loaded();
    const sheets = await screen.findByRole('group', { name: '시트' }); // 받은 목록은 책 다음 그림에서 들어온다
    expect(within(sheets).getAllByRole('checkbox').map((c) => c.parentElement!.textContent)).toEqual(['일정', '선후 관계', '요약', '새 시트']);
    await userEvent.click(within(sheets).getByRole('checkbox', { name: '일정' }));
    await waitFor(() => expect(previewBodies()).toHaveLength(2));
    expect(previewBodies()[1].options.sheets).toEqual(['선후 관계', '요약', '새 시트']);
  });

  it('스케줄표는 여는 인자의 보이는 칸을 보내고, 없으면 서버 기본 칸', async () => {
    setup(undefined, { [PREVIEW]: () => json(200, ganttBook()) });
    await open({ id: '3', target: 'table', format: 'xlsx', columns: '["id","name","es"]' });
    await waitFor(() => expect(previewBodies()).toHaveLength(1));
    expect(previewBodies()[0]).toMatchObject({ target: 'table', options: { columns: ['id', 'name', 'es'] } });
  });

  it('스케줄표를 인자 없이 열면 칸은 서버 기본 · 공정률은 여는 인자의 단위 · 비교는 고른 두 안', async () => {
    setup(undefined, { [PREVIEW]: () => json(200, ganttBook()) });
    const view = render(<Export windowId="w1" params={{ id: '3', target: 'table', format: 'xlsx' }} />);
    await waitFor(() => expect(previewBodies()).toHaveLength(1));
    expect(previewBodies()[0].options.columns).toBeNull();
    view.unmount();
    const p = render(<Export windowId="w1" params={{ id: '3', target: 'progress', format: 'xlsx', unit: 'month' }} />);
    await waitFor(() => expect(previewBodies()).toHaveLength(2));
    expect(previewBodies()[1]).toMatchObject({ target: 'progress', unit: 'month' });
    p.unmount();
    render(<Export windowId="w1" params={{ id: '3', target: 'compare', format: 'xlsx', base: 'current', other: 'v:4' }} />);
    await waitFor(() => expect(previewBodies()).toHaveLength(3));
    expect(previewBodies()[2]).toMatchObject({ target: 'compare', base: 'current', other: 'v:4' });
  });

  it('미리보기를 읽지 못하면 글과 [다시 불러오기], 내려받기는 꺼짐', async () => {
    let fail = true;
    setup(undefined, {
      [PREVIEW]: () => (fail ? ((fail = false), json(422, { code: 'export_sheets', message: '모르는 시트 이름입니다: zz', detail: null })) : json(200, ganttBook())),
    });
    await open();
    expect(await screen.findByText('모르는 시트 이름입니다: zz')).toBeInTheDocument();
    expect(downloadButton()).toBeDisabled();
    await userEvent.click(screen.getByRole('button', { name: '다시 불러오기' }));
    await loaded();
    expect(sheet()).toBeInTheDocument();
  });

  it('파일 이름은 filename* 에서, 없으면 filename, 그도 없으면 기본', () => {
    expect(fileNameOf(`attachment; filename*=UTF-8''${encodeURIComponent('공정 표_v3.xlsx')}`)).toBe('공정 표_v3.xlsx');
    expect(fileNameOf('attachment; filename="a b.xlsx"')).toBe('a b.xlsx');
    expect(fileNameOf(null)).toBe('내보내기.xlsx');
  });
});
