import assert from 'node:assert/strict';
import { readFile } from 'node:fs/promises';
import test from 'node:test';
import { parsePublicReport } from '../src/lib/report.js';
import { makeReport } from './report-fixture.js';

test('public reports require explicit generation-mode metadata', () => {
  const report = makeReport();
  assert.equal(parsePublicReport(report, 'individual_depression').generation_mode, 'local_only');
  assert.throws(() => parsePublicReport({ ...report, generation_mode: undefined }, 'individual_depression'), { kind: 'response' });
  assert.throws(() => parsePublicReport({ ...report, external_request_attempted: 'yes' }, 'individual_depression'), { kind: 'response' });
  assert.throws(() => parsePublicReport({ ...report, generation_mode: 'local_with_external_ai_notes' }, 'individual_depression'), { kind: 'response' });
});

test('All-in-One Gemini-only mode requires Gemini provenance and all seven accepted sections', () => {
  const report = {
    ...makeReport(),
    mode: 'all_in_one',
    generation_mode: 'external_gemini_only',
    external_request_attempted: true,
    narrative_provider: 'gemini',
    ai_section_numbers: [1, 2, 3, 4, 5, 6, 7],
  };
  assert.equal(parsePublicReport(report, 'all_in_one').generation_mode, 'external_gemini_only');
  assert.throws(() => parsePublicReport({ ...report, ai_section_numbers: [1, 2, 3] }, 'all_in_one'), { kind: 'response' });
  assert.throws(() => parsePublicReport({ ...report, narrative_provider: 'openai' }, 'all_in_one'), { kind: 'response' });
});

test('consent control is always rendered and explains optional consent and local fallback', async () => {
  const source = await readFile(new URL('../src/components/ExternalAIConsent.jsx', import.meta.url), 'utf8');
  assert.match(source, /return <fieldset className="assessment-consent"/);
  assert.match(source, /type="checkbox" checked=\{checked\}/);
  assert.match(source, /disabled=\{!adult\}/);
  assert.match(source, /<select id="report-age-group" value=\{ageGroup \?\? ''\} disabled=\{disabled\}/);
  assert.match(source, /No external request will be made for this submission/);
  assert.match(source, /If an external AI service is configured for this submission, I consent/);
  assert.match(source, /Consent is optional/);
  assert.match(source, /locally generated report/);
  assert.match(source, /questionnaire severity interpretations and endorsed symptom names and response frequencies/);
  assert.match(source, /relevant excerpts retrieved from the local evidence library/);
  assert.match(source, /selected report-context choices about current status, sleep, stress, physical activity, and emotional support/);
  assert.match(source, /Adult eligibility is based on the age group you self-report/);
  assert.match(source, /not independently verified/);
  assert.match(source, /direct API caller could submit an adult age group and consent value/);
  assert.match(source, /does not provide verified adult-only processing/);
  assert.match(source, /tobacco\/nicotine or alcohol answers/);
  assert.match(source, /classifier confidence values/);
  for (const [page, mode] of [['DepressionAssessment.jsx', 'depression'], ['UnifiedAssessment.jsx', 'unified']]) {
    const pageSource = await readFile(new URL(`../src/pages/${page}`, import.meta.url), 'utf8');
    assert.match(pageSource, /useState\(false\)/);
    assert.match(pageSource, /external_llm_consent: externalAIConsent/);
    assert.match(pageSource, new RegExp(`<ExternalAIConsent mode="${mode}"`));
  }
  for (const page of ['AnxietyAssessment.jsx', 'BipolarAssessment.jsx', 'SchizophreniaAssessment.jsx']) {
    const pageSource = await readFile(new URL(`../src/pages/${page}`, import.meta.url), 'utf8');
    assert.match(pageSource, /externalLLMConsent: externalAIConsent/);
    assert.match(pageSource, /<ExternalAIConsent individual mode="individual"/);
    assert.match(pageSource, /checked=\{externalAIConsent\} onChange=\{setExternalAIConsent\}/);
  }
});

test('consent identifies OpenAI when configured', async () => {
  const source = await readFile(new URL('../src/components/ExternalAIConsent.jsx', import.meta.url), 'utf8');
  assert.match(source, /openai: \{ name: 'OpenAI', terms: 'https:\/\/developers\.openai\.com\/api\/docs\/guides\/your-data' \}/);
  assert.match(source, /\['gemini', 'groq', 'openai'\]\.includes\(config\?\.provider\)/);
});

