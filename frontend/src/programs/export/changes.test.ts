import { describe, expect, it } from 'vitest';
import { groupsOf, matches, navigable, step } from './changes';
import type { OriginalPreview } from './exportApi';
import { originalPreview } from './testKit';

const preview = (o: Parameters<typeof originalPreview>[0] = {}) => originalPreview(o) as OriginalPreview;
const group = (p: OriginalPreview, g: string) => groupsOf(p).find((x) => x.group === g);

describe('「바뀌는 것」 판의 목록', () => {
  it('줄마다 한 항목으로 묶고 바뀌는 열 글자를 잇는다', () => {
    const changed = group(preview(), 'changed')!;
    // 바뀌는 칸 5개(7행 둘 · 8행 셋) → 줄 둘. 제목의 수는 서버가 센 것(counts)
    expect(changed.items.map((i) => [i.row, i.cols, i.label])).toEqual([
      [7, 'E·F', '작업 4'],
      [8, 'D·E·F', '터파기 및 잔토처리'],
    ]);
    expect(changed.title).toBe('날짜·기간 칸 5개');
    // 덧붙는 줄 · 찾지 못한 줄 · 그대로 두는 칸(수식·나눌 수 없음) · 알림
    expect(group(preview(), 'appended')!.items.map((i) => [i.row, i.label])).toEqual([[29, '지하 외벽 방수·되메우기'], [30, '철골 계단·캐노피']]);
    expect(group(preview(), 'missing')!.items.map((i) => [i.row, i.label])).toEqual([[6, '가설 전기 인입(한전)']]);
    expect(group(preview(), 'kept')!.items.map((i) => [i.row, i.cols])).toEqual([[9, 'E'], [10, 'F']]);
    expect(group(preview(), 'notes')!.items.map((i) => i.row)).toEqual([0]);
    // 빈 묶음은 없다
    expect(groupsOf(preview({ empty: true }))).toEqual([]);
    // 초안이면 맨 앞 알림(초안 띠의 글)은 알림 묶음에 다시 넣지 않는다 — 글이 아니라 대상으로 가른다
    const draft = preview({ notes: ['초안 · 저장 전 — 확정된 일정이 아닙니다', '숨긴 시트 1개는 미리보기에 보이지 않습니다'] });
    expect(groupsOf(draft, true).find((g) => g.group === 'notes')!.items.map((i) => i.label)).toEqual(['숨긴 시트 1개는 미리보기에 보이지 않습니다']);
    expect(groupsOf(draft).find((g) => g.group === 'notes')!.items).toHaveLength(2);
  });

  it('찾기는 줄 번호와 작업 이름을 본다', () => {
    const [a, b] = group(preview(), 'changed')!.items;
    expect(matches(b, '8')).toBe(true);
    expect(matches(b, '8행')).toBe(true);
    expect(matches(a, '8')).toBe(false); // 줄 번호는 같은 수만(78행이 8 에 걸리지 않게)
    expect(matches(b, '잔토')).toBe(true);
    expect(matches(a, '잔토')).toBe(false);
    expect(matches(a, '  ')).toBe(true);
  });

  it('[다음]은 끝에서 처음으로 돈다', () => {
    const items = navigable(groupsOf(preview()));
    // 까닭: 검토(고침 1회차) — 판 차례로 돌면 37행 → 18행처럼 거꾸로 가서, 묶음을 넘어 행 번호 차례로 짚는다. 줄이 없는 항목(알림)은 짚지 않는다
    expect(items.map((i) => i.row)).toEqual([6, 7, 8, 9, 10, 29, 30]);
    expect(step(items, null, 1)).toBe(items[0].key);
    expect(step(items, null, -1)).toBe(items[6].key);
    expect(step(items, items[6].key, 1)).toBe(items[0].key);
    expect(step(items, items[0].key, -1)).toBe(items[6].key);
    expect(step(items, items[1].key, 1)).toBe(items[2].key);
    expect(step([], null, 1)).toBeNull();
  });

  it('격자 밖의 칸은 「표 밖」 항목이다', () => {
    const p = preview({ extraEdits: [{ row: 2500, col: 4, field: 'start', kind: 'change', old: 'a', new: 'b', activity_id: '99', name: '먼 작업', note: '' }] });
    const far = group(p, 'changed')!.items.find((i) => i.row === 2500)!;
    expect(far.outside).toBe(true);
    expect(group(p, 'changed')!.items.find((i) => i.row === 8)!.outside).toBe(false);
  });
});
