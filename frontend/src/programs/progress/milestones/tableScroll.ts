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
