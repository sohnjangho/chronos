// 마일스톤 표의 너비별 꼴 다섯(설계 5-2 의 가 · 나 · 다 · 라 · 마) — 순수 함수와 상수만. 꼴은 고른 너비(span)가 아니라
// 표 자리의 실제 안쪽 폭(px)으로 정한다. 경계는 설계 값(±40 안에서 옮기면 이 상수와 shape.test.ts 를 함께 고친다).

/** a 가 · b 나 · c 다 · d 라 · e 마. */
export type Shape = 'a' | 'b' | 'c' | 'd' | 'e';

/** 꼴마다의 가장 좁은 폭(px, 그 값 이상이면 그 꼴). 마는 그 밖 전부. */
export const SHAPE_MIN = { a: 1200, b: 860, c: 580, d: 360 } as const;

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
