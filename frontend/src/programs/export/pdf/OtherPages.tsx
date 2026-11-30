// 인쇄용 PDF 의 공정률·비교 쪽(설계 5절). 공정률: 1쪽 S-커브(CurveSvg), 2쪽부터 기간별 표(기간·계획 누계·실적 누계·차이).
// 비교: 나란한 간트 쪽들(SideBySideSvg — 줄을 rowBands 로, 폭은 한 장에 맞춤) + 달라진 작업 표 쪽들.
// 값은 서버(공정률 API · 비교 API)의 것을 보이는 모양으로만 바꾼다.
import type { ReactNode } from 'react';
import { CurveSvg, legend as curveLegend } from '../../../shared/progress/CurveSvg';
import { pct } from '../../../shared/progress/format';
import type { CurvePoint, ProgressData } from '../../../shared/progress/progressApi';
import { dot } from '../../../shared/schedule/format';
import type { State } from '../exportState';
import { PageFrame, type PageMeta } from './PageFrame';
import type { PageSet } from './PdfPreview';
import { bandSheet, headBox, sheetSub, tablePlan, type Col } from './TablePages';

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
