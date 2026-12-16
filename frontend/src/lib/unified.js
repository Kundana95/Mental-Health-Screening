import { validateBipolarAnswers } from './bipolar.js';
import { CONTEXT_QUESTIONS } from './questionnaireContent.js';
import { parsePublicReport } from './report.js';
import { validateAllInOneContext } from './individualContext.js';

export const UNIFIED_LABELS = Object.freeze(['anxiety', 'bipolar', 'depression', 'ordinary', 'schizophrenia']);
export const UNIFIED_MAX_TEXT_LENGTH = 4000;
const PHQ9_SEVERITIES = ['Minimal', 'Mild', 'Moderate', 'Moderately severe', 'Severe'];
const GAD7_SEVERITIES = ['Minimal', 'Mild', 'Moderate', 'Severe'];
const BIPOLAR_CATEGORIES = ['Bipolar Type 1', 'Bipolar Type 2', 'No Bipolar Indication'];
const SCHIZOPHRENIA_CATEGORIES = ['general_community', 'schizophrenia_community'];
const ADULT_AGE_GROUPS = new Set(['18–24', '25–34', '35–44', '45 and above']);

const SAFE_ERRORS = {
  validation: 'Enter text of up to 4,000 characters before analyzing.',
  unavailable: 'The unified screening service is unavailable right now. Please try again later.',
  service: 'We could not complete the analysis. Please try again.',
  aiReport: 'Unable to generate your AI report at this time. Please try again.',
  aiQuota: "Gemini's report-generation quota is currently unavailable. No All-in-One report was generated; please try again after quota is restored.",
  consentRequired: 'Explicit consent is required to generate the All-in-One AI report for an eligible adult.',
  route: 'The assessment service route is unavailable. Restart the Python backend and try again.',
};

export function isEligibleAdultAgeGroup(ageGroup) {
  return ADULT_AGE_GROUPS.has(ageGroup);
}

export function canSubmitUnifiedAssessment({ complete, ageGroup, consent, busy = false }) {
  return complete && !busy && (!isEligibleAdultAgeGroup(ageGroup) || consent === true);
}

export function validateUnifiedText(text) {
  if (typeof text !== 'string' || !text.trim()) return 'Enter text before analyzing.';
  if (Array.from(text).length > UNIFIED_MAX_TEXT_LENGTH) return 'Use no more than 4,000 characters.';
  return '';
}

export function parseUnifiedResult(result) {
  if (!result || !UNIFIED_LABELS.includes(result.label) || !result.scores ||
      UNIFIED_LABELS.some(label => typeof result.scores[label] !== 'number' ||
        !Number.isFinite(result.scores[label]) || result.scores[label] < 0 || result.scores[label] > 1) ||
      typeof result.unclear !== 'boolean' || typeof result.short_text_warning !== 'boolean' ||
      typeof result.crisis_flag !== 'boolean' || typeof result.decided_by !== 'string') {
    throw new Error(SAFE_ERRORS.service);
  }
  return {
    label: result.label,
    scores: Object.fromEntries(UNIFIED_LABELS.map(label => [label, result.scores[label]])),
    unclear: result.unclear,
    short_text_warning: result.short_text_warning,
    crisis_flag: result.crisis_flag,
    decided_by: result.decided_by,
    limitations: Array.isArray(result.limitations) ? result.limitations.filter(item => typeof item === 'string') : [],
  };
}

export function validateUnifiedAssessment(payload) {
  if (validateUnifiedText(payload?.text)) return validateUnifiedText(payload?.text);
  const integerAnswers = (answers, count) => Array.isArray(answers) && answers.length === count &&
    answers.every(answer => Number.isInteger(answer) && answer >= 0 && answer <= 3);
  if (!integerAnswers(payload.phq9_responses, 9) || !integerAnswers(payload.gad7_responses, 7)) {
    return 'Answer every depression questionnaire item using one of the listed choices.';
  }
  const context = payload.context_answers;
  if (!context || typeof context !== 'object' || Array.isArray(context) ||
      Object.keys(context).length !== CONTEXT_QUESTIONS.length ||
      CONTEXT_QUESTIONS.some(({ key, choices }) => !choices.includes(context[key]))) {
    return 'Answer each context question using one of the listed choices.';
  }
  if (validateBipolarAnswers(payload.bipolar_answers)) {
    return 'Answer all ten bipolar items using the listed choices.';
  }
  if (validateAllInOneContext(payload.report_context ?? {})) {
    return 'Review the optional personal context answers.';
  }
  return '';
}

