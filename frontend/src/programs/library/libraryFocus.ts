// 자료함 포커스·겹침판 보조 훅.
import { useCallback, useEffect, useRef, useState, type RefObject } from 'react';

/** 분류 칸을 나란히 못 놓는 창에서 겹침판으로 여닫는다. 나란히 놓을 수 있게 되면 겹침 상태를 버린다. */
export function useFacetOverlay(canColumn: boolean) {
  const [open, setOpen] = useState(false);
  const buttonRef = useRef<HTMLButtonElement>(null);
  useEffect(() => {
    if (canColumn) setOpen(false);
  }, [canColumn]);
  const shown = open && !canColumn;
  const close = useCallback(() => {
    setOpen(false);
    buttonRef.current?.focus();
  }, []);
  return { overlay: shown, toggleOverlay: () => (shown ? close() : setOpen(true)), closeOverlay: close, buttonRef };
}

/** 한 칸 모드에서 상세를 닫고 목록으로 돌아오면 열려 있던 줄로 포커스를 돌려준다. */
export function useReturnFocus(detailOpen: boolean, selectedId: number | null, rootRef: RefObject<HTMLElement | null>) {
  const was = useRef(false);
  useEffect(() => {
    if (was.current && !detailOpen) {
      rootRef.current?.querySelector<HTMLElement>(`[data-file-id="${selectedId}"]`)?.focus();
    }
    was.current = detailOpen;
  }, [detailOpen, selectedId, rootRef]);
}
