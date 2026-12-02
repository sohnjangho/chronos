// 마일스톤 표 칸의 온 이름과 글 값 — 서버 글과 format.ts 함수를 그대로 쓴다(다시 만들지 않는다). 표 칸과 숨은 칸 풀이
// (줄 · 이름 칸의 title, R-18 ①)가 같은 글을 쓴다.
import { COL, dash, daysLeftText, forecastText, mdDot } from '../../../shared/milestones/format';
import type { MilestoneRow } from '../../../shared/milestones/milestonesApi';
import { SHAPE_COLS, type ColKey } from './shape';

/** 칸의 온 이름(숨은 칸 풀이 · 접근 이름). 표 머리에서 묶음 안 차이 칸은 「차이」만 보인다. */
export const LABEL: Record<ColKey, string> = {
  status: COL.status, name: COL.name, kind: COL.kind, forecast: COL.forecast, deadline: COL.deadline, deadlineDelta: COL.deadlineDelta,
  plan: COL.plan, planDelta: COL.planDelta, left: COL.left, critical: COL.critical, reason: COL.reason,
};

/** 칸의 글(없으면 「—」). 사유는 자르지 않은 글, 크리티컬은 배지 글(아니면 「—」). */
export function textOf(k: ColKey, r: MilestoneRow): string {
  switch (k) {
    case 'status': return `${r.glyph} ${r.status_text}`;
    case 'name': return r.name;
    case 'kind': return r.kind_label;
    case 'forecast': return forecastText(r);
    case 'deadline': return mdDot(r.deadline);
    case 'deadlineDelta': return dash(r.deadline_delta_text);
    case 'plan': return mdDot(r.plan);
    case 'planDelta': return dash(r.plan_delta_text);
    case 'left': return daysLeftText(r);
    case 'critical': return r.critical ? COL.critical : '—';
    case 'reason': return r.reason_full || '—';
  }
}

/**
 * 지금 그린 칸(cols)에 없는 칸을 「칸 이름: 값」 한 줄씩(가의 차례). 꼴 이름이 아니라 실제 칸으로 세어 판이 열린 때의 칸에도 맞다.
 * 크리티컬인 줄은 「크리티컬」 한 낱말(배지와 같은 글). 숨은 칸이 없으면 빈 글.
 */
export function hiddenText(r: MilestoneRow, cols: readonly ColKey[]): string {
  return SHAPE_COLS.a
    .filter((k) => !cols.includes(k))
    .map((k) => (k === 'critical' && r.critical ? COL.critical : `${LABEL[k]}: ${textOf(k, r)}`))
    .join('\n');
}
