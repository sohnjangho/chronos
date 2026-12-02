// 새 보고서 설정의 「기간 시작·끝」 — 비워 두면 서버 기본값. 칸 값은 주기·이름표가 바뀌어도 지우지 않는다.
import { useState } from 'react';
import type { Cadence } from '../../shared/reports/reportsApi';

const iso = (y: number, m: number, d: number) => `${String(y).padStart(4, '0')}-${String(m).padStart(2, '0')}-${String(d).padStart(2, '0')}`;

/** 기준일(ISO)이 든 달·분기의 첫날~끝날. 기준일이 없으면 빈 글 둘. */
export function defaultRange(dataDate: string | null, cadence: Cadence): { start: string; end: string } {
  const m = /^(\d{4})-(\d{2})-\d{2}$/.exec(dataDate ?? '');
  if (!m) return { start: '', end: '' };
  const year = Number(m[1]);
  const month = Number(m[2]);
  const first = cadence === 'quarterly' ? Math.floor((month - 1) / 3) * 3 + 1 : month;
  const last = cadence === 'quarterly' ? first + 2 : month;
  return { start: iso(year, first, 1), end: iso(year, last, new Date(year, last, 0).getDate()) };
}

const parseDay = (text: string): number | null => {
  const m = /^(\d{4})-(\d{2})-(\d{2})$/.exec(text);
  if (!m) return null;
  const [y, mo, d] = [Number(m[1]), Number(m[2]), Number(m[3])];
  const t = new Date(Date.UTC(y, mo - 1, d));
  const real = t.getUTCFullYear() === y && t.getUTCMonth() === mo - 1 && t.getUTCDate() === d;
  return real && y >= 1900 && y <= 2999 ? t.getTime() : null;
};

/** 값이 있는데 날짜가 아니거나(다섯 자리 해 · 없는 날) 1900~2999 밖이면 참. */
export const outOfRange = (text: string): boolean => text !== '' && parseDay(text) === null;

/** 둘 다 있고 끝이 시작보다 앞이면 참 — 날짜로 견준다(셈할 수 없는 값은 앞서지 않는 것으로 본다). */
export const backward = (start: string, end: string): boolean => {
  const [a, b] = [parseDay(start), parseDay(end)];
  return a !== null && b !== null && b < a;
};

export function usePeriodDraft(dataDate: string | null, cadence: Cadence) {
  const [start, setStart] = useState('');
  const [end, setEnd] = useState('');
  return {
    start,
    end,
    setStart,
    setEnd,
    reset: () => {
      setStart('');
      setEnd('');
    },
    isBackward: backward(start, end),
    isInvalid: outOfRange(start) || outOfRange(end),
    blocked: backward(start, end) || outOfRange(start) || outOfRange(end),
    hint: defaultRange(dataDate, cadence),
  };
}
