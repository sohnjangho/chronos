// 시험 전용 도우미: 「마일스톤 추적」 위젯은 공정률 창의 보드 안에서 그려진다 — 공정률 API(공정률 시험 도우미) 위에 마일스톤 API
// (마일스톤 시험 도우미)를 얹는다. 화면 코드는 이 파일을 import 하지 않는다. 일정 서버 가짜(shared schedule testKit 의 setup) 뒤에 부른다.
import { vi } from 'vitest';
import type { MilestonesData } from '../../../shared/milestones/milestonesApi';
import { M, stubMilestonesApi } from '../../../shared/milestones/testKit';
import { stubProgressApi } from '../../../shared/progress/testKit';

/** 공정률 API + 마일스톤 API(data). answer 를 주면 마일스톤 API 는 그것이 답한다(오류 · 읽는 중). 부른 주소는 milestoneUrls(). */
export function stubBoard(data: MilestonesData = M, answer?: (url: string) => Promise<Response>) {
  stubProgressApi();
  const progress = globalThis.fetch;
  stubMilestonesApi(data);
  const milestones = answer ? (input: RequestInfo | URL) => answer(String(input)) : globalThis.fetch;
  vi.stubGlobal(
    'fetch',
    vi.fn((input: RequestInfo | URL, init?: RequestInit) =>
      String(input).startsWith('/api/schedules/1/milestones') ? milestones(input, init) : progress(input, init),
    ),
  );
}
