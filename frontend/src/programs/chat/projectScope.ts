// 대화 목록을 지금 프로젝트(메뉴바에서 고른 일정)로 거르는 규칙. 화면·store 가 함께 쓰는 순수 함수만 둔다.
import type { SessionItem } from './chatApi';

/** 목록 범위: 지금 프로젝트의 대화만 · 모든 대화. */
export type ListScope = 'project' | 'all';

/** 프로젝트를 고르지 않았으면(null) 프로젝트 없는 대화가 「이 프로젝트」다. */
const inProject = (s: SessionItem, projectId: number | null) => s.schedule_id === projectId;

/** 범위에 드는 대화(받은 순서 그대로 — 서버가 새것부터 준다). 열린 대화(openId)는 범위 밖이어도 늘 남긴다. */
export function sessionsInScope(sessions: SessionItem[], scope: ListScope, projectId: number | null, openId: number | null = null): SessionItem[] {
  return scope === 'all' ? sessions : sessions.filter((s) => inProject(s, projectId) || s.id === openId);
}

/** 「이 프로젝트」에서 가려진 대화들의 다시 짜기 대기 수(「모든 대화」 단추에 보인다). 열린 대화는 보이므로 세지 않는다. */
export function hiddenRetries(sessions: SessionItem[], projectId: number | null, openId: number | null = null): number {
  return sessions.reduce((n, s) => n + (inProject(s, projectId) || s.id === openId ? 0 : (s.pending_retries ?? 0)), 0);
}

/** 대화가 묶인 프로젝트 이름. 묶이지 않았으면 「프로젝트 없음」, 목록에 없으면 「지워진 프로젝트」. */
export function projectLabel(scheduleId: number | null, schedules: { id: number; name: string }[]): string {
  if (scheduleId === null) return '프로젝트 없음';
  return schedules.find((s) => s.id === scheduleId)?.name ?? '지워진 프로젝트';
}

/**
 * 프로젝트가 바뀐 뒤 열어 둘 대화: 그 프로젝트의 대화면 그대로(undefined), 아니면 그 프로젝트의 가장 새 대화,
 * 없으면 새 대화(null). 새 대화 중이거나 목록에 아직 없는 대화도 그대로 둔다.
 */
export function followProject(sessions: SessionItem[], currentId: number | null, projectId: number | null): number | null | undefined {
  const open = sessions.find((s) => s.id === currentId);
  if (!open || inProject(open, projectId)) return undefined;
  return sessions.find((s) => inProject(s, projectId))?.id ?? null;
}
