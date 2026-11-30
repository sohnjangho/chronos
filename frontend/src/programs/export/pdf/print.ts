// 인쇄: 미리보기와 같은 쪽(같은 컴포넌트·같은 props)을 인쇄용 판(body 바로 아래 #xp-print)에 그려 넣고, 고른 용지·방향의 @page 규칙과
// 인쇄 규칙(#xp-print 만 보이고 .xp-page 마다 쪽을 넘김)을 건 뒤 window.print(). 이 규칙은 인쇄하는 동안만 문서에 있다 — 다른 화면의 브라우저
// 인쇄(⌘P)를 건드리지 않게. 인쇄가 끝나면(afterprint, 오지 않으면 PRINT_TIMEOUT_MS 뒤) 판·규칙을 치우고 테마를 되돌린다.
// 인쇄하는 동안은 밝은 테마로 그린다(쪽은 export.css 에서 늘 밝지만 문서 바탕까지).
import type { ReactNode } from 'react';
import { flushSync } from 'react-dom';
import { createRoot, type Root } from 'react-dom/client';
import { MM, type PageBox } from './paginate';

const BOARD = 'xp-print';
const STYLE = 'xp-print-style';

/** afterprint 가 오지 않는 브라우저를 위한 한도(인쇄 창을 부른 뒤). */
export const PRINT_TIMEOUT_MS = 60_000;

/** 인쇄 동안만 거는 규칙: 화면에서는 판을 숨기고, 인쇄 때는 판만 — 쪽마다 정확히 한 장(@page 크기 = 쪽 크기, 여백 0). */
const PRINT_CSS = `@media screen { #${BOARD} { display: none; } }
@media print {
  html, body { width: auto !important; height: auto !important; min-height: 0 !important; margin: 0 !important; padding: 0 !important; overflow: visible !important; background: none !important; }
  body > :not(#${BOARD}) { display: none !important; }
  #${BOARD} { display: block; }
  #${BOARD} .xp-page { break-after: page; break-inside: avoid; }
  #${BOARD} .xp-page:last-child { break-after: auto; }
}`;

const mm = (px: number) => Math.round((px / MM) * 10) / 10;

/** "@page { size: 420mm 297mm; margin: 0 }" — 쪽 틀이 여백을 가지므로 종이 여백은 0. */
export function pageRule(box: PageBox): string {
  return `@page { size: ${mm(box.w)}mm ${mm(box.h)}mm; margin: 0 }`;
}

let clear: (() => void) | null = null;

/** pages 를 인쇄용 판에 그리고 인쇄 창을 연다. 인쇄가 끝나면(afterprint) 판·규칙을 치우고 테마를 되돌린 뒤 끝난다. */
export function printPages(pages: ReactNode, box: PageBox): Promise<void> {
  clear?.(); // 앞 인쇄의 판이 남아 있으면(afterprint 가 오지 않은 브라우저) 먼저 치운다
  const html = document.documentElement;
  const theme = html.getAttribute('data-theme');
  const board = document.createElement('div');
  board.id = BOARD;
  document.body.appendChild(board);
  const style = document.createElement('style');
  style.id = STYLE;
  style.textContent = `${pageRule(box)}\n${PRINT_CSS}`;
  document.head.appendChild(style);
  html.setAttribute('data-theme', 'light');
  const root: Root = createRoot(board);
  flushSync(() => root.render(pages));
  return new Promise<void>((resolve) => {
    let timer: ReturnType<typeof setTimeout> | undefined;
    const done = () => {
      window.removeEventListener('afterprint', done);
      clearTimeout(timer);
      root.unmount();
      board.remove();
      style.remove();
      if (theme === null) html.removeAttribute('data-theme');
      else html.setAttribute('data-theme', theme);
      if (clear === done) clear = null;
      resolve();
    };
    clear = done;
    window.addEventListener('afterprint', done); // 인쇄 창을 닫기 전에 오는 브라우저도 있다 — 부르기 전에 건다
    window.print();
    if (clear === done) timer = setTimeout(done, PRINT_TIMEOUT_MS);
  });
}
