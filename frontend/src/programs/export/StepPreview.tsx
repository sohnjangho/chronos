// ③ 미리보기·내보내기. 위 줄(PreviewBar): 고른 것 한 줄 + 형식 바꾸기(대상은 그대로) + 자주 바꾸는 옵션 + [①·② 바꾸기].
// 가운데(StepPreview): 형식에 따라 엑셀 표(BookPreview) — 인쇄용 PDF 쪽은 Export 가 pdf/PdfPreview 로, 보고서는 pdf/ReportFrame 으로, 원본 양식은 OriginalPreview 로 놓는다
// (여기는 그 자료를 읽는 동안 · 못 읽음의 글, 아직 놓이지 않은 형식은 「미리보기 준비 중」).
import type { ReactNode } from 'react';
import type { Format } from '../../shared/export/open';
import { FORMATS } from '../../shared/export/open';
import Button from '../../shared/ui/Button';
import BookPreview, { type BookState } from './BookPreview';
import type { OptionsOut } from './exportApi';
import { FORMAT_NAME, FORMAT_SHORT, formatsOf, type Options, type State } from './exportState';
import { Append, BarUnit, ChangedOnly, CpmMode, Orient, Paper, PlanSeg, Range, RANGED, Sheets, TREE } from './StepOptions';

type Patch = (patch: Partial<Options>) => void;

/** 위 줄의 한 칸: 흐린 이름 + 부품. */
const K = ({ k, children }: { k: string; children: ReactNode }) => (
  <span className="xp-q">
    <span className="xp-muted">{k}</span>
    {children}
  </span>
);

/** 자주 바꾸는 옵션(설계 3절 보완 2): 용지·방향·기간 범위·칸 단위·CPM 쪽 나누기(PDF) · 칸 단위·시트 고르기(엑셀) · 시작·종료·덧붙임·바뀐 줄만(원본 양식). ② 에는 전체가 그대로 있다. 칸 단위는 엑셀·PDF 가 같은 값(barUnit)이다. */
function Quick({ state, set, onRange }: { state: State; set: Patch; onRange(): void }) {
  const { format, target, options: o } = state;
  return (
    <div className="xp-quick" role="group" aria-label="자주 바꾸는 옵션">
      {format === 'pdf' && target !== 'report' && (
        <>
          <K k="용지">
            <Paper o={o} set={set} />
          </K>
          <K k="방향">
            <Orient o={o} set={set} />
          </K>
          {RANGED.includes(target) && (
            <K k="기간">
              <Range o={o} set={set} onRange={onRange} />
            </K>
          )}
          {TREE.includes(target) && (
            <K k="칸 단위">
              <BarUnit o={o} set={set} />
            </K>
          )}
          {target === 'cpm' && (
            <K k="쪽 나누기">
              <CpmMode o={o} set={set} />
            </K>
          )}
        </>
      )}
      {format === 'original' && (
        <>
          <K k="시작·종료">
            <PlanSeg o={o} set={set} />
          </K>
          <Append o={o} set={set} />
          <ChangedOnly o={o} set={set} />
        </>
      )}
      {format === 'xlsx' && (
        <>
          {TREE.includes(target) && (
            <K k="칸 단위">
              <BarUnit o={o} set={set} />
            </K>
          )}
          <K k="시트">
            <Sheets names={state.sheetNames[target]} o={o} set={set} />
          </K>
        </>
      )}
    </div>
  );
}

interface BarProps {
  caps: OptionsOut;
  state: State;
  label: string;
  onFormat(f: Format): void;
  onStep(step: 1 | 2): void;
  set: Patch;
  onRange(): void;
}

/** 꺼진 형식의 까닭(서버 글 그대로)을 보이는 글로 — 같은 까닭은 형식 이름을 묶어 한 번. 시안 2 의 꺼진 카드처럼 「쓸 수 없음」 띠. */
function OffReasons({ formats }: { formats: ReturnType<typeof formatsOf> }) {
  const byReason = new Map<string, string[]>();
  for (const f of FORMATS) {
    const st = formats?.[f];
    if (st && !st.on) byReason.set(st.reason ?? '', [...(byReason.get(st.reason ?? '') ?? []), FORMAT_SHORT[f]]);
  }
  if (!byReason.size) return null;
  return (
    <p className="xp-off-line" role="note" aria-label="쓸 수 없는 형식">
      <span className="xp-off-k">쓸 수 없음</span>
      {[...byReason].map(([why, names]) => (
        <span key={why}>{names.length === 1 && why.startsWith(names[0]) ? why : `${names.join('·')}: ${why}`}</span>
      ))}
    </p>
  );
}

export function PreviewBar({ caps, state, label, onFormat, onStep, set, onRange }: BarProps) {
  const formats = formatsOf(caps, state.target);
  return (
    <div className="xp-pv-bar">
      <div className="xp-chosen-line" role="group" aria-label="고른 것">
        <span className="xp-tag">{label}</span>
        <span className="xp-tag">{FORMAT_NAME[state.format]}</span>
      </div>
      <K k="형식">
        <span className="xp-seg" role="group" aria-label="형식 바꾸기">
          {FORMATS.map((f) => (
            <button key={f} type="button" aria-pressed={f === state.format} disabled={!formats?.[f].on} title={formats?.[f].reason ?? undefined} onClick={() => onFormat(f)}>
              {FORMAT_SHORT[f]}
            </button>
          ))}
        </span>
      </K>
      <Quick state={state} set={set} onRange={onRange} />
      <span className="xp-gap" />
      <Button onClick={() => onStep(1)}>① 대상·형식 바꾸기</Button>
      <Button onClick={() => onStep(2)}>② 옵션 바꾸기</Button>
      <OffReasons formats={formats} />
    </div>
  );
}

/** note: 형식의 미리보기가 아직 놓이지 않은 까닭(읽는 중 · 못 읽음) — 있으면 「준비 중」 대신 그 글. */
/** 엑셀 ③ 위의 초안 띠 — 원본 양식의 띠(서버 DRAFT_NOTE)와 같은 글·같은 자리·같은 모습. */
export const DRAFT_BAND = '초안 · 저장 전 — 확정된 일정이 아닙니다';

export default function StepPreview({ state, label, book, note }: { state: State; label: string; book: BookState; note?: string }) {
  if (state.format === 'xlsx')
    return (
      <>
        {state.target === 'draft' && (
          <p className="xp-og-draft" role="note" aria-label="초안">
            {DRAFT_BAND}
          </p>
        )}
        <BookPreview state={book} />
      </>
    );
  if (note)
    return (
      <div className="xp-pv-empty" role="status" aria-label="미리보기">
        <b>{note}</b>
      </div>
    );
  return (
    <div className="xp-pv-empty" role="status" aria-label="미리보기">
      <b>미리보기 준비 중</b>
      <span className="xp-muted">{`${label} · ${FORMAT_NAME[state.format]} 미리보기가 여기에 놓입니다.`}</span>
    </div>
  );
}
