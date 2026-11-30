// 내보내기 창(programs/export)을 여는 인자. 여는 곳(간트·스케줄표·CPM·공정률·보고서·비교·초안 검토 도구줄, 대화 카드,
// 프로젝트 목록)이 같이 쓰므로 shared 에 있다. 창 params 는 글만 받으므로 목록은 JSON 글로 싣는다.
import { useWindows } from '../../os/windowStore';
import { validRef } from '../compare/compareApi';

export type Target = 'gantt' | 'table' | 'cpm' | 'progress' | 'report' | 'compare' | 'draft';
export type Format = 'xlsx' | 'pdf' | 'original' | 'docx';

/** 설계 2절 표의 차례. */
export const TARGETS: readonly Target[] = ['gantt', 'table', 'cpm', 'progress', 'report', 'compare', 'draft'];
export const FORMATS: readonly Format[] = ['xlsx', 'pdf', 'original', 'docx'];

export interface ExportOpen {
  scheduleId?: number; target?: Target; format?: Format;
  step?: 1;                                   // ① 부터 열기(프로젝트 목록)
  draft?: number; session?: number;           // 초안
  report?: number;                            // 보고서
  base?: string; other?: string;              // 비교의 두 안(ref)
  unit?: 'week' | 'month';                    // 공정률
  columns?: string[];                         // 스케줄표·간트 왼쪽 표의 보이는 칸
  groupBy?: 'wbs' | 'resource'; collapsed?: string[];   // 간트
  from?: string;                              // 「간트에서 엶」 표시
}

const NUM = /^[1-9]\d{0,9}$/;
const num = (v: string | undefined) => (v !== undefined && NUM.test(v) ? Number(v) : undefined);
const oneOf = <T extends string>(list: readonly T[], v: string | undefined) => (list as readonly string[]).includes(v ?? '') ? (v as T) : undefined;

/** JSON 글의 글 목록. 깨졌거나 글 목록이 아니면 undefined. */
function list(v: string | undefined): string[] | undefined {
  if (v === undefined) return undefined;
  try {
    const parsed: unknown = JSON.parse(v);
    return Array.isArray(parsed) && parsed.every((x) => typeof x === 'string') ? parsed : undefined;
  } catch {
    return undefined;
  }
}

/** 창 params(글). 일정은 다른 일정 창과 같은 열쇠 id. 없는 값은 싣지 않는다. */
export function exportParams(o: ExportOpen): Record<string, string> {
  const out: Record<string, string> = {};
  const put = (key: string, v: string | number | undefined) => {
    if (v !== undefined) out[key] = String(v);
  };
  put('id', o.scheduleId);
  put('target', o.target);
  put('format', o.format);
  put('step', o.step);
  put('draft', o.draft);
  put('session', o.session);
  put('report', o.report);
  put('base', o.base);
  put('other', o.other);
  put('unit', o.unit);
  if (o.columns) out.columns = JSON.stringify(o.columns);
  put('groupBy', o.groupBy);
  if (o.collapsed) out.collapsed = JSON.stringify(o.collapsed);
  put('from', o.from);
  return out;
}

/** exportParams 의 거꾸로. 모르는 값·깨진 값은 버린다(그 칸이 없는 것처럼). */
export function readExportParams(p?: Record<string, string>): ExportOpen {
  if (!p) return {};
  const all: ExportOpen = {
    scheduleId: num(p.id),
    target: oneOf(TARGETS, p.target),
    format: oneOf(FORMATS, p.format),
    step: p.step === '1' ? 1 : undefined,
    draft: num(p.draft),
    session: num(p.session),
    report: num(p.report),
    base: validRef(p.base) ?? undefined,
    other: validRef(p.other) ?? undefined,
    unit: oneOf(['week', 'month'] as const, p.unit),
    columns: list(p.columns),
    groupBy: oneOf(['wbs', 'resource'] as const, p.groupBy),
    collapsed: list(p.collapsed),
    from: p.from ? p.from : undefined,
  };
  return Object.fromEntries(Object.entries(all).filter(([, v]) => v !== undefined)) as ExportOpen;
}

/** 일정 미리 보기 중 [내보내기…] 가 꺼진 까닭(창은 저장된 일정을 읽어 화면과 파일이 갈린다). */
export const PREVIEW_NO_EXPORT = '미리 보기 중입니다 — 저장된 일정만 내보낼 수 있습니다';

/** 내보내기 창을 연다(이미 열려 있으면 앞으로 가져와 인자를 바꾼다). 창 id. */
export function openExport(o: ExportOpen): string {
  return useWindows.getState().open('export', exportParams(o));
}
