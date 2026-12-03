// 「보고서」 가운데 칸: 도구 줄 · 알림 · 보고서 본문(항목별 블록) 또는 빈 화면.
import { useEffect, useMemo, useRef, useState, type RefObject } from 'react';
import { useWindows } from '../../os/windowStore';
import { openExport } from '../../shared/export/open';
import { isKnownBinding, windowOf } from '../../shared/reports/bindings';
import { dot } from '../../shared/schedule/format';
import Badge from '../../shared/ui/Badge';
import Button from '../../shared/ui/Button';
import { BlockBody, UnknownBinding } from './ReportBlockBody';
import { ReportChart } from './ReportCharts';
import RegenConfirm, { regenTemplateName } from './RegenConfirm';
import { CADENCE_TEXT, type ReportsCtl } from './reportsController';
import { exportReportFile, type ReportBlock, type ReportDetail } from '../../shared/reports/reportsApi';

type Ask = (from: HTMLElement) => void;

function Toolbar({ c, onAsk }: { c: ReportsCtl; onAsk: Ask }) {
  const { activeReport, busy, scheduleId } = c;
  return (
    <div className="rp-toolbar">
      {activeReport ? (
        <>
          <span className="rp-tb-info">
            <b className="rp-tb-title" title={activeReport.title}>
              {activeReport.title}
            </b>
            <Badge tone="info">{CADENCE_TEXT[activeReport.cadence]}</Badge>
            <span className="rp-tb-tpl" title={activeReport.template_name}>
              {activeReport.template_name}
            </span>
          </span>
          <span className="rp-tb-actions">
            <Button onClick={() => void c.handleSaveReportContent()} disabled={busy !== null}>
              내용 저장
            </Button>
            <Button data-regen-opener onClick={(e) => onAsk(e.currentTarget)} disabled={busy !== null}>
              다시 만들기
            </Button>
            <span className="rp-tb-group">
              <Button
                onClick={() => void exportReportFile(scheduleId, activeReport.id, 'html', activeReport.title)}
                disabled={busy !== null}
              >
                PDF 인쇄
              </Button>
              <Button
                variant="primary"
                onClick={() => void exportReportFile(scheduleId, activeReport.id, 'docx', activeReport.title)}
                disabled={busy !== null}
              >
                Word (.docx)
              </Button>
            </span>
            <Button
              onClick={() => openExport({ scheduleId, target: 'report', format: 'docx', report: activeReport.id, from: '보고서' })}
              disabled={busy !== null}
            >
              내보내기…
            </Button>
          </span>
          <Button className="rp-tb-panel" aria-pressed={c.inspectorOpen} onClick={() => c.setInspectorOpen((v) => !v)}>
            양식·말투 패널
          </Button>
        </>
      ) : (
        <>
          <b className="rp-tb-info">월간 · 분기별 진행 보고서</b>
          <Button className="rp-tb-panel" aria-pressed={c.inspectorOpen} onClick={() => c.setInspectorOpen((v) => !v)}>
            양식·말투 패널
          </Button>
        </>
      )}
    </div>
  );
}

/** 「외 n개」 옆 [창에서 보기] — 등록부가 그 연결 자료의 창을 줄 때만, 같은 일정으로 연다. (연결 자료, 창)마다 같은 함수를
 *  돌려준다(BlockBody 의 memo 가 글 상자에 칠 때 표를 다시 그리지 않게). 창이 열쇠에 들어 있어 등록부가 나중에 와도(옛 열 가지로
 *  그린 뒤) 다음 그리기에서 단추가 생긴다. */
function useOpeners(scheduleId: number): (binding: string) => (() => void) | undefined {
  return useMemo(() => {
    const made = new Map<string, () => void>();
    return (binding: string) => {
      const win = windowOf(binding);
      if (!win) return undefined;
      const key = `${binding}\n${win}`;
      if (!made.has(key)) made.set(key, () => void useWindows.getState().open(win, { id: String(scheduleId) }));
      return made.get(key);
    };
  }, [scheduleId]);
}

