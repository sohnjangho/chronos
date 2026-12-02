// 공정률 보드의 「마일스톤 추적」 위젯(옛 마일스톤 창의 본문을 옮겨 왔다 — 마일스톤 위젯 Task 7): 카드 머리 → 한 문장 띠 → 차트 카드 → 표 카드.
// 모든 값은 마일스톤 읽기 API 한 응답(서버 계산)이다 — 화면은 다시 세지 않는다. 위젯이 스스로 읽는다: 일정 버전이나 지연 기록
// (delaysToken)이 바뀔 때만(공정률의 단위 · 가중치와 상관없다). 그려지지 않으면(숨김 · 현장 모바일 점검 보기) 읽지 않는다.
// 미리 보기 중에도 저장된 일정을 보인다. 읽기 전용 — 저장 · 내보내기는 사용자의 [내보내기…] 단추로만.
// 높이(설계 5-3): 「전체」가 아니면 440px(차트는 띠 · 몸통은 스크롤하지 않고 표 몸통만 — R-24), 「전체」면 보드의 보이는 높이를 채우고(최소 560) 표 몸통이 240 아래로
// 줄면 카드가 그만큼 커진다 — 그래서 「전체」는 높이가 아니라 바닥값(min-height)이다. 마일스톤이 없으면 높이를 주지 않는 낮은 카드.
import { useEffect, useRef, useState, type CSSProperties, type RefObject } from 'react';
import { useCurrentSchedule } from '../../../os/currentSchedule';
import { useSchedulePreview } from '../../../os/schedulePreview';
import { ApiError } from '../../../shared/api';
import { openExport, PREVIEW_NO_EXPORT } from '../../../shared/export/open';
import { flowSpan, type Span } from '../../../shared/milestones/flow';
import { FlowSvg, Legend } from '../../../shared/milestones/FlowSvg';
import { BAND_HINT, CHART, chartTitle, DEADLINE_NOTE, TITLE } from '../../../shared/milestones/format';
import { getMilestones, type MilestonesData } from '../../../shared/milestones/milestonesApi';
import { useSchedule } from '../../../shared/schedule/scope';
import Button from '../../../shared/ui/Button';
import { useWidth } from '../useWidth';
import type { WidgetSpan } from '../widgetLayout';
import MilestoneTable from './MilestoneTable';
import { chartOf, PANEL_COLS, panelOf, shapeOf, type ChartMode, type Shape } from './shape';
import { pinBody, scrollRowIntoBox } from './tableScroll';
import WhyPanel from './WhyPanel';
import { initialTable, reopenRisky, scopedGroups, visibleRows, type TableState } from './tableState';
import './milestone-widget.css';

/** 다~마 꼴: 한 문장은 머리 한 줄 + detail 두 줄까지(전체 글은 title). */
const WRAP: readonly Shape[] = ['c', 'd', 'e'];
/** 「전체」가 아닌 너비의 높이 · 「전체」의 최소 높이 · 보드(.pg-scroll)의 위아래 여백(설계 5-3). */
const HEIGHT = 440;
const FULL_MIN = 560;
const BOARD_PAD = 24;
const PREVIEW = '미리 보기 중입니다 — 이 위젯은 저장된 일정을 보입니다';

/** 카드 크기: 고른 너비가 「전체」(span 12)면 보드를 채우는 바닥값, 그 밖은 440 고정(그려진 폭과 상관없다 — R-25). */
const sizeOf = (span: WidgetSpan, boardHeight: number): CSSProperties =>
  span === 12 ? { minHeight: Math.max(FULL_MIN, boardHeight - BOARD_PAD) } : { height: HEIGHT };

function useMilestones(id: number, version: number | undefined, delaysToken: number) {
  const [state, setState] = useState<{ data: MilestonesData | null; error: string | null }>({ data: null, error: null });
  useEffect(() => {
    let live = true;
    getMilestones(id).then(
      (data) => live && setState({ data, error: null }),
      (e: unknown) => live && setState({ data: null, error: e instanceof ApiError ? e.message : '마일스톤을 읽을 수 없습니다.' }),
    );
    return () => {
      live = false;
    };
  }, [id, version, delaysToken]);
  return state;
}

interface HeadProps {
  data: MilestonesData | null;
  scheduleId: number;
  previewing: boolean;
  /** 가 꼴만: 기한 설명 한 줄. */
  note?: boolean;
}

