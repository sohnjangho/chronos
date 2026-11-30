// 내보내기 API — 서버(app/programs/export/schemas.py) 모양 그대로. 일정의 길과 초안의 길은 앞 주소만 다르다.
import { api } from '../../shared/api';
import type { Format, Target } from '../../shared/export/open';

export interface FormatState { on: boolean; reason: string | null }
export interface OptionsOut { schedule_id: number | null; draft_id: number | null; name: string; version: number | null; activities: number;
  targets: { target: Target; label: string; group: string; formats: Record<Format, FormatState> }[]; source: { file_name: string; sheet: string | null } | null }

export type Source = { kind: 'schedule'; id: number } | { kind: 'draft'; id: number };

/** '/api/schedules/3/export' | '/api/drafts/7/export' */
export const base = (src: Source): string => (src.kind === 'schedule' ? `/api/schedules/${src.id}/export` : `/api/drafts/${src.id}/export`);

/** 일곱 대상 × 네 형식의 켜짐/꺼짐과 까닭(화면은 까닭 글을 그대로 보인다). */
export const getOptions = (src: Source): Promise<OptionsOut> => api<OptionsOut>(`${base(src)}/options`);
