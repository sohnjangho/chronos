// ③ 원본 양식의 표: 서버가 준 원본 시트 격자(상한 안)를 열 글자 · 줄 번호와 함께 그린다. 보이는 줄만 그린다(줄 높이 고정 —
// 2,000줄 원본도 스크롤이 끊기지 않게). 병합은 합쳐 보이고 격자 밖으로 뻗은 끝은 격자에 맞춰 자른다. 바뀌는 칸은 「이전 → 새 값」,
// 수식 칸은 원래 값 + 「수식 — 엑셀이 다시 계산」, 덧붙는 줄은 초록, 못 찾은 줄은 빨강 + 안내 글(격자 오른쪽 따로 둔 칸 — 원본 칸을 가리지 않게).
// 칸의 글은 글로만 넣는다.
import { useEffect, useLayoutEffect, useMemo, useRef, useState, type ReactNode } from 'react';
import { colLetter } from './changes';
import type { OriginalEdit, OriginalPreview } from './exportApi';

export const ROW_H = 22; // export.css 의 .xp-og-table 줄 높이와 같게
const OVER = 10; // 보이는 줄 위아래로 더 그리는 줄
const ABOVE = 3; // 짚은 줄 위에 남기는 줄
const NUM_W = 48;
const FALLBACK_H = 600; // 높이를 아직 모를 때(시험 환경 포함)
const MISSING = '일정에서 찾지 못함 — 그대로 둠';
const APPENDED = '끝에 덧붙임 (ChronOS 에서 더한 작업)';
const FORMULA = '수식 — 엑셀이 다시 계산';

type Row = OriginalPreview['rows'][number];
/** 「바뀐 줄만 보기」에서 숨긴 줄 자리(한 줄 — 「… n줄」). n: 숨긴 첫 줄 번호. */
interface Skip { skip: number; n: number }
type Line = Row | Skip;
const isSkip = (l: Line): l is Skip => 'skip' in l;
type Merge = [number, number, number, number];
export interface Focus { row: number; col: number; seq: number }

/** 「바뀐 줄만 보기」: 머리(서버의 자료 시작 줄 위)와 표시 줄만 — 숨긴 줄이 이어진 자리마다 「… n줄」 한 줄. */
function onlyChanged(rows: Row[], marked: Set<number>, dataStart: number): Line[] {
  const out: Line[] = [];
  let hidden: Skip | null = null;
  for (const r of rows) {
    if (r.n < dataStart || marked.has(r.n)) {
      hidden = null;
      out.push(r);
    } else if (hidden) hidden.skip++;
    else out.push((hidden = { skip: 1, n: r.n }));
  }
  return out;
}

/** 격자에서 쓰는 찾아보기: 칸의 고칠 것 · 줄의 병합(격자에 맞춰 자른 것) · 덧붙는/못 찾은 줄 · 표시 줄. */
function indexOf(p: OriginalPreview, changedOnly: boolean) {
  const last = p.rows.length ? p.rows[p.rows.length - 1].n : 0;
  const edits = new Map(p.edits.map((e) => [`${e.row}:${e.col}`, e]));
  const merges = new Map<number, Merge[]>();
  for (const [r1, c1, r2, c2] of p.merges) {
    const m: Merge = [r1, c1, Math.min(r2, last), Math.min(c2, p.width)];
    if (m[0] > m[2] || m[1] > m[3]) continue;
    for (let r = m[0]; r <= m[2]; r++) merges.set(r, [...(merges.get(r) ?? []), m]);
  }
  const appended = new Set(p.appended.map((a) => a.row));
  const missing = new Set(p.missing.map((m) => m.row));
  const marked = new Set([...p.edits.map((e) => e.row), ...appended, ...missing]);
  const shown = changedOnly && marked.size ? onlyChanged(p.rows, marked, p.data_start ?? 1) : p.rows;
  const byN = new Map(p.rows.map((r) => [r.n, r]));
  return { edits, merges, appended, missing, shown, byN };
}
type Index = ReturnType<typeof indexOf>;

const textW = (t: string) => [...t].reduce((w, ch) => w + (ch.charCodeAt(0) > 0x2e80 ? 12 : 7), 0);
const editText = (e: OriginalEdit) => (e.kind === 'change' ? `${e.old} → ${e.new}` : e.kind === 'formula' ? `${e.old} ${e.note ?? FORMULA}` : e.old);

