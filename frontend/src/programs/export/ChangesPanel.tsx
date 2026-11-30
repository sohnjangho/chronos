// ③ 원본 양식 오른쪽의 「바뀌는 것」 판(시안 3): 찾기 · [이전]/[다음] 과 「n / 전체」 · 묶음(접고 펴기 — 알림은 접힌 채 시작).
// 묶음마다 처음 LIMIT 줄만 그리고 나머지는 「더 보기」로(수백 줄 목록도 버벅이지 않게). 항목을 누르면 표가 그 줄로 간다(onGo).
import { useEffect, useMemo, useRef, useState } from 'react';
import Button from '../../shared/ui/Button';
import { matches, navigable, step, type ChangeGroup, type ChangeItem, type Group } from './changes';

const LIMIT = 100;
const SHUT: Partial<Record<Group, boolean>> = { notes: true };
const ROWS_COUNTED: readonly Group[] = ['changed', 'kept']; // 칸 수와 줄 수가 다른 묶음 — 제목 옆에 줄 수

/** 지금 항목이 표로 갈 수 없으면 그 까닭(표를 옮기지 않는다). */
function noticeOf(item: ChangeItem | undefined): string | null {
  if (!item) return null;
  if (item.group === 'not_appended') return `「${item.label}」은 덧붙이지 못한 작업이라 사본에 적히지 않습니다`;
  if (item.outside) return `${item.row}행은 미리보기 표 밖에 있습니다 — 파일에는 적힙니다`;
  return null;
}

/** 판 목록을 지금 항목이 보이게 굴린다(목록 상자 안에서만 — 창 전체를 굴리지 않는다). 위에서 1/3 자리에. */
function reveal(list: HTMLElement | null) {
  const el = list?.querySelector<HTMLElement>('[aria-current="true"]');
  if (!list || !el) return;
  const top = el.getBoundingClientRect().top - list.getBoundingClientRect().top + list.scrollTop;
  if (top < list.scrollTop || top + el.offsetHeight > list.scrollTop + list.clientHeight) list.scrollTop = Math.max(0, top - list.clientHeight / 3);
}

function Item({ item, current, onGo }: { item: ChangeItem; current: boolean; onGo(i: ChangeItem): void }) {
  if (item.group === 'notes') return <li className="xp-cp-note">{item.label}</li>;
  const name = item.row ? `${item.row}행 ${item.label}${item.cols ? ` ${item.cols}` : ''}` : `${item.label} — 덧붙이지 못함`;
  return (
    <li>
      <button
        type="button" className={`xp-cp-item is-${item.group}`} aria-label={name} aria-current={current ? 'true' : undefined}
        title={item.note} onClick={() => onGo(item)}
      >
        {item.row > 0 && <span className="xp-cp-row">{`${item.row}행`}</span>}
        <span className="xp-cp-name">{item.label}</span>
        {item.outside && <span className="xp-cp-out">미리보기 표 밖</span>}
        {item.cols && <span className="xp-cp-cols">{item.cols}</span>}
      </button>
    </li>
  );
}

function GroupBox({ g, current, onGo }: { g: ChangeGroup; current: string | null; onGo(i: ChangeItem): void }) {
  const [open, setOpen] = useState(!SHUT[g.group]);
  const [limit, setLimit] = useState(LIMIT);
  const at = g.items.findIndex((i) => i.key === current);
  const shown = Math.max(limit, at + 1);
  const more = g.items.length - shown;
  return (
    <section className={`xp-cp-group is-${g.group}`}>
      <button type="button" className="xp-cp-head" aria-expanded={open} onClick={() => setOpen(!open)}>
        <i aria-hidden="true">{open ? '▾' : '▸'}</i>
        {g.title}
        {ROWS_COUNTED.includes(g.group) && <span className="xp-muted">{` ${g.items.length}줄`}</span>}
      </button>
      {open && (
        <ul>
          {g.items.slice(0, shown).map((i) => (
            <Item key={i.key} item={i} current={i.key === current} onGo={onGo} />
          ))}
          {more > 0 && (
            <li>
              <button type="button" className="xp-cp-more" onClick={() => setLimit(shown + LIMIT)}>{`외 ${more}줄 더 보기`}</button>
            </li>
          )}
        </ul>
      )}
    </section>
  );
}

/** groups: 연결된 시트의 묶음(다른 시트 탭을 보는 동안에도 그대로). current: 지금 짚은 항목 key. */
export default function ChangesPanel({ groups, current, onGo }: { groups: ChangeGroup[]; current: string | null; onGo(i: ChangeItem): void }) {
  const [query, setQuery] = useState('');
  const found = useMemo(() => groups.map((g) => ({ ...g, items: g.items.filter((i) => matches(i, query)) })).filter((g) => g.items.length > 0), [groups, query]);
  const nav = useMemo(() => navigable(found), [found]);
  const at = nav.findIndex((i) => i.key === current);
  const go = (dir: 1 | -1) => {
    const key = step(nav, current, dir);
    const item = nav.find((i) => i.key === key);
    if (item) onGo(item);
  };
  const notice = noticeOf(groups.flatMap((g) => g.items).find((i) => i.key === current));
  const list = useRef<HTMLDivElement>(null);
  useEffect(() => reveal(list.current), [current, found]);
  useEffect(() => {
    // 창 크기가 바뀌어 판이 표 아래로 가거나 높이가 달라져도 지금 항목이 보이게
    const el = list.current;
    if (!el || typeof ResizeObserver === 'undefined') return;
    const ro = new ResizeObserver(() => reveal(el));
    ro.observe(el);
    return () => ro.disconnect();
  }, []);
  return (
    <aside className="xp-cp" aria-label="바뀌는 것">
      <h3 className="xp-cp-title">바뀌는 것</h3>
      <input className="xp-input xp-cp-find" type="search" aria-label="행 번호·작업 이름 찾기" placeholder="행 번호·작업 이름 찾기" value={query} onChange={(e) => setQuery(e.target.value)} />
      <div className="xp-cp-nav" role="group" aria-label="줄 이동">
        <Button onClick={() => go(-1)} disabled={!nav.length}>‹ 이전</Button>
        <span className="xp-cp-count">{`${at + 1} / ${nav.length}줄`}</span>
        <Button onClick={() => go(1)} disabled={!nav.length}>다음 ›</Button>
      </div>
      {notice && (
        <p className="xp-cp-notice" role="status">
          {notice}
        </p>
      )}
      <div className="xp-cp-list" ref={list}>
        {!groups.length ? (
          <p className="xp-muted">바뀌는 칸이 없습니다</p>
        ) : !found.length ? (
          <p className="xp-muted">찾는 줄이 없습니다</p>
        ) : (
          found.map((g) => <GroupBox key={g.group} g={g} current={current} onGo={onGo} />)
        )}
      </div>
    </aside>
  );
}
