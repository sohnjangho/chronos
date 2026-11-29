import { useEffect, useMemo, useState } from 'react';
import { useCurrentSchedule } from '../../os/currentSchedule';
import type { ProgramProps } from '../../os/registry';
import { useWindows } from '../../os/windowStore';
import Badge from '../../shared/ui/Badge';
import Button from '../../shared/ui/Button';
import GanttColumn, { Legend } from './ReviewGantt';
import ReviewList from './ReviewList';
import { saveText, type Review, type Row } from './reviewApi';
import { visibleRows } from './rows';
import { useReview } from './useReview';
import './review.css';

const STATUS_LABEL = { open: '저장 전', waiting: '승인 대기', saved: '저장됨' } as const;
const FOLD = 3;
const CHECK_EVERY = 3000;
const CHECK_FOR = 60000;
const NOT_RECEIVED = '저장 요청이 접수되지 않았습니다. 대화 창을 확인하고 다시 눌러 주세요.';

const positiveId = (v: string | undefined) => (v && /^[1-9]\d*$/.test(v) ? Number(v) : null);

/** 요약 띠: 완료 예정(전 → 후) · 작업 수 · 못 박은 날짜 · 지킬 수 없는 날짜 · 크리티컬. */
function SummaryBand({ data }: { data: Review }) {
  const s = data.summary;
  const shift = s.finish_shift === 0 ? '' : ` (${Math.abs(s.finish_shift)}일 ${s.finish_shift < 0 ? '당겨짐' : '밀림'})`;
  return (
    <div className="dr-sum" role="group" aria-label="요약">
      <span>
        완료 예정 {s.base_finish !== s.finish && <s className="dr-old">{s.base_finish}</s>} <b>{s.finish}</b>
        {shift}
      </span>
      <span>{`작업 ${s.count}/${s.base_count}`}</span>
      <span>{`못 박은 날짜 ${s.pinned}`}</span>
      <span className={s.unmet ? 'is-danger' : undefined}>{`지킬 수 없는 날짜 ${s.unmet}`}</span>
      <span>{`크리티컬 ${s.critical}`}</span>
    </div>
  );
}

/** 아래 띠: 서버 오류 글 + 위반·고친 내용을 묶어 보이고, 모두 합쳐 3줄을 넘으면 접는다. */
function NotesBand({ data, error }: { data: Review; error: string | null }) {
  const [open, setOpen] = useState(false);
  const total = data.violations.length + data.notes.length;
  if (!error && total === 0) return null;
  let budget = open ? Infinity : FOLD;
  const sections = [
    { key: 'v', title: `지킬 수 없는 날짜·위반 ${data.violations.length}`, items: data.violations, bad: true },
    { key: 'n', title: `고친 내용 ${data.notes.length}`, items: data.notes, bad: false },
  ]
    .filter((s) => s.items.length)
    .map((s) => {
      const items = s.items.slice(0, Math.max(0, budget));
      budget -= items.length;
      return { ...s, items };
    })
    .filter((s) => s.items.length);
  return (
    <section className="dr-notes" aria-label="알림">
      {error && (
        <p className="dr-error" role="alert">
          {error}
        </p>
      )}
      {sections.map((s) => (
        <div key={s.key} className={`dr-note-group${s.bad ? ' is-bad' : ''}`}>
          <h3>{s.title}</h3>
          <ul>
            {s.items.map((t, i) => (
              <li key={i}>{t}</li>
            ))}
          </ul>
        </div>
      ))}
      {total > FOLD && (
        <Button className="dr-fold" onClick={() => setOpen((v) => !v)}>
          {open ? '접기' : `모두 보기 (${total})`}
        </Button>
      )}
    </section>
  );
}

/** 꼭 넣으라고 한 작업을 뺄 때 창 안에서 한 번 묻는다. */
function ConfirmStrip({ row, onYes, onNo }: { row: Row; onYes(): void; onNo(): void }) {
  return (
    <div className="dr-confirm" role="group" aria-label="빼기 확인">
      <span className="dr-confirm-text" title={row.name}>
        <b>{row.name}</b> — 생성 때 꼭 넣으라고 한 작업입니다. 뺄까요?
      </span>
      <Button variant="danger" onClick={onYes}>
        빼기
      </Button>
      <Button onClick={onNo}>그대로 두기</Button>
    </div>
  );
}

/**
 * 저장 요청을 보낸 뒤: 서버 상태를 3초마다 다시 읽는다. waiting·saved 가 오면 멈추고(그 상태의 읽기 전용 화면),
 * 60초 동안 open 이면 멈추고 다시 고칠 수 있게 하며 안내 글을 둔다. 창이 닫히면 타이머를 지운다.
 */
function useSaveCheck(status: Review['status'] | undefined, reload: () => void) {
  const [checking, setChecking] = useState(false);
  const [notice, setNotice] = useState<string | null>(null);
  const settled = checking && status !== undefined && status !== 'open';
  useEffect(() => {
    if (settled) setChecking(false);
  }, [settled]);
  useEffect(() => {
    if (!checking || settled) return;
    const every = setInterval(reload, CHECK_EVERY);
    const giveUp = setTimeout(() => {
      setChecking(false);
      setNotice(NOT_RECEIVED);
    }, CHECK_FOR);
    return () => {
      clearInterval(every);
      clearTimeout(giveUp);
    };
  }, [checking, settled, reload]);
  const start = () => {
    setNotice(null);
    setChecking(true);
  };
  return { checking, notice, start };
}

interface FootProps {
  data: Review;
  sent: boolean;
  busy: boolean;
  session: number | null;
  onReset(): void;
  onSave(): void;
}

