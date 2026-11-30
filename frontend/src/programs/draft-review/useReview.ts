import { useCallback, useEffect, useRef, useState } from 'react';
import { useApprovals } from '../../os/approvals';
import { ApiError } from '../../shared/api';
import { reviewApi, type Edits, type Review } from './reviewApi';

export const CLOSED = '이미 저장을 요청한 초안입니다.';
const EMPTY: Edits = { removed: [], start_pins: {}, finish_pins: {}, relations_off: [], activities_on: [] };

/** list 에 ids 를 넣거나(add) 뺀다. 이미 있는 것은 다시 넣지 않는다 — 서버는 한 목록 안의 같은 id 를 받지 않는다(422). */
const picked = (list: string[], ids: string[], add: boolean) => (add ? [...list, ...ids.filter((i) => !list.includes(i))] : list.filter((i) => !ids.includes(i)));

const messageOf = (e: unknown) => (e instanceof ApiError ? e.message : '요청을 처리할 수 없습니다.');

export interface ReviewState {
  data: Review | null;
  error: string | null;
  busy: boolean;
  /** 작업 하나를 빼거나(넣어 있으면) 되돌린다(뺀 줄이면). */
  toggle(id: string): void;
  /** 시작·종료 칸에 날짜를 못 박는다(null 이면 푼다). */
  pin(id: string, side: 'start' | 'finish', date: string | null): void;
  /** 처음 초안으로(빈 고침). */
  reset(): void;
  /** 선후 관계 제안 하나를 켜거나 끈다(relations_off). */
  setRelation(id: string, on: boolean): void;
  /** 쓸 수 있는(usable) 선후 관계 제안을 모두(only 가 있으면 그 가운데서만) 켜거나 끈다 — 쓸 수 없는 것은 그대로. */
  setAllRelations(on: boolean, only?: string[]): void;
  /** 빠진 작업 제안 하나를 켜거나 끈다(activities_on). */
  setActivity(id: string, on: boolean): void;
  reload(): void;
}

/**
 * 초안 하나의 검토 화면. 고칠 때마다 서버의 지금 고침(edits)에 그 한 칸만 바꿔 PUT 하고, 돌아온 계산으로 다시 그린다
 * (날짜는 늘 서버가 계산한다). 보내는 동안(busy)에는 다른 고침을 받지 않는다.
 * 409(이미 저장을 요청함)면 다시 읽어 읽기 전용으로, 422 면 그 글을 error 에 두고 화면은 서버의 마지막 상태 그대로.
 * 고치지 않아도 다시 읽는 때: 승인 대기(waiting)인 동안 승인 건이 다시 읽힐 때(os/approvals 의 ticks — 30초마다·결정 직후.
 * 저장 전·저장된 초안은 읽지 않는다) · 같은 초안으로 창이 다시 열릴 때(opened — 창의 params 객체가 바뀜).
 */
export function useReview(draftId: number, opened?: unknown): ReviewState {
  const [data, setData] = useState<Review | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const live = useRef(draftId);
  const dataRef = useRef<Review | null>(null);
  dataRef.current = data;
  const busyRef = useRef(false);

  // 요청마다 순번. 가장 나중에 시작한 요청의 응답만 화면에 넣는다(늦게 온 옛 GET 이 새 PUT 결과를 덮지 않게).
  const seq = useRef(0);
  const latest = (n: number) => live.current === draftId && seq.current === n;

  /** 다시 읽기. 되면 오류 글을 지운다(409 문구는 send 가 다시 읽은 뒤 넣는다). */
  const reload = useCallback(async () => {
    const n = ++seq.current;
    try {
      const view = await reviewApi.get(draftId);
      if (!latest(n)) return;
      setData(view);
      setError(null);
    } catch (e) {
      if (latest(n)) setError(messageOf(e));
    }
  }, [draftId]);

  useEffect(() => {
    live.current = draftId;
    setData(null);
    setError(null);
    void reload();
  }, [draftId, reload]);

  // 승인·거부 뒤: 승인 대기 화면이 옛 상태로 남지 않게
  const ticks = useApprovals((s) => s.ticks);
  const seenTicks = useRef(ticks);
  useEffect(() => {
    if (seenTicks.current === ticks) return;
    seenTicks.current = ticks;
    if (dataRef.current?.status === 'waiting') void reload();
  }, [ticks, reload]);

  // 같은 초안으로 다시 열림(카드의 [초안 검토]를 또 누름). 다른 초안으로 바뀔 때는 위의 처음 읽기가 읽는다.
  // 고침을 보내는 중이면 읽지 않는다 — 돌아올 PUT 결과가 가장 새것이다(먼저 온 GET 이 그것을 버리지 않게)
  const opening = useRef({ opened, draftId });
  useEffect(() => {
    const last = opening.current;
    opening.current = { opened, draftId };
    if (last.opened !== opened && last.draftId === draftId && !busyRef.current) void reload();
  }, [opened, draftId, reload]);

  const send = useCallback(
    async (make: (edits: Edits, view: Review) => Edits) => {
      const current = dataRef.current;
      if (!current || current.status !== 'open' || busyRef.current) return;
      busyRef.current = true;
      setBusy(true);
      const n = ++seq.current;
      try {
        const view = await reviewApi.put(draftId, make(current.edits, current));
        if (!latest(n)) return;
        setData(view);
        setError(null);
      } catch (e) {
        if (!latest(n)) return;
        if (e instanceof ApiError && e.status === 409) {
          await reload();
          if (live.current === draftId) setError(CLOSED);
        } else setError(messageOf(e));
      } finally {
        busyRef.current = false;
        setBusy(false);
      }
    },
    [draftId, reload],
  );

  const toggle = useCallback(
    (id: string) =>
      void send((e) => ({ ...e, removed: e.removed.includes(id) ? e.removed.filter((x) => x !== id) : [...e.removed, id] })),
    [send],
  );
  const pin = useCallback(
    (id: string, side: 'start' | 'finish', date: string | null) => {
      const key = side === 'start' ? 'start_pins' : 'finish_pins';
      void send((e) => ({ ...e, [key]: { ...e[key], [id]: date } }));
    },
    [send],
  );
  const reset = useCallback(() => void send(() => EMPTY), [send]);
  const setRelation = useCallback((id: string, on: boolean) => void send((e) => ({ ...e, relations_off: picked(e.relations_off, [id], !on) })), [send]);
  const setAllRelations = useCallback(
    (on: boolean, only?: string[]) =>
      void send((e, view) => {
        const usable = (view.proposals?.relations ?? []).filter((r) => r.usable && (!only || only.includes(r.id))).map((r) => r.id);
        return { ...e, relations_off: picked(e.relations_off, usable, !on) };
      }),
    [send],
  );
  const setActivity = useCallback((id: string, on: boolean) => void send((e) => ({ ...e, activities_on: picked(e.activities_on, [id], on) })), [send]);
  const reloadNow = useCallback(() => void reload(), [reload]);

  return { data, error, busy, toggle, pin, reset, setRelation, setAllRelations, setActivity, reload: reloadNow };
}
