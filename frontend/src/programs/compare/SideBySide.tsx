// 좌우 비교: 기준·비교 간트를 같은 척도로 나란히. 두 판의 세로 스크롤이 맞물린다.
// 그림은 shared/compare/SideBySideSvg — 여기서는 왼쪽 판의 폭을 재고 두 판의 스크롤을 맞물린다.
import { useRef } from 'react';
import type { CompareOut, RowOut } from '../../shared/compare/compareApi';
import { SideBySideSvg } from '../../shared/compare/SideBySideSvg';
import { useWidth } from './useWidth';

export default function SideBySide({ data, rows }: { data: CompareOut; rows: RowOut[] }) {
  const left = useWidth<HTMLDivElement>(600);
  const right = useRef<HTMLDivElement>(null);
  const panes = [left.ref, right];
  // 옮겨 준 판: 그 판에서 돌아오는 스크롤 한 번은 다시 옮기지 않는다(끝에서 값이 맞춰져도 서로 밀고 당기지 않게).
  // 브라우저는 그 스크롤을 다음 그림 전에 알리므로 한 프레임 뒤에는 표를 지운다.
  const syncing = useRef<0 | 1 | null>(null);
  const sync = (from: 0 | 1) => () => {
    if (syncing.current === from) {
      syncing.current = null;
      return;
    }
    const a = panes[from].current;
    const b = panes[1 - from].current;
    if (!a || !b || b.scrollTop === a.scrollTop) return;
    const to = (1 - from) as 0 | 1;
    syncing.current = to;
    b.scrollTop = a.scrollTop;
    requestAnimationFrame(() => {
      if (syncing.current === to) syncing.current = null;
    });
  };
  return <SideBySideSvg data={data} rows={rows} width={left.width} panes={[{ ref: left.ref, onScroll: sync(0) }, { ref: right, onScroll: sync(1) }]} />;
}
