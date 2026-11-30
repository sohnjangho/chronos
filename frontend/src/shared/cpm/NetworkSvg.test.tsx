import { render } from '@testing-library/react';
import { expect, it } from 'vitest';
import { layoutNetwork } from './layout';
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
