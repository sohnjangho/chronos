// 지연 분석 판: 표에서 고른 줄의 서버 사실(WhyBody)과 [간트에서 보기]. 글·수는 만들지 않는다 — 제목의 틀만 상태(late · tight)로 고른다(format.ts).
// 머리 아래 한 줄(R-18 ②)에 그 줄의 기한 종류 · 기한 · 잔여일 · 기한 대비 · Plan 대비 — 표가 2칸으로 줄거나 판이 표를 대신해도 보이게(서버 글, 없으면 「—」).
// 판이 표 자리를 대신할 때(back)는 × 의 이름이 「표로 돌아가기」. Escape 로 닫는다.
import { useId, type KeyboardEvent, type ReactNode, type Ref } from 'react';
import { useWindows } from '../../../os/windowStore';
import { COL, CRITICAL_TIP, WHY, whyTitle } from '../../../shared/milestones/format';
import { WhyBody } from '../../../shared/milestones/WhyBody';
import type { MilestoneRow } from '../../../shared/milestones/milestonesApi';
import Button from '../../../shared/ui/Button';
import { LABEL, textOf } from './rowText';
import type { ColKey } from './shape';

/** 머리 아래 한 줄의 칸(R-18 ②). */
const FACTS: readonly ColKey[] = ['kind', 'deadline', 'left', 'deadlineDelta', 'planDelta'];

interface Props {
  row: MilestoneRow;
  scheduleId: number;
  dataDate: string;
  onClose(): void;
  /** 판이 표 자리를 대신한다 — × 가 표로 돌아간다. */
  back?: boolean;
  /** 판(aside) — 열 때 호출자가 초점을 옮긴다. */
  ref?: Ref<HTMLElement>;
}

export default function WhyPanel(p: Props): ReactNode {
  const { row } = p;
  const close = p.back ? WHY.back : WHY.close;
  const titleId = useId(); // 판 이름은 「지연 분석」, 어느 마일스톤인지는 제목이 접근 설명으로(M-3)
  const key = (e: KeyboardEvent) => {
    if (e.key !== 'Escape') return;
    e.stopPropagation();
    p.onClose();
  };
  return (
    <aside ref={p.ref} className={`ms-why-panel${p.back ? ' is-back' : ''}`} aria-label={WHY.panel} aria-describedby={titleId} tabIndex={-1} onKeyDown={key}>
      <div className="ms-why-head">
        <h3 id={titleId} className="ms-why-title" title={whyTitle(row)}>
          {whyTitle(row)}
        </h3>
        {row.critical && (
          <span className="ms-crit" title={CRITICAL_TIP}>
            {COL.critical}
          </span>
        )}
        <span className="ms-gap" />
        <Button onClick={() => useWindows.getState().open('gantt', { id: String(p.scheduleId), activity: row.id })}>간트에서 보기</Button>
        <button type="button" className="ms-why-close" aria-label={close} title={close} onClick={p.onClose}>
          ×
        </button>
      </div>
      <ul className="ms-why-facts">
        {FACTS.map((k) => (
          <li key={k}>
            {`${LABEL[k]}: `}
            <b>{textOf(k, row)}</b>
          </li>
        ))}
      </ul>
      <div className="ms-why-scroll">
        {row.reason_full && <p className="ms-why-reason">{row.reason_full}</p>}
        <WhyBody row={row} dataDate={p.dataDate} />
      </div>
    </aside>
  );
}