/** 바닥: 왼쪽 간트 범례 · open 이면 [처음 초안으로 되돌리기]·[저장 요청], 아니면 「승인함에서 보기」/「간트차트 열기」만. */
function Footer({ data, sent, busy, session, onReset, onSave }: FootProps) {
  const e = data.edits;
  const untouched = !e.removed.length && !Object.keys(e.start_pins).length && !Object.keys(e.finish_pins).length;
  const sid = data.schedule_id;
  const note = sent && data.status === 'open' ? '저장 요청을 보냈습니다 — 확인하는 중' : data.status === 'waiting' ? '승인을 기다리는 초안입니다. 고칠 수 없습니다.' : data.status === 'saved' ? '저장된 초안입니다.' : null;
  return (
    <div className="dr-foot">
      <Legend />
      {note && (
        <span className="dr-foot-note" role="status">
          {note}
        </span>
      )}
      <span className="dr-gap" />
      {data.status === 'open' && !sent && (
        <>
          <Button disabled={busy || untouched} onClick={onReset}>
            처음 초안으로 되돌리기
          </Button>
          <Button variant="primary" disabled={busy || session === null} title={session === null ? '이 초안을 만든 대화가 없습니다' : undefined} onClick={onSave}>
            저장 요청
          </Button>
        </>
      )}
      {data.status === 'waiting' && <Button onClick={() => useWindows.getState().open('approvals')}>승인함에서 보기</Button>}
      {data.status === 'saved' && sid !== null && (
        <Button
          variant="primary"
          onClick={() => {
            useCurrentSchedule.getState().setCurrent({ id: sid, name: data.title || `일정 ${sid}` });
            useWindows.getState().open('gantt', { id: String(sid) });
          }}
        >
          간트차트 열기
        </Button>
      )}
    </div>
  );
}

/** 목록 위: 찾기 칸 · 「고친 것만」. */
function Tools({ query, changedOnly, onQuery, onChanged }: { query: string; changedOnly: boolean; onQuery(q: string): void; onChanged(v: boolean): void }) {
  return (
    <div className="dr-tools">
      <input type="search" className="dr-search" aria-label="작업 찾기" placeholder="작업 찾기" value={query} onChange={(e) => onQuery(e.target.value)} />
      <label className="dr-only">
        <input type="checkbox" checked={changedOnly} onChange={(e) => onChanged(e.target.checked)} />
        고친 것만
      </label>
    </div>
  );
}

function Loading({ error, onRetry }: { error: string | null; onRetry(): void }) {
  return (
    <div className="dr-root">
      <div className="dr-empty">
        <p role={error ? 'alert' : undefined}>{error ?? '초안을 읽는 중…'}</p>
        {error && <Button onClick={onRetry}>다시 읽기</Button>}
      </div>
    </div>
  );
}

/**
 * 「초안 검토」 창. params: id(초안) · session(그 초안을 만든 대화, 없으면 초안의 대화).
 * 오른쪽은 목록과 같은 줄의 간트(한 세로 스크롤 상자 .dr-main 안에 두 칸). 저장 요청은 대화창에 정해진 단추 글을 보낸다(질문지·승인함과 같은 길).
 */
export default function DraftReview({ windowId, params }: ProgramProps) {
  const draftId = positiveId(params?.id) ?? 0;
  const review = useReview(draftId);
  const { data, error, busy } = review;
  const [query, setQuery] = useState('');
  const [changedOnly, setChangedOnly] = useState(false);
  const [collapsed, setCollapsed] = useState<Set<string>>(new Set());
  const [asking, setAsking] = useState<Row | null>(null);
  const check = useSaveCheck(data?.status, review.reload);
  const sent = check.checking;
  const title = data?.title;
  useEffect(() => {
    useWindows.getState().setTitle(windowId, title ? `초안 검토 — ${title}` : '초안 검토');
  }, [windowId, title]);
  const rows = useMemo(() => (data ? visibleRows(data, { collapsed, query, changedOnly }) : []), [data, collapsed, query, changedOnly]);

  if (!data) return <Loading error={error} onRetry={review.reload} />;
  const readOnly = data.status !== 'open' || sent || busy;
  const session = positiveId(params?.session) ?? data.chat_session_id;
  const toggle = (row: Row) => (!row.removed && row.required ? setAsking(row) : review.toggle(row.id));
  const collapse = (code: string) =>
    setCollapsed((c) => {
      const next = new Set(c);
      if (!next.delete(code)) next.add(code);
      return next;
    });
  const save = () => {
    if (session === null) return;
    useWindows.getState().open('chat', { session: String(session), ask: saveText(data.draft_id) });
    check.start();
  };
  return (
    <div className="dr-root">
      <div className="dr-head">
        <span className="dr-title" title={data.title}>
          {data.title || `초안 #${data.draft_id}`}
        </span>
        <span className="dr-level">{data.level}</span>
        <Badge tone={data.status === 'open' ? 'info' : data.status === 'waiting' ? 'warning' : 'success'}>{STATUS_LABEL[data.status]}</Badge>
      </div>
      <SummaryBand data={data} />
      <Tools query={query} changedOnly={changedOnly} onQuery={setQuery} onChanged={setChangedOnly} />
      <div className="dr-main">
        <ReviewList rows={rows} collapsed={collapsed} readOnly={readOnly} onCollapse={collapse} onToggle={toggle} onPin={review.pin} />
        <GanttColumn rows={rows} all={data.rows} />
      </div>
      <NotesBand data={data} error={error ?? check.notice} />
      {asking && !readOnly && (
        <ConfirmStrip
          row={asking}
          onYes={() => {
            review.toggle(asking.id);
            setAsking(null);
          }}
          onNo={() => setAsking(null)}
        />
      )}
      <Footer data={data} sent={sent} busy={busy} session={session} onReset={review.reset} onSave={save} />
    </div>
  );
}
