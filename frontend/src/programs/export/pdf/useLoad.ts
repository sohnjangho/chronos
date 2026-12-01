// ③ 미리보기가 읽는 자료(일정·초안 보기 자료 · 공정률 · 비교 · 보고서 본문): key 가 있을 때만 읽고, [인쇄] 전에 같은 길로 다시 읽어 견준다.
import { useCallback, useEffect, useState } from 'react';
import { ApiError } from '../../../shared/api';

export interface Loaded<T> {
  data: T | null; error: string | null;
  /** 같은 길로 다시 읽어 보인 자료와 견준다: 같으면 true. 다르면 새 자료로 바꿔 다시 그리게 하고 false(창을 연 뒤의 바뀜 — 보인 것만 나간다). 읽지 못하면 던진다. */
  recheck(): Promise<boolean>;
}

/** key 가 있을 때만 load 로 읽는다(key 가 바뀌면 다시). 못 읽으면 서버 글(서버 글이 없으면 fallback). */
export function useLoad<T>(key: string | null, load: () => Promise<T>, fallback = '자료를 읽지 못했습니다.'): Loaded<T> {
  const [st, setSt] = useState<{ key: string | null; data: T | null; error: string | null }>({ key: null, data: null, error: null });
  useEffect(() => {
    if (!key) return;
    let live = true;
    load()
      .then((data) => live && setSt({ key, data, error: null }))
      .catch((e: unknown) => live && setSt({ key, data: null, error: e instanceof ApiError ? e.message : fallback }));
    return () => {
      live = false;
    };
  }, [key]); // load 는 key 로 정해진다
  const recheck = useCallback(async () => {
    if (key === null || st.key !== key || st.data === null) return true; // 보인 자료가 없으면 견줄 것도 없다(단추가 꺼져 있다)
    const now = await load();
    if (JSON.stringify(now) === JSON.stringify(st.data)) return true;
    setSt((p) => (p.key === key ? { key, data: now, error: null } : p));
    return false;
  }, [key, st]); // load 는 key 로 정해진다
  return st.key === key ? { data: st.data, error: st.error, recheck } : { data: null, error: null, recheck };
}
