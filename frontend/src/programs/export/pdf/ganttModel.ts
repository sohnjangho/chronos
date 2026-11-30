// 인쇄용 PDF 의 간트 쪽 자료: 줄(접힌 묶음은 접힌 채 / 펼쳐서) · 왼쪽 표 폭 · 쪽 하나의 그리기 모델(shared/gantt 의 ChartModel).
// 날짜는 서버 값의 자리로 바꾸기만 한다(계산하지 않는다).
import type { ChartModel } from '../../../shared/gantt/ChartRows';
import { rowsFor, type GanttRow, type GroupBy } from '../../../shared/gantt/grouping';
import type { ConditionMarks } from '../../../shared/gantt/marks';
import { planOf, rowIndex, vmarks } from '../../../shared/gantt/model';
import { toDate, width, type Scale } from '../../../shared/gantt/scale';
import { COLUMNS } from '../../../shared/schedule/columns';
import type { ScheduleView } from '../../../shared/schedule/scheduleApi';
import type { Span } from './paginate';

/** 왼쪽 표의 늘 있는 두 칸(WBS/ID · 이름)의 폭. */
export const ID_W = 120;
export const NAME_W = 240;
const FIXED = new Set(['id', 'name']);

/** 고른 칸(WBS/ID·이름 밖의 것, 스케줄표 칸 차례). */
export const extraColumns = (columns: string[]) => COLUMNS.filter((c) => columns.includes(c.key) && !FIXED.has(c.key));

/** 쪽에 놓을 줄: 접힌 묶음은 접힌 채(expandAll 이면 모두 펼쳐서). 거르기 없음. */
export function exportRows(view: ScheduleView, o: { groupBy: GroupBy; collapsed: string[]; expandAll: boolean }): GanttRow[] {
  return rowsFor(view, o.groupBy, new Set(o.expandAll ? [] : o.collapsed));
}

/** 왼쪽 표 폭: WBS/ID 120 + 이름 240 + 고른 칸(스케줄표 칸 폭). */
export function leftWidth(columns: string[]): number {
  return ID_W + NAME_W + extraColumns(columns).reduce((n, c) => n + c.width, 0);
}

/**
 * 쪽 하나(기간 span)의 그리기 모델. 눈금은 span 그대로(덧대는 날 없음) · 고칠 수 없음 · 이전 자리 없음 · 고른 것 없음 · 층 셋 다 켬 ·
 * rowOf 는 모든 줄 기준(쪽 밖 줄과의 관계선은 차트 상자에서 잘린다) · 세로선은 그 쪽 기간 안의 것만 · 이름표는 쪽 안에만(labelsInside).
 */
export function pageModel(view: ScheduleView, rows: GanttRow[], marks: ConditionMarks, span: Span, pxPerDay: number, today: string): ChartModel {
  const scale: Scale = { start: toDate(span.start), end: toDate(span.end), pxPerDay };
  const total = width(scale);
  return {
    view, rows, scale, total,
    layers: { plan: true, actual: true, cpm: true },
    selected: null,
    ghosts: new Map(),
    noPlan: view.activities.length > 0 && view.activities.every((a) => !planOf(a)),
    dues: new Map(marks.milestoneBy.map((d) => [d.activityId, marks.milestoneBy.filter((x) => x.activityId === d.activityId)])),
    rowOf: rowIndex(rows),
    vmarks: vmarks(view, marks, scale, today, total).filter((v) => v.x >= 0 && v.x <= total),
    editable: false,
    labelsInside: true,
  };
}
