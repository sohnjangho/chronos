// ① 대상·형식: 대상 카드 일곱(묶음 일정 / 진행·보고 / 검토) + 형식 카드 넷(작은 그림 + 한 줄, 꺼진 카드는 「쓸 수 없음」 + 서버 까닭 그대로)
// + 보고서·비교를 골랐을 때의 고르기(보고서 하나 · 견줄 두 안). 여는 곳이 고른 대상에는 「{from}에서 엶」.
import { useEffect, useState, type CSSProperties } from 'react';
import type { ExportOpen, Format, Target } from '../../shared/export/open';
import { FORMATS } from '../../shared/export/open';
import { getSummary, getVersions, type SideOut, type VersionItem } from '../../shared/compare/compareApi';
import { listReports, type ReportSummary } from '../../shared/reports/reportsApi';
import Badge from '../../shared/ui/Badge';
import type { OptionsOut } from './exportApi';
import { FORMAT_NAME, FORMAT_SHORT, type Picks, type State } from './exportState';

const DESC: Record<Format, string> = {
  xlsx: '시트로 나눠 담습니다 — 엑셀에서 고쳐 쓰거나 나눠 줄 때.',
  pdf: '종이 크기에 맞춰 여러 장으로 나눕니다 — 벽에 붙이거나 회의 자료로.',
  original: '올렸던 원본 파일의 사본에 바뀐 값만 덮어 적습니다.',
  docx: '보고서 본문을 Word 파일로 내려받습니다.',
};

type Caps = OptionsOut['targets'][number];

/** 형식 카드의 작은 그림: 엑셀 = 칸 표 + 막대 · PDF = 겹친 종이 · 원본 양식 = 표에 칠한 칸 · Word = 글 쪽. */
function FormatPic({ format }: { format: Format }) {
  const lines = (x: number, y: number, n: number, w: number) =>
    Array.from({ length: n }, (_, i) => <rect key={i} className="xp-pic-ink" x={x} y={y + i * 8} width={i % 3 === 2 ? w * 0.6 : w} height="3" rx="1" />);
  return (
    <svg viewBox="0 0 120 80" width="120" height="80" focusable="false">
      {format === 'pdf' && [16, 8, 0].map((d) => <rect key={d} className="xp-pic-paper" x={30 + d} y={6 + d / 2} width="56" height="64" rx="2" />)}
      {format !== 'pdf' && <rect className="xp-pic-paper" x={format === 'docx' ? 34 : 14} y="6" width={format === 'docx' ? 52 : 92} height="68" rx="2" />}
      {(format === 'xlsx' || format === 'original') &&
        [0, 1, 2, 3, 4, 5].map((i) => <line key={i} className="xp-pic-grid" x1="14" x2="106" y1={16 + i * 10} y2={16 + i * 10} />)}
      {format === 'xlsx' && [0, 1, 2, 3, 4].map((i) => <rect key={i} className={i % 2 ? 'xp-pic-bar' : 'xp-pic-crit'} x={44 + i * 10} y={18 + i * 10} width="18" height="6" />)}
      {format === 'original' && [0, 2, 3].map((i) => <rect key={i} className="xp-pic-mark" x="58" y={17 + i * 10} width="30" height="8" />)}
      {format === 'pdf' && [0, 1, 2, 3].map((i) => <rect key={i} className={i % 2 ? 'xp-pic-bar' : 'xp-pic-crit'} x={54 + i * 6} y={24 + i * 9} width="14" height="4" />)}
      {format === 'docx' && lines(40, 14, 7, 40)}
    </svg>
  );
}

/** 꺼진 대상(모든 형식이 꺼짐)의 까닭 — 첫 형식의 까닭(서버가 모두 같은 글을 준다). */
const offReason = (t: Caps) => (FORMATS.some((f) => t.formats[f].on) ? null : t.formats[FORMATS[0]].reason);

