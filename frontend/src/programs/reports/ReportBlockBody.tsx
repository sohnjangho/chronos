// 보고서 블록의 본문(제목 아래) — lead · KPI 카드 · 표(새 tables 또는 옛 table) · 글. PDF · Word 와 같은 규칙(서버 export_blocks.py):
// ⓐ lead 는 본문 위 한 문단 ⓑ tables 가 있으면 옛 table 대신 그것 ⓒ lead 만 있으면 lead 만(빈 글을 덧붙이지 않는다)
// ⓓ kpi 에 카드가 없고 글이 있으면 그 글 ⓔ 칸 글의 「\n」 뒤는 작은 글. 표의 차례(R-18): 제목 → 표 → 외 n개 → note,
// 줄 없는 표는 제목 → note(없으면 빈 글) → 외 n개(묶음 · 열 머리 없음).
// 글은 모두 자료에서 오므로 글로만 그린다(HTML 로 넣지 않는다). 주소는 http(s) 만 링크.
// 차트 · 글 블록(prose · manual)의 본문은 ReportsMain 이 그린다 — 여기서는 lead 만.
import { memo } from 'react';
import type { ReportBlock, ReportTable } from '../../shared/reports/reportsApi';

const EMPTY = '해당 자료가 없습니다.';

/** 저장된 값을 글로 — 글이 아닌 값(수 · 객체)이 와도 화면이 멈추지 않게(서버는 str()). */
const txt = (v: unknown): string => (v === null || v === undefined ? '' : String(v));

// 파이썬 str.strip() 이 떼는 공백(서버 safe_href 와 같게) — JS trim() 과 달리 \x1c-\x1f · \x85 를 떼고 BOM 은 두지 않는다.
const PY_SPACE = new Set([9, 10, 11, 12, 13, 28, 29, 30, 31, 32, 0x85, 0xa0, 0x1680, 0x2028, 0x2029, 0x202f, 0x205f, 0x3000]);
for (let c = 0x2000; c <= 0x200a; c++) PY_SPACE.add(c);
function pyStrip(s: string): string {
  let a = 0;
  let b = s.length;
  while (a < b && PY_SPACE.has(s.charCodeAt(a))) a++;
  while (b > a && PY_SPACE.has(s.charCodeAt(b - 1))) b--;
  return s.slice(a, b);
}

/** http:// · https:// 로 시작하는 주소만(대소문자 무관, 서버와 같은 공백을 앞뒤에서 뗀다). 나머지(javascript: · data: · 상대 주소)는 null. */
export function safeHref(url: unknown): string | null {
  const u = pyStrip(txt(url));
  return /^https?:\/\//i.test(u) ? u : null;
}

/** 이 화면(불러온 등록부)이 모르는 연결 자료 — 모양 글자 + 글(색만으로 말하지 않는다). 서버는 그 값을 알 수 있으므로
 *  「직접 입력」이라 말하지 않는다. tail 은 그 자리에서 참인 한마디(양식: 저장하면 그대로 / 보고서: 저장된 모양대로). */
export function UnknownBinding({ id, tail }: { id: string; tail: string }) {
  return (
    <p className="rp-unknown" role="note">
      {`? 이 화면이 모르는 연결 자료(${id}) — ${tail}`}
    </p>
  );
}

export function Lead({ blk }: { blk: ReportBlock }) {
  return blk.lead ? <p className="rp-lead">{txt(blk.lead)}</p> : null;
}

/** 묶음 머리 [(이름, 칸 수)] — 칸 수의 합을 열 수에 맞춘다(넘치면 자르고 모자라면 빈 칸을 더한다). 서버 `_groups` 와 같다. */
function fitGroups(t: ReportTable): [string, number][] {
  const width = Math.max(1, t.columns.length, ...t.rows.map((r) => r.length));
  const out: [string, number][] = [];
  let left = width;
  for (const g of t.groups) {
    if (left <= 0) break;
    const span = Number.isInteger(g.span) && g.span >= 1 ? g.span : 1;
    out.push([txt(g.label), Math.min(span, left)]);
    left -= out[out.length - 1][1];
  }
  if (out.length && left > 0) out.push(['', left]);
  return out;
}

// 날짜 · 수 칸(본 글이 날짜 · 기간 · 부호 붙은 수 · 단위 하나만) — 줄바꿈하지 않는다. 서버 export_blocks.NUM_CELL 과 같은 꼴.
const NUM_CELL = /^[+\-−]?\d[\d.,:/-]*(?:~[+\-−]?\d[\d.,:/-]*)?(?:%p|%|일|개|건|℃)?$/;

/** 칸의 본 글(「\n」 앞)이 날짜 · 수 하나인가(인쇄의 td.num · Word 의 noWrap 과 같은 판단). */
export function isNumCell(cell: unknown): boolean {
  return NUM_CELL.test(txt(cell).split('\n')[0].trim());
}

function Cell({ cell, href }: { cell: unknown; href: string | null }) {
  const [main, ...subs] = txt(cell).split('\n');
  return (
    <td className={isNumCell(cell) ? 'is-num' : undefined}>
      {href ? (
        <a href={href} target="_blank" rel="noopener noreferrer">
          {main}
        </a>
      ) : (
        main
      )}
      {subs.map((s, i) => (
        <small key={i}>{s}</small>
      ))}
    </td>
  );
}