/** 열 너비(px): 옆 칸으로 넘쳐 보일 수 있는 글(뒤 칸이 빔)은 세지 않는다. 40~260. */
function widthsOf(p: OriginalPreview, ix: Index): number[] {
  const w = Array.from({ length: p.width }, () => 40);
  for (const r of p.rows) {
    r.cells.forEach((t, i) => {
      if (t && (i === p.width - 1 || r.cells[i + 1]) && !ix.merges.has(r.n)) w[i] = Math.max(w[i], textW(t) + 10);
    });
  }
  for (const e of ix.edits.values()) if (e.col <= p.width) w[e.col - 1] = Math.max(w[e.col - 1], textW(editText(e)) + 10);
  return w.map((x) => Math.min(260, x));
}

/** 줄 안내 글 칸의 너비(없으면 0 — 칸을 두지 않는다). */
const noteW = (ix: Index) => Math.max(0, ...[ix.missing.size ? MISSING : '', ix.appended.size ? APPENDED : ''].filter(Boolean).map((t) => textW(t) + 16));

function EditCell({ e, text }: { e: OriginalEdit | undefined; text: string }): ReactNode {
  if (e?.kind === 'change')
    return (
      <>
        {e.old && <s className="xp-og-old">{e.old}</s>}
        {e.old && ' → '}
        <b className="xp-og-new">{e.new}</b>
      </>
    );
  if (e?.kind === 'formula')
    return (
      <>
        {text}
        <span className="xp-og-tag">{e.note || FORMULA}</span>
      </>
    );
  return text;
}

interface Cell { col: number; span: number; rows: number; text: string; e?: OriginalEdit }

/** 한 줄의 칸: 병합(가로는 합침 · 세로는 그려진 줄 안에서 합침 — 위쪽이 그려지지 않았으면 첫 그려진 줄이 맡는다) · 넘쳐 보이는 글. */
function cellsOf(r: Row, i: number, from: number, to: number, ix: Index, width: number): Cell[] {
  const ms = ix.merges.get(r.n) ?? [];
  const out: Cell[] = [];
  for (let c = 1; c <= width; c++) {
    const m = ms.find((x) => x[1] <= c && c <= x[3]);
    if (m) {
      const prev = ix.shown[i - 1];
      const above = i > from && !isSkip(prev) && prev.n >= m[0];
      if (c === m[1] && !above) {
        let rows = 1;
        while (i + rows < to && !isSkip(ix.shown[i + rows]) && ix.shown[i + rows].n <= m[2]) rows++;
        out.push({ col: c, span: m[3] - m[1] + 1, rows, text: ix.byN.get(m[0])?.cells[m[1] - 1] ?? '', e: ix.edits.get(`${m[0]}:${m[1]}`) });
      }
      c = m[3];
      continue;
    }
    const e = ix.edits.get(`${r.n}:${c}`);
    let span = 1;
    const text = r.cells[c - 1] ?? '';
    while (text && !e && c + span <= width && !r.cells[c + span - 1] && !ix.edits.has(`${r.n}:${c + span}`) && !ms.some((x) => x[1] <= c + span && c + span <= x[3])) span++;
    out.push({ col: c, span, rows: 1, text, e });
    c += span - 1;
  }
  return out;
}

const KIND_CLASS: Record<OriginalEdit['kind'], string> = { change: 'is-change', formula: 'is-formula', kept: 'is-kept', append: '' };

function SheetRow({ r, i, from, to, ix, width, focus }: { r: Row; i: number; from: number; to: number; ix: Index; width: number; focus: Focus | null }) {
  const current = focus?.row === r.n;
  const note = ix.missing.has(r.n) ? MISSING : ix.appended.has(r.n) ? APPENDED : null;
  const cls = [ix.appended.has(r.n) ? 'is-append' : '', ix.missing.has(r.n) ? 'is-missing' : '', current ? 'is-current' : ''].filter(Boolean).join(' ');
  return (
    <tr className={cls || undefined}>
      <th scope="row">{r.n}</th>
      {cellsOf(r, i, from, to, ix, width).map((c) => {
        const k = [c.e ? KIND_CLASS[c.e.kind] : '', current && focus?.col === c.col ? 'is-focus' : ''].filter(Boolean).join(' ');
        const title = c.e?.kind === 'change' ? `${c.e.old} → ${c.e.new}${c.e.note ? ` (${c.e.note})` : ''}` : c.e?.note || c.text || undefined;
        return (
          <td key={c.col} data-col={c.col} colSpan={c.span > 1 ? c.span : undefined} rowSpan={c.rows > 1 ? c.rows : undefined} className={k || undefined} title={title}>
            <EditCell e={c.e} text={c.text} />
          </td>
        );
      })}
      {note && <td className="xp-og-rownote">{note}</td>}
    </tr>
  );
}

