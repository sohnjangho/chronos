// 마일스톤 표의 거르기·찾기·묶음(순수 함수). 줄·수·묶음은 서버 값 그대로 — 고르고 나누기만 하고 다시 세지 않는다.
import type { MilestoneGroup, MilestoneRow, MilestonesData, Status } from '../../shared/milestones/milestonesApi';

/** 상태 칩. planned(예정)은 칩이 없다 — 「모두」에만 보인다. */
export type Filter = 'all' | Exclude<Status, 'planned'>;

export interface TableState {
  filter: Filter;
  /** 조건으로 약속한 것만(기준 계획 줄을 뺀다). */
  promisedOnly: boolean;
  query: string;
  /** 펼친 묶음 코드(많을 때만 뜻이 있다). */
  open: string[];
}

export interface Section {
  /** 많지 않으면 null(묶음 없는 한 덩어리). */
  group: MilestoneGroup | null;
  /** 줄을 보이는가(펼침 또는 찾기에 맞음). */
  shown: boolean;
  rows: MilestoneRow[];
  /** 묶음 머리의 글: 「{n}개 · 늦을 전망 {a} · 빠듯함 {b}」(0 인 조각은 뺀다). */
  note: string;
}

const risky = (g: MilestoneGroup) => g.late + g.tight > 0;

export function initialTable(d: MilestonesData): TableState {
  return { filter: 'all', promisedOnly: false, query: '', open: d.groups.filter(risky).map((g) => g.code) };
}

function matches(d: MilestonesData, r: MilestoneRow, query: string): boolean {
  if (!query) return true;
  const group = d.groups.find((g) => g.code === r.group)?.name ?? '';
  return r.name.toLowerCase().includes(query) || group.toLowerCase().includes(query);
}

/** 상태 칩 → 조건으로 약속한 것만 → 찾기(이름 또는 묶음 이름, 대소문자 무시). 차례는 서버 차례. */
export function visibleRows(d: MilestonesData, s: TableState): MilestoneRow[] {
  const query = s.query.trim().toLowerCase();
  return d.rows.filter(
    (r) => (s.filter === 'all' || r.status === s.filter) && (!s.promisedOnly || r.kind !== 'plan') && matches(d, r, query),
  );
}

/**
 * 묶음의 수(개수 · 늦을 전망 · 빠듯함): 「모두」 범위면 서버 값 그대로, 「조건으로 약속한 것만」이면 그 범위의 줄을 서버 상태
 * 그대로 센다(칩 수와 같은 방식 — 상태를 다시 정하지 않는다). 표 묶음 머리와 흐름의 묶음 이름 칸이 쓴다.
 */
export function scopedGroups(d: MilestonesData, scope: Pick<TableState, 'promisedOnly'>): MilestoneGroup[] {
  if (!scope.promisedOnly) return d.groups;
  return d.groups.map((g) => {
    const rows = d.rows.filter((r) => r.group === g.code && r.kind !== 'plan');
    return { ...g, total: rows.length, late: rows.filter((r) => r.status === 'late').length, tight: rows.filter((r) => r.status === 'tight').length };
  });
}

const noteOf = (g: MilestoneGroup) =>
  [`${g.total}개`, g.late ? `늦을 전망 ${g.late}` : '', g.tight ? `빠듯함 ${g.tight}` : ''].filter(Boolean).join(' · ');

/**
 * 많지 않으면 한 덩어리. 많으면 묶음마다(위험한 것이 있는 묶음 먼저, 그 밖은 서버 차례) — 보일 줄이 없는 묶음은 뺀다.
 * 찾기 글이 있으면 맞는 줄이 있는 묶음은 접혀 있어도 펼쳐 보인다.
 */
export function sections(d: MilestonesData, s: TableState): Section[] {
  const rows = visibleRows(d, s);
  if (!d.many) return [{ group: null, shown: true, rows, note: '' }];
  const searching = s.query.trim() !== '';
  const groups = scopedGroups(d, s);
  return [...groups.filter(risky), ...groups.filter((g) => !risky(g))]
    .map((g) => ({ group: g, shown: searching || s.open.includes(g.code), rows: rows.filter((r) => r.group === g.code), note: noteOf(g) }))
    .filter((sec) => sec.rows.length > 0);
}

/**
 * 상태 칩: 모두 · ▲ 늦을 전망 · ◐ 빠듯함 · ● 지킬 전망 · ✓ 끝남. 수는 서버 counts — 「조건으로 약속한 것만」이면
 * 그 범위의 줄을 서버 상태 그대로 센다(상태를 다시 정하지 않는다. 칩을 누르면 그 수만큼 줄이 나오게 — fix round 1 판정).
 */
export function chips(d: MilestonesData, scope: Pick<TableState, 'promisedOnly'> = { promisedOnly: false }): { key: Filter; label: string; n: number }[] {
  const rows = d.rows.filter((r) => r.kind !== 'plan');
  const n = (k: Filter) => (k === 'all' ? rows.length : rows.filter((r) => r.status === k).length);
  const c = scope.promisedOnly ? { all: n('all'), late: n('late'), tight: n('tight'), ok: n('ok'), done: n('done') } : d.counts;
  return [
    { key: 'all', label: '모두', n: c.all },
    { key: 'late', label: '▲ 늦을 전망', n: c.late },
    { key: 'tight', label: '◐ 빠듯함', n: c.tight },
    { key: 'ok', label: '● 지킬 전망', n: c.ok },
    { key: 'done', label: '✓ 끝남', n: c.done },
  ];
}

/**
 * 다시 읽은 뒤(새 버전·지연 반영): 새로 위험해진 묶음(서버 late·tight)을 펼친다. 전에도 위험했던 묶음은
 * 사용자가 접었으면 그대로 둔다. 더할 것이 없으면 같은 상태를 돌려준다.
 */
export function reopenRisky(prev: MilestonesData, next: MilestonesData, s: TableState): TableState {
  const before = new Set(prev.groups.filter(risky).map((g) => g.code));
  const add = next.groups.filter((g) => risky(g) && !before.has(g.code) && !s.open.includes(g.code)).map((g) => g.code);
  return add.length ? { ...s, open: [...s.open, ...add] } : s;
}
