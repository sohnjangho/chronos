// 고른 줄로 옮길 때 표 몸통 상자(box)의 scrollTop 만 옮긴다 — scrollIntoView 는 바깥 상자(보드)까지 움직일 수 있다(설계 5-5).
import { expect, test, vi } from 'vitest';
import { scrollRowIntoBox } from './tableScroll';

/** 상자: 화면 위 top 100, 보이는 높이 200(고정 머리 56 포함), scrollTop 은 처음 40. 줄: 화면 위 top · 높이 36. */
function setup(rowTop: number) {
  const box = document.createElement('div');
  const row = document.createElement('tr');
  box.getBoundingClientRect = () => ({ top: 100, bottom: 300, left: 0, right: 0, width: 0, height: 200, x: 0, y: 100, toJSON: () => ({}) });
  row.getBoundingClientRect = () => ({ top: rowTop, bottom: rowTop + 36, left: 0, right: 0, width: 0, height: 36, x: 0, y: rowTop, toJSON: () => ({}) });
  Object.defineProperty(box, 'clientHeight', { value: 200 });
  box.scrollTop = 40;
  row.scrollIntoView = vi.fn();
  box.scrollIntoView = vi.fn();
  return { box, row };
}

test('a row below the box scrolls the box only', () => {
  const { box, row } = setup(400);
  scrollRowIntoBox(box, row, 56);
  expect(box.scrollTop).toBe(40 + (436 - 300)); // 줄 아랫끝이 상자 아랫끝에
  expect(row.scrollIntoView).not.toHaveBeenCalled();
  expect(box.scrollIntoView).not.toHaveBeenCalled();
});

test('a row already in view stays where it is', () => {
  for (const top of [156, 200, 264]) {
    const { box, row } = setup(top);
    scrollRowIntoBox(box, row, 56);
    expect(box.scrollTop).toBe(40);
  }
});

test('a row under the sticky head comes down below it', () => {
  const { box, row } = setup(120); // 고정 머리(100 ~ 156) 밑에 반쯤 가려짐
  scrollRowIntoBox(box, row, 56);
  expect(box.scrollTop).toBe(40 - (156 - 120));
});

test('a row taller than the room keeps its top below the head', () => {
  const { box, row } = setup(200);
  row.getBoundingClientRect = () => ({ top: 200, bottom: 600, left: 0, right: 0, width: 0, height: 400, x: 0, y: 200, toJSON: () => ({}) });
  scrollRowIntoBox(box, row, 56);
  expect(box.scrollTop).toBe(40 + (200 - 156));
});
