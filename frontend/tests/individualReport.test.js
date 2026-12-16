import assert from 'node:assert/strict';
import { readFile } from 'node:fs/promises';
import { test } from 'node:test';
import { individualReport } from './individual-report-fixture.js';
import { parseIndividualReport } from '../src/lib/individualReport.js';

test('accepts complete score-free reports and rejects incomplete or malformed reports', () => {
  const report = individualReport('academic_anxiety', 'Mild Anxiety');
  assert.equal(parseIndividualReport(report, '# Report', 'academic_anxiety'), report);
  assert.throws(() => parseIndividualReport({ ...report, sections: [] }, '# Report', 'academic_anxiety'));
  assert.throws(() => parseIndividualReport({ ...report, module: 'bipolar' }, '# Report', 'academic_anxiety'));
  const numeric = individualReport('academic_anxiety', 'Mild Anxiety');
  numeric.sections[2].text = 'Classifier confidence was 0.9';
  assert.throws(() => parseIndividualReport(numeric, '# Report', 'academic_anxiety'));
});

test('report displays use a shared seven-section component for the model modules', async () => {
  const pages = await Promise.all(['AnxietyAssessment.jsx', 'BipolarAssessment.jsx', 'SchizophreniaAssessment.jsx']
    .map(name => readFile(new URL(`../src/pages/${name}`, import.meta.url), 'utf8')));
  assert.ok(pages.every(page => page.includes('<IndividualReport')));
  const component = await readFile(new URL('../src/components/IndividualReport.jsx', import.meta.url), 'utf8');
  assert.match(component, /Print \/ Save as PDF/);
  assert.match(component, /Download report/);
});
