// 인쇄용 PDF 의 공정률·비교 쪽(설계 5절). 공정률: 1쪽 S-커브(CurveSvg), 2쪽부터 기간별 표(기간·계획 누계·실적 누계·차이).
// 비교: 나란한 간트 쪽들(SideBySideSvg — 줄을 rowBands 로, 폭은 한 장에 맞춤) + 달라진 작업 표 쪽들.
// 값은 서버(공정률 API · 비교 API)의 것을 보이는 모양으로만 바꾼다.
import type { ReactNode } from 'react';
import type { CompareOut, RowCell, RowOut } from '../../../shared/compare/compareApi';
import { SideBySideSvg } from '../../../shared/compare/SideBySideSvg';
import { ROW_H as CMP_ROW_H } from '../../../shared/compare/Bar';
import { CHANGE_LABEL, deltaText, toneOf } from '../../../shared/compare/rows';
import { HEADER_H } from '../../../shared/gantt/Header';
import { CurveSvg, legend as curveLegend } from '../../../shared/progress/CurveSvg';
import { pct } from '../../../shared/progress/format';
import type { CurvePoint, ProgressData } from '../../../shared/progress/progressApi';
import { dot } from '../../../shared/schedule/format';
import type { State } from '../exportState';
import { PageFrame, type PageMeta } from './PageFrame';
import { MAX_PAGES, rowBands } from './paginate';
import type { PageSet } from './PdfPreview';
import { bandSheet, headBox, sheetSub, STOP_OTHER, tablePlan, type Col } from './TablePages';

/** 범례 한 칸의 폭(견본 20 + 글). */
const itemW = (t: string) => 22 + [...t].reduce((n, ch) => n + (/[가-힣]/.test(ch) ? 10 : 6), 0) + 12;
const xsOf = (texts: string[]) => texts.reduce<number[]>((acc, t) => [...acc, acc[acc.length - 1] + itemW(t)], [0]);

