// 공정률 창의 show=milestones(「열어 줘」 — 옛 마일스톤 창 이름 · 에이전트 ui.open_window(milestones)): 받을 때마다 한 번 위젯을 보인다.
// 그 자리에서 한 번 하는 동작이다 — show 는 창 배치 기억에 들지 않는다(layoutMemory.KEEP · 서버 ParamKey 에 없다).
import { useCallback, useEffect, useRef, useState, type RefObject } from 'react';
import { useWindows } from '../../../os/windowStore';
import type { WidgetId } from '../widgetLayout';

/** 강조(data-flash)를 붙여 두는 시간. */
export const FLASH_MS = 1600;
/** 보이게 옮길 때 위젯 위에 남기는 틈(px). */
const GAP = 8;

/**
 * request(창이 받은 params 객체)마다 act 를 한 번 — 같은 값이 다시 와도(새 객체) 다시 한다. ready(공정률을 다 읽음) 전에는 기다린다.
 * request 가 없으면(undefined · null) 아무것도 하지 않는다. failed(공정률을 못 읽음)면 act 없이 요청을 버린다 — 나중에 읽혀도 늦게
 * 켜지 않는다.
 * 한 번 쓴(또는 버린) 요청은 창 저장소의 공정률 창 params 에서 show 를 뗀다(dropParam). 요청이 사는 곳이 그 한 곳뿐이라, 태블릿 ·
 * 전화 셸이 params 를 새 객체로 다시 만들거나(그릴 때마다 · 화면 형태 전환으로 다시 마운트) 어디서 복사해도 다시 켜지지 않는다.
 * 여기 ref 는 뗀 값이 돌아오기 전 사이의 같은 객체만 막는다.
 */
export function useShowWidget(request: unknown, ready: boolean, act: () => void, failed = false): void {
  const done = useRef<unknown>(null);
  useEffect(() => {
    if (request === undefined || request === null || !(ready || failed) || done.current === request) return;
    done.current = request;
    if (ready) act();
    useWindows.getState().dropParam('progress', 'show');
  }, [request, ready, failed, act]);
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
