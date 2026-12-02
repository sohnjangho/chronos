import { describe, expect, it, vi } from 'vitest';
import { plannedGhostSteps, resolveToolTarget, setAgentWindowSync, useAgentView, type RibbonStep } from './agentView';
import { useWindows } from './windowStore';

const labelOf = (tool: string, program: string | null) => {
  useAgentView.getState().onToolStart({ run_id: 1, n: 1, call_id: 'c1', tool, program, arguments: '{}' });
  return useAgentView.getState().ribbon.steps.find((s) => s.tool === tool)?.label;
};

describe('새 에이전트 도구의 화면 이름(A6)', () => {
  it('files.set_axes 는 「자료 분류 수정」이고 자료함 창을 가리킨다', () => {
    expect(labelOf('files.set_axes', null)).toBe('자료 분류 수정');
    expect(resolveToolTarget('files.set_axes', null).programId).toBe('library');
  });

  it('field.list 는 「현장 데이터 조회」다', () => {
    expect(labelOf('field.list', 'progress')).toBe('현장 데이터 조회');
  });

  it('info.list 는 「정보 API 목록」, info.call 은 「정보 API 조회」다', () => {
    expect(labelOf('info.list', null)).toBe('정보 API 목록');
    expect(labelOf('info.call', null)).toBe('정보 API 조회');
  });
});

// 계획 5 Task 6: 관리 포인트 도구는 대화 카드로만 보인다(창을 띄우지 않음). 지연·만회 흐름처럼 생성 예정 단계를 붙이지 않는다.
describe('관리 포인트 도구', () => {
  const step = (tool: string, n: number): RibbonStep => ({ n, tool, label: tool, program: null, status: 'done' });

  it('points.check 는 「관리 포인트 확인」, points.accel_check 는 「당김 효과 확인」이고 창을 띄우지 않는다', () => {
    expect(labelOf('points.check', null)).toBe('관리 포인트 확인');
    expect(labelOf('points.accel_check', null)).toBe('당김 효과 확인');
    expect(resolveToolTarget('points.check', null).programId).toBeNull();
    expect(resolveToolTarget('points.accel_check', null).programId).toBeNull();
  });

  it('관리 포인트 흐름의 질문 대기에는 생성 예정 칩이 붙지 않는다', () => {
    expect(plannedGhostSteps([step('ask.questionnaire', 1)], 'waiting', false)).not.toEqual([]);
    expect(plannedGhostSteps([step('points.check', 1), step('ask.questionnaire', 2)], 'waiting', false)).toEqual([]);
    expect(plannedGhostSteps([step('points.accel_check', 1), step('ask.questionnaire', 2)], 'waiting', false)).toEqual([]);
  });
});

// F4(재확인): 현장 관리자는 새 일정을 만들 수 없다(서버 도구가 거절) — 생성 도구가 시작돼도 「새 프로젝트 생성 중」으로 바꾸지 않는다.
describe('new project mode by role', () => {
  const askGenerate = { run_id: 7, n: 1, call_id: 'c1', tool: 'ask.questionnaire', program: 'questionnaire', arguments: '{"purpose":"generate"}' };

  async function startAs(role: 'field' | 'user') {
    const { useSession } = await import('./session');
    const { useCurrentSchedule } = await import('./currentSchedule');
    useSession.getState().signIn({ token: 't', loginId: 'x', user: { id: 1, name: '박현장', role } });
    useCurrentSchedule.setState({ current: null, creatingNewProject: false });
    useAgentView.getState().reset();
    useAgentView.getState().onToolStart(askGenerate);
    return { creating: useCurrentSchedule.getState().creatingNewProject, ribbon: useAgentView.getState().ribbon.creatingNewProject };
  }

  it('the field role never enters new project mode', async () => {
    expect(await startAs('field')).toEqual({ creating: false, ribbon: false });
  });

  it('other roles still do', async () => {
    expect(await startAs('user')).toEqual({ creating: true, ribbon: true });
  });
});

// 리뷰 W2: 에이전트가 지연을 기록하면(버전은 그대로) 간트·공정률의 기록된 지연 띠가 다시 센다.
describe('onToolEnd delay signal', () => {
  it('a successful delay tool bumps the delays token, other tools and failures do not', async () => {
    const { useCurrentSchedule } = await import('./currentSchedule');
    const token = () => useCurrentSchedule.getState().delaysToken;
    const before = token();
    useAgentView.getState().onToolEnd({ tool: 'delay.record', ok: true, n: 1 });
    expect(token()).toBe(before + 1);
    useAgentView.getState().onToolEnd({ tool: 'delay.record', ok: false, n: 2 });
    useAgentView.getState().onToolEnd({ tool: 'schedule.read', ok: true, n: 3 });
    expect(token()).toBe(before + 1);
  });
});