/**
 * 카드 머리: 마일스톤 추적 · 마일스톤 수 · 일정 버전 · (가 꼴만) 기한 설명 한 줄(PDF 상태 범례와 같은 글). 「오늘로 가정」 알림은 두지
 * 않는다 — 공정률 도구줄이 같은 날을 같은 글로 보인다(설계 5-6). 오른쪽 끝 [내보내기…]: 대상 「마일스톤」 · 인쇄용 PDF 로(③ 미리보기에서
 * 열림) — 미리 보기 중에는 꺼짐. 자리가 모자라면 머리가 줄을 바꾸어 단추가 남는다. 마일스톤이 없으면 수 · 단추 없이 「일정 v2」만.
 */
function Head({ data, scheduleId, previewing, note = false }: HeadProps) {
  const none = data?.summary.basis === 'none';
  // R-26: [내보내기…] 는 자료가 있을 때만(읽는 중 · 오류 · 마일스톤 없음에는 없다).
  const exportable = data !== null && !none;
  return (
    <div role="group" aria-label="마일스톤 도구" className="ms-head">
      <span className="ms-head-title">{TITLE}</span>
      {data && !none && <span className="ms-head-n">{`마일스톤 ${data.counts.all}개`}</span>}
      {data && <span className="ms-head-ver">{`일정 v${data.version}`}</span>}
      {note && (
        <span className="ms-head-note" title={DEADLINE_NOTE}>
          {DEADLINE_NOTE}
        </span>
      )}
      <span className="ms-gap" />
      {exportable && (
        <Button
          disabled={previewing}
          title={previewing ? PREVIEW_NO_EXPORT : undefined}
          onClick={() => openExport({ scheduleId, target: 'milestones', format: 'pdf', from: '공정률' })}
        >
          내보내기…
        </Button>
      )}
    </div>
  );
}

/** 미리 보기 중(변경 제안을 보는 중): 머리 아래 한 줄. */
const PreviewNote = ({ on }: { on: boolean }) =>
  on ? (
    <p role="note" className="ms-preview">
      {PREVIEW}
    </p>
  ) : null;

/**
 * 한 문장 띠: 서버 headline + detail(가 · 나 한 줄 말줄임, 다~마 줄바꿈 — title 에 전체) + 범례(이름표 차트 넷 · 띠 짧은 꼴 · 차트 없음이면 없음).
 * 판이 띠를 접을 때(legend false)는 범례도 접는다. tone 이 색(late 는 detail 만 빨강).
 */
function Sentence({ data, shape, chart, legend }: { data: MilestonesData; shape: Shape; chart: ChartMode; legend: boolean }) {
  const { headline, detail, tone } = data.summary;
  return (
    <div role="status" className={`ms-sum is-${tone}${WRAP.includes(shape) ? ' is-wrap' : ''}`}>
      <span className="ms-sum-head" title={headline}>
        {headline}
      </span>
      {detail && (
        <span className="ms-sum-detail" title={detail}>
          {detail}
        </span>
      )}
      <span className="ms-gap" />
      {legend && chart !== 'none' && <Legend short={chart === 'band'} />}
    </div>
  );
}

/** 2027-03-01 ~ 2027-04-30 → 「2027년 3월 ~ 4월」(해가 바뀌면 끝에도 해). */
function periodText(span: Span): string {
  const [y0, m0] = span.start.split('-').map(Number);
  const [y1, m1] = span.end.split('-').map(Number);
  return `${y0}년 ${m0}월 ~ ${y1 !== y0 ? `${y1}년 ` : ''}${m1}월`;
}

const MODES = [['all', '전체 기간'], ['next3', '앞으로 3달']] as const;
type Mode = (typeof MODES)[number][0];

interface FlowCardProps {
  data: MilestonesData;
  rows: MilestonesData['rows'];
  focus: string | null;
  onPick: (id: string) => void;
  /** 띠(chartOf — 「전체」의 다 · 라, 440 카드의 가 · 나): 제목 「마일스톤 차트」 + 「◆를 누르면 지연 분석」, 기간 전환 없이 전체 기간. */
  band: boolean;
  /** 기간(가 · 나) — 본문이 지녀 띠로 바뀌거나 판이 접었다 펴도 그대로. */
  mode: Mode;
  onMode: (m: Mode) => void;
}

