import { parseIndividualReport } from './individualReport.js';
import { validateIndividualContext } from './individualContext.js';

export const MAX_TEXT_LENGTH = 4000;
export const MIN_TEXT_WORDS = 15;

export const CLASSIFICATION_COPY = Object.freeze({
  schizophrenia_community: 'Text resembles schizophrenia.',
  general_community: 'Text does not resemble schizophrenia.',
});

export class TextAnalysisError extends Error {
  constructor(kind, message) {
    super(message);
    this.name = 'TextAnalysisError';
    this.kind = kind;
  }
}

export function countTextWords(text) {
  return text.split(/[\p{White_Space}\u001c-\u001f]+/u).filter(part => /[\p{L}\p{N}]/u.test(part)).length;
}

export function validateText(text) {
  if (typeof text !== 'string') {
    return 'Enter a paragraph before analyzing your text.';
  }
  if (Array.from(text).length > MAX_TEXT_LENGTH) {
    return `Use no more than ${MAX_TEXT_LENGTH.toLocaleString('en-US')} characters.`;
  }
  if (countTextWords(text) < MIN_TEXT_WORDS) {
    return `Please enter at least ${MIN_TEXT_WORDS} words for text screening.`;
  }
  return '';
}

export async function analyzeText(text, { signal, context = {}, ageGroup = null, externalLLMConsent = false } = {}) {
  const validationError = validateText(text);
  if (validationError) throw new TextAnalysisError('validation', validationError);
  const contextError = validateIndividualContext('schizophrenia_text', context);
  if (contextError) throw new TextAnalysisError('validation', contextError);

  let response;
  try {
    response = await fetch('/api/schizophrenia/analyze', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ text, context, age_group: ageGroup || null, external_llm_consent: externalLLMConsent }),
      signal,
      cache: 'no-store',
    });
  } catch (error) {
    if (error.name === 'AbortError') throw error;
    throw new TextAnalysisError('unavailable', 'We could not reach the text analysis service. Please try again in a moment.');
  }

  if (response.status === 422) {
    throw new TextAnalysisError('validation', 'The text could not be classified. Include recognizable words and use no more than 4,000 characters.');
  }
  if (response.status === 413) {
    throw new TextAnalysisError('validation', 'This submission is too large. Shorten your paragraph and try again.');
  }
  if ([502, 503, 504].includes(response.status)) {
    throw new TextAnalysisError('unavailable', 'Text analysis is temporarily unavailable. Please try again later.');
  }
  if (!response.ok) {
    throw new TextAnalysisError('service', 'We could not analyze your text. Please try again in a moment.');
  }

  let result;
  try {
    result = await response.json();
  } catch {
    throw new TextAnalysisError('service', 'We could not read the analysis result. Please try again.');
  }
  if (!result || !Object.hasOwn(CLASSIFICATION_COPY, result.category)) {
    throw new TextAnalysisError('service', 'We could not read the analysis result. Please try again.');
  }
  try {
    parseIndividualReport(result.report, result.report_markdown, 'schizophrenia_text');
  } catch {
    throw new TextAnalysisError('service', 'We could not read the screening report. Please try again.');
  }
  // Only pass the supported category to the view. Never render arbitrary server
  // messages, clinical scores, or submitted text as part of the result.
  return { category: result.category, report: result.report, reportMarkdown: result.report_markdown };
}
