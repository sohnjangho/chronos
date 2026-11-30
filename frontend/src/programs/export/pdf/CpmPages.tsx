// 인쇄용 PDF 의 CPM 네트워크 쪽(설계 5절): 「한 장에 맞춤」(그림 전체를 쪽 안쪽에 줄여 넣음) 또는 「여러 장으로 이어 붙이기」
// (원래 크기 그림을 tiles 로 깔고 이웃 쪽과 OVERLAP px 겹침 — 겹치는 띠를 옅게 칠하고, 오른쪽·아래로 이어지는 쪽 번호를 적는다).
// 그림은 CPM 창과 같은 shared/cpm 의 NetworkSvg · layoutNetwork(모든 작업)를 쓴다.
import { NetworkSvg } from '../../../shared/cpm/NetworkSvg';
import { layoutNetwork, type Network } from '../../../shared/cpm/layout';
import { dot } from '../../../shared/schedule/format';
import type { ScheduleView } from '../../../shared/schedule/scheduleApi';
import type { State } from '../exportState';
import { PageFrame, type PageMeta } from './PageFrame';
import { MAX_PAGES, tiles, type PageBox, type Tile } from './paginate';
import type { PageSet } from './PdfPreview';
import { headBox, sheetSub } from './TablePages';

/** 이어 붙이기의 겹치는 띠(px). */
export const OVERLAP = 24;
const LAYERS = { plan: true, actual: true, cpm: true };

/** 범례(SVG — CPM 그림과 같은 class): 크리티컬 관계 · 관계. */
const LEGEND_W = 150;
function Legend() {
  return (
    <svg className="xp-legend" width={LEGEND_W} height={14} aria-label="범례">
      <line className="cpm-edge-line critical" x1={0} x2={18} y1={7} y2={7} />
      <text x={24} y={11}>크리티컬</text>
      <line className="cpm-edge-line" x1={80} x2={98} y1={7} y2={7} />
      <text x={104} y={11}>관계</text>
    </svg>
  );
}

/** 이어 붙이기 쪽 하나: 그림을 (−x, −y) 에 두고 타일 크기로 자른다. 앞 쪽과 겹치는 띠(왼쪽·위)와 이어지는 쪽 번호(오른쪽·아래). */
function TileSheet({ view, graph, t, right, down }: { view: ScheduleView; graph: Network; t: Tile; right?: number; down?: number }) {
  return (
    <div className="xp-tile" style={{ width: t.w, height: t.h }}>
      <div className="xp-tile-sheet" style={{ left: -t.x, top: -t.y }}>
        <NetworkSvg view={view} graph={graph} layers={LAYERS} />
      </div>
      {t.col > 1 && <div className="xp-tile-band is-left" style={{ width: OVERLAP }} aria-hidden="true" />}
      {t.row > 1 && <div className="xp-tile-band is-top" style={{ height: OVERLAP }} aria-hidden="true" />}
      {right !== undefined && <span className="xp-tile-next is-right">{`→ ${right}쪽`}</span>}
      {down !== undefined && <span className="xp-tile-next is-down">{`↓ ${down}쪽`}</span>}
    </div>
  );
}

/** 쪽 머리(쪽 번호 · 전체 쪽 수 · 출력 일시 · 이어 붙이기의 쪽 이름). */
type Meta = (n: number, total: number, printedAt: string, name?: string) => PageMeta;

function fitSet(view: ScheduleView, graph: Network, s: State, box: PageBox, meta: Meta): PageSet {
  const o = s.options;
  if (box.innerW <= 0 || box.innerH <= 0) return { total: 0, box, render: () => null, cannot: 'narrow' };
  const k = Math.min(1, box.innerW / graph.width, box.innerH / graph.height);
  return {
    total: 1, box,
    render: (n, at) => (
      <PageFrame box={box} meta={meta(n, 1, at)} mono={o.mono} headFoot={o.headFoot}>
        <div className="xp-fit" style={{ width: graph.width, height: graph.height, transform: `scale(${k})` }}>
          <NetworkSvg view={view} graph={graph} layers={LAYERS} />
        </div>
      </PageFrame>
    ),
  };
}

function tileSet(view: ScheduleView, graph: Network, s: State, box: PageBox, meta: Meta): PageSet {
  const o = s.options;
  if (box.innerW <= OVERLAP || box.innerH <= OVERLAP) return { total: 0, box, render: () => null, cannot: 'narrow' };
  const ts = tiles(graph.width, graph.height, { w: box.innerW, h: box.innerH }, OVERLAP);
  if (ts.length > MAX_PAGES) return { total: 0, box, render: () => null, tooMany: ts.length };
  const cols = Math.max(...ts.map((t) => t.col));
  const rows = Math.max(...ts.map((t) => t.row));
  const nOf = (row: number, col: number) => (row - 1) * cols + col;
  return {
    total: ts.length, box,
    render: (n, at) => {
      const t = ts[n - 1];
      return (
        <PageFrame box={box} meta={meta(n, ts.length, at, `세로 ${t.row} · 가로 ${t.col}`)} mono={o.mono} headFoot={o.headFoot}>
          <TileSheet view={view} graph={graph} t={t} right={t.col < cols ? nOf(t.row, t.col + 1) : undefined} down={t.row < rows ? nOf(t.row + 1, t.col) : undefined} />
        </PageFrame>
      );
    },
  };
}

/** CPM 네트워크의 쪽들. fit: 한 장에 맞춰 줄임 / tile: tiles(…, 겹침 24px), 쪽 이름 「세로 r · 가로 c」 + 이어지는 쪽 번호. */
export function cpmPages(view: ScheduleView, s: State): PageSet {
  const o = s.options;
  const graph = layoutNetwork(view, { mode: 'all' });
  const tile = o.cpmMode === 'tile';
  const subOf = (name?: string) =>
    sheetSub(o, [name, `작업 ${graph.nodes.length}개`, `v${view.version}`, view.data_date && `기준일 ${dot(view.data_date)}`]);
  const box = headBox(o, subOf(tile ? '세로 00 · 가로 00' : undefined), LEGEND_W); // 쪽마다 같은 틀 — 가장 긴 쪽 이름으로 잰다
  const meta: Meta = (n, total, printedAt, name) => ({ title: `${view.name} — CPM 네트워크`, sub: subOf(name), n, total, printedAt, legend: <Legend /> });
  return (tile ? tileSet : fitSet)(view, graph, s, box, meta);
}
