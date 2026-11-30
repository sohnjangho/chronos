// ③ 엑셀 미리보기(시안 2): 서버가 준 「책」을 칸 값·칠·굵기 그대로 그린다 — 표(머리줄·왼쪽 표 칸 고정, 표 상자 안에서만 스크롤) ·
// 시트 탭 · 「외 n줄」 · 알림(3줄 넘으면 나머지를 접음). 칸의 글은 글로만 넣는다(HTML 로 넣지 않는다).
// useBook: 옵션이 바뀌면 묶어서(DEBOUNCE_MS) 다시 부르고 마지막 요청의 답만 쓴다. useDownload: [내려받기] — 본 미리보기의 token 을 싣는다.
import { useEffect, useRef, useState, type CSSProperties } from 'react';
import { ApiError } from '../../shared/api';
import type { Target } from '../../shared/export/open';
import Button from '../../shared/ui/Button';
import { downloadFile } from './download';
import { base, previewBook, type BookPreview as Book, type Source } from './exportApi';

export const DEBOUNCE_MS = 300;
const PX = 7; // 엑셀 열 너비 1 ≈ 7px(+ 칸 안쪽 여백 8px — 주 단위 머리 「10/11」 이 잘리지 않게)
const ROW_H = 22; // 머리줄 고정의 줄 높이(export.css 의 .xp-bk-table 줄 높이와 같게)
const NOTES_SHOWN = 3;
// 서버 service.STALE 와 같은 글 + 다시 누르라는 말(본 것과 다른 파일이 말없이 나가지 않는다)
export const STALE_LINE = '미리보기와 내용이 달라졌습니다 — 다시 불러옵니다. 확인하고 다시 눌러 주세요.';

type Sheet = Book['sheets'][number];
type Cell = Sheet['rows'][number][number];

const messageOf = (e: unknown) => (e instanceof ApiError ? e.message : '요청을 처리할 수 없습니다.');

export interface BookState { book: Book | null; target: Target | null; loading: boolean; error: string | null; reload(): void }

/** key 가 null 이면 부르지 않는다. key 가 바뀌면 DEBOUNCE_MS 뒤에 한 번 load — 늦게 온 앞 요청의 답은 버린다. 부르는 동안 앞 답은 남는다.
 * 엑셀 책(useBook)과 원본 양식 미리보기가 함께 쓴다. code: 실패한 답의 서버 code(있으면). */
export function useLatest<T>(key: string | null, load: () => Promise<T>) {
  const [st, setSt] = useState<{ data: T | null; loading: boolean; error: string | null; code: string | null }>({ data: null, loading: key !== null, error: null, code: null });
  const [tick, setTick] = useState(0);
  const seq = useRef(0);
  useEffect(() => {
    const n = ++seq.current;
    if (key === null) return;
    setSt((x) => ({ ...x, loading: true, error: null, code: null }));
    const timer = setTimeout(() => {
      load()
        .then((data) => n === seq.current && setSt({ data, loading: false, error: null, code: null }))
        .catch((e: unknown) => n === seq.current && setSt((x) => ({ ...x, loading: false, error: messageOf(e), code: e instanceof ApiError ? e.code : null })));
    }, DEBOUNCE_MS);
    return () => clearTimeout(timer);
  }, [key, tick]); // load 는 key 로 정해진다
  return { ...st, reload: () => setTick((t) => t + 1) };
}

/** body 가 null 이면 부르지 않는다. body 가 바뀌면 DEBOUNCE_MS 뒤에 한 번 — 늦게 온 앞 요청의 답은 버린다. 부르는 동안 앞 책은 남는다. */
export function useBook(src: Source, body: object | null, target: Target): BookState {
  const key = body ? `${base(src)} ${JSON.stringify(body)}` : null;
  const r = useLatest(key, () => previewBook(src, body!).then((book) => ({ book, target })));
  return { book: r.data?.book ?? null, target: r.data?.target ?? null, loading: r.loading, error: r.error, reload: r.reload };
}

/** 내려받기가 보는 미리보기 상태(엑셀 책 · 원본 양식) — 본 미리보기의 token 을 싣는다. */
interface Shown { book: { token: string } | null; loading: boolean; error: string | null; reload(): void }

/** [내려받기](file: 길 끝 — 엑셀 'book/file' · 원본 양식 'original/file'). 409(미리보기와 달라짐)면 받지 않고 미리보기를 다시 부르고 STALE_LINE. 알림 글은 옵션이 바뀌면 사라진다. */
export function useDownload(src: Source, body: object | null, bs: Shown, file = 'book/file') {
  const key = body ? JSON.stringify(body) : null;
  const [busy, setBusy] = useState(false);
  const [msg, setMsg] = useState<{ key: string | null; text: string } | null>(null);
  const run = async () => {
    if (!body || !bs.book) return;
    setBusy(true);
    setMsg(null);
    try {
      if ((await downloadFile(`${base(src)}/${file}`, { ...body, token: bs.book.token })) === 'stale') {
        bs.reload();
        setMsg({ key, text: STALE_LINE });
      }
    } catch (e) {
      setMsg({ key, text: messageOf(e) });
    } finally {
      setBusy(false);
    }
  };
  const can = !!body && !!bs.book && !bs.loading && !bs.error && !busy;
  return { can, message: msg && msg.key === key ? msg.text : null, run };
}

/** 아래 줄 요약: 파일 이름 · 시트 수 · 줄 수(시트마다 전체 줄 수의 합). */
export function BookSummary({ book }: { book: Book }) {
  return (
    <>
      파일 <b>{book.file_name}</b>
      {` · 시트 ${book.sheets.length} · 줄 ${book.sheets.reduce((n, s) => n + s.total_rows, 0)}`}
    </>
  );
}