function ProseBlock({ c, blk, idx, onAsk }: { c: ReportsCtl; blk: ReportBlock; idx: number; onAsk: Ask }) {
  return (
    <div className="rp-prose-box">
      {blk.auto_text && (
        <div className="rp-auto-note" role="note" aria-label={`${blk.heading} 자동 문안 안내`}>
          <span>AI 서술 대신 코드가 쓴 자동 문안입니다 — AI 응답이 없었거나, 글의 수가 계산값과 맞지 않았습니다.</span>
          <button type="button" className="rp-mini-link" onClick={(e) => onAsk(e.currentTarget)} disabled={c.busy !== null}>
            다시 만들기
          </button>
        </div>
      )}
      <textarea
        className="rp-textarea"
        rows={blk.block_kind === 'prose' ? 4 : 3}
        aria-label={`${blk.heading} 본문`}
        value={blk.text}
        placeholder={blk.block_kind === 'manual' ? '직접 입력할 내용을 적어 주세요.' : ''}
        onChange={(e) => {
          const text = e.target.value;
          // 사람이 고친 글은 자동 문안도, 읽지 못한 줄도 아니다(재검토 m-3 — 저장 본문에서 실패 표시가 빠진다)
          c.setDraftBlocks((prev) => prev.map((b, i) => (i === idx ? { ...b, text, auto_text: false, failed: false } : b)));
        }}
      />
      <div className="rp-prose-foot">
        <button type="button" className="rp-mini-link" onClick={() => c.setReviseTarget((cur) => (cur === blk.id ? null : blk.id))}>
          에이전트에게 고쳐 달라고 하기
        </button>
      </div>
      {c.reviseTarget === blk.id && (
        <div className="rp-revise-box">
          <input
            aria-label="수정 지침"
            value={c.reviseInstruction}
            onChange={(e) => c.setReviseInstruction(e.target.value)}
            placeholder="예: 완료일 지연 원인을 첫 줄에 강조하고 개조식으로 다듬어 줘"
          />
          <label className="rp-check-inline">
            <input type="checkbox" checked={c.reviseRemember} onChange={(e) => c.setReviseRemember(e.target.checked)} />
            <span>다음 보고서에도 이 규칙 기억</span>
          </label>
          <Button variant="primary" disabled={!c.reviseInstruction.trim() || c.busy !== null} onClick={() => void c.handleReviseBlock(blk.id)}>
            적용
          </Button>
        </div>
      )}
    </div>
  );
}

/** 읽지 못한 블록의 수와 [다시 만들기](확인 줄을 거친다 — R-8) 한 줄(R-42 ⑥). 내보낸 문서의 실패 한 줄은 그대로 둔다. */
function UnreadLine({ c, onAsk }: { c: ReportsCtl; onAsk: Ask }) {
  const n = c.draftBlocks.filter((b) => b.failed === true).length;
  if (n === 0) return null;
  return (
    <p className="rp-unread-line" role="status" aria-label={`읽지 못한 항목 ${n}개`}>
      {`⚠ 읽지 못한 항목 ${n}개 — `}
      <button type="button" className="rp-mini-link" onClick={(e) => onAsk(e.currentTarget)} disabled={c.busy !== null}>
        다시 만들기
      </button>
    </p>
  );
}

