// 「마일스톤」 화면(ScheduleFrame 의 children): 머리 → 한 문장 띠 → 차트 카드 → 표 카드(위에서 아래로, 시안 2).
// 모든 값은 마일스톤 읽기 API 한 응답(서버 계산)이다 — 화면은 다시 세지 않는다. 일정 버전이나 지연 기록(delaysToken)이
// 바뀌면 다시 읽는다. 미리 보기 중에도 저장된 일정을 보인다(자료가 서버 계산이라 — 공정률 창과 같다).
import { useEffect, useLayoutEffect, useRef, useState, type RefObject } from 'react';
import { useCurrentSchedule } from '../../os/currentSchedule';
import { useSchedulePreview } from '../../os/schedulePreview';
import { ApiError } from '../../shared/api';
import { openExport, PREVIEW_NO_EXPORT } from '../../shared/export/open';
import { flowSpan, type Span } from '../../shared/milestones/flow';
import { FlowSvg, Legend } from '../../shared/milestones/FlowSvg';
import { BAND_HINT, CHART, chartTitle, DEADLINE_NOTE, TITLE } from '../../shared/milestones/format';
import { getMilestones, type MilestonesData } from '../../shared/milestones/milestonesApi';
import { dot } from '../../shared/schedule/format';
import { useSchedule, useScheduleStore } from '../../shared/schedule/scope';
import Button from '../../shared/ui/Button';
import MilestoneTable from './MilestoneTable';
import { chartOf, PANEL_COLS, panelOf, shapeOf, type Shape } from './shape';
import { scrollRowIntoBox } from './tableScroll';
import WhyPanel from './WhyPanel';
import { initialTable, reopenRisky, scopedGroups, visibleRows, type TableState } from './tableState';
import './milestones-tab.css';

/** 다~마 꼴: 한 문장은 말줄임 대신 줄을 바꾼다(전체 글은 title). */
const WRAP: readonly Shape[] = ['c', 'd', 'e'];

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

/**
 * 차트 그림 칸 · 표 자리의 안쪽 폭(창 크기를 바꾸면 다시). ResizeObserver 가 없으면(시험 환경) 처음 값. 그리기 전에(layout effect)
 * 재어 첫 화면부터 맞는 꼴이다 — 좁은 자리에 넓은 꼴이 한 번 그려졌다 바뀌지 않게. 폭 0(숨은 창)은 200 으로 — 다시 보이면 고친다.
 */
function useWidth(fallback: number) {
  const ref = useRef<HTMLDivElement>(null);
  const [width, setWidth] = useState(fallback);
  useLayoutEffect(() => {
    const el = ref.current;
    if (!el || typeof ResizeObserver === 'undefined') return;
    const measure = () => setWidth(Math.max(Math.floor(el.clientWidth), 200));
    measure();
    const ro = new ResizeObserver(measure);
    ro.observe(el);
    return () => ro.disconnect();
  }, []);
  return { ref, width };
}

/**
 * 창 머리: 마일스톤 추적 · 마일스톤 수 · 일정 버전 · 기한 설명 한 줄(PDF 상태 범례와 같은 글, 좁으면 말줄임). 기준일은 일정 틀 띠(Data Date)에 있어 쓰지 않는다 — 서버가 오늘로 가정한
 * 때만 그 알림(fix round 1 판정). 오른쪽 끝 [내보내기…]: 대상 「마일스톤」 · 인쇄용 PDF 로(③ 미리보기에서 열림) — 미리 보기 중에는 꺼짐.
 */
function Head({ data, scheduleId, previewing }: { data: MilestonesData | null; scheduleId: number; previewing: boolean }) {
  return (
    <div role="group" aria-label="마일스톤 도구" className="ms-head">
      <span className="ms-head-title">{TITLE}</span>
      {data && (
        <>
          <span className="ms-head-n">{`마일스톤 ${data.counts.all}개`}</span>
          {data.data_date_assumed && (
            <span className="ms-assumed" title="일정에 Data Date 가 없어 오늘 날짜로 계산했습니다">{`오늘로 가정 ${dot(data.data_date)}`}</span>
          )}
          <span className="ms-head-ver">{`일정 v${data.version}`}</span>
          <span className="ms-head-note" title={DEADLINE_NOTE}>{DEADLINE_NOTE}</span>
        </>
      )}
      <span className="ms-gap" />
      <Button
        disabled={previewing}
        title={previewing ? PREVIEW_NO_EXPORT : undefined}
        onClick={() => openExport({ scheduleId, target: 'milestones', format: 'pdf', from: '마일스톤' })}
      >
        내보내기…
      </Button>
    </div>
  );
}

