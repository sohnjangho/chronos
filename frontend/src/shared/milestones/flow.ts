// 한 줄 흐름의 셈(순수 함수): 기간 · 월 눈금 · x 좌표 · 이름표 단. 날짜는 서버 값을 놓기만 한다(다시 세지 않는다).
// 치수는 시안 2 의 timeline() 그대로. 축 높이·묶음 줄 높이는 인자(기본 = 화면 값) — PDF 는 그 인자로 낮춘다(판정 P5).
import { subLabel } from './format';
import type { MilestoneGroup, MilestoneRow, MilestonesData } from './milestonesApi';

export const PAD = 14, AXIS_Y = 262, TOP = 46, MAX_TIERS = 4, FLOW_H = AXIS_Y + 28; // 한 줄(시안 2 의 timeline())
export const GROUP_ROW = 44, GROUP_NAME_W = 200; // 많을 때: 묶음 한 줄의 높이 · 왼쪽 이름 칸
/** 이름표 글 크기(px) — 한 줄 흐름의 이름 · 둘째 줄 · 묶음 줄의 이름. 그리는 쪽도 이 값으로 쓴다(폭을 이 값으로 쟀다). */
export const NAME_PX = 13, SUB_PX = 12, LANE_PX = 11;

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

const HANGUL = /[ᄀ-ᇿ㄰-㆏가-힣]/;
/** 글 폭 어림: 한글은 size, 그 밖은 size × 0.6. */
export const labelW = (text: string, size: number) =>
  [...text].reduce((sum, ch) => sum + (HANGUL.test(ch) ? size : size * 0.6), 0);

export interface Mark { row: MilestoneRow; xp: number | null; xf: number; tier: number | null; side: 'right' | 'left'; name: string; sub: string }

/** 이름표 상자 [L, R](표식 포함). 오른쪽에 들어가면 오른쪽, 아니면 왼쪽. */
interface Placed { mark: Mark; L: number; R: number }

const inside = (span: Span, d: string) => dayNo(d) >= dayNo(span.start) && dayNo(d) <= dayNo(span.end);

/**
 * 기간 안의 줄(◆ 예상일이 기간 안)을 min(◇, ◆) 차례로 놓는다. ◇ 는 약속일이 없거나 기간 밖이면 null —
 * 그래서 좌표는 늘 [left + PAD, w − PAD] 안이다(Review Focus 5).
 */
function place(rows: MilestoneRow[], span: Span, w: number, left: number, width: (name: string, sub: string) => number): Placed[] {
  const placed = rows.filter((r) => inside(span, r.forecast)).map((row) => {
    const xf = xOf(span, w, row.forecast, left);
    const xp = row.promise !== null && inside(span, row.promise) ? xOf(span, w, row.promise, left) : null;
    const name = `${row.glyph} ${row.name}`, sub = subLabel(row);
    const lw = width(name, sub) + 4;
    const lo = Math.min(xp ?? xf, xf) - 8, hi = Math.max(xp ?? xf, xf) + 8;
    const right = hi + 4 + lw < w - 4;
    const mark: Mark = { row, xp, xf, tier: null, side: right ? 'right' : 'left', name, sub };
    return { mark, L: right ? lo : lo - 4 - lw, R: right ? hi + 4 + lw : hi };
  });
  return placed.sort((a, b) => Math.min(a.mark.xp ?? a.mark.xf, a.mark.xf) - Math.min(b.mark.xp ?? b.mark.xf, b.mark.xf));
}

/**
 * 한 줄 흐름: 이름표는 「그 단의 마지막 R < L − 12」인 첫 단에, MAX_TIERS 를 넘으면 tier = null(이름표 없이 점만).
 * tierGap 은 축 높이에 맞춘 단 간격(0 이상).
 */
export function layoutOne(rows: MilestoneRow[], span: Span, w: number, axisY = AXIS_Y): { marks: Mark[]; tiers: number; tierGap: number } {
  const ends: number[] = [];
  const marks = place(rows, span, w, 0, (name, sub) => Math.max(labelW(name, NAME_PX), labelW(sub, SUB_PX))).map(({ mark, L, R }) => {
    let k = ends.findIndex((r) => r < L - 12);
    if (k < 0 && ends.length < MAX_TIERS) k = ends.length;
    if (k >= 0) ends[k] = R;
    return { ...mark, tier: k < 0 ? null : k };
  });
  const tierGap = Math.max(0, Math.min(60, (axisY - TOP - 36) / Math.max(1, ends.length - 1)));
  return { marks, tiers: ends.length, tierGap };
}

export interface GroupLane { group: MilestoneGroup; y: number; marks: (Mark & { below: boolean })[] }

/**
 * 많을 때: 묶음마다 한 줄(y = 20 + i × row). 이름표(한 줄, name)는 늦을 전망·빠듯함 줄만 — 같은 줄의 앞 이름표와
 * 겹치면(앞 R + 8 > L) 줄 아래(below), 그래도 겹치면 tier = null. 나머지 줄은 점만(tier = null).
 */
export function layoutGroups(d: MilestonesData, rows: MilestoneRow[], span: Span, w: number, row = GROUP_ROW): { lanes: GroupLane[]; height: number } {
  const lanes = d.groups.map((group, i) => {
    let above = -Infinity, below = -Infinity;
    const placed = place(rows.filter((r) => r.group === group.code), span, w, GROUP_NAME_W, (name) => labelW(name, LANE_PX));
    const marks = placed.map(({ mark, L, R }) => {
      const risky = mark.row.status === 'late' || mark.row.status === 'tight';
      if (risky && above + 8 <= L) {
        above = R;
        return { ...mark, tier: 0, below: false };
      }
      if (risky && below + 8 <= L) {
        below = R;
        return { ...mark, tier: 0, below: true };
      }
      return { ...mark, tier: null, below: false };
    });
    return { group, y: 20 + i * row, marks };
  });
  return { lanes, height: 20 + d.groups.length * row + 28 };
}
