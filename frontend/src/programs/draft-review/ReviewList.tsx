import { useCallback, useEffect, useRef, useState, type MouseEvent, type RefObject } from 'react';
import { ROW_H } from '../../shared/gantt/Bars';
import { HEADER_H } from '../../shared/gantt/Header';
import Badge, { type Tone } from '../../shared/ui/Badge';
import PinPopover, { type PinTarget } from './PinPopover';
import type { Row } from './reviewApi';
import type { VisibleRow } from './rows';

/** "2027-01-04" → "27.1.4". */
export const shortDate = (iso: string | null) => (iso ? iso.replace(/^\d\d(\d\d)-0?(\d+)-0?(\d+)$/, '$1.$2.$3') : '—');

const POP_W = 280;
const POP_H = 165; // 날짜 고르개 높이(FHD 에서 잰 163px, 안내 글 두 줄)
const MILESTONE_NOTE = '시작·종료 마일스톤은 뺄 수 없습니다';
const LAST_TASK_NOTE = '작업을 모두 뺄 수는 없습니다';
const PROPOSED_NOTE = '위 제안 목록에서 끕니다';
const PROPOSED_PIN_NOTE = '제안으로 넣은 작업은 위 제안 목록에서 끕니다'; // 서버(agent/review.py)도 켠 제안 작업의 못 박기를 받지 않는다
const FOCUS_MS = 2000; // 「제안」 띠에서 줄을 눌러 간 작업 줄을 칠해 두는 동안

type Chip = { label: string; tone: Tone; title?: string };

/** 판독 칩의 title: 읽은 값(없는 값은 「없음」). */
function readTitle(read: NonNullable<Row['read']>) {
  const od = read.od === null ? '없음' : `${read.od}일`;
  const day = (iso: string | null) => (iso ? shortDate(iso) : '없음');
  return `판독한 값(사진·PDF 에서 읽었거나 눈금 머리글 기준) — 기간 ${od} · 시작 ${day(read.start)} · 종료 ${day(read.finish)}`;
}

/** LLM 해석 칩의 title: 해석한 칸마다 원본 칸 글과 해석한 값. */
function solvedTitle(read: NonNullable<Row['read']>, texts: Record<string, string>) {
  const value = { od: read.od === null ? '없음' : `${read.od}일`, start: shortDate(read.start), finish: shortDate(read.finish) };
  const parts = (['od', 'start', 'finish'] as const)
    .filter((k) => k in texts)
    .map((k) => `${{ od: '기간', start: '시작', finish: '종료' }[k]} '${texts[k]}' → ${value[k]}`);
  return `LLM 이 해석한 값 — 원본 칸: ${parts.join(' · ')}`;
}

/** 상태 칩(차례대로): 뺌 · 제안/판독(표 파일의 해석 칸은 LLM 해석) · 시작 고정 · 종료 고정 · 지킬 수 없음 · n일 밀림/당겨짐 · 크리티컬 · 요청한 작업. */
export function chipsOf(r: Row): Chip[] {
  if (r.removed) return [{ label: '뺌', tone: 'neutral' }];
  const out: Chip[] = [];
  if (r.proposed) out.push({ label: '제안', tone: 'info' });
  if (r.read?.interpreted) out.push({ label: 'LLM 해석', tone: 'warning', title: solvedTitle(r.read, r.read.interpreted) });
  else if (r.read) out.push({ label: '판독', tone: 'warning', title: readTitle(r.read) });
  if (r.start_pin !== null) out.push({ label: '시작 고정', tone: 'info' });
  if (r.finish_pin !== null) out.push({ label: '종료 고정', tone: 'info' });
  if (r.start_late !== null || r.finish_late !== null) out.push({ label: '지킬 수 없음', tone: 'danger' });
  if (r.shift > 0) out.push({ label: `${r.shift}일 밀림`, tone: 'warning' });
  if (r.shift < 0) out.push({ label: `${-r.shift}일 당겨짐`, tone: 'warning' });
  if (r.critical) out.push({ label: '크리티컬', tone: 'danger' });
  if (r.required) out.push({ label: '요청한 작업', tone: 'neutral' });
  return out;
}

