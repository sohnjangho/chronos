// ③ 간트·초안 밖 대상의 인쇄용 PDF: 대상마다 화면이 지금 부르는 자료를 ③ 에서만 읽어 쪽 묶음(PageSet)을 만든다.
// 읽는 동안 · 못 읽음 · 고를 것이 남음은 쪽 대신 그 글(note). 쪽 미리보기·인쇄는 PdfPreview 그대로.
import { useEffect, useMemo, useState } from 'react';
import { ApiError } from '../../../shared/api';
import { getCompare, type CompareOut } from '../../../shared/compare/compareApi';
import type { Target } from '../../../shared/export/open';
import { getProgress, type ProgressData } from '../../../shared/progress/progressApi';
import type { Source } from '../exportApi';
import type { Picks, State } from '../exportState';
import { useGanttView } from './GanttPages';
import { cpmPages } from './CpmPages';
import type { PageSet } from './PdfPreview';
import { comparePages, progressPages } from './OtherPages';
import { tablePages } from './TablePages';

/** 이 파일이 쪽을 만드는 대상(보고서는 ReportFrame, 간트·초안은 GanttPdf). */
export const OTHER: readonly Target[] = ['table', 'cpm', 'progress', 'compare'];

export const PICK_OTHER = '견줄 안을 ① 에서 고르세요';

export const LOADING = '미리보기 불러오는 중…';

/** key 가 있을 때만 load 로 읽는다(key 가 바뀌면 다시). 못 읽으면 서버 글. */
export function useLoad<T>(key: string | null, load: () => Promise<T>): { data: T | null; error: string | null } {
  const [st, setSt] = useState<{ key: string | null; data: T | null; error: string | null }>({ key: null, data: null, error: null });
  useEffect(() => {
    if (!key) return;
    let live = true;
    load()
      .then((data) => live && setSt({ key, data, error: null }))
      .catch((e: unknown) => live && setSt({ key, data: null, error: e instanceof ApiError ? e.message : '자료를 읽지 못했습니다.' }));
    return () => {
      live = false;
    };
  }, [key]); // load 는 key 로 정해진다
  return st.key === key ? st : { data: null, error: null };
}

/** 대상의 쪽 묶음. on 일 때만 읽는다. set 이 없으면 note(읽는 중 · 못 읽음 · 고를 것). */
export function useOtherSet(src: Source, s: State, picks: Picks, name: string, on: boolean): { set: PageSet | null; note?: string } {
  const t = s.target;
  const live = on && src.kind === 'schedule' && OTHER.includes(t);
  const sched = useGanttView(src, live && (t === 'table' || t === 'cpm'));
  const unit = s.open.unit ?? 'week'; // 공정률 단위는 여는 인자(화면의 것), 없으면 주
  const prog = useLoad<ProgressData>(live && t === 'progress' ? `${src.id}:${unit}` : null, () => getProgress(src.id, unit));
  const { base, other } = picks; // 비교의 두 안(① 에서 고른 것 — 여는 인자 base·other 가 처음 값)
  const cmp = useLoad<CompareOut>(live && t === 'compare' && other ? `${src.id}:${base}:${other}` : null, () => getCompare(src.id, base, other!));
  const set = useMemo(() => {
    if (!live) return null;
    if (t === 'table' && sched.view) return tablePages(sched.view, s);
    if (t === 'cpm' && sched.view) return cpmPages(sched.view, s);
    if (t === 'progress' && prog.data) return progressPages(prog.data, name, s);
    if (t === 'compare' && other && cmp.data) return comparePages(cmp.data, name, s);
    return null;
  }, [live, t, sched.view, prog.data, other, cmp.data, name, s]);
  if (!live) return { set: null };
  if (t === 'compare' && !other) return { set: null, note: PICK_OTHER };
  return set ? { set } : { set: null, note: sched.error ?? prog.error ?? cmp.error ?? LOADING };
}
