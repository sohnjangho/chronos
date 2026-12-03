// 공정표 파일 확인 카드(card:schedule_file). [일정 초안으로 가져오기]로 에이전트에게 요청한다.
// 서버(backend/app/tools/generate/import_schedule.py)가 읽은 방법(method)을 보내면 두 꼴(표 · 판독 — 미리 보기 표)이고, 없으면 옛 카드 모양.
// 파일·LLM 에서 온 글(칸 이름·알림·작업 이름)은 글로만 그린다.
import { domainLabel } from '../../../shared/domainLabels';
import Badge from '../../../shared/ui/Badge';
import Button from '../../../shared/ui/Button';
import { useChat } from '../chatStore';
import { dotDate } from '../labels';
import { ANSWERING, asList, asNum, asObj, asText, Card, NoteLines, type CardProps } from './Card';
import './cards2.css';

const NOTES_SHOWN = 6; // 서버가 묶어 보내는 줄 수(5줄 + 「외 n개」) 이상 — 다시 접지 않는다
const GROUP_ROWS = '묶음 제목 줄'; // 서버(files/schedule_import.GROUP_SKIP)의 까닭 — 건너뛴 것이 아니라 WBS 이름으로 쓴 줄
const PREVIEW_ROWS = 10;
const READ_HINT = '판독한 값입니다 — 가져오기 전에 아래 값을 확인하세요';
const DASH = '–';
const INTERPRETED_SHOWN = 3;

/** 작업으로 읽지 않은 줄 한 줄: 「B열이 빈 줄 2개 건너뜀 · 묶음 제목 줄 3개는 WBS 이름으로 씀」. 없으면 null. */
function skippedLine(skipped: unknown): string | null {
  const items = asList(skipped)
    .map(asObj)
    .map((s) => ({ reason: asText(s.reason), count: asNum(s.count) ?? 0, examples: asList(s.examples).map(asText).filter(Boolean) }))
    .filter((s) => s.count > 0);
  const parts = items.map((s) => {
    const base = s.reason.startsWith(GROUP_ROWS) ? `${GROUP_ROWS} ${s.count}개는 WBS 이름으로 씀` : `${s.reason} ${s.count}개 건너뜀`;
    return s.examples.length > 0 ? `${base}: '${s.examples[0]}'${s.count > 1 ? ' 외' : ''}` : base;
  });
  return parts.length > 0 ? parts.join(' · ') : null;
}

/** 건너뛴 줄 줄의 title: 예시 전부(쉼표로). 예시가 없으면 undefined. */
function skippedTitle(skipped: unknown): string | undefined {
  const all = asList(skipped).flatMap((s) => asList(asObj(s).examples).map(asText).filter(Boolean));
  return all.length > 0 ? all.join(', ') : undefined;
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

/** LLM 이 해석한 칸(서버가 20줄 + 「외 n개」로 묶어 보낸다): 수 안내 + 앞 3줄(펴면 다). 없거나 0이면 그리지 않는다. */
function Interpreted({ value }: { value: unknown }) {
  const o = asObj(value);
  const count = asNum(o.count) ?? 0;
  if (count <= 0) return null;
  return (
    <>
      <p className="ch-muted ch-wrap">{`LLM 이 해석한 칸 ${count}개 — 가져오기 전에 값을 확인하세요`}</p>
      <NoteLines notes={asList(o.lines).map(asText).filter(Boolean)} limit={INTERPRETED_SHOWN} label="해석한 칸" />
    </>
  );
}

/** 읽은 방법이 있는 카드: 방법·작업 수(판독이면 배지 — 방법 글은 「사진에서 읽음」) · 시트 · 찾은 칸·빠진 칸 · 건너뛴 줄 · 알림 · 판독 미리 보기(+ 「외 n줄」). */
function ReadBody({ data, found, missing }: { data: CardProps['data']; found: string[]; missing: string[] }) {
  const sheet = asText(data.sheet);
  const skipped = skippedLine(data.skipped);
  const preview = asList(data.preview);
  const more = (asNum(data.rows) ?? 0) - Math.min(preview.length, PREVIEW_ROWS); // 미리 보기에 없는 작업 줄 수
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
      {skipped && (
        <p className="ch-muted ch-wrap" title={skippedTitle(data.skipped)}>
          {skipped}
        </p>
      )}
      <NoteLines notes={asList(data.notes).map(asText).filter(Boolean)} limit={NOTES_SHOWN} />
      <Interpreted value={data.interpreted} />
      {preview.length > 0 && (
        <>
          <Preview rows={preview} />
          {more > 0 && <p className="ch-muted">{`외 ${more}줄`}</p>}
          <p className="ch-muted ch-wrap">{READ_HINT}</p>
        </>
      )}
    </>
  );
}

export default function ScheduleFileCard({ data, ctx }: CardProps) {
  const fileId = asNum(data.file_id);
  const sheet = asText(data.sheet);
  const rows = asNum(data.rows);
  const found = asList(data.columns_found).map((v) => String(v));
  const missing = asList(data.missing).map((v) => String(v));
  // 단추로 가져올 때 쓸 기본 분야·정밀도(서버 files/schedule_import.defaults — 모델이 빼면 이 값으로 채운다)
  const domain = asText(data.domain);
  const level = asText(data.level);
  const sessionId = ctx.sessionId;
  const answering = useChat((s) => sessionId !== null && s.threads[sessionId]?.streaming === true); // ResultCard 와 같은 판단

  function importDraft() {
    if (fileId === null) return;
    // 서버(agent/loop.py IMPORT_BUTTON)가 이 글을 알아보고 가져오기로 부른다 — 바꾸면 둘 다 바꾼다.
    void useChat.getState().send(`네, 확인했으니 이 파일(#${fileId})을 일정 초안으로 가져와 줘.`);
  }

  return (
    <Card title="일정표 파일">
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
          <Button variant="primary" disabled={answering} title={answering ? ANSWERING : undefined} onClick={importDraft}>
            일정 초안으로 가져오기
          </Button>
        </div>
      )}
    </Card>
  );
}
