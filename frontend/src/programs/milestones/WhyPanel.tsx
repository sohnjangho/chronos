// 지연 분석 판: 표에서 고른 줄의 서버 사실(WhyBody)과 [간트에서 보기]. 글·수는 만들지 않는다 — 제목의 틀만 상태(late · tight)로 고른다(format.ts).
import type { ReactNode } from 'react';
import { useWindows } from '../../os/windowStore';
import { COL, CRITICAL_TIP, WHY, whyTitle } from '../../shared/milestones/format';
import { WhyBody } from '../../shared/milestones/WhyBody';
import type { MilestoneRow } from '../../shared/milestones/milestonesApi';
import Button from '../../shared/ui/Button';

export default function WhyPanel(p: { row: MilestoneRow; scheduleId: number; dataDate: string; onClose(): void }): ReactNode {
  const { row } = p;
  return (
    <aside className="ms-why-panel" aria-label={WHY.panel}>
      <div className="ms-why-head">
        <h3 className="ms-why-title" title={whyTitle(row)}>
          {whyTitle(row)}
        </h3>
        {row.critical && (
          <span className="ms-crit" title={CRITICAL_TIP}>
            {COL.critical}
          </span>
        )}
        <span className="ms-gap" />
        <Button onClick={() => useWindows.getState().open('gantt', { id: String(p.scheduleId), activity: row.id })}>간트에서 보기</Button>
        <button type="button" className="ms-why-close" aria-label="닫기" onClick={p.onClose}>
          ×
        </button>
      </div>
      <div className="ms-why-scroll">
        {row.reason_full && <p className="ms-why-reason">{row.reason_full}</p>}
        <WhyBody row={row} dataDate={p.dataDate} />
      </div>
    </aside>
  );
}
