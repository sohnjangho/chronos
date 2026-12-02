// 자료 미리 보기: 글은 Markdown 으로 그리고, 표 파일은 그대로 둔다.
import { cleanup, render, screen, within } from '@testing-library/react';
import { afterEach, beforeEach, expect, test } from 'vitest';
import Preview from './Preview';
import { file, mockPreview, SHEET, stubLibrary } from './testKit';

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

// 표 파일은 이제 <pre> 가 아니라 표로 그린다(시트 미리 보기 표 전환) — Markdown 으로는 여전히 그리지 않는다.
test('표 파일은 Markdown 이 아니라 표로', async () => {
  mockPreview(() => ({ kind: 'sheet', text: '# 가 | 나\n1 | 2' }));
  const { container } = render(<Preview file={SHEET} />);
  await screen.findByRole('table');
  expect(container.querySelector('.ch-md')).toBeNull();
  expect(container.querySelector('pre')).toBeNull();
  expect(screen.getByText('# 가')).toBeVisible();
});

const SAMPLE = [
  '공정표 (A현장)',
  '작성: 2026-05-01',
  'No | 세부 과제 | 작업명 | 기간(일) | 시작일 | 종료일 | 선행 No | 담당 | 비고',
  '1 | 1. 비임상 시험 | 과제 착수 | 0 | 2026-05-04 | 2026-05-04 | | 김 | 시작',
  '2 | 1. 비임상 시험 | <script>alert(1)</script> | 5',
].join('\n');

test('시트 줄은 한 표로: 머리 9칸·모자란 줄은 빈 칸으로 채움, 제목 줄은 표 앞 글', async () => {
  mockPreview(() => ({ kind: 'sheet', text: SAMPLE }));
  const { container } = render(<Preview file={SHEET} />);
  const table = await screen.findByRole('table');
  expect(container.querySelectorAll('table')).toHaveLength(1);
  expect(within(table).getAllByRole('columnheader')).toHaveLength(9);
  const rows = within(table).getAllByRole('row');
  expect(rows).toHaveLength(3);
  for (const r of rows) expect(r.children).toHaveLength(9);
  expect(rows[2].children[3].textContent).toBe('5');
  expect(rows[2].children[8].textContent).toBe('');
  const title = screen.getByText('공정표 (A현장)');
  expect(title.compareDocumentPosition(table) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy();
  expect(screen.getByText('작성: 2026-05-01')).toBeVisible();
  const region = screen.getByRole('region', { name: /표 미리 보기/ });
  expect(region).toHaveAttribute('tabindex', '0');
});

test('칸 안 <script> 는 글자로만', async () => {
  mockPreview(() => ({ kind: 'sheet', text: SAMPLE }));
  const { container } = render(<Preview file={SHEET} />);
  await screen.findByRole('table');
  expect(container.querySelector('script')).toBeNull();
  expect(container.textContent).toContain('<script>alert(1)</script>');
});

test('표 파일 20행 제한 안내', async () => {
  const rows = Array.from({ length: 25 }, (_, i) => `행${i + 1} | 값${i + 1}`).join('\n');
  mockPreview(() => ({ kind: 'sheet', text: rows }));
  render(<Preview file={SHEET} />);
  expect(await screen.findByText(/앞 20행만 미리 보입니다/)).toBeVisible();
  expect(screen.queryByText('행21')).toBeNull();
  expect(screen.getAllByRole('row')).toHaveLength(20);
});

test('한 칸 줄만 있으면 표 없음', async () => {
  mockPreview(() => ({ kind: 'sheet', text: '제목\n메모' }));
  render(<Preview file={SHEET} />);
  expect(await screen.findByText('제목')).toBeVisible();
  expect(screen.queryByRole('table')).toBeNull();
});

test('table(csv) 종류도 같은 길', async () => {
  mockPreview(() => ({ kind: 'table', text: 'a | b\n1 | 2' }));
  render(<Preview file={file({ name: 'x.csv', ext: 'csv', kind: 'table' })} />);
  expect(within(await screen.findByRole('table')).getAllByRole('columnheader')).toHaveLength(2);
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

test('칸 글은 너비 제한 안쪽 상자에 담긴다', async () => {
  mockPreview(() => ({ kind: 'sheet', text: '가 | 나\n' + '긴'.repeat(60) + ' | 2026-05-04' }));
  const { container } = render(<Preview file={SHEET} />);
  await screen.findByRole('table');
  expect(container.querySelectorAll('td > .lib-sheet-cell')).toHaveLength(2);
  expect(container.querySelectorAll('th > .lib-sheet-cell')).toHaveLength(2);
});

test('표가 시작된 뒤의 한 칸 줄은 같은 표의 구역 줄', async () => {
  const text = ['제목', 'No | 작업 | 기간', '1. 비임상 시험', 'a | b | 3', 'c | d | 4'].join('\n');
  mockPreview(() => ({ kind: 'sheet', text }));
  const { container } = render(<Preview file={SHEET} />);
  const table = await screen.findByRole('table');
  expect(container.querySelectorAll('table')).toHaveLength(1);
  expect(within(table).getAllByRole('columnheader')).toHaveLength(3);
  const section = within(table).getByText('1. 비임상 시험').closest('td')!;
  expect(section).toHaveAttribute('colspan', '3');
  expect(section.closest('tr')).toHaveClass('lib-sheet-section');
  expect(within(table).getAllByRole('row')).toHaveLength(4);
  expect(screen.getByText('제목').closest('table')).toBeNull();
});

test('안내문은 스크롤 상자 밖, 바로 아래', async () => {
  const rows = Array.from({ length: 25 }, (_, i) => `행${i + 1} | 값${i + 1}`).join('\n');
  mockPreview(() => ({ kind: 'sheet', text: rows, truncated: true }));
  render(<Preview file={SHEET} />);
  const note = await screen.findByText(/앞 20행만 미리 보입니다/);
  const scroll = document.querySelector('.lib-preview-sheet')!;
  expect(scroll.contains(note)).toBe(false);
  expect(scroll.nextElementSibling).toBe(note);
});
