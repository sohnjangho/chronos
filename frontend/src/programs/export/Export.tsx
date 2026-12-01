import { Fragment, useCallback, useEffect, useMemo, useState, type ReactNode } from 'react';
import { useCurrentSchedule } from '../../os/currentSchedule';
import type { ProgramProps } from '../../os/registry';
import { useWindows } from '../../os/windowStore';
import { ApiError } from '../../shared/api';
import { readExportParams, type ExportOpen } from '../../shared/export/open';
import { reviewApi } from '../../shared/draftReview';
import type { ScheduleView } from '../../shared/schedule/scheduleApi';
import Button from '../../shared/ui/Button';
import { BookSummary, useBook, useDownload } from './BookPreview';
import { base, bookBody, getOptions, spanOf, type OptionsOut, type Source } from './exportApi';
import { FORMAT_NAME, initial, isOn, picksOf, picksReady, reduce, type Action, type Options, type Picks, type State } from './exportState';
import { BreakView } from './pdf/BreakView';
import { useGanttPages, useGanttSetOf, useGanttView } from './pdf/GanttPages';
import { OTHER, useOtherSet } from './pdf/OtherPdf';
import { PdfPreview } from './pdf/PdfPreview';
import { ReportFrame } from './pdf/ReportFrame';
import { useLoad } from './pdf/useLoad';
import OriginalPreview from './OriginalPreview';
import StepOptions, { TREE } from './StepOptions';
import StepPreview, { PreviewBar } from './StepPreview';
import StepTargets from './StepTargets';
import './export.css';

const STEPS: [1 | 2 | 3, string][] = [
  [1, '무엇을 · 어떤 형식으로'],
  [2, '옵션'],
  [3, '미리보기 · 내보내기'],
];

const messageOf = (e: unknown) => (e instanceof ApiError ? e.message : '요청을 처리할 수 없습니다.');

/** 단계 칩(눌러 오간다). ① 에서 ②·③ 은 지금 대상·형식이 켜져 있고 고를 것(보고서·두 안)을 골랐을 때만 — ②·③ 에서 고른 것이 없으면 ① 로 데려간다(onStep). */
function Steps({ step, ready, onStep }: { step: 1 | 2 | 3; ready: boolean; onStep(n: 1 | 2 | 3): void }) {
  return (
    <nav className="xp-steps" aria-label="단계">
      {STEPS.map(([n, label]) => (
        <Fragment key={n}>
          {n > 1 && <span className="xp-step-line" aria-hidden="true" />}
          <button
            type="button"
            className={`xp-step${n === step ? ' is-now' : n < step ? ' is-done' : ''}`}
            aria-label={`${n} ${label}`}
            aria-current={n === step ? 'step' : undefined}
            disabled={n !== 1 && !ready && step === 1}
            onClick={() => onStep(n)}
          >
            <i aria-hidden="true">{n < step ? '✓' : n}</i>
            <span className="xp-step-label">{label}</span>
          </button>
        </Fragment>
      ))}
    </nav>
  );
}

/** [내려받기]/[인쇄] 단추 글. 원본 양식은 원본 파일의 확장자. */
function actionLabel(s: State, caps: OptionsOut): string {
  if (s.format === 'pdf') return '인쇄…';
  if (s.format === 'original') return `내려받기 (.${caps.source?.file_name.split('.').pop()?.toLowerCase() ?? 'xlsx'})`;
  return `내려받기 (.${s.format})`;
}

const HINT = {
  1: '다음 단계: 옵션을 고르고 → 미리보기를 본 뒤 [내려받기] 또는 [인쇄]',
  2: '옵션을 바꾼 뒤 미리보기에서 확인합니다',
} as const;

/** ③ 엑셀의 아래 줄: 요약(파일 이름 · 시트 수 · 줄 수)과 [내려받기] — 미리보기가 준비됐을 때만 켜진다. 다른 형식은 아직 꺼진 채. */
interface Xlsx { summary: ReactNode; can: boolean; run(): void }

/** 바닥 줄(스크롤 상자 밖 — 창 최소 크기에서도 보인다). ③ 의 [내려받기]/[인쇄]는 미리보기가 놓일 때까지 꺼져 있다. */
function Footer({ s, caps, label, ready, xlsx, onStep, onClose }: { s: State; caps: OptionsOut; label: string; ready: boolean; xlsx: Xlsx | null; onStep(n: 1 | 2 | 3): void; onClose(): void }) {
  return (
    <footer className="xp-foot" role="group" aria-label="내보내기 단추">
      <span className="xp-foot-note">
        {s.step === 3 && xlsx ? (
          xlsx.summary
        ) : s.step === 3 ? (
          <>
            <b>{label}</b> · {FORMAT_NAME[s.format]} — 미리보기 준비 중
          </>
        ) : (
          HINT[s.step]
        )}
      </span>
      <span className="xp-gap" />
      {s.step === 1 ? <Button onClick={onClose}>취소</Button> : <Button onClick={() => onStep(s.step === 3 ? 2 : 1)}>← 이전</Button>}
      {s.step === 3 ? (
        <Button variant="primary" disabled={!xlsx?.can} title={xlsx?.can ? undefined : '미리보기가 준비되면 누를 수 있습니다'} onClick={xlsx?.run}>
          {actionLabel(s, caps)}
        </Button>
      ) : (
        <Button variant="primary" disabled={!ready} onClick={() => onStep(s.step === 1 ? 2 : 3)}>
          {s.step === 1 ? '다음: 옵션 →' : '다음: 미리보기 →'}
        </Button>
      )}
    </footer>
  );
}

