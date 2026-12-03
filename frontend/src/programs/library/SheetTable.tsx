// 시트·표 미리 보기: 서버가 줄마다 칸을 " | " 로 이어 보낸 글을 표로 그린다. 칸은 글(React 자식)로만 넣는다.

// 서버(extract.py)는 칸 안의 " | " 를 따로 막지 않으므로, 칸 글에 " | " 가 있으면 칸이 갈라져 보인다 — 구분할 길이 없어 추측하지 않는다.
const SEP = ' | ';

const cell = (c: string) => <div className="lib-sheet-cell">{c}</div>;

/** 첫 칸 둘 이상 줄 앞의 한 칸 줄은 제목 글, 그 줄부터는 모두 한 표(머리는 그 첫 줄). 뒤의 한 칸 줄은 구역 줄. */
export default function SheetTable({ lines }: { lines: string[] }) {
  const first = lines.findIndex((l) => l.includes(SEP));
  const titles = first < 0 ? lines : lines.slice(0, first);
  const rows = first < 0 ? [] : lines.slice(first).map((l) => l.split(SEP));
  const width = Math.max(0, ...rows.map((r) => r.length));
  const [head, ...body] = rows;
  return (
    <>
      {titles.map((t, i) => <p key={i} className="lib-sheet-line">{t}</p>)}
      {head && (
        <div className="lib-sheet-scroll" role="region" tabIndex={0} aria-label="표 미리 보기 — 가로로 밀 수 있습니다">
          <table className="lib-sheet-table">
            <thead>
              <tr>{Array.from({ length: width }, (_, i) => <th key={i}>{cell(head[i] ?? '')}</th>)}</tr>
            </thead>
            <tbody>
              {body.map((r, i) =>
                r.length === 1 ? (
                  <tr key={i} className="lib-sheet-section"><td colSpan={width}>{cell(r[0])}</td></tr>
                ) : (
                  <tr key={i}>{Array.from({ length: width }, (_, j) => <td key={j}>{cell(r[j] ?? '')}</td>)}</tr>
                ),
              )}
            </tbody>
          </table>
        </div>
      )}
    </>
  );
}
