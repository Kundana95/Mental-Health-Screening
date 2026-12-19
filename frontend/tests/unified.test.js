import assert from 'node:assert/strict';
import { readFile } from 'node:fs/promises';
import { test } from 'node:test';
import { analyzeUnifiedText, canSubmitUnifiedAssessment, countUnifiedWords, isEligibleAdultAgeGroup, parseCombinedAssessment, parseUnifiedResult, submitUnifiedAssessment, UNIFIED_LABELS, validateUnifiedAssessment, validateUnifiedText } from '../src/lib/unified.js';
import { analyzeUnifiedEeg, appendUnifiedEegMarkdown, validateUnifiedEeg } from '../src/lib/unifiedEeg.js';
import { BIPOLAR_QUESTIONS } from '../src/lib/bipolar.js';
import { CONTEXT_QUESTIONS } from '../src/lib/questionnaireContent.js';
import { makeReport } from './report-fixture.js';
import { individualReport } from './individual-report-fixture.js';

const VALID_TEXT = 'This synthetic passage has exactly fifteen words to exercise all the components of the assessment.';

const result = {
  model_id: 'mh-classifier-final-v1', label: 'depression', title: 'Depression-related community',
  scores: Object.fromEntries(UNIFIED_LABELS.map((label, index) => [label, (index + 1) / 10])),
  unclear: false, short_text_warning: false, decided_by: 'MentalBERT', crisis_flag: false,
  limitations: ['Experimental only'],
};

function fullPayload() {
  return {
    text: VALID_TEXT,
    phq9_responses: [0, 0, 0, 0, 0, 0, 0, 0, 1],
    gad7_responses: [0, 1, 0, 0, 0, 0, 0],
    context_answers: Object.fromEntries(CONTEXT_QUESTIONS.map(({ key, choices }) => [key, choices[0]])),
    bipolar_answers: Object.fromEntries(BIPOLAR_QUESTIONS.map(({ key, choices, min }) => [key, choices?.[0] ?? min])),
    external_llm_consent: false,
  };
}

function fullResult() {
  return {
    assessment_id: 'mindful_all_in_one_v1', completion_status: 'complete',
    text_analysis: { ...result, scores: result.scores, short_text_warning: false, crisis_flag: false, decided_by: 'MentalBERT' },
    depression: {
      questionnaire_results: {
        'PHQ-9': { severity: 'Minimal', completion_status: 'complete' },
        'GAD-7': { severity: 'Minimal', completion_status: 'complete' },
      },
      safety_flags: { question_9: true }, limitations: ['screening only'],
    },
    bipolar: { category: 'No Bipolar Indication', limitations: ['experimental'] },
    schizophrenia_text: { category: 'general_community', limitations: ['experimental'] },
    combined_overview: ['Component results remain separate.'], limitations: ['Not a diagnosis.'],
    report: makeReport('all_in_one'), report_markdown: '# Screening report\n\n## Support\nSupport information.\n',
  };
}

test('requires 15 words and keeps the 4,000 Unicode character limit', () => {
  for (const text of ['', ' \t ', null, 42]) assert.ok(validateUnifiedText(text));
  const fourteen = VALID_TEXT.split(' ').slice(0, 14).join('\u00a0') + ' ...';
  assert.equal(countUnifiedWords(fourteen), 14);
  assert.equal(validateUnifiedText(fourteen), 'Please enter at least 15 words for text analysis.');
  assert.equal(countUnifiedWords(VALID_TEXT), 15);
  const atLimit = VALID_TEXT + '🌿'.repeat(4000 - VALID_TEXT.length);
  assert.equal(validateUnifiedText(atLimit), '');
  assert.ok(validateUnifiedText(atLimit + '🌿'));
});

test('adult report submission requires explicit consent while support-only age groups do not', () => {
  assert.equal(isEligibleAdultAgeGroup('18–24'), true);
  assert.equal(isEligibleAdultAgeGroup('Under 18'), false);
  assert.equal(canSubmitUnifiedAssessment({ complete: false, ageGroup: '18–24', consent: true }), false);
  assert.equal(canSubmitUnifiedAssessment({ complete: true, ageGroup: '18–24', consent: false }), false);
  assert.equal(canSubmitUnifiedAssessment({ complete: true, ageGroup: '18–24', consent: true }), true);
  assert.equal(canSubmitUnifiedAssessment({ complete: true, ageGroup: 'Under 18', consent: false }), true);
  assert.equal(canSubmitUnifiedAssessment({ complete: true, ageGroup: '18–24', consent: true, busy: true }), false);
});

