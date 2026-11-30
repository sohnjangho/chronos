// 인쇄용 PDF 의 쪽 나누기 셈(순수 함수 — DOM·시각·전역 상태를 쓰지 않는다). 설계 5절·10절.
// 불변식: 줄·날이 쪽들에 빠짐없이 한 번씩 들어가고, 어느 쪽도 종이 안쪽을 넘지 않는다. 옮긴 경계가 어떤 값이어도 그렇다.

export const MM = 96 / 25.4;                                       // 1mm 의 px
export const PAPER_MM = { A3: [297, 420], A4: [210, 297] } as const;   // [짧은 변, 긴 변]
export const MAX_PAGES = 200;
export const PAGE_HEAD = 56, PAGE_FOOT = 28;                       // 쪽 머리·꼬리 높이(px)
export const PX_PER_DAY = { day: 24, week: 12, month: 4 } as const;

export interface PageBox { w: number; h: number; margin: number; innerW: number; innerH: number }   // innerH 는 머리·꼬리를 뺀 것

export function pageBox(paper: 'A3' | 'A4', landscape: boolean, marginMm: number, headFoot: boolean): PageBox {
  const [short, long] = PAPER_MM[paper];
  const w = (landscape ? long : short) * MM, h = (landscape ? short : long) * MM, margin = marginMm * MM;
  return { w, h, margin, innerW: w - 2 * margin, innerH: h - 2 * margin - (headFoot ? PAGE_HEAD + PAGE_FOOT : 0) };
}

// ── 줄 ──
export interface Band { first: number; last: number }              // 줄 번호(둘 다 포함). 빈 띠는 last = first − 1

/** cuts(「이 줄 앞에서 자른다」 — 범위 밖·겹친 것은 버린다)에서 먼저 자르고, 그 사이를 perPage 줄씩 채운다. 줄이 없으면 빈 띠 하나. */
export function rowBands(count: number, perPage: number, cuts: number[] = []): Band[] {
  if (count <= 0) return [{ first: 0, last: -1 }];
  const per = Math.max(1, Math.floor(perPage));
  const stops = [...new Set(cuts.filter((c) => Number.isInteger(c) && c > 0 && c < count))].sort((a, b) => a - b);
  const bands: Band[] = [];
  let first = 0;
  for (const end of [...stops, count]) {
    for (; first < end; first = Math.min(first + per, end)) bands.push({ first, last: Math.min(first + per, end) - 1 });
  }
  return bands;
}

// ── 기간(날짜는 UTC 날 번호로 센다 — 시간대와 무관) ──
export interface Span { start: string; end: string }               // 날짜(둘 다 포함)

const DAY_MS = 86_400_000;
const dayNo = (s: string) => Date.parse(`${s}T00:00:00Z`) / DAY_MS;
const dateOf = (n: number) => new Date(n * DAY_MS).toISOString().slice(0, 10);
/** 그 날이 든 주의 월요일(1970-01-01 은 목요일). */
const mondayOf = (n: number) => n - (((n + 3) % 7) + 7) % 7;
/** 한 띠의 온 주 수 — daysPerPage 를 넘지 않는 가장 많은 주(7일보다 작으면 한 주). */
const weeksOf = (daysPerPage: number) => Math.max(1, Math.floor(daysPerPage / 7));

/** range 를 월요일에서 자른다. cuts(월요일로 내림, 범위 밖은 버림)에서 먼저 자르고 그 사이를 온 주로 채운다. 첫 띠는 range.start, 마지막 띠는 range.end 에서 끝난다. */
export function timeBands(range: Span, daysPerPage: number, cuts: string[] = []): Span[] {
  const a = dayNo(range.start), b = dayNo(range.end), step = weeksOf(daysPerPage) * 7;
  const stops = [...new Set(cuts.map((c) => mondayOf(dayNo(c))).filter((m) => m > a && m <= b))].sort((x, y) => x - y);
  const spans: Span[] = [];
  let from = a;
  for (const end of [...stops, b + 1]) {
    while (from < end) {
      const to = Math.min(mondayOf(from) + step, end);
      spans.push({ start: dateOf(from), end: dateOf(to - 1) });
      from = to;
    }
  }
  return spans;
}

// ── 간트 쪽 ──
/** perPage: 한 쪽 줄 수 · daysPerPage: 한 쪽 날 수(온 주 한도, 맞춤이면 범위의 날 수) — 경계를 옮길 때(moveRowCut·moveDateCut) 그대로 쓴다. */
export interface GanttPages {
  pxPerDay: number; perPage: number; daysPerPage: number; rows: Band[]; spans: Span[]; pages: { n: number; rows: Band; span: Span }[];
}
/** 그릴 수 없음: narrow — 한 주(맞춤이면 하루라도)나 한 줄이 쪽에 들지 않음 · dense — 맞춤에서 한 주가 4px 미만 · range — 기간이 비었거나 틀림. */
export type Cannot = 'narrow' | 'dense' | 'range';
/** 쪽을 만들지 않을 때 화면이 보일 글. */
export const STOP_TEXT: Record<'tooMany' | Cannot, string> = {
  tooMany: '범위를 줄이거나 한 장 폭에 맞춤을 켜세요',
  narrow: '왼쪽 표의 칸을 줄이거나 용지를 키우세요',
  dense: '기간이 길어 한 장 폭에 맞출 수 없습니다 — 범위를 줄이거나 한 장 폭에 맞춤을 끄세요',
  range: '기간을 확인하세요',
};
const MIN_WEEK_PX = 4;

