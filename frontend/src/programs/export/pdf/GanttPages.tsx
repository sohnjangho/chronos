// 인쇄용 PDF 의 간트 쪽(설계 5절): 쪽 나누기 셈(paginate.planGantt)이 낸 쪽마다 종이 크기의 쪽 — 왼쪽 표(고른 칸) + 날짜 머리 + 막대·관계선.
// 그리기는 지금의 그림 내보내기(간트 도구줄)와 같은 shared/gantt 코드(Header·ChartRows)를 쓴다. 쪽마다 왼쪽 표와 날짜 머리를 되풀이하고,
// 쪽 기간 밖의 막대·관계선은 그 쪽의 차트 상자(overflow hidden)에서 잘린다. 화면은 planGantt 의 결과만 쓴다.
import { useEffect, useMemo, useState, type ReactNode } from 'react';
import { ApiError } from '../../../shared/api';
import { ROW_H } from '../../../shared/gantt/Bars';
import ChartRows from '../../../shared/gantt/ChartRows';
import type { GanttRow } from '../../../shared/gantt/grouping';
import Header, { HEADER_H } from '../../../shared/gantt/Header';
import { NO_MARKS, useConditionMarks, type ConditionMarks } from '../../../shared/gantt/marks';
import { cellTexts, headerMarks, rangeOf, todayIso } from '../../../shared/gantt/model';
import { dot } from '../../../shared/schedule/format';
import { getSchedule, type ScheduleView } from '../../../shared/schedule/scheduleApi';
import { getDraftView, type Source } from '../exportApi';
import type { Options, State } from '../exportState';
import { extraColumns, exportRows, ID_W, leftWidth, pageModel } from './ganttModel';
import { HEAD_LINE, PageFrame, type PageMeta } from './PageFrame';
import { pageBox, planGantt, type GanttPages as Plan, type PageBox, type Span } from './paginate';
import type { PageSet } from './PdfPreview';

/** 일정(또는 초안)의 보기 자료를 읽는다 — on 일 때만, 길이 바뀌면 다시. 초안은 서버의 초안 보기(검토 계산 그대로). */
export function useGanttView(src: Source, on: boolean): { view: ScheduleView | null; error: string | null } {
  const key = on ? `${src.kind}:${src.id}` : null;
  const [st, setSt] = useState<{ key: string | null; view: ScheduleView | null; error: string | null }>({ key: null, view: null, error: null });
  useEffect(() => {
    if (!key) return;
    let live = true;
    (src.kind === 'schedule' ? getSchedule(src.id) : getDraftView(src.id))
      .then((view) => live && setSt({ key, view, error: null }))
      .catch((e: unknown) => live && setSt({ key, view: null, error: e instanceof ApiError ? e.message : '일정을 읽지 못했습니다.' }));
    return () => {
      live = false;
    };
  }, [key]); // src 는 key 로 정해진다
  return st.key === key ? st : { view: null, error: null };
}

/** 글 폭 어림(px 글꼴): 한글 1 · 그 밖 0.6. */
export const textW = (t: string, px: number) => [...t].reduce((n, ch) => n + (/[가-힣]/.test(ch) ? 1 : 0.6), 0) * px;

/**
 * 쪽 나누기: 줄(접힌 묶음은 여는 인자 그대로 · 「펼쳐서」면 모두) × 기간(고른 범위, 없으면 일정 전체). 초안에는 조건 표시가 없다.
 * 쪽 머리에 셋째 줄이 필요하면(부제와 범례가 한 줄에 들지 않음 · 줄 방향으로 이어지는 쪽이 있음) 모든 쪽의 머리를 HEAD_LINE 만큼 높이고
 * 그만큼 줄인 안쪽(box.innerH)으로 다시 나눈다 — 쪽 틀은 box 에서 머리 높이를 읽으므로 쪽 나누기와 늘 맞다.
 */
export interface GanttLayout { plan: ReturnType<typeof planGantt>; rows: GanttRow[]; marks: ConditionMarks; box: PageBox }

export function useGanttPages(view: ScheduleView, s: State): GanttLayout {
  const loaded = useConditionMarks(view.id, view.version);
  const marks = s.target === 'draft' ? NO_MARKS : loaded;
  const o = s.options;
  const groupBy = s.open.groupBy ?? view.display?.gantt_group_by ?? 'wbs';
  const collapsed = s.open.collapsed;
  const draft = s.target === 'draft';
  const rows = useMemo(() => exportRows(view, { groupBy, collapsed: collapsed ?? [], expandAll: o.expandAll }), [view, groupBy, collapsed, o.expandAll]);
  const range = useMemo(() => o.range ?? rangeOf([view], marks), [o.range, view, marks]);
  return useMemo(() => {
    const plan = (box: PageBox) =>
      planGantt({
        rowCount: rows.length, range, box, leftW: leftWidth(o.columns.tree), headH: HEADER_H, rowH: ROW_H, unit: o.barUnit, fitWidth: o.fitWidth,
        rowCuts: o.rowCuts, dateCuts: o.dateCuts,
      });
    const box0 = pageBox(o.paper, o.landscape, o.marginMm, o.headFoot);
    const plan0 = plan(box0);
    const narrow = textW(subOf(view, range, o, draft), 11) + LEGEND_W + 24 > box0.innerW;
    const continues = 'pages' in plan0 && plan0.rows.length > 1;
    if (!o.headFoot || !(narrow || continues)) return { plan: plan0, rows, marks, box: box0 };
    const box = { ...box0, innerH: box0.innerH - HEAD_LINE };
    return { plan: plan(box), rows, marks, box };
  }, [rows, range, o, view, draft, marks]);
}

