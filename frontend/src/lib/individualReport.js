const SECTION_TITLES = [
  'Your Screening Overview', 'Understanding Your Results', 'Patterns Worth Noticing',
  'Everyday Well-being', 'Personalized Recommendations', 'Professional Support',
  'Screening Summary',
];
const CATEGORIES = {
  academic_anxiety: ['Minimal Anxiety', 'Mild Anxiety', 'Moderate Anxiety', 'Severe Anxiety'],
  bipolar: ['Bipolar Type 1', 'Bipolar Type 2', 'No Bipolar Indication'],
  schizophrenia_text: ['general_community', 'schizophrenia_community'],
  schizophrenia_eeg: ['healthy', 'schizophrenia', 'unable'],
};
const GENERATION_MODES = ['local_only', 'local_with_external_ai_narrative'];

export function parseIndividualReport(report, markdown, expectedModule) {
  const containsResultNumber = (text) =>
    /\b(?:PHQ|GAD)\s*-?\s*\d+\b|\b(?:score|confidence|probability|percentage)\b[^.\n]{0,32}\b\d+(?:\.\d+)?%?|\b\d+\s*(?:out of|\/)\s*\d+\b/i.test(text);
  if (!report || report.status !== 'complete' || report.module !== expectedModule ||
      !CATEGORIES[expectedModule]?.includes(report.category) ||
      typeof report.title !== 'string' || typeof report.category !== 'string' || typeof report.result_label !== 'string' ||
      typeof report.disclaimer !== 'string' || !['deterministic_template', 'llm_narrative'].includes(report.generation) ||
      !GENERATION_MODES.includes(report.generation_mode) || typeof report.external_request_attempted !== 'boolean' ||
      (report.generation_mode === 'local_with_external_ai_narrative' && !report.external_request_attempted) ||
      !Array.isArray(report.references) || report.references.some(reference =>
        typeof reference?.title !== 'string' || typeof reference?.url !== 'string' ||
        (reference.url !== '' && !reference.url.startsWith('https://'))) ||
      !Array.isArray(report.sections) || report.sections.length !== SECTION_TITLES.length ||
      report.sections.some((section, index) => section?.title !== SECTION_TITLES[index] ||
        typeof section.text !== 'string' || containsResultNumber(section.text)) ||
      typeof markdown !== 'string' || !markdown.trim()) {
    const error = new Error('The assessment service returned an invalid screening report.');
    error.kind = 'response';
    throw error;
  }
  return report;
}
