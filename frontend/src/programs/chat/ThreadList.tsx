import { useEffect, useState } from 'react';
import { useCurrentSchedule } from '../../os/currentSchedule';
import { useSession } from '../../os/session';
import Badge from '../../shared/ui/Badge';
import Button from '../../shared/ui/Button';
import { listSchedules, type ScheduleItem, type SessionItem } from './chatApi';
import { useChat } from './chatStore';
import { hiddenRetries, projectLabel, sessionsInScope } from './projectScope';

/** 목록·제목 줄에 보일 대화 이름. 대화가 없으면 빈 글. */
export function sessionTitle(sessions: SessionItem[], id: number | null): string {
  if (id === null) return '';
  return sessions.find((s) => s.id === id)?.title || '제목 없는 대화';
}

const DAY = 86_400_000;
const startOfDay = (d: Date) => new Date(d.getFullYear(), d.getMonth(), d.getDate()).getTime();

/** 만든 날로 묶는다: 오늘 · 어제 · 지난 7일 · 이전. */
function groupOf(createdAt: string, today: number): string {
  const t = Date.parse(createdAt);
  if (Number.isNaN(t)) return '이전';
  const days = Math.round((today - startOfDay(new Date(t))) / DAY);
  if (days <= 0) return '오늘';
  if (days === 1) return '어제';
  return days <= 7 ? '지난 7일' : '이전';
}

function grouped(sessions: SessionItem[]): [string, SessionItem[]][] {
  const today = startOfDay(new Date());
  const groups = new Map<string, SessionItem[]>();
  for (const s of sessions) {
    const g = groupOf(s.created_at, today);
    groups.set(g, [...(groups.get(g) ?? []), s]);
  }
  return [...groups];
}

/**
 * 프로젝트 이름을 붙일 때만 일정 목록을 읽는다(프로젝트가 생기거나 승인되면 다시). 읽기 전·못 읽으면 null — 새 프로젝트가 생긴
 * 뒤 아직 옛 목록이면(reloadToken 이 바뀜) 쓰지 않는다(새 프로젝트의 대화를 「지워진 프로젝트」로 보이지 않게).
 */
function useProjects(enabled: boolean): ScheduleItem[] | null {
  const reload = useCurrentSchedule((s) => s.reloadToken);
  const [got, setGot] = useState<{ reload: number; list: ScheduleItem[] } | null>(null);
  useEffect(() => {
    if (!enabled) return;
    let live = true;
    listSchedules().then(
      (list) => live && setGot({ reload, list }),
      () => {},
    );
    return () => {
      live = false;
    };
  }, [enabled, reload]);
  return got?.reload === reload ? got.list : null;
}

/**
 * 열린 대화가 지금 프로젝트의 것이 아니면(답이 도는 중이라 남겨 두었거나 다른 곳에서 열었을 때) 어느 프로젝트의 대화인지 알린다.
 * 새 프로젝트를 만들고 있는 그 대화에는 보이지 않는다(사용자는 프로젝트를 바꾼 적이 없고, 그 대화가 곧 새 프로젝트에 묶인다).
 * 그 사이 고른 다른 대화에는 보인다.
 */
export function OtherProjectNote() {
  const current = useCurrentSchedule((s) => s.current);
  const projectId = current?.id ?? null;
  const creating = useCurrentSchedule((s) => s.creatingNewProject);
  const creatingChatId = useChat((s) => s.creatingChatId);
  const open = useChat((s) => s.sessions.find((x) => x.id === s.currentId));
  const other = !!open && open.schedule_id !== projectId && !(creating && open.id === creatingChatId);
  const projects = useProjects(other);
  if (!other || !projects) return null;
  // 서버는 턴마다 보낸 ui 의 일정(지금 프로젝트)으로 대화를 다시 묶고, 일정이 없으면 그대로 둔다(backend agent/loop.py).
  // 프로젝트 이름은 낫표로 묶는다(이름 안의 「—」 등과 섞이지 않게). 「프로젝트 없음」·「지워진 프로젝트」는 그대로.
  const named = projects.some((p) => p.id === open.schedule_id);
  const label = projectLabel(open.schedule_id, projects);
  const reply = current ? `보내면 「${current.name}」의 대화가 됩니다.` : '고른 프로젝트가 없어 보내도 그 프로젝트에 남습니다.';
  return <p className="ch-proj-note ch-ellipsis">{`다른 프로젝트의 대화 · ${named ? `「${label}」` : label}. ${reply}`}</p>;
}

function ThreadButton({ s, current, project, onPick }: { s: SessionItem; current: boolean; project?: string; onPick(): void }) {
  const retries = s.pending_retries ?? 0;
  return (
    <button type="button" className="ch-th" aria-current={current ? 'true' : undefined} onClick={onPick}>
      {project !== undefined ? (
        <span className="ch-th-text">
          <span className="ch-ellipsis">{s.title || '제목 없는 대화'}</span>{' '}
          {/* 이름을 아직 모르면(일정 목록을 읽는 중) 빈 줄로 자리를 지킨다 — 줄 높이가 튀지 않게 */}
          <span className="ch-th-proj ch-ellipsis">{project || '\u00a0'}</span>
        </span>
      ) : (
        <span className="ch-ellipsis">{s.title || '제목 없는 대화'}</span>
      )}
      {retries > 0 && (
        <Badge tone="warning" className="ch-th-badge">
          다시 짜기 {retries}
        </Badge>
      )}
    </button>
  );
}

