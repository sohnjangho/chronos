// 인쇄용 PDF 의 쪽 나눔 보기(설계 5절, 시안 3): 전체 간트를 창 폭에 맞춰 작게 한 장으로 그리고(ChartRows 한 번, 줄 전체) 그 위에
// 쪽 경계선과 쪽 이름표(「2쪽 · 6.1 ~ 8.31」)를 겹친다. 가로 경계(줄 사이)·세로 경계(월요일)는 끌거나, 초점을 두고 화살표 키로 한 줄·한 주씩 옮긴다.
// 옮긴 자리는 쪽 나누기 셈(moveRowCut·moveDateCut)이 정한다 — 한 쪽에 드는 데까지만, 그 뒤의 옮긴 경계는 비운다(자동으로 다시 나뉜다).
// 끄는 동안은 겹친 판(경계선·안내선)만 다시 그리고 그림은 그대로 둔다. 놓을 때 한 번 셈해 넘긴다.
// 왼쪽 표는 WBS/ID·이름 두 칸만(시안 3) — 쪽 경계는 차트 자리 기준이라 왼쪽 표 칸과 상관없다.
import { memo, useMemo, useRef, useState, type KeyboardEvent, type PointerEvent as ReactPointerEvent } from 'react';
import { labelWidth, ROW_H } from '../../../shared/gantt/Bars';
import ChartRows, { type ChartModel } from '../../../shared/gantt/ChartRows';
import type { GanttRow } from '../../../shared/gantt/grouping';
import Header, { HEADER_H } from '../../../shared/gantt/Header';
import type { ConditionMarks } from '../../../shared/gantt/marks';
import { headerMarks, todayIso } from '../../../shared/gantt/model';
import { addDays, daysBetween, toDate, x as xOf, type Scale } from '../../../shared/gantt/scale';
import { dot } from '../../../shared/schedule/format';
import type { ScheduleView } from '../../../shared/schedule/scheduleApi';
import Button from '../../../shared/ui/Button';
import { LeftTable } from './GanttPages';
import { leftWidth, pageModel } from './ganttModel';
import { MM, moveDateCut, moveRowCut, type GanttPages, type PageBox } from './paginate';
import { useSize } from './PdfPreview';

const LEFT_W = leftWidth([]);
const PAD = 16; // 그림 둘레(스크롤 상자 안쪽)

type Kind = 'row' | 'date';
/** 끄는 중: 경계 i 와 놓일 자리(줄 번호 또는 월요일). */
type Drag = { kind: Kind; i: number; at: number | string };

interface Props {
  view: ScheduleView; rows: GanttRow[]; marks: ConditionMarks; plan: GanttPages; box: PageBox;
  onRowCuts(cuts: number[]): void; onDateCuts(cuts: string[]): void; onAuto(): void;
}

/** 「3.1」 꼴(달.날). */
const md = (iso: string) => `${Number(iso.slice(5, 7))}.${Number(iso.slice(8, 10))}`;
const mondayOf = (iso: string) => addDays(iso, -((toDate(iso).getUTCDay() + 6) % 7));

/** 경계 i 가 옮긴 것인가 — 자동으로 나눴을 자리(앞 띠 + 한 쪽 줄 수 · 앞 띠의 월요일 + 한 쪽 날 수)와 다르다. */
const rowMoved = (p: GanttPages, i: number) => p.rows[i + 1].first !== p.rows[i].first + p.perPage;
const dateMoved = (p: GanttPages, i: number) => p.spans[i + 1].start !== addDays(mondayOf(p.spans[i].start), p.daysPerPage);
const cutsOf = (p: GanttPages, kind: Kind) => (kind === 'row' ? p.rows.length : p.spans.length) - 1;
const movedOf = (p: GanttPages, kind: Kind, i: number) => (kind === 'row' ? rowMoved(p, i) : dateMoved(p, i));

/** 경계 i 의 지금 자리와, to 로 옮기면 실제로 놓일 자리(셈이 한 쪽에 드는 데까지로 줄인 것). */
const nowOf = (p: GanttPages, kind: Kind, i: number) => (kind === 'row' ? p.rows[i + 1].first : p.spans[i + 1].start);
function snap(p: GanttPages, kind: Kind, i: number, to: number | string): { cuts: number[] | string[]; at: number | string } {
  const cuts = kind === 'row' ? moveRowCut(p.rows, i, to as number, p.perPage) : moveDateCut(p.spans, i, to as string, p.daysPerPage);
  return { cuts, at: cuts[i] };
}

