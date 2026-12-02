// 마일스톤 차트의 셈(순수 함수): 기간 · 월 눈금 · x 좌표 · 이름표 단. 날짜는 서버 값을 놓기만 한다(다시 세지 않는다).
// 치수는 시안 2 의 timeline() 그대로. 축 높이·묶음 줄 높이는 인자(기본 = 화면 값) — PDF 는 그 인자로 낮춘다(판정 P5).
import { subLabel } from './format';
import type { MilestoneGroup, MilestoneRow, MilestonesData } from './milestonesApi';

export const PAD = 14, AXIS_Y = 262, TOP = 46, MAX_TIERS = 4, FLOW_H = AXIS_Y + 28; // 한 줄(시안 2 의 timeline())
export const GROUP_ROW = 44, GROUP_NAME_W = 200; // 많을 때: 묶음 한 줄의 높이 · 왼쪽 이름 칸
/** 좁은 꼴(다 · 라)의 한 줄 띠 높이(설계 5-2) — 이름표 단 0(layoutOne 의 maxTiers 0). */
export const BAND_H = 54;
/** 이름표 글 크기(px) — 한 줄 차트의 이름 · 둘째 줄 · 묶음 줄의 이름. 그리는 쪽도 이 값으로 쓴다(폭을 이 값으로 쟀다). */
export const NAME_PX = 13, SUB_PX = 12, LANE_PX = 11;
/**
 * 묶음 줄 이름표 단 사이(px)이자 이웃 묶음의 글 사이 빈 띠의 최소. 11px 글(Noto Sans KR)의 줄 상자는 약 16px —
 * 14 로는 위·아래 단의 글이 맞닿아 겹쳐 보였다(후속 고침). 글 상자 높이 NAME_PX(13) + 사이 4.
 */
export const LANE_STEP = NAME_PX + 4;
/** 묶음 줄 이름표 글 상자의 세로: 기준선 위 NAME_PX − 3 · 아래 3(높이 NAME_PX). */
const TEXT_UP = NAME_PX - 3, TEXT_DOWN = 3;

export interface Span { start: string; end: string }

const DAY = 86_400_000;
/** YYYY-MM-DD → UTC 날 번호. */
const dayNo = (d: string) => Date.UTC(Number(d.slice(0, 4)), Number(d.slice(5, 7)) - 1, Number(d.slice(8, 10))) / DAY;
const iso = (n: number) => new Date(n * DAY).toISOString().slice(0, 10);
/** 그 해 그 달(0부터, 넘쳐도 된다)의 1일 · 말일. */
const firstOf = (y: number, m0: number) => Date.UTC(y, m0, 1) / DAY;
const lastOf = (y: number, m0: number) => Date.UTC(y, m0 + 1, 0) / DAY;
const ym = (d: string) => [Number(d.slice(0, 4)), Number(d.slice(5, 7)) - 1] as const;

/** all = 일정 시작이 든 달 1일 ~ 완료가 든 달 말일 · next3 = 기준일이 든 달 1일 ~ 석 달 뒤 달의 말일. */
export function flowSpan(d: Pick<MilestonesData, 'span' | 'data_date'>, mode: 'all' | 'next3'): Span {
  if (mode === 'next3') {
    const [y, m] = ym(d.data_date);
    return { start: iso(firstOf(y, m)), end: iso(lastOf(y, m + 3)) };
  }
  const [y0, m0] = ym(d.span.start);
  const [y1, m1] = ym(d.span.finish);
  return { start: iso(firstOf(y0, m0)), end: iso(lastOf(y1, m1)) };
}

/** 기간 안의 달마다 1일. 글 「3월」, 1월은 해를 붙여 「2028.1월」. */
export function monthTicks(span: Span): { date: string; label: string }[] {
  const out: { date: string; label: string }[] = [];
  const end = dayNo(span.end);
  const [y, m0] = ym(span.start);
  let m = firstOf(y, m0) < dayNo(span.start) ? m0 + 1 : m0;
  for (let n = firstOf(y, m); n <= end; m += 1, n = firstOf(y, m)) {
    const date = iso(n), mm = Number(date.slice(5, 7));
    out.push({ date, label: mm === 1 ? `${date.slice(0, 4)}.1월` : `${mm}월` });
  }
  return out;
}

