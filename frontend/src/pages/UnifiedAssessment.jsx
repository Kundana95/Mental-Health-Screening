import { useEffect, useRef, useState } from 'react';
import { Link } from '../components/SiteLink.jsx';
import AssessmentReport from '../components/AssessmentReport.jsx';
import ExternalAIConsent from '../components/ExternalAIConsent.jsx';
import ReportDownload from '../components/ReportDownload.jsx';
import UnifiedEeg, { UnifiedEegResult } from '../components/UnifiedEeg.jsx';
import { BIPOLAR_QUESTIONS, validateBipolarAnswers } from '../lib/bipolar.js';
import { CONTEXT_QUESTIONS, GAD7_QUESTIONS, PHQ9_QUESTIONS, SCORED_CHOICES } from '../lib/questionnaireContent.js';
import { canSubmitUnifiedAssessment, countUnifiedWords, isEligibleAdultAgeGroup, submitUnifiedAssessment, UNIFIED_GLANCE_TITLE, UNIFIED_MAX_TEXT_LENGTH, UNIFIED_MIN_TEXT_WORDS, UNIFIED_PHRASE_ALERT, unifiedReportRows, validateUnifiedText } from '../lib/unified.js';
import { analyzeUnifiedEeg, emptyUnifiedEeg, validateUnifiedEeg } from '../lib/unifiedEeg.js';

const DISCLAIMER = 'These results are experimental screenings, not a clinical diagnosis or substitute for professional assessment or care.';

function ScoredQuestion({ prefix, number, question, value, onChange, disabled, choices = SCORED_CHOICES }) {
  return (
    <fieldset className="assessment-question">
      <legend>{number}. {question}</legend>
      <div className="assessment-options">
        {choices.map(({ label, score, value: choiceValue }) => {
          const answer = score ?? choiceValue;
          return <label className="assessment-option" key={answer}>
            <input type="radio" name={`${prefix}-${number}`} value={answer} checked={value === answer}
              onChange={() => onChange(answer)} disabled={disabled} required />
            <span>{label}</span>
          </label>;
        })}
      </div>
    </fieldset>
  );
}

function SelectQuestion({ id, number, label, value, choices, onChange, disabled, numeric = false }) {
  return (
    <div className="assessment-context">
      <label htmlFor={id}>{number}. {label}</label>
      <select id={id} value={value ?? ''} onChange={event => onChange(numeric && event.target.value ? Number(event.target.value) : event.target.value)} required disabled={disabled}>
        <option value="" disabled>Select an answer</option>
        {choices.map(choice => <option key={choice} value={choice}>{choice}</option>)}
      </select>
    </div>
  );
}

function buildEmptyBipolarAnswers() {
  return Object.fromEntries(BIPOLAR_QUESTIONS.map(question => [question.key, '']));
}

