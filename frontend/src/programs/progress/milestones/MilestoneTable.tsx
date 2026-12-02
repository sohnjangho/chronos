// 마일스톤 표 카드: 위 줄(상태 칩 · 기한 종류 거르기 · 많을 때 모두 펼치기/접기 · 찾기)과 표.
// 칸 글은 서버 값을 글 꼴(shared/milestones/format)로 바꾸기만 한다 — 차이 칸은 서버 글, 없으면 「—」. 줄을 누르면 고른다(다시 누르면 푼다).
// 칸은 너비별 꼴(shape.ts)의 꾸러미 — 표 머리 위 한 줄에 묶음 머리 「◇ 기한 대비」 · 「─ Plan 대비」(colgroup · scope="colgroup").
// 지금 칸에 없는 칸은 줄 · 이름 칸의 title 에 「칸 이름: 값」으로(R-18 ①). 날짜는 라 꼴, 두 기준은 마 꼴 이름 칸 둘째 줄에도.
// 칸 폭(R-20): 수가 든 칸은 내용 폭(자르지 않는다), 줄어드는 것은 이름 칸(남는 폭 · 말줄임 + title). 사유만 260px.
// 고른 줄은 표 몸통 상자 안에서만 보이게 옮긴다(tableScroll.ts — 보드를 움직이지 않는다). 판이 표 자리를 대신하면 도구 줄 아래에 그 판.
import { useEffect, useRef, type KeyboardEvent, type ReactNode, type Ref } from 'react';
import { chipShort, COL, CRITICAL_TIP, FILTER, GROUP_HEAD, PLAN_TIP, rowSub, SCOPE, SUB_SEP, TONE } from '../../../shared/milestones/format';
import type { MilestoneRow, MilestonesData } from '../../../shared/milestones/milestonesApi';
import Button from '../../../shared/ui/Button';
import { hiddenText, LABEL, textOf } from './rowText';
import { GROUPS, SHAPE_COLS, type ColKey, type Shape } from './shape';
import { scrollRowIntoBox } from './tableScroll';
import { FilterSelect, shownChips } from './FilterSelect';
import { sections, type TableState } from './tableState';

/**
 * 남는 폭을 갖는 칸(R-32): 사유 칸이 있으면 사유, 없으면 이름(col 폭 100% · 안쪽 .ms-fill). 사유가 남는 폭을 가질 때 이름 칸은 내용 폭
 * (.ms-capped — 상한 320px, 넘으면 말줄임 + title). 나머지 칸은 내용 폭(줄바꿈 없음 — milestone-widget.css).
 */
const fillOf = (cols: readonly ColKey[]): ColKey => (cols.includes('reason') ? 'reason' : 'name');
const RIGHT: readonly ColKey[] = ['deadlineDelta', 'planDelta', 'left'];
/** 수가 든 칸: 전체 글을 그 칸의 title 에도(표가 넘쳐 잘리는 경우에도 읽게). */
const NUMBERED: readonly ColKey[] = ['status', 'deadlineDelta', 'planDelta', 'left'];
/** 다~마: 칩은 모양과 수만 · 거르기는 「기한만」 · 도구 줄이 줄을 바꾼다. */
const COMPACT: readonly Shape[] = ['c', 'd', 'e'];
/** 라 · 마: 칩 · 기한 종류 · 모두 펼치기/접기를 「거르기」 고르개 하나로 — 도구 줄이 찾기 칸과 한 줄(R-34). */
const SELECT: readonly Shape[] = ['d', 'e'];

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
  /** 지연 분석 판이 표 자리를 대신할 때(700 미만) 그 판 — 도구 줄 아래, 표 대신. */
  panel?: ReactNode;
  /** false 면 도구 줄을 그리지 않는다(440 카드에서 판이 표 자리를 대신하는 동안 — R-35). */
  tools?: boolean;
}

/** 차이 칸의 색: 수(deadline_delta)의 부호로 고른다 — 글은 서버 글. Plan 쪽은 회색 기준이라 색이 없다. */
const deltaClass = (d: number | null) => (d === null || d === 0 ? '' : d > 0 ? 'is-late' : 'is-early');
const CELL_CLASS: Partial<Record<ColKey, (r: MilestoneRow) => string>> = {
  forecast: () => 'ms-num', deadline: () => 'ms-num', plan: () => 'ms-num is-plan', left: () => 'ms-num is-right',
  deadlineDelta: (r) => `ms-num is-right ${deltaClass(r.deadline_delta)}`, planDelta: () => 'ms-num is-right is-plan',
};

