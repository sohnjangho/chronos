import { api, failure, requestHeaders } from '../api';

export type Cadence = 'monthly' | 'quarterly';
export type BlockKind = 'prose' | 'kpi' | 'table' | 'chart' | 'manual';
/** 연결 자료 id — 목록 · 이름표는 서버 등록부(`./bindings`). 등록부가 모르는 값도 그대로 싣는다. */
export type DataBinding = string;
export type Width = 'full' | 'half';

export interface TemplateSection {
  id: string;
  heading: string;
  block_kind: BlockKind;
  data_binding: DataBinding;
  table_columns: string[];
  section_prompt: string;
  width?: Width;
}

export interface StyleMemory {
  tone: string;
  date_format: string;
  number_precision: number;
  header_note: string;
  learned_rules: string[];
}

export interface ReportTemplateItem {
  id: number | null;
  builtin_key: string | null;
  schedule_id: number | NoneToUndefined;
  project_name: string | null;
  cadence: Cadence;
  name: string;
  is_default: boolean;
  is_builtin: boolean;
  source_file_id: number | null;
  source_file_name: string | null;
  sections: TemplateSection[];
  style: StyleMemory;
  created_by: string;
  updated_at: string | null;
}

type NoneToUndefined = number | null;

export interface TemplateListOut {
  current_project: ReportTemplateItem[];
  other_projects: ReportTemplateItem[];
  builtins: ReportTemplateItem[];
}

export interface TemplateLearnOut {
  suggested_name: string;
  suggested_cadence: Cadence;
  source_file_id: number;
  source_file_name: string;
  analysis_summary: string;
  sections: TemplateSection[];
  style: StyleMemory;
  saved_template: ReportTemplateItem | null;
  /** 아래 셋은 옛 서버 응답 · 옛 카드에는 없다. */
  notes?: string[];
  outline?: LearnOutlineItem[];
  coverage?: LearnCoverage | null;
}

/** 원본의 제목 후보 한 줄(양식 항목이 된 것 · 싣지 않은 것) — 원본 차례. */
export interface LearnOutlineItem {
  order: number;
  level: number;
  heading: string;
  status: 'bound' | 'manual' | 'dropped';
  data_binding: DataBinding | null;
  section_id: string | null;
  table_columns: string[];
  reason: string;
  decided_by: 'rule' | 'agent';
  mark: 'heading' | 'list' | 'toc' | 'cover';
}

export interface LearnCoverage {
  source: 'docx' | 'text' | 'image' | 'builtin';
  headings_total: number;
  captured: number;
  bound: number;
  manual: number;
  dropped: number;
  tables_total: number;
  tables_with_columns: number;
  order_kept: boolean;
  llm: 'used' | 'skipped' | 'failed';
}

/** 새 연결 자료의 표(한 블록에 여러 개). 칸 글의 「\n」 뒤는 작은 글(둘째 줄). */
export interface ReportTable {
  caption: string;
  columns: string[];
  /** 표 머리 묶음 — 없으면 빈 목록. */
  groups: { label: string; span: number }[];
  rows: string[][];
  /** 잘린 줄 수 → 「외 n개」. */
  more: number;
  /** 표 아래 한 줄. rows 가 비면 표 대신 이 글. */
  note: string;
  /** 줄마다 첫 칸의 주소("" = 없음). http(s) 만 링크가 된다. */
  row_links: string[];
}

export interface ReportBlock {
  id: string;
  heading: string;
  block_kind: BlockKind;
  data_binding: DataBinding;
  text: string;
  /** 서술을 AI 에게 받지 못해 코드가 만든 문안으로 채웠다(화면에만 알린다). */
  auto_text?: boolean;
  metrics: { label: string; value: string; sub?: string }[];
  table: { columns: string[]; rows: (string | number | null)[][] } | null;
  chart: {
    kind: 's_curve' | 'spi_trend';
    unit?: string;
    points: Record<string, string | number | null>[];
  } | null;
  /** 아래 셋은 옛 보고서에는 없다. */
  width?: Width;
  lead?: string;
  tables?: ReportTable[];
  /** 만들개가 자료를 읽지 못한 블록(서버가 참일 때만 싣는다 — 옛 블록에는 없다). */
  failed?: boolean;
}

export interface ReportSummary {
  id: number;
  schedule_id: number;
  template_id: number | null;
  template_name: string;
  cadence: Cadence;
  period_label: string;
  /** 보고 기간(ISO) — 옛 보고서 · 옛 서버 응답에는 없다. */
  period_start?: string | null;
  period_end?: string | null;
  title: string;
  data_date: string;
  schedule_version: number;
  status: string;
  created_by: string;
  updated_at: string;
}

export interface ReportDetail extends ReportSummary {
  blocks: ReportBlock[];
  style: StyleMemory;
}

export const listTemplates = (scheduleId: number, cadence?: Cadence) => {
  const qs = cadence ? `schedule_id=${scheduleId}&cadence=${cadence}` : `schedule_id=${scheduleId}`;
  return api<TemplateListOut>(`/api/reports/templates?${qs}`);
};

