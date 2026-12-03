// 스마트폰(<= 768px) · 태블릿(>= 600px 또는 수동 전환) 전용 앱 셸.
// OS 다중 창·Dock 대신 상단 헤더(화면 형태 전환 포함) + 풀스크린 본문 + 하단 5개 탭바(대화 · 일정·현장 · 승인 · 연락처 · 전체)로 구성하며
// (자료함은 「전체」 안 — Task 105. 현장 관리자의 탭은 따로이고 연락처가 없다.)
// 「일정」 탭 안의 「현장 점검」에서 일일 체크인·사진 AI 판독·만회안 의견·D-3 핸드오프를 바로 수행한다.
import { Suspense, useEffect, useMemo, useRef, useState } from 'react';
import { useAgentView } from './agentView';
import { useApprovalPolling, useApprovals } from './approvals';
import { ChronosMark, MoonIcon, SunIcon } from './icons';
import { phoneFor, phoneLayout, phoneTabFor, readPhone, type PhoneLayout, type PhoneTab } from './layoutMemory';
import { loadCached, useShellLayout } from './layoutSync';
import { useOutreachAlerts } from './outreachAlerts';
import ProgramIcon, { SystemIcon } from './ProgramIcon';
import { getProgram, launcherPrograms, type ProgramManifest } from './registry';
import ScheduleSelector from './ScheduleSelector';
import { signOut } from './auth';
import { useSession } from './session';
import { useTheme } from './theme';
import ToastStack from './ToastStack';
import { useDeviceMode, useResolvedDevice } from './useIsMobile';
import { useWindows } from './windowStore';
import WallpaperLayer from './WallpaperLayer';
import './mobile.css';

type TabId = PhoneTab;

const SCHEDULE_SUBS = [
  { id: 'schedule-table', label: '스케줄' },
  { id: 'gantt', label: '간트' },
  { id: 'progress', label: '진도율' },
  { id: 'delays', label: '지연' },
  { id: 'field', label: '현장 점검' },
] as const;

const SCHEDULE_FIELD_SUBS = [
  { id: 'gantt', label: '간트' },
  { id: 'schedule-table', label: '스케줄' },
] as const;

const tabForProgram = phoneTabFor;

function MoreGrid({ list, onPick }: { list: ProgramManifest[]; onPick(id: string): void }) {
  return (
    <div className="mob-more" aria-label="전체 프로그램">
      <h2 className="mob-more-title">전체 프로그램</h2>
      <div className="mob-more-grid">
        {list.map((p) => (
          <button key={p.id} type="button" className="mob-more-btn" onClick={() => onPick(p.id)}>
            <ProgramIcon program={p} size={64} />
            <span className="mob-more-name">{p.name}</span>
          </button>
        ))}
      </div>
    </div>
  );
}

function DeviceSwitch({ device }: { device: 'phone' | 'tablet' }) {
  const mode = useDeviceMode((s) => s.mode);
  const setMode = useDeviceMode((s) => s.setMode);
  if (device === 'phone') {
    // 폰 폭에서는 4칸 버튼 대신 한 칸 메뉴로 줄여 「나가기」가 잘리지 않게 한다(B1).
    return (
      <select
        className="mob-dev-select"
        aria-label="화면 형태"
        value={mode}
        title="현재 자동 감지: 스마트폰"
        onChange={(e) => setMode(e.target.value as typeof mode)}
      >
        <option value="auto">자동</option>
        <option value="phone">폰</option>
        <option value="tablet">태블릿</option>
        <option value="desktop">PC 창</option>
      </select>
    );
  }
  return (
    <div className="mob-dev-switch" role="group" aria-label="화면 형태">
      <button
        type="button"
        className="mob-dev-btn"
        aria-pressed={mode === 'auto'}
        title={`현재 자동 감지: ${device === 'tablet' ? '태블릿' : '스마트폰'}`}
        onClick={() => setMode('auto')}
      >
        자동
      </button>
      <button type="button" className="mob-dev-btn" aria-pressed={mode === 'phone'} onClick={() => setMode('phone')}>
        폰
      </button>
      <button type="button" className="mob-dev-btn" aria-pressed={mode === 'tablet'} onClick={() => setMode('tablet')}>
        태블릿
      </button>
      <button type="button" className="mob-dev-btn" aria-pressed={false} onClick={() => setMode('desktop')}>
        PC 창
      </button>
    </div>
  );
}

