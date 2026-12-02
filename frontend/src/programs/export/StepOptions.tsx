// ② 옵션: Options 전체를 형식·대상에 맞는 묶음으로. ③ 위 줄의 자주 바꾸는 옵션(Quick)도 같은 부품을 쓴다.
// 옵션은 화면 상태일 뿐이다 — 미리보기·파일에 싣는 것은 형식마다의 미리보기(엑셀은 exportApi.bookBody)가 한다.
import { useState, type ReactNode } from 'react';
import type { Format, Target } from '../../shared/export/open';
import { EXPORT_OPTIONS } from '../../shared/milestones/format';
import { COLUMNS } from '../../shared/schedule/columns';
import { columnsOf, FORMAT_NAME, type Options, type State } from './exportState';

type Patch = (patch: Partial<Options>) => void;

/** 기간 범위를 고르는 대상(간트 쪽을 기간으로 자르는 것만 — 설계 5절) · 쪽 폭 맞춤 · 묶음 펼침 · 왼쪽 표 칸을 고르는 대상. */
export const RANGED: readonly Target[] = ['gantt', 'draft'];
const FIT: readonly Target[] = ['gantt', 'draft']; // 비교의 나란한 간트는 늘 한 장 폭에 맞춘다
export const TREE: readonly Target[] = ['gantt', 'draft'];
const LEFT: readonly Target[] = ['gantt', 'table', 'draft'];
const PLAN: readonly Target[] = ['gantt', 'table', 'draft'];

function Seg<T extends string>({ label, value, choices, onPick }: { label: string; value: T; choices: [T, string][]; onPick(v: T): void }) {
  return (
    <div className="xp-seg" role="group" aria-label={label}>
      {choices.map(([v, name]) => (
        <button key={v} type="button" aria-pressed={v === value} onClick={() => onPick(v)}>
          {name}
        </button>
      ))}
    </div>
  );
}

function Check({ on, onChange, children }: { on: boolean; onChange(v: boolean): void; children: ReactNode }) {
  return (
    <label className="xp-check">
      <input type="checkbox" checked={on} onChange={(e) => onChange(e.target.checked)} />
      {children}
    </label>
  );
}

function Row({ k, children }: { k: string; children: ReactNode }) {
  return (
    <div className="xp-row">
      <div className="xp-row-k">{k}</div>
      <div className="xp-row-v">{children}</div>
    </div>
  );
}

export const Paper = ({ o, set }: { o: Options; set: Patch }) => <Seg label="용지" value={o.paper} choices={[['A3', 'A3'], ['A4', 'A4']]} onPick={(paper) => set({ paper })} />;
export const Orient = ({ o, set }: { o: Options; set: Patch }) => (
  <Seg label="방향" value={o.landscape ? 'l' : 'p'} choices={[['l', '가로'], ['p', '세로']]} onPick={(v) => set({ landscape: v === 'l' })} />
);
export const BarUnit = ({ o, set }: { o: Options; set: Patch }) => (
  <Seg label="칸 단위" value={o.barUnit} choices={[['day', '일'], ['week', '주'], ['month', '월']]} onPick={(barUnit) => set({ barUnit })} />
);
/** CPM 쪽 나누기(설계 5절): 한 장에 맞춤 · 여러 장으로 이어 붙이기. */
export const CpmMode = ({ o, set }: { o: Options; set: Patch }) => (
  <Seg label="쪽 나누기" value={o.cpmMode} choices={[['fit', '한 장에 맞춤'], ['tile', '여러 장으로 이어 붙이기']]} onPick={(cpmMode) => set({ cpmMode })} />
);

/** 기간 범위: 전체 · 직접 고르기(시작 ~ 끝). 직접 고르기의 처음 값은 일정의 시작·완료일(onRange 가 채운다 — 빈 날짜로 켜지지 않는다). */
export function Range({ o, set, onRange }: { o: Options; set: Patch; onRange(): void }) {
  const r = o.range;
  return (
    <span className="xp-range">
      <Seg label="기간 범위" value={r ? 'pick' : 'all'} choices={[['all', '전체'], ['pick', '직접 고르기']]} onPick={(v) => (v === 'all' ? set({ range: null }) : !r && onRange())} />
      {r && (
        <>
          <input type="date" aria-label="기간 시작" value={r.start} onChange={(e) => set({ range: { ...r, start: e.target.value } })} />
          <span aria-hidden="true">~</span>
          <input type="date" aria-label="기간 끝" value={r.end} onChange={(e) => set({ range: { ...r, end: e.target.value } })} />
        </>
      )}
    </span>
  );
}

