// 인쇄용 PDF 의 마일스톤 쪽(설계 6절 · 시안2_PDF.png): 1쪽 = 한 문장 → 차트(창과 같은 FlowSvg) → 표. 표가 넘치면 다음 쪽으로(머리 줄 되풀이).
// 마지막 표 쪽의 끝(들지 않으면 한 쪽 더)에 지연 분석 상자(서버 summary.focus_id 의 줄 — 다시 고르지 않는다, 판정 P9) → 상태 범례 한 줄.
// 값·글은 마일스톤 읽기 API(서버 계산)를 보이는 모양으로만 바꾼다(화면 글은 shared/milestones/format). 차트 높이는 차트 셈 함수가 돌려준 값(판정 P5)으로 쪽을 나눈다.
import type { CSSProperties } from 'react';
import { flowSpan, layoutGroups } from '../../../shared/milestones/flow';
import { FlowSvg, Legend } from '../../../shared/milestones/FlowSvg';
import { COL, dash, daysLeftText, forecastText, LEGEND, mdDot, STATUS_LEGEND, TITLE, TONE, whyBoxTitle } from '../../../shared/milestones/format';
import type { MilestoneRow, MilestonesData } from '../../../shared/milestones/milestonesApi';
import { WhyBody } from '../../../shared/milestones/WhyBody';
import { dot } from '../../../shared/schedule/format';
import type { Options, State } from '../exportState';
import { textW } from './GanttPages';
import { PageFrame, type PageMeta } from './PageFrame';
import { rowBands, type Band } from './paginate';
import type { PageSet } from './PdfPreview';
import { headBox, sheetSub, STOP_OTHER, TableSheet, TH_H, TR_H, type Col } from './TablePages';

/** 1쪽 한 문장 띠 · 한 줄 차트 그림 · 상태 범례 줄 · 덩이 사이 간격(px). */
export const MS_SENT_H = 36, MS_FLOW_H = 180, MS_LEGEND_H = 20, MS_GAP = 8;
/** 많을 때 묶음 한 줄의 높이 — 화면 값(44). 28 에서는 이웃 줄 이름표가 겹친다(controller 판정, 사진으로 확인). FlowSvg 의 laneH 로 넘긴다. */
export const MS_LANE_H = 44;
/** 지연 분석 상자 안 한 줄(선행 작업 경로 한 줄 · 지연 표 한 줄 · 소제목 · ◇◆ 밑줄)의 높이 — export.css 가 --xp-ms-line 으로 받는다. */
export const MS_WHY_LINE = 16;
/** 서버가 싣는 선행 작업·지연 사건의 최대 수(backend programs/milestones/why.py CHAIN_MAX · DELAYS_MAX). */
const CHAIN_MAX = 6, DELAYS_MAX = 5;
/** 상자 테두리 1 + 안쪽 여백 8(위·아래 각각) · 제목 줄 18 + 아래 6. export.css 의 .xp-ms-box 와 같은 값. */
const BOX_EDGE = 1 + 8, BOX_TITLE = 18 + 6;
/** 지연 분석 상자 높이: 가장 많을 때(사슬 6줄 + 밑줄 · 지연 머리 + 5줄 + 열린 지연 사건 한 줄)도 잘리지 않게. 소제목은 한 줄 + 2. */
export const MS_WHY_H = 2 * BOX_EDGE + BOX_TITLE + MS_WHY_LINE + 2 + Math.max(CHAIN_MAX + 1, 1 + DELAYS_MAX + 1) * MS_WHY_LINE;

export const MS_EMPTY = '넣을 마일스톤이 없습니다';

/** 쪽에 넣을 줄: 「기한 없는 마일스톤(Plan 비교)도 넣기」를 끄면 Plan 줄을, 「완료한 것 넣기」를 끄면 완료한 줄을 뺀다(서버 차례 그대로). */
export function pdfRows(d: MilestonesData, o: Options): MilestoneRow[] {
  return d.rows.filter((r) => (o.msPlan || r.kind !== 'plan') && (o.msDone || !r.done));
}

/** 지연 분석 상자의 줄 = 서버 한 문장이 말한 줄(summary.focus_id). 화면은 다시 고르지 않는다 — 없거나 쪽에 넣지 않은 줄이면 null(상자 없음). */
export function whyRow(d: MilestonesData, rows: MilestoneRow[]): MilestoneRow | null {
  const id = d.summary.focus_id;
  return id === null ? null : (rows.find((r) => r.id === id) ?? null);
}

