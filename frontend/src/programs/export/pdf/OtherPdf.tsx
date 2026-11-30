// ③ 간트·초안 밖 대상의 인쇄용 PDF: 대상마다 화면이 지금 부르는 자료를 ③ 에서만 읽어 쪽 묶음(PageSet)을 만든다.
// 읽는 동안 · 못 읽음 · 고를 것이 남음은 쪽 대신 그 글(note). 쪽 미리보기·인쇄는 PdfPreview 그대로.
import { useMemo } from 'react';
import type { Target } from '../../../shared/export/open';
import type { Source } from '../exportApi';
import type { Picks, State } from '../exportState';
import { useGanttView } from './GanttPages';
import { cpmPages } from './CpmPages';
import type { PageSet } from './PdfPreview';
import { tablePages } from './TablePages';

/** 이 파일이 쪽을 만드는 대상(보고서는 ReportFrame, 간트·초안은 GanttPdf). */
export const OTHER: readonly Target[] = ['table', 'cpm'];

export const LOADING = '미리보기 불러오는 중…';

/** 대상의 쪽 묶음. on 일 때만 읽는다. set 이 없으면 note(읽는 중 · 못 읽음 · 고를 것). */
export function useOtherSet(src: Source, s: State, _picks: Picks, _name: string, on: boolean): { set: PageSet | null; note?: string } {
  const t = s.target;
  const live = on && src.kind === 'schedule' && OTHER.includes(t);
  const sched = useGanttView(src, live && (t === 'table' || t === 'cpm'));
  const set = useMemo(() => {
    if (!live) return null;
    if (t === 'table' && sched.view) return tablePages(sched.view, s);
    if (t === 'cpm' && sched.view) return cpmPages(sched.view, s);
    return null;
  }, [live, t, sched.view, s]);
  if (!live) return { set: null };
  return set ? { set } : { set: null, note: sched.error ?? LOADING };
}
