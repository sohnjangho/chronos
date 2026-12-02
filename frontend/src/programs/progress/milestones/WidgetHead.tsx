// 「마일스톤 추적」 위젯의 머리 · 미리 보기 줄 · 한 문장 띠(MilestoneWidget 에서 나눴다 — 파일 줄 수).
import { openExport, PREVIEW_NO_EXPORT } from '../../../shared/export/open';
import { Legend } from '../../../shared/milestones/FlowSvg';
import { DEADLINE_NOTE, TITLE } from '../../../shared/milestones/format';
import type { MilestonesData } from '../../../shared/milestones/milestonesApi';
import Button from '../../../shared/ui/Button';
import type { ChartMode, Shape } from './shape';

/** 다~마 꼴: 한 문장은 머리 한 줄 + detail 두 줄까지(전체 글은 title). */
const WRAP: readonly Shape[] = ['c', 'd', 'e'];
const PREVIEW = '미리 보기 중입니다 — 이 위젯은 저장된 일정을 보입니다';

interface HeadProps {
  data: MilestonesData | null;
  scheduleId: number;
  previewing: boolean;
  /** 가 꼴만: 기한 설명 한 줄. */
  note?: boolean;
}

/**
 * 카드 머리: 마일스톤 추적 · 마일스톤 수 · 일정 버전 · (가 꼴만) 기한 설명 한 줄(PDF 상태 범례와 같은 글). 「오늘로 가정」 알림은 두지
 * 않는다 — 공정률 도구줄이 같은 날을 같은 글로 보인다(설계 5-6). 오른쪽 끝 [내보내기…]: 대상 「마일스톤」 · 인쇄용 PDF 로(③ 미리보기에서
 * 열림) — 미리 보기 중에는 꺼짐. 자리가 모자라면 머리가 줄을 바꾸어 단추가 남는다. 마일스톤이 없으면 수 · 단추 없이 「일정 v2」만.
 */
export function Head({ data, scheduleId, previewing, note = false }: HeadProps) {
  const none = data?.summary.basis === 'none';
  // R-26: [내보내기…] 는 자료가 있을 때만(읽는 중 · 오류 · 마일스톤 없음에는 없다).
  const exportable = data !== null && !none;
  return (
    <div role="group" aria-label="마일스톤 도구" className="ms-head">
      <span className="ms-head-title">{TITLE}</span>
      {data && !none && <span className="ms-head-n">{`마일스톤 ${data.counts.all}개`}</span>}
      {data && <span className="ms-head-ver">{`일정 v${data.version}`}</span>}
      {note && (
        <span className="ms-head-note" title={DEADLINE_NOTE}>
          {DEADLINE_NOTE}
        </span>
      )}
      <span className="ms-gap" />
      {exportable && (
        <Button
          disabled={previewing}
          title={previewing ? PREVIEW_NO_EXPORT : undefined}
          onClick={() => openExport({ scheduleId, target: 'milestones', format: 'pdf', from: '공정률' })}
        >
          내보내기…
        </Button>
      )}
    </div>
  );
}

/** 미리 보기 중(변경 제안을 보는 중): 머리 아래 한 줄. */
export const PreviewNote = ({ on }: { on: boolean }) =>
  on ? (
    <p role="note" className="ms-preview">
      {PREVIEW}
    </p>
  ) : null;

/**
 * 한 문장 띠: 서버 headline + detail(가 · 나 한 줄 말줄임, 다~마 줄바꿈 — title 에 전체) + 범례(이름표 차트 넷 · 띠 짧은 꼴 · 차트 없음이면 없음).
 * 판이 띠를 접을 때와 440 카드의 띠(범례가 띠 줄에 있다 — R-33)는 legend false. tone 이 색(late 는 detail 만 빨강).
 */
export function Sentence({ data, shape, chart, legend }: { data: MilestonesData; shape: Shape; chart: ChartMode; legend: boolean }) {
  const { headline, detail, tone } = data.summary;
  return (
    <div role="status" className={`ms-sum is-${tone}${WRAP.includes(shape) ? ' is-wrap' : ''}`}>
      <span className="ms-sum-head" title={headline}>
        {headline}
      </span>
      {detail && (
        <span className="ms-sum-detail" title={detail}>
          {detail}
        </span>
      )}
      <span className="ms-gap" />
      {legend && chart !== 'none' && <Legend short={chart === 'band'} />}
    </div>
  );
}