/**
 * 쪽 나눔. 1쪽 표 위 = 한 문장 + 차트 + 간격 둘 → 1쪽 줄 수 floor((innerH − 그것 − 머리 줄) / 줄 높이)(0 이면 표는 2쪽부터),
 * 그 뒤 쪽 floor((innerH − 머리 줄) / 줄 높이). 꼬리(지연 분석 상자 + 범례 줄)가 마지막 표 쪽에 들면 그 쪽, 아니면 표 없는 쪽을 하나 더.
 * 줄이 없으면 빈 띠 하나(표 자리에 MS_EMPTY 한 줄).
 */
export function planMilestonePages(i: { rows: number; innerH: number; flowH: number; why: boolean }): { bands: Band[]; whyOn: number; total: number } {
  const lead = MS_SENT_H + i.flowH + 2 * MS_GAP;
  const per1 = Math.max(0, Math.floor((i.innerH - lead - TH_H) / TR_H));
  const perN = Math.max(1, Math.floor((i.innerH - TH_H) / TR_H));
  const tail = (i.why ? MS_WHY_H + MS_GAP : 0) + MS_LEGEND_H + MS_GAP;
  const first: Band = { first: 0, last: Math.min(per1, i.rows) - 1 };
  const rest = i.rows > per1 ? rowBands(i.rows - per1, perN).map((b) => ({ first: b.first + per1, last: b.last + per1 })) : [];
  const bands = i.rows <= 0 ? [{ first: 0, last: -1 }] : [...(per1 > 0 ? [first] : [{ first: 0, last: -1 }]), ...rest];
  const b = bands[bands.length - 1];
  const tableH = i.rows <= 0 ? TH_H + TR_H : b.last >= b.first ? TH_H + (b.last - b.first + 1) * TR_H : 0;
  const used = (bands.length === 1 ? lead : 0) + tableH;
  const whyOn = used + tail <= i.innerH ? bands.length : bands.length + 1;
  return { bands, whyOn, total: whyOn };
}

const deltaTone = (d: number | null) => (d === null || d === 0 ? '' : d > 0 ? 'is-bad' : 'is-good');

/** 창의 표와 같은 칸(차례·글 — COL). 차이 칸은 서버 글(없으면 「—」), 색은 수(deadline_delta)의 부호. 폭은 A4 가로 안쪽(1047px)에 줄이지 않고 들게 — 더 좁은 종이면 TableSheet 가 통째로 줄인다. */
const COLS: Col<MilestoneRow>[] = [
  { key: 'st', header: COL.status, width: 130, text: (r) => `${r.glyph} ${r.status_text}`, tone: (r) => `xp-ms-st ${TONE[r.status]}` },
  { key: 'name', header: COL.name, width: 170, text: (r) => r.name, tone: () => 'xp-ms-name' },
  { key: 'kind', header: COL.kind, width: 78, text: (r) => r.kind_label },
  { key: 'deadline', header: COL.deadline, width: 56, text: (r) => mdDot(r.deadline) },
  { key: 'forecast', header: COL.forecast, width: 92, text: forecastText },
  { key: 'delta', header: COL.deadlineDelta, width: 82, right: true, text: (r) => dash(r.deadline_delta_text), tone: (r) => deltaTone(r.deadline_delta) },
  { key: 'left', header: COL.left, width: 58, right: true, text: daysLeftText },
  { key: 'plan', header: COL.plan, width: 64, text: (r) => mdDot(r.plan) },
  { key: 'crit', header: COL.critical, width: 58, text: (r) => (r.critical ? COL.critical : ''), tone: () => 'xp-ms-crit' },
  { key: 'reason', header: COL.reason, width: 258, text: (r) => r.reason },
];
const TABLE_W = COLS.reduce((n, c) => n + c.width, 0);

/** 머리의 차트 범례(FlowSvg Legend — 12px 글 + 견본 16 · 14 · 26 · 26 + 사이 5 · 칸 사이 14)의 폭 어림(머리 한 줄에 드는지 셈). */
const LEGEND_SAMPLE_W = [16, 14, 26, 26];
const LEGEND_W = LEGEND.reduce((n, t, i) => n + LEGEND_SAMPLE_W[i] + 5 + textW(t, 12), 0) + 3 * 14;

