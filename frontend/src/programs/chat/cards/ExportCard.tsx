// 내보내기 준비 카드(card:export_ready — backend/app/tools/out/prepare_export.py). 파일은 아직 나가지 않았다:
// [미리보기 열기]는 내보내기 창을 그 대상·형식으로 열 뿐이고(메시지를 보내지 않아 답하는 중에도 눌린다), 내용은 창이 지금 일정에서 다시 계산한다.
// 못 하는 조합이면 서버가 준 까닭과 되는 형식을 보이고, 단추는 되는 첫 형식으로 연다. 일정 이름·까닭은 글로만 그린다.
import { FORMATS, openExport, TARGETS, type Format, type Target } from '../../../shared/export/open';
import Badge from '../../../shared/ui/Badge';
import Button from '../../../shared/ui/Button';
import { asList, asNum, asText, Card, type CardProps } from './Card';
import './cards2.css';

/** 서버 export.book.FORMAT_LABEL 과 같은 이름. */
const FORMAT_LABEL: Record<Format, string> = { xlsx: '엑셀', pdf: '인쇄용 PDF', original: '원본 양식', docx: 'Word' };
const OPEN_AS: Record<Format, string> = { xlsx: '엑셀로 열기', pdf: '인쇄용 PDF로 열기', original: '원본 양식으로 열기', docx: 'Word로 열기' };
const NOT_YET = '아직 나가지 않았습니다 — 미리보기를 보고 내려받으세요';
const CHANGE_HINT = '대상·형식은 창에서 바꿀 수 있습니다';

const oneOf = <T extends string>(list: readonly T[], v: unknown): T | null => ((list as readonly unknown[]).includes(v) ? (v as T) : null);

/** 「작업 n개」 + 원본 양식이면 「 · 바뀌는 칸 n개」. */
function summary(activities: number | null, changed: number | null): string {
  return [activities !== null && `작업 ${activities}개`, changed !== null && `바뀌는 칸 ${changed}개`].filter(Boolean).join(' · ');
}

export default function ExportCard({ data }: CardProps) {
  const target = oneOf<Target>(TARGETS, data.target);
  const asked = oneOf<Format>(FORMATS, data.format);
  const ready = data.ready === true;
  const available = asList(data.available).map((f) => oneOf<Format>(FORMATS, f)).filter((f): f is Format => f !== null);
  const format = ready ? asked : (available[0] ?? null);
  const version = asNum(data.version);
  const name = asText(data.name);
  const sums = summary(asNum(data.activities), asNum(data.changed_cells));
  const open = () => {
    if (target === null || format === null) return;
    openExport({
      scheduleId: asNum(data.schedule_id) ?? undefined, target, format,
      draft: asNum(data.draft_id) ?? undefined, report: asNum(data.report_id) ?? undefined, from: '대화',
    });
  };
  return (
    <Card title="내보내기 준비" tone={ready ? undefined : 'warn'} extra={<Badge tone="warning">아직 안 나감</Badge>}>
      <p className="ch-card-title ch-wrap">{`${asText(data.target_label)} · ${asText(data.format_label)}`}</p>
      {name && <p className="ch-muted ch-wrap">{version !== null ? `${name} · v${version}` : name}</p>}
      {sums && <p className="ch-wrap">{sums}</p>}
      {!ready && asText(data.reason) && <p className="ch-error ch-wrap">{asText(data.reason)}</p>}
      {!ready && available.length > 0 && <p className="ch-wrap">{`되는 형식: ${available.map((f) => FORMAT_LABEL[f]).join(' · ')}`}</p>}
      {target !== null && format !== null && (
        <div className="ch-actions">
          <Button variant="primary" onClick={open}>
            {ready ? '미리보기 열기' : OPEN_AS[format]}
          </Button>
        </div>
      )}
      {ready && <p className="ch-muted ch-wrap">{NOT_YET}</p>}
      <p className="ch-muted ch-wrap">{CHANGE_HINT}</p>
    </Card>
  );
}
