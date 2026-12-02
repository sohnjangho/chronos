// 보고서(서버)가 쓰는 글과 그 자료의 창이 쓰는 글이 같은 꼴인지 — 서버 시험이 같은 고정 자료를 읽는다.
import { createElement } from 'react';
import { render, screen } from '@testing-library/react';
import { expect, test } from 'vitest';
import KpiRow from '../../programs/progress/KpiRow';
import type { Cond, CondView } from '../../programs/conditions/condApi';
import { condLabel } from '../../programs/conditions/labels';
import { days } from '../progress/format';
import { P } from '../progress/testKit';
import DEADLINE_FLOAT from './__fixtures__/deadline_float.json';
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

// 서버 fmt.deadline_margin 과 같은 고정 자료(test_report_plan_variance.py) — 공정률 창 위 띠의 「· 준공 여유 n일」 · 「· 기한 넘김 n일」
test.each(DEADLINE_FLOAT as [number, string, string][])('공정률 창의 기한 여유 %j 는 %j %j', (n, label, value) => {
  const data = { ...P, finish: { ...P.finish, deadline: '2027-04-09', deadline_float: n } };
  render(createElement(KpiRow, { data, planStart: null }));
  expect(screen.getByText(`· ${label} ${value}`)).toBeInTheDocument();
});
