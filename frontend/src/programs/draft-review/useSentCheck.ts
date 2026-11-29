import { useEffect, useState } from 'react';

/** 기다림: 다시 읽는 간격(ms) · 한도(ms) · 한도를 넘겼을 때의 안내 글. */
export interface Wait {
  every: number;
  limit: number;
  late: string;
}

/**
 * 대화로 단추 글(저장 요청 · 맞춰 달라고 하기)을 보낸 뒤: 서버의 값(value)이 보낼 때와 달라질 때까지 every 마다 다시 읽는다.
 * 달라지면 멈추고, limit 동안 그대로면 멈추고 안내 글(late)을 둔다(그 뒤에라도 값이 달라지면 지운다). 창이 닫히면 타이머를 지운다.
 * stop() 은 사용자가 그만 기다릴 때: 안내 글 없이 멈춘다.
 */
export function useSentCheck(value: unknown, reload: () => void, { every, limit, late }: Wait) {
  const [from, setFrom] = useState<{ value: unknown } | null>(null); // 보낼 때의 값(확인하는 중에만)
  const [notice, setNotice] = useState<string | null>(null);
  const checking = from !== null;
  const settled = from !== null && value !== from.value;
  useEffect(() => {
    if (settled) setFrom(null);
  }, [settled]);
  useEffect(() => setNotice(null), [value]); // 포기한 뒤에라도 값이 바뀌면 안내 글은 맞지 않는다
  useEffect(() => {
    if (!checking || settled) return;
    const again = setInterval(reload, every);
    const giveUp = setTimeout(() => {
      setFrom(null);
      setNotice(late);
    }, limit);
    return () => {
      clearInterval(again);
      clearTimeout(giveUp);
    };
  }, [checking, settled, reload, every, limit, late]);
  const start = () => {
    setNotice(null);
    setFrom({ value });
  };
  const stop = () => setFrom(null);
  return { checking, notice, start, stop };
}