/** 기간 안에서 선형. 기간 밖의 날은 그 값 그대로(그리는 쪽이 [left + PAD, w − PAD] 밖을 뺀다). 하루 기간도 0 으로 나누지 않는다. */
export function xOf(span: Span, w: number, day: string, left = 0): number {
  const a = dayNo(span.start);
  return left + PAD + ((dayNo(day) - a) / Math.max(1, dayNo(span.end) - a)) * (w - left - 2 * PAD);
}

/**
 * 글 폭 어림(넉넉하게): ASCII 는 size × 0.6, 그 밖(한글 · ▲◐◇◆→· 같은 기호)은 size.
 * 기호를 0.6 으로 재면 상자가 실제 글보다 좁아 이름표가 닿았다(후속 고침).
 */
export const labelW = (text: string, size: number) =>
  [...text].reduce((sum, ch) => sum + (ch.charCodeAt(0) < 0x80 ? size * 0.6 : size), 0);

export interface Mark {
  row: MilestoneRow;
  /** ◇ 기한(없으면 Plan, 둘 다 없으면 null) · ◆ 예측. 기간 밖이면 끝(left + PAD 또는 w − PAD)으로 자르고 xpCut·xfCut 를 켠다. */
  xp: number | null;
  xf: number;
  xpCut: boolean;
  xfCut: boolean;
  tier: number | null;
  side: 'right' | 'left';
  name: string;
  sub: string;
  /** 이름표 글의 x(side right 면 text-anchor start, left 면 end). 글은 늘 [left + PAD, w − 4] 안 — 오른쪽이면 R − tx, 왼쪽이면 tx − L 폭 안으로 줄여 그린다. */
  tx: number;
  /** 이름표 상자(잘리지 않은 표식 + 이름표 글)의 가로 범위 — 겹침 셈에 쓴 값. 잘린 표식까지의 선은 넣지 않는다. */
  L: number;
  R: number;
  /** 이름표 자리가 없는 위험한 줄(지연 전망·여유 부족): 점 대신 모양 글자(▲/◐)만 남긴다(이름은 올리면). */
  glyphOnly: boolean;
}

const inside = (span: Span, d: string) => dayNo(d) >= dayNo(span.start) && dayNo(d) <= dayNo(span.end);
const risky = (r: MilestoneRow) => r.status === 'late' || r.status === 'tight';

/** 놓을 줄: 끝난 줄은 실적(◆)이 기간 안일 때만 · 안 끝난 줄은 [◇, ◆] 구간이 기간과 겹칠 때(창을 가로질러도). */
function shownIn(span: Span, r: MilestoneRow): boolean {
  if (r.done || r.promise === null) return inside(span, r.forecast);
  const a = dayNo(r.promise), b = dayNo(r.forecast);
  return Math.min(a, b) <= dayNo(span.end) && Math.max(a, b) >= dayNo(span.start);
}

type Label = Pick<Mark, 'side' | 'tx' | 'L' | 'R'>;

/**
 * 이름표 자리 — 잘리지 않은 표식 xs(없으면 창 가운데)를 기준으로: 오른쪽에 들어가면 오른쪽, 왼쪽에 들어가면
 * (글이 left + PAD 안) 왼쪽, 어느 쪽도 아니면 그릴 수 있는 폭 [left + PAD, w − 4] 안으로 조인 오른쪽.
 * 상자 [L, R] 는 그 표식과 이름표 글만 — 잘린 표식까지의 선은 넣지 않는다(단을 막지 않게).
 */
