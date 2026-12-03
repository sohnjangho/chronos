// 자료함 오른쪽 상세 칸(나눔 막대 + 상세, 좁은 창에서는 목록을 대신하는 한 칸 + 「목록으로」).
import type { User } from '../../os/session';
import Button from '../../shared/ui/Button';
import FileDetail from './FileDetail';
import type { FileItem } from './libraryApi';
import { MAX_DETAIL_WIDTH, MIN_DETAIL_WIDTH } from './useDetailWidth';

export default function DetailColumn({
  single,
  shownWidth,
  user,
  file,
  detailOpen,
  onBack,
  onResizeStart,
  onStep,
  onUpdated,
  onDeleted,
}: {
  single: boolean;
  shownWidth: number;
  user: User | undefined;
  file: FileItem | null;
  detailOpen: boolean;
  onBack(): void;
  onResizeStart(e: React.PointerEvent): void;
  onStep(delta: number): void;
  onUpdated(f: FileItem): void;
  onDeleted(id: number): void;
}) {
  return (
    <>
      {!single && (
        <div
          className="lib-splitter"
          role="separator"
          aria-orientation="vertical"
          aria-label="미리 보기 폭 조절"
          aria-valuemin={MIN_DETAIL_WIDTH}
          aria-valuemax={MAX_DETAIL_WIDTH}
          aria-valuenow={shownWidth}
          tabIndex={0}
          onPointerDown={onResizeStart}
          onKeyDown={(e) => {
            if (e.key === 'ArrowLeft') onStep(24);
            if (e.key === 'ArrowRight') onStep(-24);
          }}
        />
      )}
      {(!single || detailOpen) && (
        <div className={`lib-detail-pane${single ? ' is-single' : ''}`} style={single ? undefined : { width: shownWidth }}>
          {single && (
            <div className="lib-detail-back">
              <Button type="button" onClick={onBack}>
                ← 목록으로
              </Button>
            </div>
          )}
          {user && <FileDetail file={file} user={user} onUpdated={onUpdated} onDeleted={onDeleted} />}
        </div>
      )}
    </>
  );
}