test('parses all five category scores and omits unsupported server fields', () => {
  assert.deepEqual(parseUnifiedResult({ ...result, text: 'private text', probability: 99 }).scores, result.scores);
  assert.throws(() => parseUnifiedResult({ ...result, label: 'unknown' }));
  assert.throws(() => parseUnifiedResult({ ...result, scores: { ...result.scores, anxiety: 4 } }));
});

test('posts text to unified endpoint and accepts response categories and scores', async (t) => {
  const text = VALID_TEXT;
  const fetch = t.mock.method(globalThis, 'fetch', async () => new Response(JSON.stringify(result), { status: 200 }));
  assert.deepEqual(await analyzeUnifiedText(text), {
    label: 'depression', scores: result.scores, unclear: false, short_text_warning: false,
    crisis_flag: false, decided_by: 'MentalBERT', limitations: result.limitations,
  });
  const [url, options] = fetch.mock.calls[0].arguments;
  assert.equal(url, '/api/unified/analyze');
  assert.equal(options.method, 'POST');
  assert.deepEqual(JSON.parse(options.body), { text });
  assert.equal(options.cache, 'no-store');
});

test('rejects invalid input before making a request and sanitizes API failures', async (t) => {
  const fetch = t.mock.method(globalThis, 'fetch', async () => new Response('{"detail":"private-sentinel"}', { status: 422 }));
  await assert.rejects(analyzeUnifiedText(' '), { kind: 'validation' });
  assert.equal(fetch.mock.callCount(), 0);
  await assert.rejects(analyzeUnifiedText(VALID_TEXT), error => error.kind === 'validation' && !error.message.includes('private-sentinel'));
});

