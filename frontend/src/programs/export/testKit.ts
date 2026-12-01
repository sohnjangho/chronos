// 내보내기 창 시험 전용 도우미. 화면 코드는 이 파일을 import하지 않는다. 일정·사람은 모두 가상이다.
import { vi } from 'vitest';
import { useCurrentSchedule } from '../../os/currentSchedule';
import { useWindows } from '../../os/windowStore';
import type { ExportOpen, Format, Target } from '../../shared/export/open';
import { makeView } from '../../shared/schedule/testKit';
import { json, signInAsDemo, stubFetch } from '../../test-helpers';
import type { FormatState, OptionsOut } from './exportApi';
import { initial, type Options, type State } from './exportState';

// 서버(app/programs/export/original.py)의 까닭 글 — 화면은 받은 글을 그대로 보인다.
export const WHY = {
  notImported: '이 일정은 가져온 일정이 아닙니다',
  cpm: 'CPM 네트워크는 그림이라 인쇄용 PDF 로만 냅니다',
  draftElsewhere: '초안 검토 창에서 여세요',
  draftOnly: '저장 전 초안에서는 초안만 냅니다',
  notForTarget: '원본 양식은 간트·스케줄표·초안에서만 냅니다',
  wordReport: 'Word 는 보고서만 냅니다',
  noXlsx: '보고서는 엑셀로 내지 않습니다',
  milestonesOnly: '마일스톤 현황은 엑셀·PDF 로 냅니다',
} as const;

const on: FormatState = { on: true, reason: null };
const off = (reason: string): FormatState => ({ on: false, reason });
export const IMPORTED = on;
export const NOT_IMPORTED = off(WHY.notImported);

const LABEL: Record<Target, string> = { gantt: '간트', table: '스케줄표', cpm: 'CPM 네트워크', progress: '공정률', report: '보고서', compare: '비교', draft: '초안', milestones: '마일스톤' };
const GROUP: Record<Target, string> = { gantt: '일정', table: '일정', cpm: '일정', progress: '진행·보고', report: '진행·보고', compare: '검토', draft: '검토', milestones: '진행·보고' };

/** 설계 2절의 표(서버 original._static 과 같은 규칙) — 시험 자료만. */
function formatsOf(t: Target, original: FormatState): Record<Format, FormatState> {
  if (t === 'cpm') return { xlsx: off(WHY.cpm), pdf: on, original: off(WHY.cpm), docx: off(WHY.cpm) };
  if (t === 'milestones') return { xlsx: on, pdf: on, original: off(WHY.milestonesOnly), docx: off(WHY.milestonesOnly) };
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

/** 일정 3 의 보기 자료(가상 「5층 사무동 신축」 줄을 빌려 이름·버전·완료일만 바꿈). */
export const SCHEDULE_VIEW = makeView({ id: 3, name: '○○ 근린생활시설 신축공사', version: 5, finish: '2027-11-26' });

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
    // 일정 보기 자료(PDF 쪽이 그린다) — 「직접 고르기」 기간의 처음 값은 가장 이른 작업 시작(실적 2027-03-02)·완료일 2027-11-26
    '/api/schedules/3': () => json(200, SCHEDULE_VIEW),
    '/api/drafts/7/export/view': () => json(200, { ...SCHEDULE_VIEW, id: 0, version: 0, name: '초안 #7' }),
    ...extra,
  });
  titleSpy = vi.fn();
  useWindows.setState({ setTitle: titleSpy } as never);
}

// ---- 엑셀 미리보기(서버 app/programs/export/book.py preview() 모양 그대로) ----
type Kind = 'text' | 'number' | 'date' | 'blank';
type BookCell = { v: string | number | null; k: Kind; fill: string | null; bold: boolean };
export const cell = (v: string | number | null, k: Kind = 'text', fill: string | null = null, bold = false): BookCell => ({ v, k, fill, bold });
const HEAD_FILL = 'DCE3EE';
const head = (...names: string[]) => names.map((n) => cell(n, 'text', HEAD_FILL, true));

