// 「보고서」 오른쪽 패널의 「원본 읽기 결과」: 양식을 학습한 원본의 절마다 무엇이 됐는지(이음 · 직접 입력 · 싣지 않음)와 누가 정했는지.
// 새 모양을 만들지 않는다(preflight-rulings R-S2) — 양식 항목 카드(.rp-sec-card) · 배지 · .rp-seg 를 그대로 쓴다.
import { useState } from 'react';
import Badge from '../../shared/ui/Badge';
import { bindingLabel } from '../../shared/reports/bindings';
import type { LearnOutlineItem } from '../../shared/reports/reportsApi';
import { LLM_TEXT, STATUS, filterOutline, headline, type LearnInfo, type OutlineFilter } from './learnReport';

const SEARCH_FROM = 10; // 목록이 이 줄 수를 넘으면 찾기 칸

function Summary({ info }: { info: LearnInfo }) {
  const c = info.coverage;
  if (!c) return null;
  const text = headline(c);
  const warn = c.source === 'builtin';
  const agent = info.outline.filter((it) => it.decided_by === 'agent').length;
  // 기본 양식으로 대신했으면 표 수(「표 0개 중 0개」)는 뜻이 없다 — 보이지 않는다
  const small = [LLM_TEXT[c.llm], warn ? '' : `표 ${c.tables_total}개 중 ${c.tables_with_columns}개의 열 이름을 읽음`, agent > 0 ? `에이전트 판단 ${agent}건` : '']
    .filter(Boolean)
    .join(' · ');
  return (
    <>
      <p className={warn ? 'rp-learn-head-line is-warn' : 'rp-learn-head-line'}>{warn ? `▲ ${text}` : text}</p>
      <p className="rp-learn-sub">{small}</p>
      {c.manual > 0 && <p className="rp-learn-sub">{`자료와 잇지 못한 항목 ${c.manual}개 — 직접 입력으로 두었습니다`}</p>}
    </>
  );
}

function Notes({ notes }: { notes: string[] }) {
  if (notes.length === 0) return null;
  return (
    <details className="rp-learn-notes">
      <summary>{`알림 ${notes.length}가지`}</summary>
      <ul className="rp-rules-list">
        {notes.map((n, i) => (
          <li key={i}>{n}</li>
        ))}
      </ul>
    </details>
  );
}

function Filters({ outline, filter, setFilter }: { outline: LearnOutlineItem[]; filter: OutlineFilter; setFilter: (f: OutlineFilter) => void }) {
  const count = (f: OutlineFilter) => filterOutline(outline, f, '').length;
  const buttons: { f: OutlineFilter; label: string }[] = [
    { f: 'all', label: '원본 줄' },
    { f: 'bound', label: '이음' },
    { f: 'manual', label: '직접 입력' },
    { f: 'dropped', label: '싣지 않음' },
    { f: 'agent', label: '에이전트 판단' },
  ];
  return (
    <div className="rp-seg rp-learn-seg" role="group" aria-label="원본 절 분류">
      {buttons
        .filter((b) => b.f !== 'agent' || count('agent') > 0)
        .map((b) => (
          <button key={b.f} type="button" aria-pressed={filter === b.f} onClick={() => setFilter(b.f)}>
            {`${b.label} ${count(b.f)}`}
          </button>
        ))}
    </div>
  );
}

function Row({ it }: { it: LearnOutlineItem }) {
  const st = STATUS[it.status];
  const second = it.status === 'bound' ? bindingLabel(it.data_binding) : it.reason;
  // 에이전트가 초안과 다르게 이은 줄은 자료 이름 아래에 그 까닭(싣지 않은 줄 · 직접 입력 줄의 까닭은 위 second 가 이미 보인다)
  const why = it.status === 'bound' && it.decided_by === 'agent' ? it.reason : '';
  const cols = it.table_columns.length > 0 ? `표 열: ${it.table_columns.join(' · ')}` : '';
  const classes = ['rp-sec-card', 'rp-learn-row', it.level > 1 && 'is-sub', it.status === 'dropped' && 'is-dropped'].filter(Boolean).join(' ');
  return (
    <li className={classes}>
      <div className="rp-sec-top">
        <span className="rp-learn-heading" title={it.heading}>
          {it.heading}
        </span>
        {it.decided_by === 'agent' && <Badge tone="info">에이전트 판단</Badge>}
        <Badge tone={it.status === 'bound' ? 'success' : 'neutral'} className="rp-learn-status">{`${st.glyph} ${st.text}`}</Badge>
      </div>
      {second && <span className="rp-learn-sub">{second}</span>}
      {why && (
        <span className="rp-learn-cols" title={why}>
          {why}
        </span>
      )}
      {cols && (
        <span className="rp-learn-cols" title={cols}>
          {cols}
        </span>
      )}
    </li>
  );
}

interface View {
  filter: OutlineFilter;
  setFilter: (f: OutlineFilter) => void;
  query: string;
  setQuery: (q: string) => void;
}

/** 분류 · 찾기 상태는 LearnReport 가 갖는다 — 머리를 접었다 펴도 남는다. */
function Body({ info, view }: { info: LearnInfo; view: View }) {
  const { filter, setFilter, query, setQuery } = view;
  const rows = filterOutline(info.outline, filter, query);
  return (
    <>
      <Summary info={info} />
      <Notes notes={info.notes} />
      {info.outline.length > 0 && (
        <>
          <Filters outline={info.outline} filter={filter} setFilter={setFilter} />
          {info.outline.length > SEARCH_FROM && (
            <input className="rp-learn-search" aria-label="원본 절 찾기" placeholder="제목 · 까닭 · 연결 자료" value={query} onChange={(e) => setQuery(e.target.value)} />
          )}
          {query.trim() && <p className="rp-learn-sub">{`${filterOutline(info.outline, filter, '').length}개 중 ${rows.length}개`}</p>}
          <ul className="rp-learn-list" role="list" aria-label="원본 절 목록">
            {rows.map((it) => (
              <Row key={`${it.order}:${it.heading}`} it={it} />
            ))}
          </ul>
          {rows.length === 0 && <p className="rp-empty-side">맞는 절이 없습니다.</p>}
        </>
      )}
    </>
  );
}

/** 옛 응답(outline · notes · coverage 모두 없음)이면 아무것도 그리지 않는다. */
export default function LearnReport({ info }: { info: LearnInfo }) {
  const [open, setOpen] = useState(true);
  const [filter, setFilter] = useState<OutlineFilter>('all');
  const [query, setQuery] = useState('');
  if (info.outline.length === 0 && info.notes.length === 0 && !info.coverage) return null;
  return (
    <section className="rp-learn" aria-label="원본 읽기 결과">
      <button type="button" className="rp-learn-toggle" aria-expanded={open} onClick={() => setOpen((v) => !v)}>
        <span aria-hidden="true">{open ? '▾' : '▸'}</span>
        <b>원본 읽기 결과</b>
        {info.fileName && (
          <span className="rp-learn-file" title={info.fileName}>
            {info.fileName}
          </span>
        )}
      </button>
      {open && <Body info={info} view={{ filter, setFilter, query, setQuery }} />}
    </section>
  );
}
