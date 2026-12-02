// 마일스톤 시험 전용 도우미: 서버 읽기 API 의 응답 값 그대로(__fixtures__, backend/tests/milestone_kit.py 로 만든 일정)와
// 가짜 마일스톤 API. 화면 코드는 이 파일을 import 하지 않는다. 자료 넷은 backend/tests/programs/test_milestone_fixtures.py 가
// 서버 응답과 견주고(서버 글이 바뀌면 그 시험이 실패), CHRONOS_WRITE_FIXTURES=1 로 돌리면 다시 쓴다.
import { vi } from 'vitest';
import { fetchMock } from '../schedule/testKit';
import { json } from '../../test-helpers';
import type { MilestoneRow, MilestonesData } from './milestonesApi';
import late from './__fixtures__/late.json';
import many from './__fixtures__/many.json';
import quiet from './__fixtures__/quiet.json';
import none from './__fixtures__/none.json';

/**
 * kit.late + 반영된 지연(기초 공사 3일 · 「비로 타설 중지」 · 3/3) + 열린 지연(골조 공사 2일 · 「자재」).
 * 일정 「시험 일정」 v2 · 기준일 3/3. 줄 M1 기초 완료(Plan +3 ▲) · M2 골조 완료(마일스톤 기한 3/22 → 3/24 ▲, violated)
 * · M3 준공(준공 기한 4/9 → 3/31 ◐ 여유 7일). focus M2.
 */
export const M = late as MilestonesData;
/** kit.many: 19줄 · 묶음 5(토공·기초·지하·골조·외장) · many. 위험 묶음은 골조(▲3 ◐1)·외장(▲2)뿐. 기준일 3/1. */
export const MANY = many as MilestonesData;
/** kit.quiet: 세 줄 모두 기한 내(▲·◐ 없음) · focus null. */
export const QUIET = quiet as MilestonesData;
/** 마일스톤이 없는 일정(줄 없음 · basis none · 기준일은 서버가 오늘로 가정). */
export const NONE = none as MilestonesData;

/** data 의 줄 하나(id 로). */
export function row(id: string, data: MilestonesData = M): MilestoneRow {
  const found = data.rows.find((r) => r.id === id);
  if (!found) throw new Error(`시험 자료에 줄 ${id} 가 없습니다`);
  return found;
}

let urls: string[] = [];

/** 일정 1 의 가짜 일정 서버(shared testKit, setup 뒤) 위에 마일스톤 API 를 얹는다. */
export function stubMilestonesApi(data: MilestonesData = M) {
  urls = [];
  const base = fetchMock;
  vi.stubGlobal(
    'fetch',
    vi.fn((input: RequestInfo | URL, init?: RequestInit) => {
      const url = String(input);
      if (!url.startsWith('/api/schedules/1/milestones')) return base(input, init);
      urls.push(url);
      return Promise.resolve(json(200, data));
    }),
  );
}

/** 마일스톤 API 를 부른 주소들. */
export const milestoneUrls = () => urls;