function labelAt(xs: number[], lw: number, w: number, left: number): Label {
  const min = left + PAD, max = w - 4;
  const lo = Math.min(...xs) - 8, hi = Math.max(...xs) + 8;
  if (hi + 4 + lw < max) return { side: 'right', tx: hi + 4, L: lo, R: hi + 4 + lw };
  if (lo - 4 - lw >= min) return { side: 'left', tx: lo - 4, L: lo - 4 - lw, R: hi };
  const tx = Math.max(min, Math.min(hi + 4, max - lw));
  return { side: 'right', tx, L: Math.min(lo, tx), R: Math.min(max, tx + lw) };
}

/**
 * 놓을 줄(shownIn)을 min(◇, ◆) 차례로 놓는다. 기간 밖 표식은 끝으로 자르고 xpCut·xfCut 로 표시한다 —
 * 그래서 좌표는 늘 [left + PAD, w − PAD] 안이다(Review Focus 5). 이름표는 labelAt.
 */
function place(rows: MilestoneRow[], span: Span, w: number, left: number, width: (name: string, sub: string) => number): Mark[] {
  const clip = (x: number) => Math.min(w - PAD, Math.max(left + PAD, x));
  const marks = rows.filter((r) => shownIn(span, r)).map((row): Mark => {
    const rf = xOf(span, w, row.forecast, left);
    const rp = row.promise === null ? null : xOf(span, w, row.promise, left);
    const xf = clip(rf), xp = rp === null ? null : clip(rp);
    const xfCut = xf !== rf, xpCut = rp !== null && xp !== rp;
    const kept = [...(xfCut ? [] : [xf]), ...(xp === null || xpCut ? [] : [xp])];
    const name = `${row.glyph} ${row.name}`, sub = subLabel(row);
    const at = labelAt(kept.length ? kept : [(left + PAD + w - PAD) / 2], width(name, sub) + 4, w, left);
    return { row, xp, xf, xpCut, xfCut, tier: null, name, sub, ...at, glyphOnly: false };
  });
  return marks.sort((a, b) => Math.min(a.xp ?? a.xf, a.xf) - Math.min(b.xp ?? b.xf, b.xf));
}

/**
 * 한 줄 차트: 이름표는 「그 단의 마지막 R < L − 12」인 첫 단에, maxTiers(기본 MAX_TIERS)를 넘으면 tier = null —
 * 위험한 줄은 모양 글자만(glyphOnly), 나머지는 점만. maxTiers 0 이면 이름표 없이 모두 축 위(띠).
 * tierGap 은 축 높이에 맞춘 단 간격(0 이상).
 */
export function layoutOne(
  rows: MilestoneRow[], span: Span, w: number, axisY = AXIS_Y, maxTiers = MAX_TIERS,
): { marks: Mark[]; tiers: number; tierGap: number } {
  const ends: number[] = [];
  const marks = place(rows, span, w, 0, (name, sub) => Math.max(labelW(name, NAME_PX), labelW(sub, SUB_PX))).map((mark) => {
    let k = ends.findIndex((r) => r < mark.L - 12);
    if (k < 0 && ends.length < maxTiers) k = ends.length;
    if (k >= 0) ends[k] = mark.R;
    return { ...mark, tier: k < 0 ? null : k, glyphOnly: k < 0 && risky(mark.row) };
  });
  const tierGap = Math.max(0, Math.min(60, (axisY - TOP - 36) / Math.max(1, ends.length - 1)));
  return { marks, tiers: ends.length, tierGap };
}

export interface GroupLane { group: MilestoneGroup; y: number; marks: (Mark & { below: boolean })[] }

/** 묶음 줄 이름표 글의 기준선 y: 위면 줄 위로, 아래면 줄 아래로 — 둘째 단(tier 1)은 LANE_STEP 더 떨어진다. 그리는 쪽도 이 함수로. */
export const laneLabelY = (y: number, below: boolean, tier: number) =>
  below ? y + 8 + LANE_PX + tier * LANE_STEP : y - 9 - tier * LANE_STEP;