function MobileHeader({
  title,
  device,
  manifest,
  isField,
  isFieldRole,
  showBack,
  onBack,
}: {
  title: string;
  device: 'phone' | 'tablet';
  manifest?: ProgramManifest;
  isField?: boolean;
  isFieldRole?: boolean;
  showBack: boolean;
  onBack(): void;
}) {
  const theme = useTheme((s) => s.theme);
  const toggleTheme = useTheme((s) => s.toggle);

  return (
    <header className="mob-head">
      <div className="mob-head-left">
        {showBack ? (
          <button type="button" className="mob-icon-btn" aria-label="목록으로" onClick={onBack}>
            ←
          </button>
        ) : (
          <span className="mob-brand" aria-hidden="true">
            {manifest ? <ProgramIcon program={manifest} size={30} iconId={isField ? 'field' : undefined} /> : <ChronosMark size={30} />}
          </span>
        )}
        <span className="mob-title">{title}</span>
        {isFieldRole && <span className="mob-role-pill">현장 전용</span>}
      </div>
      <div className="mob-head-right">
        <ScheduleSelector />
        <DeviceSwitch device={device} />
        <button type="button" className="mob-icon-btn" aria-label={theme === 'dark' ? '밝은 테마' : '어두운 테마'} onClick={toggleTheme}>
          {theme === 'dark' ? <SunIcon /> : <MoonIcon />}
        </button>
        <button type="button" className="mob-text-btn" onClick={signOut}>
          나가기
        </button>
      </div>
    </header>
  );
}

function MobileTabBar({
  tab,
  scheduleSub,
  isFieldRole,
  pending,
  onSelect,
  onSelectFieldNav,
}: {
  tab: TabId;
  scheduleSub: string;
  isFieldRole: boolean;
  pending: number;
  onSelect(next: TabId): void;
  onSelectFieldNav(mode: 'field' | 'schedule' | 'chat'): void;
}) {
  if (isFieldRole) {
    const fieldItems: { id: 'field' | 'schedule' | 'chat'; label: string; programId: string; iconId?: string; active: boolean }[] = [
      { id: 'field', label: '현장 점검', programId: 'progress', iconId: 'field', active: tab === 'schedule' && scheduleSub === 'field' },
      { id: 'schedule', label: '일정·간트', programId: 'gantt', active: tab === 'schedule' && scheduleSub !== 'field' },
      { id: 'chat', label: '현장 AI', programId: 'chat', active: tab === 'chat' },
    ];
    return (
      <nav className="mob-nav is-field-nav" aria-label="모바일 현장 탐색">
        {fieldItems.map((it) => {
          const prog = getProgram(it.programId);
          return (
            <button
              key={it.id}
              type="button"
              className={`mob-tab${it.active ? ' is-active' : ''}`}
              aria-current={it.active ? 'page' : undefined}
              onClick={() => onSelectFieldNav(it.id)}
            >
              <span className="mob-tab-icon" aria-hidden="true">
                {prog && <ProgramIcon program={prog} size={28} iconId={it.iconId} />}
              </span>
              <span className="mob-tab-label">{it.label}</span>
            </button>
          );
        })}
      </nav>
    );
  }

  const items: { id: TabId; label: string; programId?: string; systemId?: 'apps'; badge?: number }[] = [
    { id: 'chat', label: '대화', programId: 'chat' },
    { id: 'schedule', label: '일정·현장', programId: 'schedule-table' },
    { id: 'approvals', label: '승인', programId: 'approvals', badge: pending },
    { id: 'contacts', label: '연락처', programId: 'contacts' },
    { id: 'more', label: '전체', systemId: 'apps' },
  ];
  return (
    <nav className="mob-nav" aria-label="모바일 탐색">
      {items.map((it) => {
        const prog = it.programId ? getProgram(it.programId) : undefined;
        return (
          <button
            key={it.id}
            type="button"
            className={`mob-tab${tab === it.id ? ' is-active' : ''}`}
            aria-current={tab === it.id ? 'page' : undefined}
            onClick={() => onSelect(it.id)}
          >
            <span className="mob-tab-icon" aria-hidden="true">
              {prog ? <ProgramIcon program={prog} size={28} /> : <SystemIcon id={it.systemId ?? 'apps'} size={28} />}
              {it.badge && it.badge > 0 ? <span className="mob-badge">{it.badge > 99 ? '99+' : it.badge}</span> : null}
            </span>
            <span className="mob-tab-label">{it.label}</span>
          </button>
        );
      })}
    </nav>
  );
}

/** 지금 탭·일정 보기·전체 탭에서 고른 프로그램으로 본문에 띄울 프로그램 id. 「현장 점검」은 공정률 화면이다. */
function activeIdFor(tab: TabId, scheduleSub: string, moreProgram: string | null): string | null {
  return tab === 'chat'
    ? 'chat'
    : tab === 'approvals'
      ? 'approvals'
      : tab === 'contacts'
        ? 'contacts'
        : tab === 'schedule'
          ? scheduleSub === 'field'
            ? 'progress'
            : scheduleSub
          : moreProgram;
}

