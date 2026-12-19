import { parseIndividualReport } from './individualReport.js';

export const EEG_TITLE = 'Schizophrenia EEG Screening';
export const EEG_WARNING = 'Research demonstration only. Performance better than chance has not been established, and the model has not been validated on real hospital EEG reports. Do not use this result to make medical decisions.';
export const EEG_FIELDS = [
  ['sensitivity_uv_per_mm', 'Sensitivity (µV/mm)'],
  ['paper_speed_mm_per_s', 'Paper speed (mm/s)'],
  ['page_seconds', 'Page duration (seconds)'],
];
export const EEG_CALIBRATION_MESSAGE = 'Enter the actual EEG calibration values and confirm the research-use conditions.';
const EEG_UPLOAD_ERRORS = new Set([
  'Upload between 1 and 5 EEG images.',
  'Enter valid positive EEG calibration values.',
  'Only JPG, JPEG and PNG images are supported.',
  'Each image must be at most 5 MB.',
  'An uploaded image is empty.',
  'Upload is too large.',
]);

export function emptyUnifiedEeg() {
  return { files: [], settings: {}, confirmed: false };
}

export function validateUnifiedEeg({ files, settings, confirmed }) {
  if (!files.length) return '';
  if (!confirmed || !['bipolar', 'referential'].includes(settings.montage) ||
      EEG_FIELDS.some(([key]) => !Number.isFinite(Number(settings[key])) || Number(settings[key]) <= 0)) {
    return EEG_CALIBRATION_MESSAGE;
  }
  return '';
}

export async function analyzeUnifiedEeg({ files, settings }, { signal } = {}) {
  const body = new FormData();
  files.forEach(file => body.append('files', file, 'page' + file.name.match(/\.(png|jpe?g)$/i)[0].toLowerCase()));
  for (const [key] of EEG_FIELDS) body.append(key, settings[key]);
  body.append('montage', settings.montage);
  body.append('external_llm_consent', 'false');

  const timeout = AbortSignal.timeout(120000);
  try {
    const response = await fetch('/api/schizophrenia/eeg/analyze', {
      method: 'POST', body, signal: signal ? AbortSignal.any([signal, timeout]) : timeout, cache: 'no-store',
    });
    if (!response.ok) {
      const detail = (await response.json().catch(() => null))?.detail;
      if (EEG_UPLOAD_ERRORS.has(detail)) return { error: detail };
      return { error: `EEG analysis failed (HTTP ${response.status}). Review the images and calibration or try again later.` };
    }
    const result = await response.json();
    const report = parseIndividualReport(result.report, result.report_markdown, 'schizophrenia_eeg');
    if (report.category !== result.result || report.generation_mode !== 'local_only' ||
        report.external_request_attempted || typeof result.message !== 'string' || typeof result.disclaimer !== 'string' ||
        !Array.isArray(result.pages) || result.pages.length !== files.length ||
        result.pages.some(page => typeof page?.accepted !== 'boolean' || !Array.isArray(page.reasons) ||
          page.reasons.some(reason => typeof reason !== 'string')) ||
        result.pages_accepted !== result.pages.filter(page => page.accepted).length ||
        result.pages_rejected !== result.pages.length - result.pages_accepted) {
      throw new Error('Invalid EEG report.');
    }
    return {
      message: result.message,
      pageSummary: `Pages accepted: ${result.pages_accepted} · Rejected: ${result.pages_rejected}`,
      pages: result.pages.map(({ accepted, reasons }, index) =>
        `Page ${index + 1} — ${accepted ? 'Accepted' : `Rejected: ${reasons.join('; ') || 'Compatibility checks failed.'}`}`),
      limitations: [result.disclaimer, report.sections[1].text, EEG_WARNING],
    };
  } catch (error) {
    if (signal?.aborted) throw error;
    return { error: timeout.aborted ? 'EEG analysis timed out. Please try again.' : 'The EEG result could not be retrieved. Please try again.' };
  }
}

export function appendUnifiedEegMarkdown(markdown, eeg) {
  if (!eeg) return markdown;
  const lines = eeg.error ? [eeg.error] : [
    eeg.message, eeg.pageSummary, eeg.pages.map(page => `- ${page}`).join('\n'),
    '### Model limitations', ...eeg.limitations,
  ];
  return `${markdown.trimEnd()}\n\n## ${EEG_TITLE}\n\n${lines.join('\n\n')}\n`;
}