test('every consenting route keeps its checkbox controlled and passes the choice in its request', async () => {
  const pages = ['AnxietyAssessment.jsx', 'BipolarAssessment.jsx', 'SchizophreniaAssessment.jsx'];
  for (const page of pages) {
    const source = await readFile(new URL('../src/pages/' + page, import.meta.url), 'utf8');
    assert.match(source, /checked=\{externalAIConsent\} onChange=\{setExternalAIConsent\}/);
    assert.match(source, /externalLLMConsent: externalAIConsent/);
  }
  const [anxiety, bipolar, schizophrenia, unifiedPage] = await Promise.all([
    readFile(new URL('../src/lib/anxiety.js', import.meta.url), 'utf8'),
    readFile(new URL('../src/lib/bipolar.js', import.meta.url), 'utf8'),
    readFile(new URL('../src/lib/schizophrenia.js', import.meta.url), 'utf8'),
    readFile(new URL('../src/pages/UnifiedAssessment.jsx', import.meta.url), 'utf8'),
  ]);
  for (const source of [anxiety, bipolar, schizophrenia]) {
    assert.match(source, /external_llm_consent:\s*externalLLMConsent/);
  }
  assert.match(unifiedPage, /external_llm_consent: externalAIConsent/);
  assert.match(unifiedPage, /checked=\{externalAIConsent\}[\s\S]*?onChange=\{setExternalAIConsent\}/);
  const eegPage = await readFile(new URL('../src/pages/SchizophreniaAssessment.jsx', import.meta.url), 'utf8');
  assert.match(eegPage, /body\.append\('external_llm_consent', externalLLMConsent \? 'true' : 'false'\)/);
});

test('consent points users to the age selector used by each assessment', async () => {
  const component = await readFile(new URL('../src/components/ExternalAIConsent.jsx', import.meta.url), 'utf8');
  assert.match(component, /'context-age_group'/);
  assert.match(component, /'unified-context-age_group'/);
  assert.match(component, /href=\{`#\$\{ageInputId\}`\}/);
  assert.match(component, /External AI is not configured on this server/);
  for (const [page, id] of [
    ['DepressionAssessment.jsx', 'context-'],
    ['UnifiedAssessment.jsx', 'unified-context-'],
  ]) {
    const source = await readFile(new URL('../src/pages/' + page, import.meta.url), 'utf8');
    assert.ok(source.includes(id + '${key}'));
    assert.match(source, /ageGroup=\{(?:contextAnswers|context)\.age_group\}/);
    assert.match(source, /setExternalAIConsent\(false\)/);
  }
});

test('individual model report pages expose their report-generation mode', async () => {
  const report = await readFile(new URL('../src/components/IndividualReport.jsx', import.meta.url), 'utf8');
  const markdownRenderer = await readFile(new URL('../../modules/individual_reporting.py', import.meta.url), 'utf8');
  assert.match(report, /This report was generated locally\. No external AI service was contacted/);
  assert.match(report, /This report’s narrative was drafted by an external AI service after your consent/);
  assert.match(markdownRenderer, /This report’s narrative was drafted by an external AI service after your consent/);
});

test('assessment report and Markdown renderer expose the same seven sections', async () => {
  const component = await readFile(new URL('../src/components/AssessmentReport.jsx', import.meta.url), 'utf8');
  const backend = await readFile(new URL('../../modules/reporting.py', import.meta.url), 'utf8');
  for (const title of [
    'Mental Health Assessment Overview',
    'Emotional and Psychological Well-being',
    'Areas of Concern',
    'How These Experiences May Affect Daily Life',
    'Personalized Recommendations',
    'When to Seek Professional Support',
    'Evidence and References',
  ]) {
    assert.ok(component.includes(title), 'UI missing section: ' + title);
    assert.ok(backend.includes(title), 'Markdown renderer missing section: ' + title);
  }
  assert.match(component, /layout\[6\]\.claims/);
  assert.match(backend, /report\["layout"\]\[6\]\["claims"\]/);
  assert.match(backend, /visible_source_ids/);
});

test('print flow reveals the live report and waits for layout before opening print', async () => {
  const css = await readFile(new URL('../src/styles.css', import.meta.url), 'utf8');
  const printable = await readFile(new URL('../src/lib/printReport.js', import.meta.url), 'utf8');
  const individual = await readFile(new URL('../src/components/IndividualReport.jsx', import.meta.url), 'utf8');
  const download = await readFile(new URL('../src/components/ReportDownload.jsx', import.meta.url), 'utf8');
  assert.match(css, /body\.print-report > #root \{ display: none !important; \}/);
  assert.match(css, /body\.print-report > #mindful-print-root \{ display: block !important;/);
  assert.match(printable, /element\.cloneNode\(true\)/);
  assert.match(printable, /document\.body\.append\(printRoot\)/);
  assert.match(printable, /await new Promise\(resolve => requestAnimationFrame/);
  assert.match(printable, /window\.print\(\)/);
  assert.match(individual, /ref=\{printable\}/);
  assert.doesNotMatch(individual, /aria-hidden="true"/);
  assert.match(download, /printReportElement\(printable\)/);
});
