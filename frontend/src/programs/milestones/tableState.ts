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
  return [...d.groups.filter(risky), ...d.groups.filter((g) => !risky(g))]
    .map((g) => ({ group: g, shown: searching || s.open.includes(g.code), rows: rows.filter((r) => r.group === g.code), note: noteOf(g) }))
    .filter((sec) => sec.rows.length > 0);
}

/** 상태 칩: 모두 · ▲ 늦을 전망 · ◐ 빠듯함 · ● 지킬 전망 · ✓ 끝남 — 수는 서버 counts. */
export function chips(d: MilestonesData): { key: Filter; label: string; n: number }[] {
  const c = d.counts;
  return [
    { key: 'all', label: '모두', n: c.all },
    { key: 'late', label: '▲ 늦을 전망', n: c.late },
    { key: 'tight', label: '◐ 빠듯함', n: c.tight },
    { key: 'ok', label: '● 지킬 전망', n: c.ok },
    { key: 'done', label: '✓ 끝남', n: c.done },
  ];
}