/** 한 문장 띠: 서버 headline + detail(한 줄 말줄임). */
function Sentence({ d }: { d: MilestonesData }) {
  const { headline, detail, tone } = d.summary;
  return (
    <div className={`xp-ms-sent is-${tone}`} style={{ height: MS_SENT_H }}>
      <b className="xp-ms-headline">{headline}</b>
      {detail && <span className="xp-ms-detail">{detail}</span>}
    </div>
  );
}

/** 지연 분석 상자: 제목(「▲ 이름 — 지연 분석」 · 「◐ 이름 — 여유 부족 분석」) + WhyBody compact(창의 지연 분석 판과 같은 부품). */
function WhyBox({ row, dataDate }: { row: MilestoneRow; dataDate: string }) {
  const late = row.status === 'late';
  return (
    <section className={`xp-ms-box ${late ? 'is-late' : 'is-tight'}`} style={{ height: MS_WHY_H, '--xp-ms-line': `${MS_WHY_LINE}px` } as CSSProperties}>
      <h3 className="xp-ms-box-title">{whyBoxTitle(row)}</h3>
      <WhyBody row={row} dataDate={dataDate} compact />
    </section>
  );
}

/** 마일스톤 쪽 묶음: 넣을 줄(pdfRows) · 차트 높이(한 줄이면 MS_FLOW_H, 많을 때 layoutGroups 값) · 쪽 나눔(planMilestonePages). */
export function milestonePages(d: MilestonesData, s: State): PageSet {
  const o = s.options;
  const rows = pdfRows(d, o);
  const focus = o.msWhy ? whyRow(d, rows) : null;
  const sub = sheetSub(o, [`기준일 ${dot(d.data_date)}${d.data_date_assumed ? ' (오늘로 가정)' : ''}`, `v${d.version}`]);
  // 놓을 줄이 없으면 차트를 그리지 않으니 머리의 차트 범례도 없다(최종 검토 F-M)
  const legendOn = rows.length > 0;
  const box = headBox(o, sub, legendOn ? LEGEND_W : 0);
  // 놓을 줄이 없으면 차트를 그리지 않는다(빈 축만 남은 그림 — 창도 한 문장만 보인다)
  const flowH = rows.length === 0 ? 0 : d.many ? layoutGroups(d, rows, flowSpan(d, 'all'), box.innerW, MS_LANE_H).height : MS_FLOW_H;
  if (MS_SENT_H + MS_GAP + flowH > box.innerH) return { total: 0, box, render: () => null, cannot: 'narrow', why: STOP_OTHER.narrow };
  const p = planMilestonePages({ rows: rows.length, innerH: box.innerH, flowH, why: focus !== null });
  const k = Math.min(1, box.innerW / TABLE_W);
  const meta = (n: number, printedAt: string): PageMeta => ({
    title: `${d.name} — ${TITLE}`, sub, n, total: p.total, printedAt, legend: n === 1 && legendOn ? <Legend /> : undefined,
  });
  const table = (n: number) => {
    const b = p.bands[n - 1];
    if (!b || (b.last < b.first && rows.length > 0)) return null;
    // 줄인 표(transform)는 자리가 줄지 않는다 — 다음 덩이가 줄인 표 바로 아래 오게 자리도 같은 배율로(쪽 나눔은 줄이기 전 높이로 넉넉히 셌다)
    const h = (TH_H + Math.max(1, b.last - b.first + 1) * TR_H) * k;
    return (
      <div style={{ height: h }}>
        <TableSheet cols={COLS} rows={rows.slice(b.first, b.last + 1)} k={k} idOf={(r) => r.id} empty={MS_EMPTY} />
      </div>
    );
  };
  return {
    total: p.total, box,
    render: (n, printedAt) => (
      <PageFrame box={box} meta={meta(n, printedAt)} mono={o.mono} headFoot={o.headFoot}>
        <div className="xp-ms-page" style={{ gap: MS_GAP }}>
          {n === 1 && <Sentence d={d} />}
          {n === 1 && flowH > 0 && <FlowSvg data={d} rows={rows} mode="all" width={box.innerW} height={d.many ? undefined : MS_FLOW_H} laneH={MS_LANE_H} />}
          {table(n)}
          {n === p.whyOn && focus && <WhyBox row={focus} dataDate={d.data_date} />}
          {n === p.whyOn && <p className="xp-ms-legend" style={{ height: MS_LEGEND_H }}>{STATUS_LEGEND}</p>}
        </div>
      </PageFrame>
    ),
  };
}