/** 칸 하나. 남는 폭을 갖는 칸은 안쪽 상자 .ms-fill(폭 셈에 끼지 않아 칸 폭에 맞춰 말줄임), 이름 칸은 그 밖이면 .ms-capped. nameTitle = 이름 + 숨은 칸 풀이. */
function cellOf(k: ColKey, r: MilestoneRow, sub: string, nameTitle: string, fill: ColKey): ReactNode {
  const title = NUMBERED.includes(k) ? textOf(k, r) : undefined;
  switch (k) {
    case 'status':
      return <td key={k} title={title}><span className={`ms-st ${TONE[r.status]}`}>{textOf(k, r)}</span></td>;
    case 'name':
      return (
        <td key={k} className={`ms-name${sub ? ' has-sub' : ''}`} title={nameTitle}>
          <div className={fill === 'name' ? 'ms-fill' : 'ms-capped'}>
            {sub ? (
              <>
                <span className="ms-name-main">{r.name}</span>
                <span className="ms-name-sub">{sub.split(SUB_SEP).map((p, i) => <span key={p}>{i > 0 && SUB_SEP}<span className="ms-name-part">{p}</span></span>)}</span>
              </>
            ) : (
              r.name
            )}
          </div>
        </td>
      );
    case 'kind':
      return <td key={k}><span className={`ms-kind${r.kind === 'plan' ? '' : ' is-promise'}`}>{r.kind_label}</span></td>;
    case 'critical':
      return <td key={k}>{r.critical && <span className="ms-crit" title={CRITICAL_TIP}>{COL.critical}</span>}</td>;
    case 'reason':
      return <td key={k} title={r.reason_full}><div className="ms-fill">{r.reason}</div></td>;
    default:
      return <td key={k} className={CELL_CLASS[k]?.(r)} title={title}>{textOf(k, r)}</td>;
  }
}

function Row({ r, selected, onPick, cols, shape }: { r: MilestoneRow; selected: boolean; onPick: (id: string) => void; cols: readonly ColKey[]; shape: Shape }) {
  // Enter · Space 로 고르고 푼다. 고른 줄에서 Escape 는 푼다(지연 분석 판을 닫는다 — 초점은 이 줄에 남는다).
  const key = (e: KeyboardEvent) => {
    if (e.key !== 'Enter' && e.key !== ' ' && !(e.key === 'Escape' && selected)) return;
    e.preventDefault();
    onPick(r.id);
  };
  const sub = shape === 'd' ? rowSub(r, 'dates') : shape === 'e' ? rowSub(r, 'deltas') : '';
  // 숨은 칸 풀이: 줄의 title(접근 설명)과 이름 칸의 title — 이름 칸이 줄의 대부분을 덮어 그 위에서도 보이게(I-2).
  const hidden = hiddenText(r, cols);
  return (
    <tr
      data-row={r.id}
      className={`ui-row-click${r.done ? ' is-done' : ''}`}
      title={hidden || undefined}
      tabIndex={0}
      aria-current={selected ? 'true' : undefined}
      onClick={() => onPick(r.id)}
      onKeyDown={key}
    >
      {cols.map((k) => cellOf(k, r, k === 'name' ? sub : '', hidden ? `${r.name}\n${hidden}` : r.name, fillOf(cols)))}
    </tr>
  );
}

/** 칸 폭(colgroup — 묶음마다 하나) · 묶음 머리 줄(마 꼴은 없음, 라 꼴은 짧은 글) · 칸 이름 줄(두 「차이」는 접근 이름이 묶음을 말한다). */
function Head({ cols, shape, headRef }: { cols: readonly ColKey[]; shape: Shape; headRef: Ref<HTMLTableSectionElement> }) {
  const segs = segments(cols);
  const grouped = shape !== 'e' && segs.some((s) => s.group);
  const groupText = (g: 'deadline' | 'plan') => (shape === 'd' ? GROUP_HEAD[`${g}Short`] : GROUP_HEAD[g]);
  return (
    <>
      {segs.map((s) => (
        <colgroup key={s.cols[0]}>
          {s.cols.map((k) => (
            <col key={k} style={k === fillOf(cols) ? { width: '100%' } : undefined} />
          ))}
        </colgroup>
      ))}
      <thead ref={headRef}>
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
            <th
              key={k}
              scope="col"
              className={[RIGHT.includes(k) ? 'is-right' : '', groupOf(k) ? `in-${groupOf(k)}` : ''].filter(Boolean).join(' ') || undefined}
              aria-label={k === 'deadlineDelta' || k === 'planDelta' ? `${LABEL[k]} ${COL.delta}` : undefined}
            >
              {k === 'deadlineDelta' || k === 'planDelta' ? COL.delta : LABEL[k]}
            </th>
          ))}
        </tr>
      </thead>
    </>
  );
}

