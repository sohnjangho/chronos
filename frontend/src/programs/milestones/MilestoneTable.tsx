// 마일스톤 표 카드: 위 줄(상태 칩 · 약속 종류 거르기 · 많을 때 모두 펼치기/접기 · 찾기)과 표.
// 칸 글은 서버 값을 글 꼴(shared/milestones/format)로 바꾸기만 한다. 줄을 누르면 고른다(다시 누르면 푼다).
import type { KeyboardEvent } from 'react';
import { daysLeftText, deltaText, forecastText, mdDot, TONE } from '../../shared/milestones/format';
import type { MilestoneRow, MilestonesData } from '../../shared/milestones/milestonesApi';
import Button from '../../shared/ui/Button';
import { chips, sections, type TableState } from './tableState';

const COLS = ['상태', '마일스톤', '약속 종류', '약속일', '지금 예상·실적', '약속 대비', '남은 날', '기준 계획', '크리티컬', '까닭'];
/** 칸 폭(px, table-layout fixed). 까닭은 나머지. */
const WIDTHS = [170, 220, 96, 70, 104, 96, 70, 76, 76];

interface Props {
  data: MilestonesData;
  state: TableState;
  onState: (s: TableState) => void;
  selected: string | null;
  onPick: (id: string) => void;
}

const deltaClass = (d: number | null) => (d === null || d === 0 ? '' : d > 0 ? 'is-late' : 'is-early');

function Row({ r, selected, onPick }: { r: MilestoneRow; selected: boolean; onPick: (id: string) => void }) {
  const key = (e: KeyboardEvent) => {
    if (e.key !== 'Enter' && e.key !== ' ') return;
    e.preventDefault();
    onPick(r.id);
  };
  return (
    <tr
      data-row={r.id}
      className={`ui-row-click${r.done ? ' is-done' : ''}`}
      tabIndex={0}
      aria-current={selected ? 'true' : undefined}
      onClick={() => onPick(r.id)}
      onKeyDown={key}
    >
      <td>
        <span className={`ms-st ${TONE[r.status]}`}>{`${r.glyph} ${r.status_text}`}</span>
      </td>
      <td className="ms-name" title={r.name}>
        {r.name}
      </td>
      <td>
        <span className={`ms-kind${r.kind === 'plan' ? '' : ' is-promise'}`}>{r.kind_label}</span>
      </td>
      <td className="ms-num">{mdDot(r.promise)}</td>
      <td className="ms-num">{forecastText(r)}</td>
      <td className={`ms-num is-right ${deltaClass(r.delta)}`}>{deltaText(r.delta)}</td>
      <td className="ms-num is-right">{daysLeftText(r)}</td>
      <td className="ms-num">{mdDot(r.plan)}</td>
      <td>{r.critical && <span className="ms-crit">크리티컬</span>}</td>
      <td title={r.reason_full}>{r.reason}</td>
    </tr>
  );
}

/** 위 줄: 상태 칩(0 개인 칩은 고른 때만 보인다) · 약속 종류 거르기 · 많을 때 모두 펼치기/접기 · 찾기. */
function Tools({ data, state, onState }: Pick<Props, 'data' | 'state' | 'onState'>) {
  const set = (over: Partial<TableState>) => onState({ ...state, ...over });
  return (
    <div className="ms-tools">
      <div role="group" aria-label="상태로 거르기" className="ms-chips">
        {chips(data, state)
          .filter((c) => c.key === 'all' || c.n > 0 || c.key === state.filter)
          .map((c) => (
            <button key={c.key} type="button" className={`ms-chip is-${c.key}`} aria-pressed={state.filter === c.key} onClick={() => set({ filter: c.key })}>
              {`${c.label} ${c.n}`}
            </button>
          ))}
      </div>
      <div role="group" aria-label="약속 종류로 거르기" className="ms-seg">
        <button type="button" aria-pressed={state.promisedOnly} onClick={() => set({ promisedOnly: true })}>
          조건으로 약속한 것만
        </button>
        <button type="button" aria-pressed={!state.promisedOnly} onClick={() => set({ promisedOnly: false })}>
          모두
        </button>
      </div>
      <span className="ms-gap" />
      {data.many && (
        <>
          <Button onClick={() => set({ open: data.groups.map((g) => g.code) })}>모두 펼치기</Button>
          <Button onClick={() => set({ open: [] })}>모두 접기</Button>
        </>
      )}
      <input
        type="search"
        className="ms-search"
        aria-label="마일스톤 찾기"
        placeholder="이름·묶음으로 찾기"
        value={state.query}
        onChange={(e) => set({ query: e.target.value })}
      />
    </div>
  );
}

export default function MilestoneTable({ data, state, onState, selected, onPick }: Props) {
  const secs = sections(data, state);
  const toggle = (code: string) =>
    onState({ ...state, open: state.open.includes(code) ? state.open.filter((c) => c !== code) : [...state.open, code] });
  const empty = secs.every((s) => s.rows.length === 0);
  return (
    <section className="ms-card ms-table-card">
      <Tools data={data} state={state} onState={onState} />
      <div className="ms-table-box">
        <table className={`ui-table ms-table${data.many ? ' is-many' : ''}`} aria-label="마일스톤 표">
          <colgroup>
            {COLS.map((c, i) => (
              <col key={c} style={WIDTHS[i] ? { width: WIDTHS[i] } : undefined} />
            ))}
          </colgroup>
          <thead>
            <tr>
              {COLS.map((c, i) => (
                <th key={c} className={i === 5 || i === 6 ? 'is-right' : undefined}>
                  {c}
                </th>
              ))}
            </tr>
          </thead>
          <tbody>
            {empty && (
              <tr>
                <td colSpan={COLS.length} className="ui-table-empty">
                  맞는 마일스톤이 없습니다
                </td>
              </tr>
            )}
            {secs.map((s) => [
              s.group && (
                <tr key={`g-${s.group.code}`} className="ms-group-row">
                  <th colSpan={COLS.length} scope="rowgroup">
                    <button type="button" className="ms-group-btn" aria-expanded={s.shown} onClick={() => toggle(s.group!.code)}>
                      {s.group.name}
                    </button>
                    <span className="ms-group-note">{s.note}</span>
                  </th>
                </tr>
              ),
              ...(s.shown ? s.rows.map((r) => <Row key={r.id} r={r} selected={selected === r.id} onPick={onPick} />) : []),
            ])}
          </tbody>
        </table>
      </div>
    </section>
  );
}
