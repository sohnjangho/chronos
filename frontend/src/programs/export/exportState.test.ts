import { describe, expect, it } from 'vitest';
import { DEFAULT_OPTIONS, initial, reduce, type State } from './exportState';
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
    expect(pick(initial({ draft: 7, session: 3, target: 'draft', format: 'pdf' }, DRAFT))).toEqual([3, 'draft', 'pdf']);
    expect(pick(initial({ draft: 7, target: 'gantt', format: 'original' }, DRAFT))).toEqual([3, 'draft', 'original']);
    expect(pick(initial({ draft: 7 }, DRAFT))).toEqual([1, 'draft', 'xlsx']);
  });

  it('옵션은 기본값에서 시작하고 연 곳의 보이는 칸을 왼쪽 칸으로 받는다', () => {
    // Task 12: 쪽마다 머리·꼬리는 시안 2 의 ② 처럼 켜짐이 기본(Task 9 는 꺼짐)
    expect(DEFAULT_OPTIONS).toEqual({
      sheets: null, barUnit: 'week', usePlan: false, fileName: null,
      paper: 'A3', landscape: true, marginMm: 10, mono: false, headFoot: true,
      range: null, fitWidth: false, expandAll: false, leftColumns: [], cpmMode: 'fit',
      append: true, changedOnly: false,
    });
    expect(initial({}, SCHEDULE).options).toEqual(DEFAULT_OPTIONS);
    expect(initial({ columns: ['id', 'name'] }, SCHEDULE).options.leftColumns).toEqual(['id', 'name']);
  });
});

describe('reduce', () => {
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
});