/** 시트 고르기: 모두 켜져 있으면 null(모두). 하나는 남긴다. 목록(names)은 미리보기가 준 이 대상의 시트 — 아직 모르면 읽는 중. */
export function Sheets({ names, o, set }: { names: readonly string[] | undefined; o: Options; set: Patch }) {
  if (!names) return <span className="xp-muted">시트 목록을 읽는 중…</span>;
  const all = names;
  const picked = o.sheets ?? all;
  const toggle = (name: string, on: boolean) => {
    const next = all.filter((s) => (s === name ? on : picked.includes(s)));
    if (next.length) set({ sheets: next.length === all.length ? null : next });
  };
  return (
    <span className="xp-checks" role="group" aria-label="시트">
      {all.map((s) => (
        <Check key={s} on={picked.includes(s)} onChange={(v) => toggle(s, v)}>
          {s}
        </Check>
      ))}
    </span>
  );
}

function XlsxOptions({ target, o, set, names }: { target: Target; o: Options; set: Patch; names?: readonly string[] }) {
  return (
    <>
      <Row k="시트">
        <Sheets names={names} o={o} set={set} />
      </Row>
      {TREE.includes(target) && (
        <Row k="간트 칸 단위">
          <BarUnit o={o} set={set} />
        </Row>
      )}
      {PLAN.includes(target) && (
        <Row k="시작·종료">
          <Seg label="시작·종료" value={o.usePlan ? 'plan' : 'now'} choices={[['now', '지금 일정'], ['plan', '계획(Plan)']]} onPick={(v) => set({ usePlan: v === 'plan' })} />
        </Row>
      )}
      <Row k="파일 이름">
        <input className="xp-input" aria-label="파일 이름" placeholder="비우면 일정 이름과 날짜로" value={o.fileName ?? ''} onChange={(e) => set({ fileName: e.target.value || null })} />
      </Row>
    </>
  );
}

/** 그 대상 자리의 칸만 바꾼다(간트·초안의 왼쪽 표와 스케줄표의 보이는 칸은 따로 쥔다). */
function LeftColumns({ target, o, set }: { target: Target; o: Options; set: Patch }) {
  const mine = columnsOf(o, target);
  const slot = target === 'table' ? 'table' : 'tree';
  const toggle = (key: string, on: boolean) => set({ columns: { ...o.columns, [slot]: on ? [...mine, key] : mine.filter((k) => k !== key) } });
  return (
    <span className="xp-checks" role="group" aria-label="왼쪽 표 칸">
      {COLUMNS.map((c) => (
        <Check key={c.key} on={mine.includes(c.key)} onChange={(v) => toggle(c.key, v)}>
          {c.header}
        </Check>
      ))}
    </span>
  );
}

/** 여백(mm): 글자마다가 아니라 입력이 끝났을 때(blur · Enter) 0~30 으로 잘라 반영한다 — 고치는 중에 쪽 나눔(옮긴 경계)이 흔들리지 않게. */
function Margin({ o, set }: { o: Options; set: Patch }) {
  const [text, setText] = useState(String(o.marginMm));
  const [was, setWas] = useState(o.marginMm);
  if (was !== o.marginMm) {
    setWas(o.marginMm); // 밖에서 바뀌면(되돌리기 등) 그 값으로
    setText(String(o.marginMm));
  }
  const commit = () => {
    const v = Math.max(0, Math.min(30, Number(text) || 0));
    setText(String(v));
    if (v !== o.marginMm) set({ marginMm: v });
  };
  return (
    <label className="xp-inline">
      <input
        className="xp-input xp-num" type="number" min={0} max={30} aria-label="여백(mm)" value={text}
        onChange={(e) => setText(e.target.value)} onBlur={commit} onKeyDown={(e) => e.key === 'Enter' && commit()}
      />
      mm
    </label>
  );
}

