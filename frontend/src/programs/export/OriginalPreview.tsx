// ③ 원본 양식 미리보기(설계 6절 · 시안 2 뼈대 + 시안 3 의 「바뀌는 것」 판): 위 요약(서버가 센 글 그대로) + 범례 / 가운데 원본 시트 표 /
// 아래 시트 탭 / 오른쪽 「바뀌는 것」 판 / 바닥 줄의 [내려받기](본 미리보기의 token — 409 이면 다시 부르고 한 줄).
// 미리보기는 옵션이 바뀌면 묶어서 다시 부르고 늦게 온 답은 버린다(useLatest). 다른 시트 탭은 따로 부른다 — 판·token 은 연결된 시트의 것.
import { useMemo, useState } from 'react';
import Button from '../../shared/ui/Button';
import { useDownload, useLatest } from './BookPreview';
import { DRAFT_NOTE, groupsOf, type ChangeItem } from './changes';
import ChangesPanel from './ChangesPanel';
import { base, originalBody, previewOriginal, type OriginalPreview as Preview, type Source } from './exportApi';
import type { State } from './exportState';
import OriginalSheet from './OriginalSheet';

const NOTHING = '바뀌는 칸이 없습니다 — 원본과 같은 사본이 내려갑니다';

function usePreview(src: Source, body: ReturnType<typeof originalBody> | null) {
  const key = body ? `${base(src)} ${JSON.stringify(body)}` : null;
  return useLatest(key, () => previewOriginal(src, body!));
}

/** 위 줄: 요약(서버 글) · 덧붙이지 못한 작업 알림(서버 글) · 범례 · 부르는 중. */
function Summary({ p, loading }: { p: Preview; loading: boolean }) {
  const unappended = p.counts.not_appended > 0 ? (p.notes.find((n) => n.includes('덧붙이지')) ?? `덧붙이지 못한 작업 ${p.counts.not_appended}개`) : null;
  return (
    <div className="xp-og-sum">
      <p role="status" aria-label="바뀌는 것 요약">
        <b>{p.summary}</b>
        {unappended && <span className="xp-og-warn">{unappended}</span>}
      </p>
      <span className="xp-gap" />
      <span className="xp-bk-busy">{loading ? '불러오는 중…' : ''}</span>
      <ul className="xp-og-legend" aria-label="범례">
        <li className="is-change">바뀌는 칸</li>
        <li className="is-append">덧붙음</li>
        <li className="is-missing">못 찾음</li>
      </ul>
    </div>
  );
}

function Failed({ text, onRetry }: { text: string; onRetry(): void }) {
  return (
    <div className="xp-pv-empty">
      <p role="alert">{text}</p>
      <Button onClick={onRetry}>다시 불러오기</Button>
    </div>
  );
}

function Loading() {
  return (
    <div className="xp-pv-empty" role="status" aria-label="미리보기">
      <b>미리보기 불러오는 중…</b>
    </div>
  );
}

function Tabs({ p, tab, onTab }: { p: Preview; tab: string | null; onTab(t: string | null): void }) {
  return (
    <div className="xp-bk-strip">
      <div className="xp-bk-tabs" role="tablist" aria-label="시트">
        {p.sheets.map((s) => (
          <button key={s} type="button" role="tab" aria-selected={s === (tab ?? p.sheet)} onClick={() => onTab(s === p.sheet ? null : s)}>
            {s}
          </button>
        ))}
      </div>
      {tab && <span className="xp-muted">보기만 — 덮어 적는 시트는 「{p.sheet}」</span>}
    </div>
  );
}

function Foot({ p, label, action, can, onBack, onRun }: { p: Preview | null; label: string; action: string; can: boolean; onBack(): void; onRun(): void }) {
  const nothing = p && p.counts.changed === 0 && p.counts.appended === 0;
  return (
    <footer className="xp-foot" role="group" aria-label="내보내기 단추">
      <span className="xp-foot-note">
        {p ? (
          <>
            파일 <b>{p.file_name}</b>
            {` · ${nothing ? NOTHING : `원본 사본에 ${p.counts.changed}칸 덮어 적기 · ${p.counts.appended}줄 덧붙임`}`}
            <span className="xp-muted"> · 올린 원본 파일은 바뀌지 않음</span>
          </>
        ) : (
          <>
            <b>{label}</b> · 원본 양식 — 미리보기 불러오는 중
          </>
        )}
      </span>
      <span className="xp-gap" />
      <Button onClick={onBack}>← 이전</Button>
      <Button variant="primary" disabled={!can} title={can ? undefined : '미리보기가 준비되면 누를 수 있습니다'} onClick={onRun}>
        {action}
      </Button>
    </footer>
  );
}

/** action: 바닥 줄 단추 글(원본 확장자). onBack: ② 로. */
export default function OriginalPreview({ src, state, label, action, onBack }: { src: Source; state: State; label: string; action: string; onBack(): void }) {
  const [tab, setTab] = useState<string | null>(null);
  const [cur, setCur] = useState<{ key: string; seq: number } | null>(null);
  const body = originalBody(state, null);
  const main = usePreview(src, body);
  const other = usePreview(src, tab ? originalBody(state, tab) : null);
  const dl = useDownload(src, body, { book: main.data, loading: main.loading, error: main.error, reload: main.reload }, 'original/file');
  const p = main.data;
  const groups = useMemo(() => (p ? groupsOf(p) : []), [p]);
  const item = groups.flatMap((g) => g.items).find((i) => i.key === cur?.key);
  const focus = cur && item && item.row > 0 && !item.outside ? { row: item.row, col: item.col ?? 1, seq: cur.seq } : null;
  const onGo = (i: ChangeItem) => {
    setCur((c) => ({ key: i.key, seq: (c?.seq ?? 0) + 1 }));
    if (i.row > 0 && !i.outside) setTab(null); // 판은 연결된 시트의 것 — 다른 탭을 보고 있었으면 돌아간다
  };
  const grid = tab ? other : main;
  return (
    <>
      <div className="xp-body xp-body-3">
        {main.error && !p ? (
          <Failed text={main.error} onRetry={main.reload} />
        ) : !p ? (
          <Loading />
        ) : (
          <>
            {p.notes[0] === DRAFT_NOTE && (
              <p className="xp-og-draft" role="note" aria-label="초안">
                {DRAFT_NOTE}
              </p>
            )}
            <Summary p={p} loading={main.loading || (!!tab && other.loading)} />
            <div className="xp-og">
              <div className="xp-og-main">
                {grid.error ? (
                  <Failed text={grid.error} onRetry={grid.reload} />
                ) : grid.data ? (
                  <OriginalSheet key={grid.data.sheet ?? ''} p={grid.data} changedOnly={!tab && state.options.changedOnly} focus={tab ? null : focus} />
                ) : (
                  <Loading />
                )}
                <Tabs p={p} tab={tab} onTab={setTab} />
              </div>
              <ChangesPanel groups={groups} current={cur?.key ?? null} onGo={onGo} />
            </div>
          </>
        )}
      </div>
      {dl.message && (
        <p className="xp-alert-line" role="alert">
          {dl.message}
        </p>
      )}
      <Foot p={p} label={label} action={action} can={dl.can} onBack={onBack} onRun={() => void dl.run()} />
    </>
  );
}