function TargetCard({ t, now, from, onPick }: { t: Caps; now: boolean; from: string | null; onPick(): void }) {
  const why = offReason(t);
  const kinds = FORMATS.filter((f) => t.formats[f].on).map((f) => (f === 'pdf' ? 'PDF' : FORMAT_SHORT[f]));
  return (
    <button type="button" className={`xp-tcard${now ? ' is-on' : ''}`} aria-pressed={now} disabled={why !== null} onClick={onPick}>
      <b>{t.label}</b>
      {why ? <span className="xp-why-line" title={why}>{why}</span> : <span className="xp-muted">{kinds.join('·')}</span>}
      {from && <span className="xp-from">{from}에서 엶</span>}
    </button>
  );
}

/** 대상 카드: 서버의 묶음(group) 차례대로 묶는다. */
function TargetCards({ caps, state, open, onTarget }: { caps: OptionsOut; state: State; open: ExportOpen; onTarget(t: Target): void }) {
  const groups = [...new Set(caps.targets.map((t) => t.group))].map((g) => ({ g, items: caps.targets.filter((t) => t.group === g) }));
  const asked = open.draft !== undefined ? 'draft' : open.target;
  return (
    <div className="xp-tgroups" role="group" aria-label="대상" style={{ '--xp-cols': groups.map((x) => `${x.items.length}fr`).join(' ') } as CSSProperties}>
      {groups.map(({ g, items }) => (
        <section key={g} className="xp-tgroup" aria-label={g}>
          <h3>{g}</h3>
          <div className="xp-tcards" style={{ '--xp-n': items.length } as CSSProperties}>
            {items.map((t) => (
              <TargetCard key={t.target} t={t} now={t.target === state.target} from={open.from && t.target === asked && offReason(t) === null ? open.from : null} onPick={() => onTarget(t.target)} />
            ))}
          </div>
        </section>
      ))}
    </div>
  );
}

function FormatCards({ caps, state, open, onFormat }: { caps: OptionsOut; state: State; open: ExportOpen; onFormat(f: Format): void }) {
  const formats = caps.targets.find((t) => t.target === state.target)?.formats;
  if (!formats) return null;
  const source = caps.source;
  // 연 곳이 고른 대상을 보고 있을 때만 「열 때 기본」 — 고를 수 없어 다른 대상으로 바뀌었으면 붙이지 않는다
  const fromHere = !!open.from && state.target === (open.draft !== undefined ? 'draft' : open.target);
  return (
    <div className="xp-fcards" role="group" aria-label="형식">
      {FORMATS.map((f) => {
        const st = formats[f];
        const now = f === state.format && st.on;
        return (
          <button key={f} type="button" className={`xp-fcard${now ? ' is-on' : ''}${st.on ? '' : ' is-off'}`} aria-pressed={now} disabled={!st.on} onClick={() => onFormat(f)}>
            <span className="xp-fc-pic" aria-hidden="true">
              <FormatPic format={f} />
            </span>
            <span className="xp-fc-name">
              {FORMAT_NAME[f]}
              {!st.on && <Badge>쓸 수 없음</Badge>}
              {st.on && fromHere && f === open.format && <Badge tone="info">{open.from}에서 열 때 기본</Badge>}
            </span>
            {st.on ? (
              <span className="xp-fc-desc">
                {DESC[f]}
                {f === 'original' && source && ` ${source.file_name}${source.sheet ? ` · 시트 「${source.sheet}」` : ''}`}
              </span>
            ) : (
              <span className="xp-fc-why">{st.reason}</span>
            )}
          </button>
        );
      })}
    </div>
  );
}

/** 이 일정의 보고서 목록에서 하나. 연 곳의 보고서가 목록에 있으면 그것, 없으면 첫 것. */
function ReportPick({ scheduleId, value, onPick }: { scheduleId: number; value: number | null; onPick(id: number | null): void }) {
  const [items, setItems] = useState<ReportSummary[] | null>(null);
  const [error, setError] = useState(false);
  useEffect(() => {
    let live = true;
    listReports(scheduleId)
      .then((r) => live && setItems(r.items))
      .catch(() => live && setError(true));
    return () => {
      live = false;
    };
  }, [scheduleId]);
  useEffect(() => {
    const next = items?.[0]?.id ?? null;
    if (items && !items.some((r) => r.id === value) && next !== value) onPick(next);
  }, [items, value, onPick]);
  if (error) return <p className="xp-pick xp-muted" role="alert">보고서 목록을 읽지 못했습니다.</p>;
  if (!items) return <p className="xp-pick xp-muted">보고서 목록을 읽는 중…</p>;
  if (!items.length) return <p className="xp-pick xp-muted">이 일정에 만든 보고서가 없습니다 — 보고서 창에서 먼저 만드세요.</p>;
  return (
    <label className="xp-pick">
      <span className="xp-pick-k">보고서</span>
      <select aria-label="보고서" value={value ?? ''} onChange={(e) => onPick(Number(e.target.value))}>
        {items.map((r) => (
          <option key={r.id} value={r.id}>{`${r.title} · ${r.period_label}`}</option>
        ))}
      </select>
    </label>
  );
}

