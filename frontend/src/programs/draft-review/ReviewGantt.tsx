// 초안 검토 창 오른쪽 간트(읽기 전용, 시안 B). 목록과 같은 줄(VisibleRow)을 같은 차례·같은 높이(ROW_H)로 그린다.
// 지금 막대(크리티컬 · 여유 있음) · 날짜가 바뀐 줄은 고치기 전 자리 점선 · 뺀 줄은 점선만 · 못 박은 날은 세로 표시 ·
// 지금 일정에 들어간 제안 관계(links)는 공용 관계선(shared/gantt/Links).
// 날짜 → px 는 shared/gantt 눈금만 쓴다. 날짜 계산은 서버가 한다.
import { useEffect, useMemo, useRef, useState } from 'react';
import { Band, Ghost, GhostMilestone, Milestone, ROW_H, TrackBar, Weekends } from '../../shared/gantt/Bars';
import Header, { HEADER_H } from '../../shared/gantt/Header';
import type { RelType } from '../../shared/gantt/layout';
import Links, { type LinkItem } from '../../shared/gantt/Links';
import { barRect, makeScale, weekends, x, type Scale } from '../../shared/gantt/scale';
import type { Link, Row } from './reviewApi';
import { shortDate } from './ReviewList';
import type { VisibleRow } from './rows';

/** 막대·◆ 를 줄 가운데에: Bars 의 Actual·예측 칸(줄 위에서 16, 높이 10)을 6 올려 10~20 에 둔다. */
const MID = -6;
/** 시험 환경처럼 폭을 잴 수 없을 때의 칸 폭. */
const FALLBACK_W = 600;

const span = (r: Row) => `${shortDate(r.start)}~${shortDate(r.finish)}`;
const baseSpan = (r: Row) => `${shortDate(r.base_start)}~${shortDate(r.base_finish)}`;

export type Range = { start: string; end: string };

/**
 * 초안 전체(걸러내기 전 모든 줄)의 고치기 전·후 날짜를 모두 담는 범위. 줄이 없으면 null.
 * 눈금을 이것으로 정해, 묶음 접기·찾기·「고친 것만」으로 줄이 바뀌어도 막대의 가로 자리가 움직이지 않는다.
 */
export function rangeOf(rows: Row[]): Range | null {
  const dates = rows
    .flatMap((r) => [r.base_start, r.base_finish, r.start, r.finish])
    .filter((d): d is string => d !== null)
    .sort();
  return dates.length ? { start: dates[0], end: dates[dates.length - 1] } : null;
}

/** ◆ 자리: 시작 마일스톤은 그 날 0시, 종료 마일스톤은 그 날 끝(간트 창과 같다). */
const msX = (s: Scale, r: Row, start: string, finish: string) => (r.kind === 'start_ms' ? x(s, start) : x(s, finish) + s.pxPerDay);

/**
 * 제안 관계선: links 가운데 양 끝 줄이 지금 보이는(뺀 줄 아님) 것만. 작업은 막대 자리, 마일스톤은 ◆ 자리에 폭 0,
 * row 는 보이는 줄 차례(묶음 줄 포함 — Body 가 그 차례로 줄을 그린다).
 */
export function linkItems(rows: VisibleRow[], links: Link[], scale: Scale): LinkItem[] {
  type End = { row: Row; i: number; start: string; finish: string };
  const at = new Map<string, End>();
  rows.forEach((v, i) => {
    const { start, finish } = v.type === 'activity' ? v.row : { start: null, finish: null };
    if (v.type === 'activity' && !v.row.removed && start !== null && finish !== null) at.set(v.row.id, { row: v.row, i, start, finish });
  });
  const end = ({ row, i, start, finish }: End) =>
    row.kind === 'task' ? { ...barRect(scale, start, finish), row: i } : { x: msX(scale, row, start, finish), w: 0, row: i };
  return links.flatMap((l) => {
    const [from, to] = [at.get(l.pred), at.get(l.succ)];
    if (!from || !to) return [];
    const title = `${from.row.name} → ${to.row.name} ${l.type}+${l.lag} (제안)`;
    return [{ key: `${l.pred}>${l.succ}:${l.type}`, from: end(from), to: end(to), type: l.type as RelType, lag: l.lag, critical: false, title }];
  });
}

/** 고치기 전 자리(점선): 뺀 줄 · 날짜가 바뀐 줄. */
function Before({ row, scale, y }: { row: Row; scale: Scale; y: number }) {
  const title = `${row.removed ? '뺀 작업' : '고치기 전'} ${row.name} ${baseSpan(row)}`;
  if (row.kind !== 'task')
    return (
      <GhostMilestone cx={msX(scale, row, row.base_start, row.base_finish)} y={y + MID} lane="track">
        <title>{title}</title>
      </GhostMilestone>
    );
  const r = barRect(scale, row.base_start, row.base_finish);
  return (
    <Ghost x={r.x} w={r.w} y={y + MID} lane="track">
      <title>{title}</title>
    </Ghost>
  );
}

/** 지금 자리: 작업은 막대, 마일스톤은 ◆(크리티컬이면 크리티컬 색). */
function Now({ row, scale, y, start, finish }: { row: Row; scale: Scale; y: number; start: string; finish: string }) {
  const title = `${row.name} ${span(row)}${row.critical ? ' · 크리티컬' : ''}`;
  if (row.kind !== 'task') return <Milestone id={row.id} cx={msX(scale, row, start, finish)} y={y + MID} lane="track" kind="forecast" critical={row.critical} title={title} />;
  const r = barRect(scale, start, finish);
  return <TrackBar id={row.id} x={r.x} w={r.w} y={y + MID} kind="forecast" critical={row.critical} title={title} />;
}

