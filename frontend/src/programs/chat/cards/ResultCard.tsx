import { useEffect, useState } from 'react';
import { useCurrentSchedule } from '../../../os/currentSchedule';
import { useWindows } from '../../../os/windowStore';
import { reviewApi, saveText, type Review } from '../../../shared/draftReview';
import Badge from '../../../shared/ui/Badge';
import Button from '../../../shared/ui/Button';
import { useChat } from '../chatStore';
import { dotDate } from '../labels';
import { asList, asNum, asObj, asText, Card, type CardCtx, type CardProps } from './Card';
import './cards2.css';

/** 가정을 받친 근거 번호(evidence_id) — 대화 글의 "[근거 n]" 과 근거 카드의 번호와 같다. */
function Cites({ ids }: { ids: unknown }) {
  const list = asList(ids).map(asNum).filter((n): n is number => n !== null);
  if (list.length === 0) return null;
  return (
    <span className="ch-cites">
      {list.map((n) => (
        <span key={n} className="ch-cite">{`[근거 ${n}]`}</span>
      ))}
    </span>
  );
}

function openGantt(sid: number, name: string) {
  useCurrentSchedule.getState().setCurrent({ id: sid, name });
  useWindows.getState().open('gantt', { id: String(sid) });
}

/**
 * 생성이 만든 초안(reviewable)의 지금 상태. 카드가 뜰 때와 이 대화의 턴이 끝날 때마다 다시 읽는다. 읽기 실패·초안 아님은 null.
 */
function useDraftStatus(draftId: number | null, streaming: boolean) {
  const [review, setReview] = useState<Review | null>(null);
  useEffect(() => {
    if (draftId === null || streaming) return;
    let live = true;
    reviewApi.get(draftId).then(
      (r) => live && setReview(r),
      () => live && setReview(null),
    );
    return () => void (live = false);
  }, [draftId, streaming]);
  return review;
}

const ANSWERING = '에이전트가 답하는 중입니다. 끝난 뒤 눌러 주세요.';

/**
 * 초안 상태에 맞는 단추: open → [초안 검토]·[이대로 저장 요청] · waiting → [승인함에서 보기] · saved → [간트차트 열기].
 * 대화가 답하는 중에는 보내기가 거절되므로 [이대로 저장 요청]을 끈다.
 */
function DraftActions({ review, ctx, name, answering }: { review: Review; ctx: CardCtx; name: string; answering: boolean }) {
  const id = review.draft_id;
  const sid = review.schedule_id;
  const session = review.chat_session_id ?? ctx.sessionId;
  return (
    <div className="ch-actions">
      {review.status === 'open' && (
        <>
          <Button onClick={() => useWindows.getState().open('draft-review', { id: String(id), ...(session !== null && { session: String(session) }) })}>초안 검토</Button>
          <Button variant="primary" disabled={answering} title={answering ? ANSWERING : undefined} onClick={() => void ctx.sendText(saveText(id))}>
            이대로 저장 요청
          </Button>
        </>
      )}
      {review.status === 'waiting' && <Button onClick={() => useWindows.getState().open('approvals')}>승인함에서 보기</Button>}
      {review.status === 'saved' && sid !== null && (
        <Button variant="primary" onClick={() => openGantt(sid, review.title || name)}>
          간트차트 열기
        </Button>
      )}
    </div>
  );
}

/**
 * 생성 결과 카드(generate.run 의 generation_result): 준공·액티비티·크리티컬·가정(받친 근거 번호)·남은 위반·점검하지 않은 조건.
 * 자동 점검 안 된 조건은 따로 세고 통과라고 쓰지 않는다.
 */
export default function ResultCard({ data, ctx }: CardProps) {
  const ok = data.ok === true;
  const assumptions = asList(data.assumptions).map(asObj);
  const violations = asList(data.violations).map((v) => asText(asObj(v).message)).filter(Boolean);
  const conflict = asList(data.conflict).map(asText).filter(Boolean);
  const uncheckable = asNum(data.uncheckable_count) ?? 0;
  const invalid = asNum(data.invalid_count) ?? 0;
  const finish = dotDate(data.finish);
  const sid = asNum(data.schedule_id);
  const titleName = asText(data.title) || (sid !== null ? `일정 ${sid}` : '새 일정');
  const sessionId = ctx.sessionId;
  const answering = useChat((s) => sessionId !== null && s.threads[sessionId]?.streaming === true);
  const review = useDraftStatus(data.reviewable === true ? asNum(data.draft_id) : null, answering);
  return (
    <Card title="결과" tone={ok ? undefined : 'warn'} extra={ok ? undefined : <Badge tone="warning">초안에 문제가 남음</Badge>}>
      {asText(data.reason) && <p className="ch-wrap">{asText(data.reason)}</p>}
      <ul className="ch-plain ch-lines">
        {finish && (
          <li>
            완료 <b>{finish}</b>
          </li>
        )}
        <li>
          액티비티 <b>{asNum(data.activity_count) ?? 0}</b>개 · 크리티컬 <b>{asNum(data.critical_count) ?? 0}</b>개
        </li>
        {assumptions.map((a, i) => (
          <li key={i} className="ch-wrap">
            가정: {asText(a.label)} <b>{asText(a.value)}</b>
            <Cites ids={a.evidence_ids} />
          </li>
        ))}
        {violations.length > 0 && <li>남은 위반 {violations.length}개</li>}
        {uncheckable > 0 && <li>자동 점검 안 됨 {uncheckable}개</li>}
        {invalid > 0 && <li>형식이 틀린 조건 {invalid}개</li>}
        {conflict.length > 0 && <li className="ch-wrap">서로 맞지 않는 조건: {conflict.join(', ')}</li>}
      </ul>
      {violations.length > 0 && (
        <ul className="ch-plain ch-violations">
          {violations.map((m, i) => (
            <li key={i} className="ch-wrap">{m}</li>
          ))}
        </ul>
      )}
      {review ? (
        <DraftActions review={review} ctx={ctx} name={titleName} answering={answering} />
      ) : (
        sid !== null && (
          <div className="ch-actions">
            <Button variant="primary" onClick={() => openGantt(sid, titleName)}>
              간트차트 열기
            </Button>
          </div>
        )
      )}
    </Card>
  );
}
