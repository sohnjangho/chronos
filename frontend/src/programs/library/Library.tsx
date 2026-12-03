// 자료함 프로그램(시안 A: 왼쪽 축 레일 · 가운데 목록 · 오른쪽 상세 + 끌어서 폭 조절).
import { useCallback, useEffect, useState } from 'react';
import { useSession } from '../../os/session';
import Button from '../../shared/ui/Button';
import { useBodyLayout } from './detailLayout';
import FacetBar from './FacetBar';
import DetailColumn from './DetailColumn';
import FileList from './FileList';
import {
  libraryApi,
  type AxesData,
  type AxisFilters,
  type AxisName,
  type FileItem,
  type FileList as FileListData,
  type MergeSuggestion,
  type ReindexJob,
  type ReindexState,
} from './libraryApi';
import MergeSuggestions from './MergeSuggestions';
import { useDetailWidth } from './useDetailWidth';
import './library.css';

const REINDEX_POLL_MS = 3000;

function useLibraryEffects(
  query: string,
  filters: AxisFilters,
  page: number,
  isAdmin: boolean,
  reloadTick: number,
  setSelectedId: React.Dispatch<React.SetStateAction<number | null>>,
) {
  const [listData, setListData] = useState<FileListData | null>(null);
  const [axes, setAxes] = useState<AxesData>({});
  const [suggestions, setSuggestions] = useState<MergeSuggestion[]>([]);
  const [reindex, setReindex] = useState<ReindexState | null>(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    const ac = new AbortController();
    setLoading(true);
    setError(null);
    libraryApi
      .list(query, filters, page, ac.signal)
      .then((data) => {
        setListData(data);
        setLoading(false);
        setSelectedId((prev) => (data.items.some((f) => f.file_id === prev) ? prev : (data.items[0]?.file_id ?? null)));
      })
      .catch((e) => {
        if (ac.signal.aborted) return;
        setError(e instanceof Error ? e.message : '자료를 불러올 수 없습니다.');
        setLoading(false);
      });
    return () => ac.abort();
  }, [query, filters, page, reloadTick, setSelectedId]);

  useEffect(() => {
    const ac = new AbortController();
    libraryApi.axes(ac.signal).then(setAxes).catch(() => {});
    if (isAdmin) {
      libraryApi.mergeSuggestions(ac.signal).then((res) => setSuggestions(res.items)).catch(() => setSuggestions([]));
    } else {
      setSuggestions([]);
    }
    return () => ac.abort();
  }, [isAdmin, reloadTick]);

  useEffect(() => {
    let live = true;
    let timer: ReturnType<typeof setTimeout> | null = null;
    const poll = () => {
      libraryApi
        .reindex()
        .then((s) => {
          if (!live) return;
          setReindex(s);
          if (s.job?.status === 'running') timer = setTimeout(poll, REINDEX_POLL_MS);
        })
        .catch(() => {});
    };
    poll();
    return () => {
      live = false;
      if (timer) clearTimeout(timer);
    };
  }, [reloadTick]);

  return { listData, setListData, axes, setAxes, suggestions, reindex, loading, error };
}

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

