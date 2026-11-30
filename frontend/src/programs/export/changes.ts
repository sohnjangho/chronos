// 「바뀌는 것」 판의 목록: 서버가 준 고칠 목록(자르지 않은 것)을 줄마다 한 항목으로 묶는다. 수는 서버가 센 것(counts)을 제목에 쓴다.
import type { OriginalEdit, OriginalPreview } from './exportApi';

export type Group = 'changed' | 'appended' | 'not_appended' | 'missing' | 'kept' | 'notes';
/** row 0 = 표에 줄이 없는 항목(덧붙이지 못한 작업 · 알림). col: 짚을 때 강조할 첫 칸. outside: 미리보기 격자(상한) 밖. */
export interface ChangeItem { key: string; row: number; label: string; cols: string; group: Group; col?: number; outside?: boolean; note?: string }
export interface ChangeGroup { group: Group; title: string; items: ChangeItem[] }

/** 1 → A, 27 → AA. */
export function colLetter(n: number): string {
  let s = '';
  for (let k = n; k > 0; k = Math.floor((k - 1) / 26)) s = String.fromCharCode(65 + ((k - 1) % 26)) + s;
  return s;
}

/** 줄마다 한 항목: 그 줄의 칸 열 글자를 「D·E·F」로. 이름은 작업 이름(없으면 빈 글). */
function byRow(edits: OriginalEdit[], group: Group, prefix: string, inGrid: (row: number, col: number) => boolean): ChangeItem[] {
  const rows = new Map<number, OriginalEdit[]>();
  for (const e of edits) rows.set(e.row, [...(rows.get(e.row) ?? []), e]);
  return [...rows].sort(([a], [b]) => a - b).map(([row, es]) => {
    const cols = es.map((e) => e.col).sort((a, b) => a - b);
    const note = es.map((e) => e.note).filter(Boolean).join(' · ');
    return { key: `${prefix}${row}`, row, label: es[0].name, cols: cols.map(colLetter).join('·'), group, col: cols[0], outside: !cols.some((c) => inGrid(row, c)), ...(note ? { note } : {}) };
  });
}

/**
 * 판의 묶음(바뀌는 칸 / 덧붙임 / 덧붙이지 못함 / 찾지 못함 / 그대로 둠 / 알림) — 빈 묶음은 뺀다.
 * draft: 대상이 초안 — 서버는 알림 맨 앞에 초안 글을 넣는다. 화면은 그 글을 요약 위 띠로 보이고 알림 묶음에는 다시 넣지 않는다.
 */
export function groupsOf(p: OriginalPreview, draft = false): ChangeGroup[] {
  const rows = new Set(p.rows.map((r) => r.n));
  const inGrid = (row: number, col: number) => rows.has(row) && col <= p.width;
  const c = p.counts;
  const notes = draft ? p.notes.slice(1) : p.notes;
  const groups: ChangeGroup[] = [
    { group: 'changed', title: `날짜·기간 칸 ${c.changed}개`, items: byRow(p.edits.filter((e) => e.kind === 'change'), 'changed', 'c', inGrid) },
    {
      group: 'appended', title: `끝에 덧붙는 작업 ${c.appended}개`,
      items: p.appended.map((a) => ({ key: `a${a.row}`, row: a.row, label: a.name, cols: '', group: 'appended', col: 1, outside: !inGrid(a.row, 1) })),
    },
    {
      group: 'not_appended', title: `덧붙이지 못한 작업 ${c.not_appended}개`,
      items: p.not_appended.map((a) => ({ key: `n${a.activity_id}`, row: 0, label: a.name, cols: '', group: 'not_appended' })),
    },
    {
      group: 'missing', title: `일정에서 찾지 못한 줄 ${c.missing}개`,
      items: p.missing.map((m) => ({ key: `m${m.row}`, row: m.row, label: m.name, cols: '', group: 'missing', col: 1, outside: !inGrid(m.row, 1) })),
    },
    { group: 'kept', title: `그대로 두는 칸 ${c.kept + c.formula}개`, items: byRow(p.edits.filter((e) => e.kind === 'formula' || e.kind === 'kept'), 'kept', 'k', inGrid) },
    { group: 'notes', title: `알림 ${notes.length}줄`, items: notes.map((n, i) => ({ key: `t${i}`, row: 0, label: n, cols: '', group: 'notes' })) },
  ];
  return groups.filter((g) => g.items.length > 0);
}

/** 찾기: 수만 적으면 줄 번호(「8」·「8행」 — 같은 수만), 그 밖에는 작업 이름(알림은 그 글). 빈 찾기는 모두. */
export function matches(item: ChangeItem, query: string): boolean {
  const q = query.trim().toLowerCase();
  if (!q) return true;
  const n = /^(\d+)\s*행?$/.exec(q);
  return n ? item.row === Number(n[1]) : item.label.toLowerCase().includes(q);
}

/** [이전]/[다음]으로 짚는 항목: 표에 줄이 있는 것 — 묶음을 넘어 행 번호 차례(같은 줄이면 판의 차례). */
export const navigable = (groups: ChangeGroup[]): ChangeItem[] =>
  groups.flatMap((g) => g.items).filter((i) => i.row > 0).sort((a, b) => a.row - b.row);

/** [이전]/[다음] — 끝에서 돈다. 지금 것이 없으면 [다음]은 처음, [이전]은 끝. */
export function step(items: ChangeItem[], current: string | null, dir: 1 | -1): string | null {
  if (!items.length) return null;
  const i = items.findIndex((x) => x.key === current);
  if (i < 0) return items[dir === 1 ? 0 : items.length - 1].key;
  return items[(i + dir + items.length) % items.length].key;
}
