// 조건 화면의 글·분류·값 읽기. 날짜 계산은 하지 않는다(서버가 계산한 날짜를 보이기만 한다).
import type { BadgeProps } from '../../shared/ui/Badge';
import type { Cond, CondView, Layer, State } from './condApi';

export const STATE_LABEL: Record<State, string> = {
  passed: '통과',
  violated: '위반',
  uncheckable: '자동 점검 안 됨',
  off: '꺼짐',
};

export const STATE_TONE: Record<State, NonNullable<BadgeProps['tone']>> = {
  passed: 'success',
  violated: 'danger',
  uncheckable: 'neutral',
  off: 'neutral',
};

export const LAYERS: { layer: Layer; title: string; lock?: string; note: string }[] = [
  { layer: 'base', title: '① 기본 규칙', lock: '못 바꿈', note: '모든 일정에 항상 적용' },
  { layer: 'domain', title: '② 분야 규칙', lock: '관리자만 수정', note: '분야 묶음에 들어 있음 · 이 일정에서 켜고 끄기' },
  { layer: 'mine', title: '③ 내 규칙', note: '에이전트가 제안 → 승인 뒤 저장 · 여기서 켜고 끄기·지우기·이 일정에 넣기' },
  { layer: 'input', title: '④ 입력 조건', note: '대화와 질문지에서 뽑음 · 이 일정에만 적용' },
];

/** 조건 종류의 묶음(많은 조건을 훑어보게). 차례대로 보인다. */
export const GROUPS: { label: string; kinds: string[] }[] = [
  { label: '자원', kinds: ['resource_cap'] },
  { label: '날짜', kinds: ['finish_by', 'start_after', 'milestone_by', 'start_on'] },
  { label: '달력·금지 기간', kinds: ['calendar', 'blocked_period'] },
  { label: '간격·기간', kinds: ['min_gap', 'max_duration', 'duration_per_unit'] },
  { label: '말로 된 조건', kinds: ['text_only'] },
];
const OTHER = '그 밖';

export function groupOf(kind: string): string {
  return GROUPS.find((g) => g.kinds.includes(kind))?.label ?? OTHER;
}

/** 한 칸의 조건을 묶음 차례로 나눈다(빈 묶음은 뺀다). */
export function grouped(items: Cond[]): { label: string; items: Cond[] }[] {
  const order = [...GROUPS.map((g) => g.label), OTHER];
  return order.map((label) => ({ label, items: items.filter((c) => groupOf(c.kind) === label) })).filter((g) => g.items.length);
}

type Resources = CondView['resources'];

const resourceOf = (c: Cond, resources: Resources) => resources.find((r) => r.id === c.params.resource_id);

const dot = (v: unknown) => String(v ?? '').replaceAll('-', '.');

function holidays(v: unknown): string {
  if (v === 'KR') return ' · 한국 공휴일 쉼';
  return Array.isArray(v) && v.length ? ` · 공휴일 ${v.length}일` : '';
}

/**
 * 조건의 이름. 값이 있는 종류는 종류와 지금 값으로 만든다(예 「준공 기한 2027.09.30」 — 서버 words.condition_text 와
 * 같은 꼴, 자원은 자원 이름만: 수량은 칸에 보인다). 기본 규칙과 그 밖 종류는 조건 글(없으면 id).
 * deadlineLabel 은 분야의 기한 낱말(서버 deadline_label) — finish_by 의 이름이다.
 */
export function condLabel(c: Cond, resources: Resources, deadlineLabel = '완료 기한'): string {
  const p = c.params;
  if (c.layer === 'base') return c.text || c.id; // 기본 규칙은 값이 없다(base.calendar 도 달력 종류지만 params {})
  switch (c.kind) {
    case 'resource_cap':
      return resourceOf(c, resources)?.name ?? String(p.resource_id ?? c.id);
    case 'finish_by':
      return `${deadlineLabel} ${dot(p.date)}`;
    case 'start_after':
      return `시작 가능일 ${dot(p.date)}`;
    case 'milestone_by':
      return `${String(p.activity_id ?? '')} 마일스톤 기한 ${dot(p.date)}`;
    case 'start_on':
      return `${String(p.activity_id ?? '')} 시작 지정일 ${dot(p.date)}`;
    case 'min_gap':
      return `'${String(p.after_tag ?? '')}' 뒤 ${p.unit === 'calendar_days' ? '달력일' : '근무일'} ${String(p.days)}일 비우기`;
    case 'max_duration':
      return `액티비티 기간 ${String(p.days)}일 이하`;
    case 'calendar':
      return `주 ${String(p.days_per_week)}일 근무${holidays(p.holidays)}`;
    default:
      return c.text || c.id;
  }
}

