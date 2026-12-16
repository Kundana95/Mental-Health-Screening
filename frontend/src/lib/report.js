const SECTION_TITLES = [
  'Mental Health Assessment Overview',
  'Emotional and Psychological Well-being',
  'Areas of Concern',
  'How These Experiences May Affect Daily Life',
  'Personalized Recommendations',
  'When to Seek Professional Support',
  'Evidence and References',
];

const REPORT_MODES = ['individual_depression', 'all_in_one'];

export function reportMarkdownHref(markdown) {
  if (typeof markdown !== 'string' || !markdown.trim()) return '';
  return `data:text/markdown;charset=utf-8,${encodeURIComponent(markdown)}`;
}

function isClaim(claim) {
  return claim && typeof claim.text === 'string' && Array.isArray(claim.sources) &&
    claim.sources.every(source => typeof source === 'string');
}

function hasRawScoreField(value) {
  if (Array.isArray(value)) return value.some(hasRawScoreField);
  if (!value || typeof value !== 'object') return false;
  return Object.entries(value).some(([key, nested]) =>
    /(^|_)(total_)?score($|_)/i.test(key) || hasRawScoreField(nested));
}

function containsUnexpectedDigits(value, path = []) {
  if (Array.isArray(value)) return value.some((item, index) => containsUnexpectedDigits(item, [...path, String(index)]));
  if (!value || typeof value !== 'object') {
    if (typeof value !== 'string') return false;
    const key = path.at(-1);
    if (path[0] === 'safety' || path.includes('sources') ||
        ['id', 'url', 'year', 'authors', 'title', 'source_id', 'published', 'slot'].includes(key)) return false;
    let text = value.replace(/\b(?:PHQ|GAD)[- ]?\d\b/gi, ' ');
    if (key === 'evidence_note') text = text.replace(/\b(?:19|20)\d{2}\b/g, ' ');
    return /\d/.test(text);
  }
  return Object.entries(value).some(([key, nested]) => containsUnexpectedDigits(nested, [...path, key]));
}

/** Validate and return the score-free public report from the backend. */
export function parsePublicReport(report, expectedMode) {
  const safety = report?.safety;
  const validSafety = safety && typeof safety.urgent === 'boolean' &&
    typeof safety.message === 'string' && Array.isArray(safety.helplines) &&
    safety.helplines.every(item => typeof item?.name === 'string' && typeof item?.number === 'string');
  const validGeneration = ['local_only', 'local_with_external_ai_notes', 'local_with_external_ai_narrative', 'external_gemini_only'].includes(report?.generation_mode) &&
    typeof report?.external_request_attempted === 'boolean' &&
    (!['local_with_external_ai_notes', 'local_with_external_ai_narrative', 'external_gemini_only'].includes(report.generation_mode) || report.external_request_attempted) &&
    (report?.generation_mode !== 'external_gemini_only' ||
      (report?.narrative_provider === 'gemini' &&
        JSON.stringify(report?.ai_section_numbers) === JSON.stringify([1, 2, 3, 4, 5, 6, 7])));
  const validProvenance = [report?.ai_section_numbers, report?.ai_evidence_section_numbers].every(
    list => list === undefined || (Array.isArray(list) && list.every(n => Number.isInteger(n) && n >= 1 && n <= 7)));
  const validOverview = Array.isArray(report?.overview) && report.overview.every(isClaim);
  const validLayout = Array.isArray(report?.layout) && report.layout.every((section, index) =>
    section?.number === index + 1 && section.title === SECTION_TITLES[index] &&
    Array.isArray(section.claims) && section.claims.every(isClaim));
  const validNarrative = Array.isArray(report?.narrative) && report.narrative.every(section =>
    typeof section?.heading === 'string' && Array.isArray(section.claims) && section.claims.every(isClaim));
  const validReferences = Array.isArray(report?.references) && report.references.every(reference =>
    typeof reference?.title === 'string' &&
    typeof reference?.url === 'string' && (reference.url === '' || reference.url.startsWith('https://')));
  const supportOnly = report?.status !== 'not_available' || (
    report?.layout?.length === 0 && report?.results?.length === 0 && report?.experimental?.length === 0 &&
    report?.narrative?.length === 0 && report?.patterns?.length === 0 && report?.next_steps?.length === 0 &&
    report?.limitations?.length === 0 && report?.references?.length === 0
  );

  if (!report || !REPORT_MODES.includes(report.mode) || report.mode !== expectedMode ||
      !['complete', 'not_available'].includes(report.status) || !validGeneration || !validProvenance || !validSafety || !validOverview ||
      !validLayout || !validNarrative || !validReferences || !Array.isArray(report.limitations) ||
      report.limitations.some(item => typeof item !== 'string') || typeof report.disclaimer !== 'string' ||
      !Array.isArray(report.results) || !Array.isArray(report.experimental) ||
      hasRawScoreField(report) || containsUnexpectedDigits(report) ||
      (report.status === 'complete' && report.layout.length !== 7) ||
      (report.status === 'not_available' && report.layout.length !== 0) ||
      !supportOnly ||
      (expectedMode === 'individual_depression' && report.results.some(item =>
        !['PHQ-9', 'depression_related'].includes(item?.instrument)))) {
    const error = new Error('The assessment service returned an invalid screening report.');
    error.kind = 'response';
    throw error;
  }
  return report;
}
