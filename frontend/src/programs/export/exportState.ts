// 내보내기 창의 상태: 단계(①②③) · 대상 · 형식 · 옵션. 켜짐/꺼짐은 서버가 준 것(OptionsOut)만 본다 — 꺼진 조합으로는 가지 않는다.
import { FORMATS, TARGETS, type ExportOpen, type Format, type Target } from '../../shared/export/open';
import type { OptionsOut } from './exportApi';

/** 칸 설정을 쥐는 자리: 간트·초안의 왼쪽 표(tree) · 스케줄표의 보이는 칸(table) — 한 값을 같이 쓰지 않는다. */
export type ColumnSlot = 'tree' | 'table';
const slotOf = (t: Target): ColumnSlot => (t === 'table' ? 'table' : 'tree');
/** 그 대상의 칸. 빈 목록 = 그 대상의 기본(간트·초안은 WBS/ID·이름만, 스케줄표는 서버·화면의 기본 칸). */
export const columnsOf = (o: Options, t: Target): string[] => o.columns[slotOf(t)];

export interface Options {
  sheets: string[] | null; barUnit: 'day' | 'week' | 'month'; usePlan: boolean; fileName: string | null;      // 엑셀
  paper: 'A3' | 'A4'; landscape: boolean; marginMm: number; mono: boolean; headFoot: boolean;                 // PDF 공통
  range: { start: string; end: string } | null; fitWidth: boolean; expandAll: boolean;                        // 간트
  columns: Record<ColumnSlot, string[]>;                                                                       // 간트·초안 왼쪽 표 · 스케줄표 보이는 칸(대상별)
  cpmMode: 'fit' | 'tile';
  rowCuts: number[]; dateCuts: string[];                                                                       // 쪽 나눔 보기에서 옮긴 경계(간트)
  append: boolean; changedOnly: boolean;                                                                      // 원본 양식
  msPlan: boolean; msDone: boolean; msWhy: boolean;                                                            // 마일스톤 PDF: 기한 없는 마일스톤도 · 완료한 것 · 지연 분석 상자 넣기
}

/** A3 · 가로 · 여백 10mm · 쪽마다 머리·꼬리(시안 2) · 주 단위 · 덧붙임 켬 · 나머지 꺼짐/없음. */
export const DEFAULT_OPTIONS: Options = {
  sheets: null, barUnit: 'week', usePlan: false, fileName: null,
  paper: 'A3', landscape: true, marginMm: 10, mono: false, headFoot: true,
  range: null, fitWidth: false, expandAll: false, columns: { tree: [], table: [] },
  cpmMode: 'fit',
  rowCuts: [], dateCuts: [],
  append: true, changedOnly: false,
  msPlan: true, msDone: true, msWhy: true,
};

/** 마일스톤 추적은 A4 한 장(설계 6절) — 이 대상을 고르면(여는 인자로든 ① 에서든) 용지를 A4 로. 방향은 그대로(기본 가로). */
const paperFor = (t: Target, o: Options): Options => (t === 'milestones' && o.paper !== 'A4' ? { ...o, paper: 'A4' } : o);

/** 형식 이름(카드·위 줄 꼬리표)과 짧은 이름(형식 바꾸기 단추·대상 카드의 형식 줄). */
export const FORMAT_NAME: Record<Format, string> = { xlsx: '엑셀 (.xlsx)', pdf: '인쇄용 PDF', original: '원본 양식', docx: 'Word (.docx)' };
export const FORMAT_SHORT: Record<Format, string> = { xlsx: '엑셀', pdf: '인쇄용 PDF', original: '원본 양식', docx: 'Word' };

/** 보고서·비교 대상의 고를 것(① 에서): 보고서 하나 · 견줄 두 안(ref). */
export interface Picks { report: number | null; base: string; other: string | null }
export const picksReady = (t: Target, p: Picks): boolean =>
  t === 'report' ? p.report !== null : t === 'compare' ? p.other !== null && p.other !== p.base : true;
/** 여는 인자에 실려 온 고른 것(기준이 없으면 지금 일정). */
export const picksOf = (open: ExportOpen): Picks => ({ report: open.report ?? null, base: open.base ?? 'current', other: open.other ?? null });