function SearchHeader({
  query,
  queryInput,
  runningJob,
  facetsOpen,
  folded,
  onToggleFacets,
  onInput,
  onSubmit,
  onClear,
}: {
  query: string;
  queryInput: string;
  runningJob: ReindexJob | null;
  facetsOpen: boolean;
  folded: boolean;
  onToggleFacets(): void;
  onInput(v: string): void;
  onSubmit(): void;
  onClear(): void;
}) {
  return (
    <header className="lib-head">
      <Button
        type="button"
        onClick={onToggleFacets}
        aria-expanded={folded ? false : facetsOpen}
        disabled={folded}
        title={folded ? '창이 좁아 분류를 접었습니다 — 창을 넓히면 다시 보입니다' : undefined}
      >
        {folded ? '분류 접힘' : facetsOpen ? '분류 접기' : '분류 보기'}
      </Button>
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

export default function Library() {
  const user = useSession((s) => s.session?.user);
  const userId = user?.id ?? 0;
  const isAdmin = user?.role === 'admin';

  const [queryInput, setQueryInput] = useState('');
  const [query, setQuery] = useState('');
  const [filters, setFilters] = useState<AxisFilters>({});
  const [page, setPage] = useState(1);
  const [selectedId, setSelectedId] = useState<number | null>(null);
  const [mergeBusy, setMergeBusy] = useState<string | null>(null);
  const [mergeError, setMergeError] = useState<string | null>(null);
  const [reloadTick, setReloadTick] = useState(0);
  const [facetsOpen, setFacetsOpen] = useState(() => (typeof window === 'undefined' ? true : window.innerWidth > 768));

  const [detailOpen, setDetailOpen] = useState(false);
  const { width, startResize, stepResize } = useDetailWidth(userId);
  const { bodyRef, layout, single } = useBodyLayout(facetsOpen, width);
  const refreshAll = useCallback(() => setReloadTick((t) => t + 1), []);
  const { listData, setListData, axes, setAxes, suggestions, reindex, loading, error } = useLibraryEffects(
    query,
    filters,
    page,
    isAdmin,
    reloadTick,
    setSelectedId,
  );

  function toggleFilter(axis: AxisName, value: string) {
    setPage(1);
    setFilters((prev) => {
      const cur = prev[axis] ?? [];
      return { ...prev, [axis]: cur.includes(value) ? cur.filter((v) => v !== value) : [...cur, value] };
    });
  }

  async function handleMerge(item: MergeSuggestion) {
    setMergeBusy(`${item.axis}:${item.from.join(',')}:${item.to}`);
    setMergeError(null);
    try {
      await libraryApi.merge(item.axis, item.from, item.to);
      refreshAll();
    } catch (e) {
      setMergeError(e instanceof Error ? e.message : '값을 합치지 못했습니다.');
    } finally {
      setMergeBusy(null);
    }
  }

  function handleUpdated(updated: FileItem) {
    setListData((prev) => (prev ? { ...prev, items: prev.items.map((f) => (f.file_id === updated.file_id ? updated : f)) } : prev));
    libraryApi.axes().then(setAxes).catch(() => {});
  }

  function handleDeleted(fileId: number) {
    setListData((prev) => {
      if (!prev) return prev;
      const items = prev.items.filter((f) => f.file_id !== fileId);
      setSelectedId(items[0]?.file_id ?? null);
      setDetailOpen(false);
      return { ...prev, items, total: Math.max(0, prev.total - 1) };
    });
    refreshAll();
  }

  const selectedFile = listData?.items.find((f) => f.file_id === selectedId) ?? null;
  const runningJob = reindex?.job?.status === 'running' ? reindex.job : null;

  return (
    <div className="lib-root">
      <SearchHeader
        query={query}
        queryInput={queryInput}
        runningJob={runningJob}
        facetsOpen={facetsOpen}
        folded={facetsOpen && (!layout.facetsShown || (single && detailOpen))}
        onToggleFacets={() => setFacetsOpen((v) => !v)}
        onInput={setQueryInput}
        onSubmit={() => { setPage(1); setQuery(queryInput.trim()); }}
        onClear={() => { setQueryInput(''); setQuery(''); setPage(1); }}
      />
      {error && <p className="lib-error lib-top-error" role="alert">{error}</p>}

      <div className="lib-body" ref={bodyRef}>
        {layout.facetsShown && (!single || !detailOpen) && (
          <FacetBar axes={axes} filters={filters} onToggle={toggleFilter} onClear={() => { setPage(1); setFilters({}); }} />
        )}
        {(!single || !detailOpen) && (
          <main className="lib-center">
            {isAdmin && <MergeSuggestions items={suggestions} busyKey={mergeBusy} error={mergeError} onMerge={handleMerge} />}
            <FileList data={listData} loading={loading} selectedId={selectedId} query={query} onPage={setPage}
              onSelect={(f) => { setSelectedId(f.file_id); setDetailOpen(true); }} />
          </main>
        )}
        <DetailColumn
          single={single} shownWidth={layout.detailWidth} user={user} file={selectedFile} detailOpen={detailOpen}
          onBack={() => setDetailOpen(false)}
          onResizeStart={(e) => startResize(e, layout.detailWidth)}
          onStep={(d) => stepResize(d, layout.detailWidth)}
          onUpdated={handleUpdated} onDeleted={handleDeleted}
        />
      </div>
    </div>
  );
}