/** 전체 그림(왼쪽 표 + 날짜 머리 + 모든 줄) — 쪽 나눔이 바뀌어도 기간·줄이 같으면 다시 그리지 않는다. */
const Drawing = memo(function Drawing({ view, rows, m, W, H }: { view: ScheduleView; rows: GanttRow[]; m: ChartModel; W: number; H: number }) {
  return (
    <svg className="gantt-svg xp-sheet" width={W} height={H}>
      <LeftTable view={view} rows={rows} first={0} last={rows.length - 1} columns={[]} />
      <svg x={LEFT_W} y={0} width={m.total} height={HEADER_H} overflow="hidden">
        <Header scale={m.scale} marks={headerMarks(m.vmarks)} sparse />
      </svg>
      <svg className="xp-chart" x={LEFT_W} y={HEADER_H} width={m.total} height={H - HEADER_H} overflow="hidden">
        <ChartRows m={m} first={0} last={rows.length - 1} />
      </svg>
    </svg>
  );
});

/** 쪽 이름표: 쪽 칸 안에 다 들지 않으면(좁은 마지막 띠) 쪽 번호만 — 전체는 title 로. 글 폭은 굵은 12px 어림. */
function PageLabel({ n, text, w }: { n: number; text: string; w: number }) {
  const fits = labelWidth(text) * 1.1 + 16 <= w - 12;
  return (
    <span className="xp-brk-label" title={text}>
      {fits ? text : `${n}쪽`}
    </span>
  );
}

/** 쪽 칸(점선) · 이름표 · 옅은 큰 쪽 번호. 첫 열은 왼쪽 표를, 첫 줄 띠는 날짜 머리를 품는다. */
function Pages({ plan, k, X, Y }: { plan: GanttPages; k: number; X(iso: string): number; Y(row: number): number }) {
  const nS = plan.spans.length;
  return (
    <>
      {plan.pages.map((p) => {
        const si = (p.n - 1) % nS;
        const left = si === 0 ? 0 : X(p.span.start), right = X(addDays(p.span.end, 1));
        const top = p.rows.first === 0 ? 0 : Y(p.rows.first), bottom = Y(p.rows.last + 1);
        const w = (right - left) * k, h = (bottom - top) * k;
        return (
          <div key={p.n} className="xp-brk-page" style={{ left: left * k, top: top * k, width: w, height: h }}>
            <span className="xp-brk-water" aria-hidden="true" style={{ fontSize: Math.max(12, Math.min(w, h) / 4) }}>{`${p.n}쪽`}</span>
            <PageLabel n={p.n} text={`${p.n}쪽 · ${md(p.span.start)} ~ ${md(p.span.end)}`} w={w} />
          </div>
        );
      })}
    </>
  );
}

/** 경계의 지금 자리·옮길 수 있는 범위(화면낭독기용): 줄은 줄 번호(1부터), 주는 첫 날부터의 날 수. */
interface Value { now: number; min: number; max: number; text: string }
interface CutProps { kind: Kind; pos: number; len: number; label: string; value: Value; cls: string; onDown(e: ReactPointerEvent): void; onKey(e: KeyboardEvent): void }
const GRAB = 16; // 잡는 띠의 두께(px)

/** 경계 손잡이(role=separator): 줄 경계는 가로선, 주 경계는 세로선. */
function Cut({ kind, pos, len, label, value, cls, onDown, onKey }: CutProps) {
  const style = kind === 'row' ? { top: pos - GRAB / 2, left: 0, width: len, height: GRAB } : { left: pos - GRAB / 2, top: 0, height: len, width: GRAB };
  return (
    <div
      role="separator"
      aria-orientation={kind === 'row' ? 'horizontal' : 'vertical'}
      aria-label={label}
      aria-valuenow={value.now}
      aria-valuemin={value.min}
      aria-valuemax={value.max}
      aria-valuetext={value.text}
      tabIndex={0}
      title="끌어서 쪽 경계 옮기기"
      className={`xp-brk-cut is-${kind}${cls}`}
      style={style}
      onPointerDown={onDown}
      onKeyDown={onKey}
    >
      <span className="xp-brk-grip" aria-hidden="true" />
    </div>
  );
}

