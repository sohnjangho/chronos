// 마일스톤 추적 읽기 API: GET /api/schedules/{id}/milestones. 모양은 서버 MilestonesOut 그대로
// (backend/app/programs/milestones/schemas.py). 기한 대비·Plan 대비·상태·글·지연 분석·요약은 모두 서버 계산값이다 — 화면은 다시 세지 않는다.
// 날짜는 YYYY-MM-DD, 기한 대비·Plan 대비·여유는 근무일, 잔여일은 달력일.
import { api } from '../api';

/** 기한 종류. plan = Plan(날짜 조건이 없는 마일스톤 — Plan 과 비교한다). */
export type PromiseKind = 'finish_by' | 'milestone_by' | 'start_on' | 'plan';
/** late 지연 전망 · tight 여유 부족(기한 줄에만) · ok 기한 내/계획 내 · done 완료 · planned Plan 없음(견줄 날 없음). */
export type Status = 'late' | 'tight' | 'ok' | 'done' | 'planned';

/** 지연 분석의 선행 작업 경로 한 줄. */
export interface ChainItem {
  id: string;
  name: string;
  start: string;
  finish: string;
  done: boolean;
  critical: boolean;
}

/** 일정에 반영된 지연 사건 한 줄. date = 지연 시작일(발생). */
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
  /** 열린(예측에 아직 반영 안 된) 지연 사건 수와 그 작업 이름. */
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
  /** 상태를 정한 견주는 날(기한이 있으면 기한, 없으면 Plan) — 차트의 ◇ · 상태 · 지연 분석이 쓴다. 표의 칸은 deadline · plan. */
  promise: string | null;
  /** 예측(완료했으면 실적). */
  forecast: string;
  done: boolean;
  /** promise 와 견준 근무일 차이(상태를 정한 차이). */
  delta: number | null;
  /** 기준일에서 기한까지 달력일. 완료했거나 기한이 없으면 null. */
  days_left: number | null;
  plan: string | null;
  critical: boolean;
  status: Status;
  status_text: string;
  glyph: string;
  violated: boolean;
  /** 60자로 자른 사유(전체는 reason_full). */
  reason: string;
  reason_full: string;
  why: Why;
  /** 표의 「기한」 — 날짜 조건의 날. 기한 없는 줄은 null(화면 「—」). */
  deadline: string | null;
  /** 기한 대비 근무일 · 서버 글(「+n일 초과」 · 「여유 n일」 · 「당일」). 기한 없는 줄은 null. */
  deadline_delta: number | null;
  deadline_delta_text: string | null;
  /** Plan 대비 근무일 · 서버 글(「+n일 지연」 · 「n일 앞섬」 · 「0일」). Plan 이 없으면 null. */
  plan_delta: number | null;
  plan_delta_text: string | null;
}

export interface MilestoneGroup {
  code: string;
  name: string;
  total: number;
  late: number;
  tight: number;
}

export interface Summary {
  /** none = 마일스톤 없음 · plan = 기한이 없어 Plan 과 비교. */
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
  /** 한 문장·지연 분석 상자가 말하는 줄 id(없으면 null). 화면은 다시 고르지 않는다. */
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
  /** 서버 차례(지연 전망 → 여유 부족 → 기한·계획 내 → Plan 없음 → 완료). */
  rows: MilestoneRow[];
  /** 분야의 기한 낱말(건설 「준공 기한」 · 생산 「납기」 · 그 밖 「완료 기한」). */
  deadline_label: string;
}

export const getMilestones = (id: number) => api<MilestonesData>(`/api/schedules/${id}/milestones`);
