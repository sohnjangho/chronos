import { describe, expect, it } from 'vitest';
import { bookBody } from './exportApi';
import { columnsOf, DEFAULT_OPTIONS, initial, reduce, type Options, type State } from './exportState';
import { capsOf, IMPORTED, NOT_IMPORTED } from './testKit';

const SCHEDULE = capsOf({ original: NOT_IMPORTED });
const IMPORTED_CAPS = capsOf({ original: IMPORTED });
const DRAFT = capsOf({ original: IMPORTED, draft: true });

const pick = (s: State) => [s.step, s.target, s.format];

describe('initial', () => {
  it('대상·형식이 정해져 오면 ③ 에서 시작한다', () => {
    expect(pick(initial({ scheduleId: 3, target: 'gantt', format: 'pdf' }, SCHEDULE))).toEqual([3, 'gantt', 'pdf']);
    expect(pick(initial({ target: 'cpm', format: 'pdf', from: 'CPM' }, SCHEDULE))).toEqual([3, 'cpm', 'pdf']);
    expect(pick(initial({ target: 'table', format: 'original' }, IMPORTED_CAPS))).toEqual([3, 'table', 'original']);
  });

  it('step=1 이면 ① 에서 시작한다', () => {
    // 프로젝트 목록의 일정 줄 메뉴: 간트 · 엑셀 — ① 부터
    expect(pick(initial({ scheduleId: 3, target: 'gantt', format: 'xlsx', step: 1 }, SCHEDULE))).toEqual([1, 'gantt', 'xlsx']);
    // 정해진 것이 없으면 ① 에서 간트 · 엑셀, 하나만 오면 ①
    expect(pick(initial({}, SCHEDULE))).toEqual([1, 'gantt', 'xlsx']);
    expect(pick(initial({ target: 'progress' }, SCHEDULE))).toEqual([1, 'progress', 'xlsx']);
    expect(pick(initial({ format: 'pdf' }, SCHEDULE))).toEqual([1, 'gantt', 'pdf']);
  });

  it('꺼진 형식으로 오면 첫 켜진 형식으로 바꾸고 ① 에서 시작한다', () => {
    expect(pick(initial({ target: 'gantt', format: 'original' }, SCHEDULE))).toEqual([1, 'gantt', 'xlsx']);
    expect(pick(initial({ target: 'cpm', format: 'xlsx' }, SCHEDULE))).toEqual([1, 'cpm', 'pdf']);
    expect(pick(initial({ target: 'report', format: 'xlsx' }, SCHEDULE))).toEqual([1, 'report', 'pdf']);
  });

  it('고를 것(보고서 · 견줄 안)이 남은 대상은 ① 에서, 다 골라져 왔으면 ③ 에서 시작한다', () => {
    expect(pick(initial({ target: 'report', format: 'docx' }, SCHEDULE))).toEqual([1, 'report', 'docx']);
    expect(pick(initial({ target: 'report', format: 'docx', report: 12 }, SCHEDULE))).toEqual([3, 'report', 'docx']);
    expect(pick(initial({ target: 'compare', format: 'pdf' }, SCHEDULE))).toEqual([1, 'compare', 'pdf']);
    expect(pick(initial({ target: 'compare', format: 'pdf', base: 'plan', other: 'plan' }, SCHEDULE))).toEqual([1, 'compare', 'pdf']);
    expect(pick(initial({ target: 'compare', format: 'pdf', base: 'current', other: 'v:4' }, SCHEDULE))).toEqual([3, 'compare', 'pdf']);
    expect(pick(initial({ target: 'compare', format: 'pdf', other: 'plan' }, SCHEDULE))).toEqual([3, 'compare', 'pdf']); // 기준은 지금 일정
  });

  it('초안 인자가 있으면 대상은 초안이다', () => {
    expect(pick(initial({ draft: 7, target: 'draft', format: 'pdf' }, DRAFT))).toEqual([3, 'draft', 'pdf']); // M-9: session 인자는 없어졌다
    expect(pick(initial({ draft: 7, target: 'gantt', format: 'original' }, DRAFT))).toEqual([3, 'draft', 'original']);
    expect(pick(initial({ draft: 7 }, DRAFT))).toEqual([1, 'draft', 'xlsx']);
  });

  it('옵션은 기본값에서 시작하고 연 곳의 보이는 칸을 그 대상의 칸으로 받는다', () => {
    // Task 12: 쪽마다 머리·꼬리는 시안 2 의 ② 처럼 켜짐이 기본(Task 9 는 꺼짐)
    // Task 13: 쪽 나눔 보기에서 옮긴 경계(rowCuts·dateCuts)가 더해짐 — 기본 빈 목록
    // 최종 검토 F-I1: 한 칸(leftColumns)을 간트·스케줄표가 같이 쓰지 않는다 — 대상별 칸(columns.tree · columns.table)
    // 마일스톤 창 Task 10: 마일스톤 PDF 의 넣을 것 셋(계획 마일스톤 · 끝난 것 · 왜 상자) — 기본 모두 켬
    expect(DEFAULT_OPTIONS).toEqual({
      sheets: null, barUnit: 'week', usePlan: false, fileName: null,
      paper: 'A3', landscape: true, marginMm: 10, mono: false, headFoot: true,
      range: null, fitWidth: false, expandAll: false, columns: { tree: [], table: [] }, cpmMode: 'fit', rowCuts: [], dateCuts: [],
      append: true, changedOnly: false,
      msPlan: true, msDone: true, msWhy: true,
    });
    expect(initial({}, SCHEDULE).options).toEqual(DEFAULT_OPTIONS);
    expect(initial({ columns: ['id', 'name'] }, SCHEDULE).options.columns).toEqual({ tree: ['id', 'name'], table: [] });
    expect(initial({ target: 'table', columns: ['id', 'name', 'od'] }, SCHEDULE).options.columns).toEqual({ tree: [], table: ['id', 'name', 'od'] });
  });
});