/** 범례(SVG): [글, 견본]. 견본은 그림과 같은 class 로 그린다(공정률 범례 견본 CSS 는 shared 에 없다). */
function Legend({ items }: { items: [string, (x: number) => ReactNode][] }) {
  const xs = xsOf(items.map(([t]) => t));
  return (
    <svg className="xp-legend" width={xs[xs.length - 1]} height={14} aria-label="범례">
      {items.map(([t, draw], i) => (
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

// ── 공정률 ──
const SWATCH: Record<string, (x: number) => ReactNode> = {
  'is-plan': (x) => <line className="pg-line-plan" x1={x} x2={x + 16} y1={7} y2={7} />,
  'is-actual': (x) => <line className="pg-line-actual" x1={x} x2={x + 16} y1={7} y2={7} />,
  'is-forecast': (x) => <line className="pg-line-forecast" x1={x} x2={x + 16} y1={7} y2={7} />,
  'is-bar-plan': (x) => <rect className="pg-bar-plan" x={x + 3} y={2} width={10} height={10} />,
  'is-bar-actual': (x) => <rect className="pg-bar-actual" x={x + 3} y={2} width={10} height={10} />,
};

/** 차이(%p) = 실적 누계 − 계획 누계(소수 1자리 — 서버 엑셀 책과 같은 값). 실적이 없으면 빈 칸. */
const gapOf = (p: CurvePoint) => (p.actual_cum === null ? '' : pct(Math.round((p.actual_cum - p.plan_cum) * 10) / 10));

const PROGRESS_COLS: Col<CurvePoint>[] = [
  { key: 'date', header: '기간', width: 140, text: (p) => dot(p.date) },
  { key: 'plan', header: '계획 누계(%)', width: 130, right: true, text: (p) => pct(p.plan_cum) },
  { key: 'actual', header: '실적 누계(%)', width: 130, right: true, text: (p) => (p.actual_cum === null ? '' : pct(p.actual_cum)) },
  { key: 'gap', header: '차이(%p)', width: 110, right: true, text: gapOf },
];

/** 공정률: 1쪽 S-커브, 2쪽부터 기간별 표(쪽마다 머리줄). */
export function progressPages(data: ProgressData, name: string, s: State): PageSet {
  const o = s.options;
  const items = curveLegend(data.unit).map(([t, k]): [string, (x: number) => ReactNode] => [t, SWATCH[k]]);
  const legendW = xsOf(items.map(([t]) => t)).at(-1)!;
  const sub = sheetSub(o, [
    `${data.unit === 'week' ? '주' : '월'} 단위`, `v${data.version}`, `기준일 ${dot(data.data_date)}${data.data_date_assumed ? ' (오늘로 가정)' : ''}`,
    `계획 ${pct(data.plan_now)}% · 실적 ${pct(data.actual_now)}%`,
  ]);
  const p = tablePlan(headBox(o, sub, legendW), PROGRESS_COLS, data.curve, 1);
  if ('stop' in p) return { total: 0, box: p.box, render: () => null, ...p.stop };
  const { box } = p;
  const total = 1 + p.bands.length;
  const meta = (n: number, printedAt: string): PageMeta => ({
    title: `${name} — 공정률${n > 1 ? ' · 기간별 표' : ''}`, sub, n, total, printedAt, legend: n === 1 ? <Legend items={items} /> : undefined,
  });
  return {
    total, box, note: p.note,
    render: (n, printedAt) => (
      <PageFrame box={box} meta={meta(n, printedAt)} mono={o.mono} headFoot={o.headFoot}>
        {n === 1 ? <CurveSvg data={data} width={box.innerW} height={box.innerH} /> : bandSheet(p, n - 2, undefined, '기간별 자료가 없습니다')}
      </PageFrame>
    ),
  };
}

// ── 비교 ──
/** 나란한 간트 판의 머리 높이: 안 이름 줄(export.css 에서 28px 로 고정) + 날짜 머리 + 밑줄 1px. */
export const SBS_HEAD = 28 + HEADER_H + 1;
/** 두 판 사이(.cmp-sbs gap). */
const SBS_GAP = 8;
/** 판 하나가 이보다 좁으면 이름 칸 + 차트 칸이 들지 않는다. */
const MIN_PANE = 160;

/** 서버 비교 응답의 칸에는 그 안의 계산에서 크리티컬인가(critical)가 실려 온다(화면 타입에는 없다). */
type Cell = RowCell & { critical?: boolean };

/** 크리티컬 바뀜 글(서버 비교 책과 같은 글). 한쪽에만 있거나 같으면 빈 글. */
export function criticalChange(r: RowOut): string {
  const b = r.base as Cell | null, o = r.other as Cell | null;
  if (!b || !o || b.critical === undefined || o.critical === undefined || b.critical === o.critical) return '';
  return o.critical ? '크리티컬이 됨' : '크리티컬에서 빠짐';
}

/** 달라진 작업: 날짜가 달라졌거나(change 가 same 아님) 크리티컬이 바뀐 줄, 비교 API 의 차례 — 서버 비교 책과 같은 줄 집합. */
export const changedRows = (rows: RowOut[]) => rows.filter((r) => r.change !== 'same' || criticalChange(r) !== '');

const day = (c: RowCell | null, k: 'start' | 'finish') => (c ? dot(c[k]) : '');
const DIFF_COLS: Col<RowOut>[] = [
  { key: 'id', header: 'ID', width: 80, text: (r) => r.activity_id },
  { key: 'name', header: '작업', width: 220, text: (r) => r.name },
  { key: 'bs', header: '기준 시작', width: 90, text: (r) => day(r.base, 'start') },
  { key: 'bf', header: '기준 종료', width: 90, text: (r) => day(r.base, 'finish') },
  { key: 'os', header: '견줄 시작', width: 90, text: (r) => day(r.other, 'start') },
  { key: 'of', header: '견줄 종료', width: 90, text: (r) => day(r.other, 'finish') },
  { key: 'sd', header: '시작 차이', width: 80, right: true, text: (r) => deltaText(r.start_delta), tone: (r) => toneOf(r.start_delta) },
  { key: 'fd', header: '종료 차이', width: 80, right: true, text: (r) => deltaText(r.finish_delta), tone: (r) => toneOf(r.finish_delta) },
  { key: 'ch', header: '바뀜', width: 96, text: (r) => CHANGE_LABEL[r.change] },
  { key: 'cr', header: '크리티컬 바뀜', width: 120, text: criticalChange },
];

/** 범례(SVG — 비교 막대와 같은 class): 기준 · 당겨짐 · 밀림 · 기간만 바뀜 · 새로 생김. */
const bar = (cls: string) => (x: number) => <rect className={`cmp-bar ${cls}`} x={x + 1} y={3} width={14} height={8} rx={2} />;
const CMP_ITEMS: [string, (x: number) => ReactNode][] = [
  ['기준', bar('is-base')], ['당겨짐', bar('pulled')], ['밀림', bar('pushed')], ['기간만 바뀜', bar('duration')], ['새로 생김', bar('added')],
];
const CMP_LEGEND_W = xsOf(CMP_ITEMS.map(([t]) => t)).at(-1)!;

/** 비교: 나란한 간트 쪽들(모든 줄 — 줄을 rowBands 로, 폭은 한 장에 맞춤) 뒤에 달라진 작업 표 쪽들. */
export function comparePages(data: CompareOut, name: string, s: State): PageSet {
  const o = s.options;
  const changed = changedRows(data.rows);
  const sub = sheetSub(o, [`기준 ${data.base.label} ↔ 비교 ${data.other.label}`, `달라진 작업 ${changed.length}개`]);
  const box = headBox(o, sub, CMP_LEGEND_W);
  const paneW = (box.innerW - SBS_GAP) / 2;
  const per = Math.floor((box.innerH - SBS_HEAD) / CMP_ROW_H);
  if (paneW < MIN_PANE || per < 1) return { total: 0, box, render: () => null, cannot: 'narrow', why: STOP_OTHER.narrow };
  const sbs = rowBands(data.rows.length, per);
  if (sbs.length > MAX_PAGES) return { total: 0, box, render: () => null, tooMany: sbs.length, why: STOP_OTHER.tooMany };
  const p = tablePlan(box, DIFF_COLS, changed, sbs.length);
  if ('stop' in p) return { total: 0, box, render: () => null, ...p.stop };
  const total = sbs.length + p.bands.length;
  const meta = (n: number, printedAt: string): PageMeta => ({
    title: `${name} — 비교${n > sbs.length ? ' · 날짜나 크리티컬이 달라진 작업' : ''}`, sub, n, total, printedAt, legend: <Legend items={CMP_ITEMS} />,
  });
  return {
    total, box, note: p.note,
    render: (n, printedAt) => (
      <PageFrame box={box} meta={meta(n, printedAt)} mono={o.mono} headFoot={o.headFoot}>
        {n <= sbs.length ? (
          <SideBySideSvg data={data} rows={data.rows.slice(sbs[n - 1].first, sbs[n - 1].last + 1)} width={paneW} />
        ) : (
          bandSheet(p, n - sbs.length - 1, (r) => r.activity_id, '날짜나 크리티컬이 달라진 작업이 없습니다')
        )}
      </PageFrame>
    ),
  };
}
