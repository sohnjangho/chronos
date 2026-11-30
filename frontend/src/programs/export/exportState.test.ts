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

  it('초안 인자가 있으면 대상은 초안이다', () => {
    expect(pick(initial({ draft: 7, session: 3, target: 'draft', format: 'pdf' }, DRAFT))).toEqual([3, 'draft', 'pdf']);
    expect(pick(initial({ draft: 7, target: 'gantt', format: 'original' }, DRAFT))).toEqual([3, 'draft', 'original']);
    expect(pick(initial({ draft: 7 }, DRAFT))).toEqual([1, 'draft', 'xlsx']);
  });

  it('옵션은 기본값에서 시작하고 연 곳의 보이는 칸을 왼쪽 칸으로 받는다', () => {
    expect(DEFAULT_OPTIONS).toEqual({
      sheets: null, barUnit: 'week', usePlan: false, fileName: null,
      paper: 'A3', landscape: true, marginMm: 10, mono: false, headFoot: false,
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

  it('옵션은 바꾼 칸만 덮는다', () => {
    const s = initial({}, SCHEDULE);
    const x = reduce(s, { type: 'options', patch: { paper: 'A4', landscape: false } }, SCHEDULE);
    expect(x.options).toEqual({ ...DEFAULT_OPTIONS, paper: 'A4', landscape: false });
    expect(s.options).toEqual(DEFAULT_OPTIONS);
  });
});
