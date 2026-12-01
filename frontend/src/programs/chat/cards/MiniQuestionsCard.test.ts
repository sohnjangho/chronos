// 질문 카드의 답 글은 서버가 글자 그대로 읽는 꼴과 같아야 한다 — 머리 줄(backend/app/agent/must_ask.py 의 CARD_HEAD — 승인 건의
// 「요청」 칸이 이 글을 건너뛰고(gates.py 의 CARD_ANSWER), 주 근무일 답 읽기가 이 글로 시작하는 메시지만 본다), 「- 질문: 답」 줄
// (must_ask.week_answer 가 `- {질문}: ` 로 찾는다), 고르지 않은 질문의 「답하지 않음」 줄(WeekReply.unread 가 이 글로 알아본다).
// 그 파일들을 글로 읽어 맞춘다(shared/draftReview.test.ts 와 같은 방식). Docker 의 frontend 컨테이너에는 backend 폴더가 없다 — 그때는
// 건너뛴다(파일이 있는데 찾는 글이 없으면 실패한다).
import { expect, test } from 'vitest';
import { answerText } from './MiniQuestionsCard';

interface Fs {
  existsSync(p: string): boolean;
  readFileSync(p: string, e: 'utf8'): string;
}
const fs = (await import(/* @vite-ignore */ ['node', 'fs'].join(':'))) as Fs;
const BACKEND = `${decodeURIComponent(import.meta.url.replace(/^file:\/\//, '')).split('/frontend/src/')[0]}/backend/app`;
const MUST_ASK = `${BACKEND}/agent/must_ask.py`;
const GATES = `${BACKEND}/agent/gates.py`;
const IMPORT = `${BACKEND}/tools/generate/import_schedule.py`;

const constant = (path: string, name: string) => {
  const found = new RegExp(`^${name} = "([^"]+)"`, 'm').exec(fs.readFileSync(path, 'utf8'))?.[1];
  expect(found, `${path} 의 ${name}`).toBeDefined();
  return found as string;
};

type Questions = Parameters<typeof answerText>[0];
const free = (id: string, question: string) => ({ id, question, why: '', options: [], allowFree: true, assumption: '없음', prefill: '' });
const week = (id: string, question: string) => ({
  id,
  question,
  why: '',
  options: [5, 6, 7].map((n) => ({ value: String(n), label: `주 ${n}일`, recommended: n === 6 })),
  allowFree: false,
  assumption: '분야 기본 주 6일',
  prefill: '',
});

test.skipIf(!fs.existsSync(MUST_ASK))('the card answer text has the head line, 「- 질문: 답」 lines and 「답하지 않음」 the server reads', () => {
  const head = constant(MUST_ASK, 'CARD_HEAD');
  const weekQuestion = constant(MUST_ASK, 'WEEK_QUESTION');
  const backend = fs.readFileSync(MUST_ASK, 'utf8');
  expect(backend).toContain('line = f"- {question}: "');
  expect(backend).toContain('startswith("답하지 않음")');
  expect(fs.readFileSync(GATES, 'utf8')).toContain('CARD_ANSWER = re.compile(re.escape(must_ask.CARD_HEAD)');

  const questions = [free('must_activities', '꼭 들어가야 하는 작업이 있나요?'), week('must_week_days', weekQuestion)] as Questions;
  const picked = answerText(questions, { must_activities: { kind: 'free', text: '문화재 조사' }, must_week_days: { kind: 'option', value: '6' } }).split('\n');
  expect(picked[0]).toBe(head);
  expect(picked).toContain('- 꼭 들어가야 하는 작업이 있나요?: 문화재 조사');
  expect(picked).toContain(`- ${weekQuestion}: 주 6일`);

  const skipped = answerText(questions, {}).split('\n');
  expect(skipped[0]).toBe(head);
  expect(skipped.find((x) => x.startsWith(`- ${weekQuestion}: `))?.slice(`- ${weekQuestion}: `.length)).toMatch(/^답하지 않음/);
  expect('5층 사무동 일정 만들어 줘'.startsWith(head)).toBe(false);

  // 가져오기의 주 근무일 질문(파일 이름이 든 글)도 같은 꼴이다.
  const importQuestion = constant(IMPORT, 'WEEK_QUESTION').replace('{}', '공정표.xlsx');
  const imported = answerText([week('import_week_3', importQuestion)] as Questions, { import_week_3: { kind: 'option', value: '5' } });
  expect(imported.split('\n')).toEqual([head, `- ${importQuestion}: 주 5일`]);
});
