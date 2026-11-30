// 초안 검토 창 바닥의 [내보내기…] — 내보내기 창(초안·인쇄용 PDF)을 연다. 저장된 초안은 서버가 거절하므로 끈다.
import { openExport } from '../../shared/export/open';
import Button from '../../shared/ui/Button';
import type { Review } from './reviewApi';

const SAVED_NO_EXPORT = '이미 저장된 초안입니다 — 저장된 일정에서 내보내세요';

export default function ExportButton({ data, session }: { data: Review; session: number | null }) {
  const saved = data.status === 'saved';
  return (
    <Button
      disabled={saved}
      title={saved ? SAVED_NO_EXPORT : undefined}
      onClick={() => openExport({ target: 'draft', format: 'pdf', draft: data.draft_id, session: session ?? undefined, from: '초안 검토' })}
    >
      내보내기…
    </Button>
  );
}
