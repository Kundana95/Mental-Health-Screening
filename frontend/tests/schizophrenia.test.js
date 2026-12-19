import assert from 'node:assert/strict';
import { readFile } from 'node:fs/promises';
import { test } from 'node:test';
import { individualReport } from './individual-report-fixture.js';
import { analyzeText, CLASSIFICATION_COPY, countTextWords, validateText } from '../src/lib/schizophrenia.js';

const VALID_TEXT = 'This synthetic screening passage includes fifteen words for testing the standalone text analysis endpoint safely.';

test('shows the requested message for each existing classification', () => {
  assert.equal(CLASSIFICATION_COPY.schizophrenia_community, 'Text resembles schizophrenia.');
  assert.equal(CLASSIFICATION_COPY.general_community, 'Text does not resemble schizophrenia.');
});

test('keeps the text form visible above the inline result and resets it on retake', async () => {
  const page = await readFile(new URL('../src/pages/SchizophreniaAssessment.jsx', import.meta.url), 'utf8');
  const formStart = page.indexOf('<form onSubmit={handleSubmit}');
  const formEnd = page.indexOf('</form>', formStart);
  const resultStart = page.indexOf('{showResults && <section className="screening-results"', formEnd);

  assert.ok(formStart >= 0, 'the text form should be rendered');
  assert.ok(formEnd > formStart, 'the form should stay mounted rather than being replaced');
  assert.ok(resultStart > formEnd, 'the result should follow the input form inline');
  assert.match(page, /value=\{text\}/, 'the submitted text should remain visible in the input');
  assert.match(page, /function reset\(\)\s*\{[\s\S]*?setText\(''\);[\s\S]*?clearResults\(\);/, 'reset should clear text and results');
  assert.match(page, /function clearResults\(\)\s*\{\s*setTextState\(null\);\s*setEegState\(null\);/, 'reset should clear both classifier results');
  assert.doesNotMatch(page, /IndividualContextForm/);
  assert.match(page, /type="submit" disabled=\{busy \|\| Boolean\(textError\)\}/);
  assert.equal((page.match(/expectedModule="schizophrenia_(?:text|eeg)" printOnly/g) || []).length, 2);
  assert.match(page, /Retake Screening/);
  assert.match(page, /body\.append\('external_llm_consent', 'false'\)/);
  assert.match(page, /<EegReportDetails result=\{eegState\.value\}/);
});

test('requires 15 words and keeps the Python-compatible Unicode character limit', () => {
  for (const text of ['', ' \n\t', null, 42]) assert.ok(validateText(text));
  const short = VALID_TEXT.split(' ').slice(0, 14).join('\u00a0') + ' ...';
  assert.equal(countTextWords(short), 14);
  assert.equal(validateText(short), 'Please enter at least 15 words for text screening.');
  assert.equal(countTextWords(VALID_TEXT), 15);
  const atLimit = VALID_TEXT + '🌿'.repeat(4000 - VALID_TEXT.length);
  assert.equal(validateText(atLimit), '');
  assert.ok(validateText(atLimit + '🌿'));
});

test('invalid text never reaches the network', async (t) => {
  const fetch = t.mock.method(globalThis, 'fetch', async () => { throw new Error('Should not be called'); });
  await assert.rejects(analyzeText('  '), { kind: 'validation' });
  assert.equal(fetch.mock.callCount(), 0);
});

test('sends optional self-reported context separately from classifier text', async (t) => {
  const context = { reason: 'Something I shared or an image prompted me' };
  const fetch = t.mock.method(globalThis, 'fetch', async () => new Response(JSON.stringify({
    category: 'general_community', model_id: 'test', limitations: [],
    report: individualReport('schizophrenia_text', 'general_community'), report_markdown: '# Report',
  }), { status: 200 }));
  await analyzeText(VALID_TEXT, { context });
  assert.deepEqual(JSON.parse(fetch.mock.calls[0].arguments[1].body), {
    text: VALID_TEXT, context, age_group: null, external_llm_consent: false,
  });
});

for (const category of Object.keys(CLASSIFICATION_COPY)) {
  test(`posts unchanged text and accepts ${category}, exposing only the category`, async (t) => {
    const controller = new AbortController();
    const text = `  ${VALID_TEXT} With café and 🌿.  `;
    const fetch = t.mock.method(globalThis, 'fetch', async () => new Response(JSON.stringify({
      category, model_id: 'test', limitations: ['test'],
      report: individualReport('schizophrenia_text', category), report_markdown: '# Synthetic report',
      unexpected: 'private-sentinel', probability: 0.99,
    }), { status: 200 }));
    const result = await analyzeText(text, { signal: controller.signal, ageGroup: '18–24', externalLLMConsent: true });
    assert.equal(result.category, category);
    assert.equal(result.report.module, 'schizophrenia_text');
    assert.equal(result.reportMarkdown, '# Synthetic report');
    const [url, options] = fetch.mock.calls[0].arguments;
    assert.equal(url, '/api/schizophrenia/analyze');
    assert.equal(options.method, 'POST');
    assert.equal(options.headers['Content-Type'], 'application/json');
    assert.deepEqual(JSON.parse(options.body), { text, context: {}, age_group: '18–24', external_llm_consent: true });
    assert.equal(options.signal, controller.signal);
    assert.equal(options.cache, 'no-store');
  });
}

for (const [status, kind] of [[422, 'validation'], [413, 'validation'], [503, 'unavailable'],
  [502, 'unavailable'], [504, 'unavailable'], [500, 'service']]) {
  test(`handles HTTP ${status} without exposing server details`, async (t) => {
    t.mock.method(globalThis, 'fetch', async () => new Response('{"detail":"private-sentinel"}', { status }));
    await assert.rejects(analyzeText(VALID_TEXT), (error) => {
      assert.equal(error.kind, kind);
      assert.ok(!error.message.includes('private-sentinel'));
      return true;
    });
  });
}

test('network failures show an unavailable state without exposing internal errors', async (t) => {
  t.mock.method(globalThis, 'fetch', async () => { throw new Error('private-sentinel'); });
  await assert.rejects(analyzeText(VALID_TEXT), (error) => error.kind === 'unavailable' && !error.message.includes('private-sentinel'));
});

test('abort propagates so navigation and timeouts can cancel pending requests', async (t) => {
  const error = new DOMException('Aborted', 'AbortError');
  t.mock.method(globalThis, 'fetch', async () => { throw error; });
  await assert.rejects(analyzeText(VALID_TEXT), { name: 'AbortError' });
});

test('unknown categories, missing results, and invalid JSON cannot become a general result', async (t) => {
  const fetch = t.mock.method(globalThis, 'fetch');
  for (const body of ['{}', 'null', '{"category":"unknown"}', '{"category":"constructor"}', 'not JSON']) {
    fetch.mock.mockImplementation(async () => new Response(body, { status: 200 }));
    await assert.rejects(analyzeText(VALID_TEXT), { kind: 'service' });
  }
});
