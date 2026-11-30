import { describe, expect, it } from 'vitest';
import {
  MAX_PAGES, PX_PER_DAY, STOP_TEXT, moveDateCut, moveRowCut, pageBox, planGantt, rowBands, tiles, timeBands,
  type Band, type Cannot, type GanttPages, type PageBox, type Span,
} from './paginate';

// ── 시험 도우미 ──
const range = (a: number, b: number) => Array.from({ length: Math.max(0, b - a + 1) }, (_, k) => a + k);
const covered = (bands: Band[]) => bands.flatMap((b) => range(b.first, b.last));
const DAY = 86_400_000;
const dayNo = (s: string) => Date.parse(`${s}T00:00:00Z`) / DAY;
const dateOf = (n: number) => new Date(n * DAY).toISOString().slice(0, 10);
const daysOf = (s: Span) => range(dayNo(s.start), dayNo(s.end));
const allDays = (r: Span) => daysOf(r).map(dateOf);
const spread = (spans: Span[]) => spans.flatMap(daysOf).map(dateOf);
const isMonday = (s: string) => new Date(`${s}T00:00:00Z`).getUTCDay() === 1;
const plusDays = (s: string, n: number) => dateOf(dayNo(s) + n);

/** 씨앗을 고정한 난수(mulberry32) — 같은 씨앗이면 같은 수열. */
function rng(seed: number) {
  let a = seed >>> 0;
  return () => {
    a = (a + 0x6d2b79f5) >>> 0;
    let t = a;
    t = Math.imul(t ^ (t >>> 15), t | 1);
    t ^= t + Math.imul(t ^ (t >>> 7), t | 61);
    return ((t ^ (t >>> 14)) >>> 0) / 4294967296;
  };
}
const int = (r: () => number, lo: number, hi: number) => lo + Math.floor(r() * (hi - lo + 1));

/** 줄 띠의 불변식: 0..count−1 이 정확히 한 번씩, 차례대로, 띠마다 perPage 이하. */
function expectRowsOk(bands: Band[], count: number, perPage: number) {
  expect(covered(bands)).toEqual(range(0, count - 1));
  expect(bands.length).toBeGreaterThanOrEqual(1);
  if (count === 0) expect(bands).toEqual([{ first: 0, last: -1 }]);
  else for (const b of bands) { expect(b.last).toBeGreaterThanOrEqual(b.first); expect(b.last - b.first + 1).toBeLessThanOrEqual(perPage); }
}

/** 기간 띠의 불변식: 범위의 날이 정확히 한 번씩, 차례대로, 둘째 띠부터 월요일 시작, 띠마다 온 주 한도 이하. */
function expectSpansOk(spans: Span[], r: Span, daysPerPage: number) {
  expect(spread(spans)).toEqual(allDays(r));
  expect(spans[0].start).toBe(r.start);
  expect(spans[spans.length - 1].end).toBe(r.end);
  const limit = Math.max(1, Math.floor(daysPerPage / 7)) * 7;
  spans.forEach((s, k) => {
    if (k > 0) expect(isMonday(s.start)).toBe(true);
    expect(daysOf(s).length).toBeLessThanOrEqual(limit);
  });
}

const BOXES: [string, PageBox][] = [
  ['A3 가로', pageBox('A3', true, 10, true)],
  ['A3 세로', pageBox('A3', false, 15, false)],
  ['A4 가로', pageBox('A4', true, 10, false)],
  ['A4 세로', pageBox('A4', false, 8, true)],
];
const GEO = { leftW: 220, headH: 40, rowH: 22 };
const RANGES: [string, Span][] = [
  ['1일', { start: '2027-03-03', end: '2027-03-03' }],
  ['14주', { start: '2027-03-02', end: plusDays('2027-03-02', 14 * 7 - 1) }],
  ['10년', { start: '2027-01-01', end: '2036-12-31' }],
];