/** 표 상자의 스크롤 위치와 높이(보이는 줄 계산). */
function useBox() {
  const box = useRef<HTMLDivElement>(null);
  const [top, setTop] = useState(0);
  const [h, setH] = useState(FALLBACK_H);
  useLayoutEffect(() => {
    const el = box.current;
    if (!el) return;
    const measure = () => setH(el.clientHeight || FALLBACK_H);
    measure();
    if (typeof ResizeObserver === 'undefined') return;
    const ro = new ResizeObserver(measure);
    ro.observe(el);
    return () => ro.disconnect();
  }, []);
  return { box, top, setTop, h };
}

/** focus 가 바뀌면(seq) 그 줄이 위에서 ABOVE 줄 아래에 오게, 그 칸이 보이게 옮긴다. */
export default function OriginalSheet({ p, changedOnly, focus }: { p: OriginalPreview; changedOnly: boolean; focus: Focus | null }) {
  const ix = useMemo(() => indexOf(p, changedOnly), [p, changedOnly]);
  const px = useMemo(() => widthsOf(p, ix), [p, ix]);
  const nw = noteW(ix);
  const { box, top, setTop, h } = useBox();
  const at = focus ? ix.shown.findIndex((r) => !isSkip(r) && r.n === focus.row) : -1;
  useEffect(() => {
    const el = box.current;
    if (!el || !focus || at < 0) return;
    el.scrollTop = Math.max(0, (at - ABOVE) * ROW_H);
    const x = px.slice(0, focus.col - 1).reduce((a, b) => a + b, NUM_W);
    if (x < el.scrollLeft + NUM_W || x + px[focus.col - 1] > el.scrollLeft + el.clientWidth) el.scrollLeft = Math.max(0, x - NUM_W - 80);
    setTop(el.scrollTop);
  }, [focus?.seq, at, p]); // 짚을 때 · 표가 바뀌어(탭을 돌아옴) 그 줄이 생길 때
  const from = Math.max(0, Math.floor(top / ROW_H) - OVER);
  const to = Math.min(ix.shown.length, Math.ceil((top + h) / ROW_H) + OVER);
  const total = px.reduce((a, b) => a + b, NUM_W + nw);
  const cols = p.width + 1 + (nw ? 1 : 0);
  return (
    <div className="xp-og-box" ref={box} onScroll={(e) => setTop(e.currentTarget.scrollTop)}>
      <table className="xp-og-table" aria-label={`원본 시트 ${p.sheet ?? ''}`} style={{ width: total }}>
        <colgroup>
          <col style={{ width: NUM_W }} />
          {px.map((w, i) => (
            <col key={i} style={{ width: w }} />
          ))}
          {nw > 0 && <col style={{ width: nw }} />}
        </colgroup>
        <thead>
          <tr>
            <th className="xp-og-corner" aria-hidden="true" />
            {px.map((_, i) => (
              <th key={i} scope="col">
                {colLetter(i + 1)}
              </th>
            ))}
            {nw > 0 && <th className="xp-og-notehead" aria-hidden="true" />}
          </tr>
        </thead>
        <tbody>
          {from > 0 && (
            <tr aria-hidden="true" className="xp-og-gap">
              <td colSpan={cols} style={{ height: from * ROW_H }} />
            </tr>
          )}
          {ix.shown.slice(from, to).map((r, k) =>
            isSkip(r) ? (
              <tr key={`s${r.n}`} className="xp-og-skip">
                <th aria-hidden="true" />
                <td colSpan={cols - 1}>{`… ${r.skip}줄`}</td>
              </tr>
            ) : (
              <SheetRow key={r.n} r={r} i={from + k} from={from} to={to} ix={ix} width={p.width} focus={focus} />
            ),
          )}
          {to < ix.shown.length && (
            <tr aria-hidden="true" className="xp-og-gap">
              <td colSpan={cols} style={{ height: (ix.shown.length - to) * ROW_H }} />
            </tr>
          )}
        </tbody>
      </table>
    </div>
  );
}