const KEYS: Record<Kind, Record<string, number>> = { row: { ArrowUp: -1, ArrowDown: 1 }, date: { ArrowLeft: -7, ArrowRight: 7 } };

/** 끌기·화살표 키 → 옮긴 경계. 끄는 동안의 자리(drag)만 상태로 갖는다. */
function useCuts({ plan, onRowCuts, onDateCuts }: Pick<Props, 'plan' | 'onRowCuts' | 'onDateCuts'>, k: number) {
  const [drag, setDrag] = useState<Drag | null>(null);
  // 「자동으로 돌아갔습니다」는 이 옮김(같은 경계를 이어 옮기는 동안)이 낸 나눔에만 — 다른 경계를 옮기거나 쪽 나눔이 밖에서 바뀌면(옵션·[자동으로]) 내린다
  const [note, setNote] = useState<{ text: string; kind: Kind; i: number; pending: boolean } | null>(null);
  const [seen, setSeen] = useState(plan);
  if (seen !== plan) {
    setSeen(plan);
    if (note) setNote(note.pending ? { ...note, pending: false } : null);
  }
  const commit = (kind: Kind, i: number, to: number | string) => {
    const { cuts, at } = snap(plan, kind, i, to);
    if (at === nowOf(plan, kind, i)) return; // 그 자리 그대로면 아무것도 바꾸지 않는다(뒤 경계도 그대로)
    const lost = Array.from({ length: cutsOf(plan, kind) - i - 1 }, (_, j) => i + 1 + j).filter((j) => movedOf(plan, kind, j)).length;
    const same = note && note.kind === kind && note.i === i;
    setNote(lost ? { text: `이 뒤의 옮긴 경계 ${lost}개는 자동으로 돌아갔습니다`, kind, i, pending: true } : same ? { ...note, pending: true } : null);
    if (kind === 'row') onRowCuts(cuts as number[]);
    else onDateCuts(cuts as string[]);
  };
  const target = (kind: Kind, i: number, dx: number, dy: number) =>
    kind === 'row' ? plan.rows[i + 1].first + Math.round(dy / k / ROW_H) : addDays(plan.spans[i + 1].start, Math.round(dx / k / plan.pxPerDay) + 3); // +3: 가까운 월요일로
  const onDown = (kind: Kind, i: number) => (e: ReactPointerEvent) => {
    if (e.button !== 0) return;
    e.preventDefault();
    const x0 = e.clientX, y0 = e.clientY;
    const to = (ev: PointerEvent) => target(kind, i, ev.clientX - x0, ev.clientY - y0);
    const move = (ev: PointerEvent) => setDrag({ kind, i, at: snap(plan, kind, i, to(ev)).at });
    const stop = () => {
      window.removeEventListener('pointermove', move);
      window.removeEventListener('pointerup', up);
      window.removeEventListener('pointercancel', stop);
      setDrag(null);
    };
    function up(ev: PointerEvent) {
      stop();
      commit(kind, i, to(ev));
    }
    window.addEventListener('pointermove', move);
    window.addEventListener('pointerup', up);
    window.addEventListener('pointercancel', stop);
  };
  const onKey = (kind: Kind, i: number) => (e: KeyboardEvent) => {
    const step = KEYS[kind][e.key];
    if (step === undefined) return;
    e.preventDefault();
    const now = nowOf(plan, kind, i);
    commit(kind, i, kind === 'row' ? (now as number) + step : addDays(now as string, step));
  };
  return { drag, note: note?.text ?? null, setNote, onDown, onKey };
}

/** 경계 i 의 지금 자리와 셈이 허락하는 범위(맨 앞·맨 뒤로 옮겼을 때 놓일 자리). */
function valueOf(plan: GanttPages, rows: GanttRow[], kind: Kind, i: number): Value {
  if (kind === 'row') {
    const now = plan.rows[i + 1].first;
    const name = rows[now]?.activity?.name ?? rows[now]?.label ?? '';
    return { now: now + 1, min: (snap(plan, kind, i, -1e9).at as number) + 1, max: (snap(plan, kind, i, 1e9).at as number) + 1, text: `${now + 1}번째 줄(${name})부터` };
  }
  const day0 = plan.spans[0].start, now = plan.spans[i + 1].start;
  const off = (to: string) => daysBetween(day0, snap(plan, kind, i, to).at as string);
  return { now: daysBetween(day0, now), min: off('1900-01-01'), max: off('9999-12-31'), text: `${dot(now)} 부터` };
}