type PlanIn = Parameters<typeof planGantt>[0];
type Outcome = 'pages' | 'tooMany' | Cannot;
/** 날짜 글이 달력에 있는 날인가(구현과 따로 셈). */
const isDate = (s: string) => /^\d{4}-\d{2}-\d{2}$/.test(s) && !Number.isNaN(dayNo(s)) && dateOf(dayNo(s)) === s;
const validRange = (r: Span) => isDate(r.start) && isDate(r.end) && dayNo(r.end) >= dayNo(r.start);
/** 설계대로 적은 「그릴 수 없음」 조건(구현과 따로): 한 줄이 안 듦 / 한 주가 안 듦(맞춤이면 왼쪽 표가 안쪽 폭 이상) / 맞춤에서 한 주가 4px 미만. */
function expectedStop(i: PlanIn): Cannot | null {
  if (!validRange(i.range)) return 'range';
  const fit = i.fitWidth || i.rowCount === 0, chartW = i.box.innerW - i.leftW;
  if (i.headH + i.rowH > i.box.innerH || (fit ? chartW <= 0 : chartW < 7 * PX_PER_DAY[i.unit])) return 'narrow';
  if (fit && i.rowCount > 0 && (7 * chartW) / allDays(i.range).length < 4) return 'dense';
  return null;
}

/**
 * planGantt 의 결과가 지키는 것. 그릴 수 없음이면 그 까닭이 설계 조건과 같고 쪽이 없다. 넘음이면 200 을 넘는 수만.
 * 쪽이 있으면: 줄·날이 쪽들에 한 번씩(줄 띠 × 기간 띠), 차례, 쪽 크기 ≤ 종이 안쪽, 한 쪽 줄 수·날 수가 띠의 한도.
 */
function expectPlanOk(p: ReturnType<typeof planGantt>, i: PlanIn): Outcome {
  const stop = expectedStop(i);
  if ('cannot' in p) {
    expect(p).toEqual({ cannot: stop });
    return p.cannot;
  }
  expect(stop).toBeNull();
  if ('tooMany' in p) {
    expect(Object.keys(p)).toEqual(['tooMany']);
    expect(p.tooMany).toBeGreaterThan(MAX_PAGES);
    return 'tooMany';
  }
  const fit = i.fitWidth || i.rowCount === 0;
  expect(p.perPage).toBeGreaterThanOrEqual(1);
  expect(Number.isFinite(p.pxPerDay) && p.pxPerDay > 0).toBe(true);
  expectRowsOk(p.rows, i.rowCount, p.perPage);
  if (fit) { expect(p.spans).toEqual([i.range]); expect(p.daysPerPage).toBe(allDays(i.range).length); }
  else { expect(p.daysPerPage % 7).toBe(0); expectSpansOk(p.spans, i.range, p.daysPerPage); }
  expect(p.pages).toHaveLength(p.rows.length * p.spans.length);
  expect(p.pages.length).toBeLessThanOrEqual(MAX_PAGES);
  p.pages.forEach((pg, k) => {
    expect(pg.n).toBe(k + 1);
    expect(pg.rows).toEqual(p.rows[Math.floor(k / p.spans.length)]);
    expect(pg.span).toEqual(p.spans[k % p.spans.length]);
    const w = i.leftW + daysOf(pg.span).length * p.pxPerDay;
    const h = i.headH + Math.max(0, pg.rows.last - pg.rows.first + 1) * i.rowH;
    expect(w).toBeLessThanOrEqual(i.box.innerW + 1e-6);
    expect(h).toBeLessThanOrEqual(i.box.innerH + 1e-6);
    expect(i.rowCount === 0 || 7 * p.pxPerDay >= 4).toBe(true);
  });
  return 'pages';
}

