// 카드 틀과 여러 카드가 함께 쓰는 조각. 카드 data 는 서버가 보낸 그대로라 칸이 빠져 있어도 그릴 수 있어야 한다.
import { useState, type ReactNode } from 'react';
import { useWindows } from '../../../os/windowStore';
import Button from '../../../shared/ui/Button';
import { dotDate, reasonLabel } from '../labels';
import type { Json } from '../thread';

/** 에이전트가 답하는 동안 켜지면 안 되는 단추의 까닭(title). */
export const ANSWERING = '에이전트가 답하는 중입니다. 끝난 뒤 눌러 주세요.';

/** 카드가 대화에서 쓸 수 있는 것. */
export interface CardCtx {
  sessionId: number | null;
  /** 대화에 글을 보낸다(미니 질문의 답). 서버가 받으면 true. */
  sendText(text: string): Promise<boolean>;
  /** 서버가 거절한 질문지 이어 가기의 질문지 id(없으면 null). 그 질문지 카드에 [다시 이어 가기]. */
  failedQuestionnaire: number | null;
  retryResume(): void;
}

export interface CardProps {
  data: Json;
  ctx: CardCtx;
}

export const asList = (v: unknown): unknown[] => (Array.isArray(v) ? v : []);
export const asObj = (v: unknown): Json => (typeof v === 'object' && v !== null && !Array.isArray(v) ? (v as Json) : {});
export const asNum = (v: unknown): number | null => (typeof v === 'number' && Number.isFinite(v) ? v : null);
export const asText = (v: unknown): string => (typeof v === 'string' ? v : v === null || v === undefined ? '' : String(v));

/** 제목 줄이 있는 카드(region, 이름 = 제목). */
export function Card({ title, extra, tone, children }: { title: string; extra?: ReactNode; tone?: 'warn' | 'bad'; children: ReactNode }) {
  return (
    <section className={`ch-card${tone ? ` is-${tone}` : ''}`} aria-label={title}>
      <h4 className="ch-card-h">
        <span className="ch-wrap">{title}</span>
        {extra && <span className="ch-card-extra">{extra}</span>}
      </h4>
      <div className="ch-card-b">{children}</div>
    </section>
  );
}

/**
 * 알림 줄(서버가 묶어 보낸 기계 출력). limit 줄까지는 한 줄 말줄임(title 에 다), 넘으면 [알림 모두 보기 (n)]로 펴서
 * 줄을 바꿔 다 보인다(label 이 알림이 아니면 그 이름으로). 알림이 없으면 아무것도 그리지 않는다.
 */
export function NoteLines({ notes, limit, label = '알림' }: { notes: string[]; limit: number; label?: string }) {
  const [open, setOpen] = useState(false);
  if (notes.length === 0) return null;
  return (
    <>
      <ul className="ch-plain" aria-label={label}>
        {(open ? notes : notes.slice(0, limit)).map((t, i) => (
          <li key={i} className={`ch-muted ${open ? 'ch-wrap' : 'ch-ellipsis'}`} title={t}>
            {t}
          </li>
        ))}
      </ul>
      {notes.length > limit && (
        <div className="ch-actions">
          <Button onClick={() => setOpen((v) => !v)}>{open ? '접기' : `${label} 모두 보기 (${notes.length})`}</Button>
        </div>
      )}
    </>
  );
}

/** 질문지 창을 이 대화와 함께 연다(제출 뒤 이 대화로 이어 가도록 — Task 15). */
export function OpenQuestionnaire({ id, ctx }: { id: unknown; ctx: CardCtx }) {
  if (id === undefined || id === null) return null;
  const params = { id: String(id), ...(ctx.sessionId !== null && { session: String(ctx.sessionId) }) };
  return <Button onClick={() => useWindows.getState().open('questionnaire', params)}>질문지 열기</Button>;
}

const signed = (n: number) => (n > 0 ? `+${n}` : String(n));

function finishLine(f: Json): string | null {
  const after = dotDate(f.after);
  if (!after) return null;
  if (f.before === null || f.before === undefined) return after;
  const delta = asNum(f.delta_days);
  const change = delta === null ? '' : delta === 0 ? ' (변동 없음)' : ` (${signed(delta)}일)`;
  return `${dotDate(f.before)} → ${after}${change}`;
}

function criticalLine(c: Json): string | null {
  const after = asNum(c.after_count);
  if (after === null) return null;
  const before = asNum(c.before_count);
  return `${before === null ? '' : `${before} → `}${after}개${c.path_changed === true ? ' · 경로 바뀜' : ''}`;
}

