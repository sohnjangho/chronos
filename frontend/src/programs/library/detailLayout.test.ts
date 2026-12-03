import { expect, test } from 'vitest';
import { computeDetailLayout } from './detailLayout';

test('wide window keeps the preferred width and the facet column', () => {
  expect(computeDetailLayout(1900, true, 440)).toEqual({ mode: 'side', facetsShown: true, detailWidth: 440, availWidth: 1900 - 210 - 5 - 260 });
});

test('detail width is clamped to what the window can give', () => {
  // 820 - 210 - 5 - 260 = 345
  expect(computeDetailLayout(820, true, 440)).toEqual({ mode: 'side', facetsShown: true, detailWidth: 345, availWidth: 345 });
});

test('facet column folds first when the three parts cannot fit', () => {
  // 700: with facets 225 < 280, without 435
  expect(computeDetailLayout(700, true, 440)).toEqual({ mode: 'side', facetsShown: false, detailWidth: 435, availWidth: 435 });
});

test('falls back to a single pane when even the narrowest detail does not fit', () => {
  expect(computeDetailLayout(390, true, 440).mode).toBe('single');
  expect(computeDetailLayout(540, false, 440).mode).toBe('single');
  expect(computeDetailLayout(545, false, 440)).toEqual({ mode: 'side', facetsShown: false, detailWidth: 280, availWidth: 280 });
});

test('a smaller preference is never enlarged', () => {
  expect(computeDetailLayout(1180, false, 300).detailWidth).toBe(300);
});
