import { afterEach, beforeEach, expect, test, vi } from 'vitest';
import { setup } from '../schedule/testKit';
import { getMilestones } from './milestonesApi';
import { M, milestoneUrls, QUIET, stubMilestonesApi } from './testKit';

beforeEach(() => setup());
afterEach(() => vi.unstubAllGlobals());

test('reads the milestones of a schedule as the server sends them', async () => {
  stubMilestonesApi();
  expect(await getMilestones(1)).toEqual(M);
  expect(milestoneUrls()).toEqual(['/api/schedules/1/milestones']);
});

test('the stub answers with the given data and leaves other paths to the schedule server', async () => {
  stubMilestonesApi(QUIET);
  expect((await getMilestones(1)).summary.focus_id).toBeNull();
  expect((await fetch('/api/schedules/1')).status).toBe(200);
  expect(milestoneUrls()).toHaveLength(1);
});
