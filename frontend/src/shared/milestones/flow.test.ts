import { expect, test } from 'vitest';
import {
  AXIS_Y, flowSpan, GROUP_NAME_W, GROUP_ROW, labelW, LANE_PX, LANE_STEP, laneLabelY, layoutGroups, layoutOne, MAX_TIERS, monthTicks, NAME_PX,
  PAD, TOP, xOf,
  type GroupLane, type Mark, type Span,
} from './flow';
import type { MilestoneRow } from './milestonesApi';
import { M, MANY, NONE, row } from './testKit';

const SPAN = { start: '2027-03-01', end: '2027-12-31' };

/** 같은 날(약속·예상 모두 3/31)의 줄 n개 — 이름표가 모두 겹친다. */
const sameDay = (n: number): MilestoneRow[] =>
  Array.from({ length: n }, (_, i) => ({ ...row('M3'), id: `S${i}`, name: `같은 날 ${i + 1}`, promise: '2027-03-31', delta: 0 }));

/** 약속·예상이 모두 day 인 줄. */
const rowAt = (day: string): MilestoneRow => ({ ...row('M3'), promise: day, forecast: day, delta: 0 });

/**
 * 모든 좌표가 유한하고 그릴 수 있는 폭 안(left = 왼쪽 이름 칸 폭, 한 줄은 0): ◇·◆ 는 [left + PAD, w − PAD],
 * 이름표 글(오른쪽이면 [tx, R], 왼쪽이면 [L, tx])은 [left + PAD, w − 4], 상자 L 은 표식 반폭(8)만큼까지, R ≤ w − 4.
 */
function inRange(marks: Mark[], left: number, w: number) {
  const lo = left + PAD;
  for (const m of marks) {
    for (const x of [m.xf, m.xp, m.L, m.R, m.tx]) {
      if (x === null) continue;
      expect(Number.isFinite(x)).toBe(true);
    }
    for (const x of [m.xf, m.xp]) {
      if (x === null) continue;
      expect(x).toBeGreaterThanOrEqual(lo);
      expect(x).toBeLessThanOrEqual(w - PAD);
    }
    const [a, b] = m.side === 'right' ? [m.tx, m.R] : [m.L, m.tx];
    expect(a).toBeGreaterThanOrEqual(lo);
    expect(b).toBeLessThanOrEqual(w - 4);
    expect(m.L).toBeGreaterThanOrEqual(lo - 8);
    expect(m.R).toBeLessThanOrEqual(w - 4);
  }
}

test('x is linear between the pads', () => {
  expect(xOf(SPAN, 1028, '2027-03-01')).toBe(14);
  expect(xOf(SPAN, 1028, '2027-12-31')).toBe(1014);
  expect(xOf(SPAN, 1028, '2027-06-30')).toBeCloseTo(14 + (121 / 305) * 1000, 3);
  expect(xOf(SPAN, 1028, '2027-03-01', GROUP_NAME_W)).toBe(GROUP_NAME_W + PAD);
});

test('a one-day span does not divide by zero', () => { // Review Focus 5
  expect(Number.isFinite(xOf({ start: '2027-03-01', end: '2027-03-01' }, 800, '2027-03-01'))).toBe(true);
  const one: Span = { start: '2027-03-31', end: '2027-03-31' };
  const { marks, tierGap } = layoutOne(sameDay(2), one, 800);
  expect(marks).toHaveLength(2);
  inRange(marks, 0, 800);
  expect(Number.isFinite(tierGap)).toBe(true);
});

test('span modes', () => {
  expect(flowSpan({ span: { start: '2027-03-01', finish: '2027-04-09' }, data_date: '2027-03-03' }, 'all')).toEqual({ start: '2027-03-01', end: '2027-04-30' });
  expect(flowSpan({ span: { start: '2027-03-01', finish: '2027-12-17' }, data_date: '2027-06-30' }, 'next3')).toEqual({ start: '2027-06-01', end: '2027-09-30' });
  expect(flowSpan({ span: { start: '2027-03-15', finish: '2028-02-03' }, data_date: '2027-11-30' }, 'next3')).toEqual({ start: '2027-11-01', end: '2028-02-29' });
});

