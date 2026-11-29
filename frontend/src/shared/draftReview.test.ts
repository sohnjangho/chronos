// 저장 단추 글은 서버 문(backend/app/agent/gates.py 의 SAVE_BUTTON)이 알아보는 글과 같아야 한다 — 그 파일을 글로 읽어 맞춘다.
// vite 는 frontend 밖 파일을 import 하지 못하고 이 저장소에는 node 형 정의가 없어, node 의 fs 를 이름으로 불러 꼴을 적어 둔다.
// Docker 의 frontend 컨테이너에는 backend 폴더가 없다 — 그때는 건너뛴다.
import { expect, test } from 'vitest';
import { fitText, saveText } from './draftReview';

interface Fs {
  existsSync(p: string): boolean;
  readFileSync(p: string, e: 'utf8'): string;
}
const fs = (await import(/* @vite-ignore */ ['node', 'fs'].join(':'))) as Fs;
// new URL(…, import.meta.url) 은 vite 가 /@fs/ 경로로 바꾸므로 글로 자른다.
const AGENT = `${decodeURIComponent(import.meta.url.replace(/^file:\/\//, '')).split('/frontend/src/')[0]}/backend/app/agent`;
const GATES = `${AGENT}/gates.py`;
const SYSTEM = `${AGENT}/prompts/system.md`;

test.skipIf(!fs.existsSync(GATES))('the save text is exactly what the server gate recognises, with the draft id', () => {
  const source = /SAVE_BUTTON = re\.compile\(r"([^"]+)"\)/.exec(fs.readFileSync(GATES, 'utf8'))?.[1];
  expect(source).toBeDefined();
  expect(new RegExp(`^(?:${source})$`).exec(saveText(12))?.[1]).toBe('12');
  expect(saveText(12)).toBe('초안(#12)을 이대로 저장 요청해 줘.');
});

// [에이전트에게 맞춰 달라고 하기] 글은 지시문(system.md)이 에이전트에게 알려 준 글과 같아야 한다(거기서는 초안 번호가 n).
test.skipIf(!fs.existsSync(SYSTEM))('the fit text is exactly the sentence the system prompt tells the agent about', () => {
  expect(fitText(12)).toBe('초안(#12)의 지킬 수 없는 날짜와 남은 위반을 맞춰 줘.');
  expect(fs.readFileSync(SYSTEM, 'utf8')).toContain(`\`${fitText(12).replace('12', 'n')}\``);
});
