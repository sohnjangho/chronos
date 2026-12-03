// 자료함 위쪽 줄: 분류 토글 · 찾기 · 임베딩 다시 넣기 진행.
import type { Ref } from 'react';
import Button from '../../shared/ui/Button';
import type { ReindexJob } from './libraryApi';

function ReindexBanner({ job }: { job: ReindexJob }) {
  const pct = job.total > 0 ? Math.floor((job.done / job.total) * 100) : 0;
  return (
    <div className="lib-reindex" role="status" aria-label="임베딩 다시 넣기 진행">
      <span>
        새 임베딩 모델로 다시 넣는 중 {pct}% ({job.done.toLocaleString()} / {job.total.toLocaleString()})
      </span>
      <div className="lib-reindex-bar" role="progressbar" aria-valuemin={0} aria-valuemax={job.total} aria-valuenow={job.done}>
        <span style={{ width: `${pct}%` }} />
      </div>
    </div>
  );
}

export default function SearchHeader({
  query,
  queryInput,
  runningJob,
  facetLabel,
  facetExpanded,
  toggleRef,
  onToggleFacets,
  onInput,
  onSubmit,
  onClear,
}: {
  query: string;
  queryInput: string;
  runningJob: ReindexJob | null;
  facetLabel: string;
  facetExpanded: boolean;
  toggleRef: Ref<HTMLButtonElement>;
  onToggleFacets(): void;
  onInput(v: string): void;
  onSubmit(): void;
  onClear(): void;
}) {
  return (
    <header className="lib-head">
      <button ref={toggleRef} type="button" className="ui-btn" onClick={onToggleFacets} aria-expanded={facetExpanded}>
        {facetLabel}
      </button>
      <form
        className="lib-search"
        role="search"
        onSubmit={(e) => {
          e.preventDefault();
          onSubmit();
        }}
      >
        <input
          type="search"
          aria-label="자료 찾기"
          placeholder="이름·내용으로 찾기(뜻 + 낱말)"
          value={queryInput}
          onChange={(e) => onInput(e.target.value)}
        />
        <Button type="submit" variant="primary">
          찾기
        </Button>
        {(query || queryInput) && (
          <Button type="button" onClick={onClear}>
            지우기
          </Button>
        )}
      </form>
      {runningJob && <ReindexBanner job={runningJob} />}
    </header>
  );
}