test('month ticks', () => {
  expect(monthTicks({ start: '2027-11-01', end: '2028-01-31' }).map((t) => t.label)).toEqual(['11월', '12월', '2028.1월']);
  expect(monthTicks({ start: '2027-11-01', end: '2028-01-31' }).map((t) => t.date)).toEqual(['2027-11-01', '2027-12-01', '2028-01-01']);
});

test('label width counts hangul and symbols as one em and ascii as 0.6', () => {
  expect(labelW('골조 완료', 10)).toBeCloseTo(4 * 10 + 6, 6);
  expect(labelW('3/22', 12)).toBeCloseTo(4 * 12 * 0.6, 6);
  // 후속 고침: ▲◐◇◆→· 는 한글 글꼴에서 거의 한 글자 폭 — 0.6 으로 재면 상자가 실제 글보다 좁다(넉넉하게 잰다)
  expect(labelW('▲ ◐', 10)).toBeCloseTo(10 + 6 + 10, 6);
  expect(labelW('◇3/22 → ◆3/24', 10)).toBeCloseTo(3 * 10 + 10 * 6, 6); // ◇ → ◆ 셋 + ASCII 열
});

test('overlapping labels step down and from the fifth only the glyph is left', () => { // Review Focus 5 · fix 1
  const { marks, tiers, tierGap } = layoutOne(sameDay(6), SPAN, 1028);
  expect(marks.map((m) => m.tier)).toEqual([0, 1, 2, 3, null, null]);
  expect(marks.map((m) => m.glyphOnly)).toEqual([false, false, false, false, true, true]); // 빠듯함 — 이름 대신 ◐ 만
  expect(tiers).toBe(MAX_TIERS);
  expect(tierGap).toBe(Math.min(60, (AXIS_Y - TOP - 36) / 3));
  inRange(marks, 0, 1028);
  const calm = layoutOne(sameDay(6).map((r) => ({ ...r, status: 'ok' as const, glyph: '●' })), SPAN, 1028).marks;
  expect(calm.map((m) => m.glyphOnly)).toEqual([false, false, false, false, false, false]); // 위험하지 않으면 점만
});

test('labels on the same tier do not overlap', () => {
  const { marks } = layoutOne(MANY.rows, flowSpan(MANY, 'all'), 1500);
  for (let k = 0; k < MAX_TIERS; k++) {
    const same = marks.filter((m) => m.tier === k).sort((a, b) => a.L - b.L);
    same.slice(1).forEach((m, i) => expect(same[i].R).toBeLessThan(m.L - 12));
  }
  inRange(marks, 0, 1500);
});

test('names carry the glyph and the second line is the sub label', () => {
  const { marks } = layoutOne(M.rows, flowSpan(M, 'all'), 1200);
  expect(marks.map((m) => m.row.id)).toEqual(['M1', 'M2', 'M3']); // min(◇, ◆) 차례
  expect(marks.map((m) => m.name)).toEqual(['▲ 기초 완료', '▲ 골조 완료', '◐ 준공']);
  expect(marks[1].sub).toBe('◇3/22 → ◆3/24 · +2일 초과'); // Task 3: 끝 조각은 서버 차이 글(deadline_delta_text)
  expect(marks.map((m) => m.glyphOnly)).toEqual([false, false, false]);
  inRange(marks, 0, 1200);
});

test('a mark at the right edge puts its label on the left', () => {
  const [l] = layoutOne([rowAt('2027-12-30')], SPAN, 1028).marks;
  expect(l.side).toBe('left');
  expect(l.tx).toBeCloseTo(l.xf - 8 - 4, 6); // 글 끝(text-anchor end)이 표식 왼쪽
  const [r] = layoutOne([rowAt('2027-03-02')], SPAN, 1028).marks;
  expect(r.side).toBe('right');
  expect(r.tx).toBeCloseTo(r.xf + 8 + 4, 6);
  inRange([l, r], 0, 1028);
});

