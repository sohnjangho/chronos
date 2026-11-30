// 초안 검토 창의 「제안」 띠(요약 띠 바로 아래): 가져온 초안에 LLM 이 낸 선후 관계·빠진 작업 제안을 켜고 끈다.
// 켜고 끌 때마다 부른 쪽(useReview)이 PUT 하고 서버의 답으로 다시 그린다(날짜·영향은 서버가 계산한다).
// 이름·까닭·자리(where)는 파일·LLM 에서 온 글이라 글로만 그리고, 넘치면 한 줄 말줄임 + title.
import { useEffect, useRef, useState, type ReactNode } from 'react';
import Button from '../../shared/ui/Button';
import type { ActivityProposal, Proposals, RelationProposal } from './reviewApi';

/** 두 묶음의 줄이 합쳐 이 수를 넘으면 찾기 칸을 둔다. */
const FIND_FROM = 20;
const UNUSABLE = '뺀 작업에 이어진 제안입니다';
const LOOP = '이 작업을 넣으면 선후 관계가 고리를 이룹니다';

const pair = (r: RelationProposal) => `${r.pred_name} → ${r.succ_name}`;
const relationLabel = (r: RelationProposal) => `${pair(r)} ${r.type} +${r.lag}`;
const activityLabel = (a: ActivityProposal) => `${a.name} (${a.od}일, ${a.where})`;
/** 꺼진 작업 제안을 켰을 때 완료가 밀리는 근무일(요약 띠의 「완료 예정」과 같은 말). 켜졌거나 켤 수 없으면(null) 글이 없다. */
const effectText = (a: ActivityProposal) =>
  a.on || a.effect === null ? null : a.effect === 0 ? '켜면 완료 그대로' : `켜면 완료 ${a.effect > 0 ? '+' : '−'}${Math.abs(a.effect)}일`;

/**
 * 접힌 글: 「선후 관계 제안 n개(켜짐 k) · 빠진 작업 제안 m개(켜짐 j)」 + 버린 제안이 있으면 「 · 맞지 않아 버린 제안 d개」.
 * 관계의 켜짐은 저장에 실제로 들어갈 것만 센다(켜져 있고 쓸 수 있음) — 승인 요약의 「제안한 선후 관계 n개 포함」과 같은 수.
 */
function stripText(p: Proposals) {
  const relationsOn = p.relations.filter((r) => r.on && r.usable).length;
  const activitiesOn = p.activities.filter((a) => a.on).length;
  const base = `선후 관계 제안 ${p.relations.length}개(켜짐 ${relationsOn}) · 빠진 작업 제안 ${p.activities.length}개(켜짐 ${activitiesOn})`;
  return p.discarded > 0 ? `${base} · 맞지 않아 버린 제안 ${p.discarded}개` : base;
}

/** 한 줄: 체크(켜기·끄기) | 줄 단추(누르면 목록의 그 작업으로 — 체크와 따로라 서로의 누름을 먹지 않는다). */
function Line({ label, keyName, checked, disabled, why, onCheck, onGo, children }: {
  label: string;
  /** 초점을 돌려줄 때 찾는 이름(useFocusBack). */
  keyName: string;
  checked: boolean;
  disabled: boolean;
  why?: string;
  onCheck(on: boolean): void;
  onGo(): void;
  children: ReactNode;
}) {
  return (
    <li className="dr-prop-line">
      <label className="dr-check" title={why}>
        <input type="checkbox" aria-label={label} data-key={keyName} checked={checked} disabled={disabled} onChange={(e) => onCheck(e.target.checked)} />
      </label>
      <button type="button" className="dr-prop-go" onClick={onGo}>
        {children}
      </button>
    </li>
  );
}

const Text = ({ text, className = 'dr-prop-text' }: { text: string; className?: string }) => (
  <span className={className} title={text}>
    {text}
  </span>
);

interface Props {
  proposals: Proposals;
  readOnly: boolean;
  onRelation(id: string, on: boolean): void;
  /** only = 찾기로 거른 상태에서 보이는 관계 id(없으면 모두). */
  onAllRelations(on: boolean, only?: string[]): void;
  onActivity(id: string, on: boolean): void;
  /** 목록의 그 작업으로 간다. */
  onGo(activityId: string): void;
}

/** 관계 묶음. 찾기로 걸렀으면(filtered) 두 단추는 「보이는 것 모두 …」 이고 보이는 줄에만 적용한다. */
function RelationGroup({ items, filtered, readOnly, onRelation, onAllRelations, onGo, onMark }: Omit<Props, 'proposals' | 'onActivity'> & { items: RelationProposal[]; filtered: boolean; onMark(key: string): void }) {
  const all = (on: boolean) => {
    onMark(on ? 'all:on' : 'all:off');
    onAllRelations(on, filtered ? items.map((r) => r.id) : undefined);
  };
  const prefix = filtered ? '보이는 것 ' : '';
  return (
    <div className="dr-prop-group" role="group" aria-label="선후 관계 제안">
      <div className="dr-prop-h">
        <h3>선후 관계 제안</h3>
        <Button data-key="all:on" disabled={readOnly} onClick={() => all(true)}>
          {`${prefix}모두 켜기`}
        </Button>
        <Button data-key="all:off" disabled={readOnly} onClick={() => all(false)}>
          {`${prefix}모두 끄기`}
        </Button>
      </div>
      <ul className="dr-prop-list is-relation">
        {items.map((r) => (
          <Line key={r.id} label={relationLabel(r)} keyName={`r:${r.id}`} checked={r.on && r.usable} disabled={readOnly || !r.usable} why={r.usable ? undefined : UNUSABLE} onCheck={(on) => onRelation(r.id, on)} onGo={() => onGo(r.succ)}>
            <Text text={pair(r)} />
            <span className="dr-prop-type">{`${r.type} +${r.lag}`}</span>
            <Text text={`까닭: ${r.reason}`} className="dr-prop-text is-muted" />
          </Line>
        ))}
      </ul>
    </div>
  );
}

