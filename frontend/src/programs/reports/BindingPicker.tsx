// 양식 항목의 연결 자료 고르개 — 서버 등록부의 묶음(<optgroup>). 이 화면이 모르는 값(등록부를 못 읽었거나 목록에 없음)은
// 서버가 아는 연결 자료일 수 있으므로: 처음 값을 이 편집 동안 옵션으로 남기고(되돌릴 수 있게), 그 값에서 다른 값으로 바꿀 때는
// 확인 한 줄을 거친다. 아무것도 바꾸지 않고 저장하면 값은 그대로다.
import { useState } from 'react';
import Button from '../../shared/ui/Button';
import { UNKNOWN_LABEL, bindingGroups, bindingKindOf, bindingLabel, isKnownBinding } from '../../shared/reports/bindings';
import type { TemplateSection } from '../../shared/reports/reportsApi';
import { UnknownBinding } from './ReportBlockBody';

type Patch = Pick<TemplateSection, 'data_binding' | 'block_kind'>;

export default function BindingPicker({ sec, disabled, onPick }: { sec: TemplateSection; disabled: boolean; onPick: (p: Patch) => void }) {
  // 처음 본 값이 모르는 값이면 그 값과 종류를 기억한다(카드가 살아 있는 동안 — 저장한 뒤에도 같은 양식이면 남는다)
  const [origin] = useState<Patch | null>(() =>
    isKnownBinding(sec.data_binding) ? null : { data_binding: sec.data_binding, block_kind: sec.block_kind },
  );
  const [want, setWant] = useState<string | null>(null);
  const known = isKnownBinding(sec.data_binding);
  // 모르는 값의 옵션 — 등록부가 나중에 와서 알게 된 값은 묶음 안의 옵션 하나로만(같은 value 둘을 두지 않는다)
  const unknownIds = [...new Set([origin?.data_binding, sec.data_binding].filter((v): v is string => !!v && !isKnownBinding(v)))];

  const pick = (id: string) => {
    if (origin && id === origin.data_binding) onPick(origin);
    else if (!known) setWant(id); // 모르는 값에서 떠날 때는 묻는다
    else onPick({ data_binding: id, block_kind: bindingKindOf(id) });
  };

  return (
    <>
      <select className="rp-sec-select" aria-label={`${sec.heading} 연결 자료`} disabled={disabled} value={sec.data_binding} onChange={(e) => pick(e.target.value)}>
        {unknownIds.map((id) => (
          <option key={id} value={id}>{`? ${UNKNOWN_LABEL}(${id})`}</option>
        ))}
        {bindingGroups().map((g) => (
          <optgroup key={g.group} label={g.group}>
            {g.items.map((opt) => (
              <option key={opt.id} value={opt.id}>
                {opt.label}
              </option>
            ))}
          </optgroup>
        ))}
      </select>
      {!known && <UnknownBinding id={sec.data_binding} tail="연결 자료 목록을 읽지 못했거나 목록에 없습니다. 저장하면 그대로 남습니다" />}
      {want !== null && (
        <div className="rp-unknown" role="group" aria-label="연결 자료 바꾸기 확인">
          <span>{`「${bindingLabel(want)}」(으)로 바꿉니다 — 저장하면 원래 연결 자료(${sec.data_binding})는 이 양식에서 빠집니다`}</span>
          <span className="rp-sec-ctrls">
            <Button
              onClick={() => {
                onPick({ data_binding: want, block_kind: bindingKindOf(want) });
                setWant(null);
              }}
            >
              바꾸기
            </Button>
            <Button onClick={() => setWant(null)}>그대로 두기</Button>
          </span>
        </div>
      )}
    </>
  );
}
