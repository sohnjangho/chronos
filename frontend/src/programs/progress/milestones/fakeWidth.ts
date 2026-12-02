// 시험 전용 도우미(R-9): ResizeObserver 를 가짜로 바꿔 「잰 폭」을 준다 — 부품에 시험만을 위한 prop 을 두지 않는다.
// 화면 코드는 이 파일을 import 하지 않는다. 지켜보는(observe) 요소의 clientWidth 가 준 폭이 되고, observe 하는 순간
// 진짜처럼 한 번 알린다. resize(w) 는 지켜보는 모두에게 새 폭을 알린다. 시험이 끝나면 스스로 되돌린다.
import { act } from '@testing-library/react';
import { onTestFinished } from 'vitest';

type Callback = (entries: { target: Element; contentRect: { width: number } }[]) => void;

/** 이 시험 동안 ResizeObserver 로 재는 요소의 폭을 width 로 한다. 돌려준 resize 로 폭을 바꾼다. */
export function fakeWidth(width: number): { resize(width: number): void } {
  let now = width;
  const watched = new Map<Element, Set<Callback>>();
  const notify = (el: Element, cb: Callback) => cb([{ target: el, contentRect: { width: now } }]);

  class FakeResizeObserver {
    private els = new Set<Element>();
    constructor(private cb: Callback) {}
    observe(el: Element) {
      this.els.add(el);
      if (!watched.has(el)) watched.set(el, new Set());
      watched.get(el)!.add(this.cb);
      notify(el, this.cb);
    }
    unobserve(el: Element) {
      this.els.delete(el);
      watched.get(el)?.delete(this.cb);
    }
    disconnect() {
      for (const el of this.els) watched.get(el)?.delete(this.cb);
      this.els.clear();
    }
  }

  const keepObserver = Object.getOwnPropertyDescriptor(globalThis, 'ResizeObserver');
  const keepWidth = Object.getOwnPropertyDescriptor(HTMLElement.prototype, 'clientWidth');
  const inherited = Object.getOwnPropertyDescriptor(Element.prototype, 'clientWidth');
  Object.defineProperty(globalThis, 'ResizeObserver', { configurable: true, writable: true, value: FakeResizeObserver });
  Object.defineProperty(HTMLElement.prototype, 'clientWidth', {
    configurable: true,
    get(this: HTMLElement) {
      return watched.get(this)?.size ? now : (inherited?.get?.call(this) ?? 0);
    },
  });
  onTestFinished(() => {
    if (keepObserver) Object.defineProperty(globalThis, 'ResizeObserver', keepObserver);
    else delete (globalThis as { ResizeObserver?: unknown }).ResizeObserver;
    if (keepWidth) Object.defineProperty(HTMLElement.prototype, 'clientWidth', keepWidth);
    else delete (HTMLElement.prototype as { clientWidth?: number }).clientWidth;
  });

  return {
    resize(w: number) {
      now = w;
      act(() => {
        for (const [el, cbs] of watched) for (const cb of cbs) notify(el, cb);
      });
    },
  };
}
