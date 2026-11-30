// 인쇄용 PDF 의 쪽 틀(모든 대상이 쓴다): 종이 크기(box.w × box.h) · 여백 · 머리(제목·부제·범례·쪽 n/N) · 꼬리 · 초안 표시.
// 미리보기와 인쇄용 판이 같은 틀을 같은 props 로 그린다 — 크기는 화면 px(96dpi)이고 인쇄 때는 @page 가 같은 종이 크기다.
import type { ReactNode } from 'react';
import { PAGE_FOOT, PAGE_HEAD, type PageBox } from './paginate';

export interface PageMeta { title: string; sub: string; n: number; total: number; printedAt: string; legend?: ReactNode; draft?: boolean }

export const DRAFT_TEXT = '초안 · 저장 전';

/** 꼬리 글: 「ChronOS · 쪽 n / N · 출력 {일시}」. */
export const footText = (m: PageMeta) => `ChronOS · 쪽 ${m.n} / ${m.total} · 출력 ${m.printedAt}`;

/** 쪽 하나. headFoot 를 끄면 머리·꼬리 없이 본문이 안쪽 전체(box.innerH 는 이미 그만큼 크다). 초안이면 머리에 「초안 · 저장 전」과 옅은 바탕 글. */
export function PageFrame({ box, meta, mono, headFoot, children }: { box: PageBox; meta: PageMeta; mono: boolean; headFoot: boolean; children: ReactNode }) {
  return (
    <div className={`xp-page${mono ? ' is-mono' : ''}`} data-page={meta.n} style={{ width: box.w, height: box.h, padding: box.margin }}>
      {meta.draft && (
        <div className="xp-page-water" aria-hidden="true">
          {DRAFT_TEXT}
        </div>
      )}
      {headFoot && (
        <div className="xp-page-head" style={{ height: PAGE_HEAD }}>
          <div className="xp-page-h1">
            <b>{meta.title}</b>
            {meta.draft && <span className="xp-page-draft">{DRAFT_TEXT}</span>}
            <span className="xp-gap" />
            <span className="xp-page-no">{`${meta.n} / ${meta.total}쪽`}</span>
          </div>
          <div className="xp-page-h2">
            <span className="xp-page-sub">{meta.sub}</span>
            <span className="xp-gap" />
            {meta.legend}
          </div>
        </div>
      )}
      <div className="xp-page-body" style={{ width: box.innerW, height: box.innerH }}>
        {children}
      </div>
      {headFoot && (
        <div className="xp-page-foot" style={{ height: PAGE_FOOT }}>
          {footText(meta)}
        </div>
      )}
    </div>
  );
}
