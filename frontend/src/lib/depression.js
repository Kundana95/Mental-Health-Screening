import { parsePublicReport } from './report.js';

/** Read the score-free public report returned after server-side scoring. */
export function parseDepressionReport(payload) {
  if (payload?.status !== 'received' || typeof payload?.report_markdown !== 'string' || !payload.report_markdown.trim()) {
    const error = new Error('The assessment service returned an invalid result.');
    error.kind = 'response';
    throw error;
  }
  return {
    report: parsePublicReport(payload.report, 'individual_depression'),
    reportMarkdown: payload.report_markdown,
  };
}

/** Submit answers without retaining them and return the validated public report. */
export async function submitDepressionAssessment(payload) {
  let response;
  try {
    response = await fetch('/api/depression/submit', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(payload),
      cache: 'no-store',
    });
  } catch {
    const error = new Error('The assessment service is unavailable.');
    error.kind = 'network';
    throw error;
  }

  if (!response.ok) {
    const error = new Error('The assessment service could not process the submission.');
    error.kind = response.status === 422 ? 'validation' : 'service';
    throw error;
  }

  let responseBody;
  try {
    responseBody = await response.json();
  } catch {
    const error = new Error('The assessment service returned an invalid result.');
    error.kind = 'response';
    throw error;
  }
  return parseDepressionReport(responseBody);
}
