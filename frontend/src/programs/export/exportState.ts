// 내보내기 창의 상태: 단계(①②③) · 대상 · 형식 · 옵션. 켜짐/꺼짐은 서버가 준 것(OptionsOut)만 본다 — 꺼진 조합으로는 가지 않는다.
import { FORMATS, TARGETS, type ExportOpen, type Format, type Target } from '../../shared/export/open';
import type { OptionsOut } from './exportApi';

export interface Options {
  sheets: string[] | null; barUnit: 'day' | 'week' | 'month'; usePlan: boolean; fileName: string | null;      // 엑셀
  paper: 'A3' | 'A4'; landscape: boolean; marginMm: number; mono: boolean; headFoot: boolean;                 // PDF 공통
  range: { start: string; end: string } | null; fitWidth: boolean; expandAll: boolean; leftColumns: string[]; // 간트
  cpmMode: 'fit' | 'tile';
  append: boolean; changedOnly: boolean;                                                                      // 원본 양식
}

/** A3 · 가로 · 여백 10mm · 주 단위 · 덧붙임 켬 · 나머지 꺼짐/없음. */
export const DEFAULT_OPTIONS: Options = {
  sheets: null, barUnit: 'week', usePlan: false, fileName: null,
  paper: 'A3', landscape: true, marginMm: 10, mono: false, headFoot: false,
  range: null, fitWidth: false, expandAll: false, leftColumns: [],
  cpmMode: 'fit',
  append: true, changedOnly: false,
};

/** 엑셀 책의 시트(서버 book_gantt·book_more 와 같은 이름·차례). 엑셀을 내지 않는 대상은 없다. */
export const SHEETS: Partial<Record<Target, readonly string[]>> = {
  gantt: ['일정', '선후 관계', '요약'],
  table: ['일정', '선후 관계', '요약'],
  draft: ['일정', '선후 관계', '요약'],
  progress: ['공정률', '요약'],
  compare: ['달라진 작업', '요약'],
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

/** 그 대상에 있는 시트만 남긴다. 남는 것이 없거나 모두면 null(= 모두). */
function fitSheets(sheets: string[] | null, t: Target): string[] | null {
  if (sheets === null) return null;
  const all = SHEETS[t] ?? [];
  const kept = all.filter((x) => sheets.includes(x));
  return kept.length === 0 || kept.length === all.length ? null : kept;
}

export interface State { step: 1 | 2 | 3; target: Target; format: Format; options: Options; open: ExportOpen }

export type Action = { type: 'step'; step: 1 | 2 | 3 } | { type: 'target'; target: Target } | { type: 'format'; format: Format } | { type: 'options'; patch: Partial<Options> };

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
  return { step, target, format, options, open };
}

/** 꺼진 조합으로는 가지 않는다(대상을 바꿔 지금 형식이 꺼지면 첫 켜진 형식으로, 시트 고르기는 그 대상의 시트로). 형식만 바꾸면 대상은 그대로. 바뀐 것이 없으면 같은 상태. */
export function reduce(s: State, a: Action, caps: OptionsOut): State {
  switch (a.type) {
    case 'step':
      if (a.step === s.step || (a.step !== 1 && !isOn(caps, s.target, s.format))) return s;
      return { ...s, step: a.step };
    case 'target': {
      if (a.target === s.target) return s;
      const format = isOn(caps, a.target, s.format) ? s.format : firstOn(caps, a.target);
      if (!format) return s;
      const sheets = fitSheets(s.options.sheets, a.target);
      return { ...s, target: a.target, format, options: sheets === s.options.sheets ? s.options : { ...s.options, sheets } };
    }
    case 'format':
      return a.format === s.format || !isOn(caps, s.target, a.format) ? s : { ...s, format: a.format };
    case 'options':
      return { ...s, options: { ...s.options, ...a.patch } };
  }
}
