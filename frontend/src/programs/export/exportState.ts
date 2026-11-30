// 내보내기 창의 상태: 단계(①②③) · 대상 · 형식 · 옵션. 켜짐/꺼짐은 서버가 준 것(OptionsOut)만 본다 — 꺼진 조합으로는 가지 않는다.
import { FORMATS, TARGETS, type ExportOpen, type Format, type Target } from '../../shared/export/open';
import type { OptionsOut } from './exportApi';

export interface Options {
  sheets: string[] | null; barUnit: 'day' | 'week' | 'month'; usePlan: boolean; fileName: string | null;      // 엑셀
  paper: 'A3' | 'A4'; landscape: boolean; marginMm: number; mono: boolean; headFoot: boolean;                 // PDF 공통
  range: { start: string; end: string } | null; fitWidth: boolean; expandAll: boolean; leftColumns: string[]; // 간트
  cpmMode: 'fit' | 'tile';
  rowCuts: number[]; dateCuts: string[];                                                                       // 쪽 나눔 보기에서 옮긴 경계(간트)
  append: boolean; changedOnly: boolean;                                                                      // 원본 양식
}

/** A3 · 가로 · 여백 10mm · 쪽마다 머리·꼬리(시안 2) · 주 단위 · 덧붙임 켬 · 나머지 꺼짐/없음. */
export const DEFAULT_OPTIONS: Options = {
  sheets: null, barUnit: 'week', usePlan: false, fileName: null,
  paper: 'A3', landscape: true, marginMm: 10, mono: false, headFoot: true,
  range: null, fitWidth: false, expandAll: false, leftColumns: [],
  cpmMode: 'fit',
  rowCuts: [], dateCuts: [],
  append: true, changedOnly: false,
};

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
 * sheetNames: 대상마다 엑셀 책이 낼 수 있는 시트 이름(미리보기 응답의 all_sheets — 화면은 따로 적어 두지 않는다).
 * cutsCleared: 마지막 옵션 바꿈이 옮긴 쪽 경계를 비웠다(한 줄로 알린다).
 */
export interface State {
  step: 1 | 2 | 3; target: Target; format: Format; options: Options; open: ExportOpen; sheetNames: Partial<Record<Target, string[]>>; cutsCleared: boolean;
}

export type Action =
  | { type: 'step'; step: 1 | 2 | 3 }
  | { type: 'target'; target: Target }
  | { type: 'format'; format: Format }
  | { type: 'options'; patch: Partial<Options> }
  | { type: 'sheetNames'; target: Target; names: string[] };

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
  const options = open.columns ? { ...DEFAULT_OPTIONS, leftColumns: open.columns } : DEFAULT_OPTIONS;
  const asked: Target = open.draft !== undefined ? 'draft' : (open.target ?? 'gantt');
  const target = selectable(caps, asked) ? asked : (TARGETS.find((t) => selectable(caps, t)) ?? asked);
  const wanted = open.format ?? 'xlsx';
  const format = isOn(caps, target, wanted) ? wanted : (firstOn(caps, target) ?? wanted);
  const direct = open.target !== undefined && open.format !== undefined && open.step === undefined;
  const step = direct && target === asked && format === open.format && picksReady(target, picksOf(open)) ? 3 : 1;
  return { step, target, format, options, open, sheetNames: {}, cutsCleared: false };
}

/** 쪽 나눔이 달라지는 옵션 — 바뀌면 옮긴 경계가 새 나눔과 맞지 않아 비운다. */
const CUT_KEYS = ['paper', 'landscape', 'marginMm', 'range', 'barUnit', 'fitWidth', 'headFoot', 'expandAll'] as const;

/** 옵션 바꿈: 쪽 나눔이 달라지는 값이 바뀌었고 옮긴 경계가 있으면 경계를 비운다(비웠는지 함께). */
function patchOptions(s: State, patch: Partial<Options>): State {
  const options = { ...s.options, ...patch };
  const o = s.options;
  const moved = o.rowCuts.length > 0 || o.dateCuts.length > 0;
  const changed = CUT_KEYS.some((k) => k in patch && JSON.stringify(options[k]) !== JSON.stringify(o[k]));
  if (!moved || !changed || 'rowCuts' in patch || 'dateCuts' in patch) return { ...s, options, cutsCleared: false };
  return { ...s, options: { ...options, rowCuts: [], dateCuts: [] }, cutsCleared: true };
}

/** 꺼진 조합으로는 가지 않는다(대상을 바꿔 지금 형식이 꺼지면 첫 켜진 형식으로, 시트 고르기는 그 대상의 시트로 — 목록을 아직 모르면 모두). 형식만 바꾸면 대상은 그대로. 바뀐 것이 없으면 같은 상태. */
export function reduce(s: State, a: Action, caps: OptionsOut): State {
  switch (a.type) {
    case 'step':
      if (a.step === s.step || (a.step !== 1 && !isOn(caps, s.target, s.format))) return s;
      return { ...s, step: a.step };
    case 'target': {
      if (a.target === s.target) return s;
      const format = isOn(caps, a.target, s.format) ? s.format : firstOn(caps, a.target);
      if (!format) return s;
      return { ...s, target: a.target, format, options: withSheets(s, fitSheets(s.options.sheets, s.sheetNames[a.target])) };
    }
    case 'format':
      return a.format === s.format || !isOn(caps, s.target, a.format) ? s : { ...s, format: a.format };
    case 'options':
      return patchOptions(s, a.patch);
    case 'sheetNames': {
      if (sameList(s.sheetNames[a.target], a.names)) return s;
      const sheetNames = { ...s.sheetNames, [a.target]: a.names };
      return { ...s, sheetNames, options: a.target === s.target ? withSheets(s, fitSheets(s.options.sheets, a.names)) : s.options };
    }
  }
}
