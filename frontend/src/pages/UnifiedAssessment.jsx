import { useEffect, useRef, useState } from 'react';
import { Link } from '../components/SiteLink.jsx';
import AssessmentReport from '../components/AssessmentReport.jsx';
import ExternalAIConsent from '../components/ExternalAIConsent.jsx';
import IndividualContextForm from '../components/IndividualContextForm.jsx';
import ReportDownload from '../components/ReportDownload.jsx';
import { BIPOLAR_CATEGORY_COPY, BIPOLAR_QUESTIONS, validateBipolarAnswers } from '../lib/bipolar.js';
import { CLASSIFICATION_COPY } from '../lib/schizophrenia.js';
import { CONTEXT_QUESTIONS, GAD7_QUESTIONS, PHQ9_QUESTIONS, SCORED_CHOICES } from '../lib/questionnaireContent.js';
import { canSubmitUnifiedAssessment, isEligibleAdultAgeGroup, submitUnifiedAssessment, UNIFIED_MAX_TEXT_LENGTH, validateUnifiedText } from '../lib/unified.js';
import { validateAllInOneContext } from '../lib/individualContext.js';

const LABEL_TITLES = { anxiety: 'Anxiety', bipolar: 'Bipolar', depression: 'Depression', ordinary: 'Ordinary text', schizophrenia: 'Schizophrenia' };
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
  const [reportContext, setReportContext] = useState({});
  const [externalAIConsent, setExternalAIConsent] = useState(false);
  const [bipolar, setBipolar] = useState(buildEmptyBipolarAnswers);
  const [result, setResult] = useState(null);
  const [error, setError] = useState('');
  const [busy, setBusy] = useState(false);
  const active = useRef(null);
  const input = useRef(null);
  const textLength = Array.from(text).length;

  const isComplete = !validateUnifiedText(text) &&
    phq9.every(answer => Number.isInteger(answer) && answer >= 0 && answer <= 3) &&
    gad7.every(answer => Number.isInteger(answer) && answer >= 0 && answer <= 3) &&
    CONTEXT_QUESTIONS.every(({ key, choices }) => choices.includes(context[key])) &&
    !validateAllInOneContext(reportContext) &&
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

  useEffect(() => () => active.current?.abort(), []);

  function clearPriorResult() {
    setResult(null);
    setError('');
  }

  function reset() {
    active.current?.abort();
    active.current = null;
    setText(''); setPhq9(Array(9).fill(null)); setGad7(Array(7).fill(null));
    setContext({}); setExternalAIConsent(false); setBipolar(buildEmptyBipolarAnswers());
    setReportContext({});
    setResult(null); setError(''); setBusy(false);
    input.current?.focus();
  }

  function setResponse(setter, index, value) {
    setter(previous => previous.map((answer, item) => item === index ? value : answer));
    clearPriorResult();
  }

  async function submit(event) {
    event.preventDefault();
    if (busy) return;
    clearPriorResult();
    const payload = {
      text,
      phq9_responses: phq9,
      gad7_responses: gad7,
      context_answers: context,
      report_context: reportContext,
      external_llm_consent: externalAIConsent,
      bipolar_answers: Object.fromEntries(Object.entries(bipolar).map(([key, value]) => [
        key,
        ['Concentration', 'Optimisim'].includes(key) && value !== '' ? Number(value) : value,
      ])),
    };
    const invalid = !isComplete ? 'Complete every question in each section before submitting.' : '';
    if (invalid) { setError(invalid); input.current?.focus(); return; }
    if (adultAgeSelected && !externalAIConsent) {
      setError('Explicit consent is required to generate the All-in-One AI report for an eligible adult.');
      return;
    }
    const controller = new AbortController();
    active.current = controller;
    setBusy(true);
    try {
      const value = await submitUnifiedAssessment(payload, { signal: controller.signal });
      if (active.current === controller) setResult(value);
    } catch (failure) {
      if (active.current === controller && failure.name !== 'AbortError') setError(failure.message);
    } finally {
      if (active.current === controller) { active.current = null; setBusy(false); }
    }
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
        <p>{DISCLAIMER} Text-category scores are not clinical probabilities. Avoid names and other identifying details. Responses are processed for this submission and are not saved by this feature. The EEG image workflow remains separate.</p>
      </aside>}

      {!result && <form className="assessment-form unified-form" onSubmit={submit} noValidate aria-busy={busy}>
        <section className="unified-section">
          <h2>Text analysis</h2>
          <p>The same passage is processed by the combined text classifier and the existing text classifier.</p>
          <label htmlFor="unified-text">Your text</label>
          <textarea id="unified-text" ref={input} value={text} rows={7} disabled={busy}
            onChange={event => { setText(event.target.value); clearPriorResult(); }}
            placeholder="Write a passage in your own words…" aria-describedby="unified-count" />
          <p id="unified-count" className="text-character-count">{textLength.toLocaleString('en-US')} / {UNIFIED_MAX_TEXT_LENGTH.toLocaleString('en-US')} characters</p>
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

        <section className="unified-section">
          <IndividualContextForm module="unified" unified answers={reportContext}
            onChange={(key, value) => { setReportContext(previous => ({ ...previous, [key]: value })); clearPriorResult(); }}
            disabled={busy} />
        </section>

        <ExternalAIConsent mode="unified" ageGroup={context.age_group} checked={externalAIConsent}
          onChange={setExternalAIConsent} disabled={busy} />
        {error && <p className="assessment-message assessment-message--error" role="alert">{error}</p>}
        <div className="assessment-submit-row">
          <button className="button button--primary" type="submit" disabled={!canSubmit}>{busy ? 'Preparing report…' : 'Submit All-in-One Assessment'}</button>
          <span className="assessment-submit-note">{submitNote}</span>
        </div>
      </form>}

      {busy && <p className="assessment-message" role="status">Running each assessment independently…</p>}
      {result && <section className="screening-results unified-results" aria-label="All-in-One screening results" aria-live="polite">
        <AssessmentReport report={result.report} mode="all_in_one" title="All-in-One Screening Report" />
        <ReportDownload markdown={result.reportMarkdown} />
        <p className="unified-report-note">Each experimental model result uses a separate method. Text-category scores are not clinical probabilities.</p>
        <article className="screening-result-card">
          <h3>Text screening output</h3>
          <p className="unified-prediction">{result.text_analysis.unclear ? result.text_analysis.title : LABEL_TITLES[result.text_analysis.label]}</p>
          {result.text_analysis.short_text_warning && <p className="assessment-message assessment-message--safety">The text was very short, so its category may be unclear.</p>}
          {result.text_analysis.unclear && <p className="assessment-message assessment-message--safety">The classifier could not clearly distinguish a text category. This is not a clinical finding.</p>}
          {ruleDecision && <p className="assessment-message assessment-message--safety">A fixed text rule influenced this result. These rules can misclassify language, including grief-related text, and are not clinically reliable.</p>}
          <p className="unified-score-note">This experimental text category is not a clinical probability or diagnosis.</p>
        </article>
        <article className="screening-result-card"><h3>Bipolar assessment</h3><p className="unified-prediction">{BIPOLAR_CATEGORY_COPY[result.bipolar.category]}</p><p>This experimental model is based on a small dataset and cannot confirm or rule out bipolar disorder.</p></article>
        <article className="screening-result-card"><h3>Schizophrenia-related text classification</h3><p className="unified-prediction">{CLASSIFICATION_COPY[result.schizophrenia_text.category]}</p><p>This experimental text classification is not a diagnosis and cannot establish or rule out schizophrenia.</p></article>
        {result.text_analysis.crisis_flag && <aside className="assessment-message assessment-message--safety" role="status">
          <strong>An automated phrase flag was detected. It is not a safety assessment.</strong>
          <p>If you may be in immediate danger, contact local emergency services or someone you trust now.</p>
        </aside>}
        <p className="screening-results__disclaimer">{DISCLAIMER} The text and questionnaire components are separate experimental outputs; seek professional assessment for concerns.</p>
        <button className="button button--outline screening-results__retake" type="button" onClick={reset}>Retake All-in-One Assessment</button>
      </section>}
    </main>
  );
}
