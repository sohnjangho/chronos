import { render, screen } from '@testing-library/react';
import { expect, test } from 'vitest';
import { useAgentView } from './agentView';
import WorkflowRibbon from './WorkflowRibbon';

// 시나리오 고침 1: 문이 실행하지 않은 단계는 리본에서 「거절」(경고 모양) — 빨간 「!」 실패가 아니다.
test('a refused step shows 거절 and not the failed mark', () => {
  useAgentView.getState().reset();
  useAgentView.getState().onWorkflowEvent({ run_id: 60, status: 'done', steps: [
    { n: 1, tool: 'generate.run', program: null, status: 'done' },
    { n: 2, tool: 'out.submit_change', program: 'approvals', status: 'refused' },
  ] });
  render(<WorkflowRibbon />);
  const node = screen.getByText('2. 승인 상신').closest('.os-wf-ribbon-node')!;
  expect(node).toHaveClass('is-refused');
  expect(node).toHaveTextContent('거절');
  expect(node).not.toHaveTextContent('!');
  expect(screen.getByText('완료')).toBeVisible();
});