/** 머리줄 제목: 「전체」 격자 · 「현장 모바일 점검」 · 프로그램 이름. */
function titleFor(tab: TabId, scheduleSub: string, moreProgram: string | null, manifest: ProgramManifest | undefined): string {
  return tab === 'more' && !moreProgram
    ? '전체'
    : tab === 'schedule' && scheduleSub === 'field'
      ? '현장 모바일 점검'
      : (manifest?.name ?? 'ChronOS');
}

/** 공정률 화면은 「현장 점검」이면 field, 「공정률」이면 dashboard 보기로 연다. */
function screenParamsFor(tab: TabId, scheduleSub: string, params: Record<string, string> | undefined) {
  return tab === 'schedule' && scheduleSub === 'field'
    ? { ...(params ?? {}), view: 'field' }
    : tab === 'schedule' && scheduleSub === 'progress'
      ? { ...(params ?? {}), view: 'dashboard' }
      : params;
}

/** 「일정·현장」 탭 위의 보기 전환 줄(스케줄 · 간트 · 공정률 …). */
function MobileSubbar({
  list,
  current,
  onPick,
}: {
  list: readonly { id: string; label: string }[];
  current: string;
  onPick(id: string): void;
}) {
  return (
    <div className="mob-subbar" role="tablist" aria-label="일정 보기 전환">
      {list.map((s) => (
        <button
          key={s.id}
          type="button"
          role="tab"
          aria-selected={current === s.id}
          className={`mob-sub-btn${current === s.id ? ' is-on' : ''}`}
          onClick={() => onPick(s.id)}
        >
          {s.label}
        </button>
      ))}
    </div>
  );
}

/** 본문: 「전체」 격자(more 가 있으면) 또는 고른 프로그램 화면. */
function MobileMain({
  more,
  Screen,
  screenParams,
  onPickMore,
}: {
  more: ProgramManifest[] | null;
  Screen: ProgramManifest['component'] | undefined;
  screenParams: Record<string, string> | undefined;
  onPickMore(id: string): void;
}) {
  return (
    <main className="mob-main">
      {more ? (
        <MoreGrid list={more} onPick={onPickMore} />
      ) : Screen ? (
        <Suspense fallback={<div className="mob-loading">불러오는 중…</div>}>
          <Screen windowId="mobile" params={screenParams} />
        </Suspense>
      ) : (
        <div className="mob-loading">화면을 열 수 없습니다.</div>
      )}
    </main>
  );
}

/**
 * 프로그램 내부에서 useWindows.open(id, params) 호출 시 모바일/태블릿 화면도 해당 프로그램으로 자동 전환.
 * 단, 대화 탭에서 에이전트 턴이 창을 앞으로 내는 연출(스테이지)은 따라가지 않는다 — 답을 기다리는 화면을 지킨다(F5).
 */
function useFollowTopWindow(
  tab: TabId,
  set: {
    setTab(t: TabId): void;
    setScheduleSub(sub: string): void;
    setMoreProgram(id: string | null): void;
    setParams(p: Record<string, string> | undefined): void;
  },
) {
  const wins = useWindows((s) => s.wins);
  const lastTopRef = useRef<string | null>(null);
  const { setTab, setScheduleSub, setMoreProgram, setParams } = set;
  useEffect(() => {
    // 그린 때의 wins 가 아니라 지금 저장소를 본다 — 같은 커밋의 자식 effect(공정률이 「열어 줘」를 쓰고 show 를 뗌)가 먼저 돌므로,
    // 옛 wins 를 넘기면 쓴 요청의 사본이 새 요청으로 다시 온다(태블릿 셸과 같게 — 전체 검토 M-1).
    const now = useWindows.getState().wins;
    if (now.length === 0) return;
    const top = now.reduce((a, b) => (b.z > a.z ? b : a));
    const sig = `${top.id}:${top.z}:${JSON.stringify(top.params ?? {})}`;
    if (sig === lastTopRef.current) return;
    lastTopRef.current = sig;
    const agent = useAgentView.getState();
    if (tab === 'chat' && (agent.focus.active || agent.ribbon.status === 'running')) return;
    const nextTab = tabForProgram(top.programId);
    setTab(nextTab);
    if (nextTab === 'schedule') {
      if (top.programId === 'progress' && top.params?.view === 'field') setScheduleSub('field');
      else setScheduleSub(top.programId);
    }
    if (nextTab === 'more') setMoreProgram(top.programId);
    setParams(top.params);
  }, [wins, tab]);
}

