// 자료함 세 칸(분류 · 목록 · 상세)이 창 폭에 맞게 놓이는 방식을 정한다. 창 폭(뷰포트 아님)만 본다.
import { MIN_DETAIL_WIDTH } from './useDetailWidth';
import { useWidth } from './useWidth';

export const FACET_WIDTH = 210;
export const SPLITTER_WIDTH = 5;
export const MIN_LIST_WIDTH = 260;

export interface DetailLayout {
  /** side: 세 칸 나란히 · single: 목록과 상세가 한 칸을 번갈아 차지 */
  mode: 'side' | 'single';
  /** 분류 칸을 실제로 그릴지(사용자가 연 상태여도 좁으면 자동으로 접힘) */
  facetsShown: boolean;
  /** 상세 칸에 적용할 폭(저장된 선호 폭은 건드리지 않음) */
  detailWidth: number;
  /** 상세 칸이 가질 수 있는 가장 넓은 폭(끌어서 고를 수 있는 상한) */
  availWidth: number;
}

export function computeDetailLayout(bodyWidth: number, facetsOpen: boolean, preferred: number): DetailLayout {
  const room = (facets: boolean) => bodyWidth - (facets ? FACET_WIDTH : 0) - SPLITTER_WIDTH - MIN_LIST_WIDTH;
  for (const facets of facetsOpen ? [true, false] : [false]) {
    const avail = room(facets);
    if (avail >= MIN_DETAIL_WIDTH) {
      return { mode: 'side', facetsShown: facets, detailWidth: Math.min(preferred, avail), availWidth: avail };
    }
  }
  return { mode: 'single', facetsShown: facetsOpen && bodyWidth - FACET_WIDTH >= MIN_LIST_WIDTH, detailWidth: 0, availWidth: 0 };
}

// 창(뷰포트가 아님)의 폭을 재서 배치를 정한다. 재지 못하는 환경(시험)에서는 넉넉한 폭.
export function useBodyLayout(facetsOpen: boolean, preferred: number) {
  const { ref: bodyRef, width } = useWidth<HTMLDivElement>(1600);
  const layout = computeDetailLayout(width, facetsOpen, preferred);
  // 분류를 나란히 놓을 수 있는 창인지(저장된 토글과 무관)
  const fits = computeDetailLayout(width, true, preferred).facetsShown;
  return { bodyRef, layout, single: layout.mode === 'single', fits };
}