/** 서버(초안 책의 알림)와 같은 글. */
const NEWER = '더 새 초안이 있습니다';

/** ③ 간트·초안의 인쇄용 PDF: 쪽을 한 번 나눠 쪽 묶음(쪽별)과 쪽 나눔 보기에 함께 넘긴다 — 옮긴 경계는 옵션에 들어가 쪽 미리보기·인쇄가 같은 나눔을 쓴다. */
function GanttPdf({ view, s, src, label, onBack, patch, onUndoCuts, recheck }: {
  view: ScheduleView; s: State; src: Source; label: string; onBack(): void; patch(p: Partial<Options>): void; onUndoCuts(): void; recheck(): Promise<boolean>;
}) {
  const g = useGanttPages(view, s);
  const set = useGanttSetOf(view, s, g);
  // 초안: 같은 대화에 더 새 초안이 있으면 서버(초안 검토)가 알려 준다 — 미리보기 위에 한 줄(막지는 않는다)
  const review = useLoad(src.kind === 'draft' ? `${src.id}` : null, () => reviewApi.get(src.id));
  const newer = review.data?.newer_draft_id;
  const breaks =
    'pages' in g.plan ? (
      <BreakView
        view={view} rows={g.rows} marks={g.marks} plan={g.plan} box={g.box}
        onRowCuts={(rowCuts) => patch({ rowCuts })} onDateCuts={(dateCuts) => patch({ dateCuts })} onAuto={() => patch({ rowCuts: [], dateCuts: [] })}
      />
    ) : null;
  return <PdfPreview set={set} state={s} src={src} label={label} onBack={onBack} breaks={breaks} onUndoCuts={onUndoCuts} notice={newer ? `${NEWER} — 초안 #${newer}` : undefined} recheck={recheck} />;
}

function Wizard({ caps, open, src, windowId }: { caps: OptionsOut; open: ExportOpen; src: Source; windowId: string }) {
  const scheduleId = src.kind === 'schedule' ? src.id : null;
  const [s, setS] = useState(() => initial(open, caps));
  const act = useCallback((a: Action) => setS((prev) => reduce(prev, a, caps)), [caps]);
  const [picks, setPicks] = useState<Picks>(() => picksOf(open));
  const onPicks = useCallback((p: Partial<Picks>) => setPicks((prev) => ({ ...prev, ...p })), []);
  const ready = isOn(caps, s.target, s.format) && picksReady(s.target, picks);
  const label = caps.targets.find((t) => t.target === s.target)?.label ?? s.target;
  // 고를 것이 남았으면(보고서·두 안) 어느 단추로든 ① 로 — ③ 에서 먹통이 되지 않게
  const onStep = (n: 1 | 2 | 3) => act({ type: 'step', step: n === 1 || ready ? n : 1 });
  const set = (patch: Partial<State['options']>) => act({ type: 'options', patch });
  const onRange = () => void spanOf(src).then((range) => range && act({ type: 'options', patch: { range } }));
  // 엑셀: ②·③ 에서 미리보기를 부른다(② 에서는 시트 목록을 얻으려고). 받은 시트 목록은 그 대상의 것으로 기억한다.
  const body = s.step > 1 && s.format === 'xlsx' && ready ? bookBody(s, picks) : null;
  const book = useBook(src, body, s.target);
  const dl = useDownload(src, body, book);
  useEffect(() => {
    if (book.book && book.target) act({ type: 'sheetNames', target: book.target, names: book.book.all_sheets });
  }, [book.book]); // 새 책이 올 때만
  const xlsx = s.format === 'xlsx' ? { summary: book.book ? <BookSummary book={book.book} /> : '미리보기 불러오는 중…', can: dl.can, run: () => void dl.run() } : null;
  // 인쇄용 PDF(간트·초안): ③ 에서 일정(초안) 보기 자료를 읽어 쪽을 그린다 — 읽는 동안·못 읽으면 그 글
  const pdf = useGanttView(src, s.step === 3 && s.format === 'pdf' && TREE.includes(s.target) && ready);
  // 그 밖의 대상(스케줄표 · CPM · 공정률 · 비교): 대상마다의 자료로 쪽 묶음을
  const other = useOtherSet(src, s, picks, caps.name, s.step === 3 && s.format === 'pdf' && OTHER.includes(s.target) && ready);
  const pdfNote = s.step === 3 && s.format === 'pdf' && TREE.includes(s.target) ? (pdf.error ?? '미리보기 불러오는 중…') : other.note;
  // 보고서(인쇄용 PDF · Word): 서버 본문을 쪽 틀 안에 — 인쇄·내려받기는 지금의 보고서 방식
  const report = s.step === 3 && s.target === 'report' && (s.format === 'pdf' || s.format === 'docx') && ready ? picks.report : null;
  return (
    <div className="xp-root">
      <Steps step={s.step} ready={ready} onStep={onStep} />
      {s.step === 3 && <PreviewBar caps={caps} state={s} label={label} onFormat={(format) => act({ type: 'format', format })} onStep={onStep} set={set} onRange={onRange} />}
      {pdf.view && pdfNote ? (
        <GanttPdf view={pdf.view} s={s} src={src} label={label} onBack={() => onStep(2)} patch={set} onUndoCuts={() => act({ type: 'undoCuts' })} recheck={pdf.recheck} />
      ) : other.set ? (
        <PdfPreview set={other.set} state={s} src={src} label={label} onBack={() => onStep(2)} recheck={other.recheck} />
      ) : report !== null && scheduleId !== null ? (
        <ReportFrame scheduleId={scheduleId} reportId={report} state={s} onBack={() => onStep(2)} />
      ) : s.step === 3 && s.format === 'original' && ready ? (
        <OriginalPreview src={src} state={s} label={label} action={actionLabel(s, caps)} onBack={() => onStep(2)} />
      ) : (
        <>
          <div className={`xp-body xp-body-${s.step}`}>
            {s.step === 1 && (
              <StepTargets caps={caps} state={s} open={open} scheduleId={scheduleId} picks={picks} onPicks={onPicks} onTarget={(target) => act({ type: 'target', target })} onFormat={(format) => act({ type: 'format', format })} />
            )}
            {s.step === 2 && <StepOptions state={s} label={label} set={set} onRange={onRange} />}
            {s.step === 3 && <StepPreview state={s} label={label} book={book} note={pdfNote} />}
          </div>
          {s.step === 3 && dl.message && (
            <p className="xp-alert-line" role="alert">
              {dl.message}
            </p>
          )}
          <Footer s={s} caps={caps} label={label} ready={ready} xlsx={xlsx} onStep={onStep} onClose={() => useWindows.getState().close(windowId)} />
        </>
      )}
    </div>
  );
}