export default function UnifiedAssessment() {
  const [text, setText] = useState('');
  const [phq9, setPhq9] = useState(() => Array(9).fill(null));
  const [gad7, setGad7] = useState(() => Array(7).fill(null));
  const [context, setContext] = useState({});
  const [eeg, setEeg] = useState(emptyUnifiedEeg);
  const [eegResult, setEegResult] = useState(null);
  const [externalAIConsent, setExternalAIConsent] = useState(false);
  const [bipolar, setBipolar] = useState(buildEmptyBipolarAnswers);
  const [result, setResult] = useState(null);
  const [error, setError] = useState('');
  const [busy, setBusy] = useState(false);
  const active = useRef(null);
  const input = useRef(null);
  const textLength = Array.from(text).length;
  const textError = validateUnifiedText(text);
  const eegValidation = validateUnifiedEeg(eeg);

  const isComplete = !textError && !eegValidation &&
    phq9.every(answer => Number.isInteger(answer) && answer >= 0 && answer <= 3) &&
    gad7.every(answer => Number.isInteger(answer) && answer >= 0 && answer <= 3) &&
    CONTEXT_QUESTIONS.every(({ key, choices }) => choices.includes(context[key])) &&
    !validateBipolarAnswers(bipolar);
  const adultAgeSelected = isEligibleAdultAgeGroup(context.age_group);
  const canSubmit = canSubmitUnifiedAssessment({
    complete: isComplete, ageGroup: context.age_group, consent: externalAIConsent, busy,
  });
  const submitNote = !isComplete
    ? 'Complete every required section to enable submission.'
    : adultAgeSelected && !externalAIConsent
      ? 'To generate this report, an eligible adult must opt in to external AI. Without consent, no report is generated.'
      : 'All required answers are complete.';

  useEffect(() => () => {
    active.current?.abort();
    active.current = null;
  }, []);

  function clearPriorResult() {
    setResult(null);
    setEegResult(null);
    setError('');
  }

  function reset() {
    active.current?.abort();
    active.current = null;
    setText(''); setPhq9(Array(9).fill(null)); setGad7(Array(7).fill(null));
    setContext({}); setExternalAIConsent(false); setBipolar(buildEmptyBipolarAnswers());
    setEeg(emptyUnifiedEeg());
    setEegResult(null);
    setResult(null); setError(''); setBusy(false);
    input.current?.focus();
  }

  function setResponse(setter, index, value) {
    setter(previous => previous.map((answer, item) => item === index ? value : answer));
    clearPriorResult();
  }

  async function submit(event) {
    event.preventDefault();
    if (active.current) return;
    clearPriorResult();
    const payload = {
      text,
      phq9_responses: phq9,
      gad7_responses: gad7,
      context_answers: context,
      external_llm_consent: externalAIConsent,
      bipolar_answers: Object.fromEntries(Object.entries(bipolar).map(([key, value]) => [
        key,
        ['Concentration', 'Optimisim'].includes(key) && value !== '' ? Number(value) : value,
      ])),
    };
    if (textError) { setError(textError); input.current?.focus(); return; }
    if (!isComplete) { setError(eegValidation || 'Complete every question in each section before submitting.'); return; }
    if (adultAgeSelected && !externalAIConsent) {
      setError('Explicit consent is required to generate the All-in-One AI report for an eligible adult.');
      return;
    }
    const controller = new AbortController();
    active.current = controller;
    setBusy(true);
    const options = { signal: controller.signal };
    const [core, optionalEeg] = await Promise.allSettled([
      submitUnifiedAssessment(payload, options),
      eeg.files.length ? analyzeUnifiedEeg(eeg, options) : null,
    ]);
    if (active.current !== controller) return;
    const eegOutput = optionalEeg.status === 'fulfilled' ? optionalEeg.value : { error: 'EEG analysis failed. Please try again.' };
    setEegResult(eegOutput);
    if (core.status === 'fulfilled') {
      setResult(core.value);
    } else {
      setError(core.reason.message);
    }
    active.current = null;
    setBusy(false);
  }

  const ruleDecision = result?.text_analysis.decided_by.startsWith('rule:');
  return (
    <main className="assessment-page container unified-assessment">
      <Link className="text-classifier-back" to="/">← Back to home</Link>
      {!result && <header className="assessment-heading">
        <p className="eyebrow">A THOUGHTFUL SPACE TO CHECK IN</p>
        <h1>All-in-One Assessment</h1>
        <p className="screening-quote">Share a passage and complete each section for separate experimental screening results.</p>
      </header>}
      {!result && <aside className="text-classifier-notice">
        <p>{DISCLAIMER} Text-category scores are not clinical probabilities. Avoid names and other identifying details. Responses are processed for this submission and are not saved by this feature. EEG images are processed separately by the local EEG service.</p>
      </aside>}

      {!result && <form className="assessment-form unified-form" onSubmit={submit} noValidate aria-busy={busy}>
        <section className="unified-section">
          <h2>Text analysis</h2>
          <p>The same passage is processed by the combined text classifier and the existing text classifier.</p>
          <label htmlFor="unified-text">Your text</label>
          <textarea id="unified-text" ref={input} value={text} rows={7} disabled={busy}
            onChange={event => { setText(event.target.value); clearPriorResult(); }}
            placeholder="Write a passage in your own words…" aria-describedby={`unified-count${textError ? ' unified-text-error' : ''}`}
            aria-invalid={(!!text && !!textError) || undefined} />
          <p id="unified-count" className="text-character-count">
            {countUnifiedWords(text)} words / {UNIFIED_MIN_TEXT_WORDS} minimum · {textLength.toLocaleString('en-US')} / {UNIFIED_MAX_TEXT_LENGTH.toLocaleString('en-US')} characters
          </p>
          {textError && <p id="unified-text-error" className="assessment-message assessment-message--error">{textError}</p>}
        </section>

        <section className="unified-section">
          <h2>Depression questionnaires</h2>
          {PHQ9_QUESTIONS.map((question, index) => <ScoredQuestion key={`phq-${index}`} prefix="unified-phq" number={index + 1} question={question} value={phq9[index]} onChange={value => setResponse(setPhq9, index, value)} disabled={busy} />)}
          {GAD7_QUESTIONS.map((question, index) => <ScoredQuestion key={`gad-${index}`} prefix="unified-gad" number={index + 1} question={question} value={gad7[index]} onChange={value => setResponse(setGad7, index, value)} disabled={busy} />)}
          <h3>Additional context</h3>
          {CONTEXT_QUESTIONS.map(({ key, label, choices }, index) => <SelectQuestion key={key} id={`unified-context-${key}`} number={index + 1} label={label} value={context[key]} choices={choices} onChange={value => { setContext(previous => ({ ...previous, [key]: value })); if (key === 'age_group') setExternalAIConsent(false); clearPriorResult(); }} disabled={busy} />)}
        </section>

        <section className="unified-section">
          <h2>Bipolar assessment</h2>
          {BIPOLAR_QUESTIONS.map((question, index) => {
            const numeric = !question.choices;
            const choices = question.choices ?? Array.from({ length: question.max - question.min + 1 }, (_, offset) => String(question.min + offset));
            return <SelectQuestion key={question.key} id={`unified-bipolar-${question.key}`} number={index + 1} label={question.label} value={bipolar[question.key]} choices={choices} numeric={numeric} onChange={value => { setBipolar(previous => ({ ...previous, [question.key]: value })); clearPriorResult(); }} disabled={busy} />;
          })}
          <p className="unified-section-note">These model inputs form an experimental screening prototype, not a clinical questionnaire.</p>
        </section>

        <UnifiedEeg value={eeg} onChange={value => { setEeg(value); clearPriorResult(); }}
          disabled={busy} validation={eegValidation} />

        <ExternalAIConsent mode="unified" ageGroup={context.age_group} checked={externalAIConsent}
          onChange={setExternalAIConsent} disabled={busy} />
        {error && <p className="assessment-message assessment-message--error" role="alert">{error}</p>}
        <div className="assessment-submit-row">
          <button className="button button--primary" type="submit" disabled={!canSubmit}>{busy ? 'Preparing report…' : 'Submit All-in-One Assessment'}</button>
          <span className="assessment-submit-note">{submitNote}</span>
        </div>
      </form>}

      {busy && <p className="assessment-message" role="status">Running each assessment independently…</p>}
      {!result && eegResult && <UnifiedEegResult eeg={eegResult} />}
      {result && <section className="screening-results unified-results" aria-label="All-in-One screening results" aria-live="polite">
        <AssessmentReport report={result.report} mode="all_in_one" title="All-in-One Screening Report" beforeNarrative={<>
          {result.text_analysis.crisis_flag && <aside className="assessment-message assessment-message--safety" role="status">
            <strong>{UNIFIED_PHRASE_ALERT[0]}</strong>
            <p>{UNIFIED_PHRASE_ALERT[1]}</p>
          </aside>}
          <article className="assessment-report__section assessment-report__results" aria-labelledby="unified-glance-heading">
            <h3 id="unified-glance-heading">{UNIFIED_GLANCE_TITLE}</h3>
            <table className="assessment-report__results-table" aria-labelledby="unified-glance-heading"><tbody>
              {unifiedReportRows(result).map(([label, value]) =>
                <tr key={label}><th scope="row">{label}</th><td>{value}</td></tr>)}
            </tbody></table>
            {result.text_analysis.short_text_warning && <p className="assessment-message assessment-message--safety">The text was very short, so its category may be unclear.</p>}
            {result.text_analysis.unclear && <p className="assessment-message assessment-message--safety">The classifier could not clearly distinguish a text category. This is not a clinical finding.</p>}
            {ruleDecision && <p className="assessment-message assessment-message--safety">A fixed text rule influenced this result. These rules can misclassify language, including grief-related text, and are not clinically reliable.</p>}
            <p>Each screening uses a separate method. Experimental text categories do not represent clinical probabilities. The bipolar model uses a small dataset. These screenings cannot establish or rule out a condition or replace professional assessment.</p>
          </article>
          <UnifiedEegResult eeg={eegResult} />
        </>} />
        <ReportDownload printOnly />
        <button className="button button--outline screening-results__retake" type="button" onClick={reset}>Retake All-in-One Assessment</button>
      </section>}
    </main>
  );
}
