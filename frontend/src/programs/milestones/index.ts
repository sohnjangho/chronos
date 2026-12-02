import { lazy } from 'react';
import { glyph } from '../../os/glyph';
import type { ProgramManifest } from '../../os/registry';

// 「마일스톤」 마일스톤 추적 — 마일스톤 기한을 지키고 있는지(마일스톤 읽기 API — 서버 계산). params: id(일정, 없으면 OS 의 지금 일정).
const manifest: ProgramManifest = {
  id: 'milestones',
  name: '마일스톤',
  tone: 'plum',
  kind: 'work',
  defaultSize: { w: 1600, h: 900 },
  icon: glyph('M12 3.5 18.5 10 12 16.5 5.5 10Z', 'M3.5 20.5h17'),
  component: lazy(() => import('./Milestones')),
};

export default manifest;