/** 대상마다의 쪽 묶음(간트·초안). 출력 일시는 미리보기가 정해 넘긴다([인쇄] 를 누르면 그때로 — 미리보기와 인쇄가 같은 글). */
export function useGanttSet(view: ScheduleView, s: State): PageSet {
  return useGanttSetOf(view, s, useGanttPages(view, s));
}

/** 이미 나눈 쪽(useGanttPages)으로 쪽 묶음을 — 쪽 나눔 보기와 쪽 미리보기가 같은 나눔을 쓰게. */
export function useGanttSetOf(view: ScheduleView, s: State, { plan, rows, marks, box }: GanttLayout): PageSet {
  const draft = s.target === 'draft';
  const o = s.options;
  return useMemo(() => {
    if ('tooMany' in plan) return { total: 0, box, render: () => null, tooMany: plan.tooMany };
    if ('cannot' in plan) return { total: 0, box, render: () => null, cannot: plan.cannot };
    const today = todayIso();
    return {
      total: plan.pages.length,
      box,
      render: (n: number, printedAt: string) => (
        <GanttPage view={view} rows={rows} marks={marks} plan={plan} page={plan.pages[n - 1]} box={box} options={o} draft={draft} printedAt={printedAt} today={today} />
      ),
    };
  }, [plan, rows, marks, box, view, o, draft]);
}

/** 범례(SVG — 간트와 같은 class): Plan · 실적 · 예측 · 크리티컬 · Data Date · 마일스톤. */
const LEGEND: [string, (x: number) => ReactNode][] = [
  ['Plan', (x) => <rect className="gantt-bar" x={x} y={3} width={14} height={8} rx={2} />],
  ['실적', (x) => <rect className="gantt-actualbar" x={x} y={3} width={14} height={8} rx={2} />],
  ['예측', (x) => <rect className="gantt-forecast" x={x} y={3} width={14} height={8} rx={2} />],
  ['크리티컬', (x) => <rect className="gantt-forecast critical" x={x} y={3} width={14} height={8} rx={2} />],
  ['Data Date', (x) => <line className="gantt-vline is-data" x1={x + 7} x2={x + 7} y1={0} y2={14} />],
  ['마일스톤', (x) => <path className="gantt-ms" d={`M${x + 7} 2 L${x + 12} 7 L${x + 7} 12 L${x + 2} 7 Z`} />],
];
const legendW = (t: string) => 22 + [...t].reduce((n, ch) => n + (/[가-힣]/.test(ch) ? 11 : 6.5), 0) + 12;
const LEGEND_XS = LEGEND.reduce<number[]>((acc, [t]) => [...acc, acc[acc.length - 1] + legendW(t)], [0]);
const LEGEND_W = LEGEND_XS[LEGEND_XS.length - 1];

function Legend() {
  const xs = LEGEND_XS;
  return (
    <svg className="gantt-svg xp-legend" width={xs[xs.length - 1]} height={14} aria-label="범례">
      {LEGEND.map(([t, draw], i) => (
        <g key={t}>
          {draw(xs[i])}
          <text x={xs[i] + 20} y={11}>
            {t}
          </text>
        </g>
      ))}
    </svg>
  );
}

/** 칸 하나(넘치는 글은 칸 안에서 잘린다). */
function Cell({ x, w, text, right, bold, indent = 0 }: { x: number; w: number; text: string; right?: boolean; bold?: boolean; indent?: number }) {
  return (
    <svg x={x} y={0} width={Math.max(0, w - 6)} height={ROW_H} overflow="hidden">
      <text className={bold ? 'gantt-month' : 'gantt-label'} x={right ? w - 10 : 8 + indent} y={19} textAnchor={right ? 'end' : undefined}>
        {text}
      </text>
    </svg>
  );
}