test('the axis height is a parameter and the gap shrinks with it', () => { // P5
  expect(layoutOne(sameDay(4), SPAN, 1028, 200).tierGap).toBe(Math.min(60, (200 - TOP - 36) / 3));
  expect(layoutOne(sameDay(4), SPAN, 1028, 40).tierGap).toBe(0); // 축이 아주 낮아도 음수 간격 없음
});

test('rows wholly outside the span are not laid out', () => { // Review Focus 5
  const next3 = flowSpan(MANY, 'next3'); // 기준일 3/1 → 3/1 ~ 6/30
  const ids = layoutOne(MANY.rows, next3, 1028).marks.map((m) => m.row.id);
  expect(ids).toHaveLength(17);
  expect(ids).not.toContain('K18'); // ◇ 7/2 · ◆ 7/7 — 둘 다 밖
  expect(ids).not.toContain('K19');
  // fix 2 전에는 ◇ 을 null 로 뺐다 — 이제 끝으로 자르고 잘렸다고 표시한다. 약속일이 완료일 1년 뒤여도 좌표는 기간 안·유한
  const far = { ...row('M3'), promise: '2028-04-09', delta: -260 };
  const { marks } = layoutOne([far], flowSpan(M, 'all'), 1028);
  expect(marks).toHaveLength(1);
  expect([marks[0].xp, marks[0].xpCut, marks[0].xfCut]).toEqual([1028 - PAD, true, false]);
  inRange(marks, 0, 1028);
});

test('next three months keeps a row whose promise is inside and cuts its forecast at the edge', () => { // fix 2
  const span = flowSpan({ ...M, data_date: '2027-06-30' }, 'next3'); // 6/1 ~ 9/30
  const slip: MilestoneRow = { ...row('M2'), promise: '2027-09-26', forecast: '2027-10-05', delta: 7 };
  const before: MilestoneRow = { ...row('M3'), promise: '2027-05-20', forecast: '2027-06-10', delta: 15 };
  // fix round 2 로 바꿈: 창을 가로지르는 줄(5/20 → 10/5)은 이제 놓이므로 「둘 다 밖」은 둘 다 창 뒤인 줄로 본다
  const gone: MilestoneRow = { ...row('M1'), promise: '2027-10-01', forecast: '2027-10-05', delta: 2 };
  const { marks } = layoutOne([slip, before, gone], span, 1028);
  expect(marks.map((m) => m.row.id)).toEqual(['M3', 'M2']); // 둘 다 창 뒤인 M1 만 빠짐
  const [b, s] = marks;
  expect([s.xpCut, s.xfCut, s.xf]).toEqual([false, true, 1028 - PAD]);
  expect(s.xp).toBeCloseTo(xOf(span, 1028, '2027-09-26'), 6);
  expect([b.xpCut, b.xfCut, b.xp]).toEqual([true, false, PAD]);
  inRange(marks, 0, 1028);
});

/** 앞으로 3달(6/1 ~ 9/30) — 기준일 6/30. */
const NEXT3 = flowSpan({ ...M, data_date: '2027-06-30' }, 'next3');
/** ◐ 예상 6/10 · 약속 10/20(창 뒤로 잘림) — 잘린 ◇ 를 기준으로 이름표를 잡으면 그림 왼쪽 밖으로 나갔다. */
const CUT: MilestoneRow = { ...row('M3'), promise: '2027-10-20', forecast: '2027-06-10', delta: -95 };
const AFTER: MilestoneRow = { ...row('M2'), id: 'M9', promise: '2027-07-20', forecast: '2027-07-22', delta: 2 };

