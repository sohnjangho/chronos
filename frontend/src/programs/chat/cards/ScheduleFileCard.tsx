// 공정표 파일 확인 카드(card:schedule_file). [일정 초안으로 가져오기]로 에이전트에게 요청한다.
// 서버(backend/app/tools/generate/import_schedule.py)가 읽은 방법(method)을 보내면 두 꼴(표 · 판독 — 미리 보기 표)이고, 없으면 옛 카드 모양.
// 파일·LLM 에서 온 글(칸 이름·알림·작업 이름)은 글로만 그린다.
import { useState } from 'react';
import { domainLabel } from '../../../shared/domainLabels';
import Badge from '../../../shared/ui/Badge';
import Button from '../../../shared/ui/Button';
import { useChat } from '../chatStore';
import { dotDate } from '../labels';
import { asList, asNum, asObj, asText, Card, type CardProps } from './Card';
import './cards2.css';

const NOTES_SHOWN = 3;
const PREVIEW_ROWS = 10;
const READ_HINT = '판독한 값입니다 — 가져온 뒤 초안 검토에서 확인하세요';
const DASH = '–';

/**
 * 알림 줄(서버가 묶어 보낸 기계 출력). limit 줄까지는 한 줄 말줄임(title 에 다), 넘으면 [알림 모두 보기 (n)]로 펴서
 * 줄을 바꿔 다 보인다. 알림이 없으면 아무것도 그리지 않는다.
 */
export function NoteLines({ notes, limit }: { notes: string[]; limit: number }) {
  const [open, setOpen] = useState(false);
  if (notes.length === 0) return null;
  return (
    <>
      <ul className="ch-plain" aria-label="알림">
        {(open ? notes : notes.slice(0, limit)).map((t, i) => (
          <li key={i} className={`ch-muted ${open ? 'ch-wrap' : 'ch-ellipsis'}`} title={t}>
            {t}
          </li>
        ))}
      </ul>
      {notes.length > limit && (
        <div className="ch-actions">
          <Button onClick={() => setOpen((v) => !v)}>{open ? '접기' : `알림 모두 보기 (${notes.length})`}</Button>
        </div>
      )}
    </>
  );
}

/** 건너뛴 줄 한 줄: 「건너뛴 줄 {합}개 — {까닭} {n} · …」. 없으면 null. */
function skippedLine(skipped: unknown): string | null {
  const items = asList(skipped).map(asObj).map((s) => ({ reason: asText(s.reason), count: asNum(s.count) ?? 0 }));
  const total = items.reduce((n, s) => n + s.count, 0);
  return total > 0 ? `건너뛴 줄 ${total}개 — ${items.map((s) => `${s.reason} ${s.count}`).join(' · ')}` : null;
}

/** 판독 미리 보기(앞 10줄): 이름·기간·시작·종료. 칸 글은 한 줄 말줄임(title 에 다), 빈 칸은 「–」. */
function Preview({ rows }: { rows: unknown }) {
  const lines = asList(rows).slice(0, PREVIEW_ROWS).map(asObj);
  return (
    <table className="ch-preview" aria-label="판독 미리 보기">
      <thead>
        <tr>
          <th className="ch-ellipsis">이름</th>
          <th className="ch-ellipsis is-od">기간</th>
          <th className="ch-ellipsis is-day">시작</th>
          <th className="ch-ellipsis is-day">종료</th>
        </tr>
      </thead>
      <tbody>
        {lines.map((r, i) => {
          const od = asNum(r.od);
          const cells = [asText(r.name), od === null ? '' : `${od}일`, dotDate(r.start), dotDate(r.finish)].map((v) => v || DASH);
          return (
            <tr key={i}>
              {cells.map((v, k) => (
                <td key={k} className="ch-ellipsis" title={k === 0 ? v : undefined}>
                  {v}
                </td>
              ))}
            </tr>
          );
        })}
      </tbody>
    </table>
  );
}

/** 읽은 방법이 있는 카드: 방법·작업 수(판독이면 배지) · 시트 · 찾은 칸·빠진 칸 · 건너뛴 줄 · 알림 · 판독 미리 보기. */
function ReadBody({ data, found, missing }: { data: CardProps['data']; found: string[]; missing: string[] }) {
  const sheet = asText(data.sheet);
  const skipped = skippedLine(data.skipped);
  const preview = asList(data.preview);
  return (
    <>
      <p className="ch-option-h">
        {data.read_by === 'llm' && <Badge tone="warning">판독</Badge>}
        <span className="ch-wrap">{`${asText(data.method)} · 작업 ${(asNum(data.rows) ?? 0).toLocaleString()}개`}</span>
      </p>
      {sheet && (
        <p className="ch-muted ch-ellipsis" title={sheet}>
          {`시트 「${sheet}」`}
        </p>
      )}
      {found.length > 0 && <p className="ch-muted ch-wrap">{`찾은 칸: ${found.join(', ')}`}</p>}
      {missing.length > 0 && <p className="ch-muted ch-wrap">{`빠진 칸: ${missing.join(', ')}`}</p>}
      {skipped && <p className="ch-muted ch-wrap">{skipped}</p>}
      <NoteLines notes={asList(data.notes).map(asText).filter(Boolean)} limit={NOTES_SHOWN} />
      {preview.length > 0 && (
        <>
          <Preview rows={preview} />
          <p className="ch-muted ch-wrap">{READ_HINT}</p>
        </>
      )}
    </>
  );
}

export default function ScheduleFileCard({ data }: CardProps) {
  const fileId = asNum(data.file_id);
  const sheet = asText(data.sheet);
  const rows = asNum(data.rows);
  const found = asList(data.columns_found).map((v) => String(v));
  const missing = asList(data.missing).map((v) => String(v));
  // 단추로 가져올 때 쓸 기본 분야·정밀도(서버 files/schedule_import.defaults — 모델이 빼면 이 값으로 채운다)
  const domain = asText(data.domain);
  const level = asText(data.level);

  function importDraft() {
    if (fileId === null) return;
    // 서버(agent/loop.py IMPORT_BUTTON)가 이 글을 알아보고 가져오기로 부른다 — 바꾸면 둘 다 바꾼다.
    void useChat.getState().send(`네, 확인했으니 이 파일(#${fileId})을 일정 초안으로 가져와 줘.`);
  }

  return (
    <Card title="공정표 파일">
      {asText(data.method) ? (
        <ReadBody data={data} found={found} missing={missing} />
      ) : (
        <>
          <p className="ch-wrap">
            {sheet ? `시트 「${sheet}」` : '표'}
            {rows !== null ? ` · ${rows.toLocaleString()}행` : ''}
          </p>
          {found.length > 0 && <p className="ch-muted ch-wrap">{`찾은 열: ${found.join(', ')}`}</p>}
          {missing.length > 0 && <p className="ch-muted ch-wrap">{`비어 있는 열: ${missing.join(', ')}`}</p>}
        </>
      )}
      {domain && level && <p className="ch-muted ch-wrap">{`가져올 때: 분야 ${domainLabel(domain)} · 정밀도 ${level}`}</p>}
      {fileId !== null && (
        <div className="ch-actions">
          <Button variant="primary" onClick={importDraft}>
            일정 초안으로 가져오기
          </Button>
        </div>
      )}
    </Card>
  );
}
