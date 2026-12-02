// [다시 만들기] 확인 한 줄 — 도구 줄 아래(도구 줄 밖), 이름 있는 묶음. 다시 만들기는 서버가 양식의 항목마다 블록을 새로 만들어
// 본문을 통째로 바꾼다(service.regenerate_report → blocks_json 교체, 직접 입력 항목은 빈 글). 저장된 제목 · 기간 · 상태는 그대로다.
import { useId } from 'react';
import Button from '../../shared/ui/Button';
import type { ReportDetail, ReportTemplateItem } from '../../shared/reports/reportsApi';

interface TemplateLists {
  current_project: ReportTemplateItem[];
  other_projects: ReportTemplateItem[];
  builtins: ReportTemplateItem[];
}

/** 다시 만들 때 서버가 쓸 양식의 이름 — service._resolve_template(본문 {}) 과 같은 차례: 보고서의 양식 → 이 일정의 그 주기
 *  기본 양식(목록은 기본 · 최근 고친 차례) → 기본 제공 양식. 보고서의 양식 id 가 받은 목록에 없으면(지워짐 — 서버는 404)
 *  null. 목록을 아직 받지 않았으면(기본 제공 양식도 없음) 보고서에 적힌 이름. */
export function regenTemplateName(report: ReportDetail, templates: TemplateLists): string | null {
  if (report.template_id !== null) {
    const own = [...templates.current_project, ...templates.other_projects].find((t) => t.id === report.template_id);
    if (own) return own.name;
    return templates.builtins.length > 0 ? null : report.template_name;
  }
  const projectDefault = templates.current_project.find((t) => t.is_default && t.cadence === report.cadence);
  return (projectDefault ?? templates.builtins.find((t) => t.cadence === report.cadence))?.name ?? report.template_name;
}

export const REGEN_GONE_TEXT = '이 보고서의 양식이 지워져 다시 만들 수 없습니다.';

/** 이름 뒤의 「(으)로」: 끝 글자가 받침 없는 한글이거나 ㄹ 받침이면 「로」, 그 밖(다른 받침 · 한글이 아닌 글자 · 빈 이름)은 「으로」. */
export function roParticle(name: string): string {
  const code = name.charCodeAt(name.length - 1) - 0xac00;
  if (!(code >= 0 && code <= 0xd7a3 - 0xac00)) return '으로';
  const final = code % 28; // 0 = 받침 없음, 8 = ㄹ
  return final === 0 || final === 8 ? '로' : '으로';
}

/** 다시 만들기가 사라지게 하는 것(rulings R-22) — 고친 글(손 · 에이전트) · 직접 입력 항목의 글(빈 글로) · 만들 때 적은 추가 메모
 *  (저장되지 않아 다시 넣지 않음). 저장된 제목 · 기간은 남는다. */
export function regenConfirmText(templateName: string): string {
  return `지금 일정과 양식 「${templateName}」${roParticle(templateName)} 다시 만듭니다. 고친 글, 직접 입력한 글, 만들 때 적은 추가 메모는 사라집니다. 제목·기간은 그대로입니다.`;
}

interface Props {
  templateName: string | null; // null = 양식이 지워져 다시 만들 수 없음
  busy: boolean;
  onConfirm: () => void;
  onCancel: () => void;
}

/** 처음 초점은 [취소](양식이 지워졌으면 [닫기]). Esc 도 취소. [다시 만들기]는 보통 단추라 Enter · Space 로 누르고, 창이 다른 일로
 *  바쁜 동안에는 꺼진다. 경고 글은 묶음의 설명(aria-describedby)이라 초점이 들어올 때 함께 읽힌다. */
export default function RegenConfirm({ templateName, busy, onConfirm, onCancel }: Props) {
  const textId = useId();
  return (
    <div
      className="rp-regen-confirm"
      role="group"
      aria-label="다시 만들기 확인"
      aria-describedby={textId}
      onKeyDown={(e) => {
        if (e.key === 'Escape') {
          e.stopPropagation();
          onCancel();
        }
      }}
    >
      <span id={textId} className="rp-regen-text">
        {templateName === null ? REGEN_GONE_TEXT : regenConfirmText(templateName)}
      </span>
      <span className="rp-regen-btns">
        {templateName === null ? (
          <Button onClick={onCancel} autoFocus>
            닫기
          </Button>
        ) : (
          <>
            <Button variant="primary" onClick={onConfirm} disabled={busy}>
              다시 만들기
            </Button>
            <Button onClick={onCancel} autoFocus>
              취소
            </Button>
          </>
        )}
      </span>
    </div>
  );
}