/** 차트 카드: 제목 · 기간 전환 · FlowSvg(폭은 카드 안쪽 폭, 높이는 그림이 정한다). */
function FlowCard({ data, rows, focus, onPick, band, mode, onMode }: FlowCardProps) {
  const { ref, width } = useWidth<HTMLDivElement>(1500);
  const title = band ? CHART.name : chartTitle(data.many, data.counts.all, periodText(flowSpan(data, mode)));
  return (
    <section className={`ms-card ms-flow-card${band ? ' is-band' : ''}`}>
      <div className="ms-card-head">
        <h3 className="ms-card-title">{title}</h3>
        {band && <span className="ms-band-hint">{BAND_HINT}</span>}
        <span className="ms-gap" />
        {!band && (
          <div role="group" aria-label={CHART.period} className="ms-seg">
            {MODES.map(([m, label]) => (
              <button key={m} type="button" aria-pressed={mode === m} onClick={() => onMode(m)}>
                {label}
              </button>
            ))}
          </div>
        )}
      </div>
      <div ref={ref} className="ms-flow-box">
        <FlowSvg data={data} rows={rows} mode={band ? 'all' : mode} width={width} focus={focus} onPick={onPick} band={band} />
      </div>
    </section>
  );
}

/**
 * 판의 초점: 열리면(또는 판이 표 자리와 표 옆 사이를 옮겨 다시 그려져 초점을 잃으면) 판으로. 닫기(× · Escape)로 닫으면 back 에 둔
 * 줄로 — 그 줄이 표에 다시 그려진 뒤에. 줄을 다시 눌러 닫거나 거르기로 빠진 때는 초점을 옮기지 않는다.
 */
function usePanelFocus(open: boolean, replaced: boolean, splitRef: RefObject<HTMLDivElement | null>) {
  const panelRef = useRef<HTMLElement>(null);
  const back = useRef<string | null>(null);
  const was = useRef(open);
  useEffect(() => {
    // preventScroll: 바깥 상자(창 · Task 7 뒤 보드)가 따라 움직이지 않게(M-1). 돌아온 줄은 표 몸통 상자만 옮겨 보이게 한다.
    if (open && (!was.current || document.activeElement === document.body)) panelRef.current?.focus({ preventScroll: true });
    if (!open && back.current !== null) {
      const id = back.current;
      back.current = null;
      const row = [...(splitRef.current?.querySelectorAll<HTMLElement>('tr[data-row]') ?? [])].find((r) => r.dataset.row === id);
      const box = row?.closest<HTMLElement>('.ms-table-box');
      if (row && box) scrollRowIntoBox(box, row, box.querySelector('thead')?.offsetHeight ?? 0);
      row?.focus({ preventScroll: true });
    }
    was.current = open;
  }, [open, replaced, splitRef]);
  return { panelRef, back };
}

/**
 * 마일스톤이 있을 때의 본문: 머리 → 한 문장 띠 → 차트 · 띠 · 없음(chartOf: 꼴과 「전체」인가) → 표. 꼴(shape.ts)과 판의 방식은 표 자리
 * (.ms-split)의 폭으로 — 판이 열려도 그 폭은 그대로라 꼴은 바뀌지 않는다. 판: split 표 7칸(R-19) · side 표 300px = 마 꼴 2칸 · replace 판이
 * 표 자리를 대신. 이름표 차트가 아니면(띠) side · replace 에서 띠와 범례를 접는다. 440 카드는 몸통을 붙들어 둔다(pinBody).
 */
