// 내보내기 API — 서버(app/programs/export/schemas.py) 모양 그대로. 일정의 길과 초안의 길은 앞 주소만 다르다.
import { api, failure, networkError, requestHeaders } from '../../shared/api';
import { reviewApi } from '../../shared/draftReview';
import { getSchedule, type ScheduleView } from '../../shared/schedule/scheduleApi';
import type { Format, Target } from '../../shared/export/open';
import { picksOf, type Picks, type State } from './exportState';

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

// ---- 엑셀(설계 4절): 서버가 만든 「책」을 미리보기(앞 50줄 + 전체 줄 수)와 파일이 함께 쓴다 ----

export interface BookPreview { token: string; file_name: string; notes: string[]; all_sheets: string[];
  sheets: { name: string; widths: number[]; head_rows: number; total_rows: number; rows: { v: string | number | null; k: 'text' | 'number' | 'date' | 'blank'; fill: string | null; bold: boolean }[][] }[] }

/**
 * BookIn 모양(target · options · unit · base · other). 초안 길은 target 을 보지 않으므로 'gantt'.
 * 스케줄표의 칸은 스케줄표 자리의 칸(스케줄표에서 연 보이는 칸 · ② 에서 고른 것 — 없으면 null = 서버 기본 칸). 공정률 단위는 여는 인자(없으면 주). 비교는 ① 에서 고른 두 안.
 */
export function bookBody(s: State, picks: Picks = picksOf(s.open)): object {
  const o = s.options;
  return {
    target: s.target === 'draft' ? 'gantt' : s.target,
    options: { sheets: o.sheets, bar_unit: o.barUnit, use_plan: o.usePlan, columns: s.target === 'table' && o.columns.table.length ? o.columns.table : null, file_name: o.fileName },
    unit: s.open.unit ?? 'week',
    base: picks.base,
    other: picks.other,
  };
}

export const previewBook = (src: Source, body: object): Promise<BookPreview> => api<BookPreview>(`${base(src)}/book/preview`, { method: 'POST', body: JSON.stringify(body) });

// ---- 인쇄용 PDF(설계 5절): 쪽은 화면이 그린다 — 서버는 초안의 보기 자료와 인쇄 기록만 ----

/** 초안의 일정 보기 자료(검토 계산 그대로 — id 0 · 버전 0). */
export const getDraftView = (id: number): Promise<ScheduleView> => api<ScheduleView>(`/api/drafts/${id}/export/view`);

/** [인쇄]를 눌렀다는 기록(접속 기록 한 줄). 초안 길은 target 을 보지 않는다. */
export const postPrinted = (src: Source, target: Target): Promise<void> =>
  api<void>(`${base(src)}/printed`, { method: 'POST', body: JSON.stringify({ target, format: 'pdf' }) });

/** 보고서 본문(서버가 지금 인쇄에 쓰는 html 그대로 — 보고서 화면의 [인쇄]와 같은 GET). 미리보기의 쪽 틀 안에 놓는다. */
export async function getReportHtml(scheduleId: number, reportId: number): Promise<string> {
  const { headers, token } = requestHeaders({ method: 'GET' }, true);
  const res = await fetch(`/api/schedules/${scheduleId}/reports/${reportId}/export?format=html`, { headers }).catch(() => {
    throw networkError();
  });
  if (!res.ok) throw await failure(res, token);
  return res.text();
}

// ---- 원본 양식(설계 6절): 가져왔던 원본 시트(상한이 걸린 격자)와 자르지 않은 고칠 목록 — 미리보기와 파일이 같은 목록 ----

/** 고칠 칸 하나. kind: change(새 값으로) · append(덧붙는 줄의 칸) · formula(수식 — 적지 않음) · kept(그대로 둠 — 까닭은 note). */
export interface OriginalEdit { row: number; col: number; field: string; kind: 'change' | 'append' | 'formula' | 'kept'; old: string; new: string; activity_id: string; name: string; note: string | null }
export interface OriginalPreview {
  token: string; file_name: string; sheet: string | null; sheets: string[];
  width: number; rows: { n: number; cells: string[] }[]; merges: number[][]; // 병합 [첫 행, 첫 열, 끝 행, 끝 열] — 끝은 격자 밖일 수 있다
  data_start: number | null; // 연결된 시트의 자료 시작 줄(그 위가 머리) — 다른 시트 탭은 null
  edits: OriginalEdit[]; appended: { row: number; activity_id: string; name: string }[]; not_appended: { activity_id: string; name: string }[];
  missing: { row: number; activity_id: string | null; name: string }[]; notes: string[];
  counts: Record<'changed' | 'appended' | 'missing' | 'formula' | 'kept' | 'not_appended', number>; summary: string;
}
export interface OriginalBody { target: Target; options: { use_plan: boolean; append: boolean }; sheet: string | null }

/** OriginalIn 모양. sheet: 볼 시트(null = 연결된 시트). 「바뀐 줄만 보기」는 화면만의 옵션이라 싣지 않는다. */
export const originalBody = (s: State, sheet: string | null): OriginalBody => ({ target: s.target, options: { use_plan: s.options.usePlan, append: s.options.append }, sheet });

export const previewOriginal = (src: Source, body: OriginalBody): Promise<OriginalPreview> =>
  api<OriginalPreview>(`${base(src)}/original/preview`, { method: 'POST', body: JSON.stringify(body) });
