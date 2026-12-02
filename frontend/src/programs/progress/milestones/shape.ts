// 마일스톤 표의 너비별 꼴 다섯(설계 5-2 의 가 · 나 · 다 · 라 · 마) — 순수 함수와 상수만. 꼴은 고른 너비(span)가 아니라
// 표 자리의 실제 안쪽 폭(px)으로 정한다. 경계는 설계 값(±40 안에서 옮기면 이 상수와 shape.test.ts 를 함께 고친다).

/** a 가 · b 나 · c 다 · d 라 · e 마. */
export type Shape = 'a' | 'b' | 'c' | 'd' | 'e';

/** 꼴마다의 가장 좁은 폭(px, 그 값 이상이면 그 꼴). 마는 그 밖 전부. 가는 설계 1,200 에서 1,180 으로(R-42 — FHD 2/3 너비 1,194px 가 가 꼴). */
export const SHAPE_MIN = { a: 1180, b: 860, c: 580, d: 360 } as const;

export function shapeOf(innerWidth: number): Shape {
  if (innerWidth >= SHAPE_MIN.a) return 'a';
  if (innerWidth >= SHAPE_MIN.b) return 'b';
  if (innerWidth >= SHAPE_MIN.c) return 'c';
  if (innerWidth >= SHAPE_MIN.d) return 'd';
  return 'e';
}

export type ColKey = 'status' | 'name' | 'kind' | 'forecast' | 'deadline' | 'deadlineDelta' | 'plan' | 'planDelta' | 'left' | 'critical' | 'reason';

const ALL: readonly ColKey[] = ['status', 'name', 'kind', 'forecast', 'deadline', 'deadlineDelta', 'plan', 'planDelta', 'left', 'critical', 'reason'];

/**
 * 꼴마다의 칸(가의 차례 그대로). 가 11칸 · 나는 잔여일 · 사유를 뺀 9칸(사유는 줄의 마우스 풀이 · 지연 분석) · 다 7칸 ·
 * 라 4칸(날짜는 이름 칸 둘째 줄) · 마 2칸(두 기준은 이름 칸 둘째 줄). 두 차이 칸은 마를 빼고 어느 꼴에서도 남는다.
 */
export const SHAPE_COLS: Record<Shape, readonly ColKey[]> = {
  a: ALL,
  b: ALL.filter((k) => k !== 'left' && k !== 'reason'),
  c: ['status', 'name', 'forecast', 'deadline', 'deadlineDelta', 'plan', 'planDelta'],
  d: ['status', 'name', 'deadlineDelta', 'planDelta'],
  e: ['status', 'name'],
};

/** 표 머리 위 묶음 머리 둘: ◇ 기한 대비(기한 · 차이) · ─ Plan 대비(Plan · 차이). */
export const GROUPS: { key: 'deadline' | 'plan'; cols: readonly ColKey[] }[] = [
  { key: 'deadline', cols: ['deadline', 'deadlineDelta'] },
  { key: 'plan', cols: ['plan', 'planDelta'] },
];

/**
 * 꼴마다의 차트. full = 위젯을 「전체」 너비로 골랐는가.
 * 「전체」(설계 5-2): 가 · 나 이름표 있는 차트 · 다 · 라 모양만 있는 한 줄 띠(높이 54) · 마 없음.
 * 440 카드(R-24 · R-28): 가 · 나는 띠(이름표 차트 290 이 들면 표가 카드 밖으로 밀린다), 다 · 라 · 마는 없음(띠가 표 몸통 자리를 먹는다).
 */
export type ChartMode = 'full' | 'band' | 'none';
export function chartOf(s: Shape, full: boolean): ChartMode {
  const wide = s === 'a' || s === 'b';
  if (full) return wide ? 'full' : s === 'e' ? 'none' : 'band';
  return wide ? 'band' : 'none';
}

/**
 * 지연 분석 판이 열리는 방식(설계 5-4 — 표 자리의 안쪽 폭): split 1,400 이상 표 44% · 판 56% · side 700 ~ 1,399 표 300px(2칸) 옆 ·
 * replace 700 미만 판이 표 자리를 대신한다.
 */
export type PanelMode = 'split' | 'side' | 'replace';
export const PANEL_MIN = { split: 1400, side: 700 } as const;

export function panelOf(innerWidth: number): PanelMode {
  if (innerWidth >= PANEL_MIN.split) return 'split';
  return innerWidth >= PANEL_MIN.side ? 'side' : 'replace';
}

/**
 * 판이 열렸을 때 표에 남는 칸. split 7칸 — R-19: 설계 5-4 의 「기한 종류」 대신 「Plan 대비」(두 기준이 표에서 사라지지 않는다 ·
 * 기한 종류는 판 머리 줄과 줄 title 에서). side 2칸 = 300px 표의 마 꼴(두 기준은 이름 칸 둘째 줄).
 */
export const PANEL_COLS: Record<'split' | 'side', readonly ColKey[]> = {
  split: ['status', 'name', 'forecast', 'deadline', 'deadlineDelta', 'planDelta', 'critical'],
  side: SHAPE_COLS.e,
};