/** 위 줄: 상태 칩(0 개인 칩은 고른 때만 보인다) · 기한 종류 거르기 · 많을 때 모두 펼치기/접기 · 찾기(어느 꼴에서도 남는다). 라 · 마는 고르개 + 찾기. */
function Tools({ data, state, onState, shape }: Pick<Props, 'data' | 'state' | 'onState' | 'shape'>) {
  const set = (over: Partial<TableState>) => onState({ ...state, ...over });
  const compact = COMPACT.includes(shape);
  const search = (
    <input
      type="search"
      className="ms-search"
      aria-label="마일스톤 찾기"
      placeholder="이름·묶음으로 찾기"
      value={state.query}
      onChange={(e) => set({ query: e.target.value })}
    />
  );
  if (SELECT.includes(shape)) {
    return (
      <div className="ms-tools is-select">
        <FilterSelect data={data} state={state} set={set} />
        {search}
      </div>
    );
  }
  return (
    <div className="ms-tools">
      <div role="group" aria-label="상태로 거르기" className="ms-chips">
        {shownChips(data, state).map((c) => {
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
          <Button onClick={() => set({ open: data.groups.map((g) => g.code) })}>{FILTER.open}</Button>
          <Button onClick={() => set({ open: [] })}>{FILTER.close}</Button>
        </>
      )}
      {search}
    </div>
  );
}

/**
 * 고른 줄(표에서든 차트에서든)을 표 몸통 상자 안에서 보이게 — 고정 머리(두 줄) 밑에 가리지 않게. 꼴 · 칸이 바뀌어 줄 높이가
 * 달라져도 다시(M-4). 판이 표를 대신하는 동안은 상자가 없다.
 */
function useKeepPickedInView(selected: string | null, shape: Shape, cols: readonly ColKey[], replaced: boolean) {
  const box = useRef<HTMLDivElement>(null);
  const head = useRef<HTMLTableSectionElement>(null);
  useEffect(() => {
    const el = box.current;
    if (selected === null || !el) return;
    const tr = [...el.querySelectorAll<HTMLElement>('tr[data-row]')].find((r) => r.dataset.row === selected);
    if (tr) scrollRowIntoBox(el, tr, head.current?.offsetHeight ?? 0);
  }, [selected, shape, cols, replaced]);
  return { box, head };
}

export default function MilestoneTable({ data, state, onState, selected, onPick, shape, cols: given, panel, tools = true }: Props) {
  const cols = given ?? SHAPE_COLS[shape];
  const { box, head } = useKeepPickedInView(selected, shape, cols, panel !== undefined);
  const compact = COMPACT.includes(shape);
  const secs = sections(data, state);
  const toggle = (code: string) =>
    onState({ ...state, open: state.open.includes(code) ? state.open.filter((c) => c !== code) : [...state.open, code] });
  // 줄이 그려지지 않는 까닭을 줄 자리에 글로: 맞는 줄이 없거나, 맞는 줄이 있는 묶음이 모두 접혔다(묶음 머리와 수는 남는다 — 사진 r2)
  const note = secs.every((s) => s.rows.length === 0) ? '맞는 마일스톤이 없습니다' : secs.every((s) => !s.shown) ? FILTER.folded : null;
  const grouped = shape !== 'e' && cols.some(groupOf);
  return (
    <section className={`ms-card ms-table-card${compact ? ' is-compact' : ''}`}>
      {tools && <Tools data={data} state={state} onState={onState} shape={shape} />}
      {panel ?? (
        <div ref={box} className="ms-table-box">
          <table className={`ui-table ms-table is-${shape}${data.many ? ' is-many' : ''}${grouped ? ' has-groups' : ''}`} aria-label="마일스톤 표">
            <Head cols={cols} shape={shape} headRef={head} />
            <tbody>
              {secs.map((s) => [
                s.group && (
                  <tr key={`g-${s.group.code}`} className="ms-group-row">
                    <th colSpan={cols.length} scope="rowgroup">
                      <div className="ms-fill">
                        <button type="button" className="ms-group-btn" aria-expanded={s.shown} onClick={() => toggle(s.group!.code)}>
                          {s.group.name}
                        </button>
                        <span className="ms-group-note">{s.note}</span>
                      </div>
                    </th>
                  </tr>
                ),
                ...(s.shown ? s.rows.map((r) => <Row key={r.id} r={r} selected={selected === r.id} onPick={onPick} cols={cols} shape={shape} />) : []),
              ])}
              {note && (
                <tr>
                  <td colSpan={cols.length} className="ui-table-empty"><div className="ms-note">{note}</div></td>
                </tr>
              )}
            </tbody>
          </table>
        </div>
      )}
    </section>
  );
}
