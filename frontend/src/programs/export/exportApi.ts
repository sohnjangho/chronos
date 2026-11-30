// 내보내기 API — 서버(app/programs/export/schemas.py) 모양 그대로. 일정의 길과 초안의 길은 앞 주소만 다르다.
import { api } from '../../shared/api';
import { reviewApi } from '../../shared/draftReview';
import { getSchedule } from '../../shared/schedule/scheduleApi';
import type { Format, Target } from '../../shared/export/open';

export interface FormatState { on: boolean; reason: string | null }
export interface OptionsOut { schedule_id: number | null; draft_id: number | null; name: string; version: number | null; activities: number;
  targets: { target: Target; label: string; group: string; formats: Record<Format, FormatState> }[]; source: { file_name: string; sheet: string | null } | null }

export type Source = { kind: 'schedule'; id: number } | { kind: 'draft'; id: number };

/** '/api/schedules/3/export' | '/api/drafts/7/export' */
export const base = (src: Source): string => (src.kind === 'schedule' ? `/api/schedules/${src.id}/export` : `/api/drafts/${src.id}/export`);

/** 일곱 대상 × 네 형식의 켜짐/꺼짐과 까닭(화면은 까닭 글을 그대로 보인다). */
export const getOptions = (src: Source): Promise<OptionsOut> => api<OptionsOut>(`${base(src)}/options`);

const earliest = (dates: (string | null | undefined)[]) => dates.filter((d): d is string => !!d).sort()[0];

/** 「직접 고르기」 기간의 처음 값: 일정(또는 초안)의 시작(가장 이른 작업 시작 — 실적이 있으면 실적)·완료일. 읽지 못하면 null. */
export async function spanOf(src: Source): Promise<{ start: string; end: string } | null> {
  try {
    if (src.kind === 'schedule') {
      const v = await getSchedule(src.id);
      const start = earliest(v.activities.map((a) => a.actual_start ?? a.es));
      return start ? { start, end: v.finish } : null;
    }
    const r = await reviewApi.get(src.id);
    const start = earliest(r.rows.filter((x) => !x.removed).map((x) => x.start));
    return start ? { start, end: r.summary.finish } : null;
  } catch {
    return null;
  }
}
