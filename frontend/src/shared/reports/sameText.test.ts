// 보고서(서버)가 쓰는 글과 그 자료의 창이 쓰는 글이 같은 꼴인지 — 서버 시험이 같은 고정 자료를 읽는다.
import { expect, test } from 'vitest';
import type { Cond, CondView } from '../../programs/conditions/condApi';
import { condLabel } from '../../programs/conditions/labels';
import { days } from '../progress/format';
import COND_LABELS from './__fixtures__/cond_labels.json';
import SIGNED_DAYS from './__fixtures__/signed_days.json';

// 서버 fmt.signed_days 와 같은 고정 자료(test_report_plan_variance.py)
test.each(SIGNED_DAYS as [number, string][])('공정률 창의 일수 글 days(%j) 는 %j', (n, text) => {
  expect(days(n)).toBe(text);
});

// 서버 condition_check.cond_label 과 같은 고정 자료(test_report_condition_check.py)
test.each(COND_LABELS.cases as [Partial<Cond>, string][])('조건 창의 이름표 condLabel(%j) 는 %j', (cond, label) => {
  expect(condLabel(cond as Cond, COND_LABELS.resources as CondView['resources'])).toBe(label);
});
