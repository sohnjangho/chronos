import { lazy } from 'react';
import { glyph } from '../../os/glyph';
import type { ProgramManifest } from '../../os/registry';

// params: id(초안) · session(그 초안을 만든 대화). 대화의 결과 카드 [초안 검토]로만 연다(Dock·전체 목록·찾기에 없다).
const manifest: ProgramManifest = {
  id: 'draft-review',
  name: '초안 검토',
  kind: 'system',
  noLauncher: true,
  defaultSize: { w: 1400, h: 860 },
  icon: glyph('M6 4.5h8l4 4V19a1.5 1.5 0 0 1-1.5 1.5h-10A1.5 1.5 0 0 1 5 19V6a1.5 1.5 0 0 1 1-1.5z', 'M14 4.5V8.5h4', 'M8.5 12.5l2 2 4-4', 'M8.5 17h7'),
  component: lazy(() => import('./DraftReview')),
};

export default manifest;