/** 그 대상의 시트(all — 미리보기가 준 목록)에 있는 것만 남긴다. 목록을 모르거나 남는 것이 없거나 모두면 null(= 모두). */
function fitSheets(sheets: string[] | null, all: readonly string[] | undefined): string[] | null {
  if (sheets === null || !all) return null;
  const kept = all.filter((x) => sheets.includes(x));
  return kept.length === 0 || kept.length === all.length ? null : kept;
}

/**
 * 마지막 옵션 바꿈이 옮긴 쪽 경계를 비웠다(③ 에 한 줄 + 되돌리기). why: options — 쪽 나눔이 달라지는 옵션이 바뀌어 모두 · range — 새 기간 밖의 날짜 경계만.
 * before: 비우기 전 옵션 — 경계는 그 옵션일 때만 맞으므로 되돌리기는 경계와 방금 바꾼 옵션을 함께 이 값으로 되돌린다.
 */
export interface CutsCleared { why: 'options' | 'range'; before: Options }

/** sheetNames: 대상마다 엑셀 책이 낼 수 있는 시트 이름(미리보기 응답의 all_sheets — 화면은 따로 적어 두지 않는다). */
export interface State {
  step: 1 | 2 | 3; target: Target; format: Format; options: Options; open: ExportOpen; sheetNames: Partial<Record<Target, string[]>>; cleared: CutsCleared | null;
}

export type Action =
  | { type: 'step'; step: 1 | 2 | 3 }
  | { type: 'target'; target: Target }
  | { type: 'format'; format: Format }
  | { type: 'options'; patch: Partial<Options> }
  | { type: 'sheetNames'; target: Target; names: string[] }
  | { type: 'undoCuts' };

const sameList = (a: readonly string[] | undefined, b: readonly string[]) => !!a && a.length === b.length && a.every((x, i) => x === b[i]);
const withSheets = (s: State, sheets: string[] | null): Options => (sheets === s.options.sheets ? s.options : { ...s.options, sheets });

export const formatsOf = (caps: OptionsOut, t: Target) => caps.targets.find((x) => x.target === t)?.formats;
export const isOn = (caps: OptionsOut, t: Target, f: Format): boolean => formatsOf(caps, t)?.[f]?.on === true;
/** 그 대상의 첫 켜진 형식(설계 2절 표의 차례). 모두 꺼졌으면 null. */
export const firstOn = (caps: OptionsOut, t: Target): Format | null => FORMATS.find((f) => isOn(caps, t, f)) ?? null;
const selectable = (caps: OptionsOut, t: Target) => firstOn(caps, t) !== null;

/**
 * 처음 상태. 대상·형식이 둘 다 왔고 그 조합이 켜져 있고 그 대상에 고를 것(보고서 · 견줄 안)이 다 왔고 step 이 없으면 ③, 아니면 ①. 형식이 꺼져 있으면 그 대상의 첫 켜진 형식으로.
 * 대상이 없으면 간트 · 엑셀. 초안 인자가 있으면 대상은 초안. 고를 수 없는 대상(일정의 길의 초안 등)이면 첫 고를 수 있는 대상으로.
 */
export function initial(open: ExportOpen, caps: OptionsOut): State {
  const asked: Target = open.draft !== undefined ? 'draft' : (open.target ?? 'gantt');
  // 여는 인자의 칸은 여는 곳의 대상에만(스케줄표의 보이는 칸이 간트 왼쪽 표로 가지 않게)
  const options = open.columns ? { ...DEFAULT_OPTIONS, columns: { ...DEFAULT_OPTIONS.columns, [slotOf(asked)]: open.columns } } : DEFAULT_OPTIONS;
  const target = selectable(caps, asked) ? asked : (TARGETS.find((t) => selectable(caps, t)) ?? asked);
  const wanted = open.format ?? 'xlsx';
  const format = isOn(caps, target, wanted) ? wanted : (firstOn(caps, target) ?? wanted);
  const direct = open.target !== undefined && open.format !== undefined && open.step === undefined;
  const step = direct && target === asked && format === open.format && picksReady(target, picksOf(open)) ? 3 : 1;
  return { step, target, format, options: paperFor(target, options), open, sheetNames: {}, cleared: null };
}

/** 쪽 나눔(한 쪽의 줄 수·주 수)이 달라지는 옵션 — 바뀌면 옮긴 경계가 새 나눔과 맞지 않아 모두 비운다. 기간은 한 쪽에 드는 양을 바꾸지 않아 따로(rangeKept). */
const CUT_KEYS = ['paper', 'landscape', 'marginMm', 'barUnit', 'fitWidth', 'headFoot', 'expandAll', 'columns'] as const;

