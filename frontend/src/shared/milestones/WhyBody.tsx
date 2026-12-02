// 지연 분석 본문 — 창의 지연 분석 판과 PDF 상자가 함께 쓴다. 서버가 준 사실(날짜 · 선행 작업 경로 · 반영된 지연 사건)을 놓기만 한다.
// 원인을 짐작해 적지 않는다: 반영된 지연 사건이 없으면 NO_DELAYS 만(설계 4절).
import { useId, type CSSProperties, type ReactNode } from 'react';
import Badge from '../ui/Badge';
import { PAD, xOf, type Span } from './flow';
import { md, NO_DELAYS, openDelays, WHY } from './format';
import type { ChainItem, MilestoneRow, Why } from './milestonesApi';
import './milestones.css';

/** 견주는 날 쪽 말: 기한 없는 줄은 「Plan」, 그 밖은 「기한」(R1·R3 — 「기한」은 기한 줄에만). */
const promiseWord = (row: MilestoneRow) => (row.kind === 'plan' ? 'Plan' : '기한');
/** 예측 쪽 말: 완료한 줄은 실적. */
const forecastWord = (row: MilestoneRow) => (row.done ? '실적' : '예측');

/**
 * 날짜 한 줄 「기한 3/22 → 예측 3/24(+2일 초과) · Plan 3/19」 — 없는 값은 그 조각을 뺀다. 괄호 속은 서버 차이 글
 * (기한 줄은 deadline_delta_text, 기한 없는 줄은 plan_delta_text). 기한 없는 줄은 견주는 날이 곧 Plan 이라
 * 「Plan 3/5 → 예측 3/10(+3일 지연)」(뒤 조각을 되풀이하지 않는다).
 */
function dateLine(row: MilestoneRow): string {
  const w = row.why;
  const diff = row.deadline_delta_text ?? row.plan_delta_text;
  const head = w.promise ? `${promiseWord(row)} ${md(w.promise)} → ` : '';
  const delta = w.promise && diff !== null ? `(${diff})` : '';
  const tail = w.plan && row.kind !== 'plan' ? ` · Plan ${md(w.plan)}` : '';
  return `${head}${forecastWord(row)} ${md(w.forecast)}${delta}${tail}`;
}

/** 막대 칸 안의 자리(%) — flow.ts 의 xOf 를 폭 100(양끝 PAD 를 뺀)으로 부른다. */
const pct = (span: Span, d: string) => xOf(span, 100 + 2 * PAD, d) - PAD;
/** 자리를 CSS 변수로(--at 0~1 · 막대는 --len) — 칸 안 여백(표식 반폭)은 milestones.css 의 calc 가 더한다. */
const place = (at: number, len?: number) => ({ '--at': at / 100, ...(len === undefined ? {} : { '--len': len / 100 }) }) as CSSProperties;

/**
 * 막대 칸의 기간: 사슬의 시작·끝 · 견주는 날(◇) · 예측 가운데 가장 이른 날 ~ 가장 늦은 날(날짜 글은 YYYY-MM-DD 라 글 차례가
 * 날 차례). 사슬이 잘려 ◇ 가 첫 시작보다 앞이어도 ◇·선이 막대 칸 밖으로 나가지 않는다. 기준일은 넣지 않는다 —
 * 사슬보다 한참 앞이면 막대가 한쪽 끝에 몰린다(후속 판정). 기준일 선은 이 기간 안일 때만 그린다.
 */
function chainSpan(chain: ChainItem[], why: Why): Span {
  const days = [...chain.flatMap((c) => [c.start, c.finish]), why.forecast, ...(why.promise ? [why.promise] : [])].sort();
  return { start: days[0], end: days[days.length - 1] };
}

const Diamond = ({ hollow, mark }: { hollow: boolean; mark: string }) => (
  <svg width={12} height={12} aria-hidden="true" data-mark={mark}>
    <path className={hollow ? 'ms-promise' : 'ms-forecast'} d="M 6 1 L 11 6 L 6 11 L 1 6 Z" />
  </svg>
);

