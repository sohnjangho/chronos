// 자료함 분류 칸: 나란히(column) 또는 겹침판(overlay). 내용·조작은 같고, 겹침판은 닫기 · Esc · 뒷막 누름으로 닫힌다.
import { useEffect, useRef } from 'react';
import { useModalFocus } from '../../os/modalFocus';
import FacetBar from './FacetBar';
import type { AxesData, AxisFilters, AxisName } from './libraryApi';

interface Props {
  mode: 'column' | 'overlay';
  axes: AxesData;
  filters: AxisFilters;
  onToggle(axis: AxisName, value: string): void;
  onClear(): void;
  onClose(): void;
}

export default function FacetPanel({ mode, ...rest }: Props) {
  return mode === 'column' ? (
    <FacetBar axes={rest.axes} filters={rest.filters} onToggle={rest.onToggle} onClear={rest.onClear} />
  ) : (
    <FacetOverlay {...rest} />
  );
}

// 겹침판은 모달: Tab 이 안에서만 돌고(useModalFocus), Esc 는 어디에 포커스가 있든 닫는다.
function FacetOverlay({ axes, filters, onToggle, onClear, onClose }: Omit<Props, 'mode'>) {
  const closeRef = useRef<HTMLButtonElement>(null);
  const dlgRef = useRef<HTMLDivElement>(null);
  const trap = useModalFocus(dlgRef);
  useEffect(() => {
    closeRef.current?.focus();
    const onKey = (e: KeyboardEvent) => {
      if (e.key !== 'Escape') return;
      e.preventDefault();
      onClose();
    };
    document.addEventListener('keydown', onKey);
    return () => document.removeEventListener('keydown', onKey);
  }, [onClose]);
  return (
    <>
      <div className="lib-facets-backdrop" onClick={onClose} />
      <div ref={dlgRef} className="lib-facets-overlay" role="dialog" aria-modal="true" aria-label="분류" onKeyDown={trap}>
        <div className="lib-facets-overlay-head">
          <button ref={closeRef} type="button" className="ui-btn" onClick={onClose}>
            닫기
          </button>
        </div>
        {/* 초기화 단추는 눌리면 사라지므로 포커스를 닫기 쪽으로 옮긴다 */}
        <FacetBar axes={axes} filters={filters} onToggle={onToggle} onClear={() => { onClear(); closeRef.current?.focus(); }} />
      </div>
    </>
  );
}
