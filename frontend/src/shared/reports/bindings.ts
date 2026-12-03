// 연결 자료 등록부(서버 GET /api/reports/bindings) — 고르개의 묶음 · 이름표 · 블록 종류 · 절반 허락 · 여는 창.
// 한 번만 읽어 모듈 안에 기억하고 모든 화면이 나눠 쓴다. 읽기 전 · 못 읽었을 때(옛 서버 · 오류)는 옛 열 가지(FALLBACK).
import { api } from '../api';
import type { BlockKind } from './reportsApi';

export interface BindingOption {
  id: string;
  label: string;
  group: string;
  kind: BlockKind;
  half: boolean;
  window: string | null;
}

/** 등록부가 모르는 id 의 이름표(화면은 직접 입력으로 다룬다). */
export const UNKNOWN_LABEL = '알 수 없는 연결 자료';

const opt = (id: string, label: string, group: string, kind: BlockKind, half: boolean): BindingOption => ({ id, label, group, kind, half, window: null });

/** 등록부를 못 받았을 때만 — 옛 고르개의 열 가지(이름 · 종류 그대로), 묶음은 서버 등록부와 같다. */
const FALLBACK: readonly BindingOption[] = [
  opt('summary_prose', '에이전트 진행 요약 (문장 작성)', '요약·지표', 'prose', true),
  opt('kpi_summary', '핵심 일정 지표 (KPI)', '요약·지표', 'kpi', true),
  opt('s_curve_month', '월간 진도율 S-커브 차트', '요약·지표', 'chart', true),
  opt('spi_trend', '일정 수행 지수(SPI) 추이 차트', '요약·지표', 'chart', true),
  opt('milestone_table', '마일스톤 달성·예측 표', '기한·마일스톤', 'table', false),
  opt('wbs_table', 'WBS 작업 분류별 진도율 표', '실적·변경', 'table', false),
  opt('lookahead_3w', '예정 일정 (Lookahead) 표', '실적·변경', 'table', false),
  opt('delay_table', '지연 현황 및 만회 대책 표', '지연·만회', 'table', false),
  opt('scenario_compare', '만약에 시나리오 비교 표', '지연·만회', 'table', false),
  opt('manual_input', '직접 입력', '그 밖', 'manual', true),
];
const FALLBACK_GROUPS = ['요약·지표', '기한·마일스톤', '실적·변경', '지연·만회', '위험·조건', '그 밖'];

let items: readonly BindingOption[] = FALLBACK;
let groups: readonly string[] = FALLBACK_GROUPS;
let pending: Promise<void> | null = null;

/** GET /api/reports/bindings — 받은 것은 모듈 안에 기억하고, 동시에 불러도 요청은 하나. 실패하거나 모양이 다르면 그동안
 *  FALLBACK 을 두고 기억을 지워 다음에 부르는 곳(다음 불러오기 · 다시 로그인한 뒤 창 열기)이 다시 묻는다. 던지지 않는다. */
export function loadBindings(): Promise<void> {
  pending ??= api<{ groups: string[]; items: BindingOption[] }>('/api/reports/bindings')
    .then((res) => {
      if (!Array.isArray(res?.groups) || !Array.isArray(res?.items) || res.items.length === 0) throw new Error('bad registry');
      items = res.items;
      groups = res.groups;
    })
    .catch(() => {
      pending = null;
    });
  return pending;
}

/** 시험 전용 — 기억한 등록부를 잊는다(시험끼리 차례에 기대지 않게). */
export function resetBindings(): void {
  items = FALLBACK;
  groups = FALLBACK_GROUPS;
  pending = null;
}

/** 서버가 준 묶음 차례(묶음에 없는 이름은 뒤에 처음 나온 차례로). 항목 없는 묶음은 뺀다. */
export function bindingGroups(): { group: string; items: BindingOption[] }[] {
  const names = [...groups, ...items.map((o) => o.group).filter((g) => !groups.includes(g))];
  return [...new Set(names)].map((group) => ({ group, items: items.filter((o) => o.group === group) })).filter((g) => g.items.length > 0);
}

const find = (id: string | null) => items.find((o) => o.id === id);

export const isKnownBinding = (id: string): boolean => find(id) !== undefined;

/** 화면 이름. null 은 빈 글, 등록부가 모르는 id 는 「알 수 없는 연결 자료」. */
export function bindingLabel(id: string | null): string {
  if (id === null) return '';
  return find(id)?.label ?? UNKNOWN_LABEL;
}

/** 블록 종류 — 모르는 id 는 직접 입력(manual). */
export function bindingKindOf(id: string): BlockKind {
  return find(id)?.kind ?? 'manual';
}

export function allowsHalf(id: string): boolean {
  return find(id)?.half ?? false;
}

/** 「외 n개」 옆 [창에서 보기]가 여는 프로그램 id — 없으면 null. */
export function windowOf(id: string): string | null {
  return find(id)?.window ?? null;
}
