// 초안 검토 API(backend/app/programs/drafts) — 대화 결과 카드와 「초안 검토」 창이 같이 쓴다(프로그램끼리 import 하지 않으므로 여기).
// 칸 이름은 서버(schemas.py 의 ReviewOut·RowOut·SummaryOut·ReadOut·RelationOut·ActivityOut·ProposalsOut·LinkOut,
// agent/review.py 의 Edits) 그대로다. 날짜는 "YYYY-MM-DD". 제안의 이름·까닭은 LLM 이 쓴 글이라 글로만 보인다.
import { api } from './api';

export type DraftStatus = 'open' | 'waiting' | 'saved';

/** 판독 값(사진·PDF 에서 읽었거나 눈금 머리글 기준으로 정한 것). 없는 값은 null. */
export interface ReadValues {
  od: number | null;
  start: string | null;
  finish: string | null;
  /** 표 파일에서 LLM 이 해석한 칸이면 {칸 이름(od·start·finish): 원본 칸 글(한 줄·잘린 글)}. 아니면 null(없을 수도). */
  interpreted?: Record<string, string> | null;
}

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
  /** 판독한 초안의 그 작업 판독 값. 아니면 null. */
  read: ReadValues | null;
  /** 빠진 작업 제안을 켜서 넣은 작업(빼기는 「제안」 띠에서). */
  proposed: boolean;
}

export interface Summary {
  base_finish: string;
  finish: string;
  finish_shift: number;
  /** 마일스톤을 포함한 초안의 모든 액티비티 수(켠 제안 작업은 들지 않는다). */
  base_count: number;
  /** 고친 뒤(켠 제안 작업 포함). */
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
  /** 끈 선후 관계 제안 id(기본은 모두 켜짐). */
  relations_off: string[];
  /** 켠 빠진 작업 제안 id(기본은 모두 꺼짐). */
  activities_on: string[];
}

/** 선후 관계 제안 한 줄. */
export interface RelationProposal {
  id: string;
  pred: string;
  succ: string;
  pred_name: string;
  succ_name: string;
  type: string;
  lag: number;
  reason: string;
  /** relations_off 에 없다. */
  on: boolean;
  /** false = 한쪽 작업을 빼서 넣을 수 없음. */
  usable: boolean;
}

/** 빠진 작업 제안 한 줄. */
export interface ActivityProposal {
  id: string;
  name: string;
  wbs: string;
  od: number;
  /** where 가 기댄 쪽: after | before. */
  anchor: string;
  /** 기댄 작업(anchor 쪽)의 id — 그 작업을 뺐어도 그대로. */
  anchor_id: string;
  /** 「{after 이름} 뒤」 | 「{before 이름} 앞」. */
  where: string;
  reason: string;
  on: boolean;
  /** 꺼진 것: 이것 하나를 켰을 때 완료가 밀리는 근무일. 켜졌거나 켤 수 없으면 null. */
  effect: number | null;
}

export interface Proposals {
  relations: RelationProposal[];
  activities: ActivityProposal[];
  /** 맞지 않아 버린 제안 수. */
  discarded: number;
}

/** 지금 일정에 들어간 제안 관계. */
export interface Link {
  id: string;
  pred: string;
  succ: string;
  type: string;
  lag: number;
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
  /** 파일에서 가져온 초안. */
  imported: boolean;
  /** 가져온 초안의 제안. 생성 초안은 null. */
  proposals: Proposals | null;
  /** 지금 일정에 들어간 제안 관계(생성 초안은 []). */
  links: Link[];
}

/** 저장 요청 단추 글. 서버 문(backend/app/agent/gates.py 의 SAVE_BUTTON)이 이 글로 온 턴에서만 저장을 요청한다. */
export const saveText = (draftId: number) => `초안(#${draftId})을 이대로 저장 요청해 줘.`;

/** [에이전트에게 맞춰 달라고 하기] 단추 글(서버는 gates.py 의 FIT_BUTTON 으로 알아본다). 지시문(system.md)이 이 글이 오면 그 초안을 바탕으로 고치게 한다. */
export const fitText = (draftId: number) => `초안(#${draftId})의 지킬 수 없는 날짜와 남은 위반을 맞춰 줘.`;

export const reviewApi = {
  get: (id: number) => api<Review>(`/api/drafts/${id}/review`),
  put: (id: number, edits: Edits) => api<Review>(`/api/drafts/${id}/review`, { method: 'PUT', body: JSON.stringify(edits) }),
};
