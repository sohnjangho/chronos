// 고른 줄을 표 몸통 상자 안에서만 보이게 한다(설계 5-5) — scrollIntoView 는 바깥 상자(보드 · 창)까지 움직일 수 있어 쓰지 않는다.

/**
 * row 가 box 의 보이는 자리(고정 머리 headH 아래 ~ 상자 아랫끝)에 들도록 box.scrollTop 만 옮긴다. 이미 보이면 그대로.
 * 위로 가려졌으면 머리 바로 아래로, 아래로 넘쳤으면 줄 아랫끝을 상자 아랫끝에(줄이 자리보다 높으면 윗끝을 머리 아래에).
 */
export function scrollRowIntoBox(box: HTMLElement, row: HTMLElement, headH: number): void {
  const b = box.getBoundingClientRect();
  const r = row.getBoundingClientRect();
  const top = b.top + box.clientTop + headH;
  const bottom = b.top + box.clientTop + box.clientHeight;
  if (r.top < top) box.scrollTop -= top - r.top;
  else if (r.bottom > bottom) box.scrollTop += Math.min(r.bottom - bottom, r.top - top);
}

/** 440 카드에서 막대 없이 붙들어 두는 상자: 몸통 자신 · 표 자리 · 표 카드(판 안쪽 · 표 몸통 상자는 제 막대로 스크롤한다). */
const PINNED = '.ms-split, .ms-table-card';

/**
 * 440 카드의 몸통(.ms-cards)과 그 안 표 카드는 overflow hidden 이라 막대가 없다 — 그래도 브라우저는 초점 받은 줄을 보이려 그것들을
 * 움직일 수 있다(재검토 m-4). 움직이면 곧 맨 위로 되돌리고, 초점 줄은 표 몸통 상자 안에서만 보이게 한다. 지우는 함수를 돌려준다.
 */
export function pinBody(body: HTMLElement): () => void {
  const onScroll = (e: Event) => {
    const t = e.target;
    if (!(t instanceof HTMLElement) || (t !== body && !t.matches(PINNED)) || t.scrollTop === 0) return;
    t.scrollTop = 0;
    const row = document.activeElement instanceof HTMLElement ? document.activeElement.closest<HTMLElement>('tr[data-row]') : null;
    const box = row?.closest<HTMLElement>('.ms-table-box');
    if (row && box && body.contains(box)) scrollRowIntoBox(box, row, box.querySelector('thead')?.offsetHeight ?? 0);
  };
  body.addEventListener('scroll', onScroll, true); // scroll 은 거품이 없다 — 잡기 단계로 안쪽 상자의 것도 받는다
  return () => body.removeEventListener('scroll', onScroll, true);
}