/** 켜짐/꺼짐을 읽는다. 같은 길이라도 창이 다시 열리면(params 객체가 바뀜) 다시 읽는다. n 은 읽은 횟수(마법사를 새로 시작하는 열쇠). */
function useCaps(src: Source | null, opened: unknown) {
  const [state, setState] = useState<{ caps: OptionsOut | null; error: string | null; n: number }>({ caps: null, error: null, n: 0 });
  const [tick, setTick] = useState(0);
  const key = src ? base(src) : null;
  useEffect(() => {
    if (!src) return;
    let live = true;
    setState((x) => ({ ...x, caps: null, error: null }));
    getOptions(src)
      .then((caps) => live && setState((x) => ({ caps, error: null, n: x.n + 1 })))
      .catch((e: unknown) => live && setState((x) => ({ ...x, error: messageOf(e) })));
    return () => {
      live = false;
    };
  }, [key, opened, tick]); // src 는 key 로 정해진다
  return { ...state, reload: () => setTick((t) => t + 1) };
}

function Empty({ text, onRetry }: { text: string; onRetry?: () => void }) {
  return (
    <div className="xp-root">
      <div className="xp-empty">
        <p role={onRetry ? 'alert' : undefined}>{text}</p>
        {onRetry && <Button onClick={onRetry}>다시 읽기</Button>}
      </div>
    </div>
  );
}

/**
 * 「내보내기」 창. params 는 shared/export/open.ts 의 exportParams. 일정은 인자의 id, 없으면 메뉴바의 지금 일정.
 * 초안 인자(draft)가 있으면 초안의 길(/api/drafts/{id}/export)로 묻는다. 무엇이 켜지고 꺼지는지와 까닭은 서버가 준 그대로.
 */
export default function Export({ windowId, params }: ProgramProps) {
  const open = useMemo(() => readExportParams(params), [params]);
  const current = useCurrentSchedule((st) => st.current?.id ?? null);
  const scheduleId = open.scheduleId ?? current;
  const src: Source | null = open.draft !== undefined ? { kind: 'draft', id: open.draft } : scheduleId !== null ? { kind: 'schedule', id: scheduleId } : null;
  const { caps, error, n, reload } = useCaps(src, params);
  const name = caps?.name;
  useEffect(() => {
    useWindows.getState().setTitle(windowId, name ? `내보내기 — ${name}` : '내보내기');
  }, [windowId, name]);
  if (!src) return <Empty text="메뉴바에서 일정을 먼저 고르세요." />;
  if (!caps) return <Empty text={error ?? '내보낼 수 있는 것을 읽는 중…'} onRetry={error ? reload : undefined} />;
  return <Wizard key={n} caps={caps} open={open} src={src} windowId={windowId} />;
}