/**
 * 빠진 작업 제안 묶음. 줄을 누르면 켠 제안은 목록의 자기 줄(id = 제안 id)로, 꺼진 제안은 기댄 작업(anchor_id) 줄로 간다.
 * 꺼진 채 effect 가 null 이면 켤 수 없다(넣으면 고리).
 */
function ActivityGroup({ items, readOnly, onActivity, onGo }: Pick<Props, 'readOnly' | 'onActivity' | 'onGo'> & { items: ActivityProposal[] }) {
  return (
    <div className="dr-prop-group" role="group" aria-label="빠진 작업 제안">
      <div className="dr-prop-h">
        <h3>빠진 작업 제안</h3>
      </div>
      <ul className="dr-prop-list is-activity">
        {items.map((a) => {
          const blocked = !a.on && a.effect === null;
          const effect = effectText(a);
          return (
            <Line
              key={a.id}
              label={activityLabel(a)}
              keyName={`a:${a.id}`}
              checked={a.on}
              disabled={readOnly || blocked}
              why={blocked ? LOOP : undefined}
              onCheck={(on) => onActivity(a.id, on)}
              onGo={() => onGo(a.on ? a.id : a.anchor_id)}
            >
              <Text text={activityLabel(a)} />
              <Text text={`까닭: ${a.reason}`} className="dr-prop-text is-muted" />
              <span className="dr-prop-effect" title={effect ?? undefined}>
                {effect}
              </span>
            </Line>
          );
        })}
      </ul>
    </div>
  );
}

/**
 * 띠의 체크나 「모두 …」 단추를 누르면 PUT 동안 꺼져(readOnly) 브라우저가 초점을 뺀다 — 다시 켜질 때 방금 누른 것
 * (data-key)으로 초점을 돌려준다. 그 사이 다른 곳에 초점이 갔으면(찾기 칸 등) 건드리지 않는다.
 */
function useFocusBack(readOnly: boolean) {
  const box = useRef<HTMLElement>(null);
  const last = useRef<string | null>(null);
  useEffect(() => {
    const key = last.current;
    if (readOnly || key === null) return;
    last.current = null;
    if (document.activeElement && document.activeElement !== document.body) return;
    [...(box.current?.querySelectorAll<HTMLElement>('[data-key]') ?? [])].find((el) => el.dataset.key === key)?.focus();
  }, [readOnly]);
  return { box, mark: (key: string) => void (last.current = key) };
}

const has = (q: string, ...texts: string[]) => !q || texts.some((t) => t.toLowerCase().includes(q));

/** 「제안」 띠. 제안이 없으면(생성 초안 · 두 목록이 비고 버린 것도 없음) 그리지 않는다. readOnly 면 체크와 두 단추가 꺼진다. */
export default function ProposalStrip({ proposals, readOnly, onRelation, onAllRelations, onActivity, onGo }: Props) {
  const [open, setOpen] = useState(false);
  const [query, setQuery] = useState('');
  const { box, mark } = useFocusBack(readOnly);
  const { relations, activities } = proposals;
  const lines = relations.length + activities.length;
  if (lines === 0 && proposals.discarded === 0) return null;
  const q = lines > FIND_FROM ? query.trim().toLowerCase() : '';
  const rel = relations.filter((r) => has(q, r.pred_name, r.succ_name, r.reason));
  const act = activities.filter((a) => has(q, a.name, a.reason));
  const text = stripText(proposals);
  return (
    <section ref={box} className="dr-prop" aria-label="제안">
      <div className="dr-prop-bar">
        <span className="dr-prop-sum" title={text}>
          {text}
        </span>
        {lines > 0 && (
          <Button aria-expanded={open} onClick={() => setOpen((v) => !v)}>
            {open ? '접기' : '펼치기'}
          </Button>
        )}
      </div>
      {open && lines > FIND_FROM && (
        <input type="search" className="dr-search dr-prop-find" aria-label="제안 찾기" placeholder="제안 찾기(이름·까닭)" value={query} onChange={(e) => setQuery(e.target.value)} />
      )}
      {open && (
        <div className="dr-prop-body">
          {relations.length > 0 && (
            <RelationGroup
              items={rel}
              filtered={q !== ''}
              readOnly={readOnly}
              onRelation={(id, on) => {
                mark(`r:${id}`);
                onRelation(id, on);
              }}
              onAllRelations={onAllRelations}
              onMark={mark}
              onGo={onGo}
            />
          )}
          {activities.length > 0 && (
            <ActivityGroup
              items={act}
              readOnly={readOnly}
              onActivity={(id, on) => {
                mark(`a:${id}`);
                onActivity(id, on);
              }}
              onGo={onGo}
            />
          )}
          {rel.length + act.length === 0 && <p className="dr-prop-none">맞는 제안이 없습니다.</p>}
        </div>
      )}
    </section>
  );
}