/** 범위 안팎·월요일 아닌 날·겹침이 섞인 무작위 기간 경계. */
function randomDateCuts(r: () => number, span: Span): string[] {
  const a = dayNo(span.start), b = dayNo(span.end);
  return Array.from({ length: int(r, 0, 8) }, () => dateOf(int(r, a - 20, b + 20)));
}
/** 범위 안팎·겹침이 섞인 무작위 줄 경계. */
const randomRowCuts = (r: () => number, count: number) => Array.from({ length: int(r, 0, 8) }, () => int(r, -3, count + 3));

// ── 줄 ──
describe('rowBands', () => {
  it('줄은 쪽에 빠짐없이 한 번씩 들어간다', () => {
    expect(covered(rowBands(95, 30))).toEqual(range(0, 94));
    expect(rowBands(95, 30)).toHaveLength(4);
  });

  it('작업이 없으면 빈 띠 하나', () => expect(rowBands(0, 30)).toEqual([{ first: 0, last: -1 }]));

  it('경계에서 먼저 자르고 그 사이를 채운다 — 범위 밖·겹친 경계는 버린다', () => {
    expect(rowBands(95, 30, [40, 10, 40, -1, 95, 200, 0])).toEqual([
      { first: 0, last: 9 }, { first: 10, last: 39 }, { first: 40, last: 69 }, { first: 70, last: 94 },
    ]);
  });

  it('perPage 가 1 보다 작으면 1 로 본다', () => expect(rowBands(3, 0)).toEqual([{ first: 0, last: 0 }, { first: 1, last: 1 }, { first: 2, last: 2 }]));

  it('경계를 옮겨도 줄이 빠지거나 겹치지 않는다', () => {
    const r = rng(11);
    for (let k = 0; k < 200; k++) {
      const count = int(r, 0, 300), perPage = int(r, 1, 40);
      expectRowsOk(rowBands(count, perPage, randomRowCuts(r, count)), count, perPage);
    }
  });
});

// ── 기간 ──
describe('timeBands', () => {
  it('기간은 쪽에 빠짐없이 한 번씩, 경계는 월요일', () => {
    const r: Span = { start: '2027-03-02', end: '2027-11-26' };
    const spans = timeBands(r, 98);
    expect(spread(spans)).toEqual(allDays(r));
    spans.slice(1).forEach((s) => expect(isMonday(s.start)).toBe(true));
    expect(spans[0]).toEqual({ start: '2027-03-02', end: '2027-06-06' });   // 화요일 시작 — 첫 주는 모자란 주
    expect(spans[1]).toEqual({ start: '2027-06-07', end: '2027-09-12' });   // 98일 = 14주
    expectSpansOk(spans, r, 98);
  });

  it('범위가 한 주보다 짧아도 띠 하나', () => {
    expect(timeBands({ start: '2027-03-03', end: '2027-03-05' }, 98)).toEqual([{ start: '2027-03-03', end: '2027-03-05' }]);
    expect(timeBands({ start: '2027-03-03', end: '2027-03-03' }, 98)).toEqual([{ start: '2027-03-03', end: '2027-03-03' }]);
  });

  it('한 쪽이 7일보다 작으면 7일(한 주)로 본다', () => {
    const spans = timeBands({ start: '2027-03-01', end: '2027-03-21' }, 3);
    expect(spans).toEqual([
      { start: '2027-03-01', end: '2027-03-07' }, { start: '2027-03-08', end: '2027-03-14' }, { start: '2027-03-15', end: '2027-03-21' },
    ]);
  });

  it('경계는 월요일로 내리고 범위 밖은 버린다', () => {
    // 2027-04-08(목) → 04-05(월), 2027-03-02(화) → 03-01(월) 은 범위 시작 이전이라 버림, 2028 은 범위 밖
    const spans = timeBands({ start: '2027-03-02', end: '2027-06-30' }, 98, ['2027-04-08', '2027-03-02', '2028-01-03', '2027-04-05']);
    expect(spans[0]).toEqual({ start: '2027-03-02', end: '2027-04-04' });
    expect(spans[1].start).toBe('2027-04-05');
    expectSpansOk(spans, { start: '2027-03-02', end: '2027-06-30' }, 98);
  });

  it('기간 경계를 옮겨도 그렇다', () => {
    const r = rng(23);
    for (let k = 0; k < 200; k++) {
      const start = dateOf(dayNo('2026-01-01') + int(r, 0, 900));
      const span: Span = { start, end: plusDays(start, int(r, 0, 800)) };
      const dpp = int(r, 1, 200);
      expectSpansOk(timeBands(span, dpp, randomDateCuts(r, span)), span, dpp);
    }
  });
});