function OneTable({ t, name }: { t: ReportTable; name: string }) {
  const groups = fitGroups(t);
  return (
    <div className="rp-tscroll" tabIndex={0} role="group" aria-label={`${name} — 넓으면 옆으로 넘겨 봅니다`}>
      <table className="rp-table" aria-label={name}>
        <thead>
          {groups.length > 0 && (
            <tr>
              {groups.map(([label, n], i) => (
                <th key={i} className="rp-grp" scope="colgroup" colSpan={n > 1 ? n : undefined}>
                  {label}
                </th>
              ))}
            </tr>
          )}
          {t.columns.length > 0 && (
            <tr>
              {t.columns.map((col, i) => (
                <th key={i} scope="col">
                  {txt(col)}
                </th>
              ))}
            </tr>
          )}
        </thead>
        <tbody>
          {t.rows.map((row, ri) => (
            <tr key={ri}>
              {(row?.length ? row : ['']).map((cell, ci) => ( // 빈 줄도 인쇄처럼 빈 칸 하나
                <Cell key={ci} cell={cell} href={ci === 0 ? safeHref(t.row_links[ri]) : null} />
              ))}
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

/** 잘린 줄 수 — 1 이상의 정수일 때만(저장된 true · 글 · 소수는 0). 서버 `_more` 와 같다. */
const moreOf = (t: ReportTable): number => (Number.isInteger(t.more) && t.more > 0 ? t.more : 0);

/** 새 연결 자료의 표들. 「외 n개」 옆 [창에서 보기]는 onOpen 이 있을 때만(인쇄 · Word 에는 없다). */
export function Tables({ blk, onOpen }: { blk: ReportBlock; onOpen?: () => void }) {
  return (
    <div className="rp-tables">
      {(blk.tables ?? []).map((t, i) => {
        const name = txt(t.caption) || blk.heading;
        return (
          <div key={i} className="rp-tbl">
            {t.caption && <p className="rp-tcap">{txt(t.caption)}</p>}
            {t.rows.length > 0 ? <OneTable t={t} name={name} /> : <p className="rp-muted">{txt(t.note) || EMPTY}</p>}
            {moreOf(t) > 0 && (
              <p className="rp-more">
                {`외 ${moreOf(t)}개 `}
                {onOpen && (
                  <button type="button" className="rp-mini-link" aria-label={`${name} 창에서 보기`} onClick={onOpen}>
                    창에서 보기
                  </button>
                )}
              </p>
            )}
            {t.rows.length > 0 && t.note && <p className="rp-tnote">{txt(t.note)}</p>}
          </div>
        );
      })}
    </div>
  );
}

/** 옛 KPI 카드 판(옛 화면 그대로). */
function KpiCards({ metrics }: { metrics: ReportBlock['metrics'] }) {
  return (
    <div className="rp-kpi-grid">
      {metrics.map((m, i) => (
        <div key={i} className="rp-kpi-card">
          <div className="rp-kpi-label">{txt(m.label)}</div>
          <div className="rp-kpi-val">{txt(m.value)}</div>
          {m.sub && <div className="rp-kpi-sub">{txt(m.sub)}</div>}
        </div>
      ))}
    </div>
  );
}

/** 옛 표(옛 화면 그대로) — 줄이 없으면 글, 글도 없으면 빈 글(lead 가 있으면 lead 만 — ⓒ). */
function OldTable({ blk }: { blk: ReportBlock }) {
  if (blk.table && blk.table.rows.length > 0) {
    return (
      <table className="rp-table" aria-label={blk.heading}>
        <thead>
          <tr>
            {blk.table.columns.map((col, i) => (
              <th key={i}>{txt(col)}</th>
            ))}
          </tr>
        </thead>
        <tbody>
          {blk.table.rows.map((row, ri) => (
            <tr key={ri}>
              {row.map((cell, ci) => (
                <td key={ci}>{txt(cell ?? '—')}</td>
              ))}
            </tr>
          ))}
        </tbody>
      </table>
    );
  }
  if (!blk.text && blk.lead) return null;
  return <p className="rp-muted">{blk.text || EMPTY}</p>;
}

/** 블록 하나의 본문: lead → (kpi) 카드 또는 ⓓ 글 → tables / 옛 표 / 글. memo — 다른 블록의 글 상자에 칠 때 이 블록(표)은
 *  다시 그리지 않는다(blk 는 고친 블록만 새 객체, onOpen 은 ReportsMain 이 고정). */
export const BlockBody = memo(function BlockBody({ blk, onOpen }: { blk: ReportBlock; onOpen?: () => void }) {
  const kpi = blk.block_kind === 'kpi';
  const hasTables = (blk.tables?.length ?? 0) > 0;
  const textOnly = kpi && blk.metrics.length === 0 && blk.text.trim() !== ''; // ⓓ
  return (
    <>
      <Lead blk={blk} />
      {kpi && !textOnly && <KpiCards metrics={blk.metrics} />}
      {hasTables && (kpi || blk.block_kind === 'table') && <Tables blk={blk} onOpen={onOpen} />}
      {textOnly && !hasTables && <p className="rp-muted">{blk.text}</p>}
      {blk.block_kind === 'table' && !hasTables && <OldTable blk={blk} />}
    </>
  );
});
