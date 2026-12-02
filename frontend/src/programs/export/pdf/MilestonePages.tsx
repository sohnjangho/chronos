// 인쇄용 PDF 의 마일스톤 쪽(설계 6절 · 7절 · 시안2_PDF.png): 1쪽 = 한 문장 → 차트(창과 같은 FlowSvg) → 표. 표가 넘치면 다음 쪽으로(묶음 머리 줄 · 칸 이름 줄 되풀이).
// 마지막 표 쪽의 끝(들지 않으면 한 쪽 더)에 지연 분석 상자(서버 summary.focus_id 의 줄 — 다시 고르지 않는다, 판정 P9) → 상태 범례 한 줄.
// 값·글은 마일스톤 읽기 API(서버 계산)를 보이는 모양으로만 바꾼다(화면 글은 shared/milestones/format). 차트 높이는 차트 셈 함수가 돌려준 값(판정 P5)으로 쪽을 나눈다.
import type { CSSProperties } from 'react';
import { flowSpan, layoutGroups } from '../../../shared/milestones/flow';
import { FlowSvg, Legend } from '../../../shared/milestones/FlowSvg';
import { COL, dash, daysLeftText, forecastText, GROUP_HEAD, LEGEND, mdDot, STATUS_LEGEND, TITLE, TONE, whyBoxTitle } from '../../../shared/milestones/format';
import type { MilestoneRow, MilestonesData } from '../../../shared/milestones/milestonesApi';
import { WhyBody } from '../../../shared/milestones/WhyBody';
import { dot } from '../../../shared/schedule/format';
import type { Options, State } from '../exportState';
import { textW } from './GanttPages';
import { PageFrame, type PageMeta } from './PageFrame';
import type { Band } from './paginate';
import type { PageSet } from './PdfPreview';
import { headBox, sheetSub, STOP_OTHER, TableSheet, TG_H, TH_H, TR_H, type Col, type ColGroup } from './TablePages';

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

/** 줄 띠: 줄을 차례로 쌓아 쪽(1쪽 자리 room1, 그 뒤 roomN)에 드는 데까지. 1쪽에 첫 줄도 들지 않으면 1쪽은 빈 띠(표는 2쪽부터), 그 뒤 쪽은 적어도 한 줄. */
function heightBands(rows: number, hOf: (n: number) => number, room1: number, roomN: number): Band[] {
  if (rows <= 0) return [{ first: 0, last: -1 }];
  const bands: Band[] = [];
  let first = 0, used = 0, room = room1;
  for (let n = 0; n < rows; n++) {
    if (used + hOf(n) > room && (n > first || bands.length === 0)) {
      bands.push({ first, last: n - 1 });
      first = n;
      used = 0;
      room = roomN;
    }
    used += hOf(n);
  }
  return [...bands, { first, last: rows - 1 }];
}

/**
 * 쪽 나눔. 머리 = 칸 이름 줄 + 묶음 머리 줄(TH_H + TG_H). 1쪽 표 자리 = innerH − (한 문장 + 차트 + 간격 둘) − 머리, 그 뒤 쪽 = innerH − 머리.
 * 줄 높이는 줄마다(heights — msRowHeights 가 접힐 줄 수로 센 값, 없으면 모두 TR_H): 모두 TR_H 이면 1쪽 줄 수 = floor(1쪽 자리 / TR_H).
 * 꼬리(지연 분석 상자 + 범례 줄)가 마지막 표 쪽에 들면 그 쪽, 아니면 표 없는 쪽을 하나 더. 줄이 없으면 빈 띠 하나(표 자리에 MS_EMPTY 한 줄).
 */