/**
 * 한 문장 띠: 서버 headline + detail(가 · 나 한 줄 말줄임, 다~마 줄바꿈 — title 에 전체) + 범례(가 · 나 넷 · 다 · 라 짧은 꼴 · 마 없음).
 * 판이 띠를 접을 때(legend false)는 범례도 접는다. tone 이 색(late 는 detail 만 빨강).
 */
function Sentence({ data, shape, legend }: { data: MilestonesData; shape: Shape; legend: boolean }) {
  const { headline, detail, tone } = data.summary;
  const chart = chartOf(shape);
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
  /** 다 · 라 꼴의 띠: 제목 「마일스톤 차트」 + 「◆를 누르면 지연 분석」, 기간 전환 없이 전체 기간. */
  band: boolean;
  /** 기간(가 · 나) — 본문이 지녀 띠로 바뀌거나 판이 접었다 펴도 그대로. */
  mode: Mode;
  onMode: (m: Mode) => void;
}

/** 차트 카드: 제목 · 기간 전환 · FlowSvg(폭은 카드 안쪽 폭, 높이는 그림이 정한다). */
function FlowCard({ data, rows, focus, onPick, band, mode, onMode }: FlowCardProps) {
  const { ref, width } = useWidth(1500);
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
 * 읽은 뒤의 본문: 한 문장 띠 → 차트(가 · 나) · 띠(다 · 라) · 없음(마) → 표. 마일스톤이 없으면 그 한 문장만. 표 자리(.ms-split)의
 * 폭으로 꼴(shape.ts)과 판의 방식을 고른다 — FHD 기본 창(1,600)은 가 꼴 · split. 판이 열려도 그 자리의 폭은 그대로라 꼴은 바뀌지 않는다.
 * 판: split 표 7칸(R-19) · side 표 300px = 마 꼴 2칸 · replace 판이 표 자리를 대신. 다 꼴의 side 와 replace 는 띠와 범례를 접는다.
 */
function Body({ data, scheduleId }: { data: MilestonesData; scheduleId: number }) {
  const [table, setTable] = useState<TableState>(() => initialTable(data));
  const [selected, setSelected] = useState<string | null>(null);
  const [seen, setSeen] = useState(data);
  const [mode, setMode] = useState<Mode>('all');
  const { ref: splitRef, width } = useWidth(1500);
  const shape = shapeOf(width);
  const place = panelOf(width);
  const chart = chartOf(shape);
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
  if (data.summary.basis === 'none') {
    return (
      <p role="status" className="ms-none">
        {data.summary.headline}
      </p>
    );
  }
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
      <Sentence data={data} shape={shape} legend={!folded} />
      <div className="ms-cards">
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

export default function MilestonesTab() {
  const scheduleId = useScheduleStore().getState().scheduleId;
  const version = useSchedule((s) => s.view?.version);
  const delaysToken = useCurrentSchedule((s) => s.delaysToken);
  const previewing = useSchedulePreview((s) => !!s.previews[scheduleId]);
  const { data, error } = useMilestones(scheduleId, version, delaysToken);
  return (
    <div className="ms-tab">
      <Head data={data} scheduleId={scheduleId} previewing={previewing} />
      {previewing && (
        <p role="note" className="ms-preview">
          미리 보기 중입니다 — 이 창은 저장된 일정을 보입니다
        </p>
      )}
      {error ? (
        <p className="ms-empty" role="alert">
          {error}
        </p>
      ) : data ? (
        // 마일스톤이 없다가 생기면 새로 그린다 — 표 자리의 폭을 그때부터 잰다(useWidth 는 처음 붙은 요소를 지켜본다).
        <Body key={data.summary.basis === 'none' ? 'none' : 'rows'} data={data} scheduleId={scheduleId} />
      ) : (
        <p className="ms-empty">마일스톤을 읽는 중…</p>
      )}
    </div>
  );
}