/** 묶음 줄의 이름표 자리: 위 0 · 아래 0 · 위 1 · 아래 1 차례(시안처럼 위·아래로 번갈아). [below, tier]. */
const LANE_SLOTS = [[false, 0], [true, 0], [false, 1], [true, 1]] as const;

interface Box { x0: number; x1: number; y0: number; y1: number }
/** 줄 y = 0 기준의 이름표 상자: 가로 [L, R](표식 + 글), 세로는 글 상자. */
const slotBox = (m: Mark, below: boolean, tier: number): Box => {
  const ly = laneLabelY(0, below, tier);
  return { x0: m.L, x1: m.R, y0: ly - TEXT_UP, y1: ly + TEXT_DOWN };
};
/** 가로로 8 넘게 떨어져 있지 않고 세로로 겹치면 닿는다. */
const hits = (a: Box, b: Box) => a.x0 < b.x1 + 8 && b.x0 < a.x1 + 8 && a.y0 < b.y1 && b.y0 < a.y1;

/** 한 묶음 줄의 표식 · 이름표 자리 · 줄 위·아래로 글이 차지하는 깊이(up · down, 글이 없으면 0). */
function laneMarks(rows: MilestoneRow[], span: Span, w: number) {
  const boxes: Box[] = [];
  const marks = place(rows, span, w, GROUP_NAME_W, (name) => labelW(name, LANE_PX)).map((mark) => {
    if (!risky(mark.row)) return { ...mark, below: false };
    const s = LANE_SLOTS.findIndex(([below, tier]) => !boxes.some((b) => hits(b, slotBox(mark, below, tier))));
    if (s < 0) return { ...mark, below: false, glyphOnly: true };
    const [below, tier] = LANE_SLOTS[s];
    boxes.push(slotBox(mark, below, tier));
    return { ...mark, below, tier };
  });
  const glyphTop = marks.some((m) => m.glyphOnly) ? TEXT_UP - laneLabelY(0, false, 0) : 0; // 모양 글자는 위 0 자리에
  return { marks, up: Math.max(0, glyphTop, ...boxes.map((b) => -b.y0)), down: Math.max(0, ...boxes.map((b) => b.y1)) };
}

/**
 * 많을 때: 묶음마다 한 줄. 이름표(한 줄, name)는 지연 전망·여유 부족 줄만 — 위·아래 단을 둘씩까지, 그 묶음 줄에 이미 놓인
 * 어느 이름표 글 상자와도 닿지 않는 첫 자리에. 네 자리 모두 닿으면 모양 글자만(glyphOnly). 나머지 줄은 점만(tier = null).
 * 줄 사이 = max(row, 위 줄 아래 글 깊이 + LANE_STEP + 아래 줄 위 글 높이) — 이웃 묶음의 글 사이에 LANE_STEP 이상 빈 띠.
 * 줄마다의 y · 전체 높이 · 묶음 사이 구분선 y(dividers, 그 빈 띠의 가운데)를 돌려준다.
 * 이름표가 없으면 예전 그대로 y = 20 + i × row, height = 20 + n × row + 28.
 */
export function layoutGroups(d: MilestonesData, rows: MilestoneRow[], span: Span, w: number, row = GROUP_ROW): { lanes: GroupLane[]; height: number; dividers: number[] } {
  const laid = d.groups.map((group) => ({ group, ...laneMarks(rows.filter((r) => r.group === group.code), span, w) }));
  const lanes: GroupLane[] = [], dividers: number[] = [];
  let y = 0;
  laid.forEach((l, i) => {
    if (i === 0) y = Math.max(20, l.up + 1);
    else {
      const prev = laid[i - 1], bottom = y + prev.down;
      y += Math.max(row, prev.down + LANE_STEP + l.up);
      dividers.push((bottom + y - l.up) / 2);
    }
    lanes.push({ group: l.group, y, marks: l.marks });
  });
  const last = laid.at(-1);
  return { lanes, height: last ? y + Math.max(row, last.down + 8) + 28 : 48, dividers };
}
