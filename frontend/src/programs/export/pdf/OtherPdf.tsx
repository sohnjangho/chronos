// ③ 간트·초안 밖 대상의 인쇄용 PDF: 대상마다 화면이 지금 부르는 자료를 ③ 에서만 읽어 쪽 묶음(PageSet)을 만든다.
// 읽는 동안 · 못 읽음 · 고를 것이 남음은 쪽 대신 그 글(note). 쪽 미리보기·인쇄는 PdfPreview 그대로.
import { useMemo } from 'react';
import { getCompare, type CompareOut } from '../../../shared/compare/compareApi';
import type { Target } from '../../../shared/export/open';
import { getMilestones, type MilestonesData } from '../../../shared/milestones/milestonesApi';
import { getProgress, type ProgressData } from '../../../shared/progress/progressApi';
import type { Source } from '../exportApi';
import type { Picks, State } from '../exportState';
import { useGanttView } from './GanttPages';
import { cpmPages } from './CpmPages';
import { milestonePages } from './MilestonePages';
import type { PageSet } from './PdfPreview';
import { comparePages, progressPages } from './OtherPages';
import { tablePages } from './TablePages';
import { useLoad } from './useLoad';

/** 이 파일이 쪽을 만드는 대상(보고서는 ReportFrame, 간트·초안은 GanttPdf). */
export const OTHER: readonly Target[] = ['table', 'cpm', 'progress', 'compare', 'milestones'];

export const PICK_OTHER = '견줄 안을 ① 에서 고르세요';

export const LOADING = '미리보기 불러오는 중…';

/** 대상의 쪽 묶음. on 일 때만 읽는다. set 이 없으면 note(읽는 중 · 못 읽음 · 고를 것). recheck: 그 대상의 자료를 [인쇄] 전에 다시 견준다(useLoad). */
export function useOtherSet(src: Source, s: State, picks: Picks, name: string, on: boolean): { set: PageSet | null; note?: string; recheck?(): Promise<boolean> } {
  const t = s.target;
  const live = on && src.kind === 'schedule' && OTHER.includes(t);
  const sched = useGanttView(src, live && (t === 'table' || t === 'cpm'));
  const unit = s.open.unit ?? 'week'; // 진도율 단위는 여는 인자(화면의 것), 없으면 주
  const prog = useLoad<ProgressData>(live && t === 'progress' ? `${src.id}:${unit}` : null, () => getProgress(src.id, unit));
  const { base, other } = picks; // 비교의 두 안(① 에서 고른 것 — 여는 인자 base·other 가 처음 값)
  const cmp = useLoad<CompareOut>(live && t === 'compare' && other ? `${src.id}:${base}:${other}` : null, () => getCompare(src.id, base, other!));
  const ms = useLoad<MilestonesData>(live && t === 'milestones' ? `${src.id}:ms` : null, () => getMilestones(src.id));
  const set = useMemo(() => {
    if (!live) return null;
    if (t === 'table' && sched.view) return tablePages(sched.view, s);
    if (t === 'cpm' && sched.view) return cpmPages(sched.view, s);
    if (t === 'progress' && prog.data) return progressPages(prog.data, name, s);
    if (t === 'compare' && other && cmp.data) return comparePages(cmp.data, name, s);
    if (t === 'milestones' && ms.data) return milestonePages(ms.data, s);
    return null;
  }, [live, t, sched.view, prog.data, other, cmp.data, ms.data, name, s]);
  if (!live) return { set: null };
  if (t === 'compare' && !other) return { set: null, note: PICK_OTHER };
  const recheck = t === 'progress' ? prog.recheck : t === 'compare' ? cmp.recheck : t === 'milestones' ? ms.recheck : sched.recheck;
  return set ? { set, recheck } : { set: null, note: sched.error ?? prog.error ?? cmp.error ?? ms.error ?? LOADING };
}