function Body({ data, scheduleId, previewing, full }: { data: MilestonesData; scheduleId: number; previewing: boolean; full: boolean }) {
  const [table, setTable] = useState<TableState>(() => initialTable(data));
  const [selected, setSelected] = useState<string | null>(null);
  const [seen, setSeen] = useState(data);
  const [mode, setMode] = useState<Mode>('all');
  const { ref: splitRef, width } = useWidth<HTMLDivElement>(1500);
  const shape = shapeOf(width);
  const place = panelOf(width);
  const chart = chartOf(shape, full);
  if (seen !== data) {
    // 다시 읽음: 새로 위험해진 묶음은 펼친다(손으로 접은 것은 그대로).
    setSeen(data);
    setTable(reopenRisky(seen, data, table));
  }
  const rows = visibleRows(data, table);
  // 고른 줄이 거르기·찾기·범위로 빠지면 고름을 푼다(차트가 통째로 흐려지지 않게, 지연 분석 판이 표에 없는 줄을 띄우지 않게).
  if (selected !== null && !rows.some((r) => r.id === selected)) setSelected(null);
  const picked = selected === null ? null : rows.find((r) => r.id === selected) ?? null;
  const focus = usePanelFocus(picked !== null, place === 'replace', splitRef);
  const bodyRef = useRef<HTMLDivElement>(null);
  useEffect(() => (bodyRef.current && !full ? pinBody(bodyRef.current) : undefined), [full]);
  const pick = (id: string) => setSelected((s) => (s === id ? null : id));
  // 흐름에서 고른 줄의 묶음이 표에서 접혀 있으면 펼친다 — 고른 줄이 표에 보이게(최종 검토 F-I2).
  const pickInFlow = (id: string) => {
    const group = data.rows.find((r) => r.id === id)?.group;
    if (data.many && selected !== id && group !== undefined && !table.open.includes(group)) setTable({ ...table, open: [...table.open, group] });
    pick(id);
  };
  const close = () => {
    focus.back.current = selected;
    setSelected(null);
  };
  // 흐름의 묶음 이름 칸도 지금 범위의 수(표 묶음 머리와 같다).
  const flowData = table.promisedOnly ? { ...data, groups: scopedGroups(data, table) } : data;
  const folded = picked !== null && (place === 'replace' || chart !== 'full');
  const why = picked && (
    <WhyPanel ref={focus.panelRef} row={picked} scheduleId={scheduleId} dataDate={data.data_date} onClose={close} back={place === 'replace'} />
  );
  return (
    <>
      <Head data={data} scheduleId={scheduleId} previewing={previewing} note={shape === 'a'} />
      <PreviewNote on={previewing} />
      <Sentence data={data} shape={shape} chart={chart} legend={!folded} />
      <div ref={bodyRef} className="ms-cards">
        {chart !== 'none' && !folded && (
          <FlowCard data={flowData} rows={rows} focus={selected} onPick={pickInFlow} band={chart === 'band'} mode={mode} onMode={setMode} />
        )}
        <div ref={splitRef} className={`ms-split${picked ? ` has-panel is-${place}` : ''}`}>
          <MilestoneTable
            data={data}
            state={table}
            onState={setTable}
            selected={selected}
            onPick={pick}
            shape={picked && place === 'side' ? 'e' : shape}
            cols={picked && place !== 'replace' ? PANEL_COLS[place] : undefined}
            panel={place === 'replace' && why ? why : undefined}
          />
          {place !== 'replace' && why}
        </div>
      </div>
    </>
  );
}

/** 「마일스톤 추적」 위젯 카드(위젯 id milestone). 꼴은 잰 폭, 높이 · 차트는 고른 너비(span)로 — 「전체」만 바닥값 · 이름표 차트 · 표 바닥 240(is-full), 그 밖은 440 · 띠(R-24 · R-25). */
export default function MilestoneWidget({ scheduleId, span, boardHeight }: { scheduleId: number; span: WidgetSpan; boardHeight: number }) {
  const version = useSchedule((s) => s.view?.version);
  const delaysToken = useCurrentSchedule((s) => s.delaysToken);
  const previewing = useSchedulePreview((s) => !!s.previews[scheduleId]);
  const { data, error } = useMilestones(scheduleId, version, delaysToken);
  const none = !error && data?.summary.basis === 'none';
  const full = span === 12;
  return (
    <section aria-label={TITLE} className={`pg-card msw-card${full ? ' is-full' : ''}${none ? ' is-low' : ''}`} style={none ? undefined : sizeOf(span, boardHeight)}>
      {!error && data && !none ? (
        <Body data={data} scheduleId={scheduleId} previewing={previewing} full={full} />
      ) : (
        <>
          <Head data={error ? null : data} scheduleId={scheduleId} previewing={previewing} />
          <PreviewNote on={previewing} />
          {error ? (
            <p className="ms-empty" role="alert">
              {error}
            </p>
          ) : data ? (
            <p role="status" className="ms-none">
              {data.summary.headline}
            </p>
          ) : (
            <p className="ms-empty">마일스톤을 읽는 중…</p>
          )}
        </>
      )}
    </section>
  );
}