/** 견줄 두 안: 비교판 요약의 안(지금·Plan·복사본) + 지난 버전. */
function ComparePick({ scheduleId, picks, onPicks }: { scheduleId: number; picks: Picks; onPicks(p: Partial<Picks>): void }) {
  const [list, setList] = useState<{ ref: string; label: string }[] | null>(null);
  const [error, setError] = useState(false);
  useEffect(() => {
    let live = true;
    Promise.all([getSummary(scheduleId), getVersions(scheduleId)])
      .then(([s, v]: [{ sides: SideOut[] }, VersionItem[]]) => {
        const now = s.sides.find((x) => x.ref === 'current')?.version;
        const versions = v.filter((x) => x.n !== now).map((x) => ({ ref: `v:${x.n}`, label: `버전 ${x.n}` }));
        if (live) setList([...s.sides.map((x) => ({ ref: x.ref, label: x.label })), ...versions]);
      })
      .catch(() => live && setError(true));
    return () => {
      live = false;
    };
  }, [scheduleId]);
  const other = picks.other;
  useEffect(() => {
    const next = list?.find((x) => x.ref !== picks.base)?.ref ?? null;
    if (list && !list.some((x) => x.ref === other) && next !== other) onPicks({ other: next });
  }, [list, other, picks.base, onPicks]);
  if (error) return <p className="xp-pick xp-muted" role="alert">견줄 안을 읽지 못했습니다.</p>;
  if (!list) return <p className="xp-pick xp-muted">견줄 안을 읽는 중…</p>;
  const select = (name: '기준' | '비교', value: string | null, set: (ref: string) => void) => (
    <label className="xp-pick">
      <span className="xp-pick-k">{name}</span>
      <select aria-label={name} value={value ?? ''} onChange={(e) => set(e.target.value)}>
        {list.map((x) => (
          <option key={x.ref} value={x.ref}>{x.label}</option>
        ))}
      </select>
    </label>
  );
  return (
    <div className="xp-picks">
      {select('기준', picks.base, (base) => onPicks({ base }))}
      {select('비교', other, (ref) => onPicks({ other: ref }))}
      {picks.other !== null && picks.other === picks.base && <span className="xp-why-line">같은 안끼리는 견줄 수 없습니다</span>}
    </div>
  );
}

interface Props {
  caps: OptionsOut;
  state: State;
  open: ExportOpen;
  scheduleId: number | null;
  picks: Picks;
  onPicks(p: Partial<Picks>): void;
  onTarget(t: Target): void;
  onFormat(f: Format): void;
}

export default function StepTargets({ caps, state, open, scheduleId, picks, onPicks, onTarget, onFormat }: Props) {
  const ver = caps.version !== null ? ` · v${caps.version}` : '';
  return (
    <div className="xp-step1">
      <h2 className="xp-h">
        무엇을 내보낼까요? <span className="xp-muted">{`${caps.name}${ver}`}</span>
      </h2>
      <TargetCards caps={caps} state={state} open={open} onTarget={onTarget} />
      {scheduleId !== null && state.target === 'report' && <ReportPick scheduleId={scheduleId} value={picks.report} onPick={(report) => onPicks({ report })} />}
      {scheduleId !== null && state.target === 'compare' && <ComparePick scheduleId={scheduleId} picks={picks} onPicks={onPicks} />}
      <h2 className="xp-h">
        어떤 형식으로? <span className="xp-muted">대상에 따라 켜지고 꺼집니다 — 꺼진 것은 까닭을 적어 둡니다</span>
      </h2>
      <FormatCards caps={caps} state={state} open={open} onFormat={onFormat} />
    </div>
  );
}
