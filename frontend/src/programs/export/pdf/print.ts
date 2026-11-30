// 인쇄: 미리보기와 같은 쪽(같은 컴포넌트·같은 props)을 인쇄용 판(body 바로 아래 #xp-print)에 그려 넣고, 고른 용지·방향의 @page 규칙을 건 뒤
// window.print(). 인쇄 CSS(export.css 의 @media print)는 #xp-print 만 보이고 .xp-page 마다 쪽을 넘긴다. 인쇄가 끝나면(afterprint) 판을 치운다.
// 인쇄하는 동안은 밝은 테마로 그린다(어두운 테마의 밝은 글이 흰 종이에서 사라지지 않게) — 끝나면 원래 테마로.
import type { ReactNode } from 'react';
import { flushSync } from 'react-dom';
import { createRoot, type Root } from 'react-dom/client';
import { MM, type PageBox } from './paginate';

const BOARD = 'xp-print';
const STYLE = 'xp-print-style';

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
  style.textContent = pageRule(box);
  document.head.appendChild(style);
  html.setAttribute('data-theme', 'light');
  const root: Root = createRoot(board);
  flushSync(() => root.render(pages));
  return new Promise<void>((resolve) => {
    const done = () => {
      window.removeEventListener('afterprint', done);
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
  });
}
