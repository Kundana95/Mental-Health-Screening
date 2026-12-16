const titles = [
  'Mental Health Assessment Overview',
  'Emotional and Psychological Well-being',
  'Areas of Concern',
  'How These Experiences May Affect Daily Life',
  'Personalized Recommendations',
  'When to Seek Professional Support',
  'Evidence and References',
];

export function makeReport(mode = 'individual_depression', status = 'complete') {
  return {
    mode,
    generation_mode: 'local_only',
    external_request_attempted: false,
    status,
    safety: {
      urgent: true,
      message: 'Contact support or emergency services if you feel unsafe.',
      helplines: [{ name: 'Emergency services', number: '112' }],
    },
    overview: [{ text: 'This screening report summarizes the answers provided.', sources: [] }],
    results: status === 'not_available' ? [] : mode === 'individual_depression'
      ? [{ instrument: 'PHQ-9', heading: 'Depression screening', band: 'Mild', follow_up_suggested: false, explanation: [] }]
      : [
        { instrument: 'PHQ-9', heading: 'PHQ-9 screening', band: 'Mild', follow_up_suggested: false, explanation: [] },
        { instrument: 'GAD-7', heading: 'GAD-7 screening', band: 'Minimal', follow_up_suggested: false, explanation: [] },
      ],
    experimental: [],
    narrative: [],
    layout: status === 'complete' ? titles.map((title, index) => ({
      number: index + 1,
      title,
      status: 'supported',
      claims: [{ text: index === 0 ? 'Your responses suggest a mild level of low mood.' : 'This report is a screening summary.', sources: [] }],
    })) : [],
    patterns: [],
    next_steps: [],
    limitations: status === 'not_available' ? [] : ['Screening cannot establish a diagnosis.'],
    references: [],
    disclaimer: 'This screening is not a clinical diagnosis.',
  };
}
