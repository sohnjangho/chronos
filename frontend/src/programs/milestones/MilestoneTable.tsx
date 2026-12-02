// 마일스톤 표 카드: 위 줄(상태 칩 · 기한 종류 거르기 · 많을 때 모두 펼치기/접기 · 찾기)과 표.
// 칸 글은 서버 값을 글 꼴(shared/milestones/format)로 바꾸기만 한다 — 차이 칸은 서버 글, 없으면 「—」. 줄을 누르면 고른다(다시 누르면 푼다).
// 칸은 너비별 꼴(shape.ts)의 꾸러미 — 표 머리 위 한 줄에 묶음 머리 「◇ 기한 대비」 · 「─ Plan 대비」(colgroup · scope="colgroup").
// 좁은 꼴에서 빠지는 칸: 사유는 줄의 마우스 풀이(나~마), 날짜는 라 꼴 이름 칸 둘째 줄, 두 기준은 마 꼴 이름 칸 둘째 줄.
import { useEffect, useRef, type KeyboardEvent, type ReactNode } from 'react';
import {
  chipShort, COL, CRITICAL_TIP, dash, daysLeftText, forecastText, GROUP_HEAD, mdDot, PLAN_TIP, rowSub, SCOPE, TONE,
} from '../../shared/milestones/format';
import type { MilestoneRow, MilestonesData } from '../../shared/milestones/milestonesApi';
import Button from '../../shared/ui/Button';
import { GROUPS, SHAPE_COLS, type ColKey, type Shape } from './shape';
import { chips, sections, type TableState } from './tableState';

/** 칸 이름 — 묶음 안 차이 칸은 「차이」(묶음 머리가 어느 기준인지 말한다). */
const HEAD: Record<ColKey, string> = {
  status: COL.status, name: COL.name, kind: COL.kind, forecast: COL.forecast, deadline: COL.deadline, deadlineDelta: COL.delta,
  plan: COL.plan, planDelta: COL.delta, left: COL.left, critical: COL.critical, reason: COL.reason,
};
/** 칸 폭(px, table-layout fixed). 이름 칸은 폭이 없다(남는 폭). 꼴마다 합이 그 꼴의 가장 좁은 폭 안이다(MilestoneTable.test). */
const WIDTH: Record<ColKey, number> = {
  status: 136, name: 0, kind: 96, forecast: 84, deadline: 56, deadlineDelta: 80, plan: 56, planDelta: 80, left: 64, critical: 76, reason: 260,
};
/** 라 · 마 꼴의 좁힌 폭(칸 안 여백도 줄인다 — milestones-tab.css). */
const SLIM: Partial<Record<ColKey, number>> = { status: 128, deadlineDelta: 72, planDelta: 72 };
const RIGHT: readonly ColKey[] = ['deadlineDelta', 'planDelta', 'left'];
/** 다~마: 칩은 모양과 수만 · 거르기는 「기한만」 · 도구 줄이 줄을 바꾼다. */
const COMPACT: readonly Shape[] = ['c', 'd', 'e'];

const widthOf = (k: ColKey, shape: Shape) => (shape === 'd' || shape === 'e' ? (SLIM[k] ?? WIDTH[k]) : WIDTH[k]);
const groupOf = (k: ColKey) => GROUPS.find((g) => g.cols.includes(k))?.key ?? null;

interface Segment {
  group: 'deadline' | 'plan' | null;
  cols: ColKey[];
}

/** 이어진 칸을 묶음마다 한 덩어리로(묶음 밖 칸끼리도 한 덩어리) — colgroup 과 묶음 머리 줄이 같은 덩어리를 쓴다. */
function segments(cols: readonly ColKey[]): Segment[] {
  const out: Segment[] = [];
  for (const k of cols) {
    const g = groupOf(k);
    const last = out.at(-1);
    if (last && last.group === g) last.cols.push(k);
    else out.push({ group: g, cols: [k] });
  }
  return out;
}