export function planMilestonePages(i: { rows: number; innerH: number; flowH: number; why: boolean; heights?: readonly number[] }): { bands: Band[]; whyOn: number; total: number } {
  const head = TH_H + TG_H;
  const hOf = (n: number) => i.heights?.[n] ?? TR_H;
  const lead = MS_SENT_H + i.flowH + 2 * MS_GAP;
  const tail = (i.why ? MS_WHY_H + MS_GAP : 0) + MS_LEGEND_H + MS_GAP;
  const bands = heightBands(i.rows, hOf, i.innerH - lead - head, i.innerH - head);
  const b = bands[bands.length - 1];
  let body = 0;
  for (let n = b.first; n <= b.last; n++) body += hOf(n);
  const tableH = i.rows <= 0 ? head + TR_H : b.last >= b.first ? head + body : 0;
  const used = (bands.length === 1 ? lead : 0) + tableH;
  const whyOn = used + tail <= i.innerH ? bands.length : bands.length + 1;
  return { bands, whyOn, total: whyOn };
}

const deltaTone = (d: number | null) => (d === null || d === 0 ? '' : d > 0 ? 'is-bad' : 'is-good');

/**
 * 창의 표 가 꼴과 같은 11칸 · 같은 차례(칸 이름 COL · 묶음 머리 GROUP_HEAD — 화면과 같은 상수). 글은 서버 값 그대로(null 은 「—」, kind 를 보지 않는다),
 * 기한 쪽 차이의 색은 수(deadline_delta)의 부호 — 글이 「초과/여유」를 말하므로 색만으로 말하지 않는다. Plan 쪽 차이는 회색(화면과 같다).
 * 폭(합 1,046 — A4 가로 안쪽 1,047 에 줄이지 않고 든다, 더 좁은 종이면 TableSheet 가 통째로 줄인다):
 * 수 · 상태 · 날짜 · 크리티컬 칸은 접지 않고(nowrap — 낱말 가운데서 끊기지 않게) 세 자리 일수(「▲ 지연 전망 · 123일」 · 「+123일 초과」 ·
 * 「123일 지남」)가 아래 어림(상한)으로 한 줄에 드는 폭. 이름 · 기한 종류 · 사유는 자르지 않고 띄어쓰기에서 접는다(wrap — R-20 · R-31,
 * 종이에는 풀이가 없다). 남는 폭은 이름 150 · 사유 186 으로 나눈다.
 */
const COLS: Col<MilestoneRow>[] = [
  { key: 'status', header: COL.status, width: 140, text: (r) => `${r.glyph} ${r.status_text}`, tone: (r) => `xp-ms-st ${TONE[r.status]}` },
  { key: 'name', header: COL.name, width: 150, wrap: true, text: (r) => r.name, tone: () => 'xp-ms-name' },
  { key: 'kind', header: COL.kind, width: 86, wrap: true, text: (r) => r.kind_label },
  { key: 'forecast', header: COL.forecast, width: 76, text: forecastText },
  { key: 'deadline', header: COL.deadline, width: 56, text: (r) => mdDot(r.deadline) },
  {
    key: 'deadlineDelta', header: COL.delta, label: `${COL.deadlineDelta} ${COL.delta}`, width: 82, right: true,
    text: (r) => dash(r.deadline_delta_text), tone: (r) => deltaTone(r.deadline_delta),
  },
  { key: 'plan', header: COL.plan, width: 56, text: (r) => mdDot(r.plan) },
  { key: 'planDelta', header: COL.delta, label: `${COL.planDelta} ${COL.delta}`, width: 82, right: true, text: (r) => dash(r.plan_delta_text), tone: () => 'xp-ms-plan' },
  { key: 'left', header: COL.left, width: 72, right: true, text: daysLeftText },
  { key: 'critical', header: COL.critical, width: 60, text: (r) => (r.critical ? COL.critical : ''), tone: () => 'xp-ms-crit' },
  { key: 'reason', header: COL.reason, width: 186, wrap: true, text: (r) => r.reason_full }, // 종이에는 풀이가 없다 — 60자로 자른 reason 이 아니라 전문
];
const TABLE_W = COLS.reduce((n, c) => n + c.width, 0);
const colAt = (key: string) => COLS.findIndex((c) => c.key === key);
/** 묶음 머리 둘: 「◇ 기한 대비」(기한 · 차이) · 「─ Plan 대비」(Plan · 차이). */
const GROUPS: ColGroup[] = [
  { label: GROUP_HEAD.deadline, from: colAt('deadline'), span: 2, tone: 'is-deadline' },
  { label: GROUP_HEAD.plan, from: colAt('plan'), span: 2, tone: 'is-plan' },
];

