// 마일스톤 차트(SVG) — 창과 PDF 가 함께 쓴다. 좌표·이름표 자리·높이는 flow.ts 가 세고 여기서는 그리기만 한다
// (날짜·일수·상태·글은 서버 값). ◇·◆ 꼴은 shared/gantt/Bars.tsx 의 마름모와 같은 path. 색은 milestones.css 의 class.
// 글 크기는 flow.ts 의 NAME_PX·SUB_PX·LANE_PX(이름표 폭을 그 크기로 쟀다) — CSS 에서 font-size 를 주지 않는다.
import type { KeyboardEvent, ReactNode } from 'react';
import {
  AXIS_Y, BAND_H, FLOW_H, flowSpan, GROUP_NAME_W, GROUP_ROW, labelW, LANE_PX, laneLabelY, layoutGroups, layoutOne, monthTicks, NAME_PX, PAD,
  SUB_PX, TOP, xOf, type GroupLane, type Mark, type Span,
} from './flow';
import { CHART, dataDateLabel, LEGEND, LEGEND_SHORT, LEGEND_TIP } from './format';
import type { MilestoneGroup, MilestoneRow, MilestonesData } from './milestonesApi';
import './milestones.css';

/** 그림 아래 띠(월 글자) — flow.ts 의 FLOW_H − AXIS_Y 와 같은 값(묶음 줄 높이도 끝에 같은 띠를 더한다). */
const FOOT = FLOW_H - AXIS_Y;
const SMALL_PX = 11, MONTH_PX = 12;
/** 기준일 글을 모양 글자 너머로 밀 때 그 글자 상자(±8)에서 더 띄우는 폭. */
const PUSH_GAP = 10;
/** 이름표의 이름은 이 글자 수 뒤에서 「…」 로 자른다(그 뒤 폭에 맞춰 한 번 더 줄인다). */
const NAME_MAX = 40;
const ELL = '…';

/** text 가 size 글꼴로 max 폭(labelW 어림) 안에 들게 끝을 「…」 로 줄인다. */
function fit(text: string, size: number, max: number): string {
  if (labelW(text, size) <= max) return text;
  const chars = [...text];
  while (chars.length && labelW(chars.join('') + ELL, size) > max) chars.pop();
  return chars.join('') + ELL;
}

/** 이름표 글: 모양 글자 + 이름(40자 뒤 「…」). */
const nameText = (r: MilestoneRow) => `${r.glyph} ${[...r.name].length > NAME_MAX ? [...r.name].slice(0, NAME_MAX).join('') + ELL : r.name}`;
/** 이름표 글이 쓸 수 있는 폭 — 오른쪽이면 R − tx, 왼쪽이면 tx − L(flow.ts 가 그림 안으로 셌다). */
const room = (m: Mark) => (m.side === 'right' ? m.R - m.tx : m.tx - m.L);
const anchor = (m: Mark) => (m.side === 'right' ? 'start' : 'end');

const diamond = (cx: number, cy: number, r: number) => `M ${cx} ${cy - r} L ${cx + r} ${cy} L ${cx} ${cy + r} L ${cx - r} ${cy} Z`;
/** 기간 끝으로 잘린 표식: 그 끝 쪽을 가리키는 세모(기간 밖 날짜를 거짓 자리의 마름모로 그리지 않는다). */
const arrow = (x: number, cy: number, r: number, right: boolean) =>
  right ? `M ${x - r} ${cy - r} L ${x + 2} ${cy} L ${x - r} ${cy + r} Z` : `M ${x + r} ${cy - r} L ${x - 2} ${cy} L ${x + r} ${cy + r} Z`;