/** 왼쪽에 고정할 표 칸 수: 앞 세 칸 가운데 가장 넓은 칸(작업명·이름)까지. */
function frozenCount(widths: number[]): number {
  const first = widths.slice(0, 3);
  return first.length ? first.indexOf(Math.max(...first)) + 1 : 0;
}

const cellText = (c: Cell) => (c.v === null ? '' : String(c.v));

function Row({ cells, cols, head, top, lefts, frozen }: { cells: Cell[]; cols: number; head: boolean; top: number; lefts: number[]; frozen: number }) {
  const Tag = head ? 'th' : 'td';
  if (!cells.length) return <tr><Tag colSpan={cols} /></tr>;
  return (
    <tr>
      {cells.map((c, i) => {
        // 뒤가 빈 줄은 마지막 칸이 남은 칸을 덮는다(엑셀에서 글이 빈 옆 칸으로 넘쳐 보이듯)
        const span = i === cells.length - 1 ? cols - i : 1;
        const pin = i < frozen && span === 1;
        const style: CSSProperties = {
          ...(c.fill ? { backgroundColor: `#${c.fill}` } : {}),
          ...(c.bold ? { fontWeight: 700 } : {}),
          ...(head ? { top } : {}),
          ...(pin ? { left: lefts[i] } : {}),
        };
        const cls = [c.k === 'number' ? 'is-num' : '', c.fill ? 'is-fill' : '', pin ? 'is-pin' : ''].filter(Boolean).join(' ');
        return (
          <Tag key={i} colSpan={span > 1 ? span : undefined} scope={head ? 'col' : undefined} className={cls || undefined} style={style} title={cellText(c) || undefined}>
            {cellText(c)}
          </Tag>
        );
      })}
    </tr>
  );
}

function SheetTable({ sheet }: { sheet: Sheet }) {
  const cols = Math.max(sheet.widths.length, ...sheet.rows.map((r) => r.length));
  const px = Array.from({ length: cols }, (_, i) => Math.round((sheet.widths[i] ?? 8.43) * PX + 8));
  const lefts = px.reduce<number[]>((acc, w) => [...acc, acc[acc.length - 1] + w], [0]);
  const frozen = frozenCount(sheet.widths);
  const row = (r: Cell[], i: number, head: boolean) => <Row key={i} cells={r} cols={cols} head={head} top={i * ROW_H} lefts={lefts} frozen={frozen} />;
  return (
    <table className="xp-bk-table" aria-label={`시트 ${sheet.name}`} style={{ width: lefts[cols] }}>
      <colgroup>
        {px.map((w, i) => (
          <col key={i} style={{ width: w }} />
        ))}
      </colgroup>
      <thead>{sheet.rows.slice(0, sheet.head_rows).map((r, i) => row(r, i, true))}</thead>
      <tbody>{sheet.rows.slice(sheet.head_rows).map((r, i) => row(r, i, false))}</tbody>
    </table>
  );
}

/** 알림: 3줄까지 보이고, 넘으면 나머지를 「알림 n개 더 보기」 밑에 접는다. */
function Notes({ notes }: { notes: string[] }) {
  const [open, setOpen] = useState(false);
  if (!notes.length) return null;
  const more = notes.length - NOTES_SHOWN;
  return (
    <div className="xp-bk-notes" role="group" aria-label="알림">
      <ul>
        {notes.map((n, i) => (
          <li key={i} hidden={i >= NOTES_SHOWN && !open}>
            {n}
          </li>
        ))}
      </ul>
      {more > 0 && (
        <button type="button" className="xp-bk-more" aria-expanded={open} onClick={() => setOpen(!open)}>
          {open ? '알림 접기' : `알림 ${more}개 더 보기`}
        </button>
      )}
    </div>
  );
}

export default function BookPreview({ state }: { state: BookState }) {
  const { book, loading, error, reload } = state;
  const [tab, setTab] = useState<string | null>(null);
  if (error) {
    return (
      <div className="xp-pv-empty">
        <p role="alert">{error}</p>
        <Button onClick={reload}>다시 불러오기</Button>
      </div>
    );
  }
  if (!book) {
    return (
      <div className="xp-pv-empty" role="status" aria-label="미리보기">
        <b>미리보기 불러오는 중…</b>
      </div>
    );
  }
  const sheet = book.sheets.find((s) => s.name === tab) ?? book.sheets[0];
  const rest = sheet.total_rows - sheet.rows.length;
  return (
    <div className={`xp-bk${loading ? ' is-loading' : ''}`}>
      <div className="xp-bk-box" aria-busy={loading}>
        <SheetTable sheet={sheet} />
      </div>
      <div className="xp-bk-strip">
        <div className="xp-bk-tabs" role="tablist" aria-label="시트">
          {book.sheets.map((s) => (
            <button key={s.name} type="button" role="tab" aria-selected={s === sheet} onClick={() => setTab(s.name)}>
              {s.name}
            </button>
          ))}
        </div>
        {rest > 0 && <span className="xp-muted">{`앞 ${sheet.rows.length}줄까지 보임 — 외 ${rest}줄`}</span>}
        <span className="xp-gap" />
        <span className="xp-bk-busy" role="status" aria-label="미리보기">
          {loading ? '불러오는 중…' : ''}
        </span>
      </div>
      <Notes notes={book.notes} />
    </div>
  );
}
