import { lazy } from 'react';
import { glyph } from '../../os/glyph';
import type { ProgramManifest } from '../../os/registry';

// params: shared/export/open.ts 의 exportParams(id(일정) · target · format · step · draft · session · report · base · other …).
// 간트·스케줄표·CPM·공정률·보고서·비교·초안 검토 창의 단추와 대화 카드로 연다(Dock·전체 목록·찾기에 없다).
const manifest: ProgramManifest = {
  id: 'export',
  name: '내보내기',
  kind: 'system',
  noLauncher: true,
  defaultSize: { w: 1500, h: 900 },
  icon: glyph('M12 4v11', 'M7.5 10.5 12 15l4.5-4.5', 'M5 15.5V19a1.5 1.5 0 0 0 1.5 1.5h11A1.5 1.5 0 0 0 19 19v-3.5'),
  component: lazy(() => import('./Export')),
};

export default manifest;
