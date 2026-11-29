import { expect, test } from 'vitest';
import html from '../../index.html?raw';
import { registerPrograms } from '../programs';
import uiCss from '../shared/ui/ui.css?raw';
import { launcherPrograms } from './registry';
import tokens from './tokens.css?raw';

const shellCss = import.meta.glob<string>('./*.css', { query: '?raw', import: 'default', eager: true });

/** `선택자 { … }` 블록 안의 --이름: 값 들. */
function tokenBlock(selector: string): Map<string, string> {
  const start = tokens.indexOf(`${selector} {`);
  expect(start, `${selector} 블록`).toBeGreaterThanOrEqual(0);
  const body = tokens.slice(start, tokens.indexOf('\n}', start));
  return new Map([...body.matchAll(/(--[\w-]+):\s*([^;]+);/g)].map((m) => [m[1], m[2].trim()]));
}

// 값이 색 글자(hex)를 품은 토큰. var() 만 섞은 토큰은 어두운 테마에서 저절로 따라간다.
const isColor = (v: string) => /#[0-9a-fA-F]{3,8}\b/.test(v);

test('Noto Sans KR is loaded from Google Fonts and is the font token', () => {
  expect(html).toContain('<link rel="preconnect" href="https://fonts.googleapis.com" />');
  expect(html).toContain('<link rel="preconnect" href="https://fonts.gstatic.com" crossorigin />');
  expect(html).toContain(
    '<link rel="stylesheet" href="https://fonts.googleapis.com/css2?family=Noto+Sans+KR:wght@400;500;700&display=swap" />',
  );
  expect(tokens).toContain('--font-sans: "Noto Sans KR", system-ui, sans-serif;');
  expect(tokens).not.toContain('Pretendard');
});

