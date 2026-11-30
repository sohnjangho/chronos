// S-커브 카드: 계획 누적(실선) · 실적 누적(굵은 실선, Data Date 까지) · 예측(점선, Data Date 부터 — 지금 저장된 일정의 계산이라
// 승인해 반영한 지연만 들어 있다. 기록만 한 열린 지연은 창 위 띠로 따로 보인다)
// · 주간(월간) 계획·실적 막대(오른쪽 눈금) · Data Date 세로선. 점·값은 모두 서버 값이다.
import { CurveSvg, legend, periodWord } from '../../shared/progress/CurveSvg';
import type { ProgressData } from '../../shared/progress/progressApi';
import { useWidth } from './useWidth';

export const CURVE_H = 270;

export default function SCurve({ data }: { data: ProgressData }) {
  const { ref, width } = useWidth<HTMLDivElement>(720);
  return (
    <section className="pg-card pg-curve-card" aria-label="S-커브">
      <div className="pg-card-head">
        <h3 className="pg-card-title">{`공정률 — 누적(선)과 ${periodWord(data.unit)}(막대)`}</h3>
        <ul className="pg-legend">
          {legend(data.unit).map(([text, cls]) => (
            <li key={cls}><span className={`pg-swatch ${cls}`} />{text}</li>
          ))}
        </ul>
      </div>
      <div ref={ref} className="pg-curve-box">
        {data.curve.length ? <CurveSvg data={data} width={width} height={CURVE_H} /> : <p className="pg-empty">Plan 이 없어 곡선을 그릴 수 없습니다.</p>}
      </div>
    </section>
  );
}