/** 첫 범위 단추 이름: 「이 프로젝트」, 고른 프로젝트가 없으면 「프로젝트 없음」, 새 프로젝트를 만드는 중이면 「새 프로젝트」. */
function useHereLabel(): string {
  const hasProject = useCurrentSchedule((s) => s.current !== null);
  const creating = useCurrentSchedule((s) => s.creatingNewProject);
  return hasProject ? '이 프로젝트' : creating ? '새 프로젝트' : '프로젝트 없음';
}

/** 목록 범위 단추: 「이 프로젝트」 | 「모든 대화」. 가려진 다시 짜기 대기는 수로 보인다. */
function ScopeSwitch({ hidden }: { hidden: number }) {
  const scope = useChat((s) => s.listScope);
  const here = useHereLabel();
  const setScope = useChat((s) => s.setListScope);
  const showHidden = scope === 'project' && hidden > 0;
  return (
    <div className="ch-scope" role="group" aria-label="대화 범위">
      <button type="button" aria-pressed={scope === 'project'} onClick={() => setScope('project')}>
        {here}
      </button>
      <button
        type="button"
        aria-pressed={scope === 'all'}
        aria-label={showHidden ? `모든 대화, 다른 프로젝트 다시 짜기 대기 ${hidden}건` : undefined}
        onClick={() => setScope('all')}
      >
        모든 대화
        {showHidden && (
          <Badge tone="warning" className="ch-th-badge">
            {hidden}
          </Badge>
        )}
      </button>
    </div>
  );
}

function emptyText(query: string, scope: string, here: string): string {
  if (query) return '찾는 대화가 없습니다.';
  if (scope === 'all') return '아직 대화가 없습니다.';
  const whose = here === '이 프로젝트' ? '이 프로젝트의' : here === '새 프로젝트' ? '새 프로젝트를 만드는' : '프로젝트 없는';
  return `${whose} 대화가 없습니다. 요청을 적으면 새 대화가 시작됩니다.`;
}

/**
 * 대화 목록: [새 대화] · 범위(이 프로젝트 | 모든 대화) · 찾기 · 날짜 묶음. 큰 화면의 왼쪽(268px), 작은 화면에서는 위쪽 [대화 고르기]의 펼침.
 * '다시 짜기 요청'이 기다리는 대화에는 배지가 붙는다.
 */
export default function ThreadList({ popover = false, onPicked }: { popover?: boolean; onPicked?(): void }) {
  const sessions = useChat((s) => s.sessions);
  const currentId = useChat((s) => s.currentId);
  const listNotice = useChat((s) => s.listNotice);
  const scope = useChat((s) => s.listScope);
  const projectId = useCurrentSchedule((s) => s.current?.id ?? null);
  const here = useHereLabel();
  // 범위 밖인데 열려 있어 남은 대화(그 줄에는 프로젝트 이름을 붙인다)
  const openOutside = scope === 'project' && sessions.some((s) => s.id === currentId && s.schedule_id !== projectId);
  const projects = useProjects(scope === 'all' || openOutside);
  const user = useSession((s) => s.session?.user);
  const [query, setQuery] = useState('');
  const named = (s: SessionItem) => scope === 'all' || s.schedule_id !== projectId;
  const shown = sessionsInScope(sessions, scope, projectId, currentId).filter((s) => s.title.toLowerCase().includes(query.trim().toLowerCase()));
  const Wrap = popover ? 'div' : 'aside';
  const pick = (id: number) => {
    void useChat.getState().openSession(id);
    onPicked?.();
  };
  return (
    <Wrap className={popover ? 'ch-side is-popover' : 'ch-side'} aria-label={popover ? undefined : '대화 목록'}>
      <Button
        variant="primary"
        className="ch-new"
        onClick={() => {
          useChat.getState().newChat();
          onPicked?.();
        }}
      >
        <span aria-hidden="true">+</span> 새 대화
      </Button>
      <ScopeSwitch hidden={hiddenRetries(sessions, projectId, currentId)} />
      <input type="search" className="ch-search" aria-label="대화 검색" placeholder="대화 검색" value={query} onChange={(e) => setQuery(e.target.value)} />
      <div className="ch-threads">
        {listNotice && <p className="ch-muted">{listNotice}</p>}
        {!listNotice && shown.length === 0 && <p className="ch-muted">{emptyText(query, scope, here)}</p>}
        {grouped(shown).map(([group, items]) => (
          <div key={group} role="group" aria-label={group}>
            <div className="ch-grp">{group}</div>
            {items.map((s) => (
              <ThreadButton
                key={s.id}
                s={s}
                current={s.id === currentId}
                project={named(s) ? (projects ? projectLabel(s.schedule_id, projects) : '') : undefined}
                onPick={() => pick(s.id)}
              />
            ))}
          </div>
        ))}
      </div>
      {!popover && user && (
        <div className="ch-user">
          {user.name} · {user.role === 'admin' ? '관리자' : '사용자'}
        </div>
      )}
    </Wrap>
  );
}