export function BreakView({ view, rows, marks, plan, box, onRowCuts, onDateCuts, onAuto }: Props) {
  const ref = useRef<HTMLDivElement>(null);
  const size = useSize(ref);
  const first = plan.spans[0].start, end = plan.spans[plan.spans.length - 1].end;
  const m = useMemo(() => pageModel(view, rows, marks, { start: first, end }, plan.pxPerDay, todayIso()), [view, rows, marks, first, end, plan.pxPerDay]);
  const W = LEFT_W + m.total, H = HEADER_H + rows.length * ROW_H;
  const k = size.w === 0 ? 1 : Math.min(1, Math.max(0.02, (size.w - 2 * PAD) / W));
  const scale: Scale = m.scale;
  const X = (iso: string) => LEFT_W + xOf(scale, iso);
  const Y = (row: number) => HEADER_H + row * ROW_H;
  const { drag, note, setNote, onDown, onKey } = useCuts({ plan, onRowCuts, onDateCuts }, k);
  const nS = plan.spans.length;
  const anyMoved = [...Array(cutsOf(plan, 'row')).keys()].some((i) => rowMoved(plan, i)) || [...Array(cutsOf(plan, 'date')).keys()].some((i) => dateMoved(plan, i));
  const cut = (kind: Kind, i: number) => {
    const moved = movedOf(plan, kind, i) ? ' is-moved' : '';
    const state = drag?.kind === kind && drag.i === i ? ' is-drag' : drag && drag.kind === kind && i > drag.i ? ' is-after' : '';
    const label = kind === 'row' ? `${i * nS + 1}쪽과 ${(i + 1) * nS + 1}쪽 사이 줄 경계` : `${i + 1}쪽과 ${i + 2}쪽 사이 주 경계`;
    const value = valueOf(plan, rows, kind, i);
    const pos = (kind === 'row' ? Y(plan.rows[i + 1].first) : X(plan.spans[i + 1].start)) * k;
    return <Cut key={`${kind}${i}`} kind={kind} pos={pos} len={(kind === 'row' ? W : H) * k} label={label} value={value} cls={moved + state} onDown={onDown(kind, i)} onKey={onKey(kind, i)} />;
  };
  const guide = drag && (drag.kind === 'row' ? { top: Y(drag.at as number) * k - 1, left: 0, width: W * k, height: 2 } : { left: X(drag.at as string) * k - 1, top: 0, height: H * k, width: 2 });
  return (
    <div className="xp-brk" aria-label="쪽 나눔 보기">
      <div className="xp-brk-bar">
        <span className="xp-muted">
          {`쪽 나눔 보기 — 파란 점선 한 칸 = 종이 한 장(${Math.round(box.w / MM)}×${Math.round(box.h / MM)}mm). 경계를 끌거나, 경계를 골라 화살표 키로 한 줄·한 주씩 옮깁니다(주황 손잡이 = 옮긴 경계). 옮긴 경계 뒤의 경계는 자동으로 다시 나뉩니다.`}
        </span>
        <span className="xp-brk-note" role="status">
          {note}
        </span>
        <span className="xp-gap" />
        <Button
          disabled={!anyMoved}
          onClick={() => {
            setNote(null);
            onAuto();
          }}
        >
          자동으로
        </Button>
      </div>
      <div className="xp-brk-scroll" ref={ref}>
        <div className="xp-brk-sheet" style={{ width: W * k, height: H * k }}>
          <div className="xp-brk-draw" style={{ width: W, height: H, transform: `scale(${k})` }}>
            <Drawing view={view} rows={rows} m={m} W={W} H={H} />
          </div>
          <Pages plan={plan} k={k} X={X} Y={Y} />
          {[...Array(cutsOf(plan, 'date')).keys()].map((i) => cut('date', i))}
          {[...Array(cutsOf(plan, 'row')).keys()].map((i) => cut('row', i))}
          {guide && <div className="xp-brk-guide" data-at={String(drag.at)} style={guide} aria-hidden="true" />}
        </div>
      </div>
    </div>
  );
}
