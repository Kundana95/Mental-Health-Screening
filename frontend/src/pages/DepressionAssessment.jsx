import { useRef, useState } from 'react';
import { Link } from '../components/SiteLink.jsx';
import AssessmentReport from '../components/AssessmentReport.jsx';
import ExternalAIConsent from '../components/ExternalAIConsent.jsx';
import ReportDownload from '../components/ReportDownload.jsx';
import { submitDepressionAssessment } from '../lib/depression.js';
import { CONTEXT_QUESTIONS, GAD7_QUESTIONS, PHQ9_QUESTIONS, SCORED_CHOICES } from '../lib/questionnaireContent.js';

function ScoredQuestion({ number, question, value, onChange, disabled }) {
  const groupName = `screening-answer-${number}`;
  return (
    <fieldset className="assessment-question">
      <legend>{number}. {question}</legend>
      <div className="assessment-options">
        {SCORED_CHOICES.map(({ label, score }) => (
          <label className="assessment-option" key={score}>
            <input
              type="radio"
              name={groupName}
              value={score}
              checked={value === score}
              onChange={() => onChange(score)}
              disabled={disabled}
              required
            />
            <span>{label}</span>
          </label>
        ))}
      </div>
    </fieldset>
  );
}

export default function DepressionAssessment() {
  const [phq9Responses, setPhq9Responses] = useState(() => Array(9).fill(null));
  const [gad7Responses, setGad7Responses] = useState(() => Array(7).fill(null));
  const [contextAnswers, setContextAnswers] = useState({});
  const [externalAIConsent, setExternalAIConsent] = useState(false);
  const [isSubmitting, setIsSubmitting] = useState(false);
  const [error, setError] = useState('');
  const [submitted, setSubmitted] = useState(false);
  const [results, setResults] = useState(null);
  const requestInFlight = useRef(false);

  const isComplete =
    phq9Responses.every((answer) => Number.isInteger(answer) && answer >= 0 && answer <= 3) &&
    gad7Responses.every((answer) => Number.isInteger(answer) && answer >= 0 && answer <= 3) &&
    CONTEXT_QUESTIONS.every(({ key, choices }) => choices.includes(contextAnswers[key]));

  function updateResponse(setter, index, score) {
    setter((previous) => previous.map((answer, item) => item === index ? score : answer));
    setError('');
    setSubmitted(false);
    setResults(null);
  }

  function updateContext(key, answer) {
    setContextAnswers((previous) => ({ ...previous, [key]: answer }));
    if (key === 'age_group') setExternalAIConsent(false);
    setError('');
    setSubmitted(false);
    setResults(null);
  }

  function retakeScreening() {
    setPhq9Responses(Array(9).fill(null));
    setGad7Responses(Array(7).fill(null));
    setContextAnswers({});
    setExternalAIConsent(false);
    setError('');
    setSubmitted(false);
    setResults(null);
  }

  async function handleSubmit(event) {
    event.preventDefault();
    if (!isComplete || requestInFlight.current) return;

    requestInFlight.current = true;
    setIsSubmitting(true);
    setError('');
    setSubmitted(false);
    setResults(null);
    try {
      const screeningResults = await submitDepressionAssessment({
        phq9_responses: phq9Responses,
        gad7_responses: gad7Responses,
        context_answers: contextAnswers,
        external_llm_consent: externalAIConsent,
      });
      setResults(screeningResults);
      setSubmitted(true);
    } catch (failure) {
      setError(failure.kind === 'validation'
        ? 'Some answers could not be validated. Please review the questions and try again.'
        : failure.kind === 'response'
          ? 'We couldn’t read the screening results. Please try again in a moment.'
          : 'We couldn’t reach the assessment service. Please try again in a moment.');
    } finally {
      requestInFlight.current = false;
      setIsSubmitting(false);
    }
  }

  let questionNumber = 0;
  return (
    <main className="assessment-page container">
      <Link className="text-classifier-back" to="/">← Back to home</Link>
      {!submitted && <header className="assessment-heading">
        <p className="eyebrow">A THOUGHTFUL SPACE TO CHECK IN</p>
        <h1>Depression Screening</h1>
        <p className="screening-quote">“You don't have to be okay all the time. Give yourself the same kindness you give others.”</p>
        <p>This is a screening tool, not a diagnosis.</p>
      </header>}

      {!submitted && <form className="assessment-form" onSubmit={handleSubmit}>
        {PHQ9_QUESTIONS.map((question, index) => {
          questionNumber += 1;
          return (
            <ScoredQuestion
              key={`item-${questionNumber}`}
              number={questionNumber}
              question={question}
              value={phq9Responses[index]}
              onChange={(score) => updateResponse(setPhq9Responses, index, score)}
              disabled={isSubmitting}
            />
          );
        })}
        {GAD7_QUESTIONS.map((question, index) => {
          questionNumber += 1;
          return (
            <ScoredQuestion
              key={`item-${questionNumber}`}
              number={questionNumber}
              question={question}
              value={gad7Responses[index]}
              onChange={(score) => updateResponse(setGad7Responses, index, score)}
              disabled={isSubmitting}
            />
          );
        })}

        {CONTEXT_QUESTIONS.map(({ key, label, choices }) => {
          questionNumber += 1;
          return (
            <div className="assessment-context" key={key}>
              <label htmlFor={`context-${key}`}>{questionNumber}. {label}</label>
              <select
                id={`context-${key}`}
                value={contextAnswers[key] ?? ''}
                onChange={(event) => updateContext(key, event.target.value)}
                disabled={isSubmitting}
                required
              >
                <option value="" disabled>Select an answer</option>
                {choices.map((choice) => <option key={choice} value={choice}>{choice}</option>)}
              </select>
            </div>
          );
        })}

        <ExternalAIConsent mode="depression" ageGroup={contextAnswers.age_group} checked={externalAIConsent}
          onChange={setExternalAIConsent} disabled={isSubmitting} />
        <div className="assessment-submit-row">
          <button className="button button--primary" type="submit" disabled={!isComplete || isSubmitting || submitted}>
            {isSubmitting ? 'Submitting…' : 'Submit assessment'}
          </button>
          <span className="assessment-submit-note">Your answers are used for this assessment only.</span>
        </div>
      </form>}

      {error && <p className="assessment-message assessment-message--error" role="alert">{error}</p>}
      {submitted && results && (
        <section className="screening-results" aria-label="Depression screening results">
          <AssessmentReport report={results.report} mode="individual_depression" title="Depression Screening Report" />
          <ReportDownload markdown={results.reportMarkdown} />
          <button className="button button--outline screening-results__retake" type="button" onClick={retakeScreening}>Retake Screening</button>
        </section>
      )}
    </main>
  );
}