function Sheet({ c, report, onAsk }: { c: ReportsCtl; report: ReportDetail; onAsk: Ask }) {
  const { projectName, scheduleId, dataDate } = c;
  const openerOf = useOpeners(scheduleId);
  return (
    <article className="rp-sheet" aria-label="보고서 본문">
      <header className="rp-sheet-head">
        <input className="rp-title-input" aria-label="보고서 제목" value={c.draftTitle} onChange={(e) => c.setDraftTitle(e.target.value)} />
        <div className="rp-meta-line">
          {`${projectName || `일정 #${scheduleId}`} · ${report.period_label}${
            report.period_start && report.period_end ? `(${dot(report.period_start)}~${dot(report.period_end)})` : ''
          } · 기준일 ${
            dataDate ? dot(dataDate) : report.data_date
          } · v${report.schedule_version} · 작성 ${report.created_by}`}
        </div>
        <UnreadLine c={c} onAsk={onAsk} />
      </header>

      {c.draftBlocks.map((blk, idx) => (
        <section key={blk.id} className="rp-block">
          <h2>
            {blk.heading}
            {blk.failed === true && <span className="rp-unread-tag">⚠ 읽지 못함</span>}
          </h2>
          {!isKnownBinding(blk.data_binding) && <UnknownBinding id={blk.data_binding} tail="저장된 모양대로 보입니다" />}

          <BlockBody blk={blk} onOpen={openerOf(blk.data_binding)} />

          {blk.block_kind === 'chart' && (
            <div className="rp-chart-wrap">
              {blk.chart && <ReportChart chart={blk.chart} />}
              {blk.text && <p className="rp-chart-cap">{blk.text}</p>}
            </div>
          )}

          {(blk.block_kind === 'prose' || blk.block_kind === 'manual') && <ProseBlock c={c} blk={blk} idx={idx} onAsk={onAsk} />}
        </section>
      ))}
    </article>
  );
}

function EmptyCanvas({ c }: { c: ReportsCtl }) {
  return (
    <div className="rp-empty-canvas">
      <h3>아직 선택된 보고서가 없습니다</h3>
      <p className="rp-muted">
        월간·분기별 진행 보고서를 바로 작성하거나, 기존 보고서 양식 파일을 올려 프로젝트에 학습·기억시킬 수 있습니다.
      </p>
      <div className="rp-empty-btns">
        <Button variant="primary" onClick={() => void c.handleGenerate('monthly')} disabled={c.busy !== null}>
          월간 보고서 바로 만들기
        </Button>
        <Button onClick={() => void c.handleGenerate('quarterly')} disabled={c.busy !== null}>
          분기별 보고서 바로 만들기
        </Button>
        <Button onClick={() => c.setLearnOpen(true)} disabled={c.busy !== null}>
          + 양식 파일 학습하기
        </Button>
      </div>
    </div>
  );
}

/** [다시 만들기] 확인 줄의 상태: 연 단추와 그때의 보고서(다른 보고서를 열면 닫는다). 취소하면 바로, 다시 만들면 작업이
 *  끝난 뒤(단추가 다시 켜지면) 연 단추로 초점을 돌린다 — 그 단추가 사라졌으면(자동 문안 안내) 이 창 도구 줄의 [다시 만들기]로.
 *  다시 만드는 동안 단추가 꺼져 두 번 보내지 않는다. */
function useRegenAsk(c: ReportsCtl, root: RefObject<HTMLElement | null>) {
  const [ask, setAsk] = useState<{ from: HTMLElement; reportId: number } | null>(null);
  const returnTo = useRef<HTMLElement | null>(null);
  const reportId = c.activeReport?.id;
  const open = ask !== null && ask.reportId === reportId;
  useEffect(() => setAsk(null), [reportId]);
  useEffect(() => {
    if (c.busy !== null || !returnTo.current) return;
    const target = returnTo.current.isConnected ? returnTo.current : root.current?.querySelector<HTMLElement>('.rp-toolbar [data-regen-opener]');
    target?.focus();
    returnTo.current = null;
  }, [c.busy, root]);
  return {
    open,
    onAsk: (from: HTMLElement) => c.activeReport && setAsk({ from, reportId: c.activeReport.id }),
    cancel: () => {
      ask?.from.focus();
      setAsk(null);
    },
    confirm: () => {
      returnTo.current = ask?.from ?? null;
      setAsk(null);
      void c.handleRegenerate();
    },
  };
}

export default function ReportsMain({ c }: { c: ReportsCtl }) {
  const root = useRef<HTMLElement>(null);
  const regen = useRegenAsk(c, root);
  return (
    <section ref={root} className="rp-main" aria-label="보고서 미리 보기 및 편집">
      <Toolbar c={c} onAsk={regen.onAsk} />
      {regen.open && c.activeReport && (
        <RegenConfirm
          templateName={regenTemplateName(c.activeReport, c.templates)}
          busy={c.busy !== null}
          onConfirm={regen.confirm}
          onCancel={regen.cancel}
        />
      )}

      {c.notice && (
        <div className="rp-banner is-info" role="status">
          <span>{c.notice}</span>
          <button type="button" aria-label="알림 닫기" onClick={() => c.setNotice(null)}>
            ×
          </button>
        </div>
      )}
      {c.error && (
        <div className="rp-banner is-error" role="alert">
          <span>{c.error}</span>
          <button type="button" aria-label="오류 닫기" onClick={() => c.setError(null)}>
            ×
          </button>
        </div>
      )}

      <div className="rp-canvas">{c.activeReport ? <Sheet c={c} report={c.activeReport} onAsk={regen.onAsk} /> : <EmptyCanvas c={c} />}</div>
    </section>
  );
}
