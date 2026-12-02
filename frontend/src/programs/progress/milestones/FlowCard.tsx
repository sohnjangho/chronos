// 「마일스톤 추적」 위젯의 차트 카드(MilestoneWidget 에서 나눴다 — 파일 줄 수). 이름표 차트 · 띠 · 440 카드의 한 줄 띠.
import { flowSpan, type Span } from '../../../shared/milestones/flow';
import { FlowSvg, Legend } from '../../../shared/milestones/FlowSvg';
import { BAND_HINT, CHART, chartTitle } from '../../../shared/milestones/format';
import type { MilestonesData } from '../../../shared/milestones/milestonesApi';
import { useWidth } from '../useWidth';

/** 2027-03-01 ~ 2027-04-30 → 「2027년 3월 ~ 4월」(해가 바뀌면 끝에도 해). */
function periodText(span: Span): string {
  const [y0, m0] = span.start.split('-').map(Number);
  const [y1, m1] = span.end.split('-').map(Number);
  return `${y0}년 ${m0}월 ~ ${y1 !== y0 ? `${y1}년 ` : ''}${m1}월`;
}

const MODES = [['all', '전체 기간'], ['next3', '앞으로 3달']] as const;
export type Mode = (typeof MODES)[number][0];

interface FlowCardProps {
  data: MilestonesData;
  rows: MilestonesData['rows'];
  focus: string | null;
  onPick: (id: string) => void;
  /** 띠(chartOf — 「전체」의 다 · 라, 440 카드의 가 · 나): 제목 「마일스톤 차트」 + 「◆를 누르면 지연 분석」, 기간 전환 없이 전체 기간. */
  band: boolean;
  /** 440 카드의 띠(R-33): 제목 줄 없이(이름 · 안내는 접근 이름과 title) 띠 오른쪽에 짧은 범례(자리가 없으면 말줄임 — 전체는 title). */
  inline?: boolean;
  /** 기간(가 · 나) — 본문이 지녀 띠로 바뀌거나 판이 접었다 펴도 그대로. */
  mode: Mode;
  onMode: (m: Mode) => void;
}

/** 차트 카드: 제목 · 기간 전환 · FlowSvg(폭은 카드 안쪽 폭, 높이는 그림이 정한다). */
export function FlowCard({ data, rows, focus, onPick, band, inline = false, mode, onMode }: FlowCardProps) {
  const { ref, width } = useWidth<HTMLDivElement>(1500);
  if (inline) {
    return (
      <section className="ms-card ms-flow-card is-band is-inline" aria-label={CHART.name} title={BAND_HINT}>
        <div ref={ref} className="ms-flow-box">
          <FlowSvg data={data} rows={rows} mode="all" width={width} focus={focus} onPick={onPick} band />
        </div>
        <Legend short />
      </section>
    );
  }
  const title = band ? CHART.name : chartTitle(data.many, data.counts.all, periodText(flowSpan(data, mode)));
  return (
    <section className={`ms-card ms-flow-card${band ? ' is-band' : ''}`}>
      <div className="ms-card-head">
        <h3 className="ms-card-title">{title}</h3>
        {band && <span className="ms-band-hint">{BAND_HINT}</span>}
        <span className="ms-gap" />
        {!band && (
          <div role="group" aria-label={CHART.period} className="ms-seg">
            {MODES.map(([m, label]) => (
              <button key={m} type="button" aria-pressed={mode === m} onClick={() => onMode(m)}>
                {label}
              </button>
            ))}
          </div>
        )}
      </div>
      <div ref={ref} className="ms-flow-box">
        <FlowSvg data={data} rows={rows} mode={band ? 'all' : mode} width={width} focus={focus} onPick={onPick} band={band} />
      </div>
    </section>
  );
}
