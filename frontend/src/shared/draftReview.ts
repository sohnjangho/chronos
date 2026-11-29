// 초안 검토 API(backend/app/programs/drafts) — 대화 결과 카드와 「초안 검토」 창이 같이 쓴다(프로그램끼리 import 하지 않으므로 여기).
// 칸 이름은 서버(schemas.py 의 ReviewOut·RowOut·SummaryOut, agent/review.py 의 Edits) 그대로다. 날짜는 "YYYY-MM-DD".
import { api } from './api';

export type DraftStatus = 'open' | 'waiting' | 'saved';

export interface Row {
  id: string;
  name: string;
  wbs: string;
  kind: string;
  removed: boolean;
  /** 작업이고 빼도 작업이 하나 이상 남는다(뺀 줄은 되돌릴 수 있으니 true). */
  removable: boolean;
  /** 생성 때 꼭 넣으라고 한 작업. */
  required: boolean;
  critical: boolean;
  base_start: string;
  base_finish: string;
  /** 고친 뒤(뺀 작업은 null). */
  start: string | null;
  finish: string | null;
  /** 종료가 밀린 근무일(+) / 당겨진(−). */
  shift: number;
  start_pin: string | null;
  finish_pin: string | null;
  /** 못 박은 날보다 늦은 근무일(지킬 수 없음), 아니면 null. */
  start_late: number | null;
  finish_late: number | null;
  start_note: string | null;
}

export interface Summary {
  base_finish: string;
  finish: string;
  finish_shift: number;
  /** 마일스톤을 포함한 모든 액티비티 수. */
  base_count: number;
  count: number;
  pinned: number;
  unmet: number;
  critical: number;
}

/** 초안 자신의 못 박기 위에 얹는 고침: 날짜 = 못 박기, null = 풀기, 없음 = 초안 그대로. */
export interface Edits {
  removed: string[];
  start_pins: Record<string, string | null>;
  finish_pins: Record<string, string | null>;
}

export interface WbsNode {
  code: string;
  name: string;
  parent: string | null;
}

export interface Review {
  draft_id: number;
  status: DraftStatus;
  schedule_id: number | null;
  chat_session_id: number | null;
  domain: string;
  level: string;
  title: string;
  wbs: WbsNode[];
  rows: Row[];
  summary: Summary;
  violations: string[];
  notes: string[];
  edits: Edits;
  /** 같은 대화에서 이 초안 뒤에 만든 가장 새 초안(에이전트가 맞춰 만든 것 등). 없으면 null. */
  newer_draft_id: number | null;
  /** 이 초안의 대화에서 지금 턴이 돌고 있는가(대화 상세의 running 과 같은 출처). 대화가 없으면 false. */
  chat_running: boolean;
}

/** 저장 요청 단추 글. 서버 문(backend/app/agent/gates.py 의 SAVE_BUTTON)이 이 글로 온 턴에서만 저장을 요청한다. */
export const saveText = (draftId: number) => `초안(#${draftId})을 이대로 저장 요청해 줘.`;

/** [에이전트에게 맞춰 달라고 하기] 단추 글(서버는 gates.py 의 FIT_BUTTON 으로 알아본다). 지시문(system.md)이 이 글이 오면 그 초안을 바탕으로 고치게 한다. */
export const fitText = (draftId: number) => `초안(#${draftId})의 지킬 수 없는 날짜와 남은 위반을 맞춰 줘.`;

export const reviewApi = {
  get: (id: number) => api<Review>(`/api/drafts/${id}/review`),
  put: (id: number, edits: Edits) => api<Review>(`/api/drafts/${id}/review`, { method: 'PUT', body: JSON.stringify(edits) }),
};
