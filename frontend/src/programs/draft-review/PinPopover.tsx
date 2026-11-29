import { useEffect, useRef, useState } from 'react';
import Button from '../../shared/ui/Button';

export interface PinTarget {
  id: string;
  name: string;
  side: 'start' | 'finish';
  /** 지금 못 박힌 날(없으면 null). */
  pinned: string | null;
  /** 날짜 칸에 처음 넣을 날. */
  initial: string;
  /** 목록 본문 기준 자리(px). */
  top: number;
  left: number;
}

/**
 * 시작·종료 칸의 날짜 고르개: [못 박기] / 못 박힌 칸이면 [풀기]. Esc·바깥 누르기·[닫기]로 닫는다.
 * 지금 못 박힌 날과 같은 날짜면 [못 박기]를 끈다(초안이 못 박은 칸이 검토 고침으로 바뀌지 않게).
 */
export default function PinPopover({ target, onPin, onClose }: { target: PinTarget; onPin(date: string | null): void; onClose(): void }) {
  const [date, setDate] = useState(target.initial);
  const ref = useRef<HTMLDivElement>(null);
  const label = `${target.name} ${target.side === 'start' ? '시작' : '종료'} 못 박기`;
  useEffect(() => {
    ref.current?.querySelector('input')?.focus();
    const onPointer = (e: PointerEvent) => !ref.current?.contains(e.target as Node) && onClose();
    document.addEventListener('pointerdown', onPointer);
    return () => document.removeEventListener('pointerdown', onPointer);
  }, [onClose]);
  const done = (value: string | null) => {
    onPin(value);
    onClose();
  };
  return (
    <div
      ref={ref}
      className="dr-pop"
      role="dialog"
      aria-label={label}
      style={{ top: target.top, left: target.left }}
      onKeyDown={(e) => e.key === 'Escape' && onClose()}
    >
      <p className="dr-pop-title" title={label}>
        {label}
      </p>
      <p className="dr-pop-help">{target.side === 'start' ? '이 날 시작합니다(앞 작업이 먼저 끝나면 기다립니다).' : '이 날까지 끝내야 합니다(못 지키면 알려 줍니다).'}</p>
      <div className="dr-pop-row">
        <label htmlFor="dr-pin-date">날짜</label>
        <input id="dr-pin-date" type="date" value={date} onChange={(e) => setDate(e.target.value)} />
      </div>
      <div className="dr-pop-row">
        <Button variant="primary" disabled={!date || date === target.pinned} onClick={() => done(date)}>
          못 박기
        </Button>
        {target.pinned !== null && <Button onClick={() => done(null)}>풀기</Button>}
        <span className="dr-gap" />
        <Button onClick={onClose}>닫기</Button>
      </div>
    </div>
  );
}