// 재확인 2(#49): 가져오기가 승인함에 낸 초안을 기다리는 실행은 생성 흐름처럼 「승인 대기 중」이다.
describe('import waiting for approval', () => {
  it('a waiting run whose last step is schedule.import waits for approval', () => {
    useAgentView.getState().reset();
    useAgentView.getState().onWorkflowEvent({ run_id: 49, status: 'waiting', steps: [{ n: 1, tool: 'schedule.import', program: null, status: 'done' }] });
    expect(useAgentView.getState().ribbon.waitReason).toBe('approval');
  });

  // 재확인 3(#51): 가져오기가 빈 칸 질문을 열고 기다리면 서버가 wait_reason answer 를 싣는다 — 「답변 대기 중」.
  it('the server wait reason wins over the guess from the last step', () => {
    useAgentView.getState().reset();
    useAgentView.getState().onWorkflowEvent({ run_id: 51, status: 'waiting', wait_reason: 'answer', steps: [{ n: 1, tool: 'schedule.import', program: null, status: 'done' }] });
    expect(useAgentView.getState().ribbon.waitReason).toBe('answer');
  });
});

// 시나리오 고침 1: 루프의 문(저장 단추·두 질문)이 실행하지 않은 호출(refused)은 창을 열지 않고, 리본에서 실패가 아닌 「거절」이다.
describe('gate refusals', () => {
  const submit = { run_id: 60, n: 2, call_id: 'c2', tool: 'out.submit_change', arguments: '{"draft_id":1}' };

  function staged(start: Record<string, unknown>) {
    const stage = vi.fn(() => 'w1');
    useWindows.setState({ stageLayout: stage, stageFocus: stage });
    useAgentView.getState().reset();
    setAgentWindowSync(true);
    try {
      useAgentView.getState().onToolStart(start);
    } finally {
      setAgentWindowSync(false);
    }
    return stage;
  }

  it('a refused call opens no window, an ordinary call of the same tool does', () => {
    expect(staged({ ...submit, program: null, refused: true })).not.toHaveBeenCalled();
    expect(staged({ ...submit, program: 'approvals' })).toHaveBeenCalledWith('approvals', undefined);
  });

  it('a refused step ends as refused, not failed — an ordinary failure stays failed', () => {
    useAgentView.getState().reset();
    useAgentView.getState().onToolStart({ ...submit, n: 1, call_id: 'c1', tool: 'schedule.read', program: null });
    useAgentView.getState().onToolStart({ ...submit, program: null, refused: true });
    useAgentView.getState().onToolEnd({ n: 1, tool: 'schedule.read', ok: false });
    useAgentView.getState().onToolEnd({ n: 2, tool: 'out.submit_change', ok: false, refused: true });
    expect(useAgentView.getState().ribbon.steps.map((s) => s.status)).toEqual(['failed', 'refused']);
  });

  it('a workflow event keeps a refused step as refused', () => {
    useAgentView.getState().reset();
    useAgentView.getState().onWorkflowEvent({ run_id: 60, status: 'done', steps: [
      { n: 1, tool: 'generate.run', program: null, status: 'done' },
      { n: 2, tool: 'out.submit_change', program: 'approvals', status: 'refused' },
    ] });
    expect(useAgentView.getState().ribbon.steps.map((s) => s.status)).toEqual(['done', 'refused']);
    expect(useAgentView.getState().ribbon.status).toBe('done');
  });
});

// 마일스톤 위젯 Task 8: 「열어 줘」(ui.open_window 의 milestones)만 위젯을 켜는 show 를 단다. 도구 milestones.read 는 공정률 창을
// 앞으로 가져올 뿐 꺼진 위젯을 켜지 않는다(옛 기록의 도구 사건이 program 'milestones' 를 들고 와도).
describe('마일스톤 추적은 공정률 창의 위젯', () => {
  it('ui.open_window(milestones) targets progress with show; milestones.read targets progress without it', () => {
    // 전체 검토 I-2: cue 는 show 를 싣지 않는다 — 요청은 open_window 사건 하나가 싣는다(cue 까지 실으면 한 요청이 두 번 들어온다).
    expect(resolveToolTarget('ui.open_window', null, '{"program":"milestones","params":{"id":"3"}}')).toEqual({ programId: 'progress', params: { id: '3' } });
    expect(resolveToolTarget('ui.open_window', null, '{"program":"milestones"}')).toEqual({ programId: 'progress', params: undefined });
    expect(resolveToolTarget('ui.open_window', null, '{"program":"progress","params":{"id":"3","show":"milestones"}}')).toEqual({ programId: 'progress', params: { id: '3' } });
    expect(resolveToolTarget('ui.open_window', null, '{"program":"gantt","params":{"id":"3","activity":"A1"}}')).toEqual({ programId: 'gantt', params: { id: '3', activity: 'A1' } });
    expect(resolveToolTarget('milestones.read', 'milestones').programId).toBe('progress');
    expect(resolveToolTarget('milestones.read', 'milestones').params?.show).toBeUndefined(); // 옛 기록의 도구 사건
    expect(resolveToolTarget('milestones.read', 'progress').params?.show).toBeUndefined();
    expect(resolveToolTarget('milestones.read', null).programId).toBe('progress');
    expect(resolveToolTarget('milestones.read', null).params?.show).toBeUndefined();
  });
});
