// 「제안」 띠(가져온 초안의 선후 관계·빠진 작업 제안). 자료는 가상(5층 사무동 신축 · 가상건설).
import { act, render, screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { afterEach, describe, expect, it, vi } from 'vitest';
import { json } from '../../test-helpers';
import DraftReview from './DraftReview';
import type { ActivityProposal, Proposals, RelationProposal, Review } from './reviewApi';
import { importedReview, puts, replyToPut, setup } from './testKit';

const PARAMS = { id: '7', session: '3' };
const P = importedReview.proposals!;

async function renderReview(over: Partial<Review> = {}) {
  setup({ ...importedReview, ...over });
  const view = render(<DraftReview windowId="w1" params={PARAMS} />);
  await screen.findByRole('list', { name: '작업 목록' });
  return view;
}

const strip = () => screen.getByRole('region', { name: '제안' });
const expand = () => userEvent.click(within(strip()).getByRole('button', { name: '펼치기' }));
const inStrip = (name: string) => within(strip()).getByRole('checkbox', { name });
const withProposals = (p: Partial<Proposals>): Partial<Review> => ({ proposals: { ...P, ...p } });
const P2 = (over: Partial<ActivityProposal>): Partial<Review> => withProposals({ activities: [P.activities[0], { ...P.activities[1], ...over }] });

const realScroll = Element.prototype.scrollIntoView;

afterEach(() => {
  Element.prototype.scrollIntoView = realScroll;
  vi.useRealTimers();
  vi.unstubAllGlobals();
});

describe('지시서 시험', () => {
  it('접힌 띠에 수가 보인다', async () => {
    await renderReview();
    // 켜짐은 저장에 실제로 들어갈 것만 센다: r3 은 켜져 있어도 뺀 작업에 닿아 쓸 수 없다(승인 줄의 수와 같게)
    expect(strip()).toHaveTextContent('선후 관계 제안 3개(켜짐 1) · 빠진 작업 제안 2개(켜짐 1)');
    expect(strip()).not.toHaveTextContent('버린 제안');
    expect(within(strip()).getByRole('button', { name: '펼치기' })).toHaveAttribute('aria-expanded', 'false');
    expect(within(strip()).queryAllByRole('checkbox')).toHaveLength(0); // 접혀 있으면 줄이 없다
  });

  it('버린 제안이 있으면 그 수도 보인다', async () => {
    await renderReview(withProposals({ discarded: 4 }));
    expect(strip()).toHaveTextContent('선후 관계 제안 3개(켜짐 1) · 빠진 작업 제안 2개(켜짐 1) · 맞지 않아 버린 제안 4개');
  });

  it('생성 초안에는 띠가 없다', async () => {
    const view = await renderReview({ imported: false, proposals: null, links: [] });
    expect(screen.queryByRole('region', { name: '제안' })).toBeNull();
    expect(screen.queryByText(/선후 관계 제안/)).toBeNull();
    view.unmount();
    await renderReview(withProposals({ relations: [], activities: [], discarded: 0 }));
    expect(screen.queryByRole('region', { name: '제안' })).toBeNull();
  });

  it('관계 체크를 끄면 PUT 에 relations_off', async () => {
    await renderReview();
    await expand();
    const box = inStrip('기초 타설 → 지상 1층 골조 FS +0');
    expect(box).toBeChecked();
    await userEvent.click(box);
    await waitFor(() => expect(puts()).toEqual([{ ...importedReview.edits, relations_off: ['r2', 'r1'] }]));
  });

  it('꺼진 관계 체크를 켜면 relations_off 에서 빠진다', async () => {
    await renderReview();
    await expand();
    const box = inStrip('지상 1층 골조 → 창호 설치 FS +0');
    expect(box).not.toBeChecked();
    await userEvent.click(box);
    await waitFor(() => expect(puts()).toEqual([{ ...importedReview.edits, relations_off: [] }]));
  });

  it('작업 체크를 켜면 PUT 에 activities_on', async () => {
    await renderReview();
    await expand();
    await userEvent.click(inStrip('소방 완비 검사 (3일, 지상 1층 골조 뒤)'));
    await waitFor(() => expect(puts()).toEqual([{ ...importedReview.edits, activities_on: ['P1', 'P2'] }]));
  });

  it('켠 작업 체크를 끄면 activities_on 에서 빠진다', async () => {
    await renderReview();
    await expand();
    await userEvent.click(inStrip('사용승인 검사 (5일, 창호 설치 뒤)'));
    await waitFor(() => expect(puts()).toEqual([{ ...importedReview.edits, activities_on: [] }]));
  });

  it('[모두 끄기]는 관계를 모두 끈다 — 지금 쓸 수 없는 것도(뺀 작업을 되살렸을 때 켜진 채 돌아오지 않게)', async () => {
    await renderReview();
    await expand();
    await userEvent.click(within(strip()).getByRole('button', { name: '모두 끄기' }));
    // r2 는 이미 꺼짐 · r1 과 쓸 수 없는 r3 도 끈다
    await waitFor(() => expect(puts()).toEqual([{ ...importedReview.edits, relations_off: ['r2', 'r1', 'r3'] }]));
  });

  it('[모두 켜기]는 관계를 모두 켠다 — 지금 쓸 수 없는 것도', async () => {
    const r3off = { ...P.relations[2], on: false };
    await renderReview({ ...withProposals({ relations: [P.relations[0], P.relations[1], r3off] }), edits: { ...importedReview.edits, relations_off: ['r2', 'r3'] } });
    await expand();
    await userEvent.click(within(strip()).getByRole('button', { name: '모두 켜기' }));
    await waitFor(() => expect(puts()).toEqual([{ ...importedReview.edits, relations_off: [] }]));
  });

  it('[모두 끄기]의 PUT 이 끝나면 그 단추로 초점이 돌아온다', async () => {
    let release: (r: Response) => void = () => {};
    await renderReview();
    replyToPut(() => new Promise<Response>((ok) => (release = ok)) as unknown as Response);
    await expand();
    const off = within(strip()).getByRole('button', { name: '모두 끄기' });
    await userEvent.click(off);
    expect(off).toBeDisabled();
    act(() => off.blur()); // 브라우저는 꺼진 단추의 초점을 뺀다
    release(json(200, { ...importedReview, edits: { ...importedReview.edits, relations_off: ['r2', 'r1', 'r3'] } }));
    await waitFor(() => expect(within(strip()).getByRole('button', { name: '모두 끄기' })).toHaveFocus());
  });

  it('쓸 수 없는 관계는 체크가 꺼져 있고 켜진 것으로 보이지 않는다', async () => {
    await renderReview();
    await expand();
    const box = inStrip('창호 설치 → 내부 마감 FS +0');
    expect(box).toBeDisabled();
    expect(box).not.toBeChecked(); // on 이어도 저장에 들어가지 않는다
    expect(box.closest('label')).toHaveAttribute('title', '뺀 작업에 이어진 제안입니다');
    expect(inStrip('기초 타설 → 지상 1층 골조 FS +0')).toBeEnabled();
  });

  it('꺼진 작업 줄에 「켜면 완료 +5일」', async () => {
    const view = await renderReview(P2({ effect: 5 }));
    await expand();
    expect(strip()).toHaveTextContent('켜면 완료 +5일');
    view.unmount();
    await renderReview(P2({ effect: 0 }));
    await expand();
    expect(strip()).toHaveTextContent('켜면 완료 그대로');
  });

  it('켤 수 없는 작업 제안(effect null)은 체크가 꺼지고 고리 title', async () => {
    await renderReview(P2({ effect: null }));
    await expand();
    const box = inStrip('소방 완비 검사 (3일, 지상 1층 골조 뒤)');
    expect(box).toBeDisabled();
    expect(box.closest('label')).toHaveAttribute('title', '이 작업을 넣으면 선후 관계가 고리를 이룹니다');
    expect(strip()).not.toHaveTextContent('켜면 완료');
    expect(inStrip('사용승인 검사 (5일, 창호 설치 뒤)')).toBeEnabled(); // 켜진 것은 effect 가 null 이어도 끌 수 있다
  });

  it('20줄을 넘으면 찾기 칸이 생기고 거른다', async () => {
    const many: RelationProposal[] = Array.from({ length: 19 }, (_, i) => ({ ...P.relations[0], id: `x${i}`, reason: `층 순서 ${i}` }));
    const view = await renderReview(withProposals({ relations: many.slice(0, 18) })); // 18 + 2 = 20 줄
    await expand();
    expect(within(strip()).queryByRole('searchbox')).toBeNull();
    view.unmount();
    await renderReview(withProposals({ relations: [...many, { ...P.relations[1], reason: '창호는 골조 뒤' }] })); // 20 + 2 = 22 줄
    await expand();
    await userEvent.type(within(strip()).getByRole('searchbox', { name: '제안 찾기' }), '창호');
    // 이름(창호 설치)이나 까닭(창호는 골조 뒤)에 맞는 줄만
    expect(within(strip()).getAllByRole('checkbox').map((b) => b.getAttribute('aria-label'))).toEqual(['지상 1층 골조 → 창호 설치 FS +0']);
    await userEvent.clear(within(strip()).getByRole('searchbox', { name: '제안 찾기' }));
    await userEvent.type(within(strip()).getByRole('searchbox', { name: '제안 찾기' }), '법정');
    expect(within(strip()).getAllByRole('checkbox').map((b) => b.getAttribute('aria-label'))).toEqual(['사용승인 검사 (5일, 창호 설치 뒤)']);
  });

  it('줄을 누르면 목록이 그 작업으로 간다', async () => {
    const scroll = vi.fn();
    Element.prototype.scrollIntoView = scroll;
    await renderReview();
    await userEvent.click(screen.getByRole('button', { name: /^2 마감/ })); // 「마감」 묶음을 접는다
    await userEvent.type(screen.getByRole('searchbox', { name: '작업 찾기' }), '기초');
    await userEvent.click(screen.getByRole('checkbox', { name: '고친 것만' }));
    expect(document.querySelector('.dr-row[data-id="A3"]')).toBeNull();
    await expand();
    vi.useFakeTimers({ shouldAdvanceTime: true });
    await userEvent.click(within(strip()).getByRole('button', { name: /^지상 1층 골조 → 창호 설치/ }));
    const row = document.querySelector('.dr-row[data-id="A3"]')!;
    expect(row).toHaveClass('is-focus');
    expect(screen.getByRole('searchbox', { name: '작업 찾기' })).toHaveValue('');
    expect(screen.getByRole('checkbox', { name: '고친 것만' })).not.toBeChecked();
    expect(screen.getByRole('button', { name: /^2 마감/ })).toHaveAttribute('aria-expanded', 'true');
    expect(scroll.mock.contexts).toContain(row);
    expect(puts()).toEqual([]); // 줄 누르기는 고침이 아니다
    act(() => vi.advanceTimersByTime(2000));
    expect(row).not.toHaveClass('is-focus');
  });

  it('승인 대기 초안은 체크가 모두 꺼져 있다', async () => {
    await renderReview({ status: 'waiting' });
    await expand();
    for (const box of within(strip()).getAllByRole('checkbox')) expect(box).toBeDisabled();
    expect(within(strip()).getByRole('button', { name: '모두 켜기' })).toBeDisabled();
    expect(within(strip()).getByRole('button', { name: '모두 끄기' })).toBeDisabled();
    expect(within(strip()).getByRole('button', { name: '접기' })).toBeEnabled(); // 펼치고 접기는 된다
  });
});

describe('더 시험', () => {
  it('보내는 동안에는 다른 제안을 고칠 수 없다(옛 응답이 새 고침을 덮지 않게)', async () => {
    let release: (r: Response) => void = () => {};
    await renderReview();
    replyToPut(() => new Promise<Response>((ok) => (release = ok)) as unknown as Response);
    await expand();
    await userEvent.click(inStrip('기초 타설 → 지상 1층 골조 FS +0'));
    expect(inStrip('지상 1층 골조 → 창호 설치 FS +0')).toBeDisabled();
    await userEvent.click(inStrip('지상 1층 골조 → 창호 설치 FS +0'));
    expect(puts()).toHaveLength(1);
    release(json(200, { ...importedReview, edits: { ...importedReview.edits, relations_off: ['r2', 'r1'] } }));
    await waitFor(() => expect(inStrip('지상 1층 골조 → 창호 설치 FS +0')).toBeEnabled());
  });

  it('이름·까닭은 글로만 보이고 넘치면 title', async () => {
    const html = '<b>굵게</b> <a href="x">링크</a>';
    await renderReview(withProposals({ relations: [{ ...P.relations[0], pred_name: html, reason: html }] }));
    await expand();
    expect(within(strip()).queryByRole('link')).toBeNull();
    expect(strip().querySelector('b')).toBeNull();
    expect(within(strip()).getByTitle(`${html} → 지상 1층 골조`)).toHaveTextContent(`${html} → 지상 1층 골조`);
    expect(within(strip()).getByTitle(`까닭: ${html}`)).toHaveTextContent(`까닭: ${html}`);
  });
});

describe('고침 1회차', () => {
  it('꺼진 작업 제안 줄을 누르면 기댄 작업(anchor_id) 줄로 간다', async () => {
    Element.prototype.scrollIntoView = vi.fn();
    await renderReview();
    await userEvent.click(screen.getByRole('button', { name: /^1 골조/ })); // 「골조」 묶음(P2 가 기댄 A2)을 접는다
    await expand();
    await userEvent.click(within(strip()).getByRole('button', { name: /^소방 완비 검사 \(3일, 지상 1층 골조 뒤\)/ }));
    expect(document.querySelector('.dr-row[data-id="A2"]')).toHaveClass('is-focus');
    expect(puts()).toEqual([]);
  });

  it('PUT 이 끝나면 방금 누른 띠의 체크로 초점이 돌아온다', async () => {
    let release: (r: Response) => void = () => {};
    await renderReview();
    replyToPut(() => new Promise<Response>((ok) => (release = ok)) as unknown as Response);
    await expand();
    const box = inStrip('기초 타설 → 지상 1층 골조 FS +0');
    await userEvent.click(box);
    expect(box).toBeDisabled();
    act(() => box.blur()); // 브라우저는 꺼진 칸의 초점을 뺀다
    expect(box).not.toHaveFocus();
    release(json(200, { ...importedReview, edits: { ...importedReview.edits, relations_off: ['r2', 'r1'] } }));
    await waitFor(() => expect(inStrip('기초 타설 → 지상 1층 골조 FS +0')).toHaveFocus());
  });

  it('찾기로 거르면 [보이는 것 모두 끄기]는 보이는 관계에만', async () => {
    const many: RelationProposal[] = Array.from({ length: 20 }, (_, i) => ({ ...P.relations[0], id: `x${i}`, reason: `층 순서 ${i}` }));
    const edits = { ...importedReview.edits, relations_off: [] };
    await renderReview({ ...withProposals({ relations: [...many, { ...P.relations[1], on: true, reason: '창호는 골조 뒤' }] }), edits });
    await expand();
    expect(within(strip()).getByRole('button', { name: '모두 끄기' })).toBeEnabled();
    await userEvent.type(within(strip()).getByRole('searchbox', { name: '제안 찾기' }), '창호');
    expect(within(strip()).queryByRole('button', { name: '모두 끄기' })).toBeNull();
    expect(within(strip()).getByRole('button', { name: '보이는 것 모두 켜기' })).toBeEnabled();
    await userEvent.click(within(strip()).getByRole('button', { name: '보이는 것 모두 끄기' }));
    await waitFor(() => expect(puts()).toEqual([{ ...edits, relations_off: ['r2'] }])); // 보이는 r2 만(거른 x0~x19 는 그대로 켜짐)
  });

  it('작업 제안의 영향 칸에도 title', async () => {
    await renderReview(P2({ effect: 5 }));
    await expand();
    expect(within(strip()).getByText('켜면 완료 +5일')).toHaveAttribute('title', '켜면 완료 +5일');
  });
});
