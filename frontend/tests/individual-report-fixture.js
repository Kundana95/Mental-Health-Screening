export const INDIVIDUAL_TITLES = [
  'Your Screening Overview', 'Understanding Your Results', 'Patterns Worth Noticing',
  'Everyday Well-being', 'Personalized Recommendations', 'Professional Support',
  'Screening Summary',
];

export function individualReport(module, category) {
  return {
    status: 'complete', module, title: 'Synthetic screening report', category, result_label: category,
    sections: INDIVIDUAL_TITLES.map(title => ({ title, text: 'Synthetic output only; not a diagnosis.' })),
    disclaimer: 'Synthetic test report only.', generation: 'deterministic_template',
    generation_mode: 'local_only', external_request_attempted: false, references: [],
  };
}
