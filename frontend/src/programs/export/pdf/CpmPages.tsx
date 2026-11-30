// 인쇄용 PDF 의 CPM 네트워크 쪽(설계 5절): 「한 장에 맞춤」(그림 전체를 쪽 안쪽에 줄여 넣음 — 0.6배 아래면 미리보기 위와 쪽 머리에 알림, 막지는 않는다)
// 또는 「여러 장으로 이어 붙이기」(원래 크기 그림을 tiles 로 깔고 이웃 쪽과 OVERLAP px 겹침 — 겹치는 띠를 옅게 칠하고, 이어지는 쪽 번호는 쪽 머리에).
// 이어 붙이기는 쪽마다 그 범위(겹치는 띠 포함)에 걸치는 카드·관계선만 그리고, 카드도 관계선도 걸치지 않는 쪽은 뺀다.
// 그림은 CPM 창과 같은 shared/cpm 의 NetworkSvg · layoutNetwork(모든 작업)를 쓴다.
import { NetworkSvg, nodesIn } from '../../../shared/cpm/NetworkSvg';
import { layoutNetwork, type Network } from '../../../shared/cpm/layout';
import { dot } from '../../../shared/schedule/format';
import type { ScheduleView } from '../../../shared/schedule/scheduleApi';
import type { State } from '../exportState';
import { PageFrame, type PageMeta } from './PageFrame';
import { MAX_PAGES, tiles, type PageBox, type Tile } from './paginate';
import type { PageSet } from './PdfPreview';
import { headBox, sheetSub, STOP_OTHER } from './TablePages';

/** 이어 붙이기의 겹치는 띠(px). */
export const OVERLAP = 24;
/** 한 장에 맞춤이 이보다 더 줄면 알린다(스케줄표의 작은 글 문턱과 같다). */
const SMALL_K = 0.6;
export const smallText = (k: number) => `작게 줄였습니다(${Math.round(k * 100)}%) — 글을 읽으려면 『여러 장으로 이어 붙이기』를 쓰세요`;
export const CPM_TOO_MANY = '쪽이 너무 많습니다 — 『한 장에 맞춤』을 쓰세요';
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

/** 이어 붙이기 쪽 하나: 그림을 (−x, −y) 에 두고 타일 크기로 자른다 — 그 범위에 걸치는 카드·관계선만 그린다. 앞 쪽과 겹치는 띠(왼쪽·위). */
function TileSheet({ view, graph, t }: { view: ScheduleView; graph: Network; t: Tile }) {
  return (
    <div className="xp-tile" style={{ width: t.w, height: t.h }}>
      <div className="xp-tile-sheet" style={{ left: -t.x, top: -t.y }}>
        <NetworkSvg view={view} graph={graph} layers={LAYERS} only={t} />
      </div>
      {t.col > 1 && <div className="xp-tile-band is-left" style={{ width: OVERLAP }} aria-hidden="true" />}
      {t.row > 1 && <div className="xp-tile-band is-top" style={{ height: OVERLAP }} aria-hidden="true" />}
    </div>
  );
}

/** 쪽 머리(쪽 번호 · 전체 쪽 수 · 출력 일시 · 이어 붙이기의 쪽 이름 · 셋째 줄). */
type Meta = (n: number, total: number, printedAt: string, more?: { name?: string; cont?: string; warn?: string }) => PageMeta;

function fitSet(view: ScheduleView, graph: Network, s: State, meta: Meta, boxOf: (line: boolean) => PageBox): PageSet {
  const o = s.options;
  const kOf = (b: PageBox) => Math.min(1, b.innerW / graph.width, b.innerH / graph.height);
  const small = kOf(boxOf(false)) < SMALL_K;
  const box = boxOf(small); // 알림이 있으면 쪽 머리에 셋째 줄
  if (box.innerW <= 0 || box.innerH <= 0) return { total: 0, box, render: () => null, cannot: 'narrow', why: STOP_OTHER.narrow };
  const k = kOf(box);
  const warn = small ? smallText(k) : undefined;
  return {
    total: 1, box, notice: warn,
    render: (n, at) => (
      <PageFrame box={box} meta={meta(n, 1, at, { warn })} mono={o.mono} headFoot={o.headFoot}>
        <div className="xp-fit" style={{ width: graph.width, height: graph.height, transform: `scale(${k})` }}>
          <NetworkSvg view={view} graph={graph} layers={LAYERS} />
        </div>
      </PageFrame>
    ),
  };
}

