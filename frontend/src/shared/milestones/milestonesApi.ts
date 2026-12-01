// 마일스톤 창 읽기 API: GET /api/schedules/{id}/milestones. 모양은 서버 MilestonesOut 그대로
// (backend/app/programs/milestones/schemas.py). 약속 대비·상태·글·「왜」·요약은 모두 서버 계산값이다 — 화면은 다시 세지 않는다.
// 날짜는 YYYY-MM-DD, 약속 대비·여유는 근무일, 남은 날은 달력 날.
import { api } from '../api';

/** 약속 종류. plan = 기준 계획(약속 조건이 없는 마일스톤). */
export type PromiseKind = 'finish_by' | 'milestone_by' | 'start_on' | 'plan';
/** late 늦을 전망 · tight 빠듯함(약속에만) · ok 지킬 전망 · done 끝남 · planned 예정(약속일 없음). */
export type Status = 'late' | 'tight' | 'ok' | 'done' | 'planned';

/** 「왜」의 이르는 작업 한 줄. */
export interface ChainItem {
  id: string;
  name: string;
  start: string;
  finish: string;
  done: boolean;
  critical: boolean;
}

/** 일정에 반영된 지연 기록 한 줄. date = 지연 시작일. */
export interface DelayLine {
  activity_id: string;
  name: string;
  days: number;
  cause: string;
  date: string;
}

export interface Why {
  promise: string | null;
  forecast: string;
  delta: number | null;
  plan: string | null;
  violated: boolean;
  plan_note: string | null;
  chain: ChainItem[];
  delays: DelayLine[];
  /** 아직 일정에 반영하지 않은 지연 수와 그 작업 이름. */
  open_count: number;
  open_names: string[];
}

export interface MilestoneRow {
  id: string;
  name: string;
  /** 맨 위 WBS 코드(없으면 ""). */
  group: string;
  kind: PromiseKind;
  kind_label: string;
  promise: string | null;
  /** 지금 예상일(끝났으면 실적). */
  forecast: string;
  done: boolean;
  delta: number | null;
  /** 기준일에서 약속일까지 달력 날. 끝났거나 약속일이 없으면 null. */
  days_left: number | null;
  plan: string | null;
  critical: boolean;
  status: Status;
  status_text: string;
  glyph: string;
  violated: boolean;
  /** 60자로 자른 까닭(전체는 reason_full). */
  reason: string;
  reason_full: string;
  why: Why;
}

export interface MilestoneGroup {
  code: string;
  name: string;
  total: number;
  late: number;
  tight: number;
}

export interface Summary {
  /** none = 마일스톤 없음 · plan = 약속이 없어 기준 계획과 견줌. */
  basis: 'promise' | 'plan' | 'none';
  total: number;
  remaining: number;
  keeping: number;
  late: number;
  tight: number;
  done: number;
  done_late: number;
  tone: 'late' | 'tight' | 'ok' | 'done' | 'none';
  headline: string;
  detail: string | null;
  /** 한 문장·「왜」 상자가 말하는 줄 id(없으면 null). 화면은 다시 고르지 않는다. */
  focus_id: string | null;
}

export interface MilestonesData {
  schedule_id: number;
  name: string;
  version: number;
  data_date: string;
  /** 일정에 Data Date 가 없어 서버가 오늘로 가정했다. */
  data_date_assumed: boolean;
  span: { start: string; finish: string };
  many: boolean;
  summary: Summary;
  /** 표의 상태 칩 — 모든 줄(planned 는 all 에만). */
  counts: { all: number; late: number; tight: number; ok: number; done: number };
  groups: MilestoneGroup[];
  /** 서버 차례(늦을 전망 → 빠듯함 → 지킬 전망 → 예정 → 끝남). */
  rows: MilestoneRow[];
}

export const getMilestones = (id: number) => api<MilestonesData>(`/api/schedules/${id}/milestones`);
