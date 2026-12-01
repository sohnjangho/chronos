// ③ 보고서(설계 5절): 서버가 이미 만드는 보고서 본문(html)을 쪽 틀(A4 세로 · 여백 16mm — 서버 본문의 @page 와 같은 종이) 안에
// iframe srcDoc 으로 보인다. 쪽은 브라우저가 나누므로 쪽 수를 미리 알 수 없다 — 아래 줄에 「쪽 수는 인쇄 창에서 정해집니다」.
// [인쇄]는 지금 방식 그대로(보고서 화면과 같은 exportReportFile html — 새 창에서 인쇄) + 인쇄 기록, Word 는 지금의 내려받기 그대로.
import { useRef, useState } from 'react';
import { ApiError } from '../../../shared/api';
import { exportReportFile, listReports } from '../../../shared/reports/reportsApi';
import Button from '../../../shared/ui/Button';
import { STALE_LINE } from '../BookPreview';
import { getReportHtml, postPrinted } from '../exportApi';
import type { State } from '../exportState';
import { LOADING } from './OtherPdf';
import { pageBox } from './paginate';
import { useSize } from './PdfPreview';
import { useLoad } from './useLoad';

export const NO_REPORT = '보고서를 찾을 수 없습니다 — ① 에서 다시 고르세요';
export const PAGES_LATER = '쪽 수는 인쇄 창에서 정해집니다';
/** 보고서 본문의 종이(서버 render_html 의 @page: A4 · 여백 16mm). */
const BOX = pageBox('A4', false, 16, false);
const GUTTER = 32;

/** 쪽 틀 하나(종이 크기 · 여백) 안에 본문 — 폭에 맞춰 줄이고(크게는 하지 않음) 본문은 틀 안에서 굴린다. */
function Sheet({ html }: { html: string }) {
  const ref = useRef<HTMLDivElement>(null);
  const { w } = useSize(ref);
  const k = w === 0 ? 1 : Math.max(0.05, Math.min(1, (w - GUTTER) / BOX.w));
  return (
    <div className="xp-pv-stage" ref={ref}>
      <div className="xp-pv-main xp-scaled" style={{ width: BOX.w * k, height: BOX.h * k }}>
        <div className="xp-page" style={{ width: BOX.w, height: BOX.h, padding: BOX.margin, transform: `scale(${k})`, transformOrigin: '0 0' }}>
          <iframe className="xp-report-frame" title="보고서 본문" srcDoc={html} sandbox="" style={{ width: BOX.innerW, height: BOX.innerH }} />
        </div>
      </div>
    </div>
  );
}

const messageOf = (e: unknown) => (e instanceof ApiError ? e.message : '보고서를 내보내지 못했습니다.');

/** 보고서 미리보기 + 아래 줄. 목록에 없는 보고서 id 면 안내 글(오류 화면이 아니다)과 꺼진 단추. */
export function ReportFrame({ scheduleId, reportId, state, onBack }: { scheduleId: number; reportId: number; state: State; onBack(): void }) {
  const list = useLoad(`${scheduleId}`, () => listReports(scheduleId));
  const report = list.data?.items.find((r) => r.id === reportId) ?? null;
  const body = useLoad(report ? `${scheduleId}:${reportId}` : null, () => getReportHtml(scheduleId, reportId));
  const [message, setMessage] = useState<string | null>(null);
  const [busy, setBusy] = useState(false); // 누른 일(다시 확인 · 인쇄 창 · 내려받기)이 끝날 때까지 단추를 끈다
  const missing = list.data !== null && !report;
  const docx = state.format === 'docx';
  // 누르면 먼저 본문을 다시 읽어 미리보기와 견준다 — 창을 연 뒤 보고서가 바뀌었으면 내지 않고(새 본문으로 다시 그려진다) STALE_LINE
  const run = async () => {
    if (!report || busy) return;
    setMessage(null);
    setBusy(true);
    try {
      if (!(await body.recheck())) return setMessage(STALE_LINE);
      if (!docx) void postPrinted({ kind: 'schedule', id: scheduleId }, 'report').catch(() => undefined); // 기록을 남기지 못해도 인쇄는 한다
      await exportReportFile(scheduleId, reportId, docx ? 'docx' : 'html', report.title);
    } catch (e) {
      setMessage(messageOf(e));
    } finally {
      setBusy(false);
    }
  };
  const note = missing ? NO_REPORT : (list.error ?? body.error ?? LOADING);
  return (
    <>
      <div className="xp-body xp-body-3">
        {body.data !== null && report ? (
          <Sheet html={body.data} />
        ) : (
          <div className="xp-pv-empty" role="status" aria-label="미리보기">
            <b>{note}</b>
          </div>
        )}
      </div>
      {message && (
        <p className="xp-alert-line" role="alert">
          {message}
        </p>
      )}
      <footer className="xp-foot" role="group" aria-label="내보내기 단추">
        <span className="xp-foot-note">
          <b>{`대상 보고서${report ? ` · ${report.title}` : ''}`}</b>
          {!docx && <span className="xp-pv-hint">{PAGES_LATER}</span>}
        </span>
        <span className="xp-gap" />
        <Button onClick={onBack}>← 이전</Button>
        <Button variant="primary" disabled={!report || body.data === null || busy} onClick={() => void run()}>
          {docx ? '내려받기 (.docx)' : '인쇄…'}
        </Button>
      </footer>
    </>
  );
}
