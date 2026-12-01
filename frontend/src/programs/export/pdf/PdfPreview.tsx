// ③ 인쇄용 PDF 미리보기(시안 2): 왼쪽 쪽 그림 줄(보이는 것 + 앞뒤 2개만 그린다) · 가운데 지금 쪽(쪽 맞춤 · 폭 맞춤 · 100%) · 쪽 넘기기 ·
// 아래 줄 「대상 {이름} · A3 가로 {N}쪽」 + 안내 + [인쇄]. 미리보기에 보이는 쪽 = 인쇄되는 쪽: [인쇄]는 미리보기가 그리는 바로 그 set.render(1…N) 을
// 인쇄용 판(print.printPages)에 넘긴다. 쪽을 만들 수 없으면(200쪽 넘음·그릴 수 없음) 쪽을 그리지 않고 까닭 글을 보이며 [인쇄]를 끈다.
import { Fragment, useLayoutEffect, useRef, useState, type ReactNode, type RefObject } from 'react';
import { ApiError } from '../../../shared/api';
import Button from '../../../shared/ui/Button';
import { STALE_LINE } from '../BookPreview';
import { postPrinted, type Source } from '../exportApi';
import { stampOf } from './PageFrame';
import type { CutsCleared, State } from '../exportState';
import { STOP_TEXT, type Cannot, type PageBox } from './paginate';
import { printPages } from './print';

/**
 * 대상마다 만드는 쪽 묶음(Task 14 도). render(n, 출력 일시) — n 은 1쪽부터, 출력 일시는 미리보기가 정한다. tooMany·cannot 이면 쪽이 없다(total 0).
 * note: 쪽은 만들었지만 아래 줄에 덧붙일 한 줄(예 스케줄표의 「칸이 많아 글이 작습니다」). notice: 미리보기 위 한 줄(예 CPM 「작게 줄였습니다」).
 * why: 쪽을 만들 수 없을 때 그 대상의 옵션으로 말하는 글(없으면 간트의 STOP_TEXT).
 */
export interface PageSet {
  total: number; box: PageBox; render(n: number, printedAt: string): ReactNode; tooMany?: number; cannot?: Cannot; note?: string; notice?: string; why?: string;
}

export const PRINT_HINT = '[인쇄] → 브라우저 인쇄 창 → 「PDF로 저장」';
const THUMB_W = 132;
const THUMB_LABEL = 30; // 쪽 그림 아래 「n쪽」 자리
const AROUND = 2; // 보이는 쪽 그림의 앞뒤로 더 그리는 수
const GUTTER = 32;

type Zoom = 'page' | 'width' | 'full';
const ZOOMS: [Zoom, string][] = [
  ['page', '쪽 맞춤'],
  ['width', '폭 맞춤'],
  ['full', '100%'],
];

/** 쪽을 만들 수 없는 까닭 글(없으면 null). */
export function stopText(set: PageSet): string | null {
  if (set.why && (set.tooMany !== undefined || set.cannot)) return set.why;
  if (set.tooMany !== undefined) return `${set.tooMany}쪽이 됩니다 — ${STOP_TEXT.tooMany}`;
  return set.cannot ? STOP_TEXT[set.cannot] : null;
}

/** 상자의 안쪽 크기(바뀌면 다시). 쪽 나눔 보기도 쓴다. */
export function useSize(ref: RefObject<HTMLElement | null>) {
  const [size, setSize] = useState({ w: 0, h: 0 });
  useLayoutEffect(() => {
    const el = ref.current;
    if (!el) return;
    const read = () => setSize((p) => (p.w === el.clientWidth && p.h === el.clientHeight ? p : { w: el.clientWidth, h: el.clientHeight }));
    read();
    if (typeof ResizeObserver === 'undefined') return;
    const ro = new ResizeObserver(read);
    ro.observe(el);
    return () => ro.disconnect();
  }, [ref]);
  return size;
}

/** 쪽을 k 배로 보인다(바깥 상자가 줄어든 크기를 차지한다). */
function Scaled({ box, k, children }: { box: PageBox; k: number; children: ReactNode }) {
  return (
    <div className="xp-scaled" style={{ width: box.w * k, height: box.h * k }}>
      <div style={{ width: box.w, height: box.h, transform: `scale(${k})`, transformOrigin: '0 0' }}>{children}</div>
    </div>
  );
}