test('a cut promise does not push the label out of the picture or block the tier', () => { // fix round 2 — 1
  const { marks } = layoutOne([CUT, AFTER], NEXT3, 1028);
  const [c, a] = marks;
  expect([c.row.id, c.xpCut, c.xp, c.side]).toEqual(['M3', true, 1028 - PAD, 'right']); // 잘리지 않은 ◆ 바로 오른쪽
  expect(c.tx).toBeCloseTo(c.xf + 8 + 4, 6);
  expect(c.R).toBeLessThan(a.L - 12); // 상자는 이름표 글까지 — 잘린 ◇ 까지의 선은 단을 막지 않는다
  expect([c.tier, a.tier]).toEqual([0, 0]);
  inRange(marks, 0, 1028);
  const lane = layoutGroups({ ...M, groups: [M.groups[0]] }, [CUT, AFTER].map((r) => ({ ...r, group: '1' })), NEXT3, 1028).lanes[0].marks;
  expect(lane.map((m) => [m.row.id, m.tier, m.below])).toEqual([['M3', 0, false], ['M9', 0, false]]);
  inRange(lane, GROUP_NAME_W, 1028);
});

test('a label with no room on either side is pulled inside the picture', () => { // fix round 2 — 1
  const long: MilestoneRow = { ...CUT, name: '아주 긴 이름의 마일스톤 '.repeat(4) };
  const [m] = layoutOne([long], NEXT3, 400).marks;
  expect(m.tx).toBeGreaterThanOrEqual(PAD);
  inRange([m], 0, 400);
  const [g] = layoutGroups({ ...M, groups: [M.groups[0]] }, [{ ...long, group: '1' }], NEXT3, 600).lanes[0].marks;
  inRange([g], GROUP_NAME_W, 600);
});

test('an unfinished row whose promise and forecast straddle the window is laid out', () => { // fix round 2 — 2
  const across: MilestoneRow = { ...row('M2'), promise: '2027-05-20', forecast: '2027-10-05', delta: 99 };
  const [m] = layoutOne([across], NEXT3, 1028).marks;
  expect([m.xp, m.xpCut, m.xf, m.xfCut]).toEqual([PAD, true, 1028 - PAD, true]);
  expect(m.tx).toBeGreaterThan(PAD + 200); // 이름표는 창 안 가운데 쪽
  inRange([m], 0, 1028);
  const [g] = layoutGroups({ ...M, groups: [M.groups[0]] }, [{ ...across, group: '1' }], NEXT3, 1028).lanes[0].marks;
  expect([g.xpCut, g.xfCut, g.tier]).toEqual([true, true, 0]);
  inRange([g], GROUP_NAME_W, 1028);
});

test('a finished row is laid out only when its actual date is in the window', () => { // fix round 2 — 3
  const done = (id: string, forecast: string): MilestoneRow => ({
    ...row('M1'), id, done: true, status: 'done', glyph: '✓', status_text: '완료 · 2일 앞섬', promise: '2027-06-15', forecast, delta: -2, days_left: null,
  });
  const { marks } = layoutOne([done('early', '2027-05-28'), done('in', '2027-06-11')], NEXT3, 1028);
  expect(marks.map((m) => [m.row.id, m.xpCut, m.xfCut])).toEqual([['in', false, false]]); // 실적이 창 앞이면 놓지 않음
});

/** 같은 묶음 줄·같은 단(위/아래 · tier)의 이름표가 8px 넘게 떨어져 있는가. */
function noLaneOverlap(lane: GroupLane) {
  for (const below of [false, true]) {
    for (const tier of [0, 1]) {
      const same = lane.marks.filter((m) => m.tier === tier && m.below === below).sort((a, b) => a.L - b.L);
      same.slice(1).forEach((m, i) => expect(same[i].R + 8).toBeLessThanOrEqual(m.L));
    }
  }
}