function floatLine(f: Json): string | null {
  const after = asNum(f.after);
  if (after === null) return null;
  const before = asNum(f.before);
  return `${before === null ? '' : `${before} → `}${after}일(근무일)`;
}

/** 점검 결과. 자동 점검 안 된 조건은 통과에 넣지 않고 따로 센다. */
export function checkLine(check: Json): string | null {
  if (Object.keys(check).length === 0) return null;
  const parts = [`통과 ${asNum(check.passed) ?? 0}`, `위반 ${asList(check.violations).length}`, `자동 점검 안 됨 ${asNum(check.uncheckable) ?? 0}`];
  const invalid = asNum(check.invalid) ?? 0;
  return parts.join(' · ') + (invalid ? ` · 형식 틀림 ${invalid}` : '');
}

/** 승인 요청·자동 적용 카드의 요약 숫자(Task 11 summary_json). */
export function SummaryLines({ summary }: { summary: unknown }) {
  const s = asObj(summary);
  const check = asObj(s.check);
  const rows: [string, string | null][] = [
    ['완료일', finishLine(asObj(s.finish))],
    ['크리티컬', criticalLine(asObj(s.critical))],
    ['기한까지 여유', floatLine(asObj(s.finish_float))],
    ['바뀐 액티비티', asNum(s.changed_count) === null ? null : `${s.changed_count}개`],
    ['조건 점검', checkLine(check)],
  ];
  const violations = asList(check.violations).map((v) => asText(asObj(v).message)).filter(Boolean);
  const changed = asList(s.conditions_changed).map(asObj);
  return (
    <>
      <dl className="ch-kv">
        {rows
          .filter((r): r is [string, string] => r[1] !== null)
          .map(([k, v]) => (
            <div key={k}>
              <dt>{k}</dt>
              <dd className="ch-wrap">{v}</dd>
            </div>
          ))}
        {changed.length > 0 && (
          <div>
            <dt>바뀐 조건</dt>
            <dd>
              <ul className="ch-plain">
                {changed.map((c, i) => (
                  <li key={i} className="ch-wrap">{`${asText(c.name) || asText(c.id)} ${asText(c.before) || '없음'} → ${asText(c.after) || '없음'}`}</li>
                ))}
              </ul>
            </dd>
          </div>
        )}
      </dl>
      {violations.length > 0 && (
        <ul className="ch-plain ch-violations">
          {violations.map((m, i) => (
            <li key={i} className="ch-wrap">{m}</li>
          ))}
        </ul>
      )}
    </>
  );
}

/** 근무일 차이 글: 3 → "+3일", -3 → "−3일", 0 → "0일"(서버가 센 값을 그대로 보인다). */
export const signedDays = (n: number) => (n > 0 ? `+${n}일` : n < 0 ? `−${-n}일` : '0일');

/** 원 → 글. 1만 원 아래는 원 그대로(9,000원), 그 밖은 만 원 단위 반올림(930만 원), 1억 이상은 억·만(1억 2,000만 원). */
export function won(v: number): string {
  const n = (x: number) => x.toLocaleString('ko-KR');
  if (Math.abs(v) < 10_000) return `${n(v)}원`;
  const man = Math.round(v / 10_000);
  if (Math.abs(man) < 10_000) return `${n(man)}만 원`;
  const eok = Math.trunc(man / 10_000);
  const rest = Math.abs(man % 10_000);
  return rest ? `${n(eok)}억 ${n(rest)}만 원` : `${n(eok)}억 원`;
}

const RULE_SCOPES: Record<string, string> = { domain: '분야 전체', schedule: '이 일정' };

/**
 * 내 규칙(승인·자동 적용 summary.rule {scope, text} 또는 rule_saved 카드의 rule {scope, condition{text}}) 한 줄. 글이 없으면 null.
 * title 에 이미 규칙 글이 있으면(「내 규칙 저장 — <글>」 제목) 글을 되풀이하지 않고 범위만 보인다.
 */
export function ruleLine(rule: unknown, title = ''): string | null {
  const r = asObj(rule);
  const text = asText(r.text) || asText(asObj(r.condition).text);
  if (!text) return null;
  const scope = RULE_SCOPES[asText(r.scope)];
  if (title.includes(text)) return scope ? `내 규칙 범위: ${scope}` : null;
  return `내 규칙 저장: ${text}${scope ? ` (${scope})` : ''}`;
}

export const reasonTone = (r: string) => (r === 'condition_violated' ? 'danger' : 'warning');
export { reasonLabel };
