import type { ProgramProps } from '../../os/registry';
import ScheduleFrame from '../../shared/schedule/ScheduleFrame';
import MilestonesTab from './MilestonesTab';

/** 「마일스톤」: 창 틀(제목·머리줄·화면 맥락)은 ScheduleFrame, 안쪽은 마일스톤 읽기 API 의 한 응답. */
export default function Milestones({ windowId, params }: ProgramProps) {
  return (
    <ScheduleFrame windowId={windowId} params={params} programId="milestones" name="마일스톤">
      <MilestonesTab />
    </ScheduleFrame>
  );
}
