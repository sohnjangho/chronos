// 자료 미리 보기: 글은 Markdown 으로 그리고, 표 파일은 그대로 둔다.
import { cleanup, render, screen, within } from '@testing-library/react';
import { afterEach, beforeEach, expect, test } from 'vitest';
import Preview from './Preview';
import { mockPreview, SHEET, SPEC, stubLibrary } from './testKit';

beforeEach(() => stubLibrary());
afterEach(cleanup);

const show = async (text: string, extra: Record<string, unknown> = {}) => {
  mockPreview(() => ({ text, ...extra }));
  const view = render(<Preview file={SPEC} />);
  await screen.findByText((_, el) => el?.classList.contains('lib-preview-md') ?? false);
  return view;
};

test('Markdown 제목·목록·표를 요소로 그린다', async () => {
  const { container } = await show('# 공사 개요\n\n- 철근 1\n- 철근 2\n\n| 항목 | 값 |\n|---|---|\n| A | 1 |');
  expect(screen.getByText('공사 개요').tagName).toBe('STRONG');
  expect(container.querySelectorAll('ul > li')).toHaveLength(2);
  expect(within(screen.getByRole('table')).getAllByRole('columnheader')).toHaveLength(2);
  expect(container.textContent).not.toContain('# ');
  expect(container.textContent).not.toContain('|---');
});

test('<script>·<img> 글은 글자로만 보인다', async () => {
  const { container } = await show('<script>alert(1)</script> <img src=x onerror=alert(1)>');
  expect(container.querySelector('script')).toBeNull();
  expect(container.querySelector('img')).toBeNull();
  expect(container.textContent).toContain('<script>alert(1)</script>');
});

test('일반 글은 줄바꿈이 남는다', async () => {
  const { container } = await show('첫째 줄\n둘째 줄\n셋째 줄');
  expect(container.querySelectorAll('p br')).toHaveLength(2);
});

test('rule 줄 없는 표 줄은 표로 만들지 않는다', async () => {
  const { container } = await show('# 1. 개요\n| 항목 | 값 |\n(줄 3개)');
  expect(container.querySelector('table')).toBeNull();
  expect(container.textContent).toContain('| 항목 | 값 |');
});

test('잘린 글 안내가 보인다', async () => {
  await show('본문', { truncated: true });
  expect(screen.getByText('일부만 미리 보입니다.')).toBeVisible();
});

test('표 파일은 기존 <pre> 그대로', async () => {
  mockPreview(() => ({ kind: 'sheet', text: '# 가,나\n| 1 | 2 |' }));
  const { container } = render(<Preview file={SHEET} />);
  await screen.findByText(/# 가,나/);
  expect(container.querySelector('pre.lib-preview-text')).not.toBeNull();
  expect(container.querySelector('.ch-md')).toBeNull();
});
