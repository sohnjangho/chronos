// 마일스톤 화면 글: 서버 값(날짜·근무일·상태 글)을 글로 바꾸기만 한다(계산 없음).
import type { MilestoneRow, Status } from './milestonesApi';

/** 약속일이 무엇인가 — 창 머리와 PDF 상태 범례가 같은 낱말로 쓴다(최종 검토 F-M). */
export const PROMISE_DAY_NOTE = '약속일 = 날짜 조건이 있으면 그 날, 없으면 기준 계획';

/** 2027-03-22 → 3/22(흐름·「왜」). */
export const md = (d: string) => `${Number(d.slice(5, 7))}/${Number(d.slice(8, 10))}`;

/** 2027-03-22 → 03.22, 없으면 —(표의 날짜 칸). */
export const mdDot = (d: string | null) => (d ? d.slice(5).replace('-', '.') : '—');

/** 약속 대비(근무일) → 「+2일 늦음」 · 「7일 일찍」 · 「그날」 · 없으면 —. */
export function deltaText(delta: number | null): string {
  if (delta === null) return '—';
  if (delta === 0) return '그날';
  return delta > 0 ? `+${delta}일 늦음` : `${-delta}일 일찍`;
}

/** 남은 날(달력 날) → 「19일」 · 「3일 지남」 · 끝났거나 약속일이 없으면 —. */
export function daysLeftText(row: MilestoneRow): string {
  if (row.done || row.days_left === null) return '—';
  return row.days_left < 0 ? `${-row.days_left}일 지남` : `${row.days_left}일`;
}

/** 지금 예상일(끝났으면 「실적」을 붙인다). */
export const forecastText = (row: MilestoneRow) => `${mdDot(row.forecast)}${row.done ? ' 실적' : ''}`;

const DONE_HEAD = '끝남 · ';

/** 흐름 이름표의 둘째 줄. 끝난 줄은 서버 status_text 의 「끝남 · 」 뒤 조각을 쓴다. */
export function subLabel(row: MilestoneRow): string {
  const f = md(row.forecast);
  if (row.done) return row.status_text.startsWith(DONE_HEAD) ? `${f} ${row.status_text.slice(DONE_HEAD.length)}` : f;
  if (row.promise === null) return `◆${f}`;
  const p = md(row.promise);
  if (row.status === 'late') return `◇${p} → ◆${f} · ${row.delta}일 늦음`;
  if (row.delta === 0) return row.promise === row.forecast ? `◇◆ ${f} 그날` : `◆${f} · ◇${p} · 그날`; // 서버 약속 대비(근무일)로 — 표와 같은 말
  return `◆${f} · ◇${p} · 여유 ${-(row.delta ?? 0)}일`;
}

/** 상태 → 색 class(색만으로 말하지 않는다 — 모양 glyph 와 글이 함께 간다). */
export const TONE: Record<Status, string> = {
  late: 'is-late', tight: 'is-tight', ok: 'is-ok', done: 'is-done', planned: 'is-planned',
};