// ── 종이 ──
describe('pageBox', () => {
  // 손으로 센 값(96dpi, 1mm = 96/25.4 px) — 구현의 상수를 쓰지 않는다.
  it('A3 가로 여백 10mm 의 안쪽 크기', () => {
    const b = pageBox('A3', true, 10, true);
    expect(b.w).toBeCloseTo(1587.40, 2);       // 420mm
    expect(b.h).toBeCloseTo(1122.52, 2);       // 297mm
    expect(b.margin).toBeCloseTo(37.795, 2);   // 10mm
    expect(b.innerW).toBeCloseTo(1511.81, 2);  // 400mm
    expect(b.innerH).toBeCloseTo(962.93, 2);   // 277mm = 1046.93 − 머리 56 − 꼬리 28
  });

  it('A4 세로, 머리·꼬리 없이', () => {
    const b = pageBox('A4', false, 15, false);
    expect(b.w).toBeCloseTo(793.70, 2);        // 210mm
    expect(b.h).toBeCloseTo(1122.52, 2);       // 297mm
    expect(b.innerW).toBeCloseTo(680.315, 2);  // 180mm
    expect(b.innerH).toBeCloseTo(1009.134, 2); // 267mm
  });
});

// ── 간트 쪽 ──
describe('planGantt', () => {
  const base = { rowCount: 95, range: { start: '2027-03-02', end: '2027-11-26' }, box: pageBox('A3', true, 10, true), ...GEO, unit: 'week' as const, fitWidth: false };

  it('한 장 폭에 맞춤은 기간 띠가 하나고 줄로만 나뉜다', () => {
    const p = planGantt({ ...base, fitWidth: true, dateCuts: ['2027-05-03'] }) as GanttPages;
    expect(p.spans).toEqual([base.range]);
    expect(p.pxPerDay).toBeCloseTo((base.box.innerW - GEO.leftW) / daysOf(base.range).length);
    expect(p.pages.map((x) => x.span)).toEqual(p.rows.map(() => base.range));
    expectPlanOk(p, { ...base, fitWidth: true });
  });

  it('쪽 차례는 줄 띠마다 왼쪽에서 오른쪽', () => {
    const p = planGantt({ ...base, rowCount: 60, unit: 'day' }) as GanttPages;
    expect(p.pxPerDay).toBe(PX_PER_DAY.day);
    expect(p.rows.length).toBeGreaterThan(1);
    expect(p.spans.length).toBeGreaterThan(1);
    expect(p.pages.slice(0, p.spans.length + 1).map((x) => [x.n, x.rows.first, x.span.start])).toEqual([
      ...p.spans.map((s, k) => [k + 1, 0, s.start]),
      [p.spans.length + 1, p.rows[1].first, p.spans[0].start],
    ]);
  });

  it('200쪽을 넘으면 쪽을 만들지 않고 수만 준다', () => {
    const big = { ...base, rowCount: 2000, range: { start: '2027-01-01', end: '2036-12-31' }, unit: 'day' as const };
    expect(planGantt(big)).toEqual({ tooMany: expect.any(Number) });
    expectPlanOk(planGantt(big), big);
  });

  it('딱 200쪽은 만든다', () => {
    // 줄 띠 200개 × 기간 띠 1개 — A3 가로의 한 쪽 줄 수는 41(아래 손셈)
    const at = planGantt({ ...base, fitWidth: true, rowCount: 41 * 200 }) as GanttPages;
    expect(at.pages).toHaveLength(MAX_PAGES);
    expect(planGantt({ ...base, fitWidth: true, rowCount: 41 * 200 + 1 })).toEqual({ tooMany: 201 });
  });

  it('한 쪽 줄 수·날 수를 싣는다(손셈)', () => {
    // A3 가로 10mm 머리·꼬리: (962.93 − 40) / 22 = 41.9 → 41줄. 차트 폭 1511.81 − 220 = 1291.81px.
    const at = (o: Partial<PlanIn>) => planGantt({ ...base, ...o }) as GanttPages;
    expect(at({ unit: 'week' })).toMatchObject({ perPage: 41, daysPerPage: 105 });  // 1291.81/12 = 107.6일 → 15주
    expect(at({ unit: 'day' })).toMatchObject({ perPage: 41, daysPerPage: 49 });    // 1291.81/24 = 53.8일 → 7주
    expect(at({ unit: 'month' })).toMatchObject({ perPage: 41, daysPerPage: 322 }); // 1291.81/4 = 322.9일 → 46주
    // A4 세로 15mm 머리·꼬리 없음: (1009.13 − 40) / 22 = 44.05 → 44줄. 차트 폭 460.31px / 24 = 19.2일 → 2주.
    expect(at({ box: pageBox('A4', false, 15, false), unit: 'day' })).toMatchObject({ perPage: 44, daysPerPage: 14 });
    // 맞춤: 날 수 = 범위의 날(2027-03-02 ~ 03-15 = 14일)
    expect(at({ fitWidth: true, range: { start: '2027-03-02', end: '2027-03-15' } })).toMatchObject({ perPage: 41, daysPerPage: 14 });
  });

  it('차트 자리가 한 주보다 좁으면 그릴 수 없음(narrow)', () => {
    const a4 = (marginMm: number) => pageBox('A4', false, marginMm, true);
    // A4 세로 30mm: 안쪽 폭 150mm = 566.93px. 일 단위 한 주 = 168px.
    expect(planGantt({ ...base, box: a4(30), leftW: 400, unit: 'day' })).toEqual({ cannot: 'narrow' });   // 166.93 < 168
    expect(planGantt({ ...base, box: a4(30), leftW: 470, unit: 'day' })).toEqual({ cannot: 'narrow' });
    expect(planGantt({ ...base, box: a4(30), leftW: 398, unit: 'day' })).toHaveProperty('pages');          // 168.93 ≥ 168
    // A4 세로 15mm: 안쪽 폭 680.31px
    expect(planGantt({ ...base, box: a4(15), leftW: 520, unit: 'day' })).toEqual({ cannot: 'narrow' });   // 160.31 < 168
    expect(planGantt({ ...base, box: a4(15), leftW: 600, unit: 'week' })).toEqual({ cannot: 'narrow' });  // 80.31 < 84
    // 맞춤에서 왼쪽 표가 안쪽 폭 이상 — 작업 0개(맞춤으로 셈)도
    expect(planGantt({ ...base, box: a4(15), leftW: 700, fitWidth: true })).toEqual({ cannot: 'narrow' });
    expect(planGantt({ ...base, box: a4(15), leftW: a4(15).innerW, fitWidth: true })).toEqual({ cannot: 'narrow' });
    expect(planGantt({ ...base, box: a4(15), leftW: 800, rowCount: 0 })).toEqual({ cannot: 'narrow' });
    // 줄 하나가 안쪽 높이(날짜 머리를 뺀 것)에 들지 않는다
    expect(planGantt({ ...base, rowH: 2000 })).toEqual({ cannot: 'narrow' });
  });

  it('한 장 폭 맞춤에서 한 주가 4px 보다 좁으면 그릴 수 없음(dense)', () => {
    // 10년 3,653일: 7 × 1291.81 / 3653 = 2.48px
    expect(planGantt({ ...base, fitWidth: true, range: { start: '2027-01-01', end: '2036-12-31' } })).toEqual({ cannot: 'dense' });
    // 5년 1,826일: 7 × 1291.81 / 1826 = 4.95px → 그린다
    expect(planGantt({ ...base, fitWidth: true, range: { start: '2027-01-01', end: '2031-12-31' } })).toHaveProperty('pages');
  });

  it('기간이 비었거나 날짜가 아니거나 뒤집히면 그릴 수 없음(range)', () => {
    for (const range of [
      { start: '2027-05-01', end: '2027-04-30' }, { start: '', end: '2027-04-30' }, { start: '2027-05-01', end: '' },
      { start: 'abc', end: '2027-04-30' }, { start: '2027-02-30', end: '2027-04-30' },
    ]) {
      for (const o of [{}, { fitWidth: true }, { rowCount: 0 }]) expect(planGantt({ ...base, ...o, range })).toEqual({ cannot: 'range' });
    }
  });

  it('그릴 수 없는 까닭마다 화면 글이 있다', () => {
    expect(STOP_TEXT).toEqual({
      tooMany: '범위를 줄이거나 한 장 폭에 맞춤을 켜세요',
      narrow: '왼쪽 표의 칸을 줄이거나 용지를 키우세요',
      dense: '기간이 길어 한 장 폭에 맞출 수 없습니다 — 범위를 줄이거나 한 장 폭에 맞춤을 끄세요',
      range: '기간을 확인하세요',
    });
  });

  it('작업 0개 일정은 빈 쪽 한 장(기간이 길어도)', () => {
    const p = planGantt({ ...base, rowCount: 0, range: { start: '2027-01-01', end: '2036-12-31' }, unit: 'day' }) as GanttPages;
    expect(p.pages).toEqual([{ n: 1, rows: { first: 0, last: -1 }, span: { start: '2027-01-01', end: '2036-12-31' } }]);
  });

  it('줄·날은 입력으로 온 수대로(접힌 묶음·쉬는 날을 따로 세지 않는다)', () => {
    // 2027-03-06·07 은 주말 — 기간 띠는 달력 날을 다 덮는다
    const p = planGantt({ ...base, rowCount: 7, range: { start: '2027-03-04', end: '2027-03-09' } }) as GanttPages;
    expect(p.rows).toEqual([{ first: 0, last: 6 }]);
    expect(spread(p.spans)).toEqual(allDays({ start: '2027-03-04', end: '2027-03-09' }));
  });

  it('여러 크기 × 용지 넷 × 맞춤 켬/끔 × 무작위 경계에서 불변식이 선다', () => {
    const r = rng(37);
    const seen: Record<Outcome, number> = { pages: 0, tooMany: 0, narrow: 0, dense: 0, range: 0 };
    for (const rowCount of [0, 1, 30, 31, 2000]) {
      for (const [, rg] of RANGES) {
        for (const [, box] of BOXES) {
          for (const fitWidth of [false, true]) {
            for (const unit of ['day', 'week', 'month'] as const) {
              for (let k = 0; k < 3; k++) {
                const i = { rowCount, range: rg, box, ...GEO, unit, fitWidth,
                  ...(k > 0 ? { rowCuts: randomRowCuts(r, rowCount), dateCuts: randomDateCuts(r, rg) } : {}) };
                seen[expectPlanOk(planGantt(i), i)]++;
              }
            }
          }
        }
      }
    }
    expect(Object.values(seen).reduce((a, b) => a + b)).toBe(5 * 3 * 4 * 2 * 3 * 3);
    expect(seen.pages).toBeGreaterThan(0);
    expect(seen.tooMany).toBeGreaterThan(0);
    expect(seen.dense).toBeGreaterThan(0);   // 10년 · 맞춤
  });

  it('난수 입력(씨앗 고정 — 왼쪽 표 120~700px · 여백 5~30mm · 뒤집힌·빈 기간)에서도 불변식이 선다', () => {
    const r = rng(41);
    const units = ['day', 'week', 'month'] as const;
    const seen: Record<Outcome, number> = { pages: 0, tooMany: 0, narrow: 0, dense: 0, range: 0 };
    for (let k = 0; k < 1000; k++) {
      const box = pageBox(r() < 0.5 ? 'A3' : 'A4', r() < 0.5, int(r, 5, 30), r() < 0.5);
      const start = dateOf(dayNo('2026-01-01') + int(r, 0, 900));
      const kind = r();
      const rg: Span = kind < 0.1 ? { start, end: plusDays(start, -int(r, 1, 30)) }                        // 뒤집힘
        : kind < 0.15 ? [{ start: '', end: start }, { start, end: '' }, { start: 'abc', end: start }, { start: '2027-02-30', end: start }][int(r, 0, 3)]
        : { start, end: plusDays(start, int(r, 0, 4000)) };
      const rowCount = r() < 0.1 ? 0 : int(r, 1, 400);
      const i = { rowCount, range: rg, box, leftW: int(r, 120, 700), headH: int(r, 24, 60), rowH: int(r, 16, 40),
        unit: units[int(r, 0, 2)], fitWidth: r() < 0.3,
        rowCuts: randomRowCuts(r, rowCount), dateCuts: validRange(rg) ? randomDateCuts(r, rg) : ['', 'x', '2027-01-04', '2027-02-30'] };
      seen[expectPlanOk(planGantt(i), i)]++;
    }
    for (const n of Object.values(seen)) expect(n).toBeGreaterThan(0);   // 다섯 갈래가 모두 나온다
  });
});

