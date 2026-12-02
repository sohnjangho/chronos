// 인쇄용 PDF 의 표 쪽 — 스케줄표 · 공정률의 기간별 표 · 비교의 달라진 작업 표가 같이 쓴다(설계 5절).
// 칸 폭의 합이 쪽 안쪽 폭을 넘으면 표 전체를 비례로 줄여 폭에 맞춘다(줄 높이도 같이 줄어 한 쪽의 줄 수가 는다).
// 줄은 rowBands 로 나누고 쪽마다 머리줄을 되풀이한다. 글은 서버 값을 보이는 모양으로만 바꾼다(계산하지 않는다).
import type { ReactNode } from 'react';
import { cellTexts } from '../../../shared/gantt/model';
import { COLUMNS, DEFAULT_VISIBLE, FIXED, type ColumnDef } from '../../../shared/schedule/columns';
import { dot } from '../../../shared/schedule/format';
import type { Activity, ScheduleView } from '../../../shared/schedule/scheduleApi';
import type { Options, State } from '../exportState';
import { textW } from './GanttPages';
import { exportRows } from './ganttModel';
import { HEAD_LINE, PageFrame, type PageMeta } from './PageFrame';
import { MAX_PAGES, pageBox, rowBands, type Band, type PageBox } from './paginate';
import type { PageSet } from './PdfPreview';

/** 머리줄·줄 높이(줄이기 전 px). */
export const TH_H = 28, TR_H = 22;
/** 묶음 머리 줄 높이(머리줄 위 한 줄 — groups 가 있을 때만). */
export const TG_H = 18;
/** 이보다 더 줄여야 하면 아래 줄에 SMALL_TEXT(그래도 맞춘다). */
const SMALL_K = 0.6;
export const SMALL_TEXT = '칸이 많아 글이 작습니다 — 칸을 줄이거나 A3 를 쓰세요';

/** 간트 밖 대상의 「쪽을 만들 수 없음」 글 — 그 대상에 있는 옵션(용지·방향·여백)으로만 말한다. */
export const STOP_OTHER = {
  tooMany: '쪽이 너무 많습니다 — 용지를 키우세요',
  narrow: '종이에 들어가지 않습니다 — 용지를 키우거나 여백을 줄이세요',
};

/**
 * 표의 칸 하나: 머리 글 · 폭(px) · 오른쪽 맞춤 · 칸 글 · 칸 class(색). label = 머리의 접근 이름(보이는 글과 다를 때).
 * wrap = 넘치면 자르지 않고 띄어쓰기에서 접는다(줄이 높아진다 — 그 높이는 쓰는 쪽이 쪽 나눔에 센다).
 */
export interface Col<T> { key: string; header: string; width: number; right?: boolean; text(row: T): string; tone?(row: T): string; label?: string; wrap?: boolean }

/** 머리줄 위 묶음 머리 하나: 글 · 첫 칸 번호(0부터) · 칸 수 · class(색). */
export interface ColGroup { label: string; from: number; span: number; tone?: string }

/** 쪽 머리 부제: 대상마다의 앞 조각 + 용지·방향. */
export const sheetSub = (o: Options, parts: (string | false | null | undefined)[]) =>
  [...parts, `${o.paper} ${o.landscape ? '가로' : '세로'}`].filter(Boolean).join(' · ');

/**
 * 쪽 틀(고른 용지·방향·여백·머리/꼬리). 부제와 범례(legendW px)가 머리 한 줄에 들지 않으면 머리를 HEAD_LINE 만큼 높이고
 * 그만큼 안쪽을 줄인다 — 쪽 틀은 box 에서 머리 높이를 읽으므로 쪽 나누기와 늘 맞다(간트 쪽과 같은 규칙). line 이면 셋째 줄(cont·warn)을 늘 둔다.
 */
export function headBox(o: Options, sub: string, legendW: number, line = false): PageBox {
  const box = pageBox(o.paper, o.landscape, o.marginMm, o.headFoot);
  if (!o.headFoot || (!line && textW(sub, 11) + legendW + 24 <= box.innerW)) return box;
  return { ...box, innerH: box.innerH - HEAD_LINE };
}

/** 표 나누기: 배율 k(폭에 맞춤, 1 이하) · 한 쪽 줄 수 · 줄 띠. 줄이 한 줄도 들지 않으면 null. */
export function planTable(count: number, tableW: number, box: { innerW: number; innerH: number }): { k: number; per: number; bands: Band[] } | null {
  const k = Math.min(1, box.innerW / tableW);
  const per = Math.floor((box.innerH / k - TH_H) / TR_H);
  if (!(k > 0) || !(per >= 1)) return null;
  return { k, per, bands: rowBands(count, per) };
}

const widthOf = <T,>(cols: Col<T>[]) => cols.reduce((n, c) => n + c.width, 0);

/** 묶음 머리 줄: 묶음마다 th(colSpan · scope="colgroup"), 묶음 밖 칸 위는 빈 th 하나씩. 쪽마다 머리줄과 함께 되풀이된다. */
function GroupRow({ count, groups }: { count: number; groups: ColGroup[] }) {
  const cells: ReactNode[] = [];
  for (let i = 0; i < count; ) {
    const g = groups.find((x) => x.from === i);
    cells.push(
      g ? (
        <th key={i} colSpan={g.span} scope="colgroup" className={['xp-tg', g.tone].filter(Boolean).join(' ')}>
          {g.label}
        </th>
      ) : (
        <th key={i} className="xp-tg-gap" />
      ),
    );
    i += g ? g.span : 1;
  }
  return <tr style={{ height: TG_H }}>{cells}</tr>;
}

