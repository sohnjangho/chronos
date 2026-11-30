// CPM 네트워크 한 장(원래 크기, 끌기·확대 없음): CPM 창의 그림 판(Canvas)이 그리는 것과 같은 Edges·NodeCard 를 layoutNetwork 의 자리에 그린다.
// 내보내기 창이 쪽에 놓는다. 누름·키·초점은 받지 않는다.
import { useId, useMemo } from 'react';
import type { ScheduleView } from '../schedule/scheduleApi';
import type { Layers } from './cards';
import Edges, { ArrowDefs } from './Edges';
import type { Network } from './layout';
import NodeCard from './NodeCard';
import './cpm.css';

const none = () => {};

export function NetworkSvg({ view, graph, layers }: { view: ScheduleView; graph: Network; layers: Layers }) {
  const arrow = `cpm-arrow-${useId().replace(/[^\w-]/g, '')}`;
  const acts = useMemo(() => new Map(view.activities.map((a) => [a.id, a])), [view]);
  const pos = useMemo(() => new Map(graph.nodes.map((n) => [n.id, { x: n.x, y: n.y }])), [graph]);
  return (
    <svg className="cpm-svg" role="img" aria-label="CPM 네트워크" width={graph.width} height={graph.height} viewBox={`0 0 ${graph.width} ${graph.height}`}>
      <ArrowDefs arrow={arrow} />
      <Edges edges={graph.edges} pos={pos} cpm={layers.cpm} editing={null} arrow={arrow} onPick={none} />
      {graph.nodes.map((n) => (
        <NodeCard
          key={n.id} a={acts.get(n.id)!} x={n.x} y={n.y} layers={layers} selected={false} tabbable={false}
          onDown={none} onKey={none} onFocusCard={none}
        />
      ))}
    </svg>
  );
}
