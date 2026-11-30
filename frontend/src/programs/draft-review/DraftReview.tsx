import { useEffect, useMemo, useState } from 'react';
import { useCurrentSchedule } from '../../os/currentSchedule';
import type { ProgramProps } from '../../os/registry';
import { useWindows } from '../../os/windowStore';
import { openExport } from '../../shared/export/open';
import Badge from '../../shared/ui/Badge';
import Button from '../../shared/ui/Button';
import ProposalStrip from './ProposalStrip';
import GanttColumn, { Legend } from './ReviewGantt';
import ReviewList from './ReviewList';
import SummaryBand from './SummaryBand';
import { fitText, saveText, type Review, type Row } from './reviewApi';
import { visibleRows } from './rows';
import { useReview } from './useReview';
import { useSentCheck } from './useSentCheck';
import './review.css';

const STATUS_LABEL = { open: '저장 전', waiting: '승인 대기', saved: '저장됨' } as const;
const FOLD = 3;
// 대화로 보낸 글의 결과를 기다리는 간격·한도: 저장 요청은 3초마다 1분, 맞춰 달라고 하기는 5초마다 20분(고침은 여러 회차라 오래 걸린다).
// late 는 결과 없이 멈출 때의 안내 글 — 한도를 넘겼을 때와 그 대화의 턴이 끝났는데 결과가 없을 때 같이 쓴다
const SAVE_WAIT = { every: 3000, limit: 60000, late: '저장 요청이 접수되지 않았습니다. 대화 창을 확인하고 다시 눌러 주세요.' };
const FIT_WAIT = { every: 5000, limit: 1200000, late: '새 초안이 만들어지지 않았습니다. 대화 창을 확인해 주세요.' };
const SAVED_NO_EXPORT = '이미 저장된 초안입니다 — 저장된 일정에서 내보내세요';
const NO_CHAT = '이 초안을 만든 대화가 없습니다';
const NOTHING_TO_FIT = '지킬 수 없는 날짜나 남은 위반이 없습니다';
const IMPORTED_NO_FIT = '파일에서 가져온 초안은 맞춰 달라고 할 수 없습니다 — 파일의 기간을 바꾸지 않습니다';

const positiveId = (v: string | undefined) => (v && /^[1-9]\d*$/.test(v) ? Number(v) : null);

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

/** 창 안에서 한 번 묻는 띠: 꼭 넣으라고 한 작업을 뺄 때(row) · 검토에서 고친 것을 모두 지울 때(row 가 null). */
function ConfirmStrip({ row, onYes, onNo }: { row: Row | null; onYes(): void; onNo(): void }) {
  return (
    <div className="dr-confirm" role="group" aria-label={row ? '빼기 확인' : '되돌리기 확인'}>
      <span className="dr-confirm-text" title={row?.name}>
        {row ? (
          <>
            <b>{row.name}</b> — 생성 때 꼭 넣으라고 한 작업입니다. 뺄까요?
          </>
        ) : (
          '검토에서 고친 것을 모두 지웁니다. 되돌릴까요?'
        )}
      </span>
      <Button variant="danger" onClick={onYes}>
        {row ? '빼기' : '되돌리기'}
      </Button>
      <Button onClick={onNo}>그대로 두기</Button>
    </div>
  );
}

/** 이 대화에 더 새로운 초안이 있을 때(에이전트가 맞춰 만든 것 등): 창을 그 초안으로 바꾼다. */
function NewerStrip({ id, session }: { id: number; session: number | null }) {
  const show = () => useWindows.getState().open('draft-review', { id: String(id), ...(session !== null && { session: String(session) }) });
  return (
    <div className="dr-newer" role="group" aria-label="새 초안">
      <span className="dr-confirm-text" role="status">
        새 초안이 만들어졌습니다
      </span>
      <Button variant="primary" onClick={show}>
        새 초안 보기
      </Button>
    </div>
  );
}

interface FootProps {
  data: Review;
  /** 대화로 보낸 단추 글의 결과를 기다리는 중: 저장 요청(save) · 맞춰 달라고 하기(fit). */
  sent: 'save' | 'fit' | null;
  busy: boolean;
  session: number | null;
  onReset(): void;
  onFit(): void;
  /** 맞추는 중에 그만 기다린다(다시 읽기를 멈추고 바로 고칠 수 있게). */
  onStopFit(): void;
  onSave(): void;
}

