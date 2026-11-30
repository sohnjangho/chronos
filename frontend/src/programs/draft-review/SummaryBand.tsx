// 초안 검토 창의 요약 띠(DraftReview 에서 나눔).
import type { Review } from './reviewApi';

/** 요약 띠: 완료 예정(전 → 후) · 작업 수(초안 작업 중 남은 수/초안 작업 수, 켠 제안은 따로) · 못 박은 날짜 · 지킬 수 없는 날짜 · 크리티컬. */
export default function SummaryBand({ data }: { data: Review }) {
  const s = data.summary;
  const proposed = data.rows.filter((r) => r.proposed).length; // 서버 count 에는 켠 제안 작업이 들고 base_count 에는 들지 않는다
  const shift = s.finish_shift === 0 ? '' : ` (${Math.abs(s.finish_shift)}일 ${s.finish_shift < 0 ? '당겨짐' : '밀림'})`;
  return (
    <div className="dr-sum" role="group" aria-label="요약">
      <span>
        완료 예정 {s.base_finish !== s.finish && <s className="dr-old">{s.base_finish}</s>} <b>{s.finish}</b>
        {shift}
      </span>
      <span>{`작업 ${s.count - proposed}/${s.base_count}${proposed ? ` + 제안 ${proposed}` : ''}`}</span>
      <span>{`못 박은 날짜 ${s.pinned}`}</span>
      <span className={s.unmet ? 'is-danger' : undefined}>{`지킬 수 없는 날짜 ${s.unmet}`}</span>
      <span>{`크리티컬 ${s.critical}`}</span>
    </div>
  );
}