/** 간트 책: 「일정」(표 3칸 + 막대 2칸) · 「선후 관계」 · 「요약」. 일정 줄은 body 개(머리 + 묶음 + 작업), 전체 줄 수는 total. */
export function ganttBook({ token = 'tok-1', notes = [] as string[], total, body = 2, sheets = ['일정', '선후 관계', '요약'] }: { token?: string; notes?: string[]; total?: number; body?: number; sheets?: string[] } = {}) {
  const rows = [
    head('WBS', 'ID', '작업명', '3/1', '3/8'),
    [cell('1', 'text', 'EEF1F6', true), cell(null, 'blank', 'EEF1F6', true), cell('1. 가설·토공', 'text', 'EEF1F6', true), cell(null, 'blank'), cell(null, 'blank')],
    ...Array.from({ length: body }, (_, i) => [cell(`1.${i + 1}`), cell(`A10${i + 1}0`), cell(i === 0 ? '착공·가설 울타리' : `<b>작업 ${i + 1}</b>`), cell(null, 'blank', 'E5484D'), cell(null, 'blank', i === 0 ? null : '5B8DEF')]),
  ];
  const all = {
    일정: { name: '일정', widths: [10, 10, 30, 5, 5], head_rows: 1, total_rows: total ?? rows.length, rows },
    '선후 관계': { name: '선후 관계', widths: [12, 12, 8, 8], head_rows: 1, total_rows: 2, rows: [head('선행', '후행', '종류', '간격'), [cell('A1010'), cell('A1020'), cell('FS'), cell(0, 'number')]] },
    요약: { name: '요약', widths: [16, 24, 12], head_rows: 1, total_rows: 3, rows: [head('항목', '값'), [cell('일정 이름'), cell('○○ 근린생활시설 신축공사')], [cell('기준일'), cell('2027-07-16', 'date')]] },
  } as const;
  return {
    token,
    file_name: '○○ 근린생활시설 신축공사_v5_간트_2027-07-16.xlsx',
    notes,
    all_sheets: ['일정', '선후 관계', '요약'],
    sheets: sheets.map((n) => all[n as keyof typeof all]),
  };
}

/** 미리보기 요청 본문(JSON). n 번째(0부터) 미리보기 요청. */
export const previewBodies = (path = '/api/schedules/3/export/book/preview') =>
  fetchMock.mock.calls.filter(([u, i]) => u === path && i?.method === 'POST').map(([, i]) => JSON.parse(String(i!.body)) as Record<string, unknown> & { options: Record<string, unknown> });

/** 간트(또는 초안) · 인쇄용 PDF 의 ③ 상태 — 옵션·여는 인자만 바꿔서. */
export function pdfState(o: Partial<Options> = {}, open: ExportOpen = {}, draft = false): State {
  const s = initial({ target: draft ? 'draft' : 'gantt', format: 'pdf', ...(draft ? { draft: 7 } : { scheduleId: 3 }), ...open }, capsOf({ original: NOT_IMPORTED, draft }));
  return { ...s, options: { ...s.options, ...o } };
}

// ---- 원본 양식 미리보기(서버 app/programs/export/original.py original_preview() 모양 그대로) ----
const FORMULA = '수식 — 엑셀이 다시 계산';
const ORIGINAL_HEAD = ['No', '공종', '세부 작업', '착수', '완료', '일수', '담당', '비고'];
type OEdit = { row: number; col: number; field: string; kind: 'change' | 'append' | 'formula' | 'kept'; old: string; new: string; activity_id: string; name: string; note: string };
const oedit = (row: number, col: number, kind: OEdit['kind'], old: string, nu: string, name: string, note = ''): OEdit => ({
  row, col, field: col === 4 ? 'start' : col === 5 ? 'finish' : 'duration', kind, old, new: nu, activity_id: String(row - 3), name, note,
});
const day = (k: number) => `2027.${String(3 + Math.floor(k / 28)).padStart(2, '0')}.${String(1 + (k % 28)).padStart(2, '0')}`;

/**
 * 「전체공정」(가상 ○○ 근린생활시설 신축공사): 1행 제목(A1:H1 병합) · 2행 작성 글 · 3행 머리 · 4행부터 작업 tasks 줄 · 끝에 덧붙는 줄 둘.
 * 6행은 일정에서 찾지 못한 줄 · 7행 E·F, 8행 D·E·F 바뀜 · 9행 E 수식 · 10행 F 그대로 둠. 서버와 같은 모양: 줄은 1행부터 빠짐없이,
 * counts 는 목록 길이와 같고 summary 는 그 수로 만든 서버 글(EditList.summary), 자료 시작 줄 data_start = 4.
 */