/** .xp-tbl 의 글 11px · 줄 높이 14px · 칸 좌우 여백 6 + 6(export.css 와 같은 값). */
const CELL_PX = 11, CELL_LINE = 14, CELL_PAD = 12;
/** 글자 하나의 폭 어림(em, 굵은 글 기준의 상한): 띄어쓰기 0.35 · 숫자와 「. , : ; ( ) + - / %」 0.65 · 그 밖 ASCII(대문자 · 굵은 영문) 0.8 · 한글 · 모양 글자 · 가운뎃점 1. */
const emOf = (ch: string) => (ch === ' ' ? 0.35 : /[0-9.,:;()+\-/%]/.test(ch) ? 0.65 : ch.charCodeAt(0) < 128 ? 0.8 : 1);
/** 글 폭 어림(px) — 늘 실제보다 넓게: 모자라게 세면 접힌 줄이 쪽 밖으로 밀리고, 넉넉하면 자리가 남을 뿐이다. 시험이 nowrap 칸의 폭도 이것으로 잰다. */
export const msTextW = (t: string) => [...t].reduce((n, ch) => n + emOf(ch), 0) * CELL_PX;

/** 띄어쓰기에서만 접을 때(word-break: keep-all)의 줄 수 어림. 칸보다 긴 낱말은 그 안에서 접힌다(overflow-wrap: anywhere). */
function linesOf(text: string, width: number): number {
  const room = width - CELL_PAD, space = msTextW(' ');
  let lines = 1, used = 0;
  for (const word of text.split(' ')) {
    const w = msTextW(word);
    if (used > 0 && used + space + w <= room) {
      used += space + w;
      continue;
    }
    if (used > 0) lines += 1;
    const extra = Math.max(0, Math.ceil(w / room) - 1);
    lines += extra;
    used = w - extra * room;
  }
  return lines;
}

/**
 * 줄마다의 높이: 접는 칸(이름 · 기한 종류 · 사유) 가운데 가장 많은 줄 수 n 으로 n × CELL_LINE + 한 줄 줄의 위아래 여백(TR_H − CELL_LINE) —
 * 한 줄이면 TR_H, 접힌 줄도 같은 여백이라 둘째 줄이 줄 경계선에 닿지 않는다. 표는 줄을 이 높이로 그리고(TableSheet heights) 쪽 나눔도 이 값으로 센다.
 * 어림이 상한이라 그린 글은 이 안에 든다.
 */
export function msRowHeights(rows: MilestoneRow[]): number[] {
  const wraps = COLS.filter((c) => c.wrap);
  return rows.map((r) => Math.max(...wraps.map((c) => linesOf(c.text(r), c.width))) * CELL_LINE + (TR_H - CELL_LINE));
}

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
  const heights = msRowHeights(rows);
  const p = planMilestonePages({ rows: rows.length, innerH: box.innerH, flowH, why: focus !== null, heights });
  const k = Math.min(1, box.innerW / TABLE_W);
  const meta = (n: number, printedAt: string): PageMeta => ({
    title: `${d.name} — ${TITLE}`, sub, n, total: p.total, printedAt, legend: n === 1 && legendOn ? <Legend /> : undefined,
  });
  const table = (n: number) => {
    const b = p.bands[n - 1];
    if (!b || (b.last < b.first && rows.length > 0)) return null;
    // 줄인 표(transform)는 자리가 줄지 않는다 — 다음 덩이가 줄인 표 바로 아래 오게 자리도 같은 배율로(쪽 나눔은 줄이기 전 높이로 넉넉히 셌다)
    const h = (TH_H + TG_H + (rows.length === 0 ? TR_H : heights.slice(b.first, b.last + 1).reduce((a, x) => a + x, 0))) * k;
    return (
      <div style={{ height: h }}>
        <TableSheet cols={COLS} rows={rows.slice(b.first, b.last + 1)} k={k} idOf={(r) => r.id} empty={MS_EMPTY} groups={GROUPS} heights={heights.slice(b.first, b.last + 1)} />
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