export default function MobileShell() {
  useApprovalPolling();
  useOutreachAlerts(); // 긴급 보고 토스트 — 바탕화면과 같게(현장 관리자는 묻지 않음)
  const role = useSession((s) => s.session?.user.role ?? 'user');
  const isFieldRole = role === 'field';
  const pending = useApprovals((s) => s.pending);
  const device = useResolvedDevice();

  const userId = useSession((s) => s.session?.user.id ?? null);
  // 다시 열면 그대로: 이 계정이 스마트폰에서 마지막에 본 탭(이 브라우저에 둔 것, 서버 것이 더 새것이면 곧 바뀐다).
  const [boot] = useState(() => readPhone(loadCached('phone', userId)?.state, role));
  const [tab, setTab] = useState<TabId>(() => boot?.tab ?? (role === 'field' ? 'schedule' : 'chat'));
  const [scheduleSub, setScheduleSub] = useState<string>(() => boot?.sub ?? (role === 'field' ? 'field' : 'schedule-table'));
  const [moreProgram, setMoreProgram] = useState<string | null>(boot?.more ?? null);
  const [params, setParams] = useState<Record<string, string> | undefined>(boot?.params);
  const layout = phoneLayout(tab, scheduleSub, moreProgram, params);
  const showLayout = (l: PhoneLayout) => {
    setTab(l.tab);
    setScheduleSub(l.sub);
    setMoreProgram(l.more ?? null);
    setParams(l.params);
  };
  useShellLayout('phone', layout, {
    apply: (raw) => {
      const l = readPhone(raw, role);
      if (l) showLayout(l);
      return l;
    },
    openFocus: (f) => {
      const l = phoneFor(f, role, layout);
      if (l) showLayout(l);
    },
  });

  useEffect(() => {
    if (isFieldRole && (tab === 'approvals' || tab === 'contacts' || tab === 'more')) {
      setTab('schedule');
      setScheduleSub('field');
    }
  }, [isFieldRole, tab]);

  useFollowTopWindow(tab, { setTab, setScheduleSub, setMoreProgram, setParams });

  const activeId = activeIdFor(tab, scheduleSub, moreProgram);
  // 원본 params 가 바뀔 때만 새 객체 — 그릴 때마다 새 객체면 「params 객체마다 한 번」 동작(액티비티 보이기 · 마일스톤 보이기)이 거듭된다.
  const screenParams = useMemo(() => screenParamsFor(tab, scheduleSub, params), [tab, scheduleSub, params]);

  const manifest = activeId ? getProgram(activeId) : undefined;
  const Screen = manifest?.component;
  const title = titleFor(tab, scheduleSub, moreProgram, manifest);

  function selectTab(next: TabId) {
    setTab(next);
    if (next === 'more') setMoreProgram(null);
    setParams(undefined);
  }

  function selectFieldNav(mode: 'field' | 'schedule' | 'chat') {
    setParams(undefined);
    if (mode === 'chat') {
      setTab('chat');
      return;
    }
    setTab('schedule');
    if (mode === 'field') setScheduleSub('field');
    else setScheduleSub(scheduleSub === 'schedule-table' ? 'schedule-table' : 'gantt');
  }

  const showSubbar = tab === 'schedule' && (!isFieldRole || scheduleSub !== 'field');
  const subList = isFieldRole ? SCHEDULE_FIELD_SUBS : SCHEDULE_SUBS;

  return (
    <div className="mob-root" data-testid="mobile-shell" data-device={device}>
      <WallpaperLayer />
      <MobileHeader
        title={title}
        device={device}
        manifest={manifest}
        isField={tab === 'schedule' && scheduleSub === 'field'}
        isFieldRole={isFieldRole}
        showBack={tab === 'more' && moreProgram !== null}
        onBack={() => setMoreProgram(null)}
      />

      {showSubbar && <MobileSubbar list={subList} current={scheduleSub} onPick={setScheduleSub} />}

      <MobileMain
        more={tab === 'more' && !moreProgram ? launcherPrograms(role) : null}
        Screen={Screen}
        screenParams={screenParams}
        onPickMore={(id) => {
          const target = tabForProgram(id);
          setTab(target);
          if (target === 'schedule') setScheduleSub(id);
          if (target === 'more') setMoreProgram(id);
        }}
      />

      <MobileTabBar
        tab={tab}
        scheduleSub={scheduleSub}
        isFieldRole={isFieldRole}
        pending={pending}
        onSelect={selectTab}
        onSelectFieldNav={selectFieldNav}
      />
      <ToastStack />
    </div>
  );
}