/** 표 한 장(머리줄 + 그 쪽의 줄)을 k 배로. 줄이 없으면 empty 한 줄. groups 가 있으면 머리줄 위에 묶음 머리 줄. heights 가 있으면 i 번째 줄의 높이(없으면 TR_H). */
export function TableSheet<T>({ cols, rows, k, idOf, empty, groups, heights }: { cols: Col<T>[]; rows: T[]; k: number; idOf?(row: T): string; empty?: string; groups?: ColGroup[]; heights?: readonly number[] }) {
  const w = widthOf(cols);
  return (
    <div className="xp-fit" style={{ width: w, transform: `scale(${k})` }}>
      <table className="xp-tbl" style={{ width: w }}>
        <colgroup>
          {cols.map((c) => (
            <col key={c.key} style={{ width: c.width }} />
          ))}
        </colgroup>
        <thead>
          {groups && <GroupRow count={cols.length} groups={groups} />}
          <tr style={{ height: TH_H }}>
            {cols.map((c) => (
              <th key={c.key} className={c.right ? 'is-num' : undefined} aria-label={c.label}>
                {c.header}
              </th>
            ))}
          </tr>
        </thead>
        <tbody>
          {rows.map((r, i) => (
            <tr key={idOf?.(r) ?? i} data-id={idOf?.(r)} style={{ height: heights?.[i] ?? TR_H }}>
              {cols.map((c) => (
                <td key={c.key} className={[c.right && 'is-num', c.wrap && 'is-wrap', c.tone?.(r)].filter(Boolean).join(' ') || undefined}>
                  {c.text(r)}
                </td>
              ))}
            </tr>
          ))}
          {rows.length === 0 && empty && (
            <tr style={{ height: TR_H }}>
              <td colSpan={cols.length} className="xp-tbl-empty">
                {empty}
              </td>
            </tr>
          )}
        </tbody>
      </table>
    </div>
  );
}

/** 표 쪽들의 셈(쪽 틀 · 줄 띠 · 배율). 줄이 들지 않으면 cannot, 200쪽을 넘으면 tooMany. */
export type TablePlan<T> = { box: PageBox; cols: Col<T>[]; rows: T[]; k: number; bands: Band[]; note?: string } | { box: PageBox; stop: Pick<PageSet, 'tooMany' | 'cannot' | 'why'> };

export function tablePlan<T>(box: PageBox, cols: Col<T>[], rows: T[], before = 0): TablePlan<T> {
  const p = planTable(rows.length, widthOf(cols), box);
  if (!p) return { box, stop: { cannot: 'narrow', why: STOP_OTHER.narrow } };
  if (before + p.bands.length > MAX_PAGES) return { box, stop: { tooMany: before + p.bands.length, why: STOP_OTHER.tooMany } };
  return { box, cols, rows, k: p.k, bands: p.bands, note: p.k < SMALL_K ? SMALL_TEXT : undefined };
}

/** n 번째 띠의 표(쪽 본문). */
export function bandSheet<T>(p: Extract<TablePlan<T>, { cols: unknown }>, i: number, idOf?: (row: T) => string, empty?: string): ReactNode {
  const b = p.bands[i];
  return <TableSheet cols={p.cols} rows={p.rows.slice(b.first, b.last + 1)} k={p.k} idOf={idOf} empty={empty} />;
}

/** 스케줄표의 칸: 보이는 칸(스케줄표 자리의 칸 options.columns.table, ID·이름은 늘) — 없으면 스케줄표의 기본 칸. 스케줄표 칸 차례. */
export function tableColumns(keys: string[]): ColumnDef[] {
  const want = new Set<string>(keys.length ? [...FIXED, ...keys] : DEFAULT_VISIBLE);
  return COLUMNS.filter((c) => want.has(c.key));
}

const NO_TEXT = { preds: '', wbsLabel: '', resources: '' };

/** 스케줄표: 보이는 칸의 표(WBS 차례의 작업 줄 — 엑셀 스케줄표와 같은 줄) · 쪽마다 머리줄. */
export function tablePages(view: ScheduleView, s: State): PageSet {
  const o = s.options;
  const texts = cellTexts(view);
  const acts = exportRows(view, { groupBy: 'wbs', collapsed: [], expandAll: true }).flatMap((r) => (r.activity ? [r.activity] : []));
  const cols: Col<Activity>[] = tableColumns(o.columns.table).map((c) => ({
    key: c.key, header: c.header, width: c.width, right: c.align === 'right', text: (a) => c.text({ a, ...(texts.get(a.id) ?? NO_TEXT) }),
  }));
  const sub = sheetSub(o, [`작업 ${acts.length}개`, `v${view.version}`, view.data_date && `기준일 ${dot(view.data_date)}`]);
  const first = tablePlan(headBox(o, sub, 0), cols, acts);
  // 작게 줄였으면 그 경고를 종이의 쪽 머리(셋째 줄)에도 — 셋째 줄만큼 줄인 안쪽으로 다시 나눈다(배율은 폭으로 정해져 그대로)
  const p = 'stop' in first || !first.note ? first : tablePlan(headBox(o, sub, 0, true), cols, acts);
  if ('stop' in p) return { total: 0, box: p.box, render: () => null, ...p.stop };
  const total = p.bands.length;
  const meta = (n: number, printedAt: string): PageMeta => ({ title: `${view.name} — 스케줄표`, sub, n, total, printedAt, warn: p.note });
  return {
    total, box: p.box, note: p.note,
    render: (n, printedAt) => (
      <PageFrame box={p.box} meta={meta(n, printedAt)} mono={o.mono} headFoot={o.headFoot}>
        {bandSheet(p, n - 1, (a) => a.id, '작업이 없습니다')}
      </PageFrame>
    ),
  };
}
