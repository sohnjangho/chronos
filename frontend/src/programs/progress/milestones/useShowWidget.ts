// 공정률 창의 show=milestones(「열어 줘」 — 옛 마일스톤 창 이름 · 에이전트 ui.open_window(milestones)): 받을 때마다 한 번 위젯을 보인다.
// 그 자리에서 한 번 하는 동작이다 — show 는 창 배치 기억에 들지 않는다(layoutMemory.KEEP · 서버 ParamKey 에 없다).
import { useCallback, useEffect, useRef, useState, type RefObject } from 'react';
import type { WidgetId } from '../widgetLayout';

/** 강조(data-flash)를 붙여 두는 시간. */
export const FLASH_MS = 1600;
/** 보이게 옮길 때 위젯 위에 남기는 틈(px). */
const GAP = 8;

/**
 * request(창이 받은 params 객체)마다 act 를 한 번 — 같은 값이 다시 와도(새 객체) 다시 한다. ready(공정률을 다 읽음) 전에는 기다린다.
 * ScheduleFrame 의 useActivityParam 과 같은 규칙. request 가 없으면(undefined · null) 아무것도 하지 않는다.
 */
export function useShowWidget(request: unknown, ready: boolean, act: () => void): void {
  const done = useRef<unknown>(null);
  useEffect(() => {
    if (request === undefined || request === null || !ready || done.current === request) return;
    done.current = request;
    act();
  }, [request, ready, act]);
}

/**
 * 보드(board — 공정률의 .pg-scroll) 안 위젯 id 가 보이게: 그린 뒤에(effect — 보기 · 배치를 바꾼 것이 DOM 에 든 다음) 다 보이지 않으면
 * 보드의 scrollTop 만 옮겨 위젯 머리를 보드 위에 둔다(scrollIntoView 는 창 · 바탕까지 밀어 쓰지 않는다). 그리고 data-flash 를
 * FLASH_MS 동안 붙인다(테두리 굵기 + 머리 배경 — 색만이 아니다). 돌려주는 함수를 부를 때마다 한 번.
 */
export function useRevealWidget(board: RefObject<HTMLElement | null>, id: WidgetId): () => void {
  const [asked, setAsked] = useState(0);
  useEffect(() => {
    const scroller = board.current;
    const el = asked > 0 ? scroller?.querySelector<HTMLElement>(`[data-widget-id="${id}"]`) : null;
    if (!scroller || !el) return;
    const box = scroller.getBoundingClientRect();
    const r = el.getBoundingClientRect();
    if (r.top < box.top || r.bottom > box.bottom) scroller.scrollTop += r.top - box.top - GAP;
    el.setAttribute('data-flash', '');
    const timer = setTimeout(() => el.removeAttribute('data-flash'), FLASH_MS);
    return () => {
      clearTimeout(timer);
      el.removeAttribute('data-flash');
    };
  }, [asked, board, id]);
  return useCallback(() => setAsked((n) => n + 1), []);
}
