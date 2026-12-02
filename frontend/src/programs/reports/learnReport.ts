// 양식 학습 응답의 「원본 읽기 결과」(원본의 절마다 무엇이 됐는지)를 화면 글로 — 순수 함수. 수 · 글은 서버 값 그대로 쓴다.
import { bindingLabel } from '../../shared/reports/bindings';
import type { LearnCoverage, LearnOutlineItem, TemplateLearnOut } from '../../shared/reports/reportsApi';

export interface LearnInfo {
  summary: string;
  notes: string[];
  outline: LearnOutlineItem[];
  coverage: LearnCoverage | null;
  fileName: string | null;
}

/** 옛 서버 응답(새 칸 없음)은 빈 목록 · null 로 — 화면은 아무것도 그리지 않는다. */
export const learnInfoOf = (learned: TemplateLearnOut): LearnInfo => ({
  summary: learned.analysis_summary,
  notes: learned.notes ?? [],
  outline: learned.outline ?? [],
  coverage: learned.coverage ?? null,
  fileName: learned.source_file_name || null,
});

/** 'agent' = 에이전트가 초안과 다르게 정한 줄(preflight-rulings [T7]). */
export type OutlineFilter = 'all' | 'bound' | 'manual' | 'dropped' | 'agent';

/** 분류 단추와 찾기 글 — 제목 · 까닭 · 연결 자료 이름에서 찾는다. */
export const filterOutline = (items: LearnOutlineItem[], filter: OutlineFilter, query: string): LearnOutlineItem[] => {
  const q = query.trim().toLowerCase();
  return items.filter((it) => {
    if (filter === 'agent' ? it.decided_by !== 'agent' : filter !== 'all' && it.status !== filter) return false;
    if (!q) return true;
    return [it.heading, it.reason, bindingLabel(it.data_binding)].some((t) => t.toLowerCase().includes(q));
  });
};

export const BUILTIN_HEADLINE = '원본에서 제목을 찾지 못했습니다 — 기본 양식으로 초안을 만들었습니다';

/** 머리 한 문장. coverage 가 없으면(옛 응답) 빈 글. 수는 서버 값 그대로 — outline 을 다시 세지 않는다.
 *  싣지 않은 줄이 있으면 끝에 그 수(「원본 줄 n」 = 항목 + 싣지 않음이 어긋나 보이지 않게). */
export const headline = (c: LearnCoverage | null): string => {
  if (!c) return '';
  if (c.source === 'builtin') return BUILTIN_HEADLINE;
  let text = `원본의 절 ${c.headings_total}개 가운데 ${c.captured}개를 항목으로 — 자료와 이음 ${c.bound} · 직접 입력 ${c.manual}`;
  if (c.captured < c.headings_total) text += ` · 빠진 절 ${c.headings_total - c.captured}개`;
  if (!c.order_kept) text += ' · 순서가 원본과 다릅니다';
  if (c.dropped > 0) text += ` · 소제목·목록 등 ${c.dropped}줄은 싣지 않음`; // 「원본 줄 n」 단추와 이어지게
  return text;
};

export const STATUS: Record<LearnOutlineItem['status'], { glyph: string; text: string }> = {
  bound: { glyph: '●', text: '자료와 이음' },
  manual: { glyph: '○', text: '직접 입력' },
  dropped: { glyph: '×', text: '싣지 않음' },
};

// 판정(preflight-rulings [T7]): 계획의 글 대신 이 셋. 「시연용」이라는 말은 쓰지 않는다 — 후보가 없는 Word 도 skipped 다.
export const LLM_TEXT: Record<LearnCoverage['llm'], string> = {
  used: 'AI 분석 사용',
  skipped: 'AI 분석 없이 규칙으로',
  failed: 'AI 분석을 쓰지 못함 — 규칙으로만',
};
