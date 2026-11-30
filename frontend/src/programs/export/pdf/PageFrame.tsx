// 인쇄용 PDF 의 쪽 틀(모든 대상이 쓴다): 종이 크기(box.w × box.h) · 여백 · 머리(제목·부제·범례·쪽 n/N) · 꼬리 · 초안 표시.
// 미리보기와 인쇄용 판이 같은 틀을 같은 props 로 그린다 — 크기는 화면 px(96dpi)이고 인쇄 때는 @page 가 같은 종이 크기다.
import type { ReactNode } from 'react';
import { PAGE_FOOT, PAGE_HEAD, type PageBox } from './paginate';

/** cont: 이어지는 쪽의 머리 한 줄(예 「2 골조 › 2.2 지상층 골조 부터」 · CPM 「이어지는 쪽: → 3쪽」). warn: 종이에도 남길 경고 한 줄(예 「작게 줄였습니다」). 둘 다 셋째 줄에 쓴다. */
export interface PageMeta { title: string; sub: string; n: number; total: number; printedAt: string; legend?: ReactNode; draft?: boolean; cont?: string; warn?: string }

export const DRAFT_TEXT = '초안 · 저장 전';
/** 머리 셋째 줄의 높이 — 셋째 줄을 쓰는 쪽 묶음은 box.innerH 를 이만큼 줄여 만든다(쪽 틀은 box 에서 머리 높이를 읽는다). */
export const HEAD_LINE = 16;

/** 머리 높이 = 종이 − 여백 − 안쪽 − 꼬리(머리·꼬리가 있을 때). PAGE_HEAD 보다 크면 셋째 줄이 있다. */
const headOf = (box: PageBox) => box.h - 2 * box.margin - box.innerH - PAGE_FOOT;

const pad = (n: number) => String(n).padStart(2, '0');
/** 출력 일시 「YYYY-MM-DD HH:mm」(이 컴퓨터의 시각). */
export const stampOf = (d: Date) => `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())} ${pad(d.getHours())}:${pad(d.getMinutes())}`;

/** 꼬리 글: 「ChronOS · 쪽 n / N · 출력 {일시}」. */
export const footText = (m: PageMeta) => `ChronOS · 쪽 ${m.n} / ${m.total} · 출력 ${m.printedAt}`;

/** 머리: 제목 · 쪽 n/N / 부제(· 범례) / 셋째 줄이 있으면 이어지는 묶음 길 · 범례(좁은 쪽에서도 부제가 잘리지 않게). */
function Head({ meta, height }: { meta: PageMeta; height: number }) {
  const third = height > PAGE_HEAD + 0.5;
  return (
    <div className="xp-page-head" style={{ height }}>
      <div className="xp-page-h1">
        <b>{meta.title}</b>
        {meta.draft && <span className="xp-page-draft">{DRAFT_TEXT}</span>}
        <span className="xp-gap" />
        <span className="xp-page-no">{`${meta.n} / ${meta.total}쪽`}</span>
      </div>
      <div className="xp-page-h2">
        <span className="xp-page-sub">{meta.sub}</span>
        <span className="xp-gap" />
        {!third && meta.legend}
      </div>
      {third && (
        <div className="xp-page-h3">
          {meta.cont && <span className="xp-page-cont">{meta.cont}</span>}
          {meta.warn && <span className="xp-page-warn">{meta.warn}</span>}
          <span className="xp-gap" />
          {meta.legend}
        </div>
      )}
    </div>
  );
}

/** 쪽 하나. headFoot 를 끄면 머리·꼬리 없이 본문이 안쪽 전체(box.innerH 는 이미 그만큼 크다). 초안이면 머리에 「초안 · 저장 전」과 옅은 바탕 글. */
export function PageFrame({ box, meta, mono, headFoot, children }: { box: PageBox; meta: PageMeta; mono: boolean; headFoot: boolean; children: ReactNode }) {
  return (
    <div className={`xp-page${mono ? ' is-mono' : ''}`} data-page={meta.n} style={{ width: box.w, height: box.h, padding: box.margin }}>
      {meta.draft && (
        <div className="xp-page-water" aria-hidden="true">
          {DRAFT_TEXT}
        </div>
      )}
      {headFoot && <Head meta={meta} height={headOf(box)} />}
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
