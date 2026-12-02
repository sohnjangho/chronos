import type { ProgramProps } from '../../os/registry';
import { useWindows } from '../../os/windowStore';
import ScheduleFrame from '../../shared/schedule/ScheduleFrame';
import ProgressTab from './ProgressTab';

/**
 * 「공정률」: 창 틀(제목·머리줄·화면 맥락)은 ScheduleFrame, 안쪽은 진행 API 또는 현장 모바일 협업 허브.
 * params.show=milestones(옛 마일스톤 창 이름 · 「열어 줘」)면 그 params 객체마다 한 번 마일스톤 추적 위젯을 켜고 보인다.
 * 셸이 넘긴 params 에 show 가 없어도 창 저장소의 공정률 창에 남은 show 가 있으면 그것을 쓴다 — 전화 대화 탭에서 에이전트가 도는 동안
 * 한 「열어 줘」는 탭을 따라가지 않으므로, 공정률 대시보드가 그려질 때 한 번 쓰고 뗀다(R-44 · R-49).
 */
export default function Progress({ windowId, params }: ProgramProps) {
  const pending = useWindows((s) => s.wins.find((w) => w.programId === 'progress' && w.params?.show === 'milestones')?.params);
  const field = params?.view === 'field';
  return (
    <ScheduleFrame windowId={windowId} params={params} programId="progress" name="공정률">
      <ProgressTab
        initialView={field ? 'field' : 'dashboard'}
        humanRead={params?.tab === 'human-read'}
        // 요청(params 의 것이든 창 저장소에 남은 것이든)은 「현장 점검」으로 연 창(view=field)에서는 보기를 몰래 바꾸지 않고 남겨
        // 둔다(R-49 · 재검토 N-2). 그 창도 창 안 토글로 대시보드에 가면 그때 쓴다(재검토 N-5). 대시보드로 연 창을 창 안 토글로만 현장
        // 보기로 둔 때는 새 요청이 대시보드로 돌아와 켠다(R-50).
        showMilestones={params?.show === 'milestones' ? params : pending}
      />
    </ScheduleFrame>
  );
}
