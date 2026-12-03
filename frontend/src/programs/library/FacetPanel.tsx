// 자료함 분류 칸: 나란히(column) 또는 겹침판(overlay). 내용·조작은 같고, 겹침판은 닫기 · Esc · 뒷막 누름으로 닫힌다.
import { useEffect, useRef } from 'react';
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

export default function FacetPanel({ mode, axes, filters, onToggle, onClear, onClose }: Props) {
  const closeRef = useRef<HTMLButtonElement>(null);
  useEffect(() => {
    if (mode === 'overlay') closeRef.current?.focus();
  }, [mode]);
  const bar = <FacetBar axes={axes} filters={filters} onToggle={onToggle} onClear={onClear} />;
  if (mode === 'column') return bar;
  return (
    <>
      <div className="lib-facets-backdrop" onClick={onClose} />
      <div
        className="lib-facets-overlay"
        role="dialog"
        aria-label="분류"
        onKeyDown={(e) => {
          if (e.key !== 'Escape') return;
          e.preventDefault();
          e.stopPropagation();
          onClose();
        }}
      >
        <div className="lib-facets-overlay-head">
          <button ref={closeRef} type="button" className="ui-btn" onClick={onClose}>
            닫기
          </button>
        </div>
        {bar}
      </div>
    </>
  );
}
