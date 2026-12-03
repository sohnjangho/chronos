import { beforeAll, expect, test } from 'vitest';
import { registerPrograms } from '../programs';
import { programs } from './registry';

// 발표 페이지가 글로 부르는 이름(일반 일정 용어 계획) — 바뀌는 것은 계획이 적은 것뿐이고 나머지는 바이트 그대로다.
beforeAll(() => registerPrograms());

test('program names the presentation page clicks stay as they are, and the progress window is 「진도율」', () => {
  const names = programs('admin').map((p) => p.name);
  for (const n of ['지연 기록', '비교판', '승인함', '간트차트', '워크플로우', '보고서', '에이전트 대화', '진도율']) expect(names).toContain(n);
  expect(names).not.toContain('공정률');
  expect(programs('admin').find((p) => p.id === 'progress')?.aliases).toEqual(['공정률']); // 옛 이름은 찾기 별칭으로만
});

const SOURCE: Array<[string, string[]]> = [
  ['programs/compare/Toolbar.tsx', ['이 안을 반영 (승인함으로)']],
  ['programs/approvals/DecisionBox.tsx', ['승인하고 반영']],
  ['programs/chat/cards/ScenarioCard.tsx', ['비교판에서 보기']],
  ['programs/chat/cards/ShortenCard.tsx', ['지연 반영안']],
  ['programs/chat/ThreadList.tsx', ['</span> 새 대화']],
  ['programs/progress/ProgressTab.tsx', ['내보내기…']],
  ['programs/contacts/Composer.tsx', ['[보내기]']],
  ['shared/milestones/format.ts', ['모두 펼치기']],
  ['os/Login.tsx', ['아이디', '비밀번호', '들어가기']],
  // 발표 세션 추가(12-03): 초안 검토 창 · 가져오기 카드 · 대화 파일 붙이기
  ['programs/draft-review/index.ts', ["name: '초안 검토'"]],
  ['programs/draft-review/ProposalStrip.tsx', ["{open ? '접기' : '펼치기'}",
    '선후 관계 제안 ${p.relations.length}개(켜짐 ${relationsOn}) · 빠진 작업 제안 ${p.activities.length}개(켜짐 ${activitiesOn})']],
  ['programs/chat/cards/ScheduleFileCard.tsx', ['>\n            일정 초안으로 가져오기\n          </Button>']],
  ['programs/chat/cards/ResultCard.tsx', ['>초안 검토</Button>', '>\n        초안 검토\n      </Button>']],
  ['programs/chat/AttachButton.tsx', ['className="ch-attach-btn"\n        aria-label="파일 붙이기"', 'aria-label="파일 선택"']],
  ['programs/chat/FileChips.tsx', ['aria-label="붙인 파일"']],
];

const RAW = import.meta.glob<string>(
  ['../programs/compare/Toolbar.tsx', '../programs/approvals/DecisionBox.tsx', '../programs/chat/cards/ScenarioCard.tsx', '../programs/chat/cards/ShortenCard.tsx',
    '../programs/chat/ThreadList.tsx', '../programs/progress/ProgressTab.tsx', '../programs/contacts/Composer.tsx', '../shared/milestones/format.ts', './Login.tsx',
    '../programs/draft-review/index.ts', '../programs/draft-review/ProposalStrip.tsx', '../programs/chat/cards/ScheduleFileCard.tsx',
    '../programs/chat/cards/ResultCard.tsx', '../programs/chat/AttachButton.tsx', '../programs/chat/FileChips.tsx'],
  { query: '?raw', import: 'default', eager: true },
);

test.each(SOURCE)('%s still carries the presentation page names', (file, words) => {
  const text = RAW[file.startsWith('os/') ? `./${file.slice(3)}` : `../${file}`]; // glob 열쇠는 이 파일 기준 상대 경로
  expect(text, file).toBeTypeOf('string');
  for (const w of words) expect(text, w).toContain(w);
});