/** ◇ 기한(없으면 Plan) · ◆ 예측 · 둘을 잇는 선(같은 자리면 없음). 잘린 표식은 끝의 세모(data-cut). */
function Diamonds({ m, y, w, big }: { m: Mark; y: number; w: number; big: boolean }) {
  const [rp, rf] = big ? [8, 6] : [7, 5];
  const edge = (x: number) => x >= w - PAD;
  return (
    <>
      {m.xp !== null && m.xp !== m.xf && (
        <line className={`ms-link ms-${m.row.status}`} x1={Math.min(m.xp, m.xf)} x2={Math.max(m.xp, m.xf)} y1={y} y2={y} />
      )}
      {m.xp !== null && (m.xpCut
        ? <path className="ms-cut is-promise" data-cut="promise" d={arrow(m.xp, y, rp, edge(m.xp))} />
        : <path className="ms-promise" d={diamond(m.xp, y, rp)} />)}
      {m.xfCut
        ? <path className="ms-cut is-forecast" data-cut="forecast" d={arrow(m.xf, y, rf, edge(m.xf))} />
        : <path className="ms-forecast" d={diamond(m.xf, y, rf)} />}
    </>
  );
}

interface PickProps { focus: string | null; onPick?(id: string): void }

/** 표식 하나(data-ms · data-status · title). 끝난 줄은 옅게, focus 가 있으면 그 줄만 또렷하게. */
function MarkG({ m, focus, onPick, children }: PickProps & { m: Mark; children: ReactNode }) {
  const r = m.row;
  const opacity = focus ? (r.id === focus ? 1 : 0.28) : r.done ? 0.55 : 1;
  const key = (e: KeyboardEvent) => {
    if (e.key !== 'Enter' && e.key !== ' ') return;
    e.preventDefault();
    onPick?.(r.id);
  };
  const pick = onPick ? { role: 'button', tabIndex: 0, onClick: () => onPick(r.id), onKeyDown: key } : {};
  return (
    <g className={`ms-mark ms-${r.status}${onPick ? ' is-pickable' : ''}`} data-ms={r.id} data-status={r.status} opacity={opacity} {...pick}>
      <title>{`${r.name} · ${r.status_text}`}</title>
      {children}
    </g>
  );
}

const Focus = ({ x0, x1, y0, y1 }: { x0: number; x1: number; y0: number; y1: number }) => (
  <rect className="ms-focus" x={x0} y={y0} width={x1 - x0} height={y1 - y0} rx={8} />
);

/** 자리 없는 위험한 줄: 모양 글자만(이름은 title). */
const GlyphOnly = ({ m, y }: { m: Mark; y: number }) => (
  <text className="ms-glyph-only" x={m.xf} y={y} fontSize={SMALL_PX} textAnchor="middle">{m.row.glyph}</text>
);

/**
 * 바탕: 기준일 왼쪽 옅게 + 「지난 기간」(띠는 글 없음) · 월 눈금 · 기준일 세로선 + 「Data Date m/d」(기간 밖이면 없음). base = 축(또는 묶음 줄 끝)의 y.
 * 기준일 글은 세로선 오른쪽에 — 들어가지 않거나 avoid(그 높이에 그린 것의 가로 범위)에 닿고 왼쪽은 비었으면 왼쪽에. 왼쪽에 자리가 없어
 * 오른쪽에 쓰는데 닿으면 닿는 것 뒤로 민다.
 */
