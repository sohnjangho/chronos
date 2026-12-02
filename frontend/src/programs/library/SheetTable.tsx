// 시트·표 미리 보기: 서버가 줄마다 칸을 " | " 로 이어 보낸 글을 표로 그린다. 칸은 글(React 자식)로만 넣는다.
import type { ReactNode } from 'react';

// 서버(extract.py)는 칸 안의 " | " 를 따로 막지 않으므로, 칸 글에 " | " 가 있으면 칸이 갈라져 보인다 — 구분할 길이 없어 추측하지 않는다.
const SEP = ' | ';

type Block = { t: 'text'; line: string } | { t: 'table'; rows: string[][] };

function toBlocks(lines: string[]): Block[] {
  const out: Block[] = [];
  for (const line of lines) {
    const cells = line.split(SEP);
    if (cells.length < 2) {
      out.push({ t: 'text', line });
      continue;
    }
    const last = out[out.length - 1];
    if (last?.t === 'table') last.rows.push(cells);
    else out.push({ t: 'table', rows: [cells] });
  }
  return out;
}

function Table({ rows }: { rows: string[][] }) {
  const width = Math.max(...rows.map((r) => r.length));
  const pad = (r: string[]) => Array.from({ length: width }, (_, i) => r[i] ?? '');
  const [head, ...body] = rows.map(pad);
  return (
    <div
      className="lib-sheet-scroll"
      role="region"
      tabIndex={0}
      aria-label="표 미리 보기 — 가로로 밀 수 있습니다"
    >
      <table className="lib-sheet-table">
        <thead>
          <tr>{head.map((c, i) => <th key={i}>{c}</th>)}</tr>
        </thead>
        <tbody>
          {body.map((r, i) => <tr key={i}>{r.map((c, j) => <td key={j}>{c}</td>)}</tr>)}
        </tbody>
      </table>
    </div>
  );
}

export default function SheetTable({ lines }: { lines: string[] }): ReactNode {
  return toBlocks(lines).map((b, i) =>
    b.t === 'text' ? <p key={i} className="lib-sheet-line">{b.line}</p> : <Table key={i} rows={b.rows} />,
  );
}