function PdfOptions({ target, o, set, onRange }: { target: Target; o: Options; set: Patch; onRange(): void }) {
  if (target === 'report') return <p className="xp-muted">보고서는 보고서 화면의 [인쇄]와 같은 본문을 인쇄합니다 — 용지·쪽 나눔은 인쇄 창에서 정해집니다.</p>;
  return (
    <>
      <Row k="용지">
        <Paper o={o} set={set} />
      </Row>
      <Row k="방향">
        <Orient o={o} set={set} />
      </Row>
      <Row k="여백">
        <Margin o={o} set={set} />
      </Row>
      {RANGED.includes(target) && (
        <Row k="기간 범위">
          <Range o={o} set={set} onRange={onRange} />
        </Row>
      )}
      {TREE.includes(target) && (
        <Row k="간트 칸 단위">
          <BarUnit o={o} set={set} />
        </Row>
      )}
      {target === 'cpm' && (
        <Row k="쪽 나누기">
          <CpmMode o={o} set={set} />
        </Row>
      )}
      <Row k="쪽마다">
        <span className="xp-checks">
          <Check on={o.headFoot} onChange={(headFoot) => set({ headFoot })}>머리말·꼬리말(제목·쪽 번호)</Check>
          <Check on={o.mono} onChange={(mono) => set({ mono })}>흑백으로</Check>
          {FIT.includes(target) && <Check on={o.fitWidth} onChange={(fitWidth) => set({ fitWidth })}>기간을 한 장 폭에 맞춤</Check>}
          {TREE.includes(target) && <Check on={o.expandAll} onChange={(expandAll) => set({ expandAll })}>접은 묶음도 모두 펼침</Check>}
        </span>
      </Row>
      {target === 'milestones' && (
        <Row k="넣을 것">
          <span className="xp-checks">
            <Check on={o.msPlan} onChange={(msPlan) => set({ msPlan })}>{EXPORT_OPTIONS.plan}</Check>
            <Check on={o.msDone} onChange={(msDone) => set({ msDone })}>{EXPORT_OPTIONS.done}</Check>
            <Check on={o.msWhy} onChange={(msWhy) => set({ msWhy })}>{EXPORT_OPTIONS.why}</Check>
          </span>
        </Row>
      )}
      {LEFT.includes(target) && (
        <Row k={target === 'table' ? '보이는 칸' : '왼쪽 표 칸'}>
          <LeftColumns target={target} o={o} set={set} />
          <span className="xp-muted xp-hint">{columnsOf(o, target).length ? '' : target === 'table' ? '고르지 않으면 스케줄표의 기본 칸' : '고르지 않으면 WBS/ID·이름만'}</span>
        </Row>
      )}
    </>
  );
}

/** 원본 양식의 옵션(② 와 ③ 위 줄이 같은 부품): 시작·종료 값 · 없는 작업 덧붙임 · 바뀐 줄만 보기(화면만의 옵션 — 미리보기를 다시 부르지 않는다). */
export const PlanSeg = ({ o, set }: { o: Options; set: Patch }) => (
  <Seg label="시작·종료" value={o.usePlan ? 'plan' : 'now'} choices={[['now', '지금 일정'], ['plan', '계획(Plan)']]} onPick={(v) => set({ usePlan: v === 'plan' })} />
);
export const Append = ({ o, set }: { o: Options; set: Patch }) => <Check on={o.append} onChange={(append) => set({ append })}>없는 작업 끝에 덧붙임</Check>;
export const ChangedOnly = ({ o, set }: { o: Options; set: Patch }) => <Check on={o.changedOnly} onChange={(changedOnly) => set({ changedOnly })}>바뀐 줄만 보기</Check>;

function OriginalOptions({ o, set }: { o: Options; set: Patch }) {
  return (
    <>
      <Row k="시작·종료">
        <PlanSeg o={o} set={set} />
      </Row>
      <Row k="일정에만 있는 작업">
        <Append o={o} set={set} />
      </Row>
      <Row k="미리보기">
        <ChangedOnly o={o} set={set} />
      </Row>
    </>
  );
}

const BODY: Record<Format, (p: { target: Target; o: Options; set: Patch; onRange(): void; names?: readonly string[] }) => ReactNode> = {
  xlsx: XlsxOptions,
  pdf: PdfOptions,
  original: OriginalOptions,
  docx: () => <p className="xp-muted">Word 는 보고서 화면에서 내려받는 것과 같은 파일입니다 — 고를 옵션이 없습니다.</p>,
};

export default function StepOptions({ state, label, set, onRange }: { state: State; label: string; set: Patch; onRange(): void }) {
  const Body = BODY[state.format];
  return (
    <div className="xp-step2">
      <p className="xp-chosen-line">
        <span className="xp-tag">{label}</span>
        <span className="xp-tag">{FORMAT_NAME[state.format]}</span>
        <span className="xp-muted">① 에서 고름</span>
      </p>
      <Body target={state.target} o={state.options} set={set} onRange={onRange} names={state.sheetNames[state.target]} />
    </div>
  );
}
