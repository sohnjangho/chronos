// 11-23 에 더한 단계 신호: 서버(devconsole/service.py _step_signals)가 기록된 단계·호출로만 켠다.
// label = 신호 줄, short = 그림 배지, place = 그림에서 붙는 칸(도구 실행 · 조건 점검 · 연락 가지).
export type SignalPlace = 'tool' | 'check' | 'outreach';

export interface SignalInfo {
  label: string;
  short: string;
  place: SignalPlace;
  /** 막았거나 멈춘 신호(빨강·주황 배지). */
  warn?: true;
}

export const STEP_SIGNALS: Record<string, SignalInfo> = {
  info_used: { label: '정보 API 조회', short: '정보 API', place: 'tool' },
  evidence_reused: { label: '저장된 근거 다시 씀', short: '저장된 근거', place: 'tool' },
  evidence_fresh: { label: '새 근거 검색 (Liner)', short: '새 검색', place: 'tool' },
  vision_tool: { label: '도구가 그림 읽기 모델을 부름', short: '그림 읽기', place: 'tool' },
  role_blocked: { label: '역할 규칙으로 도구 거절', short: '역할 거절', place: 'tool', warn: true },
  save_refused: { label: '저장 단추 턴이 아닌 초안 저장 요청 거절', short: '저장 거절', place: 'tool', warn: true },
  generate_refused: { label: '두 질문(꼭 넣을 작업·꼭 지킬 날짜) 전의 일정 생성 거절', short: '생성 거절', place: 'tool', warn: true },
  import_confirmed: { label: '가져오기 단추로 확인', short: '단추 확인', place: 'check' },
  import_refused: { label: '같은 가져오기 되풀이 거절', short: '되풀이 거절', place: 'check', warn: true },
  repair_stopped: { label: '같은 위반 반복 → 고치기 멈춤', short: '반복 위반 멈춤', place: 'check', warn: true },
  // 연락 가지(Task 109): 대화 에이전트 연락 도구의 걸음 — 서버(devconsole/outreach_branches.step_flags)가 기록으로 켠다.
  contact_lookup: { label: '연락처 조회', short: '연락처 조회', place: 'outreach' },
  outreach_draft: { label: '연락 초안 만듦', short: '초안', place: 'outreach' },
  outreach_delegated: { label: '위임 발송 — 문을 지나감', short: '위임 발송', place: 'outreach' },
  // 결과 모름(unsure)·통로 실패(failed)는 문을 지나간 것 — 「문이 막음」과 따로(나갔을 수 있다).
  outreach_unsure: { label: '위임 발송 — 결과 확인 필요', short: '결과 확인 필요', place: 'outreach', warn: true },
  outreach_failed: { label: '위임 발송 — 통로가 보내지 못함', short: '보내지 못함', place: 'outreach', warn: true },
  outreach_blocked: { label: '위임 발송 — 문이 막음', short: '문이 막음', place: 'outreach', warn: true },
  // 통화(Task 110): 통화 줄이 걸기 직전 다시 보기를 지나 dialing 으로 차지됐을 때만(줄에 넣고 막힌 것은 「문이 막음」).
  call_placed: { label: 'AI 전화 — 걸기 직전 재확인을 지나 걺', short: '전화 걺', place: 'outreach' },
};

/** 연락 가지를 켜는 신호(그림의 「연락」 곁 칸). */
export const OUTREACH_SIGNALS = Object.keys(STEP_SIGNALS).filter((f) => STEP_SIGNALS[f].place === 'outreach');

/** 거절 신호 — 실행 추적의 결과 칸이 「실패」 대신 「거절」로 까닭을 보인다. */
export const REFUSAL_SIGNALS = new Set(['role_blocked', 'import_refused', 'save_refused', 'generate_refused']);

export const signalsAt = (lit: string[], place: SignalPlace) => lit.filter((f) => STEP_SIGNALS[f]?.place === place);