/** 왼쪽 쪽 그림 줄: 자리는 모두(스크롤 길이), 그림은 보이는 것 + 앞뒤 AROUND 개만. */
function Thumbs({ set, cur, stamp, onPick }: { set: PageSet; cur: number; stamp: string; onPick(n: number): void }) {
  const ref = useRef<HTMLDivElement>(null);
  const size = useSize(ref);
  const [top, setTop] = useState(0);
  const k = THUMB_W / set.box.w;
  const slot = set.box.h * k + THUMB_LABEL;
  const first = Math.max(0, Math.floor(top / slot) - AROUND);
  const last = Math.min(set.total - 1, Math.floor((top + size.h) / slot) + AROUND);
  useLayoutEffect(() => {
    const el = ref.current; // 지금 쪽의 그림이 보이게
    if (!el) return;
    const y = (cur - 1) * slot;
    if (y < el.scrollTop || y + slot > el.scrollTop + el.clientHeight) el.scrollTop = y;
  }, [cur, slot]);
  return (
    <div className="xp-thumbs" ref={ref} onScroll={(e) => setTop(e.currentTarget.scrollTop)} role="group" aria-label="쪽 그림">
      {Array.from({ length: set.total }, (_, i) => (
        <button key={i} type="button" className={`xp-thumb${i + 1 === cur ? ' is-now' : ''}`} style={{ height: slot }} aria-label={`${i + 1}쪽`} aria-current={i + 1 === cur ? 'page' : undefined} onClick={() => onPick(i + 1)}>
          <span className="xp-thumb-box" style={{ width: THUMB_W, height: set.box.h * k }}>
            {i >= first && i <= last && (
              <span className="xp-thumb-page" aria-hidden="true">
                <Scaled box={set.box} k={k}>
                  {set.render(i + 1, stamp)}
                </Scaled>
              </span>
            )}
          </span>
          <span className="xp-thumb-n">{`${i + 1}쪽`}</span>
        </button>
      ))}
    </div>
  );
}

/** 가운데 지금 쪽(쪽 맞춤 · 폭 맞춤 · 100%) — 이 상자 안에서만 스크롤한다. */
function Stage({ set, n, stamp, zoom }: { set: PageSet; n: number; stamp: string; zoom: Zoom }) {
  const ref = useRef<HTMLDivElement>(null);
  const { w, h } = useSize(ref);
  const fitW = (w - GUTTER) / set.box.w;
  const k = zoom === 'full' || w === 0 ? 1 : Math.max(0.05, zoom === 'width' ? fitW : Math.min(fitW, (h - GUTTER) / set.box.h));
  return (
    <div className="xp-pv-stage" ref={ref}>
      <div className="xp-pv-main" aria-label={`${n}쪽 미리보기`}>
        <Scaled box={set.box} k={k}>
          {set.render(n, stamp)}
        </Scaled>
      </div>
    </div>
  );
}

type Mode = 'pages' | 'breaks';
const MODES: [Mode, string][] = [
  ['pages', '쪽별'],
  ['breaks', '쪽 나눔'],
];

/** 보기 바꾸기(쪽 나눔 보기가 있는 대상만): 쪽별 · 쪽 나눔. */
function Modes({ mode, onMode }: { mode: Mode; onMode(m: Mode): void }) {
  return (
    <span className="xp-seg" role="group" aria-label="보기">
      {MODES.map(([v, name]) => (
        <button key={v} type="button" aria-pressed={v === mode} onClick={() => onMode(v)}>
          {name}
        </button>
      ))}
    </span>
  );
}

interface NavProps { n: number; total: number; zoom: Zoom; onPage(n: number): void; onZoom(z: Zoom): void; mode?: { mode: Mode; onMode(m: Mode): void } }

function Nav({ n, total, zoom, onPage, onZoom, mode }: NavProps) {
  if (mode?.mode === 'breaks')
    return (
      <div className="xp-pv-nav">
        <Modes {...mode} />
        <b className="xp-pv-count">{`${total}쪽`}</b>
      </div>
    );
  return (
    <div className="xp-pv-nav">
      {mode && <Modes {...mode} />}
      <span className="xp-pv-pager" role="group" aria-label="쪽 넘기기">
        <Button disabled={n <= 1} onClick={() => onPage(n - 1)}>
          ‹ 이전 쪽
        </Button>
        <b className="xp-pv-count">{`${n} / ${total}쪽`}</b>
        <Button disabled={n >= total} onClick={() => onPage(n + 1)}>
          다음 쪽 ›
        </Button>
      </span>
      <span className="xp-seg" role="group" aria-label="확대">
        {ZOOMS.map(([z, name]) => (
          <button key={z} type="button" aria-pressed={z === zoom} onClick={() => onZoom(z)}>
            {name}
          </button>
        ))}
      </span>
    </div>
  );
}

/** 옮긴 경계를 비웠다는 알림 줄(③) — 비운 까닭마다의 글 + [되돌리기]. */
export const CUTS_CLEARED: Record<CutsCleared['why'], string> = {
  options: '옵션이 바뀌어 옮긴 쪽 경계를 비웠습니다 — 자동으로 나눕니다',
  range: '기간 밖으로 나간 옮긴 쪽 경계를 비웠습니다',
};
export const UNDO_CUTS = '경계와 방금 바꾼 옵션을 되돌리기';

