// 마일스톤 표 도구 줄의 거르기 조각(MilestoneTable 에서 나눴다 — 파일 줄 수): 보이는 칩 · 라 · 마 꼴의 「거르기」 고르개(R-34).
import { FILTER, SCOPE } from '../../../shared/milestones/format';
import type { MilestonesData } from '../../../shared/milestones/milestonesApi';
import { chips, type Filter, type TableState } from './tableState';

/** 보이는 칩: 0 개인 칩은 고른 때만(모두 기한 내일 때 빨간 ▲ 칩이 없게). */
export const shownChips = (data: MilestonesData, state: TableState) =>
  chips(data, state).filter((c) => c.key === 'all' || c.n > 0 || c.key === state.filter);

/**
 * 라 · 마 꼴의 「거르기」 고르개(R-34 — 칩 · 기한 종류 · 모두 펼치기/접기를 하나로): 보이는 값은 지금 상태 거르기와 수(기한만이면 「· 기한만」).
 * 기한 종류는 「✓」가 지금 것, 「묶음」 항목은 한 번 하는 일(고른 뒤 보이는 값은 상태 거르기 그대로). 거르기 상태는 표 상태 그대로라 꼴이 바뀌어도 남는다.
 */
export function FilterSelect({ data, state, set }: { data: MilestonesData; state: TableState; set: (over: Partial<TableState>) => void }) {
  const scope = state.promisedOnly ? ` · ${SCOPE.onlyShort}` : '';
  const on = (yes: boolean) => (yes ? FILTER.on : '');
  const change = (v: string) => {
    if (v.startsWith('f:')) set({ filter: v.slice(2) as Filter });
    else if (v.startsWith('s:')) set({ promisedOnly: v === 's:only' });
    else set({ open: v === 'a:open' ? data.groups.map((g) => g.code) : [] });
  };
  return (
    <select className="ms-filter" aria-label={FILTER.label} title={FILTER.label} value={`f:${state.filter}`} onChange={(e) => change(e.target.value)}>
      <optgroup label={FILTER.status}>
        {shownChips(data, state).map((c) => (
          <option key={c.key} value={`f:${c.key}`}>{`${c.label} ${c.n}${scope}`}</option>
        ))}
      </optgroup>
      <optgroup label={SCOPE.label}>
        <option value="s:only">{`${on(state.promisedOnly)}${SCOPE.only}`}</option>
        <option value="s:all">{`${on(!state.promisedOnly)}${SCOPE.all}`}</option>
      </optgroup>
      {data.many && (
        <optgroup label={FILTER.groups}>
          <option value="a:open">{FILTER.open}</option>
          <option value="a:close">{FILTER.close}</option>
        </optgroup>
      )}
    </select>
  );
}