interface Props {
  data: MilestonesData;
  state: TableState;
  onState: (s: TableState) => void;
  selected: string | null;
  onPick: (id: string) => void;
  /** 표 자리 폭의 꼴(shape.ts). */
  shape: Shape;
  /** 지연 분석 판이 열렸을 때 호출자가 주는 칸 — 없으면 SHAPE_COLS[shape]. */
  cols?: readonly ColKey[];
}

/** 차이 칸의 색: 수(deadline_delta)의 부호로 고른다 — 글은 서버 글. Plan 쪽은 회색 기준이라 색이 없다. */
const deltaClass = (d: number | null) => (d === null || d === 0 ? '' : d > 0 ? 'is-late' : 'is-early');

function cellOf(k: ColKey, r: MilestoneRow, sub: string): ReactNode {
  switch (k) {
    case 'status':
      return <td key={k}><span className={`ms-st ${TONE[r.status]}`}>{`${r.glyph} ${r.status_text}`}</span></td>;
    case 'name':
      return (
        <td key={k} className={`ms-name${sub ? ' has-sub' : ''}`} title={r.name}>
          {sub ? (
            <>
              <span className="ms-name-main">{r.name}</span>
              <span className="ms-name-sub">{sub}</span>
            </>
          ) : (
            r.name
          )}
        </td>
      );
    case 'kind':
      return <td key={k}><span className={`ms-kind${r.kind === 'plan' ? '' : ' is-promise'}`}>{r.kind_label}</span></td>;
    case 'forecast':
      return <td key={k} className="ms-num">{forecastText(r)}</td>;
    case 'deadline':
      return <td key={k} className="ms-num">{mdDot(r.deadline)}</td>;
    case 'deadlineDelta':
      return <td key={k} className={`ms-num is-right ${deltaClass(r.deadline_delta)}`}>{dash(r.deadline_delta_text)}</td>;
    case 'plan':
      return <td key={k} className="ms-num is-plan">{mdDot(r.plan)}</td>;
    case 'planDelta':
      return <td key={k} className="ms-num is-right is-plan">{dash(r.plan_delta_text)}</td>;
    case 'left':
      return <td key={k} className="ms-num is-right">{daysLeftText(r)}</td>;
    case 'critical':
      return <td key={k}>{r.critical && <span className="ms-crit" title={CRITICAL_TIP}>{COL.critical}</span>}</td>;
    case 'reason':
      return <td key={k} title={r.reason_full}>{r.reason}</td>;
  }
}

function Row({ r, selected, onPick, cols, shape }: { r: MilestoneRow; selected: boolean; onPick: (id: string) => void; cols: readonly ColKey[]; shape: Shape }) {
  const ref = useRef<HTMLTableRowElement>(null);
  // 고른 줄(표에서든 차트에서든)을 보이는 곳으로 — 고정 머리 밑에 가리지 않게(scroll-margin-top, milestones-tab.css)
  useEffect(() => {
    if (selected) ref.current?.scrollIntoView?.({ block: 'nearest' });
  }, [selected]);
  const key = (e: KeyboardEvent) => {
    if (e.key !== 'Enter' && e.key !== ' ') return;
    e.preventDefault();
    onPick(r.id);
  };
  const sub = shape === 'd' ? rowSub(r, 'dates') : shape === 'e' ? rowSub(r, 'deltas') : '';
  return (
    <tr
      ref={ref}
      data-row={r.id}
      className={`ui-row-click${r.done ? ' is-done' : ''}`}
      title={cols.includes('reason') ? undefined : r.reason_full || undefined}
      tabIndex={0}
      aria-current={selected ? 'true' : undefined}
      onClick={() => onPick(r.id)}
      onKeyDown={key}
    >
      {cols.map((k) => cellOf(k, r, k === 'name' ? sub : ''))}
    </tr>
  );
}

