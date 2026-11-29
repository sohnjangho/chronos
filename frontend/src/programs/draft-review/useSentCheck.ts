import { useCallback, useEffect, useRef, useState } from 'react';

/** 기다림: 다시 읽는 간격(ms) · 한도(ms) · 새 값 없이 멈출 때(한도를 넘김 · 턴이 끝남)의 안내 글. */
export interface Wait {
  every: number;
  limit: number;
  late: string;
}

/** 서버에서 읽은 것(읽을 때마다 새 객체): 그 초안의 대화에서 지금 턴이 도는가. */
export interface Read {
  chat_running: boolean;
}

/** 보낸 뒤 턴이 한 번도 돌지 않은 읽기가 처음부터 이만큼 이어지면 요청이 턴을 시작하지 못한 것으로 본다. */
const IDLE_READS = 2;

/**
 * 대화로 단추 글(저장 요청 · 맞춰 달라고 하기)을 보낸 뒤: 서버의 값(value)이 보낼 때와 달라질 때까지 every 마다 다시 읽는다.
 * 달라지면 멈춘다. 값이 그대로인데 그 대화의 턴이 끝났으면(보낸 뒤의 읽기(read)에서 턴이 도는 것을 본 다음 돌지 않는 읽기가
 * 오거나, 처음부터 돌지 않는 읽기가 IDLE_READS 번 이어지면 — 요청이 턴을 시작하지 못했다) 곧바로 멈추고 안내 글(late)을 say 로
 * 알린다. limit 동안 그대로여도 같다. 창이 닫히면 타이머를 지운다.
 * 안내 글은 창에 하나뿐이다(say 는 창의 안내 글 상태를 바꾼다 — 여러 기다림이 같이 쓴다): 기다림을 시작하거나 값이 달라지면
 * 지운다(say(null)). stop() 은 사용자가 그만 기다릴 때: 안내 글 없이 멈춘다.
 */
export function useSentCheck(value: unknown, read: Read | null, reload: () => void, { every, limit, late }: Wait, say: (text: string | null) => void) {
  const [from, setFrom] = useState<{ value: unknown } | null>(null); // 보낼 때의 값(확인하는 중에만)
  // 보낸 뒤의 읽기에서 본 것: 마지막으로 센 읽기 · 턴이 돈 적이 있는가 · 처음부터 이어서 돌지 않은 읽기 수
  const turn = useRef<{ last: Read | null; ran: boolean; idle: number }>({ last: null, ran: false, idle: 0 });
  const checking = from !== null;
  const settled = from !== null && value !== from.value;
  useEffect(() => {
    if (settled) setFrom(null);
  }, [settled]);
  useEffect(() => say(null), [value, say]); // 포기한 뒤에라도 값이 바뀌면 안내 글은 맞지 않는다
  useEffect(() => {
    const seen = turn.current;
    if (!checking || settled || read === null || read === seen.last) return; // 보낸 뒤에 새로 읽은 것만 센다
    seen.last = read;
    if (read.chat_running) {
      seen.ran = true;
      return;
    }
    seen.idle += 1;
    if (!seen.ran && seen.idle < IDLE_READS) return;
    setFrom(null); // 턴이 끝났는데 값이 그대로다 — 더 기다려도 바뀌지 않는다
    say(late);
  }, [checking, settled, read, late, say]);
  useEffect(() => {
    if (!checking || settled) return;
    const again = setInterval(reload, every);
    const giveUp = setTimeout(() => {
      setFrom(null);
      say(late);
    }, limit);
    return () => {
      clearInterval(again);
      clearTimeout(giveUp);
    };
  }, [checking, settled, reload, every, limit, late, say]);
  const start = () => {
    say(null);
    turn.current = { last: read, ran: false, idle: 0 };
    setFrom({ value });
  };
  const stop = useCallback(() => setFrom(null), []);
  return { checking, start, stop };
}
