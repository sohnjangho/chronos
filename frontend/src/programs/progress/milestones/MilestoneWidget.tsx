// 공정률 보드의 「마일스톤 추적」 위젯(옛 마일스톤 창의 본문을 옮겨 왔다 — 마일스톤 위젯 Task 7): 카드 머리 → 한 문장 띠 → 차트 카드 → 표 카드.
// 모든 값은 마일스톤 읽기 API 한 응답(서버 계산)이다 — 화면은 다시 세지 않는다. 위젯이 스스로 읽는다: 일정 버전이나 지연 기록
// (delaysToken)이 바뀔 때만(공정률의 단위 · 가중치와 상관없다). 그려지지 않으면(숨김 · 현장 모바일 점검 보기) 읽지 않는다.
// 미리 보기 중에도 저장된 일정을 보인다. 읽기 전용 — 저장 · 내보내기는 사용자의 [내보내기…] 단추로만.
// 높이(설계 5-3): 「전체」가 아니면 440px(차트는 띠 · 몸통은 스크롤하지 않고 표 몸통만 — R-24), 「전체」면 보드의 보이는 높이를 채우고(최소 560) 표 몸통이 240 아래로
// 줄면 카드가 그만큼 커진다 — 그래서 「전체」는 높이가 아니라 바닥값(min-height)이다. 읽는 중 · 오류 · 마일스톤 없음은 높이를 주지 않는
// 낮은 카드(R-36 — 실측 뒤): 오류에는 까닭 한 줄과 [다시 시도].
import { useEffect, useRef, useState, type CSSProperties, type RefObject } from 'react';
import { useCurrentSchedule } from '../../../os/currentSchedule';
import { useSchedulePreview } from '../../../os/schedulePreview';
import { ApiError } from '../../../shared/api';
import { TITLE } from '../../../shared/milestones/format';
import { getMilestones, type MilestonesData } from '../../../shared/milestones/milestonesApi';
import { useSchedule } from '../../../shared/schedule/scope';
import Button from '../../../shared/ui/Button';
import { useWidth } from '../useWidth';
import type { WidgetSpan } from '../widgetLayout';
import MilestoneTable from './MilestoneTable';
import { FlowCard, type Mode } from './FlowCard';
import { chartOf, PANEL_COLS, panelOf, shapeOf } from './shape';
import { pinBody, scrollRowIntoBox } from './tableScroll';
import WhyPanel from './WhyPanel';
import { initialTable, reopenRisky, scopedGroups, visibleRows, type TableState } from './tableState';
import { Head, PreviewNote, Sentence } from './WidgetHead';
import './milestone-widget.css';

/** 「전체」가 아닌 너비의 높이 · 「전체」의 최소 높이 · 보드(.pg-scroll)의 위아래 여백(설계 5-3). */
const HEIGHT = 440;
const FULL_MIN = 560;
const BOARD_PAD = 24;

/** 카드 크기: 고른 너비가 「전체」(span 12)면 보드를 채우는 바닥값, 그 밖은 440 고정(그려진 폭과 상관없다 — R-25). */
const sizeOf = (span: WidgetSpan, boardHeight: number): CSSProperties =>
  span === 12 ? { minHeight: Math.max(FULL_MIN, boardHeight - BOARD_PAD) } : { height: HEIGHT };

/**
 * 마일스톤 읽기. again 은 [다시 시도] — 같은 의존값으로 한 번 더 읽는다. 읽는 동안은 오류를 지워 「읽는 중…」을 보인다 — 같은 오류가
 * 다시 와도 누른 것이 보이고 알림이 다시 읽힌다(전체 검토 M-3).
 */
function useMilestones(id: number, version: number | undefined, delaysToken: number) {
  const [state, setState] = useState<{ data: MilestonesData | null; error: string | null }>({ data: null, error: null });
  const [tries, setTries] = useState(0);
  useEffect(() => {
    let live = true;
    getMilestones(id).then(
      (data) => live && setState({ data, error: null }),
      (e: unknown) => live && setState({ data: null, error: e instanceof ApiError ? e.message : '마일스톤을 읽을 수 없습니다.' }),
    );
    return () => {
      live = false;
    };
  }, [id, version, delaysToken, tries]);
  const again = () => {
    setState({ data: null, error: null });
    setTries((n) => n + 1);
  };
  return { ...state, again };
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
  // 440 카드: 띠는 한 줄(제목 줄 없음 · 범례는 띠 옆 — R-33), 판이 표 자리를 대신하면 한 문장 · 도구 줄을 감춘다(R-35).
  const inline = chart === 'band' && !full;
  const replacing = picked !== null && place === 'replace' && !full;
  const why = picked && (
    <WhyPanel ref={focus.panelRef} row={picked} scheduleId={scheduleId} dataDate={data.data_date} onClose={close} back={place === 'replace'} />
  );
  return (
    <>
      <Head data={data} scheduleId={scheduleId} previewing={previewing} note={shape === 'a'} />
      <PreviewNote on={previewing} />
      {!replacing && <Sentence data={data} shape={shape} chart={chart} legend={!folded && !inline} />}
      <div ref={bodyRef} className="ms-cards">
        {chart !== 'none' && !folded && (
          <FlowCard data={flowData} rows={rows} focus={selected} onPick={pickInFlow} band={chart === 'band'} inline={inline} mode={mode} onMode={setMode} />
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
            tools={!replacing}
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
  const { data, error, again } = useMilestones(scheduleId, version, delaysToken);
  const low = !!error || !data || data.summary.basis === 'none';
  const full = span === 12;
  return (
    <section aria-label={TITLE} className={`pg-card msw-card${full ? ' is-full' : ''}${low ? ' is-low' : ''}`} style={low ? undefined : sizeOf(span, boardHeight)}>
      {!low && data ? (
        <Body data={data} scheduleId={scheduleId} previewing={previewing} full={full} />
      ) : (
        <>
          <Head data={error ? null : data} scheduleId={scheduleId} previewing={previewing} />
          <PreviewNote on={previewing} />
          {error ? (
            <div className="ms-state">
              <p className="ms-state-text is-error" role="alert" title={error}>
                {error}
              </p>
              <Button onClick={again}>다시 시도</Button>
            </div>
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