/**
 * 미리보기(스크롤 상자) + 아래 줄(스크롤 상자 밖 — 창 최소 크기에서도 [인쇄]가 보인다).
 * breaks: 쪽 나눔 보기(간트·초안만 — 없으면 보기 바꾸기도 없다). 쪽을 만들 수 없으면 두 보기 모두 까닭 글. onUndoCuts: 비운 경계를 되돌리기.
 * notice: 미리보기 위 한 줄(예 초안의 「더 새 초안이 있습니다」).
 * recheck: [인쇄] 전에 쪽을 그린 자료를 다시 읽어 견준다(useLoad) — 창을 연 뒤 바뀌었으면 인쇄하지 않고(새 자료로 다시 그려진다) STALE_LINE.
 */
export function PdfPreview({ set, state, src, label, onBack, breaks, onUndoCuts, notice, recheck }: {
  set: PageSet; state: State; src: Source; label: string; onBack(): void; breaks?: ReactNode; onUndoCuts?(): void; notice?: string; recheck?(): Promise<boolean>;
}) {
  const [cur, setCur] = useState(1);
  const [mode, setMode] = useState<Mode>('pages');
  const modes = breaks === undefined ? undefined : { mode, onMode: setMode };
  const [zoom, setZoom] = useState<Zoom>('page');
  const [stamp, setStamp] = useState(() => stampOf(new Date())); // 출력 일시 — [인쇄] 를 누르면 그때로
  const n = Math.min(Math.max(1, cur), Math.max(1, set.total));
  const stop = stopText(set);
  const can = !stop && set.total > 0;
  const o = state.options;
  const [busy, setBusy] = useState(false);
  const [alert, setAlert] = useState<string | null>(null);
  const print = () => {
    const now = stampOf(new Date());
    setStamp(now);
    void postPrinted(src, state.target).catch(() => undefined); // 기록을 남기지 못해도 인쇄는 한다
    void printPages(
      Array.from({ length: set.total }, (_, i) => <Fragment key={i}>{set.render(i + 1, now)}</Fragment>),
      set.box,
    );
  };
  const onPrint = async () => {
    setAlert(null);
    if (!recheck) return print();
    setBusy(true);
    try {
      if (await recheck()) print();
      else setAlert(STALE_LINE);
    } catch (e) {
      setAlert(e instanceof ApiError ? e.message : '미리보기의 자료를 다시 확인하지 못했습니다.');
    } finally {
      setBusy(false);
    }
  };
  return (
    <>
      <div className="xp-body xp-body-3">
        {[notice, set.notice].filter(Boolean).map((t) => (
          <p key={t} className="xp-note-line" role="status">
            {t}
          </p>
        ))}
        {state.cleared && (
          <p className="xp-note-line" role="status">
            <span>{CUTS_CLEARED[state.cleared.why]}</span>
            {onUndoCuts && <Button onClick={onUndoCuts}>{UNDO_CUTS}</Button>}
          </p>
        )}
        {stop || !can ? (
          <div className="xp-pv-empty" role="status" aria-label="미리보기">
            <b>쪽을 만들 수 없습니다</b>
            <span>{stop ?? '그릴 쪽이 없습니다'}</span>
          </div>
        ) : modes?.mode === 'breaks' ? (
          <div className="xp-pdf">
            <div className="xp-pv-col">
              {breaks}
              <Nav n={n} total={set.total} zoom={zoom} onPage={setCur} onZoom={setZoom} mode={modes} />
            </div>
          </div>
        ) : (
          <div className="xp-pdf">
            <Thumbs set={set} cur={n} stamp={stamp} onPick={setCur} />
            <div className="xp-pv-col">
              <Stage set={set} n={n} stamp={stamp} zoom={zoom} />
              <Nav n={n} total={set.total} zoom={zoom} onPage={setCur} onZoom={setZoom} mode={modes} />
            </div>
          </div>
        )}
      </div>
      {alert && (
        <p className="xp-alert-line" role="alert">
          {alert}
        </p>
      )}
      <footer className="xp-foot" role="group" aria-label="내보내기 단추">
        <span className="xp-foot-note">
          <b>{`대상 ${label} · ${o.paper} ${o.landscape ? '가로' : '세로'} ${can ? `${set.total}쪽` : '— 쪽 없음'}`}</b>
          {can && set.note && <span className="xp-pv-warn">{set.note}</span>}
          <span className="xp-pv-hint">{PRINT_HINT}</span>
        </span>
        <span className="xp-gap" />
        <Button onClick={onBack}>← 이전</Button>
        <Button variant="primary" disabled={!can || busy} title={can ? undefined : (stop ?? undefined)} onClick={() => void onPrint()}>
          인쇄…
        </Button>
      </footer>
    </>
  );
}
