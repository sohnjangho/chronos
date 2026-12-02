import { act, renderHook } from '@testing-library/react';
import { expect, test } from 'vitest';
import { backward, defaultRange, usePeriodDraft } from './periodDraft';

test('defaultRange is the calendar month or quarter of the data date', () => {
  expect(defaultRange('2027-03-25', 'monthly')).toEqual({ start: '2027-03-01', end: '2027-03-31' });
  expect(defaultRange('2028-02-10', 'monthly').end).toBe('2028-02-29');
  expect(defaultRange('2027-05-10', 'quarterly')).toEqual({ start: '2027-04-01', end: '2027-06-30' });
  expect(defaultRange('2027-12-31', 'quarterly')).toEqual({ start: '2027-10-01', end: '2027-12-31' });
  expect(defaultRange(null, 'monthly')).toEqual({ start: '', end: '' });
});

test('backward is true only when both dates are given and the end is earlier', () => {
  expect(backward('2027-03-20', '2027-03-10')).toBe(true);
  expect(backward('2027-03-10', '2027-03-10')).toBe(false);
  expect(backward('2027-03-10', '2027-03-20')).toBe(false);
  expect(backward('', '2027-03-10')).toBe(false);
  expect(backward('2027-03-10', '')).toBe(false);
});

test('usePeriodDraft starts empty, keeps typed dates when the cadence changes, and reset clears them', () => {
  const { result, rerender } = renderHook(({ c }: { c: 'monthly' | 'quarterly' }) => usePeriodDraft('2027-06-01', c), {
    initialProps: { c: 'monthly' as 'monthly' | 'quarterly' },
  });
  expect(result.current).toMatchObject({ start: '', end: '', hint: { start: '2027-06-01', end: '2027-06-30' } });
  act(() => result.current.setStart('2027-06-05'));
  act(() => result.current.setEnd('2027-06-02'));
  expect(result.current.isBackward).toBe(true);
  rerender({ c: 'quarterly' });
  expect(result.current).toMatchObject({ start: '2027-06-05', end: '2027-06-02', hint: { start: '2027-04-01', end: '2027-06-30' } });
  act(() => result.current.reset());
  expect(result.current).toMatchObject({ start: '', end: '', isBackward: false });
});