/** 칩은 두 개까지 보이고 나머지는 「+n」(모두는 title 에). */
function Chips({ row }: { row: Row }) {
  const chips = chipsOf(row);
  const rest = chips.length - 2;
  return (
    <span className="dr-chips" title={chips.map((c) => c.label).join(' · ') || undefined}>
      {chips.slice(0, 2).map((c) =>
        c.title ? (
          <span key={c.label} className="dr-chip" title={c.title}>
            <Badge tone={c.tone}>{c.label}</Badge>
          </span>
        ) : (
          <Badge key={c.label} tone={c.tone} className="dr-chip">
            {c.label}
          </Badge>
        ),
      )}
      {rest > 0 && <span className="dr-more">{`+${rest}`}</span>}
    </span>
  );
}

function dateTitle(pin: string | null, late: number | null, note: string | null, readOnly: boolean) {
  const parts = [pin && `못 박은 날 ${shortDate(pin)}`, late !== null && `지킬 수 없음(${late}일 늦음)`, note].filter(Boolean);
  return parts.length ? parts.join(' · ') : readOnly ? undefined : '눌러서 날짜 못 박기';
}

interface RowProps {
  row: Row;
  readOnly: boolean;
  /** 「제안」 띠에서 눌러 간 줄(잠깐 칠한다). */
  lit?: boolean;
  onToggle(row: Row): void;
  onDate(e: MouseEvent<HTMLButtonElement>, row: Row, side: 'start' | 'finish'): void;
}

function DateCell({ row, side, readOnly, onDate }: Omit<RowProps, 'onToggle' | 'lit'> & { side: 'start' | 'finish' }) {
  const value = row.removed ? (side === 'start' ? row.base_start : row.base_finish) : side === 'start' ? row.start : row.finish;
  const pin = side === 'start' ? row.start_pin : row.finish_pin;
  const late = side === 'start' ? row.start_late : row.finish_late;
  const cls = ['dr-date', pin !== null && 'is-pinned', late !== null && 'is-bad', row.removed && 'is-removed'].filter(Boolean).join(' ');
  const title = row.proposed ? PROPOSED_PIN_NOTE : dateTitle(pin, late, side === 'start' ? row.start_note : null, readOnly);
  return (
    <button
      type="button"
      className={cls}
      aria-label={`${row.name} ${side === 'start' ? '시작' : '종료'}`}
      title={title}
      disabled={readOnly || row.removed || row.proposed}
      onClick={(e) => onDate(e, row, side)}
    >
      {shortDate(value)}
    </button>
  );
}

function ActivityRow({ row, readOnly, lit, onToggle, onDate }: RowProps) {
  const reason = row.proposed ? PROPOSED_NOTE : row.removable ? undefined : row.kind === 'task' ? LAST_TASK_NOTE : MILESTONE_NOTE;
  return (
    <div role="listitem" data-id={row.id} className={`dr-row${row.removed ? ' is-removed' : ''}${lit ? ' is-focus' : ''}`} style={{ height: ROW_H }}>
      <label className="dr-check" title={reason}>
        <input type="checkbox" aria-label={row.name} checked={!row.removed} disabled={readOnly || !row.removable || row.proposed} onChange={() => onToggle(row)} />
      </label>
      <span className="dr-name" title={row.name}>
        {row.name}
      </span>
      <DateCell row={row} side="start" readOnly={readOnly} onDate={onDate} />
      <DateCell row={row} side="finish" readOnly={readOnly} onDate={onDate} />
      <Chips row={row} />
    </div>
  );
}

function GroupRow({ code, name, count, open, onClick }: { code: string; name: string; count: number; open: boolean; onClick(): void }) {
  const label = code ? `${code} ${name}` : name;
  return (
    <div role="listitem" className="dr-grp" style={{ height: ROW_H }}>
      <button type="button" aria-expanded={open} title={label} onClick={onClick}>
        <span aria-hidden="true">{open ? '▾' : '▸'}</span>
        <span className="dr-grp-name">{label}</span>
        <span className="dr-count">{count}</span>
      </button>
    </div>
  );
}

interface ListProps {
  rows: VisibleRow[];
  collapsed: Set<string>;
  readOnly: boolean;
  onCollapse(code: string): void;
  onToggle(row: Row): void;
  onPin(id: string, side: 'start' | 'finish', date: string | null): void;
  /** 이 작업 줄로 간다(n 이 바뀔 때마다 — 같은 줄을 다시 눌러도). 줄이 보이게 굴리고 FOCUS_MS 동안 is-focus. */
  focus: { id: string; n: number } | null;
}

