import { useCallback, useEffect, useRef, useState } from 'react';
import { ApiError } from '../../shared/api';
import { reviewApi, type Edits, type Review } from './reviewApi';

export const CLOSED = '이미 저장을 요청한 초안입니다.';
const EMPTY: Edits = { removed: [], start_pins: {}, finish_pins: {} };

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
  reload(): void;
}

/**
 * 초안 하나의 검토 화면. 고칠 때마다 서버의 지금 고침(edits)에 그 한 칸만 바꿔 PUT 하고, 돌아온 계산으로 다시 그린다
 * (날짜는 늘 서버가 계산한다). 보내는 동안(busy)에는 다른 고침을 받지 않는다.
 * 409(이미 저장을 요청함)면 다시 읽어 읽기 전용으로, 422 면 그 글을 error 에 두고 화면은 서버의 마지막 상태 그대로.
 */
export function useReview(draftId: number): ReviewState {
  const [data, setData] = useState<Review | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const live = useRef(draftId);
  const dataRef = useRef<Review | null>(null);
  dataRef.current = data;
  const busyRef = useRef(false);

  const reload = useCallback(async () => {
    try {
      const view = await reviewApi.get(draftId);
      if (live.current === draftId) setData(view);
    } catch (e) {
      if (live.current === draftId) setError(messageOf(e));
    }
  }, [draftId]);

  useEffect(() => {
    live.current = draftId;
    setData(null);
    setError(null);
    void reload();
  }, [draftId, reload]);

  const send = useCallback(
    async (make: (edits: Edits) => Edits) => {
      const current = dataRef.current;
      if (!current || current.status !== 'open' || busyRef.current) return;
      busyRef.current = true;
      setBusy(true);
      try {
        const view = await reviewApi.put(draftId, make(current.edits));
        if (live.current !== draftId) return;
        setData(view);
        setError(null);
      } catch (e) {
        if (live.current !== draftId) return;
        if (e instanceof ApiError && e.status === 409) {
          setError(CLOSED);
          await reload();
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
  const reloadNow = useCallback(() => void reload(), [reload]);

  return { data, error, busy, toggle, pin, reset, reload: reloadNow };
}