test.each([1028, 1500, 1806, 1836])('group lanes: every risky row keeps its name or glyph (width %i)', (w) => { // fix 1
  const { lanes } = layoutGroups(MANY, MANY.rows, flowSpan(MANY, 'all'), w);
  expect(lanes.map((l) => l.group.name)).toEqual(['토공', '기초', '지하', '골조', '외장']);
  expect(lanes.map((l) => l.marks.length)).toEqual([4, 4, 4, 4, 3]);
  const marks = lanes.flatMap((l) => l.marks);
  const risky = marks.filter((m) => m.row.status === 'late' || m.row.status === 'tight');
  const named = marks.filter((m) => m.tier !== null);
  expect(named.length + marks.filter((m) => m.glyphOnly).length).toBe(risky.length);
  expect(risky.filter((m) => m.tier === null && !m.glyphOnly)).toEqual([]); // 점만인 위험 줄 없음
  expect(named.map((m) => m.row.id).sort()).toEqual(['K13', 'K14', 'K15', 'K16', 'K17', 'K18']);
  expect(marks.filter((m) => m.tier === null).map((m) => m.row.id).sort()).toEqual(
    ['K01', 'K02', 'K03', 'K04', 'K05', 'K06', 'K07', 'K08', 'K09', 'K10', 'K11', 'K12', 'K19']);
  lanes.forEach(noLaneOverlap);
  for (const l of lanes) inRange(l.marks, GROUP_NAME_W, w);
});

/** 묶음 줄 이름표 글 상자(x 범위 × y 범위) — 글 높이는 NAME_PX 기준(글 기준선 위 NAME_PX − 3 · 아래 3), 폭은 labelW(LANE_PX). */
function textBoxes(lanes: GroupLane[]) {
  return lanes.flatMap((l) => l.marks.filter((m) => m.tier !== null).map((m) => {
    const ly = laneLabelY(l.y, m.below, m.tier!), lw = labelW(m.name, LANE_PX);
    const [x0, x1] = m.side === 'right' ? [m.tx, m.tx + lw] : [m.tx - lw, m.tx];
    return { id: m.row.id, lane: l.group.code, x0, x1, y0: ly - (NAME_PX - 3), y1: ly + 3 };
  }));
}

test.each([1028, 1500, 1806, 1836])('no two lane labels overlap anywhere, and groups are apart (width %i)', (w) => { // 후속 고침 1·2
  const { lanes, dividers } = layoutGroups(MANY, MANY.rows, flowSpan(MANY, 'all'), w);
  const boxes = textBoxes(lanes);
  expect(boxes).toHaveLength(6);
  for (const a of boxes) {
    for (const b of boxes) {
      if (a === b) continue;
      const hit = a.x0 < b.x1 && b.x0 < a.x1 && a.y0 < b.y1 && b.y0 < a.y1;
      expect(hit ? `${a.id}×${b.id}` : '').toBe(''); // 묶음을 가리지 않고 모든 쌍
    }
  }
  // 묶음마다 [가장 위 글 윗끝, 가장 아래 글 아랫끝](이름표 없으면 줄 자체) — 이웃 묶음과 겹치지 않고 사이 ≥ 14, 구분선은 그 사이
  const bands = lanes.map((l) => {
    const mine = boxes.filter((b) => b.lane === l.group.code);
    return [Math.min(l.y, ...mine.map((b) => b.y0)), Math.max(l.y, ...mine.map((b) => b.y1))];
  });
  expect(dividers).toHaveLength(lanes.length - 1);
  bands.slice(1).forEach(([top], i) => {
    expect(top - bands[i][1]).toBeGreaterThanOrEqual(14);
    expect(top - bands[i][1]).toBeGreaterThanOrEqual(LANE_STEP);
    expect(dividers[i]).toBeGreaterThan(bands[i][1]);
    expect(dividers[i]).toBeLessThan(top);
  });
});

/** MANY · 폭 1028: 골조의 위험 넷 K13 ▲ 6/2 · K14 ▲ 6/9 · K15 ◐ 6/16 · K16 ▲ 6/23 → 위0 · 아래0 · 위1 · 아래1. */
const LANE_1028 = [['K13', false, 0], ['K14', true, 0], ['K15', false, 1], ['K16', true, 1]];
/**
 * 후속 고침 2 로 바뀜: 줄 사이 = max(row, 위 줄의 아래 글 깊이 + LANE_STEP + 아래 줄의 위 글 높이).
 * LANE_STEP 17: 지하 → 골조 = 0 + 17 + (19 + 17) = 53 · 골조 → 외장 = (22 + 17) + 17 + 19 = 75 · 끝 = 외장 + 44 + 28.
 */