/** 달력에 있는 날의 YYYY-MM-DD 인가(입력 중 중간값을 가린다). */
function isDay(d: string): boolean {
  const t = Date.parse(`${d}T00:00:00Z`);
  return /^\d{4}-\d{2}-\d{2}$/.test(d) && Number.isFinite(t) && new Date(t).toISOString().slice(0, 10) === d;
}
/** 새 기간에 남는 날짜 경계(경계는 월요일 — 쪽 나누기 셈처럼 시작 뒤 ~ 끝까지만). 기간이 「전체」(null)이거나 입력 중 중간값(날짜가 아님 · 끝이 시작보다 앞)이면 모두. */
function rangeKept(cuts: string[], r: Options['range']): string[] {
  if (!r || !isDay(r.start) || !isDay(r.end) || r.end < r.start) return cuts;
  return cuts.filter((c) => c > r.start && c <= r.end);
}

/** 옵션 바꿈: 옮긴 경계가 있으면 쪽 나눔이 달라지는 값이 실제로 바뀔 때 모두 비우고, 기간이 바뀌면 그 밖의 날짜 경계만 버린다. 비웠으면 되돌릴 수 있게 이전 옵션을 쥔다. */
function patchOptions(s: State, patch: Partial<Options>): State {
  const o = s.options;
  const options = { ...o, ...patch };
  const changed = (k: keyof Options) => k in patch && JSON.stringify(options[k]) !== JSON.stringify(o[k]);
  if ((o.rowCuts.length === 0 && o.dateCuts.length === 0) || 'rowCuts' in patch || 'dateCuts' in patch) return { ...s, options, cleared: null };
  if (CUT_KEYS.some(changed)) return { ...s, options: { ...options, rowCuts: [], dateCuts: [] }, cleared: { why: 'options', before: o } };
  const dateCuts = changed('range') ? rangeKept(o.dateCuts, options.range) : o.dateCuts;
  if (dateCuts.length < o.dateCuts.length) return { ...s, options: { ...options, dateCuts }, cleared: { why: 'range', before: o } };
  return { ...s, options, cleared: null };
}

/** 꺼진 조합으로는 가지 않는다(대상을 바꿔 지금 형식이 꺼지면 첫 켜진 형식으로, 시트 고르기는 그 대상의 시트로 — 목록을 아직 모르면 모두). 형식만 바꾸면 대상은 그대로. 바뀐 것이 없으면 같은 상태. */
export function reduce(s: State, a: Action, caps: OptionsOut): State {
  switch (a.type) {
    case 'step': // 비웠다는 알림은 ③ 에 있다 — ③ 을 떠나면 내린다(② 에서 비운 것은 ③ 에 와서 보인다)
      if (a.step === s.step || (a.step !== 1 && !isOn(caps, s.target, s.format))) return s;
      return { ...s, step: a.step, cleared: s.step === 3 ? null : s.cleared };
    case 'target': {
      if (a.target === s.target) return s;
      const format = isOn(caps, a.target, s.format) ? s.format : firstOn(caps, a.target);
      if (!format) return s;
      // 옮긴 쪽 경계는 그 대상(간트·초안)의 쪽 나눔에만 뜻이 있다 — 대상이 바뀌면 알림 없이 버린다
      const options = paperFor(a.target, { ...withSheets(s, fitSheets(s.options.sheets, s.sheetNames[a.target])), rowCuts: [], dateCuts: [] });
      return { ...s, target: a.target, format, options, cleared: null };
    }
    case 'format':
      return a.format === s.format || !isOn(caps, s.target, a.format) ? s : { ...s, format: a.format, cleared: null };
    case 'options':
      return patchOptions(s, a.patch);
    case 'sheetNames': {
      if (sameList(s.sheetNames[a.target], a.names)) return s;
      const sheetNames = { ...s.sheetNames, [a.target]: a.names };
      return { ...s, sheetNames, options: a.target === s.target ? withSheets(s, fitSheets(s.options.sheets, a.names)) : s.options };
    }
    case 'undoCuts':
      return s.cleared ? { ...s, options: s.cleared.before, cleared: null } : s;
  }
}
