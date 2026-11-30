// 내보내기 창 시험 전용 도우미. 화면 코드는 이 파일을 import하지 않는다. 일정·사람은 모두 가상이다.
import { vi } from 'vitest';
import { useCurrentSchedule } from '../../os/currentSchedule';
import { useWindows } from '../../os/windowStore';
import type { Format, Target } from '../../shared/export/open';
import { json, signInAsDemo, stubFetch } from '../../test-helpers';
import type { FormatState, OptionsOut } from './exportApi';

// 서버(app/programs/export/original.py)의 까닭 글 — 화면은 받은 글을 그대로 보인다.
export const WHY = {
  notImported: '이 일정은 가져온 일정이 아닙니다',
  cpm: 'CPM 네트워크는 그림이라 인쇄용 PDF 로만 냅니다',
  draftElsewhere: '초안 검토 창에서 여세요',
  draftOnly: '저장 전 초안에서는 초안만 냅니다',
  notForTarget: '원본 양식은 간트·스케줄표·초안에서만 냅니다',
  wordReport: 'Word 는 보고서만 냅니다',
  noXlsx: '보고서는 엑셀로 내지 않습니다',
} as const;

const on: FormatState = { on: true, reason: null };
const off = (reason: string): FormatState => ({ on: false, reason });
export const IMPORTED = on;
export const NOT_IMPORTED = off(WHY.notImported);

const LABEL: Record<Target, string> = { gantt: '간트', table: '스케줄표', cpm: 'CPM 네트워크', progress: '공정률', report: '보고서', compare: '비교', draft: '초안' };
const GROUP: Record<Target, string> = { gantt: '일정', table: '일정', cpm: '일정', progress: '진행·보고', report: '진행·보고', compare: '검토', draft: '검토' };

/** 설계 2절의 표(서버 original._static 과 같은 규칙) — 시험 자료만. */
function formatsOf(t: Target, original: FormatState): Record<Format, FormatState> {
  if (t === 'cpm') return { xlsx: off(WHY.cpm), pdf: on, original: off(WHY.cpm), docx: off(WHY.cpm) };
  const xlsx = t === 'report' ? off(WHY.noXlsx) : on;
  const orig = ['gantt', 'table', 'draft'].includes(t) ? original : off(WHY.notForTarget);
  return { xlsx, pdf: on, original: orig, docx: t === 'report' ? on : off(WHY.wordReport) };
}

/** 일정 3(가상 「○○ 근린생활시설 신축공사」 v5) 또는 초안 7 의 켜짐/꺼짐. */
export function capsOf({ original, draft = false }: { original: FormatState; draft?: boolean }): OptionsOut {
  const targets = (Object.keys(LABEL) as Target[]).map((target) => {
    const elsewhere = draft !== (target === 'draft');
    const why = draft ? WHY.draftOnly : WHY.draftElsewhere;
    const formats = elsewhere ? { xlsx: off(why), pdf: off(why), original: off(why), docx: off(why) } : formatsOf(target, original);
    return { target, label: LABEL[target], group: GROUP[target], formats };
  });
  return {
    schedule_id: draft ? null : 3,
    draft_id: draft ? 7 : null,
    name: draft ? '초안 #7' : '○○ 근린생활시설 신축공사',
    version: draft ? null : 5,
    activities: 26,
    targets,
    source: original.on ? { file_name: '공정표_v2_최종.xlsx', sheet: '전체공정' } : null,
  };
}

export const REPORTS = [
  { id: 12, schedule_id: 3, template_id: null, template_name: '기본 월간', cadence: 'monthly', period_label: '2027년 6월', title: '6월 월간 공정 보고', data_date: '2027-06-30', schedule_version: 5, status: 'final', created_by: '김하늘', updated_at: '2027-07-01T09:00:00' },
  { id: 13, schedule_id: 3, template_id: null, template_name: '기본 월간', cadence: 'monthly', period_label: '2027년 7월', title: '7월 월간 공정 보고', data_date: '2027-07-31', schedule_version: 5, status: 'draft', created_by: '김하늘', updated_at: '2027-08-01T09:00:00' },
];

const side = (ref: string, label: string, version: number) => ({
  ref, label, version, finish: '2027-11-26', plan_delta: 0, deadline: null, deadline_float: null, critical_count: 17, violations: 0, uncheckable: 0, peak: null, changes: [], stale: false, status: null,
});
export const SIDES = [side('current', '지금 일정', 5), side('plan', 'Plan', 1)];
export const VERSIONS = [5, 4, 3].map((n) => ({ n, note: `버전 ${n}`, by_kind: 'user', by_name: '김하늘', is_plan: n === 1, created_at: '2027-07-01T09:00:00' }));

type Routes = Parameters<typeof stubFetch>[0];
export let fetchMock: ReturnType<typeof stubFetch>;
export let titleSpy: ReturnType<typeof vi.fn>;

/** 가짜 서버(일정 3 · 초안 7) + 로그인(가상 사람) + 지금 일정 3 + 창 store 의 setTitle 엿보기. */
export function setup(original: FormatState = NOT_IMPORTED, extra: Routes = {}) {
  signInAsDemo('user');
  useCurrentSchedule.setState({ current: { id: 3, name: '○○ 근린생활시설 신축공사' } });
  fetchMock = stubFetch({
    '/api/schedules/3/export/options': () => json(200, capsOf({ original })),
    '/api/drafts/7/export/options': () => json(200, capsOf({ original, draft: true })),
    '/api/schedules/3/reports': () => json(200, { items: REPORTS }),
    '/api/schedules/3/compare/summary': () => json(200, { sides: SIDES }),
    '/api/schedules/3/versions': () => json(200, VERSIONS),
    // 「직접 고르기」 기간의 처음 값: 일정의 시작(가장 이른 작업 시작)·완료일 — 쓰는 칸만
    '/api/schedules/3': () =>
      json(200, { id: 3, finish: '2027-11-26', activities: [{ id: 'A2', es: '2027-03-09', actual_start: null }, { id: 'A1', es: '2027-03-04', actual_start: '2027-03-02' }] }),
    ...extra,
  });
  titleSpy = vi.fn();
  useWindows.setState({ setTitle: titleSpy } as never);
}
