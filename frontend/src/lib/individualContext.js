export const INDIVIDUAL_CONTEXT_QUESTIONS = Object.freeze({
  academic_anxiety: Object.freeze([
    { key: 'reason', label: 'What brought you to this screening?', choices: ['Study pressure has been on my mind', 'A recent academic situation prompted me', 'Someone suggested I try this screening', 'I am exploring the tool', 'Prefer not to say'] },
    { key: 'duration', label: 'How long have you been thinking about this concern?', choices: ['Less than a month', '1–6 months', 'More than 6 months', 'It varies', 'Not sure', 'Prefer not to say'] },
    { key: 'impact', label: 'Which parts of everyday life, if any, feel affected?', choices: ['Studies or work', 'Relationships or social life', 'Daily routines', 'More than one area', 'None that I want to report', 'Not sure', 'Prefer not to say'] },
    { key: 'challenge', label: 'What feels most difficult in your academic situation?', choices: ['Planning or starting study tasks', 'Keeping up with workload', 'Deadlines or exam preparation', 'Balancing study with other parts of life', 'Something else', 'Prefer not to say'] },
    { key: 'support_preference', label: 'What kind of information or support would feel useful?', choices: ['Practical study routine ideas', 'Help planning workload or deadlines', 'Someone to talk with', 'Information about professional support', "Understanding the tool's limits", 'Something else', 'Prefer not to say'] },
  ]),
  bipolar: Object.freeze([
    { key: 'reason', label: 'What brought you to this screening?', choices: ['Something about my situation made me curious', 'A concern I have been reflecting on', 'Someone suggested I try this screening', 'I am exploring the tool', 'Prefer not to say'] },
    { key: 'duration', label: 'How long have you been thinking about this concern?', choices: ['Less than a month', '1–6 months', 'More than 6 months', 'It varies', 'Not sure', 'Prefer not to say'] },
    { key: 'impact', label: 'Which parts of everyday life, if any, feel affected?', choices: ['Studies or work', 'Relationships or social life', 'Daily routines', 'More than one area', 'None that I want to report', 'Not sure', 'Prefer not to say'] },
    { key: 'challenge', label: 'What feels most difficult at the moment?', choices: ['Making sense of my situation', 'Managing everyday responsibilities', 'Deciding what support to seek', 'Talking about my concerns', 'Something else', 'Prefer not to say'] },
    { key: 'support_preference', label: 'What kind of information or support would feel useful?', choices: ["Help understanding this screening's limits", 'Someone to talk with', 'Information about professional support', 'Practical next-step information', 'I am not looking for a next step right now', 'Something else', 'Prefer not to say'] },
  ]),
  schizophrenia: Object.freeze([
    { key: 'reason', label: 'What brought you to these research tools?', choices: ['I was curious about how the text or EEG tool works', 'Something I shared or an image prompted me', 'Someone suggested I try these tools', 'I am exploring the tools', 'Prefer not to say'] },
    { key: 'duration', label: 'How long have you been thinking about this concern?', choices: ['Less than a month', '1–6 months', 'More than 6 months', 'It varies', 'Not sure', 'Prefer not to say'] },
    { key: 'impact', label: 'Which parts of everyday life, if any, feel affected?', choices: ['Studies or work', 'Relationships or social life', 'Daily routines', 'More than one area', 'None that I want to report', 'Not sure', 'Prefer not to say'] },
    { key: 'challenge', label: 'What would you most like this report to recognize?', choices: ['My reason for trying the tool', 'How this concern affects my day', 'What I am unsure about', 'What the tool can and cannot tell me', 'Something else', 'Prefer not to say'] },
    { key: 'support_preference', label: 'What kind of information or support would feel useful?', choices: ["A clear explanation of the tools' limits", 'Someone to talk with', 'Information about professional support', 'Practical next-step information', 'I am not looking for a next step right now', 'Something else', 'Prefer not to say'] },
  ]),
});

export const ALL_IN_ONE_CONTEXT_QUESTIONS = Object.freeze([
  { key: 'assessment_reason', label: 'What brought you to this assessment?', choices: ['I wanted to reflect on something I have noticed', 'A recent situation prompted me', 'Someone suggested I try this assessment', 'I am exploring the tool', 'Prefer not to say'] },
  { key: 'perceived_daily_impact', label: 'Which parts of everyday life, if any, feel affected?', choices: ['Studies or work', 'Relationships or social life', 'Daily routines', 'More than one area', 'None that I want to report', 'Not sure', 'Prefer not to say'] },
  { key: 'support_preference', label: 'What kind of information or support would feel useful?', choices: ['Practical ideas for daily routines', 'Someone to talk with', 'Information about professional support', "Help understanding the tool's limits", 'I am not looking for a next step right now', 'Prefer not to say'] },
]);

export const OPTIONAL_CONTEXT_NOTE_LIMIT = 1000;

export function validateIndividualContext(module, context = {}) {
  const questions = INDIVIDUAL_CONTEXT_QUESTIONS[module] ??
    (['schizophrenia_text', 'schizophrenia_eeg'].includes(module) ? INDIVIDUAL_CONTEXT_QUESTIONS.schizophrenia : null);
  if (!questions || !context || typeof context !== 'object' || Array.isArray(context)) return 'Review the optional context answers.';
  const keys = new Set([...questions.map(({ key }) => key), 'anything_else']);
  if (Object.keys(context).some(key => !keys.has(key))) return 'Review the optional context answers.';
  for (const question of questions) {
    const value = context[question.key];
    if (value != null && value !== '' && !question.choices.includes(value)) return 'Choose a listed answer for each context question.';
  }
  const note = context.anything_else;
  if (note != null && (typeof note !== 'string' || Array.from(note).length > OPTIONAL_CONTEXT_NOTE_LIMIT)) return 'Keep the optional note within 1,000 characters.';
  return '';
}

export function validateAllInOneContext(context = {}) {
  if (!context || typeof context !== 'object' || Array.isArray(context) ||
      Object.keys(context).some(key => !ALL_IN_ONE_CONTEXT_QUESTIONS.some(question => question.key === key)) ||
      ALL_IN_ONE_CONTEXT_QUESTIONS.some(({ key, choices }) => context[key] != null && context[key] !== '' && !choices.includes(context[key]))) {
    return 'Review the optional personal context answers.';
  }
  return '';
}
