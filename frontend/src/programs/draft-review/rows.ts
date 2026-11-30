// 목록에 그릴 줄(WBS 묶음 줄 + 액티비티 줄). 간트(Task 10)도 이 줄들을 그대로 그려 목록과 줄이 맞는다.
import type { Review, Row } from './reviewApi';

export type VisibleRow = { type: 'group'; code: string; name: string; count: number } | { type: 'activity'; row: Row };

/** 고친 것: 뺐거나, 못 박혔거나(초안 것 포함), 종료가 밀리거나 당겨졌거나, 제안을 켜서 넣었다. */
export const isChanged = (r: Row) => r.removed || r.proposed || r.start_pin !== null || r.finish_pin !== null || r.shift !== 0;

/**
 * WBS 차례대로 묶음 줄과 그 아래 액티비티 줄. 찾기(이름·id, 대소문자 무시)와 「고친 것만」을 거친 줄만,
 * 보일 줄이 없는 묶음은 뺀다. WBS 목록에 없는 코드의 줄은 맨 끝 「기타」 묶음. 접은 묶음은 묶음 줄만 남는다(count 는 거른 뒤 그 묶음의 줄 수).
 */
export function visibleRows(data: Review, opts: { collapsed: Set<string>; query: string; changedOnly: boolean }): VisibleRow[] {
  const q = opts.query.trim().toLowerCase();
  const keep = (r: Row) => (!opts.changedOnly || isChanged(r)) && (!q || r.name.toLowerCase().includes(q) || r.id.toLowerCase().includes(q));
  const known = new Set(data.wbs.map((w) => w.code));
  // WBS 목록에 없는 코드의 줄(서버는 맨 뒤에 둔다)은 맨 끝 「기타」 묶음(code '')으로.
  const groups = [...data.wbs.map((w) => ({ code: w.code, name: w.name, has: (r: Row) => r.wbs === w.code })), { code: '', name: '기타', has: (r: Row) => !known.has(r.wbs) }];
  const out: VisibleRow[] = [];
  for (const g of groups) {
    const rows = data.rows.filter((r) => g.has(r) && keep(r));
    if (!rows.length) continue;
    out.push({ type: 'group', code: g.code, name: g.name, count: rows.length });
    if (!opts.collapsed.has(g.code)) out.push(...rows.map((row) => ({ type: 'activity' as const, row })));
  }
  return out;
}
