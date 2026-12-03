import type { ComponentType, LazyExoticComponent, ReactNode } from 'react';
import type { Role } from './session';

/** 프로그램 화면이 받는 값. params 는 windowStore.open 으로 넘긴 것. */
export interface ProgramProps {
  windowId: string;
  params?: Record<string, string>;
}

/**
 * 펼침 메뉴의 한 줄. action 은 맨 앞 창의 id 를 받는다. shortcut 은 보이기만 한다(예 "Ctrl+Alt+R").
 * checked 를 주면 체크 항목(✓). separatorBefore 면 앞에 구분선. group 이 바뀌는 곳에는 구분선과
 * 묶음 제목(group 글, 누를 수 없음)이 들어간다.
 */
export interface ProgramMenuItem {
  label: string;
  action: (windowId: string) => void;
  shortcut?: string;
  disabled?: boolean;
  checked?: boolean;
  separatorBefore?: boolean;
  group?: string;
}

/** 메뉴바의 펼침 메뉴 하나(예 「보기」). 「보기」가 있으면 셸이 배율 항목을 그 끝에 붙인다. */
export interface ProgramMenu {
  label: string;
  items: ProgramMenuItem[];
}

/** 아이콘 타일 색(tokens.css 의 --tile-<tone>-from/to). */
export type IconTone = 'blue' | 'violet' | 'teal' | 'indigo' | 'amber' | 'sky' | 'green' | 'rose' | 'orange' | 'fuchsia' | 'lime' | 'brown' | 'cyan' | 'emerald' | 'graphite' | 'slate' | 'red' | 'navy' | 'gold';

export interface ProgramManifest {
  id: string;
  name: string;
  /** 찾기에서 이 이름으로도 찾는다(옛 이름). 화면에는 나오지 않는다. */
  aliases?: string[];
  /** 흰 선 그림(24px, glyph). 셸이 tone 색 타일 위에 그린다. */
  icon: ReactNode;
  /** 타일 색. 없으면 slate. */
  tone?: IconTone;
  kind: 'work' | 'system';
  adminOnly?: boolean;
  /** 현장 관리자(field)에게는 없다(Dock·전체 목록·찾기 — 예: 연락처). */
  noField?: boolean;
  /** Dock·전체 목록·찾기에 내지 않는다(다른 창의 단추로만 연다 — 예: 초안 검토). useWindows.open 으로는 열린다. */
  noLauncher?: boolean;
  defaultSize: { w: number; h: number };
  menus?: ProgramMenu[];
  component: LazyExoticComponent<ComponentType<ProgramProps>>;
  badge?: 'approvals';
}

const entries = new Map<string, ProgramManifest>();

/** 같은 id 를 다시 등록하면 자리는 그대로 두고 내용만 바꾼다. */
export function register(m: ProgramManifest): void {
  entries.set(m.id, m);
}

/** 등록한 차례대로. 관리자 전용은 관리자에게만, noField 는 현장 관리자에게서 뺀다. */
export function programs(role: Role): ProgramManifest[] {
  return [...entries.values()].filter((p) => (role === 'admin' || !p.adminOnly) && !(role === 'field' && p.noField));
}

/** 사용자에게 고르라고 내보이는 프로그램(Dock·전체 목록·찾기): programs(role) 에서 noLauncher 를 뺀 것. */
export function launcherPrograms(role: Role): ProgramManifest[] {
  return programs(role).filter((p) => !p.noLauncher);
}

export function getProgram(id: string): ProgramManifest | undefined {
  return entries.get(id);
}

// 옛 일정판(schedule)은 탭마다 프로그램으로 나뉘었다(Task 16b). 옛 대화 기록의 open_window·옛 Dock 설정이 계속 되도록.
const SCHEDULE_TABS: Record<string, string> = { table: 'schedule-table', gantt: 'gantt', cpm: 'cpm', progress: 'progress' };

/** 일정판이 나뉜 도구 프로그램, Dock 차례대로. */
export const SCHEDULE_TOOLS = Object.values(SCHEDULE_TABS);

/** 옛 마일스톤 창(milestones)은 공정률 창의 「마일스톤 추적」 위젯이 됐다 — 그 이름은 공정률 창을 이 인자와 함께 연다. */
export const SHOW_MILESTONES = { show: 'milestones' } as const;

/**
 * 없어진 프로그램 id 를 지금 프로그램으로. schedule → params.tab 의 프로그램(없으면 스케줄), tab 은 뗀다.
 * milestones(와 schedule 의 tab milestones) → 공정률 창 + show=milestones. 그 밖은 그대로(모르는 id 도 — 창이 「열 수 없음」을 보인다).
 */
export function resolveProgram(id: string, params?: Record<string, string>): { id: string; params?: Record<string, string> } {
  if (id === 'milestones') return { id: 'progress', params: { ...params, ...SHOW_MILESTONES } };
  if (id !== 'schedule') return { id, params };
  const { tab, ...rest } = params ?? {};
  if (tab === 'milestones') return resolveProgram(tab, rest);
  return { id: SCHEDULE_TABS[tab ?? ''] ?? 'schedule-table', params: params && rest };
}