// ── 경계 옮기기 ──
describe('moveRowCut · moveDateCut', () => {
  it('경계는 한 쪽에 들어가는 데까지만 옮겨진다', () => {
    const bands = rowBands(95, 30);                         // 0–29 · 30–59 · 60–89 · 90–94
    expect(moveRowCut(bands, 0, 20, 30)).toEqual([20]);    // 앞으로 당김
    expect(moveRowCut(bands, 0, 45, 30)).toEqual([30]);    // 30줄 넘게는 안 됨
    expect(moveRowCut(bands, 0, -5, 30)).toEqual([1]);     // 앞 경계보다 한 줄 뒤까지만
    expect(moveRowCut(bands, 1, 50, 30)).toEqual([30, 50]); // 앞 경계는 그대로, 뒤는 비움(자동)
    expect(rowBands(95, 30, moveRowCut(bands, 0, 20, 30))).toEqual([
      { first: 0, last: 19 }, { first: 20, last: 49 }, { first: 50, last: 79 }, { first: 80, last: 94 },
    ]);
  });

  it('마지막 경계를 끝 너머로 옮기면 마지막 줄 앞까지', () => {
    const bands = rowBands(40, 30);                         // 0–29 · 30–39
    expect(moveRowCut(bands, 0, 99, 30)).toEqual([30]);
    expect(moveRowCut(rowBands(40, 35), 0, 99, 35)).toEqual([35]);
    expect(moveRowCut(rowBands(40, 50), 0, 10, 50)).toEqual([]);  // 경계가 없으면 그대로
  });

  it('기간 경계는 한 쪽에 들어가는 데까지만, 월요일로', () => {
    const r: Span = { start: '2027-03-02', end: '2027-11-26' };
    const spans = timeBands(r, 98);                          // 03-02~06-06 · 06-07~09-12 · 09-13~11-26
    expect(moveDateCut(spans, 0, '2027-05-05', 98)).toEqual(['2027-05-03']);       // 수 → 그 주 월요일
    expect(moveDateCut(spans, 0, '2027-08-02', 98)).toEqual(['2027-06-07']);       // 넘으면 한도로
    expect(moveDateCut(spans, 0, '2027-01-04', 98)).toEqual(['2027-03-08']);       // 앞 경계보다 한 주 뒤까지만
    expect(moveDateCut(spans, 1, '2027-08-02', 98)).toEqual(['2027-06-07', '2027-08-02']);
    expect(moveDateCut(spans, 1, '2027-12-27', 98)).toEqual(['2027-06-07', '2027-09-13']);
  });

  it('날짜가 아닌 값으로 옮기면 던지지 않고 옮기지 않는다', () => {
    const spans = timeBands({ start: '2027-03-02', end: '2027-11-26' }, 98);
    for (const to of ['', 'abc', '2027-02-30']) expect(moveDateCut(spans, 0, to, 98)).toEqual(['2027-06-07', '2027-09-13']);
    expect(moveRowCut(rowBands(95, 30), 0, NaN, 30)).toEqual([30, 60, 90]);
  });

  it('옮긴 경계로 다시 나눠도 줄·날이 빠지지 않는다(무작위 200번)', () => {
    const r = rng(53);
    for (let k = 0; k < 200; k++) {
      const count = int(r, 1, 300), perPage = int(r, 1, 40);
      const bands = rowBands(count, perPage, randomRowCuts(r, count));
      const cuts = moveRowCut(bands, int(r, -1, bands.length), int(r, -5, count + 5), perPage);
      expectRowsOk(rowBands(count, perPage, cuts), count, perPage);

      const start = dateOf(dayNo('2026-01-01') + int(r, 0, 900));
      const span: Span = { start, end: plusDays(start, int(r, 0, 800)) };
      const dpp = int(r, 1, 200);
      const spans = timeBands(span, dpp, randomDateCuts(r, span));
      const dcuts = moveDateCut(spans, int(r, -1, spans.length), dateOf(int(r, dayNo(span.start) - 30, dayNo(span.end) + 30)), dpp);
      dcuts.forEach((c) => expect(isMonday(c)).toBe(true));
      expectSpansOk(timeBands(span, dpp, dcuts), span, dpp);
    }
  });
});

