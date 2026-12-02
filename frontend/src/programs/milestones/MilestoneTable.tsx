// 마일스톤 표 카드: 위 줄(상태 칩 · 기한 종류 거르기 · 많을 때 모두 펼치기/접기 · 찾기)과 표.
// 칸 글은 서버 값을 글 꼴(shared/milestones/format)로 바꾸기만 한다 — 차이 칸은 서버 글, 없으면 「—」. 줄을 누르면 고른다(다시 누르면 푼다).
import { useEffect, useRef, type KeyboardEvent } from 'react';
import { COL, CRITICAL_TIP, dash, daysLeftText, forecastText, mdDot, SCOPE, TONE } from '../../shared/milestones/format';
import type { MilestoneRow, MilestonesData } from '../../shared/milestones/milestonesApi';
import Button from '../../shared/ui/Button';
import { chips, sections, type TableState } from './tableState';

const COLS = [COL.status, COL.name, COL.kind, COL.deadline, COL.forecast, COL.deadlineDelta, COL.left, COL.plan, COL.critical, COL.reason];
/** 칸 폭(px, table-layout fixed). 사유는 나머지. */
const WIDTHS = [170, 220, 96, 70, 104, 96, 70, 76, 76];
/** 지연 분석 판이 열렸을 때 남기는 칸(상태 ~ 기한 대비 + 크리티컬)과 그 폭 — 표가 가로로 밀리지 않는다. */
const NARROW = [0, 1, 2, 3, 4, 5, 8];
const NARROW_WIDTHS: Record<number, number> = { 0: 132, 1: 120, 2: 78, 3: 54, 4: 88, 5: 82, 8: 70 };

interface Props {
  data: MilestonesData;
  state: TableState;
  onState: (s: TableState) => void;
  selected: string | null;
  onPick: (id: string) => void;
  /** 지연 분석 판이 열려 있어 표가 좁다. */
  narrow?: boolean;
}

/** 차이 칸의 색: 수(deadline_delta)의 부호로 고른다 — 글은 서버 글. */
const deltaClass = (d: number | null) => (d === null || d === 0 ? '' : d > 0 ? 'is-late' : 'is-early');

function Row({ r, selected, onPick, cols }: { r: MilestoneRow; selected: boolean; onPick: (id: string) => void; cols: number[] }) {
  const ref = useRef<HTMLTableRowElement>(null);
  // 고른 줄(표에서든 흐름 그림에서든)을 보이는 곳으로 — 고정 머리 밑에 가리지 않게(scroll-margin-top, milestones-tab.css)
  useEffect(() => {
    if (selected) ref.current?.scrollIntoView?.({ block: 'nearest' });
  }, [selected]);
  const key = (e: KeyboardEvent) => {
    if (e.key !== 'Enter' && e.key !== ' ') return;
    e.preventDefault();
    onPick(r.id);
  };
  return (
    <tr
      ref={ref}
      data-row={r.id}
      className={`ui-row-click${r.done ? ' is-done' : ''}`}
      tabIndex={0}
      aria-current={selected ? 'true' : undefined}
      onClick={() => onPick(r.id)}
      onKeyDown={key}
    >
      {[
        <td key="st">
          <span className={`ms-st ${TONE[r.status]}`}>{`${r.glyph} ${r.status_text}`}</span>
        </td>,
        <td key="name" className="ms-name" title={r.name}>
          {r.name}
        </td>,
        <td key="kind">
          <span className={`ms-kind${r.kind === 'plan' ? '' : ' is-promise'}`}>{r.kind_label}</span>
        </td>,
        <td key="deadline" className="ms-num">{mdDot(r.deadline)}</td>,
        <td key="forecast" className="ms-num">{forecastText(r)}</td>,
        <td key="delta" className={`ms-num is-right ${deltaClass(r.deadline_delta)}`}>{dash(r.deadline_delta_text)}</td>,
        <td key="left" className="ms-num is-right">{daysLeftText(r)}</td>,
        <td key="plan" className="ms-num">{mdDot(r.plan)}</td>,
        <td key="crit">
          {r.critical && (
            <span className="ms-crit" title={CRITICAL_TIP}>
              크리티컬
            </span>
          )}
        </td>,
        <td key="reason" title={r.reason_full}>{r.reason}</td>,
      ].filter((_, i) => cols.includes(i))}
    </tr>
  );
}

/** 위 줄: 상태 칩(0 개인 칩은 고른 때만 보인다) · 기한 종류 거르기 · 많을 때 모두 펼치기/접기 · 찾기. */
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
      <div role="group" aria-label={SCOPE.label} className="ms-seg">
        <button type="button" aria-pressed={state.promisedOnly} onClick={() => set({ promisedOnly: true })}>
          {SCOPE.only}
        </button>
        <button type="button" aria-pressed={!state.promisedOnly} onClick={() => set({ promisedOnly: false })}>
          {SCOPE.all}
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

export default function MilestoneTable({ data, state, onState, selected, onPick, narrow = false }: Props) {
  const cols = narrow ? NARROW : COLS.map((_, i) => i);
  const secs = sections(data, state);
  const toggle = (code: string) =>
    onState({ ...state, open: state.open.includes(code) ? state.open.filter((c) => c !== code) : [...state.open, code] });
  const empty = secs.every((s) => s.rows.length === 0);
  return (
    <section className="ms-card ms-table-card">
      <Tools data={data} state={state} onState={onState} />
      <div className="ms-table-box">
        <table className={`ui-table ms-table${data.many ? ' is-many' : ''}${narrow ? ' is-narrow' : ''}`} aria-label="마일스톤 표">
          <colgroup>
            {cols.map((i) => (
              <col key={COLS[i]} style={(narrow ? NARROW_WIDTHS[i] : WIDTHS[i]) ? { width: narrow ? NARROW_WIDTHS[i] : WIDTHS[i] } : undefined} />
            ))}
          </colgroup>
          <thead>
            <tr>
              {cols.map((i) => (
                <th key={COLS[i]} className={i === 5 || i === 6 ? 'is-right' : undefined}>
                  {COLS[i]}
                </th>
              ))}
            </tr>
          </thead>
          <tbody>
            {empty && (
              <tr>
                <td colSpan={cols.length} className="ui-table-empty">
                  맞는 마일스톤이 없습니다
                </td>
              </tr>
            )}
            {secs.map((s) => [
              s.group && (
                <tr key={`g-${s.group.code}`} className="ms-group-row">
                  <th colSpan={cols.length} scope="rowgroup">
                    <button type="button" className="ms-group-btn" aria-expanded={s.shown} onClick={() => toggle(s.group!.code)}>
                      {s.group.name}
                    </button>
                    <span className="ms-group-note">{s.note}</span>
                  </th>
                </tr>
              ),
              ...(s.shown ? s.rows.map((r) => <Row key={r.id} r={r} selected={selected === r.id} onPick={onPick} cols={cols} />) : []),
            ])}
          </tbody>
        </table>
      </div>
    </section>
  );
}
