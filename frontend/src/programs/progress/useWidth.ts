// 그림 칸의 폭을 잰다(창 크기를 바꾸면 다시). ResizeObserver 가 없으면(시험 환경) 처음 값을 쓴다.
// 그리기 전에(layout effect) 잰다 — 마일스톤 추적 위젯이 좁은 자리에 넓은 꼴을 한 번 그렸다 바꾸지 않게(옛 마일스톤 창의 M-3).
import { useLayoutEffect, useRef, useState } from 'react';

export function useWidth<T extends HTMLElement>(fallback: number) {
  const ref = useRef<T>(null);
  const [width, setWidth] = useState(fallback);
  useLayoutEffect(() => {
    const el = ref.current;
    if (!el || typeof ResizeObserver === 'undefined') return;
    const measure = () => setWidth(Math.max(Math.floor(el.clientWidth), 200));
    measure();
    const ro = new ResizeObserver(measure);
    ro.observe(el);
    return () => ro.disconnect();
  }, []);
  return { ref, width };
}
