import { useEffect, useRef, useState } from 'react';
import { Link } from '../components/SiteLink.jsx';
import IndividualReport from '../components/IndividualReport.jsx';
import ExternalAIConsent from '../components/ExternalAIConsent.jsx';
import { parseIndividualReport } from '../lib/individualReport.js';
import { analyzeText, countTextWords, MAX_TEXT_LENGTH, MIN_TEXT_WORDS, validateText } from '../lib/schizophrenia.js';

const MAX_FILES = 5;
const MAX_BYTES = 5 * 1024 * 1024;
const EMPTY_SETTINGS = { sensitivity_uv_per_mm: '', paper_speed_mm_per_s: '', page_seconds: '', montage: '' };
const EEG_WARNING = 'Research demonstration only. Performance better than chance has not been established, and the model has not been validated on real hospital EEG reports. Do not use this result to make medical decisions.';
const EEG_LABELS = {
  healthy: 'EEG pattern resembles the healthy control research group.',
  schizophrenia: 'EEG pattern resembles the schizophrenia research group.',
  unable: 'Unable to reliably classify the uploaded EEG image.',
};

function ImagePreview({ file }) {
  const [url, setUrl] = useState('');
  useEffect(() => {
    const objectUrl = URL.createObjectURL(file);
    setUrl(objectUrl);
    return () => URL.revokeObjectURL(objectUrl);
  }, [file]);
  return url ? <img src={url} alt="Selected EEG waveform preview" /> : null;
}

async function analyzeEEG(files, settings, signal) {
  const body = new FormData();
  files.forEach(file => body.append('files', file, 'page' + (file.name.match(/\.(png|jpe?g)$/i)?.[0] || '.png')));
  Object.entries(settings).forEach(([key, value]) => body.append(key, value));
  body.append('external_llm_consent', 'false');
  const response = await fetch('/api/schizophrenia/eeg/analyze', {
    method: 'POST', body, signal, cache: 'no-store',
  });
  if (!response.ok) {
    let detail;
    try { detail = (await response.json()).detail; } catch {}
    throw new Error(typeof detail === 'string' ? detail : `EEG service unavailable (HTTP ${response.status}).`);
  }
  const result = await response.json();
  if (!result || !Object.hasOwn(EEG_LABELS, result.result)) throw new Error('Unexpected EEG response.');
  const report = parseIndividualReport(result.report, result.report_markdown, 'schizophrenia_eeg');
  if (report.category !== result.result) throw new Error('Unexpected EEG response.');
  return result;
}

function EegReportDetails({ result }) {
  const settings = result.settings_used;
  return <>
    <article className="assessment-report__section">
      <h3>Image review</h3>
      <p>Pages accepted: {result.pages_accepted} · Rejected: {result.pages_rejected}</p>
      {result.result === 'unable' && <p>{result.message}</p>}
      <ul className="assessment-report__claims">{result.pages?.map((page, index) =>
        <li key={index}>Page {index + 1} — {page.accepted
          ? 'Accepted' : `Rejected: ${page.reasons?.join('; ') || 'Compatibility checks failed.'}`}</li>)}</ul>
    </article>
    {settings && <article className="assessment-report__section">
      <h3>Recording settings</h3>
      <table className="assessment-report__results-table"><tbody>
        <tr><th scope="row">Sensitivity</th><td>{settings.sensitivity_uv_per_mm} µV/mm</td></tr>
        <tr><th scope="row">Paper speed</th><td>{settings.paper_speed_mm_per_s} mm/s</td></tr>
        <tr><th scope="row">Page duration</th><td>{settings.page_seconds} seconds</td></tr>
        <tr><th scope="row">Montage</th><td>{settings.montage}</td></tr>
      </tbody></table>
    </article>}
    <article className="assessment-report__section">
      <h3>Research validation and limitations</h3>
      <p className="schizo-warning">{EEG_WARNING}</p>
      {result.validation?.method && <p>Validation method: {result.validation.method}.</p>}
      {result.validation?.known_confound && <p>Known limitation: {result.validation.known_confound}.</p>}
    </article>
  </>;
}

