import assert from 'node:assert/strict';
import { test } from 'node:test';
import { parseDepressionReport, submitDepressionAssessment } from '../src/lib/depression.js';
import { makeReport } from './report-fixture.js';

const reportMarkdown = '# Mental health screening report\n\n## Support\nSupport is available.\n';
const validResponse = { status: 'received', message: 'Report ready.', report: makeReport(), report_markdown: reportMarkdown };

test('accepts the score-free individual depression report with the PHQ-9 interpretation', () => {
  const result = parseDepressionReport(validResponse);
  assert.equal(result.report.mode, 'individual_depression');
  assert.equal(result.report.results[0].band, 'Mild');
  assert.equal(result.reportMarkdown, reportMarkdown);
  assert.deepEqual(result.report.layout.map(section => section.title), [
    'Mental Health Assessment Overview',
    'Emotional and Psychological Well-being',
    'Areas of Concern',
    'How These Experiences May Affect Daily Life',
    'Personalized Recommendations',
    'When to Seek Professional Support',
    'Evidence and References',
  ]);
});

test('accepts an under-18 support-only report and rejects included interpretation', () => {
  const report = makeReport('individual_depression', 'not_available');
  assert.equal(parseDepressionReport({ status: 'received', report, report_markdown: reportMarkdown }).report.status, 'not_available');
  assert.throws(() => parseDepressionReport({
    status: 'received', report: { ...report, results: makeReport().results }, report_markdown: reportMarkdown,
  }), { kind: 'response' });
});

test('rejects missing, wrong-mode, malformed, raw-score, or numbered report text', () => {
  const invalid = [
    null,
    {},
    { ...validResponse, status: 'error' },
    { ...validResponse, report: makeReport('all_in_one') },
    { ...validResponse, report: { ...makeReport(), results: [{ ...makeReport().results[0], total_score: 7 }] } },
    { ...validResponse, report: { ...makeReport(), layout: makeReport().layout.map((item, i) => i === 2 ? { ...item, claims: [{ text: 'Your score was 7.', sources: [] }] } : item) } },
  ];
  for (const payload of invalid) assert.throws(() => parseDepressionReport(payload), { kind: 'response' });
});

test('submits to the depression endpoint and returns only the score-free report', async (t) => {
  const payload = { phq9_responses: Array(9).fill(0), gad7_responses: Array(7).fill(0), context_answers: {} };
  const fetch = t.mock.method(globalThis, 'fetch', async () => new Response(JSON.stringify(validResponse), { status: 200 }));
  assert.equal((await submitDepressionAssessment(payload)).report.mode, 'individual_depression');
  const [url, options] = fetch.mock.calls[0].arguments;
  assert.equal(url, '/api/depression/submit');
  assert.equal(options.method, 'POST');
  assert.equal(options.cache, 'no-store');
  assert.deepEqual(JSON.parse(options.body), payload);
});

test('requires backend-rendered Markdown and preserves the explicit consent boolean', async (t) => {
  assert.throws(() => parseDepressionReport({ ...validResponse, report_markdown: '' }), { kind: 'response' });
  const payload = { phq9_responses: Array(9).fill(0), gad7_responses: Array(7).fill(0), context_answers: {}, external_llm_consent: true };
  const fetch = t.mock.method(globalThis, 'fetch', async () => new Response(JSON.stringify(validResponse), { status: 200 }));
  await submitDepressionAssessment(payload);
  assert.deepEqual(JSON.parse(fetch.mock.calls[0].arguments[1].body), payload);
});

test('handles HTTP, malformed response, and network errors without exposing service details', async (t) => {
  const fetch = t.mock.method(globalThis, 'fetch');
  fetch.mock.mockImplementation(async () => new Response('{"detail":"private-sentinel"}', { status: 422 }));
  await assert.rejects(submitDepressionAssessment({}), error => error.kind === 'validation' && !error.message.includes('private-sentinel'));
  fetch.mock.mockImplementation(async () => new Response('{}', { status: 200 }));
  await assert.rejects(submitDepressionAssessment({}), { kind: 'response' });
  fetch.mock.mockImplementation(async () => { throw new Error('private-sentinel'); });
  await assert.rejects(submitDepressionAssessment({}), error => error.kind === 'network' && !error.message.includes('private-sentinel'));
});

test('Depression page uses the imported context question definition for completion checks', async () => {
  const page = await (await import('node:fs/promises')).readFile(
    new URL('../src/pages/DepressionAssessment.jsx', import.meta.url), 'utf8',
  );
  assert.match(page, /import \{ CONTEXT_QUESTIONS,[^}]+\} from '\.\.\/lib\/questionnaireContent\.js'/);
  assert.match(page, /CONTEXT_QUESTIONS\.every\(\(\{ key, choices \}\) => choices\.includes\(contextAnswers\[key\]\)\)/);
  assert.doesNotMatch(page, /\bcontextQuestions\b/);
});
