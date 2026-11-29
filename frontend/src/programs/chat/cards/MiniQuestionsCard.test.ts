// 질문 카드의 답 글은 서버(backend/app/agent/gates.py 의 CARD_ANSWER)가 「요청이 아닌 글」로 알아보는 글과 같아야 한다 —
// 승인 건의 「요청」 칸이 이 글을 건너뛴다. 그 파일을 글로 읽어 맞춘다(shared/draftReview.test.ts 와 같은 방식).
// Docker 의 frontend 컨테이너에는 backend 폴더가 없다 — 그때는 건너뛴다.
import { expect, test } from 'vitest';
import { answerText } from './MiniQuestionsCard';

interface Fs {
  existsSync(p: string): boolean;
  readFileSync(p: string, e: 'utf8'): string;
}
const fs = (await import(/* @vite-ignore */ ['node', 'fs'].join(':'))) as Fs;
const GATES = `${decodeURIComponent(import.meta.url.replace(/^file:\/\//, '')).split('/frontend/src/')[0]}/backend/app/agent/gates.py`;

type Questions = Parameters<typeof answerText>[0];
const QUESTIONS = [
  { id: 'must_activities', question: '꼭 들어가야 하는 작업이 있나요?', why: '', options: [], allowFree: true, assumption: '없음', prefill: '' },
  { id: 'must_dates', question: '꼭 지켜야 하는 날짜가 있나요?', why: '', options: [], allowFree: true, assumption: '없음', prefill: '' },
] as Questions;

test.skipIf(!fs.existsSync(GATES))('the card answer text is what the server skips as not a request', () => {
  const source = /CARD_ANSWER = re\.compile\(r"([^"]+)"\)/.exec(fs.readFileSync(GATES, 'utf8'))?.[1];
  expect(source).toBeDefined();
  const card = new RegExp(`^(?:${source})`);
  expect(card.test(answerText(QUESTIONS, { must_activities: { kind: 'free', text: '문화재 조사' } }))).toBe(true);
  expect(card.test('5층 사무동 일정 만들어 줘')).toBe(false);
});