/** 달력에 있는 날의 YYYY-MM-DD 인가. */
const isDate = (s: string) => /^\d{4}-\d{2}-\d{2}$/.test(s) && Number.isFinite(dayNo(s)) && dateOf(dayNo(s)) === s;

/**
 * 줄 띠 × 기간 띠로 쪽을 나눈다. 쪽 차례는 줄 띠마다 기간 띠를 왼쪽에서 오른쪽으로(1쪽부터).
 * 쪽을 만들지 않는 때: 기간이 틀림 → { cannot: 'range' }, 한 주·한 줄이 안 듦 → 'narrow', 맞춤이 너무 촘촘함 → 'dense', 200쪽 넘음 → { tooMany: 쪽 수 }.
 * 줄이 없으면(작업 0개) 한 장 폭에 맞춘 것처럼 빈 쪽 한 장(촘촘함은 보지 않는다 — 그릴 막대가 없다).
 */
export function planGantt(i: { rowCount: number; range: Span; box: PageBox; leftW: number; headH: number; rowH: number;
  unit: 'day' | 'week' | 'month'; fitWidth: boolean; rowCuts?: number[]; dateCuts?: string[] }): GanttPages | { tooMany: number } | { cannot: Cannot } {
  if (!isDate(i.range.start) || !isDate(i.range.end) || dayNo(i.range.end) < dayNo(i.range.start)) return { cannot: 'range' };
  const perPage = Math.floor((i.box.innerH - i.headH) / i.rowH);
  const chartW = i.box.innerW - i.leftW;
  const fit = i.fitWidth || i.rowCount <= 0;
  const days = dayNo(i.range.end) - dayNo(i.range.start) + 1;
  const pxPerDay = fit ? chartW / days : PX_PER_DAY[i.unit];
  if (perPage < 1 || (fit ? chartW <= 0 : chartW < 7 * pxPerDay)) return { cannot: 'narrow' };
  if (fit && i.rowCount > 0 && 7 * pxPerDay < MIN_WEEK_PX) return { cannot: 'dense' };
  const daysPerPage = fit ? days : weeksOf(Math.floor(chartW / pxPerDay)) * 7;
  const rows = rowBands(i.rowCount, perPage, i.rowCuts);
  const spans = fit ? [{ start: i.range.start, end: i.range.end }] : timeBands(i.range, daysPerPage, i.dateCuts);
  const total = rows.length * spans.length;
  if (total > MAX_PAGES) return { tooMany: total };
  const pages = rows.flatMap((r, ri) => spans.map((span, si) => ({ n: ri * spans.length + si + 1, rows: r, span })));
  return { pxPerDay, perPage, daysPerPage, rows, spans, pages };
}

// ── 경계 옮기기 ──
const clamp = (v: number, lo: number, hi: number) => Math.min(Math.max(v, lo), hi);

/** i 번째 경계(띠 i 와 i+1 사이)를 to 줄 앞으로 — 새 cuts. 앞 띠가 한 쪽(perPage)에 들어가는 데까지만, 앞 경계보다 한 줄 뒤까지만. 그 뒤는 비운다(자동으로 다시 채운다). */
export function moveRowCut(bands: Band[], i: number, to: number, perPage: number): number[] {
  const kept = bands.slice(1).map((b) => b.first);
  if (!(i >= 0 && i < bands.length - 1) || !Number.isFinite(to)) return kept;
  const from = bands[i].first, count = bands[bands.length - 1].last + 1;
  return [...kept.slice(0, i), clamp(Math.floor(to), from + 1, Math.min(from + Math.max(1, Math.floor(perPage)), count - 1))];
}

/** i 번째 기간 경계를 to 가 든 주의 월요일로 — 새 cuts. 앞 띠가 한 쪽(온 주 한도)에 들어가는 데까지만, 앞 경계보다 한 주 뒤까지만. 그 뒤는 비운다. to 가 날짜가 아니면 옮기지 않는다. */
export function moveDateCut(spans: Span[], i: number, to: string, daysPerPage: number): string[] {
  const kept = spans.slice(1).map((s) => s.start);
  if (!(i >= 0 && i < spans.length - 1) || !isDate(to)) return kept;
  const from = mondayOf(dayNo(spans[i].start)), last = mondayOf(dayNo(spans[spans.length - 1].end));
  return [...kept.slice(0, i), dateOf(clamp(mondayOf(dayNo(to)), from + 7, Math.min(from + weeksOf(daysPerPage) * 7, last)))];
}

// ── 타일(여러 장으로 이어 붙이기) ──
export interface Tile { x: number; y: number; w: number; h: number; row: number; col: number }

/** w×h 그림을 box 크기 쪽으로 가로·세로로 깐다. 이웃 타일은 overlap px 겹친다(쪽 크기 이상이면 겹침 없이). row·col 은 1부터, 차례는 줄마다 왼쪽에서 오른쪽. 한 장에 들어가면 타일 하나. */
export function tiles(w: number, h: number, box: { w: number; h: number }, overlap: number): Tile[] {
  const starts = (len: number, size: number) => {
    const step = overlap >= 0 && overlap < size ? size - overlap : size;
    const n = len <= size ? 1 : 1 + Math.ceil((len - size) / step);
    return Array.from({ length: n }, (_, k) => k * step);
  };
  const xs = starts(w, box.w), ys = starts(h, box.h);
  return ys.flatMap((y, r) => xs.map((x, c) => ({ x, y, w: Math.min(box.w, w - x), h: Math.min(box.h, h - y), row: r + 1, col: c + 1 })));
}