function Frame({ span, w, left, base, dataDate, lanes, avoid = [], band = false }: { span: Span; w: number; left: number; base: number; dataDate: string; lanes: boolean; avoid?: [number, number][]; band?: boolean }) {
  const x0 = left + PAD, x1 = w - PAD;
  const xt = xOf(span, w, dataDate, left);
  const past = Math.min(Math.max(xt, x0), x1) - x0;
  const today = dataDateLabel(dataDate);
  const lw = labelW(today, MONTH_PX);
  const clear = (a: number, b: number) => !avoid.some(([l, r]) => a < r && l < b);
  const fitsLeft = xt - 5 - lw >= 4 && clear(xt - 5 - lw, xt - 5);
  const right = xt + 5 + lw <= w - 4 && (clear(xt + 5, xt + 5 + lw) || !fitsLeft); // 왼쪽이면 「지난 기간」은 닿지 않을 때만
  // 고른 쪽에서도 닿으면 닿는 것 너머로 민다 — 오른쪽 글은 오른쪽으로, 왼쪽 글(오른쪽에 들 폭이 없을 때)은 왼쪽으로, 그 글자 상자에서
  // PUSH_GAP 더 떨어뜨려(덮지 않게 — 사진 r2 「3▲3」 · 검토 m-5, 붙어 「▲ Data Date」 로 읽히지 않게 — 사진 r3). 띠 안에 안 들면 글 없이 선만.
  let tx = right ? xt + 5 : xt - 5;
  if (right) for (const [l, r] of [...avoid].sort((a, b) => a[0] - b[0])) if (tx < r && l < tx + lw) tx = r + PUSH_GAP;
  if (!right) for (const [l, r] of [...avoid].sort((a, b) => b[1] - a[1])) if (tx - lw < r && l < tx) tx = l - PUSH_GAP;
  const labelOn = right ? tx + lw <= w - 4 : tx - lw >= 4;
  return (
    <g className="ms-frame">
      {past > 0 && <rect className="ms-past" x={x0} y={0} width={past} height={base} />}
      {!band && past >= labelW('지난 기간', SMALL_PX) + 12 && (right || x0 + 12 + labelW('지난 기간', SMALL_PX) <= xt - 5 - lw) && <text className="ms-past-label" x={x0 + 6} y={14} fontSize={SMALL_PX}>지난 기간</text>}
      {monthTicks(span).map((t) => {
        const x = xOf(span, w, t.date, left);
        return (
          <g key={t.date}>
            {lanes ? <line className="ms-grid" x1={x} x2={x} y1={0} y2={base + 2} /> : <line className="ms-tick" x1={x} x2={x} y1={base - 5} y2={base + 5} />}
            <text className="ms-month" x={x + 3} y={base + (lanes ? 18 : 20)} fontSize={MONTH_PX}>{t.label}</text>
          </g>
        );
      })}
      {!lanes && <line className="ms-axis" x1={x0} x2={x1} y1={base} y2={base} />}
      {xt >= x0 && xt <= x1 && (
        <>
          <line className="ms-today" x1={xt} x2={xt} y1={0} y2={base + 8} />
          {labelOn && <text className="ms-today-label" x={tx} y={14} fontSize={MONTH_PX} textAnchor={right ? 'start' : 'end'}>{today}</text>}
        </>
      )}
    </g>
  );
}

/** 한 줄 차트의 표식: 이름표가 있으면 그 단에(예측에서 축까지 가는 점선), 없으면 축 위에(위험한 줄은 모양 글자). */
function OneMark({ m, y, axisY, w, focus, onPick }: PickProps & { m: Mark; y: number; axisY: number; w: number }) {
  const labelled = m.tier !== null;
  return (
    <MarkG m={m} focus={focus} onPick={onPick}>
      {labelled && !m.xfCut && (
        <>
          <line className="ms-drop" x1={m.xf} x2={m.xf} y1={y + 7} y2={axisY} />
          <circle className="ms-foot" cx={m.xf} cy={axisY} r={3} />
        </>
      )}
      <Diamonds m={m} y={y} w={w} big />
      {labelled && (
        <g className="ms-label">
          <text className="ms-name" x={m.tx} y={y - 2} fontSize={NAME_PX} textAnchor={anchor(m)}>{fit(nameText(m.row), NAME_PX, room(m))}</text>
          <text className="ms-sub" x={m.tx} y={y + 13} fontSize={SUB_PX} textAnchor={anchor(m)}>{fit(m.sub, SUB_PX, room(m))}</text>
        </g>
      )}
      {!labelled && m.glyphOnly && <GlyphOnly m={m} y={axisY - 12} />}
      {focus === m.row.id && (labelled
        ? <Focus x0={m.L - 4} x1={m.R + 4} y0={y - 20} y1={y + 20} />
        : <Focus x0={Math.min(m.xp ?? m.xf, m.xf) - 12} x1={Math.max(m.xp ?? m.xf, m.xf) + 12} y0={y - 12} y1={y + 12} />)}
    </MarkG>
  );
}


/** 묶음 이름 뒤 「{n}개」 「▲{late}」 「◐{tight}」 글의 폭(어림). */
const tailW = (g: MilestoneGroup) =>
  [`${g.total}개`, g.late ? `▲${g.late}` : '', g.tight ? `◐${g.tight}` : ''].filter(Boolean).reduce((s, t) => s + labelW(t, LANE_PX) + 4, 0);