// ── 타일 ──
describe('tiles', () => {
  it('한 장에 들어가면 타일 하나', () => {
    expect(tiles(500, 300, { w: 800, h: 600 }, 24)).toEqual([{ x: 0, y: 0, w: 500, h: 300, row: 1, col: 1 }]);
  });

  it('겹침 폭이 쪽 크기 이상이면 던지지 않고 겹침 없이 깐다', () => {
    expect(tiles(2000, 500, { w: 800, h: 600 }, 800).map((t) => [t.x, t.w])).toEqual([[0, 800], [800, 800], [1600, 400]]);
    expect(tiles(500, 1300, { w: 800, h: 600 }, 700).map((t) => [t.y, t.h])).toEqual([[0, 600], [600, 600], [1200, 100]]);
  });

  it('타일은 그림을 다 덮고 겹치는 띠만큼 겹친다', () => {
    const t = tiles(2000, 1300, { w: 800, h: 600 }, 24);
    const cols = Math.max(...t.map((x) => x.col)), rows = Math.max(...t.map((x) => x.row));
    expect(t).toHaveLength(cols * rows);
    expect([rows, cols]).toEqual([3, 3]);
    for (const x of t) { expect(x.w).toBeLessThanOrEqual(800); expect(x.h).toBeLessThanOrEqual(600); }
    // 이웃 타일은 정확히 overlap 만큼 겹친다
    const at = (row: number, col: number) => t.find((x) => x.row === row && x.col === col)!;
    expect(at(1, 1).x + at(1, 1).w - at(1, 2).x).toBe(24);
    expect(at(1, 1).y + at(1, 1).h - at(2, 1).y).toBe(24);
    // 끝까지 덮는다
    expect(at(rows, cols).x + at(rows, cols).w).toBe(2000);
    expect(at(rows, cols).y + at(rows, cols).h).toBe(1300);
    // 쪽 차례: 줄마다 왼쪽에서 오른쪽
    expect(t.slice(0, 4).map((x) => [x.row, x.col])).toEqual([[1, 1], [1, 2], [1, 3], [2, 1]]);
  });
});