export function originalPreview({ token = 'otok-1', tasks = 25, notes = ['수식 칸의 값은 엑셀이 다시 계산합니다 — ChronOS 가 계산한 값과 다를 수 있습니다.'], empty = false, merges = [[1, 1, 1, 8]] as number[][], width = 8, extraEdits = [] as OEdit[], notAppended = [] as { activity_id: string; name: string }[] } = {}) {
  const first = 4;
  const taskRows = Array.from({ length: tasks }, (_, k) => {
    const n = first + k;
    const name = n === 6 ? '가설 전기 인입(한전)' : n === 8 ? '터파기 및 잔토처리' : `작업 ${k + 1}`;
    return { n, cells: [String(k + 1), '가설·토공', name, day(k), day(k + 5), String(6), '토목', n === 8 ? '우천 반영' : ''] };
  });
  const last = first + tasks - 1;
  const appendedRows = empty ? [] : [
    { n: last + 1, cells: ['+1', '', '지하 외벽 방수·되메우기', '2027-07-05', '2027-07-23', '15', '', ''] },
    { n: last + 2, cells: ['+2', '', '철골 계단·캐노피', '2027-09-06', '2027-09-24', '15', '', ''] },
  ];
  const rows = [
    { n: 1, cells: ['○○ 근린생활시설 신축공사 예정 공정표', '', '', '', '', '', '', ''] },
    { n: 2, cells: ['작성 2027.02.14 · 현장대리인 김하늘', '', '', '', '', '', '', ''] },
    { n: 3, cells: ORIGINAL_HEAD },
    ...taskRows,
    ...appendedRows,
  ].map((r) => ({ n: r.n, cells: r.cells.slice(0, width) }));
  const edits: OEdit[] = empty ? [] : [
    oedit(7, 5, 'change', day(8), '2027.04.02', '작업 4'),
    oedit(7, 6, 'change', '14', '19', '작업 4'),
    oedit(8, 4, 'change', '2027.03.22', '2027.03.29', '터파기 및 잔토처리'),
    oedit(8, 5, 'change', '2027.04.13', '2027.04.23', '터파기 및 잔토처리'),
    oedit(8, 6, 'change', '17', '20', '터파기 및 잔토처리'),
    oedit(9, 5, 'formula', day(10), '', '작업 6', FORMULA),
    oedit(10, 6, 'kept', '6', '', '작업 7', '그대로 둠 — 10일을 주 단위로 나눌 수 없습니다'),
    ...appendedRows.flatMap((r) => [3, 4, 5, 6].map((c) => ({ ...oedit(r.n, c, 'append', '', r.cells[c - 1], r.cells[2]), field: ['name', 'start', 'finish', 'duration'][c - 3], activity_id: `N${r.n}` }))),
    ...extraEdits,
  ];
  // 고칠 칸의 원래 글은 표의 그 칸 글과 같게
  for (const e of edits) {
    const row = rows.find((r) => r.n === e.row);
    if (row && e.kind !== 'append' && e.col <= row.cells.length) row.cells[e.col - 1] = e.old;
  }
  const count = (k: OEdit['kind']) => edits.filter((e) => e.kind === k).length;
  const counts = { changed: count('change'), appended: appendedRows.length, missing: empty ? 0 : 1, formula: count('formula'), kept: count('kept'), not_appended: notAppended.length };
  return {
    token,
    file_name: '공정표_v2_최종_ChronOS_2027-07-16.xlsx',
    sheet: '전체공정',
    sheets: ['표지', '전체공정', '공종별 집계'],
    width,
    data_start: 4 as number | null,
    rows,
    merges,
    edits,
    appended: appendedRows.map((r) => ({ row: r.n, activity_id: `N${r.n}`, name: r.cells[2] })),
    not_appended: notAppended,
    missing: empty ? [] : [{ row: 6, activity_id: null, name: '가설 전기 인입(한전)' }],
    notes: empty ? [] : notes,
    counts,
    summary: `날짜·기간 칸 ${counts.changed}개 바뀜 · 끝에 덧붙는 작업 ${counts.appended}개 · 일정에서 찾지 못한 줄 ${counts.missing}개`,
  };
}

/** 다른 시트 탭(서버처럼 1행부터 빠짐없이 앞 줄만 · 고칠 것은 비움 · data_start 없음 — token·요약·알림은 파일 전체의 것). */
export function otherSheet(name: string, base = originalPreview()) {
  const cells = ['', '', '5층 사무동 신축공사', '', '전체 공정표', '가상건설 공무팀'];
  return { ...base, sheet: name, width: 2, data_start: null, rows: cells.map((t, i) => ({ n: i + 1, cells: ['', t] })), merges: [], edits: [], appended: [], not_appended: [], missing: [] };
}
