// [다시 만들기] 확인 한 줄 — 도구 줄 아래(도구 줄 밖), 이름 있는 묶음. 다시 만들기는 서버가 양식의 항목마다 블록을 새로 만들어
// 본문을 통째로 바꾼다(service.regenerate_report → blocks_json 교체, 직접 입력 항목은 빈 글). 저장된 제목 · 기간 · 상태는 그대로다.
import Button from '../../shared/ui/Button';
import type { ReportDetail, ReportTemplateItem } from '../../shared/reports/reportsApi';

interface TemplateLists {
  current_project: ReportTemplateItem[];
  other_projects: ReportTemplateItem[];
  builtins: ReportTemplateItem[];
}

/** 다시 만들 때 서버가 쓸 양식의 이름 — service._resolve_template(본문 {}) 과 같은 차례: 보고서의 양식 → 이 일정의 그 주기
 *  기본 양식(목록은 기본 · 최근 고친 차례) → 기본 제공 양식. 목록에 없는 양식 id 면 보고서에 적힌 이름. */
export function regenTemplateName(report: ReportDetail, templates: TemplateLists): string {
  if (report.template_id !== null) {
    const own = [...templates.current_project, ...templates.other_projects].find((t) => t.id === report.template_id);
    return own?.name ?? report.template_name;
  }
  const projectDefault = templates.current_project.find((t) => t.is_default && t.cadence === report.cadence);
  return (projectDefault ?? templates.builtins.find((t) => t.cadence === report.cadence))?.name ?? report.template_name;
}

export function regenConfirmText(templateName: string): string {
  return (
    `지금 일정으로 다시 만듭니다(양식 「${templateName}」). 손으로 고친 글은 사라지고, 양식이 바뀌어 항목이 달라질 수 있습니다. ` +
    '에이전트가 고친 글도 새로 쓰고, 직접 입력 항목은 비웁니다. 저장된 제목·기간은 그대로입니다.'
  );
}

/** 처음 초점은 [취소]. Esc 도 취소. [다시 만들기]는 보통 단추라 Enter · Space 로 누른다. */
export default function RegenConfirm({ templateName, onConfirm, onCancel }: { templateName: string; onConfirm: () => void; onCancel: () => void }) {
  return (
    <div
      className="rp-regen-confirm"
      role="group"
      aria-label="다시 만들기 확인"
      onKeyDown={(e) => {
        if (e.key === 'Escape') {
          e.stopPropagation();
          onCancel();
        }
      }}
    >
      <span className="rp-regen-text">{regenConfirmText(templateName)}</span>
      <span className="rp-regen-btns">
        <Button variant="primary" onClick={onConfirm}>
          다시 만들기
        </Button>
        <Button onClick={onCancel} autoFocus>
          취소
        </Button>
      </span>
    </div>
  );
}