export function parseCombinedAssessment(payload) {
  const phq9 = payload?.depression?.questionnaire_results?.['PHQ-9'];
  const gad7 = payload?.depression?.questionnaire_results?.['GAD-7'];
  const validSummary = (summary, severities) => summary && severities.includes(summary.severity) &&
    summary.completion_status === 'complete' && !Object.hasOwn(summary, 'total_score');
  const text = payload?.text_analysis;
  const scoresValid = text?.scores && UNIFIED_LABELS.every(label =>
    typeof text.scores[label] === 'number' && Number.isFinite(text.scores[label]) && text.scores[label] >= 0 && text.scores[label] <= 1);
  if (payload?.completion_status !== 'complete' || !validSummary(phq9, PHQ9_SEVERITIES) ||
      !validSummary(gad7, GAD7_SEVERITIES) ||
      typeof payload?.depression?.safety_flags?.question_9 !== 'boolean' ||
      !text || !UNIFIED_LABELS.includes(text.label) || !scoresValid ||
      typeof text.unclear !== 'boolean' || typeof text.short_text_warning !== 'boolean' ||
      typeof text.crisis_flag !== 'boolean' || typeof text.decided_by !== 'string' ||
      !BIPOLAR_CATEGORIES.includes(payload?.bipolar?.category) ||
      !SCHIZOPHRENIA_CATEGORIES.includes(payload?.schizophrenia_text?.category) ||
      !Array.isArray(payload?.combined_overview) || payload.combined_overview.some(line => typeof line !== 'string') ||
      !payload?.report || typeof payload?.report_markdown !== 'string' || !payload.report_markdown.trim()) {
    const error = new Error(SAFE_ERRORS.service);
    error.kind = 'response';
    throw error;
  }
  return { ...payload, reportMarkdown: payload.report_markdown, report: parsePublicReport(payload.report, 'all_in_one') };
}

export async function submitUnifiedAssessment(payload, { signal } = {}) {
  const invalid = validateUnifiedAssessment(payload);
  if (invalid) {
    const error = new Error(invalid);
    error.kind = 'validation';
    throw error;
  }
  let response;
  try {
    response = await fetch('/api/unified/submit', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(payload.report_context && Object.keys(payload.report_context).length
        ? payload : Object.fromEntries(Object.entries(payload).filter(([key]) => key !== 'report_context'))), signal, cache: 'no-store',
    });
  } catch (error) {
    if (error.name === 'AbortError') throw error;
    console.error('[Mindful] POST /api/unified/submit could not reach the service.', { errorType: error.name });
    const unavailable = new Error(SAFE_ERRORS.unavailable);
    unavailable.kind = 'unavailable';
    throw unavailable;
  }
  if (response.status === 422) {
    const error = new Error('Some answers are missing or invalid. Review each section and try again.');
    error.kind = 'validation';
    throw error;
  }
  if (response.status === 404) {
    console.error('[Mindful] POST /api/unified/submit returned HTTP 404. The running backend may not have the current route loaded.');
    const error = new Error(SAFE_ERRORS.route);
    error.kind = 'unavailable';
    throw error;
  }
  if ([502, 503, 504].includes(response.status)) {
    console.error(`[Mindful] POST /api/unified/submit returned HTTP ${response.status}.`);
    let detail = '';
    try {
      const body = await response.json();
      if (body?.detail === SAFE_ERRORS.aiReport || body?.detail === SAFE_ERRORS.aiQuota) detail = body.detail;
    } catch { /* Keep the safe generic message for unexpected error bodies. */ }
    const error = new Error(detail || SAFE_ERRORS.unavailable);
    error.kind = 'unavailable';
    throw error;
  }
  if (response.status === 403) {
    let detail = '';
    try {
      const body = await response.json();
      if (body?.detail === SAFE_ERRORS.consentRequired) detail = body.detail;
    } catch { /* Keep a safe message for unexpected error bodies. */ }
    const error = new Error(detail || SAFE_ERRORS.service);
    error.kind = detail ? 'consent' : 'service';
    throw error;
  }
  if (!response.ok) {
    console.error(`[Mindful] POST /api/unified/submit returned HTTP ${response.status}.`);
    const error = new Error(SAFE_ERRORS.service);
    error.kind = 'service';
    throw error;
  }
  try {
    return parseCombinedAssessment(await response.json());
  } catch (error) {
    console.error('[Mindful] POST /api/unified/submit returned an invalid combined report.', { errorType: error.name, errorKind: error.kind || 'unknown' });
    if (error.kind) throw error;
    const invalidResult = new Error(SAFE_ERRORS.service);
    invalidResult.kind = 'response';
    throw invalidResult;
  }
}

export async function analyzeUnifiedText(text, { signal } = {}) {
  const invalid = validateUnifiedText(text);
  if (invalid) {
    const error = new Error(invalid);
    error.kind = 'validation';
    throw error;
  }
  let response;
  try {
    response = await fetch('/api/unified/analyze', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ text }), signal, cache: 'no-store',
    });
  } catch (error) {
    if (error.name === 'AbortError') throw error;
    const unavailable = new Error(SAFE_ERRORS.unavailable);
    unavailable.kind = 'unavailable';
    throw unavailable;
  }
  if (response.status === 422) {
    const error = new Error(SAFE_ERRORS.validation);
    error.kind = 'validation';
    throw error;
  }
  if ([502, 503, 504].includes(response.status)) {
    const error = new Error(SAFE_ERRORS.unavailable);
    error.kind = 'unavailable';
    throw error;
  }
  if (!response.ok) {
    const error = new Error(SAFE_ERRORS.service);
    error.kind = 'service';
    throw error;
  }
  try {
    return parseUnifiedResult(await response.json());
  } catch (error) {
    if (error.kind) throw error;
    const invalidResult = new Error(SAFE_ERRORS.service);
    invalidResult.kind = 'service';
    throw invalidResult;
  }
}