describe('reduce', () => {
  // 마일스톤 창 Task 10: 마일스톤 PDF 는 A4(가로는 기본값 그대로) — 여는 인자로든 ① 에서 고르든. 다른 대상으로 옮길 때는 용지를 건드리지 않는다.
  it('picking 마일스톤 switches the paper to A4', () => {
    const opened = initial({ target: 'milestones', format: 'pdf' }, SCHEDULE);
    expect(pick(opened)).toEqual([3, 'milestones', 'pdf']);
    expect(opened.options).toMatchObject({ paper: 'A4', landscape: true });
    const s = initial({ target: 'gantt', format: 'pdf', step: 1 }, SCHEDULE);
    expect(s.options.paper).toBe('A3');
    const ms = reduce(s, { type: 'target', target: 'milestones' }, SCHEDULE);
    expect(ms.options).toMatchObject({ paper: 'A4', landscape: true });
    const a3 = reduce(ms, { type: 'options', patch: { paper: 'A3' } }, SCHEDULE);
    expect(reduce(a3, { type: 'target', target: 'progress' }, SCHEDULE).options.paper).toBe('A3');
    expect(reduce(ms, { type: 'target', target: 'progress' }, SCHEDULE).options.paper).toBe('A4');
    // 넣을 것 셋은 쪽 나눔 경계(간트)를 비우는 옵션이 아니다
    const cut = { ...s, options: { ...s.options, rowCuts: [3] } };
    expect(reduce(cut, { type: 'options', patch: { msWhy: false } }, SCHEDULE)).toMatchObject({ cleared: null, options: { rowCuts: [3], msWhy: false } });
  });

  it('대상을 바꿔 형식이 꺼지면 켜진 형식으로 옮긴다', () => {
    // 간트·원본 양식 → CPM = pdf
    const s = initial({ target: 'gantt', format: 'original', step: 1 }, IMPORTED_CAPS);
    expect(pick(s)).toEqual([1, 'gantt', 'original']);
    expect(pick(reduce(s, { type: 'target', target: 'cpm' }, IMPORTED_CAPS))).toEqual([1, 'cpm', 'pdf']);
    // 지금 형식이 켜져 있으면 그대로
    const pdf = reduce(s, { type: 'format', format: 'pdf' }, IMPORTED_CAPS);
    expect(pick(reduce(pdf, { type: 'target', target: 'report' }, IMPORTED_CAPS))).toEqual([1, 'report', 'pdf']);
  });

  it('꺼진 조합으로는 가지 않는다', () => {
    const s = initial({ target: 'cpm', format: 'pdf', step: 1 }, SCHEDULE);
    expect(reduce(s, { type: 'format', format: 'xlsx' }, SCHEDULE)).toBe(s);
    const broken = { ...s, format: 'xlsx' as const }; // 서버 답이 바뀌어 꺼진 조합이 된 상태
    expect(reduce(broken, { type: 'step', step: 3 }, SCHEDULE)).toBe(broken);
    expect(reduce(broken, { type: 'step', step: 2 }, SCHEDULE)).toBe(broken);
    expect(reduce(s, { type: 'step', step: 3 }, SCHEDULE).step).toBe(3);
  });

  it('초안 인자가 없으면 초안은 고를 수 없다', () => {
    const s = initial({ target: 'draft', format: 'pdf' }, SCHEDULE);
    expect(pick(s)).toEqual([1, 'gantt', 'pdf']);
    expect(reduce(s, { type: 'target', target: 'draft' }, SCHEDULE)).toBe(s);
    // 초안의 길에서는 초안만
    const d = initial({ draft: 7 }, DRAFT);
    expect(reduce(d, { type: 'target', target: 'gantt' }, DRAFT)).toBe(d);
  });

  it('③ 에서 형식만 바꿀 수 있다(대상 그대로)', () => {
    const s = initial({ target: 'gantt', format: 'pdf' }, IMPORTED_CAPS);
    const x = reduce(s, { type: 'format', format: 'original' }, IMPORTED_CAPS);
    expect(pick(x)).toEqual([3, 'gantt', 'original']);
  });

  // Task 10: 시트 목록은 화면이 따로 들지 않고 미리보기가 준 것(all_sheets)을 대상마다 기억해 쓴다 — 그래서 목록을 먼저 알려 준다
  it('대상을 바꾸면 시트 고르기를 그 대상의 시트에 맞춘다', () => {
    let known = initial({ target: 'gantt', format: 'xlsx', step: 1 }, SCHEDULE);
    for (const [target, names] of [['progress', ['공정률', '요약']], ['table', ['일정', '선후 관계', '요약']]] as const) {
      known = reduce(known, { type: 'sheetNames', target, names: [...names] }, SCHEDULE);
    }
    const g = reduce(known, { type: 'options', patch: { sheets: ['일정'] } }, SCHEDULE);
    // 공정률에는 「일정」 시트가 없다 → 남는 것이 없으니 기본(모두)
    expect(reduce(g, { type: 'target', target: 'progress' }, SCHEDULE).options.sheets).toBeNull();
    // 남는 것은 그대로
    const two = reduce(g, { type: 'options', patch: { sheets: ['일정', '요약'] } }, SCHEDULE);
    expect(reduce(two, { type: 'target', target: 'progress' }, SCHEDULE).options.sheets).toEqual(['요약']);
    expect(reduce(two, { type: 'target', target: 'table' }, SCHEDULE).options.sheets).toEqual(['일정', '요약']);
    // 엑셀이 없는 대상(CPM)으로 가면 기본으로
    expect(reduce(two, { type: 'target', target: 'cpm' }, SCHEDULE).options.sheets).toBeNull();
    // 아직 미리보기를 못 본 대상(목록 모름)으로 가면 기본(모두) — 모르는 이름을 서버에 보내지 않는다
    expect(reduce(two, { type: 'target', target: 'compare' }, SCHEDULE).options.sheets).toBeNull();
  });

  it('미리보기가 준 시트 목록을 대상마다 기억하고 지금 대상의 고른 시트를 그 목록에 맞춘다', () => {
    const s = reduce(initial({ target: 'gantt', format: 'xlsx' }, SCHEDULE), { type: 'options', patch: { sheets: ['일정', '없는 시트'] } }, SCHEDULE);
    const x = reduce(s, { type: 'sheetNames', target: 'gantt', names: ['일정', '선후 관계', '요약'] }, SCHEDULE);
    expect(x.sheetNames.gantt).toEqual(['일정', '선후 관계', '요약']);
    expect(x.options.sheets).toEqual(['일정']);
    // 같은 목록이 다시 오면 같은 상태
    expect(reduce(x, { type: 'sheetNames', target: 'gantt', names: ['일정', '선후 관계', '요약'] }, SCHEDULE)).toBe(x);
    // 다른 대상의 목록은 기억만 한다
    const y = reduce(x, { type: 'sheetNames', target: 'progress', names: ['공정률', '요약'] }, SCHEDULE);
    expect(y.options).toBe(x.options);
  });

  it('옵션은 바꾼 칸만 덮는다', () => {
    const s = initial({}, SCHEDULE);
    const x = reduce(s, { type: 'options', patch: { paper: 'A4', landscape: false } }, SCHEDULE);
    expect(x.options).toEqual({ ...DEFAULT_OPTIONS, paper: 'A4', landscape: false });
    expect(s.options).toEqual(DEFAULT_OPTIONS);
  });

  // 고침 1회차(검토 Important 1·2): 왼쪽 표 칸도 비움 · 기간은 범위 밖 날짜 경계만 · 되돌리기
  it('쪽 나눔이 달라지는 옵션을 바꾸면 옮긴 경계를 비우고, 되돌리기는 경계와 그 옵션을 함께 되살린다', () => {
    const s = initial({ target: 'gantt', format: 'pdf' }, SCHEDULE);
    expect([s.options.rowCuts, s.options.dateCuts, s.cleared]).toEqual([[], [], null]);
    const moved = reduce(s, { type: 'options', patch: { rowCuts: [12], dateCuts: ['2027-05-24'] } }, SCHEDULE);
    expect(moved.cleared).toBeNull();
    const patches: Partial<Options>[] = [
      { paper: 'A4' }, { landscape: false }, { marginMm: 5 }, { barUnit: 'day' }, { fitWidth: true }, { headFoot: false }, { expandAll: true },
      { columns: { tree: ['od'], table: [] } }, // 최종 검토 F-I1: leftColumns → 대상별 columns
    ];
    for (const patch of patches) {
      const x = reduce(moved, { type: 'options', patch }, SCHEDULE);
      expect([x.options.rowCuts, x.options.dateCuts, x.cleared?.why], JSON.stringify(patch)).toEqual([[], [], 'options']);
      // 되돌리기: 경계와 방금 바꾼 옵션을 함께 비우기 전으로
      const back = reduce(x, { type: 'undoCuts' }, SCHEDULE);
      expect(back.options, JSON.stringify(patch)).toEqual(moved.options);
      expect(back.cleared).toBeNull();
    }
    // 쪽 나눔이 그대로인 옵션 · 같은 값은 경계를 둔다
    for (const patch of [{ mono: true }, { paper: 'A3' }, { range: null }, { columns: { tree: [], table: [] } }] as Partial<Options>[]) {
      const x = reduce(moved, { type: 'options', patch }, SCHEDULE);
      expect([x.options.rowCuts, x.options.dateCuts, x.cleared], JSON.stringify(patch)).toEqual([[12], ['2027-05-24'], null]);
    }
    // 다른 옵션을 또 바꾸면 되돌리기는 사라진다(되돌릴 것이 없으면 그대로)
    const cleared = reduce(moved, { type: 'options', patch: { paper: 'A4' } }, SCHEDULE);
    const next = reduce(cleared, { type: 'options', patch: { mono: true } }, SCHEDULE);
    expect(next.cleared).toBeNull();
    expect(reduce(next, { type: 'undoCuts' }, SCHEDULE)).toBe(next);
    // 옮긴 경계가 없으면 비울 것도 알릴 것도 없다
    expect(reduce(s, { type: 'options', patch: { paper: 'A4' } }, SCHEDULE).cleared).toBeNull();
  });

  // 최종 검토 F-I1
  it('대상을 바꾸면 그 대상의 칸(없으면 그 대상의 기본)을 쓴다 — 다른 화면의 칸이 따라가지 않는다', () => {
    const tableCols = ['id', 'name', 'wbs', 'kind', 'od', 'rd', 'es', 'ef', 'ls', 'lf', 'tf', 'ff', 'progress', 'resources'];
    const fromTable = initial({ scheduleId: 3, target: 'table', format: 'xlsx', columns: tableCols }, SCHEDULE);
    const gantt = reduce(fromTable, { type: 'target', target: 'gantt' }, SCHEDULE);
    expect(columnsOf(gantt.options, 'gantt')).toEqual([]); // 간트 기본(WBS/ID·이름)
    expect(columnsOf(reduce(gantt, { type: 'target', target: 'table' }, SCHEDULE).options, 'table')).toEqual(tableCols);

    const fromGantt = initial({ scheduleId: 3, target: 'gantt', format: 'pdf', columns: ['id', 'name', 'od', 'rd', 'tf'] }, SCHEDULE);
    const table = reduce(reduce(fromGantt, { type: 'target', target: 'table' }, SCHEDULE), { type: 'format', format: 'xlsx' }, SCHEDULE);
    expect(columnsOf(table.options, 'table')).toEqual([]);
    expect((bookBody(table) as { options: { columns: unknown } }).options.columns).toBeNull(); // 서버의 스케줄표 기본 칸
    expect(columnsOf(fromGantt.options, 'draft')).toEqual(['id', 'name', 'od', 'rd', 'tf']); // 초안은 간트와 같은 왼쪽 표
  });

  it('기간을 바꾸면 새 범위 밖의 날짜 경계만 버리고 줄 경계는 둔다', () => {
    const s = initial({ target: 'gantt', format: 'pdf' }, SCHEDULE);
    const moved = reduce(s, { type: 'options', patch: { rowCuts: [12, 30], dateCuts: ['2027-05-24', '2027-08-16'] } }, SCHEDULE);
    const narrow = reduce(moved, { type: 'options', patch: { range: { start: '2027-03-01', end: '2027-06-30' } } }, SCHEDULE);
    expect(narrow.options.rowCuts).toEqual([12, 30]);
    expect(narrow.options.dateCuts).toEqual(['2027-05-24']);
    expect(narrow.cleared?.why).toBe('range');
    expect(reduce(narrow, { type: 'undoCuts' }, SCHEDULE).options).toEqual(moved.options);
    // 「전체」↔「직접 고르기」(같은 기간) · 넓히기 · 입력 중 중간값(빈 글 · 날짜 아님 · 끝이 시작보다 앞)에는 손대지 않는다
    const same = [
      { start: '2027-03-02', end: '2027-11-26' }, { start: '2027-01-01', end: '2028-12-31' }, { start: '2027-03-02', end: '' }, { start: '0002-03-02', end: '2027-11-26' },
      { start: '2027-03-02', end: '0002-11-26' }, { start: '2027-13-40', end: '2027-11-26' },
    ];
    for (const range of same) {
      const x = reduce(moved, { type: 'options', patch: { range } }, SCHEDULE);
      expect([x.options.rowCuts, x.options.dateCuts, x.cleared], JSON.stringify(range)).toEqual([[12, 30], ['2027-05-24', '2027-08-16'], null]);
    }
    const picked = reduce(moved, { type: 'options', patch: { range: { start: '2027-03-02', end: '2027-11-26' } } }, SCHEDULE);
    expect(reduce(picked, { type: 'options', patch: { range: null } }, SCHEDULE).options.dateCuts).toEqual(['2027-05-24', '2027-08-16']);
  });

  it('단계·대상·형식을 바꾸면 비웠다는 알림이 내려간다', () => {
    const s = initial({ target: 'gantt', format: 'pdf' }, SCHEDULE);
    const moved = reduce(s, { type: 'options', patch: { rowCuts: [12] } }, SCHEDULE);
    const cleared = reduce(moved, { type: 'options', patch: { paper: 'A4' } }, SCHEDULE);
    expect(cleared.cleared).not.toBeNull();
    expect(reduce(cleared, { type: 'step', step: 2 }, SCHEDULE).cleared).toBeNull();
    // ② 에서 비운 것은 ③ 으로 와서 보인다(알림은 ③ 에 있다)
    const at2 = reduce(moved, { type: 'step', step: 2 }, SCHEDULE);
    const cleared2 = reduce(at2, { type: 'options', patch: { marginMm: 5 } }, SCHEDULE);
    expect(reduce(cleared2, { type: 'step', step: 3 }, SCHEDULE).cleared?.why).toBe('options');
    expect(reduce(cleared, { type: 'format', format: 'xlsx' }, SCHEDULE).cleared).toBeNull();
    expect(reduce(cleared, { type: 'target', target: 'table' }, SCHEDULE).cleared).toBeNull();
  });

  it('옮긴 쪽 경계는 간트의 것 — 대상을 바꾸면 알림 없이 버리고, 다른 대상에서 옵션을 바꿔도 알림이 없다', () => {
    const s = initial({ target: 'gantt', format: 'pdf' }, SCHEDULE);
    const moved = reduce(s, { type: 'options', patch: { rowCuts: [12], dateCuts: ['2027-05-24'] } }, SCHEDULE);
    const table = reduce(moved, { type: 'target', target: 'table' }, SCHEDULE);
    expect([table.options.rowCuts, table.options.dateCuts, table.cleared]).toEqual([[], [], null]);
    const paper = reduce(table, { type: 'options', patch: { paper: 'A4' } }, SCHEDULE);
    expect(paper.cleared).toBeNull();
    const back = reduce(paper, { type: 'target', target: 'gantt' }, SCHEDULE);
    expect([back.options.rowCuts, back.options.dateCuts, back.cleared]).toEqual([[], [], null]); // 간트로 돌아오면 자동 나눔
  });
});