/** 칸 폭(colgroup — 묶음마다 하나) · 묶음 머리 줄(마 꼴은 없음, 라 꼴은 짧은 글) · 칸 이름 줄. */
function Head({ cols, shape }: { cols: readonly ColKey[]; shape: Shape }) {
  const segs = segments(cols);
  const grouped = shape !== 'e' && segs.some((s) => s.group);
  const groupText = (g: 'deadline' | 'plan') => (shape === 'd' ? GROUP_HEAD[`${g}Short`] : GROUP_HEAD[g]);
  return (
    <>
      {segs.map((s) => (
        <colgroup key={s.cols[0]}>
          {s.cols.map((k) => (
            <col key={k} style={widthOf(k, shape) ? { width: widthOf(k, shape) } : undefined} />
          ))}
        </colgroup>
      ))}
      <thead>
        {grouped && (
          <tr className="ms-gh-row">
            {segs.map((s) =>
              s.group ? (
                <th key={s.cols[0]} colSpan={s.cols.length} scope="colgroup" className={`ms-gh is-${s.group}`} title={s.group === 'plan' ? PLAN_TIP : undefined}>
                  {groupText(s.group)}
                </th>
              ) : (
                <td key={s.cols[0]} colSpan={s.cols.length} className="ms-gh-gap" />
              ),
            )}
          </tr>
        )}
        <tr>
          {cols.map((k) => (
            <th key={k} scope="col" className={[RIGHT.includes(k) ? 'is-right' : '', groupOf(k) ? `in-${groupOf(k)}` : ''].filter(Boolean).join(' ') || undefined}>
              {HEAD[k]}
            </th>
          ))}
        </tr>
      </thead>
    </>
  );
}

/** 위 줄: 상태 칩(0 개인 칩은 고른 때만 보인다) · 기한 종류 거르기 · 많을 때 모두 펼치기/접기 · 찾기(어느 꼴에서도 남는다). */
function Tools({ data, state, onState, compact }: Pick<Props, 'data' | 'state' | 'onState'> & { compact: boolean }) {
  const set = (over: Partial<TableState>) => onState({ ...state, ...over });
  return (
    <div className="ms-tools">
      <div role="group" aria-label="상태로 거르기" className="ms-chips">
        {chips(data, state)
          .filter((c) => c.key === 'all' || c.n > 0 || c.key === state.filter)
          .map((c) => {
            const full = `${c.label} ${c.n}`;
            return (
              <button
                key={c.key}
                type="button"
                className={`ms-chip is-${c.key}`}
                aria-pressed={state.filter === c.key}
                aria-label={compact ? full : undefined}
                title={compact ? full : undefined}
                onClick={() => set({ filter: c.key })}
              >
                {compact ? `${chipShort(c.label)} ${c.n}` : full}
              </button>
            );
          })}
      </div>
      <div role="group" aria-label={SCOPE.label} className="ms-seg">
        <button type="button" aria-pressed={state.promisedOnly} title={compact ? SCOPE.only : undefined} onClick={() => set({ promisedOnly: true })}>
          {compact ? SCOPE.onlyShort : SCOPE.only}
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

export default function MilestoneTable({ data, state, onState, selected, onPick, shape, cols: given }: Props) {
  const cols = given ?? SHAPE_COLS[shape];
  const compact = COMPACT.includes(shape);
  const secs = sections(data, state);
  const toggle = (code: string) =>
    onState({ ...state, open: state.open.includes(code) ? state.open.filter((c) => c !== code) : [...state.open, code] });
  const empty = secs.every((s) => s.rows.length === 0);
  const grouped = shape !== 'e' && cols.some(groupOf);
  return (
    <section className={`ms-card ms-table-card${compact ? ' is-compact' : ''}`}>
      <Tools data={data} state={state} onState={onState} compact={compact} />
      <div className="ms-table-box">
        <table className={`ui-table ms-table is-${shape}${data.many ? ' is-many' : ''}${grouped ? ' has-groups' : ''}`} aria-label="마일스톤 표">
          <Head cols={cols} shape={shape} />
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
              ...(s.shown ? s.rows.map((r) => <Row key={r.id} r={r} selected={selected === r.id} onPick={onPick} cols={cols} shape={shape} />) : []),
            ])}
          </tbody>
        </table>
      </div>
    </section>
  );
}
