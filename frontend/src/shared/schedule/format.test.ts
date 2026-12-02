import { expect, test } from 'vitest';
import { STATUS_KEYS, statusBadge } from './format';

// 마일스톤 위젯 Task 4(용어 표 81): 부호를 떼고 낱말이 방향을 말한다.
test('late and early badges carry the day count without a sign', () => {
  expect(statusBadge('late +4')).toEqual({ label: '지연 4일', tone: 'danger' });
  expect(statusBadge('early -2')).toEqual({ label: '앞섬 2일', tone: 'info' });
});

test('the other statuses keep their words and unknown ones stay as they are', () => {
  expect(statusBadge('on_plan').label).toBe('계획 내');
  expect(statusBadge('done').label).toBe('완료');
  expect(statusBadge('new').label).toBe('Plan 없음');
  expect(statusBadge('weird').label).toBe('weird');
});

test('the status filter names the early group 「앞섬」', () => {
  expect(STATUS_KEYS.map((s) => s.label)).toEqual(['계획 내', '지연', '앞섬', '완료', 'Plan 없음']);
});