/** 못 박은 날 세로 표시: 시작은 그 날 0시, 종료 기한은 그 날 끝. 지킬 수 없으면 is-late(danger). */
function Pin({ side, date, late, scale, y }: { side: 'start' | 'finish'; date: string; late: number | null; scale: Scale; y: number }) {
  const px = side === 'start' ? x(scale, date) : x(scale, date) + scale.pxPerDay;
  const title = `${side === 'start' ? '시작 못 박음' : '종료 기한'} ${shortDate(date)}${late !== null ? ` — ${late}일 늦음` : ''}`;
  return (
    <line className={`dr-pin${late !== null ? ' is-late' : ''}`} data-pin={side} x1={px} x2={px} y1={y + 3} y2={y + ROW_H - 3}>
      <title>{title}</title>
    </line>
  );
}

function ActivityMarks({ row, scale, y }: { row: Row; scale: Scale; y: number }) {
  if (row.removed || row.start === null || row.finish === null) return <Before row={row} scale={scale} y={y} />;
  const moved = row.start !== row.base_start || row.finish !== row.base_finish;
  return (
    <>
      {moved && <Before row={row} scale={scale} y={y} />}
      <Now row={row} scale={scale} y={y} start={row.start} finish={row.finish} />
      {row.start_pin !== null && <Pin side="start" date={row.start_pin} late={row.start_late} scale={scale} y={y} />}
      {row.finish_pin !== null && <Pin side="finish" date={row.finish_pin} late={row.finish_late} scale={scale} y={y} />}
    </>
  );
}

/** 간트 본문: 제안 관계선(막대 아래) · 줄마다 <g data-row>(묶음 줄은 바탕 띠, 액티비티 줄은 표시). scale 이 없으면(날짜 범위 없음) 띠만. */
function Body({ rows, links, scale, width }: { rows: VisibleRow[]; links: Link[]; scale: Scale | null; width: number }) {
  const h = rows.length * ROW_H;
  return (
    <svg className="gantt-svg dr-chart-body" width={width} height={h}>
      {scale && scale.pxPerDay >= 3 && <Weekends days={weekends(scale)} pxPerDay={scale.pxPerDay} h={h} />}
      {scale && <Links items={linkItems(rows, links, scale)} rowH={ROW_H} />}
      {rows.map((v, i) => {
        const y = i * ROW_H;
        const id = v.type === 'group' ? `g-${v.code}` : v.row.id;
        return (
          <g key={id} data-row={id}>
            {v.type === 'group' && <Band y={y} w={width} className="is-group" />}
            {v.type === 'activity' && scale && <ActivityMarks row={v.row} scale={scale} y={y} />}
            <line className="gantt-row-line" x1={0} x2={width} y1={y + ROW_H - 0.5} y2={y + ROW_H - 0.5} />
          </g>
        );
      })}
    </svg>
  );
}

/**
 * 목록 옆 간트. rows = 보이는 줄, range = 눈금 기간(초안 전체 — rangeOf), links = 지금 일정에 들어간 제안 관계.
 * 머리는 목록 머리줄과 같은 높이(HEADER_H)로 위에 붙어 있다(세로 스크롤은 목록과 같이).
 */
export function ReviewGantt({ rows, range, links, width }: { rows: VisibleRow[]; range: Range | null; links: Link[]; width: number }) {
  const scale = range ? makeScale(range.start, range.end, width) : null;
  return (
    <div className="dr-chart">
      <div className="dr-chart-hd" style={{ height: HEADER_H }}>
        {scale && <Header scale={scale} />}
      </div>
      {rows.length > 0 && <Body rows={rows} links={links} scale={scale} width={width} />}
    </div>
  );
}

/** 오른쪽 칸: 칸 폭을 재서(창 크기를 바꾸면 다시) 간트를 그 폭에 꼭 맞춘다. ResizeObserver 가 없으면 처음 값. all = 초안의 모든 줄(눈금 기간). */
export default function GanttColumn({ rows, all, links }: { rows: VisibleRow[]; all: Row[]; links: Link[] }) {
  const range = useMemo(() => rangeOf(all), [all]);
  const ref = useRef<HTMLDivElement>(null);
  const [width, setWidth] = useState(FALLBACK_W);
  useEffect(() => {
    const el = ref.current;
    if (!el || typeof ResizeObserver === 'undefined') return;
    const measure = () => setWidth(Math.max(Math.floor(el.clientWidth), 120));
    measure();
    const ro = new ResizeObserver(measure);
    ro.observe(el);
    return () => ro.disconnect();
  }, []);
  return (
    <div ref={ref} className="dr-gantt">
      <ReviewGantt rows={rows} range={range} links={links} width={width} />
    </div>
  );
}

/** 바닥 왼쪽 범례(간트가 보일 때만 — 좁은 창에서는 review.css 가 숨긴다). links = 제안 관계선이 있을 때 그 칸도. */
export function Legend({ links }: { links: boolean }) {
  return (
    <span className="dr-legend">
      <span>
        <i className="dr-key is-critical" />
        크리티컬
      </span>
      <span>
        <i className="dr-key is-float" />
        여유 있음
      </span>
      <span>
        <i className="dr-key is-ghost" />
        고치기 전·뺀 작업
      </span>
      <span>
        <i className="dr-key is-pin" />
        못 박은 날
      </span>
      {links && (
        <span>
          <i className="dr-key is-link" />
          제안한 선후 관계
        </span>
      )}
    </span>
  );
}
