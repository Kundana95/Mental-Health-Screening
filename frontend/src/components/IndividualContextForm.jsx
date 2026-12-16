import { ALL_IN_ONE_CONTEXT_QUESTIONS, INDIVIDUAL_CONTEXT_QUESTIONS, OPTIONAL_CONTEXT_NOTE_LIMIT } from '../lib/individualContext.js';

export default function IndividualContextForm({ module, answers, onChange, disabled = false, unified = false }) {
  const questions = unified ? ALL_IN_ONE_CONTEXT_QUESTIONS : INDIVIDUAL_CONTEXT_QUESTIONS[module];
  if (!questions) return null;
  return <section className="individual-context" aria-labelledby={`${module}-context-heading`}>
    <h2 id={`${module}-context-heading`}>Optional personal context</h2>
    <p>These answers describe your own perspective. They do not change the model input or its category, and you may leave any unanswered.</p>
    {questions.map(({ key, label, choices }, index) => <div className="assessment-context" key={key}>
      <label htmlFor={`${module}-context-${key}`}>{label}</label>
      <select id={`${module}-context-${key}`} value={answers[key] ?? ''} disabled={disabled}
        onChange={event => onChange(key, event.target.value || undefined)}>
        <option value="">Select an answer (optional)</option>
        {choices.map(choice => <option key={choice} value={choice}>{choice}</option>)}
      </select>
    </div>)}
    {!unified && <div className="assessment-context">
      <label htmlFor={`${module}-context-anything_else`}>Anything else you would like the report to consider? (optional)</label>
      <textarea id={`${module}-context-anything_else`} maxLength={OPTIONAL_CONTEXT_NOTE_LIMIT} rows={3}
        value={answers.anything_else ?? ''} disabled={disabled}
        onChange={event => onChange('anything_else', event.target.value || undefined)} />
      <p className="assessment-submit-note">Avoid names or other identifying details. Your note stays within this assessment request.</p>
    </div>}
  </section>;
}