export async function uploadTemplateFile(file: File): Promise<{ file_id: number; name: string }> {
  const fd = new FormData();
  fd.append('files', file);
  const { headers, token } = requestHeaders({ method: 'POST', body: fd }, true);
  const res = await fetch('/api/files', { method: 'POST', body: fd, headers });
  if (!res.ok) throw await failure(res, token);
  const data = (await res.json()) as { items: { file_id: number; name: string; status: string; reason: string | null }[] };
  const item = data.items[0];
  if (!item) throw new Error('파일 업로드 응답이 비어 있습니다.');
  return { file_id: item.file_id, name: item.name };
}

export const learnTemplate = (body: { file_id: number; schedule_id: number; cadence?: Cadence; name?: string }) =>
  api<TemplateLearnOut>('/api/reports/templates/learn', { method: 'POST', body: JSON.stringify(body) });

export const createTemplate = (body: {
  schedule_id: number;
  cadence: Cadence;
  name: string;
  is_default: boolean;
  source_file_id: number | null;
  source_file_name: string | null;
  sections: TemplateSection[];
  style: StyleMemory;
}) => api<ReportTemplateItem>('/api/reports/templates', { method: 'POST', body: JSON.stringify(body) });

export const updateTemplate = (
  templateId: number,
  body: Partial<{ name: string; cadence: Cadence; is_default: boolean; sections: TemplateSection[]; style: StyleMemory }>,
) => api<ReportTemplateItem>(`/api/reports/templates/${templateId}`, { method: 'PATCH', body: JSON.stringify(body) });

export const adoptTemplate = (templateId: number, body: { schedule_id: number; is_default: boolean; name?: string }) =>
  api<ReportTemplateItem>(`/api/reports/templates/${templateId}/adopt`, { method: 'POST', body: JSON.stringify(body) });

export const deleteTemplate = (templateId: number) =>
  api<void>(`/api/reports/templates/${templateId}`, { method: 'DELETE' });

export const listReports = (scheduleId: number, cadence?: Cadence) =>
  api<{ items: ReportSummary[] }>(`/api/schedules/${scheduleId}/reports${cadence ? `?cadence=${cadence}` : ''}`);

export const getReport = (scheduleId: number, reportId: number) =>
  api<ReportDetail>(`/api/schedules/${scheduleId}/reports/${reportId}`);

export const generateReport = (
  scheduleId: number,
  body: { cadence: Cadence; template_id?: number | null; use_builtin?: boolean; period_label?: string; title?: string; extra_note?: string; period_start?: string; period_end?: string },
) => api<ReportDetail>(`/api/schedules/${scheduleId}/reports`, { method: 'POST', body: JSON.stringify(body) });

export const updateReport = (
  scheduleId: number,
  reportId: number,
  body: Partial<{ title: string; period_label: string; status: 'draft' | 'final'; blocks: ReportBlock[] }>,
) => api<ReportDetail>(`/api/schedules/${scheduleId}/reports/${reportId}`, { method: 'PATCH', body: JSON.stringify(body) });

export const regenerateReport = (
  scheduleId: number,
  reportId: number,
  body: { template_id?: number | null; use_builtin?: boolean; extra_note?: string },
) => api<ReportDetail>(`/api/schedules/${scheduleId}/reports/${reportId}/regenerate`, { method: 'POST', body: JSON.stringify(body) });

export const reviseReportBlock = (
  scheduleId: number,
  reportId: number,
  body: { block_id: string; instruction: string; remember_rule: boolean },
) => api<ReportDetail>(`/api/schedules/${scheduleId}/reports/${reportId}/revise`, { method: 'POST', body: JSON.stringify(body) });

export const deleteReport = (scheduleId: number, reportId: number) =>
  api<void>(`/api/schedules/${scheduleId}/reports/${reportId}`, { method: 'DELETE' });

export async function exportReportFile(scheduleId: number, reportId: number, format: 'html' | 'docx', filenameBase: string): Promise<void> {
  const { headers, token } = requestHeaders({ method: 'GET' }, true);
  const res = await fetch(`/api/schedules/${scheduleId}/reports/${reportId}/export?format=${format}`, { headers });
  if (!res.ok) throw await failure(res, token);

  if (format === 'html') {
    const html = await res.text();
    const win = window.open('', '_blank');
    if (win) {
      win.document.open();
      win.document.write(html);
      win.document.close();
      win.focus();
      win.print();
      return;
    }
    const blob = new Blob([html], { type: 'text/html;charset=utf-8' });
    const url = URL.createObjectURL(blob);
    const a = document.createElement('a');
    a.href = url;
    a.download = `${filenameBase}.html`;
    a.click();
    URL.revokeObjectURL(url);
    return;
  }

  const blob = await res.blob();
  const url = URL.createObjectURL(blob);
  const a = document.createElement('a');
  a.href = url;
  a.download = `${filenameBase}.docx`;
  a.click();
  URL.revokeObjectURL(url);
}