export default function SchizophreniaAssessment() {
  const [text, setText] = useState('');
  const [files, setFiles] = useState([]);
  const [settings, setSettings] = useState({ ...EMPTY_SETTINGS });
  const [ageGroup, setAgeGroup] = useState('');
  const [externalAIConsent, setExternalAIConsent] = useState(false);
  const [confirmed, setConfirmed] = useState(false);
  const [fileError, setFileError] = useState('');
  const [formError, setFormError] = useState('');
  const [textState, setTextState] = useState(null);
  const [eegState, setEegState] = useState(null);
  const [busy, setBusy] = useState(false);
  const [dragging, setDragging] = useState(false);
  const active = useRef(null);
  const textarea = useRef(null);
  const fileInput = useRef(null);
  const results = useRef(null);
  const characterCount = Array.from(text).length;
  const wordCount = countTextWords(text);
  const textError = validateText(text);

  useEffect(() => () => {
    active.current?.abort();
    active.current = null;
  }, []);

  function clearResults() {
    setTextState(null);
    setEegState(null);
    setFormError('');
  }

  function addFiles(incoming) {
    if (busy) return;
    const candidates = Array.from(incoming || []);
    if (!candidates.length) return;
    if (files.length + candidates.length > MAX_FILES) {
      setFileError('Select no more than five EEG images.');
      return;
    }
    if (candidates.some(file => !/\.(png|jpe?g)$/i.test(file.name) || file.size === 0 || file.size > MAX_BYTES)) {
      setFileError('Use non-empty JPG, JPEG or PNG images up to 5 MB each.');
      return;
    }
    setFiles(old => [...old, ...candidates]);
    setConfirmed(false);
    setFileError('');
    clearResults();
  }

  function removeFile(index) {
    setFiles(old => old.filter((_, i) => i !== index));
    setConfirmed(false);
    setFileError('');
    clearResults();
  }

  function updateSetting(key, value) {
    setSettings(old => ({ ...old, [key]: value }));
    setConfirmed(false);
    clearResults();
  }

  function reset() {
    setText('');
    setFiles([]);
    setSettings({ ...EMPTY_SETTINGS });
    setAgeGroup('');
    setExternalAIConsent(false);
    setConfirmed(false);
    setFileError('');
    if (fileInput.current) fileInput.current.value = '';
    clearResults();
    textarea.current?.focus();
  }

  async function handleSubmit(event) {
    event.preventDefault();
    if (active.current) return;
    clearResults();
    if (textError) {
      setFormError(textError);
      textarea.current?.focus();
      return;
    }
    if (files.length && (
      !confirmed || !['bipolar', 'referential'].includes(settings.montage) ||
      ['sensitivity_uv_per_mm', 'paper_speed_mm_per_s', 'page_seconds'].some(key =>
        !settings[key] || !Number.isFinite(Number(settings[key])) || Number(settings[key]) <= 0)
    )) {
      setFormError('Enter the actual EEG calibration values and confirm the research-use conditions.');
      return;
    }

    const controller = new AbortController();
    active.current = controller;
    setBusy(true);
    setTextState({ status: 'loading' });
    if (files.length) setEegState({ status: 'loading' });

    async function run(task, update, timeoutMs, fallback) {
      const child = new AbortController();
      const abort = () => child.abort();
      controller.signal.addEventListener('abort', abort, { once: true });
      let timedOut = false;
      const timer = setTimeout(() => { timedOut = true; child.abort(); }, timeoutMs);
      try {
        const value = await task(child.signal);
        if (active.current === controller) update({ status: 'done', value });
      } catch (error) {
        if (active.current === controller) {
          update({ status: 'error', message: timedOut ? 'Analysis timed out. Please try again.' : error.message || fallback });
        }
      } finally {
        clearTimeout(timer);
        controller.signal.removeEventListener('abort', abort);
      }
    }

    const tasks = [run(signal => analyzeText(text, { signal, ageGroup, externalLLMConsent: externalAIConsent }), setTextState, externalAIConsent ? 120000 : 60000, 'Text analysis failed.')];
    if (files.length) {
      tasks.push(run(signal => analyzeEEG(files, settings, signal), setEegState, 120000, 'EEG analysis failed.'));
    }
    await Promise.allSettled(tasks);
    if (active.current === controller) {
      active.current = null;
      setBusy(false);
      results.current?.scrollIntoView({ block: 'nearest' });
    }
  }

  const showResults = textState || eegState;
  return (
    <main className="assessment-page text-classifier-page container schizophrenia-dual">
      <Link className="text-classifier-back" to="/">← Back to home</Link>
      <header className="assessment-heading">
        <p className="eyebrow">A THOUGHTFUL SPACE TO CHECK IN</p>
        <h1>Schizophrenia-related Screening</h1>
        <p className="screening-quote">“Your experiences deserve to be heard with care and understanding.”</p>
      </header>

      <aside className="text-classifier-notice">
        <p>These experimental research classifiers cannot establish or rule out schizophrenia. They are not a clinical assessment or diagnosis. For concerns, speak with a qualified mental-health professional.</p>
      </aside>

      <form onSubmit={handleSubmit} noValidate aria-busy={busy}>
        <div className="schizo-input-grid">
          <section className="assessment-form text-classifier-form schizo-card">
            <div className="schizo-card-top"><span className="schizo-step">01</span><span className="schizo-tag">Required</span></div>
            <h2>Text Screening</h2>
            <p className="text-classifier-intro">Share a paragraph in your own words.</p>
            <label htmlFor="schizophrenia-text">Your paragraph</label>
            <textarea id="schizophrenia-text" ref={textarea} value={text} rows={9} required disabled={busy}
              onChange={event => { setText(event.target.value); clearResults(); }}
              placeholder="Write your paragraph here…" autoComplete="off" spellCheck={false}
              aria-describedby="text-character-count"
              aria-invalid={characterCount > MAX_TEXT_LENGTH || undefined} />
            <p id="text-character-count" className={`text-character-count${characterCount > MAX_TEXT_LENGTH ? ' text-character-count--invalid' : ''}`}>
              {wordCount} words (minimum {MIN_TEXT_WORDS}) · {characterCount.toLocaleString('en-US')} / 4,000 characters
            </p>
            <button className="button button--outline" type="button" disabled={busy || !text}
              onClick={() => { setText(''); clearResults(); textarea.current?.focus(); }}>Clear text</button>
            <p className="schizo-model">MentalBERT V6 · Experimental text classifier</p>
          </section>

          <section className="assessment-form text-classifier-form schizo-card">
            <div className="schizo-card-top"><span className="schizo-step">02</span><span className="schizo-tag">Optional</span></div>
            <h2>EEG Screening</h2>
            <p className="text-classifier-intro">Add de-identified research EEG waveform images for a separate experimental analysis.</p>
            <p className="schizo-warning">{EEG_WARNING}</p>
            <div className={`schizo-drop${dragging ? ' is-dragging' : ''}`}
              onDragOver={event => { event.preventDefault(); if (!busy) setDragging(true); }}
              onDragLeave={() => setDragging(false)}
              onDrop={event => { event.preventDefault(); setDragging(false); addFiles(event.dataTransfer.files); }}>
              <span className="schizo-upload-icon" aria-hidden="true">↑</span>
              <strong>Upload EEG waveform images</strong>
              <span>Drag and drop or browse files</span>
              <button className="button button--outline" type="button" disabled={busy}
                onClick={() => fileInput.current?.click()}>Browse files</button>
              <input ref={fileInput} type="file" accept=".png,.jpg,.jpeg" multiple hidden disabled={busy}
                onChange={event => { addFiles(event.target.files); event.target.value = ''; }} />
              <small>PNG, JPG, JPEG · Up to 5 pages · 5 MB each</small>
            </div>
            {fileError && <p className="schizo-error" role="alert">{fileError}</p>}
            {!!files.length && <>
              <div className="schizo-files">
                {files.map((file, index) => <div className="schizo-file" key={`${file.name}-${index}`}>
                  <ImagePreview file={file} />
                  <span>Page {index + 1}</span>
                  <button type="button" disabled={busy} onClick={() => removeFile(index)} aria-label={`Remove EEG page ${index + 1}`}>Remove</button>
                </div>)}
              </div>
              <div className="schizo-calibration">
                <h3>Report calibration</h3>
                <p>Use the values on the original research image; do not guess.</p>
                {[
                  ['sensitivity_uv_per_mm', 'Sensitivity (µV/mm)'],
                  ['paper_speed_mm_per_s', 'Paper speed (mm/s)'],
                  ['page_seconds', 'Page duration (seconds)'],
                ].map(([key, label]) => <label key={key}>{label}
                  <input type="number" min="0.001" step="any" value={settings[key]} disabled={busy}
                    onChange={event => updateSetting(key, event.target.value)} />
                </label>)}
                <label>Montage
                  <select value={settings.montage} disabled={busy} onChange={event => updateSetting('montage', event.target.value)}>
                    <option value="">Select montage</option>
                    <option value="bipolar">Bipolar</option>
                    <option value="referential">Referential</option>
                  </select>
                </label>
                <label className="schizo-confirm">
                  <input type="checkbox" checked={confirmed} disabled={busy} onChange={event => { setConfirmed(event.target.checked); clearResults(); }} />
                  <span>I confirm these are de-identified research images from the same participant, with the same stated settings.</span>
                </label>
              </div>
            </>}
            <p className="schizo-model">EEG Waveform Model V2 · Research prototype</p>
          </section>
        </div>

        <ExternalAIConsent individual hasPersonalContext={false} mode="individual" ageGroup={ageGroup}
          onAgeGroupChange={value => { setAgeGroup(value || ''); setExternalAIConsent(false); clearResults(); }}
          checked={externalAIConsent} onChange={setExternalAIConsent} disabled={busy} />
        <div className="text-classifier-privacy schizo-privacy">
          <h3>Privacy</h3>
          <p>Text and selected images are sent to the local analysis services only when you submit. External AI consent applies to the text report only. Avoid personal identifiers, and use only de-identified research images. Clearing the form or leaving this page removes the inputs from this page’s memory.</p>
        </div>
        {formError && <p className="schizo-error" role="alert">{formError}</p>}
        <div className="text-classifier-actions schizo-actions">
          <button className="button button--primary" type="submit" disabled={busy || Boolean(textError)}>
            {busy ? 'Analyzing…' : 'Analyze Screening'}
          </button>
          <button className="button button--outline" type="button" disabled={busy} onClick={reset}>Clear all</button>
        </div>
      </form>

      {showResults && <section className="screening-results" ref={results} aria-labelledby="schizo-results-heading">
        <h2 id="schizo-results-heading">Screening Results</h2>
        <div className={`schizo-result-grid${eegState ? ' has-eeg' : ''}`}>
          {textState && <article className="screening-result-card" aria-live="polite">
            <h3>Text Analysis Result</h3>
            {textState.status === 'loading' && <p>Analyzing text…</p>}
            {textState.status === 'error' && <p className="schizo-error" role="alert">{textState.message}</p>}
            {textState.status === 'done' && <IndividualReport report={textState.value.report} markdown={textState.value.reportMarkdown} expectedModule="schizophrenia_text" printOnly />}
          </article>}
          {eegState && <article className="screening-result-card" aria-live="polite">
            <h3>EEG Analysis Result</h3>
            {eegState.status === 'loading' && <p>Analyzing EEG images…</p>}
            {eegState.status === 'error' && <p className="schizo-error" role="alert">{eegState.message}</p>}
            {eegState.status === 'done' &&
              <IndividualReport report={eegState.value.report} markdown={eegState.value.report_markdown} expectedModule="schizophrenia_eeg" printOnly>
                <EegReportDetails result={eegState.value} />
              </IndividualReport>}
            {eegState.status !== 'done' && <p className="schizo-warning">{EEG_WARNING}</p>}
          </article>}
        </div>
        <p className="screening-results__disclaimer">These results are independent research outputs, not a combined diagnosis. Consult a qualified mental-health professional for health concerns.</p>
        <button className="button button--outline screening-results__retake" type="button" onClick={reset} disabled={busy}>Retake Screening</button>
      </section>}
    </main>
  );
}
