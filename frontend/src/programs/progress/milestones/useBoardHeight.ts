// 공정률 보드(.pg-scroll)의 보이는 높이 — 「마일스톤 추적」 위젯이 「전체」 너비일 때 보드를 채우는 높이(설계 5-3).
// 창 크기를 바꾸면 다시 잰다(ResizeObserver, 그리기 전에). ResizeObserver 가 없으면(시험 환경) 처음 값 800.
// 높이 0(최소화 · 숨은 창)은 재지 않는다 — 다시 보일 때 고친다(위젯이 한 번 줄었다 커지지 않게).
import { useLayoutEffect, useRef, useState } from 'react';

export function useBoardHeight<T extends HTMLElement>(fallback = 800) {
  const ref = useRef<T>(null);
  const [height, setHeight] = useState(fallback);
  useLayoutEffect(() => {
    const el = ref.current;
    if (!el || typeof ResizeObserver === 'undefined') return;
    const measure = () => {
      const h = Math.floor(el.clientHeight);
      if (h > 0) setHeight(h);
    };
    measure();
    const ro = new ResizeObserver(measure);
    ro.observe(el);
    return () => ro.disconnect();
  }, []);
  return { ref, height };
}
