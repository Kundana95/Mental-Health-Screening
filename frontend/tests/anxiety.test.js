import assert from 'node:assert/strict';
import { test } from 'node:test';
import { individualReport } from './individual-report-fixture.js';
import {
  ANXIETY_CATEGORIES,
  ANXIETY_CHOICES,
  ANXIETY_QUESTIONS,
  analyzeAnxiety,
  validateAnxietyResponses,
} from '../src/lib/anxiety.js';

test('defines seven feature questions and a 0–3 response mapping', () => {
  assert.equal(ANXIETY_QUESTIONS.length, 7);
  assert.deepEqual(ANXIETY_CHOICES.map(({ value }) => value), [0, 1, 2, 3]);
  assert.equal(validateAnxietyResponses([0, 1, 2, 3, 0, 1, 2]), '');
});

test('rejects incomplete and invalid response arrays', () => {
  for (const answers of [null, [0, 1, 2, 3, 0, 1], [0, 1, 2, 3, 0, 1, 4], [0, 1, 2, 3, 0, 1, true], [0, 1, 2, 3, 0, 1, '2']]) {
    assert.ok(validateAnxietyResponses(answers));
  }
});

test('submits seven unchanged responses and accepts an available category', async (t) => {
  const responses = [0, 1, 2, 3, 0, 1, 2];
  const report = individualReport('academic_anxiety', 'Moderate Anxiety');
  const fetch = t.mock.method(globalThis, 'fetch', async () => new Response(JSON.stringify({ category: 'Moderate Anxiety', limitations: ['not displayed'], report, report_markdown: '# Synthetic report' }), { status: 200 }));
  const analysis = await analyzeAnxiety(responses, { ageGroup: '18–24', externalLLMConsent: true });
  assert.equal(analysis.category, 'Moderate Anxiety');
  assert.equal(analysis.report.module, 'academic_anxiety');
  assert.equal(analysis.reportMarkdown, '# Synthetic report');
  const [url, options] = fetch.mock.calls[0].arguments;
  assert.equal(url, '/api/anxiety/analyze');
  assert.equal(options.method, 'POST');
  assert.equal(options.cache, 'no-store');
  assert.deepEqual(JSON.parse(options.body), { responses, context: {}, age_group: '18–24', external_llm_consent: true });
});

test('sends optional academic context separately from the seven model responses', async (t) => {
  const report = individualReport('academic_anxiety', 'Mild Anxiety');
  const context = { reason: 'A recent academic situation prompted me', impact: 'Studies or work' };
  const fetch = t.mock.method(globalThis, 'fetch', async () => new Response(JSON.stringify({
    category: 'Mild Anxiety', report, report_markdown: '# Synthetic report',
  }), { status: 200 }));
  await analyzeAnxiety([0, 1, 2, 3, 0, 1, 2], { context });
  assert.deepEqual(JSON.parse(fetch.mock.calls[0].arguments[1].body), {
    responses: [0, 1, 2, 3, 0, 1, 2], context, age_group: null, external_llm_consent: false,
  });
});

test('invalid answers never reach the API and service errors stay generic', async (t) => {
  const fetch = t.mock.method(globalThis, 'fetch');
  await assert.rejects(analyzeAnxiety([0]), { kind: 'validation' });
  assert.equal(fetch.mock.callCount(), 0);

  for (const body of [
    new Response('{"detail":"private-sentinel"}', { status: 422 }),
    new Response('{"detail":"private-sentinel"}', { status: 503 }),
    new Response('{"category":"unknown"}', { status: 200 }),
    new Response('not json', { status: 200 }),
  ]) {
    fetch.mock.mockImplementation(async () => body);
    await assert.rejects(analyzeAnxiety([0, 1, 2, 3, 0, 1, 2]), (error) => {
      assert.ok(!error.message.includes('private-sentinel'));
      return true;
    });
  }
  assert.deepEqual(ANXIETY_CATEGORIES, ['Minimal Anxiety', 'Mild Anxiety', 'Moderate Anxiety', 'Severe Anxiety']);
});