const footNote = (status: Review['status'], sent: FootProps['sent']) => {
  if (status === 'waiting') return '승인을 기다리는 초안입니다. 고칠 수 없습니다.';
  if (status === 'saved') return '저장된 초안입니다.';
  return sent === 'save' ? '저장 요청을 보냈습니다 — 확인하는 중' : sent === 'fit' ? '에이전트가 맞추는 중입니다' : null;
};

/**
 * 바닥: 왼쪽 간트 범례 · open 이면 [처음 초안으로 되돌리기]·[에이전트에게 맞춰 달라고 하기]·[저장 요청], 아니면
 * 「승인함에서 보기」/「간트차트 열기」만. 맞춰 달라고 하기는 지킬 수 없는 날짜나 남은 위반이 있을 때만 켜진다(가져온 초안은 늘 꺼짐).
 * [처음 초안으로 되돌리기]는 고친 것(제안 칸 포함)이 있을 때만 켜지고, 누르면 확인 띠에서 한 번 묻는다(onReset).
 * 맞추는 중에는 [그만 기다리기]만 — 에이전트가 초안을 만들지 못해도 창이 한도까지 잠기지 않게.
 */
function Footer({ data, sent, busy, session, onReset, onFit, onStopFit, onSave }: FootProps) {
  const e = data.edits;
  const untouched = ![e.removed, Object.keys(e.start_pins), Object.keys(e.finish_pins), e.relations_off, e.activities_on].some((l) => l.length);
  const sid = data.schedule_id;
  const note = footNote(data.status, sent);
  const noChat = session === null ? NO_CHAT : undefined;
  const noFit = data.imported ? IMPORTED_NO_FIT : (noChat ?? (data.summary.unmet > 0 || data.violations.length > 0 ? undefined : NOTHING_TO_FIT));
  return (
    <div className="dr-foot">
      <Legend links={data.links.length > 0} />
      {note && (
        <span className="dr-foot-note" role="status">
          {note}
        </span>
      )}
      <span className="dr-gap" />
      <Button
        disabled={data.status === 'saved'}
        title={data.status === 'saved' ? SAVED_NO_EXPORT : undefined}
        onClick={() => openExport({ target: 'draft', format: 'pdf', draft: data.draft_id, session: session ?? undefined, from: '초안 검토' })}
      >
        내보내기…
      </Button>
      {data.status === 'open' && sent === 'fit' && <Button onClick={onStopFit}>그만 기다리기</Button>}
      {data.status === 'open' && sent === null && (
        <>
          <Button disabled={busy || untouched} onClick={onReset}>
            처음 초안으로 되돌리기
          </Button>
          <Button disabled={busy || noFit !== undefined} title={noFit} onClick={onFit}>
            에이전트에게 맞춰 달라고 하기
          </Button>
          <Button variant="primary" disabled={busy || noChat !== undefined} title={noChat} onClick={onSave}>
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
 * 오른쪽은 목록과 같은 줄의 간트(한 세로 스크롤 상자 .dr-main 안에 두 칸). 저장 요청·맞춰 달라고 하기는 대화창에 정해진 단추 글을 보낸다
 * (질문지·승인함과 같은 길). 맞춰 달라고 하면 에이전트가 이 초안을 바탕으로 새 초안을 만들고, 생기면 「새 초안 보기」 띠가 뜬다.
 */
export default function DraftReview({ windowId, params }: ProgramProps) {
  const draftId = positiveId(params?.id) ?? 0;
  const review = useReview(draftId, params);
  const { data, error, busy } = review;
  const [query, setQuery] = useState('');
  const [changedOnly, setChangedOnly] = useState(false);
  const [collapsed, setCollapsed] = useState<Set<string>>(new Set());
  const [asking, setAsking] = useState<Row | 'reset' | null>(null); // 확인 띠: 뺄 요청 작업 · 처음 초안으로 되돌리기
  const [focus, setFocus] = useState<{ id: string; n: number } | null>(null); // 「제안」 띠에서 눌러 갈 작업 줄
  // 대화로 보낸 글의 결과: 저장 요청은 상태가 open 에서 바뀔 때까지, 맞춰 달라고 하기는 더 새로운 초안이 생길 때까지.
  // 그 대화의 턴이 끝났는데 그대로면 한도를 기다리지 않고 푼다(useSentCheck).
  // 기다림의 안내 글은 창에 하나(가장 나중 것) — 어느 기다림이든 시작하면 지우고, 상태·새 초안이 바뀌어도 지운다.
  const [notice, setNotice] = useState<string | null>(null);
  const check = useSentCheck(data?.status, data, review.reload, SAVE_WAIT, setNotice);
  const fit = useSentCheck(data?.newer_draft_id, data, review.reload, FIT_WAIT, setNotice);
  const sent = check.checking ? 'save' : fit.checking ? 'fit' : null;
  const closed = data ? data.status !== 'open' : false;
  const stopFit = fit.stop;
  useEffect(() => {
    if (closed) stopFit(); // 맞추는 중에 저장을 요청한 초안이 되면 새 초안을 더 기다리지 않는다
  }, [closed, stopFit]);
  const title = data?.title;
  useEffect(() => {
    useWindows.getState().setTitle(windowId, title ? `초안 검토 — ${title}` : '초안 검토');
  }, [windowId, title]);
  const rows = useMemo(() => (data ? visibleRows(data, { collapsed, query, changedOnly }) : []), [data, collapsed, query, changedOnly]);

  if (!data) return <Loading error={error} onRetry={review.reload} />;
  const readOnly = data.status !== 'open' || sent !== null || busy;
  const session = positiveId(params?.session) ?? data.chat_session_id;
  const toggle = (row: Row) => (!row.removed && row.required ? setAsking(row) : review.toggle(row.id));
  const collapse = (code: string) =>
    setCollapsed((c) => {
      const next = new Set(c);
      if (!next.delete(code)) next.add(code);
      return next;
    });
  // 「제안」 띠의 줄: 찾기·「고친 것만」을 비우고 그 작업의 묶음을 편 뒤 목록이 그 줄로 간다(ReviewList 가 굴리고 칠한다)
  const go = (id: string) => {
    const row = data.rows.find((r) => r.id === id);
    if (!row) return;
    const code = data.wbs.some((w) => w.code === row.wbs) ? row.wbs : ''; // WBS 목록에 없는 코드는 「기타」 묶음(rows.ts)
    setQuery('');
    setChangedOnly(false);
    setCollapsed((c) => (c.has(code) ? new Set([...c].filter((k) => k !== code)) : c));
    setFocus((f) => ({ id, n: (f?.n ?? 0) + 1 }));
  };
  const save = () => {
    if (session === null) return;
    useWindows.getState().open('chat', { session: String(session), ask: saveText(data.draft_id) });
    check.start();
  };
  const askFit = () => {
    if (session === null) return;
    useWindows.getState().open('chat', { session: String(session), ask: fitText(data.draft_id) });
    fit.start();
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
      {data.proposals && (
        <ProposalStrip proposals={data.proposals} readOnly={readOnly} onRelation={review.setRelation} onAllRelations={review.setAllRelations} onActivity={review.setActivity} onGo={go} />
      )}
      <Tools query={query} changedOnly={changedOnly} onQuery={setQuery} onChanged={setChangedOnly} />
      <div className="dr-main">
        <ReviewList rows={rows} collapsed={collapsed} readOnly={readOnly} onCollapse={collapse} onToggle={toggle} onPin={review.pin} focus={focus} />
        <GanttColumn rows={rows} all={data.rows} links={data.links} />
      </div>
      <NotesBand data={data} error={error ?? notice} />
      {asking && !readOnly && (
        <ConfirmStrip
          row={asking === 'reset' ? null : asking}
          onYes={() => {
            if (asking === 'reset') review.reset();
            else review.toggle(asking.id);
            setAsking(null);
          }}
          onNo={() => setAsking(null)}
        />
      )}
      {data.newer_draft_id !== null && sent !== 'fit' && <NewerStrip id={data.newer_draft_id} session={session} />}
      <Footer data={data} sent={sent} busy={busy} session={session} onReset={() => setAsking('reset')} onFit={askFit} onStopFit={stopFit} onSave={save} />
    </div>
  );
}