/** 왼쪽 표: 머리(WBS / ID · 이름 · 고른 칸) + 그 쪽의 줄. */
export function LeftTable({ view, rows, first, last, columns }: { view: ScheduleView; rows: GanttRow[]; first: number; last: number; columns: string[] }) {
  const extra = extraColumns(columns);
  const texts = useMemo(() => cellTexts(view), [view]);
  const cols = [{ k: 'WBS / ID', w: ID_W }, { k: '이름', w: 240 }, ...extra.map((c) => ({ k: c.header, w: c.width }))];
  const xs = cols.reduce<number[]>((acc, c) => [...acc, acc[acc.length - 1] + c.w], [0]);
  const W = xs[xs.length - 1];
  return (
    <g className="xp-left">
      <rect className="gantt-head-bg" width={W} height={HEADER_H} />
      {cols.map((c, i) => (
        <text key={c.k} className="gantt-month xp-left-head" x={xs[i] + 8} y={52}>
          {c.k}
        </text>
      ))}
      {rows.slice(first, last + 1).map((r, i) => {
        const a = r.activity;
        const ctx = a && { a, ...(texts.get(a.id) ?? { preds: '', wbsLabel: '', resources: '' }) };
        return (
          <g key={r.key} data-row={r.key} transform={`translate(0 ${HEADER_H + i * ROW_H})`}>
            <rect className={`gantt-band${r.kind === 'group' ? ' is-group' : ''}`} width={W} height={ROW_H} />
            {a && <Cell x={0} w={ID_W} text={a.id} />}
            <Cell x={ID_W} w={cols[1].w} text={a ? a.name : r.label} bold={!a} indent={r.depth * 12} />
            {ctx && extra.map((c, j) => <Cell key={c.key} x={xs[j + 2]} w={c.width} text={c.text(ctx)} right={c.align === 'right'} />)}
          </g>
        );
      })}
      <line className="gantt-head-line" x1={W} x2={W} y1={0} y2={HEADER_H + (last - first + 1) * ROW_H} />
    </g>
  );
}

interface PageProps {
  view: ScheduleView; rows: GanttRow[]; marks: ConditionMarks; plan: Plan; page: Plan['pages'][number]; box: PageBox; options: Options; draft: boolean;
  printedAt: string; today: string;
}

/** 머리 부제: 기간 · 용지 방향 · 버전 · 기준일. */
function subOf(view: ScheduleView, span: Span, o: Options, draft: boolean): string {
  return [`${dot(span.start)} ~ ${dot(span.end)}`, `${o.paper} ${o.landscape ? '가로' : '세로'}`, draft ? '' : `v${view.version}`, view.data_date ? `기준일 ${dot(view.data_date)}` : '']
    .filter(Boolean)
    .join(' · ');
}

/** 줄 방향으로 이어지는 쪽의 머리 한 줄: 첫 줄이 속한 묶음 길 「2 골조 › 2.2 지상층 골조 부터」. 첫 쪽 띠·첫 줄이 묶음 머리 줄이면 없음. */
function contOf(rows: GanttRow[], first: number): string | undefined {
  if (first <= 0 || rows[first]?.kind === 'group' || !rows[first]) return undefined;
  const path: string[] = [];
  let depth = rows[first].depth;
  for (let i = first - 1; i >= 0 && depth > 0; i -= 1) {
    if (rows[i].kind === 'group' && rows[i].depth < depth) {
      path.unshift(rows[i].label);
      depth = rows[i].depth;
    }
  }
  return path.length ? `${path.join(' › ')} 부터` : undefined;
}

/** 간트 쪽 하나: PageFrame 안에 왼쪽 표 + 날짜 머리 + ChartRows(그 쪽의 줄 · 그 쪽의 기간). */
export function GanttPage({ view, rows, marks, plan, page, box, options, draft, printedAt, today }: PageProps) {
  const m = useMemo(() => pageModel(view, rows, marks, page.span, plan.pxPerDay, today), [view, rows, marks, page.span, plan.pxPerDay, today]);
  const { first, last } = page.rows;
  const leftW = leftWidth(options.columns.tree);
  const bodyH = (last - first + 1) * ROW_H;
  const meta: PageMeta = {
    title: `${view.name} — 간트`, sub: subOf(view, page.span, options, draft), n: page.n, total: plan.pages.length, printedAt, legend: <Legend />, draft,
    cont: contOf(rows, first),
  };
  return (
    <PageFrame box={box} meta={meta} mono={options.mono} headFoot={options.headFoot}>
      <svg className="gantt-svg xp-sheet" width={box.innerW} height={HEADER_H + bodyH}>
        <LeftTable view={view} rows={rows} first={first} last={last} columns={options.columns.tree} />
        <svg x={leftW} y={0} width={m.total} height={HEADER_H} overflow="hidden">
          <Header scale={m.scale} marks={headerMarks(m.vmarks)} sparse />
        </svg>
        <svg className="xp-chart" x={leftW} y={HEADER_H} width={m.total} height={bodyH} overflow="hidden">
          <ChartRows m={m} first={first} last={last} />
        </svg>
      </svg>
    </PageFrame>
  );
}
