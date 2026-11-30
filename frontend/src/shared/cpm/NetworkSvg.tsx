// CPM 네트워크 한 장(원래 크기, 끌기·확대 없음): CPM 창의 그림 판(Canvas)이 그리는 것과 같은 Edges·NodeCard 를 layoutNetwork 의 자리에 그린다.
// 내보내기 창이 쪽에 놓는다. 누름·키·초점은 받지 않는다.
import { useId, useMemo } from 'react';
import type { ScheduleView } from '../schedule/scheduleApi';
import type { Layers } from './cards';
import Edges, { ArrowDefs } from './Edges';
import { CARD_H, CARD_W, type NetEdge, type NetNode, type Network } from './layout';
import NodeCard from './NodeCard';
import './cpm.css';

const none = () => {};

/** 그림 안의 사각형(px). */
export interface Rect { x: number; y: number; w: number; h: number }
/** 걸침 판단의 여유: 카드 테·관계 글 꼬리표가 자리 밖으로 조금 나간다. */
const SLACK = 24;
const meets = (r: Rect, x0: number, y0: number, x1: number, y1: number) => x0 < r.x + r.w + SLACK && x1 > r.x - SLACK && y0 < r.y + r.h + SLACK && y1 > r.y - SLACK;
/** 사각형에 걸치는 카드. */
export const nodesIn = (graph: Network, r: Rect): NetNode[] => graph.nodes.filter((n) => meets(r, n.x, n.y, n.x + CARD_W, n.y + CARD_H));
/** 사각형에 걸치는 관계선(꺾은선 점들의 테두리 상자로 본다). */
export const edgesIn = (graph: Network, r: Rect): NetEdge[] =>
  graph.edges.filter((e) => {
    const xs = e.points.map((p) => p[0]), ys = e.points.map((p) => p[1]);
    return meets(r, Math.min(...xs), Math.min(...ys), Math.max(...xs), Math.max(...ys));
  });

/** only 가 있으면 그 사각형에 걸치는 카드·관계선만 그린다(자리·끝점은 그물 전체 그대로 — 잘라 보이는 그림은 같다). */
export function NetworkSvg({ view, graph, layers, only }: { view: ScheduleView; graph: Network; layers: Layers; only?: Rect }) {
  const arrow = `cpm-arrow-${useId().replace(/[^\w-]/g, '')}`;
  const acts = useMemo(() => new Map(view.activities.map((a) => [a.id, a])), [view]);
  const pos = useMemo(() => new Map(graph.nodes.map((n) => [n.id, { x: n.x, y: n.y }])), [graph]);
  const nodes = useMemo(() => (only ? nodesIn(graph, only) : graph.nodes), [graph, only]);
  const edges = useMemo(() => (only ? edgesIn(graph, only) : graph.edges), [graph, only]);
  return (
    <svg className="cpm-svg" role="img" aria-label="CPM 네트워크" width={graph.width} height={graph.height} viewBox={`0 0 ${graph.width} ${graph.height}`}>
      <ArrowDefs arrow={arrow} />
      <Edges edges={edges} pos={pos} cpm={layers.cpm} editing={null} arrow={arrow} onPick={none} />
      {nodes.map((n) => (
        <NodeCard
          key={n.id} a={acts.get(n.id)!} x={n.x} y={n.y} layers={layers} selected={false} tabbable={false}
          onDown={none} onKey={none} onFocusCard={none}
        />
      ))}
    </svg>
  );
}
