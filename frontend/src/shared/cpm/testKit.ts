// CPM 시험 전용 자료 도우미(그물 모양만 — 창을 그리지 않는다). 화면 코드는 이 파일을 import하지 않는다. 일정·사람은 모두 가상이다.
import type { Activity, Relation, RelType, ScheduleView } from '../schedule/scheduleApi';
import { makeView } from '../schedule/testKit';

/** 액티비티 하나(이름 「작업 <id>」, 크리티컬, 계획 내). over 로 몇 칸만 바꾼다. 날짜는 서버 값처럼 넣기만 한다. */
export function a(id: string, over: Partial<Activity> = {}): Activity {
  const es = over.es ?? '2027-03-01';
  return {
    id, name: `작업 ${id}`, kind: 'task', wbs: '1', od: 3, rd: null, progress: 0, actual_start: null, actual_finish: null,
    constraint: null, resources: [], tags: [], es, ef: es, ls: es, lf: es, plan_start: es, plan_finish: es,
    tf: 0, ff: 0, critical: true, status: 'on_plan', weight: 0, ...over,
  };
}

export const r = (pred: string, succ: string, type: RelType = 'FS', lag = 0): Relation => ({ pred, succ, type, lag });

/** 가상 일정 「5층 사무동 신축」 모양에 액티비티·관계만 바꾼 것. */
export function view(activities: Activity[], relations: Relation[], over: Partial<ScheduleView> = {}): ScheduleView {
  return makeView({
    activities, relations,
    summary: { critical_count: activities.filter((x) => x.critical).length, negative_float_count: 0, warning_count: 0 },
    ...over,
  });
}

/** 시험 기본 그물: A → B → C, A → D → C(SS+15). D 만 크리티컬이 아니다. */
export const small = () =>
  view(
    [a('A', { es: '2027-03-01' }), a('B', { es: '2027-03-04' }), a('D', { es: '2027-03-04', critical: false, tf: 3 }), a('C', { es: '2027-03-08' })],
    [r('A', 'B'), r('A', 'D'), r('B', 'C'), r('D', 'C', 'SS', 15)],
  );