/** 관계선(꺾은선의 토막 하나하나)이 타일을 지나는가. 토막은 가로·세로뿐이라 토막의 테두리 상자로 본다. */
function crosses(graph: Network, t: Tile): boolean {
  return graph.edges.some((e) =>
    e.points.slice(1).some(([x1, y1], i) => {
      const [x0, y0] = e.points[i];
      return Math.min(x0, x1) <= t.x + t.w && Math.max(x0, x1) >= t.x && Math.min(y0, y1) <= t.y + t.h && Math.max(y0, y1) >= t.y;
    }),
  );
}

/** 이어지는 쪽 글: 남은 쪽 가운데 왼쪽·오른쪽·위·아래 이웃의 새 쪽 번호(뺀 쪽은 가리키지 않는다). */
function neighbors(t: Tile, nOf: Map<string, number>): string | undefined {
  const at = (r: number, c: number) => nOf.get(`${r}:${c}`);
  const parts = ([['←', t.row, t.col - 1], ['→', t.row, t.col + 1], ['↑', t.row - 1, t.col], ['↓', t.row + 1, t.col]] as const)
    .flatMap(([arrow, r, c]) => (at(r, c) ? [`${arrow} ${at(r, c)}쪽`] : []));
  return parts.length ? `이어지는 쪽: ${parts.join(' · ')}` : undefined;
}

function tileSet(view: ScheduleView, graph: Network, s: State, meta: Meta, box: PageBox): PageSet {
  const o = s.options;
  if (box.innerW <= OVERLAP || box.innerH <= OVERLAP) return { total: 0, box, render: () => null, cannot: 'narrow', why: STOP_OTHER.narrow };
  const all = tiles(graph.width, graph.height, { w: box.innerW, h: box.innerH }, OVERLAP);
  // 카드도 관계선도 걸치지 않는 쪽만 뺀다 — 선만 지나는 쪽을 빼면 이웃 쪽에서 선이 까닭 없이 끊긴다
  const ts = graph.nodes.length ? all.filter((t) => nodesIn(graph, t).length > 0 || crosses(graph, t)) : all.slice(0, 1);
  if (ts.length > MAX_PAGES) return { total: 0, box, render: () => null, tooMany: ts.length, why: CPM_TOO_MANY };
  const nOf = new Map(ts.map((t, i) => [`${t.row}:${t.col}`, i + 1]));
  const dropped = all.length - ts.length;
  return {
    total: ts.length, box, notice: dropped > 0 ? `빈 쪽 ${dropped}장을 뺐습니다` : undefined,
    render: (n, at) => {
      const t = ts[n - 1];
      return (
        <PageFrame box={box} meta={meta(n, ts.length, at, { name: `세로 ${t.row} · 가로 ${t.col}`, cont: neighbors(t, nOf) })} mono={o.mono} headFoot={o.headFoot}>
          <TileSheet view={view} graph={graph} t={t} />
        </PageFrame>
      );
    },
  };
}

/** CPM 네트워크의 쪽들. fit: 한 장에 맞춰 줄임 / tile: tiles(…, 겹침 24px), 쪽 이름 「세로 r · 가로 c」 + 쪽 머리의 이어지는 쪽 번호. */
export function cpmPages(view: ScheduleView, s: State): PageSet {
  const o = s.options;
  const graph = layoutNetwork(view, { mode: 'all' });
  const tile = o.cpmMode === 'tile';
  const subOf = (name?: string) =>
    sheetSub(o, [name, `작업 ${graph.nodes.length}개`, `v${view.version}`, view.data_date && `기준일 ${dot(view.data_date)}`]);
  // 쪽마다 같은 틀 — 가장 긴 쪽 이름으로 잰다. 이어 붙이기는 셋째 줄(이어지는 쪽)을 늘 둔다.
  const boxOf = (line: boolean) => headBox(o, subOf(tile ? '세로 00 · 가로 00' : undefined), LEGEND_W, line);
  const meta: Meta = (n, total, printedAt, more = {}) => ({
    title: `${view.name} — CPM 네트워크`, sub: subOf(more.name), n, total, printedAt, legend: <Legend />, cont: more.cont, warn: more.warn,
  });
  return tile ? tileSet(view, graph, s, meta, boxOf(true)) : fitSet(view, graph, s, meta, boxOf);
}
