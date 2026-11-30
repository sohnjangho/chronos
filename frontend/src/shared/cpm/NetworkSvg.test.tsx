import { render } from '@testing-library/react';
import { expect, it } from 'vitest';
import { CARD_W, layoutNetwork } from './layout';
import { NetworkSvg } from './NetworkSvg';
import { small } from './testKit';

it('모든 작업 카드와 관계선을 한 장에 그린다', () => {
  const view = small();
  const graph = layoutNetwork(view, { mode: 'all' });
  const { container } = render(<NetworkSvg view={view} graph={graph} layers={{ plan: true, actual: true, cpm: true }} />);
  const svgs = container.querySelectorAll('svg');
  expect(svgs).toHaveLength(1);
  expect(container.querySelectorAll('[data-node]')).toHaveLength(graph.nodes.length);
  expect(container.querySelectorAll('[data-edge]')).toHaveLength(graph.edges.length);
  expect(graph.nodes.length).toBe(4);
  expect(svgs[0].getAttribute('width')).toBe(String(graph.width));
  expect(svgs[0].getAttribute('height')).toBe(String(graph.height));
  expect(svgs[0].getAttribute('viewBox')).toBe(`0 0 ${graph.width} ${graph.height}`);
});

it('only 가 있으면 그 사각형에 걸치는 카드·관계선만 그린다', () => {
  const view = small();
  const graph = layoutNetwork(view, { mode: 'all' });
  const first = graph.nodes.filter((n) => n.col === 0);
  const { container } = render(<NetworkSvg view={view} graph={graph} layers={{ plan: true, actual: true, cpm: true }} only={{ x: 0, y: 0, w: CARD_W + 48, h: graph.height }} />);
  expect([...container.querySelectorAll('[data-node]')].map((e) => e.getAttribute('data-node'))).toEqual(first.map((n) => n.id));
  expect(container.querySelectorAll('[data-edge]').length).toBeLessThan(graph.edges.length);
  expect(container.querySelectorAll('[data-edge]').length).toBeGreaterThan(0); // A 에서 나가는 선은 이 사각형에 걸친다
  expect(container.querySelector('svg')!.getAttribute('width')).toBe(String(graph.width)); // 자리는 그물 전체 그대로
});
