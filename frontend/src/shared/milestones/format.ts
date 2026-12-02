// 마일스톤 화면 글: 서버 값(날짜·근무일·상태 글·차이 글)을 글로 바꾸기만 한다(계산 없음).
// 화면에만 있는 글(머리 · 칸 이름 · 칩 · 거르기 · 범례 · 판 제목 · 풀이)은 모두 여기 — 창 · 판 · 차트 · PDF 가 가져다 쓴다(설계 3-0).
import type { MilestoneGroup, MilestoneRow, Status } from './milestonesApi';

export const TITLE = '마일스톤 추적';

/** 기한이 무엇인가 — 머리와 PDF 상태 범례가 같은 낱말로 쓴다(최종 검토 F-M). */
export const DEADLINE_NOTE = '기한 = 날짜 조건의 날, 없으면 Plan 과 비교';

/** 표 칸 이름(표와 PDF 가 함께 쓴다). */
export const COL = {
  status: '상태', name: '마일스톤', kind: '기한 종류', forecast: '실적·예측', deadline: '기한', deadlineDelta: '기한 대비',
  plan: 'Plan', left: '잔여일', critical: '크리티컬', reason: '사유',
} as const;

/** 「크리티컬」의 마우스 풀이. */
export const CRITICAL_TIP = '크리티컬 패스 위의 마일스톤 — 늦으면 전체 완료도 늦어집니다';

/** 상태 칩 이름(모양 글자와 글이 함께). */
export const CHIP: Record<'all' | 'late' | 'tight' | 'ok' | 'done', string> = {
  all: '모두', late: '▲ 지연 전망', tight: '◐ 여유 부족', ok: '● 기한·계획 내', done: '✓ 완료',
};

/** 기한 종류 거르기: 이름 · 기한 있는 것만 | 모두. */
export const SCOPE = { label: '기한 종류로 거르기', only: '기한 있는 것만', all: '모두' } as const;

/** 차트 범례 넷(◇ · ◆ · 빨간 실선 · 초록 점선) — FlowSvg Legend 와 PDF 범례 폭이 쓴다. */
export const LEGEND = ['기한(없으면 Plan)', '예측(완료는 실적)', '기한 초과', '기한까지 여유'] as const;

/** 차트 그림의 접근 이름 · 기간 전환 묶음 이름. */
export const CHART = { name: '마일스톤 차트', lanes: '마일스톤 차트(묶음마다 한 줄)', period: '차트 기간' } as const;

/** PDF 쪽 끝의 상태 범례(R1: 여유 부족은 기한 줄에만). */
export const STATUS_LEGEND = `▲ 지연 전망 · ◐ 여유 부족(기한까지 여유 7근무일 이하) · ● 기한·계획 내 · ✓ 완료 — ${DEADLINE_NOTE}`;

/** 지연 분석에 반영된 지연 사건이 없을 때(설계 4절 — 원인을 짐작해 적지 않는다). */
export const NO_DELAYS = '반영된 지연 사건이 없습니다';

/** 지연 분석 판: 판 이름 · 소제목 둘 · 지연 표 머리. */
export const WHY = { panel: '지연 분석', chain: '선행 작업 경로', delays: '반영된 지연 사건', head: ['대상 액티비티', '일수', '사건(원인)', '발생'] } as const;

/** 서버가 준 글, 없으면(null) 「—」. */
export const dash = (text: string | null) => text ?? '—';

/** 묶음 머리: 「4개 · 지연 전망 3 · 여유 부족 1」(0 인 조각은 뺀다). */
export function groupNote(g: MilestoneGroup): string {
  return [`${g.total}개`, g.late ? `지연 전망 ${g.late}` : '', g.tight ? `여유 부족 ${g.tight}` : ''].filter(Boolean).join(' · ');
}

/** 차트 카드 제목: 많으면 「마일스톤 차트 — 묶음마다 한 줄(n개)」, 아니면 「마일스톤 차트 — {기간}」. */
export function chartTitle(many: boolean, count: number, period: string): string {
  return many ? `${CHART.name} — 묶음마다 한 줄(${count}개)` : `${CHART.name} — ${period}`;
}

/** 지연 분석 판 제목: 지연 전망 · 여유 부족이면 그 분석, 그 밖은 이름만. */
export function whyTitle(row: MilestoneRow): string {
  if (row.status === 'late') return `${WHY.panel} — ${row.name}`;
  return row.status === 'tight' ? `여유 부족 분석 — ${row.name}` : row.name;
}

/** PDF 상자 제목: 「▲ {이름} — 지연 분석」 · 「◐ {이름} — 여유 부족 분석」. */
export function whyBoxTitle(row: MilestoneRow): string {
  return `${row.glyph} ${row.name} — ${row.status === 'late' ? WHY.panel : '여유 부족 분석'}`;
}

/** 열린(예측에 아직 반영 안 된) 지연 사건 한 줄. */
export function openDelays(n: number, names: string[]): string {
  return `열린 지연 사건 ${n}건(${names.join(', ')}) — 예측에 아직 반영 안 됨`;
}

/** 2027-03-22 → 3/22(차트 · 지연 분석). */
export const md = (d: string) => `${Number(d.slice(5, 7))}/${Number(d.slice(8, 10))}`;

/** 차트의 기준일 세로선 글. */
export const dataDateLabel = (d: string) => `Data Date ${md(d)}`;

/** 2027-03-22 → 03.22, 없으면 —(표의 날짜 칸). */
export const mdDot = (d: string | null) => (d ? d.slice(5).replace('-', '.') : '—');

/** 잔여일(달력일) → 「19일」 · 「3일 지남」 · 완료했거나 서버가 주지 않으면(기한 없는 줄) —. */
export function daysLeftText(row: MilestoneRow): string {
  if (row.done || row.days_left === null) return '—';
  return row.days_left < 0 ? `${-row.days_left}일 지남` : `${row.days_left}일`;
}

/** 실적·예측(완료했으면 「실적」을 붙인다). */
export const forecastText = (row: MilestoneRow) => `${mdDot(row.forecast)}${row.done ? ' 실적' : ''}`;

const DONE_HEAD = '완료 · ';

/**
 * 차트 이름표의 둘째 줄. 완료한 줄은 서버 status_text 의 「완료 · 」 뒤 조각을 쓴다. 끝 조각은 표의 차이 칸과 같은
 * 서버 글(기한 줄은 deadline_delta_text, 기한 없는 줄은 plan_delta_text) — 다시 만들지 않는다.
 */
export function subLabel(row: MilestoneRow): string {
  const f = md(row.forecast);
  if (row.done) return row.status_text.startsWith(DONE_HEAD) ? `${f} ${row.status_text.slice(DONE_HEAD.length)}` : f;
  if (row.promise === null) return `◆${f}`;
  const p = md(row.promise);
  const diff = dash(row.deadline_delta_text ?? row.plan_delta_text);
  if (row.status === 'late') return `◇${p} → ◆${f} · ${diff}`;
  if (row.delta === 0) return row.promise === row.forecast ? `◇◆ ${f} ${diff}` : `◆${f} · ◇${p} · ${diff}`;
  return `◆${f} · ◇${p} · ${diff}`;
}

/** 상태 → 색 class(색만으로 말하지 않는다 — 모양 glyph 와 글이 함께 간다). */
export const TONE: Record<Status, string> = {
  late: 'is-late', tight: 'is-tight', ok: 'is-ok', done: 'is-done', planned: 'is-planned',
};