/** focus 가 바뀌면 그 줄을 목록 상자(.dr-main) 가운데로 굴리고 잠깐 칠한다. 칠한 줄 id 를 돌려준다. */
function useFocusLine(body: RefObject<HTMLDivElement | null>, focus: ListProps['focus']) {
  const [lit, setLit] = useState<string | null>(null);
  useEffect(() => {
    if (!focus) return;
    const line = [...(body.current?.querySelectorAll<HTMLElement>('.dr-row') ?? [])].find((el) => el.dataset.id === focus.id);
    line?.scrollIntoView?.({ block: 'center' }); // jsdom 에는 scrollIntoView 가 없다
    setLit(focus.id);
    const t = setTimeout(() => setLit(null), FOCUS_MS);
    return () => clearTimeout(t);
  }, [body, focus]);
  return lit;
}

/** 왼쪽 목록: 머리줄 · WBS 묶음 줄(접기) · 액티비티 줄(체크 = 넣음, 시작·종료 칸 = 못 박기). */
export default function ReviewList({ rows, collapsed, readOnly, onCollapse, onToggle, onPin, focus }: ListProps) {
  const body = useRef<HTMLDivElement>(null);
  const lit = useFocusLine(body, focus);
  const [pop, setPop] = useState<PinTarget | null>(null);
  const close = useCallback(() => setPop(null), []);
  const openPop = (e: MouseEvent<HTMLButtonElement>, row: Row, side: 'start' | 'finish') => {
    const el = body.current;
    const line = e.currentTarget.closest<HTMLElement>('.dr-row');
    const below = (line?.offsetTop ?? 0) + ROW_H;
    // 세로 스크롤은 목록과 간트가 같이 쓰는 상자(.dr-main)가 한다 — 그 상자에서 보이는 아래 끝(목록 몸통 기준 y).
    const view = el?.closest<HTMLElement>('.dr-main');
    const visibleBottom = el && view ? view.getBoundingClientRect().bottom - el.getBoundingClientRect().top : Infinity;
    const fitsBelow = below + POP_H <= visibleBottom || below - ROW_H - POP_H < 0;
    // 낮은 창에서 위·아래 어느 쪽에도 다 들어가지 않으면 보이는 칸(머리줄 아래 ~ 상자 아래) 안으로 당긴다 — 단추가 잘리지 않게
    const visibleTop = el && view ? view.getBoundingClientRect().top + HEADER_H - el.getBoundingClientRect().top : 0;
    const top = Math.max(visibleTop, Math.min(fitsBelow ? below : below - ROW_H - POP_H, visibleBottom - POP_H));
    const left = Math.max(0, Math.min(e.currentTarget.offsetLeft, (el?.clientWidth ?? POP_W) - POP_W - 8));
    const pinned = side === 'start' ? row.start_pin : row.finish_pin;
    const current = side === 'start' ? row.start : row.finish;
    setPop({ id: row.id, name: row.name, side, pinned, initial: pinned ?? current ?? '', top, left });
  };
  return (
    <div className="dr-list">
      <div className="dr-hd" style={{ height: HEADER_H }} aria-hidden="true">
        <span />
        <span>작업</span>
        <span>시작</span>
        <span>종료</span>
        <span>상태</span>
      </div>
      <div ref={body} className="dr-list-body">
        <div role="list" aria-label="작업 목록">
          {rows.map((v) =>
            v.type === 'group' ? (
              <GroupRow key={`g-${v.code}`} code={v.code} name={v.name} count={v.count} open={!collapsed.has(v.code)} onClick={() => onCollapse(v.code)} />
            ) : (
              <ActivityRow key={v.row.id} row={v.row} readOnly={readOnly} lit={lit === v.row.id} onToggle={onToggle} onDate={openPop} />
            ),
          )}
        </div>
        {rows.length === 0 && <p className="dr-empty">보일 작업이 없습니다.</p>}
        {pop && <PinPopover key={`${pop.id}-${pop.side}`} target={pop} onPin={(d) => onPin(pop.id, pop.side, d)} onClose={close} />}
      </div>
    </div>
  );
}
