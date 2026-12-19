import { useEffect, useState } from 'react';

const ADULT_AGE_GROUPS = new Set(['18–24', '25–34', '35–44', '45 and above']);
const PROVIDERS = {
  gemini: { name: 'Google Gemini', terms: 'https://ai.google.dev/gemini-api/terms' },
  groq: { name: 'Groq', terms: 'https://console.groq.com/docs/your-data' },
  openai: { name: 'OpenAI', terms: 'https://developers.openai.com/api/docs/guides/your-data' },
};

const AGE_GROUPS = ['Under 18', '18–24', '25–34', '35–44', '45 and above', 'Prefer not to say'];

export default function ExternalAIConsent({ ageGroup, checked, onChange, disabled = false,
  individual = false, mode = 'depression', onAgeGroupChange, hasPersonalContext = true }) {
  const [provider, setProvider] = useState(null);
  const [configLoaded, setConfigLoaded] = useState(false);
  const [configFailed, setConfigFailed] = useState(false);

  useEffect(() => {
    let active = true;
    fetch('/api/report/config', { cache: 'no-store' })
      .then(response => response.ok ? response.json() : null)
      .then(config => {
        if (active) {
          setProvider(['gemini', 'groq', 'openai'].includes(config?.provider) && config?.enabled === true
            ? config.provider : 'none');
          setConfigLoaded(true);
        }
      })
      .catch(() => {
        if (active) {
          setProvider('none');
          setConfigFailed(true);
          setConfigLoaded(true);
        }
      });
    return () => { active = false; };
  }, []);

  const adult = ADULT_AGE_GROUPS.has(ageGroup);
  const llmOnly = mode === 'unified';
  const service = PROVIDERS[provider];
  const ageInputId = mode === 'depression' ? 'context-age_group'
    : mode === 'unified' ? 'unified-context-age_group' : 'report-age-group';
  const dataDisclosure = individual
    ? `If you opt in, the external service receives this module’s experimental category${hasPersonalContext ? ' and selected structured report-context answers (your reason, duration, current challenge, perceived impact, and support preference)' : ''}, plus relevant excerpts retrieved from the local evidence library. For text screening, a limited set of locally recognized experience themes may also be sent. It does not receive your submitted text, EEG images, raw model inputs, age group, free-text notes, or classifier confidence values.`
    : mode === 'unified'
      ? 'If you opt in, the external service receives the questionnaire severity interpretations and endorsed symptom names and response frequencies (excluding the PHQ-9 question 9 response), the experimental multiclass and schizophrenia-text labels, locally recognized themes from your text, and selected report-context choices about current status, sleep, stress, physical activity, and emotional support. Relevant excerpts retrieved from the local evidence library are also included. It does not receive your name, age group, raw totals or answers, raw submitted text, EEG images or results, tobacco/nicotine or alcohol answers, classifier confidence values, or a follow-up flag.'
      : 'If you opt in, the external service receives the questionnaire severity interpretations and endorsed symptom names and response frequencies (excluding the PHQ-9 question 9 response), and selected report-context choices about current status, sleep, stress, physical activity, and emotional support. Relevant excerpts retrieved from the local evidence library are also included. It does not receive your name, age group, raw totals or answers, submitted free text, tobacco/nicotine or alcohol answers, classifier confidence values, or a follow-up flag.';
  const gateMessage = !adult
    ? <>{llmOnly ? 'A Gemini report is available only for an eligible adult age group. No report will be generated for other age selections.' : 'Select an eligible adult age group above to enable the optional consent checkbox. If you select Under 18 or Prefer not to say, your report will be generated locally.'} <a href={`#${ageInputId}`} onClick={() => document.getElementById(ageInputId)?.focus()}>Go to age group</a>.</>
      : !configLoaded
      ? 'Checking whether an external AI service is available. Your answers will not be sent unless you actively opt in.'
      : configFailed
        ? llmOnly ? 'Gemini availability could not be confirmed. The assessment report will not be generated unless Gemini is available.' : 'The server’s provider configuration could not be checked. Your screening will still run. If you opt in and a provider is configured when you submit, the disclosed information may be sent to it; otherwise the report will be local.'
      : !service
      ? llmOnly ? 'Gemini is not configured on this server. The All-in-One report cannot be generated.' : 'External AI report generation is not configured on this server. Your screening will still run and produce a local report. No external request will be made for this submission.'
        : '';

  return <fieldset className="assessment-consent" disabled={disabled}>
    <legend>Optional external AI report generation</legend>
    {individual && <label className="assessment-consent__age" htmlFor="report-age-group">
      Age group (used only to check adult eligibility)
      <select id="report-age-group" value={ageGroup ?? ''} disabled={disabled}
        onChange={event => onAgeGroupChange(event.target.value || null)}>
        <option value="">Select an age group</option>
        {AGE_GROUPS.map(group => <option key={group} value={group}>{group}</option>)}
      </select>
    </label>}
    <p>
      This optional choice is for adults only. {dataDisclosure} The report generator uses this information to draft the complete narrative. Adult eligibility is based on the age group you self-report; it is not independently verified. A direct API caller could submit an adult age group and consent value, so this prototype does not provide verified adult-only processing. The age group is used only by this application and is not sent to the provider. The provider processes this prompt; {service ? <>review <a href={service.terms} target="_blank" rel="noreferrer">{service.name}'s data terms</a> before opting in.</> : 'the provider depends on this server’s configuration.'} Scoring, predictions, and safety handling stay in the existing application logic.
    </p>
    <label className="assessment-consent__choice">
      <input type="checkbox" checked={checked} disabled={!adult}
        onChange={event => onChange(event.target.checked)} />
      {service
        ? 'I consent to sending the assessment information described above to an external AI service to generate a personalized narrative report.'
        : 'If an external AI service is configured for this submission, I consent to sending the assessment information described above to generate a personalized narrative report.'}
    </label>
    <p className="assessment-consent__note" role="note">
      {gateMessage || (llmOnly
        ? 'Consent is optional. Without consent, the assessment report will not be generated. Gemini-generated content is checked automatically, not by a person.'
        : 'Consent is optional. If you leave this unchecked, you will still receive the locally generated report. Any external AI narrative is checked automatically, not by a person.')}
    </p>
    {!llmOnly && !adult && configLoaded && !configFailed && !service &&
      <p className="assessment-consent__note">External AI is not configured on this server. Reports will be generated locally.</p>}
  </fieldset>;
}
