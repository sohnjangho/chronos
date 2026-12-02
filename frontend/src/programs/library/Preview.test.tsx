// 자료 미리 보기: 글은 Markdown 으로 그리고, 표 파일은 그대로 둔다.
import { cleanup, render, screen, within } from '@testing-library/react';
import { afterEach, beforeEach, expect, test } from 'vitest';
import Preview from './Preview';
import { file, mockPreview, SHEET, SPEC, stubLibrary } from './testKit';

const MD = file({ name: '회의록.md', ext: 'md', kind: 'text' });
const TXT = file({ name: '메모.txt', ext: 'txt', kind: 'text' });
const DOCX = file({ name: '보고.docx', ext: 'docx', kind: 'doc' });

beforeEach(() => stubLibrary());
afterEach(cleanup);

const show = async (text: string, extra: Record<string, unknown> = {}) => {
  mockPreview(() => ({ text, ...extra }));
  const view = render(<Preview file={MD} />);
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

const RAWTXT = '# 제목\n- 가\n1. 나\n| a | b |\n   들여씀   두칸  끝';

test('.txt 는 글자와 공백 그대로 <pre>', async () => {
  mockPreview(() => ({ text: RAWTXT }));
  const { container } = render(<Preview file={TXT} />);
  await screen.findByText(/# 제목/);
  const pre = container.querySelector('pre.lib-preview-text');
  expect(pre?.textContent).toBe(RAWTXT);
  expect(container.querySelector('.ch-md, ul, ol, table')).toBeNull();
});

test('.docx 글도 <pre> 그대로', async () => {
  mockPreview(() => ({ kind: 'doc', text: '# 개요\n본문' }));
  const { container } = render(<Preview file={DOCX} />);
  await screen.findByText(/# 개요/);
  expect(container.querySelector('pre.lib-preview-text')).not.toBeNull();
  expect(container.querySelector('.ch-md')).toBeNull();
});

test('.markdown 확장자와 이름 끝 .md 도 Markdown', async () => {
  mockPreview(() => ({ text: '- 가' }));
  const { container, rerender } = render(<Preview file={file({ name: 'a.markdown', ext: 'markdown', kind: 'text' })} />);
  await screen.findByText('가');
  expect(container.querySelector('ul')).not.toBeNull();
  rerender(<Preview file={file({ file_id: 9, name: '노트.MD', ext: '', kind: 'text' })} />);
  await screen.findByText('가');
  expect(container.querySelector('ul')).not.toBeNull();
});

test('빈 글은 안내 문구', async () => {
  mockPreview(() => ({ text: '  ' }));
  render(<Preview file={MD} />);
  expect(await screen.findByText('뽑아낸 글이 없습니다.')).toBeVisible();
});

test('링크·그림 문법은 글자로만', async () => {
  const { container } = await show('[글](javascript:alert(1)) ![그림](https://x.test/a.png)');
  expect(container.querySelector('a, img')).toBeNull();
  expect(container.textContent).toContain('[글](javascript:alert(1))');
});

test('제목 단계마다 다른 글자 크기 종류', async () => {
  const { container } = await show('# 가\n\n## 나\n\n### 다\n\n#### 라');
  const cls = [...container.querySelectorAll('.ch-md-h')].map((e) => e.className);
  expect(cls).toEqual(['ch-md-h ch-md-h1', 'ch-md-h ch-md-h2', 'ch-md-h ch-md-h3', 'ch-md-h ch-md-h3']);
});