/** 첫 묶음 줄이 그림 맨 위(기준일 글 높이)에 그리는 것의 가로 범위: 묶음 이름 · ◇◆ · 줄 위 이름표. */
function firstLaneSpans(lane: GroupLane | undefined): [number, number][] {
  if (!lane) return [];
  const name: [number, number] = [0, 4 + labelW(lane.group.name, NAME_PX) + tailW(lane.group)];
  return [name, ...lane.marks.flatMap((m): [number, number][] => [
    [Math.min(m.xp ?? m.xf, m.xf) - 8, Math.max(m.xp ?? m.xf, m.xf) + 8],
    ...(m.tier !== null && !m.below ? [[m.L, m.R] as [number, number]] : []),
  ])];
}

/** 왼쪽 칸: 묶음 이름 + 「{n}개」 + 「▲{late}」「◐{tight}」(서버 수). */
function GroupName({ g, y }: { g: MilestoneGroup; y: number }) {
  return (
    <text className="ms-group" x={4} y={y + 4}>
      <tspan className="ms-group-name" fontSize={NAME_PX}>{fit(g.name, NAME_PX, GROUP_NAME_W - PAD - tailW(g))}</tspan>
      <tspan className="ms-count" fontSize={LANE_PX} dx={4}>{g.total}개</tspan>
      {g.late > 0 && <tspan className="ms-count ms-late" fontSize={LANE_PX} dx={4}>▲{g.late}</tspan>}
      {g.tight > 0 && <tspan className="ms-count ms-tight" fontSize={LANE_PX} dx={4}>◐{g.tight}</tspan>}
    </text>
  );
}

/** 묶음 한 줄: 줄 · 이름 칸 · 표식(이름표는 위험한 줄만, 자리가 없으면 모양 글자만, 나머지는 표식만). */
function Lane({ lane, w, focus, onPick }: PickProps & { lane: GroupLane; w: number }) {
  const { group, y } = lane;
  return (
    <g className="ms-lane" data-group={group.code}>
      <line className="ms-lane-line" x1={GROUP_NAME_W + PAD} x2={w - PAD} y1={y} y2={y} />
      <GroupName g={group} y={y} />
      {lane.marks.map((m) => {
        const ly = laneLabelY(y, m.below, m.tier ?? 0);
        return (
          <MarkG key={m.row.id} m={m} focus={focus} onPick={onPick}>
            <Diamonds m={m} y={y} w={w} big={false} />
            {m.tier !== null && (
              <text className="ms-name" x={m.tx} y={ly} fontSize={LANE_PX} textAnchor={anchor(m)}>{fit(nameText(m.row), LANE_PX, room(m))}</text>
            )}
            {m.tier === null && m.glyphOnly && <GlyphOnly m={m} y={y - 9} />}
            {focus === m.row.id && (
              <Focus x0={m.L - 4} x1={m.R + 4} y0={Math.min(y - 10, ly - LANE_PX - 2)} y1={Math.max(y + 10, ly + 4)} />
            )}
          </MarkG>
        );
      })}
    </g>
  );
}

export interface FlowSvgProps {
  data: MilestonesData;
  rows: MilestoneRow[];
  mode: 'all' | 'next3';
  width: number;
  /** 한 줄 차트의 그림 높이(PDF). 축은 height − 28 — 단 간격은 layoutOne 이 그 축에 맞춘다. 없으면 FLOW_H. */
  height?: number;
  /** 많을 때 묶음 한 줄의 높이(PDF). layoutGroups 의 인자로 넘기고, 그림 높이는 그 함수가 돌려준 값. 없으면 GROUP_ROW. */
  laneH?: number;
  focus?: string | null;
  onPick?(id: string): void;
  /** 좁은 꼴의 띠: data.many 여도 한 줄 · 높이 BAND_H · 이름표 없음(위험한 줄은 모양 글자) · 「지난 기간」 글 없음. */
  band?: boolean;
}