export function unitOf(c: Cond, resources: Resources): string {
  if (c.kind === 'resource_cap') return resourceOf(c, resources)?.unit ?? '';
  return c.kind === 'min_gap' || c.kind === 'max_duration' ? '일' : '';
}

/** 바꿀 수 있는 값의 칸 이름(없으면 null). 날짜는 'date', 수는 'capacity'·'days', 근무 요일은 'days_per_week'. */
export function paramKey(kind: string): string | null {
  if (kind === 'resource_cap') return 'capacity';
  if (kind === 'finish_by' || kind === 'start_after' || kind === 'milestone_by' || kind === 'start_on') return 'date';
  if (kind === 'min_gap' || kind === 'max_duration') return 'days';
  return kind === 'calendar' ? 'days_per_week' : null;
}

/** 값 칸의 접근 이름(예 「타워크레인 수량」·「준공 기한 날짜」). */
export function fieldLabel(c: Cond, label: string, deadlineLabel = '완료 기한'): string {
  if (c.kind === 'resource_cap') return `${label} 수량`;
  if (c.kind === 'finish_by') return `${deadlineLabel} 날짜`;
  if (c.kind === 'start_after') return '시작 가능일 날짜';
  if (c.kind === 'milestone_by') return `${String(c.params.activity_id ?? '')} 마일스톤 기한 날짜`;
  if (c.kind === 'start_on') return `${String(c.params.activity_id ?? '')} 시작 날짜`;
  if (c.kind === 'calendar') return '근무 요일';
  return `${label} 일수`;
}

/** 값 하나를 짧게(바꾼 값 「1대 → 2대」 줄). */
export function valueText(key: string, value: unknown, unit: string): string {
  if (key === 'days_per_week') return `주 ${String(value)}일`;
  return key === 'date' ? String(value) : `${String(value)}${unit}`;
}

/** 입력 글 → 값. 틀리면 null. 수는 0 이상 정수(4자리까지), 날짜는 있는 날 YYYY-MM-DD. */
export function parseValue(key: string, raw: string): number | string | null {
  const text = raw.trim();
  if (key === 'date') {
    if (!/^\d{4}-\d{2}-\d{2}$/.test(text)) return null;
    const d = new Date(`${text}T00:00:00Z`);
    return !Number.isNaN(d.getTime()) && d.toISOString().slice(0, 10) === text ? text : null;
  }
  return /^\d{1,4}$/.test(text) ? Number(text) : null;
}

/** 값 칸이 틀렸을 때 칸 아래에 보일 까닭. */
export function invalidReason(key: string): string {
  return key === 'date' ? '날짜는 2027-09-30 처럼 적어 주세요.' : '0 이상 정수로 적어 주세요.';
}

/** 'YYYY-MM-DD' → 'MM.DD'. 비교하는 날짜와 해가 다르면 'YYYY.MM.DD'. */
export function shortDate(iso: string, other?: string): string {
  const [y, mo, d] = iso.split('-');
  return other && other.slice(0, 4) !== y ? `${y}.${mo}.${d}` : `${mo}.${d}`;
}

export function allConds(view: CondView): Cond[] {
  return LAYERS.flatMap((l) => view.layers[l.layer]);
}

export type StateFilter = 'all' | State;

export function matches(c: Cond, label: string, query: string, state: StateFilter): boolean {
  if (state !== 'all' && c.state !== state) return false;
  const q = query.trim().toLowerCase();
  return !q || [label, c.text, c.source, c.id].some((s) => s.toLowerCase().includes(q));
}