const Y_1028 = [20, 64, 108, 161, 236];
const H_1028 = 236 + GROUP_ROW + 28; // 308

test('group lanes alternate above and below, two deep, and the busy lane grows', () => { // fix 1
  const { lanes, height } = layoutGroups(MANY, MANY.rows, flowSpan(MANY, 'all'), 1028);
  const frame = lanes[3]; // 골조 — 위험 넷이 한 주 간격
  expect(frame.marks.filter((m) => m.tier !== null).map((m) => [m.row.id, m.below, m.tier])).toEqual(LANE_1028);
  expect(lanes.map((l) => l.y)).toEqual(Y_1028);
  expect(height).toBe(H_1028);
  for (const l of lanes) inRange(l.marks, GROUP_NAME_W, 1028);
});

test('a lane with no room left keeps only the glyph', () => { // fix 1
  const lane = (rows: MilestoneRow[]) => layoutGroups({ ...M, groups: [M.groups[0]] }, rows, SPAN, 1028).lanes[0].marks;
  const late = (id: string): MilestoneRow => ({ ...row('M1'), id, promise: '2027-06-01', forecast: '2027-06-04' });
  const got = lane(['a', 'b', 'c', 'd', 'e'].map(late));
  expect(got.map((m) => [m.below, m.tier, m.glyphOnly])).toEqual([
    [false, 0, false], [true, 0, false], [false, 1, false], [true, 1, false], [false, null, true]]);
  inRange(got, GROUP_NAME_W, 1028);
});

test('the lane height is a parameter', () => { // P5 — PDF 는 묶음 줄을 낮게
  const quiet = { ...MANY, rows: MANY.rows.filter((r) => r.status !== 'late' && r.status !== 'tight') };
  const flat = layoutGroups(quiet, quiet.rows, flowSpan(MANY, 'all'), 1200, 28);
  expect(flat.lanes.map((l) => l.y)).toEqual([20, 48, 76, 104, 132]); // 늘어난 단이 없으면 20 + i × row
  expect(flat.height).toBe(20 + 5 * 28 + 28);
  const low = layoutGroups(MANY, MANY.rows, flowSpan(MANY, 'all'), 1028, 28);
  expect(low.height).toBe(262); // 20 · 48 · 76 · 129 · 204 → 204 + max(28, 22 + 8) + 28 — 후속 고침 2 로 글 깊이가 줄 높이보다 앞선다
  for (const l of flat.lanes) inRange(l.marks, GROUP_NAME_W, 1200);
  for (const l of low.lanes) inRange(l.marks, GROUP_NAME_W, 1028);
});

test('no milestones lays out nothing', () => {
  expect(layoutOne(NONE.rows, flowSpan(NONE, 'all'), 1028).marks).toEqual([]);
  expect(layoutGroups(NONE, NONE.rows, flowSpan(NONE, 'all'), 1028)).toEqual({ lanes: [], height: 48, dividers: [] });
});

// Task 6: 띠(다 · 라 꼴)는 이름표 단 0 — 모든 표식이 축 위에, 위험한 줄은 모양 글자(설계 5-2 · Ruling I1).
test('with no tiers every mark sits on the axis and risky ones keep their glyph', () => {
  const { marks, tiers } = layoutOne(M.rows, flowSpan(M, 'all'), 560, 30, 0);
  expect(tiers).toBe(0);
  expect(marks.every((m) => m.tier === null)).toBe(true);
  expect(marks.filter((m) => m.glyphOnly).map((m) => m.row.id).sort()).toEqual(['M1', 'M2', 'M3']);
  expect(layoutOne(M.rows, flowSpan(M, 'all'), 560, 30).tiers).toBeGreaterThan(0); // 기본은 MAX_TIERS 까지
});