/** 띠: layoutOne 의 이름표 단 0 — 표식은 모두 축 위, 기준일 글은 모양 글자를 비켜 쓴다. 그리기는 한 줄 차트의 OneMark 그대로. */
function Band({ data, rows, span, width, focus, onPick }: PickProps & { data: MilestonesData; rows: MilestoneRow[]; span: Span; width: number }) {
  const axisY = BAND_H - FOOT;
  const { marks } = layoutOne(rows, span, width, axisY, 0);
  const glyphs = marks.filter((m) => m.glyphOnly).map((m): [number, number] => [m.xf - 8, m.xf + 8]);
  return (
    <svg className="ms-svg is-band" width={width} height={BAND_H} aria-label={CHART.name}>
      <Frame span={span} w={width} left={0} base={axisY} dataDate={data.data_date} lanes={false} avoid={glyphs} band />
      {marks.map((m) => <OneMark key={m.row.id} m={m} y={axisY} axisY={axisY} w={width} focus={focus} onPick={onPick} />)}
    </svg>
  );
}

/** 차트 그림: 띠(band), data.many 면 묶음마다 한 줄(layoutGroups), 아니면 한 줄(layoutOne). */
export function FlowSvg({ data, rows, mode, width, height, laneH = GROUP_ROW, focus = null, onPick, band = false }: FlowSvgProps): ReactNode {
  const span = flowSpan(data, mode);
  if (band) return <Band data={data} rows={rows} span={span} width={width} focus={focus} onPick={onPick} />;
  if (data.many) {
    const { lanes, height: h, dividers } = layoutGroups(data, rows, span, width, laneH);
    return (
      <svg className="ms-svg is-lanes" width={width} height={h} aria-label={CHART.lanes}>
        <Frame span={span} w={width} left={GROUP_NAME_W} base={h - FOOT} dataDate={data.data_date} lanes avoid={firstLaneSpans(lanes[0])} />
        {dividers.map((y) => <line key={y} className="ms-grid ms-lane-divider" x1={0} x2={width - PAD} y1={y} y2={y} />)}
        {lanes.map((l) => <Lane key={l.group.code} lane={l} w={width} focus={focus} onPick={onPick} />)}
      </svg>
    );
  }
  const axisY = height === undefined ? AXIS_Y : height - FOOT;
  const { marks, tierGap } = layoutOne(rows, span, width, axisY);
  return (
    <svg className="ms-svg" width={width} height={axisY + FOOT} aria-label={CHART.name}>
      <Frame span={span} w={width} left={0} base={axisY} dataDate={data.data_date} lanes={false} />
      {marks.map((m) => (
        <OneMark key={m.row.id} m={m} y={m.tier === null ? axisY : TOP + m.tier * tierGap} axisY={axisY} w={width} focus={focus} onPick={onPick} />
      ))}
    </svg>
  );
}

/**
 * 범례(LEGEND): ◇ 기한(없으면 Plan — Plan 줄도 ◇ 로 그린다) · ◆ 예측(완료는 실적) · 빨간 실선 = 기한 초과 · 초록 점선 = 기한까지 여유. 모양과 글이 함께.
 * short(다 · 라 꼴): 같은 모양 글자의 한 줄 LEGEND_SHORT, 마우스 풀이는 범례 넷 그대로.
 */
export function Legend({ short = false }: { short?: boolean }): ReactNode {
  if (short) {
    return (
      <span className="ms-legend is-short" title={LEGEND_TIP}>
        {LEGEND_SHORT}
      </span>
    );
  }
  return (
    <span className="ms-legend">
      <span className="ms-legend-item"><svg width={16} height={16} aria-hidden="true"><path className="ms-promise" d={diamond(8, 8, 7)} /></svg>{LEGEND[0]}</span>
      <span className="ms-legend-item"><svg width={14} height={14} aria-hidden="true"><path className="ms-forecast" d={diamond(7, 7, 6)} /></svg>{LEGEND[1]}</span>
      <span className="ms-legend-item"><svg width={26} height={8} aria-hidden="true"><line className="ms-link ms-late" x1={0} x2={26} y1={4} y2={4} /></svg>{LEGEND[2]}</span>
      {/* 여유 선은 차트에서 기한 내(ms-ok) · 여유 부족(ms-tight) 두 색 — 견본도 같은 토큰 둘(사진 r2) */}
      <span className="ms-legend-item"><svg width={26} height={8} aria-hidden="true"><line className="ms-link ms-ok" x1={0} x2={12} y1={4} y2={4} /><line className="ms-link ms-tight" x1={14} x2={26} y1={4} y2={4} /></svg>{LEGEND[3]}</span>
    </span>
  );
}