test('page keeps experimental model outputs separate and renders the score-free report', async () => {
  const page = await readFile(new URL('../src/pages/UnifiedAssessment.jsx', import.meta.url), 'utf8');
  assert.doesNotMatch(page, /Experimental Text Classification Scores/);
  assert.doesNotMatch(page, /result\.text_analysis\.scores\[label\]/);
  assert.doesNotMatch(page, /toFixed\(4\)/);
  assert.match(page, /AssessmentReport report=\{result\.report\}/);
  assert.doesNotMatch(page, /questionnaire_results\[id\]|total_score|screening-result-card__value/);
  assert.match(page, /result\.text_analysis\.unclear/);
  assert.match(page, /disabled=\{!canSubmit\}/);
  assert.match(page, /To generate this report, an eligible adult must opt in to external AI/);
  assert.doesNotMatch(page, /assessment-submit-note">Every section must be completed/);
  assert.match(page, /ruleDecision/);
  assert.match(page, /setText\(''\); setPhq9\(Array\(9\)\.fill\(null\)\);/);
  assert.match(page, /PHQ9_QUESTIONS\.map/);
  assert.match(page, /GAD7_QUESTIONS\.map/);
  assert.doesNotMatch(page, /ANXIETY_QUESTIONS|anxiety_responses|Anxiety assessment/);
  assert.match(page, /BIPOLAR_QUESTIONS\.map/);
  const report = await readFile(new URL('../src/components/AssessmentReport.jsx', import.meta.url), 'utf8');
  assert.match(report, /Mental Health Assessment Overview/);
  assert.match(report, /Areas of Concern/);
  assert.match(report, /Evidence and References/);
});

test('validates the included questionnaires and context before combined submission', () => {
  const payload = fullPayload();
  assert.equal(validateUnifiedAssessment(payload), '');
  assert.ok(validateUnifiedAssessment({ ...payload, phq9_responses: [0] }));
  assert.ok(validateUnifiedAssessment({ ...payload, context_answers: {} }));
  assert.ok(validateUnifiedAssessment({ ...payload, bipolar_answers: { ...payload.bipolar_answers, Concentration: 9 } }));
});

test('sends confirmed settings and anonymized files to the local EEG API and exports its separate findings', async (t) => {
  const files = [new File(['test'], 'private.JPG'), new File(['test'], 'private.png')];
  const settings = { sensitivity_uv_per_mm: '8', paper_speed_mm_per_s: '30', page_seconds: '12', montage: 'referential' };
  assert.ok(validateUnifiedEeg({ files, settings, confirmed: false }));
  assert.ok(validateUnifiedEeg({ files, settings: { ...settings, page_seconds: '' }, confirmed: true }));
  assert.equal(validateUnifiedEeg({ files: [], settings: {}, confirmed: false }), '');
  assert.equal(validateUnifiedEeg({ files, settings, confirmed: true }), '');
  const fetch = t.mock.method(globalThis, 'fetch', async () => new Response(JSON.stringify({
    result: 'healthy', message: 'EEG pattern resembles the healthy control research group.',
    disclaimer: 'Experimental research prototype.',
    pages_accepted: 1, pages_rejected: 1,
    pages: [{ accepted: true, reasons: [] }, { accepted: false, reasons: ['image too blurry'] }],
    report: individualReport('schizophrenia_eeg', 'healthy'), report_markdown: '# Local EEG report',
  }), { status: 200 }));
  const eeg = await analyzeUnifiedEeg({ files, settings });
  const [url, { body }] = fetch.mock.calls[0].arguments;
  assert.equal(url, '/api/schizophrenia/eeg/analyze');
  assert.deepEqual(body.getAll('files').map(file => file.name), ['page.jpg', 'page.png']);
  for (const [key, value] of Object.entries(settings)) assert.equal(body.get(key), value);
  assert.equal(body.get('external_llm_consent'), 'false');
  assert.equal(body.has('age_group'), false);
  assert.equal(body.has('context'), false);
  const markdown = appendUnifiedEegMarkdown('# Core report\n', eeg);
  assert.match(markdown, /## Schizophrenia EEG Screening/);
  assert.match(markdown, /healthy control research group/);
  assert.match(markdown, /Pages accepted: 1 · Rejected: 1[\s\S]+Page 1 — Accepted[\s\S]+Page 2 — Rejected: image too blurry/);
  assert.match(markdown, /Model limitations/);
});

test('retains the core Markdown when EEG is skipped or the service errors', async (t) => {
  const core = fullResult().report_markdown;
  assert.equal(appendUnifiedEegMarkdown(core, null), core);
  t.mock.method(globalThis, 'fetch', async () => new Response(null, { status: 503 }));
  const eeg = await analyzeUnifiedEeg({ files: [new File(['test'], 'example.jpeg')], settings: {} });
  assert.match(eeg.error, /EEG analysis failed \(HTTP 503\)/);
  assert.ok(appendUnifiedEegMarkdown(core, eeg).startsWith(core.trimEnd()));
});

test('posts all sections once and preserves the public report, classifier scores, and PHQ safety flag', async (t) => {
  const payload = fullPayload();
  payload.external_llm_consent = true;
  const report = fullResult();
  const fetch = t.mock.method(globalThis, 'fetch', async () => new Response(JSON.stringify(report), { status: 200 }));
  const parsed = await submitUnifiedAssessment(payload);
  const [url, options] = fetch.mock.calls[0].arguments;
  assert.equal(url, '/api/unified/submit');
  assert.equal(options.method, 'POST');
  assert.deepEqual(JSON.parse(options.body), payload);
  assert.equal(options.cache, 'no-store');
  assert.equal(parsed.depression.safety_flags.question_9, true);
  assert.equal(parsed.report.mode, 'all_in_one');
  assert.match(parsed.reportMarkdown, /Screening report/);
  assert.equal(parsed.report.layout.length, 7);
  assert.equal(Object.hasOwn(parsed, 'anxiety'), false);
  assert.equal(parsed.bipolar.category, 'No Bipolar Indication');
  assert.equal(parsed.schizophrenia_text.category, 'general_community');
  assert.equal(Object.keys(parsed.text_analysis.scores).length, 5);
});

test('shows a safe consent-specific message for backend 403 and hides unexpected details', async (t) => {
  const payload = fullPayload();
  payload.context_answers.age_group = '18–24';
  const approvedDetail = 'Explicit consent is required to generate the All-in-One AI report for an eligible adult.';
  let requestCount = 0;
  t.mock.method(globalThis, 'fetch', async () => {
    requestCount += 1;
    return requestCount === 1
      ? new Response(JSON.stringify({ detail: approvedDetail }), { status: 403 })
      : new Response(JSON.stringify({ detail: 'private-sentinel' }), { status: 403 });
  });
  await assert.rejects(submitUnifiedAssessment(payload), error => {
    assert.equal(error.kind, 'consent');
    assert.equal(error.message, approvedDetail);
    return true;
  });
  await assert.rejects(submitUnifiedAssessment(payload), error => {
    assert.equal(error.kind, 'service');
    assert.doesNotMatch(error.message, /private-sentinel/);
    return true;
  });
});

test('shows a quota-specific safe error when Gemini is unavailable without returning a local report', async (t) => {
  t.mock.method(globalThis, 'fetch', async () => new Response(JSON.stringify({
    detail: "Gemini's report-generation quota is currently unavailable. No All-in-One report was generated; please try again after quota is restored.",
  }), { status: 503 }));
  await assert.rejects(submitUnifiedAssessment(fullPayload()), error => {
    assert.equal(error.kind, 'unavailable');
    assert.match(error.message, /quota is currently unavailable/);
    assert.match(error.message, /No All-in-One report was generated/);
    return true;
  });
});

test('incomplete assessment does not reach the endpoint; malformed combined results are rejected', async (t) => {
  t.mock.method(console, 'error', () => {});
  const fetch = t.mock.method(globalThis, 'fetch', async () => new Response('{}', { status: 200 }));
  const payload = fullPayload();
  payload.gad7_responses[2] = null;
  await assert.rejects(submitUnifiedAssessment(payload), { kind: 'validation' });
  assert.equal(fetch.mock.callCount(), 0);
  await assert.rejects(submitUnifiedAssessment(fullPayload()), { kind: 'response' });
  assert.throws(() => parseCombinedAssessment({}), { kind: 'response' });
});

test('All-in-One keeps print and retake while individual depression keeps Markdown', async () => {
  const { reportMarkdownHref } = await import('../src/lib/report.js');
  const href = reportMarkdownHref('# Screening report\nNo score digits here.');
  assert.match(decodeURIComponent(href), /^data:text\/markdown;charset=utf-8,/);
  assert.equal(reportMarkdownHref(''), '');
  const depressionPage = await readFile(new URL('../src/pages/DepressionAssessment.jsx', import.meta.url), 'utf8');
  const unifiedPage = await readFile(new URL('../src/pages/UnifiedAssessment.jsx', import.meta.url), 'utf8');
  const downloadComponent = await readFile(new URL('../src/components/ReportDownload.jsx', import.meta.url), 'utf8');
  assert.match(depressionPage, /<ReportDownload markdown=\{results\.reportMarkdown\}/);
  assert.match(unifiedPage, /<ReportDownload printOnly \/>/);
  assert.match(unifiedPage, /Retake All-in-One Assessment/);
  assert.doesNotMatch(unifiedPage, /screening-result-card/);
  assert.match(downloadComponent, /\{!printOnly && <a/);
  assert.match(downloadComponent, /download="screening-report\.md"/);
});

test('the consent control names the active service and age-gates the opt-in', async () => {
  const consent = await readFile(new URL('../src/components/ExternalAIConsent.jsx', import.meta.url), 'utf8');
  assert.match(consent, /ADULT_AGE_GROUPS\.has\(ageGroup\)/);
  assert.match(consent, /fetch\('\/api\/report\/config'/);
  assert.match(consent, /type="checkbox" checked=\{checked\}/);
  assert.match(consent, /Google Gemini/);
  assert.match(consent, /Groq/);
});

test('rejects questionnaire totals in the UI response and accepts prefer-not-to-say within the report flow', () => {
  const payload = fullPayload();
  payload.context_answers.age_group = 'Prefer not to say';
  assert.equal(validateUnifiedAssessment(payload), '');
  const response = fullResult();
  response.depression.questionnaire_results['PHQ-9'].total_score = 2;
  assert.throws(() => parseCombinedAssessment(response), { kind: 'response' });
});

test('a missing combined route reports an actionable message and logs only the HTTP status', async (t) => {
  const diagnostics = t.mock.method(console, 'error', () => {});
  t.mock.method(globalThis, 'fetch', async () => new Response('{"detail":"private-sentinel"}', { status: 404 }));
  await assert.rejects(submitUnifiedAssessment(fullPayload()), error => {
    assert.equal(error.kind, 'unavailable');
    assert.match(error.message, /Restart the Python backend/);
    assert.ok(!error.message.includes('private-sentinel'));
    return true;
  });
  assert.ok(diagnostics.mock.calls.some(call => call.arguments[0].includes('HTTP 404')));
  assert.ok(!JSON.stringify(diagnostics.mock.calls).includes('private-sentinel'));
});