test('shell styles take colors, font sizes and fonts only from tokens', () => {
  const files = Object.entries(shellCss).filter(([f]) => !f.endsWith('tokens.css'));
  expect(files.map(([f]) => f).sort()).toEqual([
    './dock.css', './menubar.css', './mobile.css', './newProjectModal.css', './os.css', './overlays.css', './tablet.css', './workflowRibbon.css',
  ]);
  for (const [file, css] of [...files, ['ui.css', uiCss] as const]) {
    expect(css.length, file).toBeGreaterThan(0);
    expect(css, file).not.toMatch(/#[0-9a-fA-F]{3,8}\b|rgba?\(|hsla?\(/);
    expect(css, file).not.toMatch(/font-size:\s*[0-9]/);
    expect(css, file).not.toMatch(/font-family:(?!\s*var\()/);
  }
});

test('every color token has a dark theme value', () => {
  const light = tokenBlock(':root');
  const dark = tokenBlock(':root[data-theme="dark"]');
  const colors = [...light].filter(([, v]) => isColor(v)).map(([k]) => k);
  expect(colors.length).toBeGreaterThan(30);
  expect(colors.filter((k) => !dark.has(k))).toEqual([]);
});

test('menubar and Dock role tokens exist and the menubar is 48px', () => {
  const light = tokenBlock(':root');
  for (const k of ['--on-topbar-fg', '--on-topbar-muted', '--on-topbar-hover', '--on-topbar-fill', '--on-topbar-line', '--on-accent', '--menu-hover-bg', '--menu-shadow', '--dock-surface', '--dock-shadow', '--dock-tile'])
    expect(light.has(k), k).toBe(true);
  expect(light.get('--topbar-h')).toBe('48px');
});

test('every program has its own icon tone with gradient tokens in both themes', () => {
  registerPrograms();
  // tone 이 없으면 기본 slate(설정 프로그램). 타일은 Dock·전체 목록·찾기에만 보인다(noLauncher 는 따지지 않는다).
  const tones = launcherPrograms('admin').map((p) => p.tone ?? 'slate');
  expect(new Set(tones).size).toBe(tones.length);
  const light = tokenBlock(':root');
  const dark = tokenBlock(':root[data-theme="dark"]');
  for (const t of [...tones, 'slate']) {
    expect(shellCss['./os.css'], t).toContain(`.os-tone-${t} {`);
    for (const end of ['from', 'to']) {
      expect(light.has(`--tile-${t}-${end}`), `${t} ${end}`).toBe(true);
      expect(dark.has(`--tile-${t}-${end}`), `${t} ${end} dark`).toBe(true);
    }
  }
});

test('reduced motion turns off Dock magnification transitions and the launch bounce', () => {
  const dock = shellCss['./dock.css'];
  const reduced = dock.slice(dock.indexOf('@media (prefers-reduced-motion: reduce)'));
  expect(reduced).toContain('animation: none');
  expect(reduced).toContain('transition: none');
  expect(dock).toMatch(/@keyframes os-dock-bounce/);
});

const programCss = {
  ...import.meta.glob<string>('../programs/**/*.css', { query: '?raw', import: 'default', eager: true }),
  // 프로그램들이 같이 쓰는 화면(일정 도구 창 틀·간트 그림)도 같은 규칙.
  ...import.meta.glob<string>('../shared/**/*.css', { query: '?raw', import: 'default', eager: true }),
};

test('program styles never use a background token as a text color (unreadable in the dark theme)', () => {
  const files = Object.entries(programCss);
  expect(files.length).toBeGreaterThan(0);
  for (const [file, css] of files) expect(css, file).not.toMatch(/(?<![-\w])color:\s*var\(--bg-/);
});

/** WCAG 상대 밝기 대비. */
function contrast(a: string, b: string): number {
  const lum = (hex: string) => {
    const n = hex.replace('#', '');
    const full = n.length === 3 ? [...n].map((c) => c + c).join('') : n;
    const [r, g, b2] = [0, 2, 4].map((i) => parseInt(full.slice(i, i + 2), 16) / 255).map((c) => (c <= 0.03928 ? c / 12.92 : ((c + 0.055) / 1.055) ** 2.4));
    return 0.2126 * r + 0.7152 * g + 0.0722 * b2;
  };
  const [hi, lo] = [lum(a), lum(b)].sort((x, y) => y - x);
  return (hi + 0.05) / (lo + 0.05);
}

const uiCssFiles: Record<string, string> = { ...shellCss, ...programCss, 'ui.css': uiCss };

/** 흰 글자(var(--on-accent))를 얹는 채움 토큰: 같은 규칙 블록의 `background: var(--x)`. */
function filledTokens(): Set<string> {
  const found = new Set<string>();
  for (const css of Object.values(uiCssFiles)) {
    for (const [, body] of css.matchAll(/\{([^{}]*)\}/g)) {
      if (!/(?<![-\w])color:\s*var\(--on-accent\)/.test(body)) continue;
      const bg = /background(?:-color)?:\s*var\((--[\w-]+)\)\s*;/.exec(body);
      if (bg) found.add(bg[1]);
    }
  }
  return found;
}

test('white text on every filled tone reaches 4.5:1 in both themes', () => {
  const light = tokenBlock(':root');
  const dark = tokenBlock(':root[data-theme="dark"]');
  // 가리킴(hover) 채움은 글자색 규칙과 다른 블록에 있어 따로 적는다.
  const fills = new Set([...filledTokens(), '--accent-hover', '--danger-hover']);
  expect([...fills].sort()).toEqual(
    expect.arrayContaining(['--accent', '--danger', '--success-strong', '--warning-strong', '--neutral-strong']),
  );
  for (const block of [light, dark]) {
    const on = block.get('--on-accent') ?? light.get('--on-accent')!;
    for (const fill of fills) {
      const value = block.get(fill) ?? light.get(fill)!;
      expect(contrast(on, value), `${fill} ${value}`).toBeGreaterThanOrEqual(4.5);
    }
  }
});

test('every var(--name) used without a fallback is defined somewhere (an unknown name turns a background transparent) (U2)', () => {
  const defined = new Set<string>();
  for (const css of Object.values(uiCssFiles)) for (const [, name] of css.matchAll(/(--[\w-]+)\s*:/g)) defined.add(name);
  const missing = new Set<string>();
  for (const [file, css] of Object.entries(uiCssFiles)) {
    for (const [, name] of css.matchAll(/var\(\s*(--[\w-]+)\s*\)/g)) if (!defined.has(name)) missing.add(`${name} (${file})`);
  }
  expect([...missing].sort()).toEqual([]);
});

test('in the chat bar the pill buttons keep one line and only the model button shrinks (U3)', () => {
  const chat = programCss['../programs/chat/chat.css'];
  const rule = (sel: string) => {
    const i = chat.indexOf(`${sel} {`);
    expect(i, sel).toBeGreaterThanOrEqual(0);
    return chat.slice(i, chat.indexOf('}', i));
  };
  const pill = rule('.ch-bar > .ch-pill:not(.ch-picker)');
  expect(pill).toMatch(/white-space:\s*nowrap/);
  expect(pill).toMatch(/flex:\s*none/);
  expect(rule('.ch-bar > .ch-model-wrap')).toMatch(/min-width:\s*0/);
});