/** 선행 작업 경로: 이른 것부터(막대가 ◆ 로 이어지게) 이름 · 「m/d~m/d」 · 작은 막대, 기준일 세로선, ◇ 기한(없으면 Plan) · ◆ 예측(chainSpan 안, 기준일 선은 안일 때만). */
function Chain({ row, dataDate, labelId }: { row: MilestoneRow; dataDate: string; labelId: string }) {
  const why = row.why;
  if (!why.chain.length) return <p className="ms-why-empty">선행 작업이 없습니다</p>;
  const items = [...why.chain].reverse(); // 서버는 가까운 것부터 — 그림은 이른 것부터
  const span = chainSpan(items, why);
  const at = (d: string) => place(pct(span, d));
  const inSpan = dataDate >= span.start && dataDate <= span.end;
  const cap = [why.promise ? `◇ ${promiseWord(row)} ${md(why.promise)}` : '', `◆ ${forecastWord(row)} ${md(why.forecast)}`].filter(Boolean).join(' · ');
  return (
    <div className={`ms-chain ms-${row.status}`}>
      <ul className="ms-chain-list" aria-labelledby={labelId}>
        {items.map((c) => (
          <li key={c.id} data-chain={c.id} className={c.done ? 'is-done' : undefined}>
            <span className="ms-chain-name" title={c.name}>{c.done ? `✓ ${c.name}` : c.name}</span>
            <span className="ms-chain-dates">{`${md(c.start)}~${md(c.finish)}`}</span>
            <span className="ms-chain-track">
              <span className={`ms-chain-bar${c.critical ? ' is-critical' : ''}`} style={place(pct(span, c.start), pct(span, c.finish) - pct(span, c.start))} />
            </span>
          </li>
        ))}
      </ul>
      <div className="ms-chain-over" aria-hidden="true">
        <span>
          {inSpan && <i className="ms-chain-dd" data-mark="data-date" style={at(dataDate)} />}
          {why.promise && <i className="ms-chain-due" style={at(why.promise)} />}
        </span>
      </div>
      <div className="ms-chain-foot">
        <span className="ms-chain-cap">{cap}</span>
        <span className="ms-chain-marks">
          {why.promise && <span style={at(why.promise)}><Diamond hollow mark="promise" /></span>}
          <span style={at(why.forecast)}><Diamond hollow={false} mark="forecast" /></span>
        </span>
      </div>
    </div>
  );
}

/** 반영된 지연 사건 표(대상 액티비티 · 일수 · 사건(원인) · 발생) 또는 NO_DELAYS + 열린 지연 사건 한 줄. */
function Delays({ why, labelId }: { why: Why; labelId: string }) {
  return (
    <>
      {why.delays.length ? (
        <table className="ms-delays" aria-labelledby={labelId}>
          <thead>
            <tr><th>{WHY.head[0]}</th><th className="num">{WHY.head[1]}</th><th>{WHY.head[2]}</th><th>{WHY.head[3]}</th></tr>
          </thead>
          <tbody>
            {why.delays.map((d, i) => (
              <tr key={`${d.activity_id}-${i}`}>
                <td title={d.name}>{d.name}</td>
                <td className="num">{`+${d.days}일`}</td>
                <td title={d.cause}>{d.cause}</td>
                <td>{md(d.date)}</td>
              </tr>
            ))}
          </tbody>
        </table>
      ) : (
        <p className="ms-why-empty">{NO_DELAYS}</p>
      )}
      {why.open_count > 0 && <p className="ms-why-open">{openDelays(why.open_count, why.open_names)}</p>}
    </>
  );
}

/** 지연 분석 본문: ① 날짜 한 줄(+ 조건 위반 · Plan 메모) ② 선행 작업 경로 ③ 반영된 지연 사건. compact 면 가로 세 칸(PDF). */
export function WhyBody({ row, dataDate, compact = false }: { row: MilestoneRow; dataDate: string; compact?: boolean }): ReactNode {
  const id = useId();
  return (
    <div className={`ms-why${compact ? ' is-compact' : ''}`}>
      <section className="ms-why-dates">
        <p className="ms-why-line">
          <span>{dateLine(row)}</span>
          {row.why.violated && <Badge tone="danger">조건 위반</Badge>}
        </p>
        {row.why.plan_note && <p className="ms-why-note">{row.why.plan_note}</p>}
      </section>
      <section>
        <h4 id={`${id}-chain`}>{WHY.chain}</h4>
        <Chain row={row} dataDate={dataDate} labelId={`${id}-chain`} />
      </section>
      <section>
        <h4 id={`${id}-delays`}>{WHY.delays}</h4>
        <Delays why={row.why} labelId={`${id}-delays`} />
      </section>
    </div>
  );
}
