import { fireEvent, render, screen } from '@testing-library/react';
import { createElement } from 'react';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { json, stubFetch } from '../../../test-helpers';
import { pdfState } from '../testKit';
import { PageFrame } from './PageFrame';
import { pageBox } from './paginate';
import { PdfPreview, type PageSet } from './PdfPreview';
import exportCss from '../export.css?raw';
import { pageRule, PRINT_TIMEOUT_MS, printPages } from './print';

const box = pageBox('A3', true, 10, true);
const meta = (n: number, total: number) => ({ title: '5층 사무동 신축 — 간트', sub: '2027.03.01 ~ 2027.05.30', n, total, printedAt: '2027-07-16 09:00' });
const frame = (n: number, total: number, printedAt = '2027-07-16 09:00') => createElement(PageFrame, { box, meta: { ...meta(n, total), printedAt }, mono: false, headFoot: true, children: `쪽 본문 ${n}` });
const setOf = (total: number): PageSet => ({ total, box, render: (n, at) => frame(n, total, at) });

let printSpy: ReturnType<typeof vi.fn>;
beforeEach(() => {
  printSpy = vi.fn();
  vi.stubGlobal('print', printSpy);
  stubFetch({ 'POST /api/schedules/3/export/printed': () => new Response(null, { status: 204 }) });
});
afterEach(() => {
  window.dispatchEvent(new Event('afterprint'));
  vi.unstubAllGlobals();
});

describe('인쇄', () => {
  it('@page 는 용지·방향을 따른다', () => {
    expect(pageRule(pageBox('A3', true, 10, true))).toBe('@page { size: 420mm 297mm; margin: 0 }');
    expect(pageRule(pageBox('A4', false, 0, false))).toBe('@page { size: 210mm 297mm; margin: 0 }');
  });

  it('인쇄용 판의 쪽 수와 글은 미리보기와 같다', async () => {
    const seen: { count: number; first: string; rule: string }[] = [];
    printSpy.mockImplementation(() => {
      const board = document.getElementById('xp-print')!;
      seen.push({ count: board.querySelectorAll('.xp-page').length, first: board.querySelector('.xp-page')!.textContent!, rule: document.getElementById('xp-print-style')!.textContent! });
    });
    const { container } = render(createElement(PdfPreview, { set: setOf(3), state: pdfState(), src: { kind: 'schedule', id: 3 }, label: '간트', onBack: () => {} }));
    const shown = container.querySelector('.xp-pv-main .xp-page')!.textContent;
    fireEvent.click(screen.getByRole('button', { name: '인쇄…' }));
    expect(printSpy).toHaveBeenCalledTimes(1);
    expect(seen[0].count).toBe(3);
    expect(seen[0].first).toBe(shown);
    expect(seen[0].rule).toContain('@page { size: 420mm 297mm; margin: 0 }');
  });

  it('인쇄가 끝나면 판을 치운다', async () => {
    const done = printPages([frame(1, 2), frame(2, 2)], box);
    expect(printSpy).toHaveBeenCalledTimes(1);
    expect(document.querySelectorAll('#xp-print .xp-page')).toHaveLength(2);
    window.dispatchEvent(new Event('afterprint'));
    await done;
    expect(document.getElementById('xp-print')).toBeNull();
    expect(document.getElementById('xp-print-style')).toBeNull();
  });

  it('인쇄하는 동안은 밝은 테마로 그리고 끝나면 되돌린다', async () => {
    document.documentElement.setAttribute('data-theme', 'dark');
    let during: string | null = null;
    printSpy.mockImplementation(() => (during = document.documentElement.getAttribute('data-theme')));
    const done = printPages([frame(1, 1)], box);
    window.dispatchEvent(new Event('afterprint'));
    await done;
    expect(during).toBe('light');
    expect(document.documentElement.getAttribute('data-theme')).toBe('dark');
    document.documentElement.removeAttribute('data-theme');
  });

  it('인쇄 기록을 알리지 못해도 인쇄는 한다', async () => {
    stubFetch({ 'POST /api/schedules/3/export/printed': () => json(500, { code: 'x', message: '오류', detail: null }) });
    vi.stubGlobal('print', printSpy);
    render(createElement(PdfPreview, { set: setOf(2), state: pdfState(), src: { kind: 'schedule', id: 3 }, label: '간트', onBack: () => {} }));
    fireEvent.click(screen.getByRole('button', { name: '인쇄…' }));
    expect(printSpy).toHaveBeenCalledTimes(1);
  });

});

// 고침 1회차(검토 Important 1): 앱의 나머지를 숨기는 인쇄 규칙은 인쇄하는 동안만 문서에 있다
describe('인쇄 규칙의 수명', () => {
  const hiding = () => [...document.querySelectorAll('style')].filter((st) => st.textContent?.includes(':not(#xp-print)'));

  it('인쇄 전·뒤에는 숨김 규칙이 없고, 인쇄 중에만 있다(export.css 에는 인쇄 규칙이 없다)', async () => {
    expect(exportCss).not.toContain('@media print');
    expect(exportCss).not.toContain('xp-print');
    expect(hiding()).toHaveLength(0);
    let during = 0;
    printSpy.mockImplementation(() => (during = hiding().length));
    const done = printPages([frame(1, 1)], box);
    expect(during).toBe(1);
    window.dispatchEvent(new Event('afterprint'));
    await done;
    expect(hiding()).toHaveLength(0);
  });

  it('afterprint 가 오지 않아도 한도 뒤에 판·규칙을 치우고 테마를 되돌린다', async () => {
    vi.useFakeTimers();
    try {
      document.documentElement.setAttribute('data-theme', 'dark');
      const done = printPages([frame(1, 1)], box);
      expect(hiding()).toHaveLength(1);
      vi.advanceTimersByTime(PRINT_TIMEOUT_MS - 1);
      expect(document.getElementById('xp-print')).not.toBeNull();
      vi.advanceTimersByTime(1);
      await done;
      expect(document.getElementById('xp-print')).toBeNull();
      expect(hiding()).toHaveLength(0);
      expect(document.documentElement.getAttribute('data-theme')).toBe('dark');
    } finally {
      vi.useRealTimers();
      document.documentElement.removeAttribute('data-theme');
    }
  });
});
