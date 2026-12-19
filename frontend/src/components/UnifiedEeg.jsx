import { useEffect, useRef, useState } from 'react';
import { EEG_FIELDS, EEG_TITLE, EEG_WARNING } from '../lib/unifiedEeg.js';

const MAX_FILES = 5;
const MAX_BYTES = 5 * 1024 * 1024;

function ImagePreview({ file }) {
  const [url, setUrl] = useState('');
  useEffect(() => {
    const objectUrl = URL.createObjectURL(file);
    setUrl(objectUrl);
    return () => URL.revokeObjectURL(objectUrl);
  }, [file]);
  return url ? <img src={url} alt="Selected EEG waveform preview" /> : null;
}

export default function UnifiedEeg({ value, onChange, disabled, validation }) {
  const { files, settings, confirmed } = value;
  const [fileError, setFileError] = useState('');
  const [dragging, setDragging] = useState(false);
  const fileInput = useRef(null);

  function addFiles(incoming) {
    if (disabled) return;
    const candidates = Array.from(incoming || []);
    if (!candidates.length) return;
    if (files.length + candidates.length > MAX_FILES) {
      setFileError('Select no more than five EEG images.');
      return;
    }
    if (candidates.some(file => !/\.(png|jpe?g)$/i.test(file.name) || !file.size || file.size > MAX_BYTES)) {
      setFileError('Use non-empty JPG, JPEG or PNG images up to 5 MB each.');
      return;
    }
    setFileError('');
    onChange({ ...value, files: [...files, ...candidates], confirmed: false });
  }

  function removeFile(index) {
    const remaining = files.filter((_, item) => item !== index);
    setFileError('');
    onChange({ files: remaining, settings: remaining.length ? settings : {}, confirmed: false });
  }

  function updateSetting(key, setting) {
    onChange({ ...value, settings: { ...settings, [key]: setting }, confirmed: false });
  }

  return <section className="unified-section schizophrenia-dual">
    <h2>{EEG_TITLE} (Optional)</h2>
    <p>Add de-identified research EEG waveform images for a separate experimental analysis.</p>
    <p className="schizo-warning">{EEG_WARNING}</p>
    <div className={`schizo-drop${dragging ? ' is-dragging' : ''}`}
      onDragOver={event => { event.preventDefault(); if (!disabled) setDragging(true); }}
      onDragLeave={() => setDragging(false)}
      onDrop={event => { event.preventDefault(); setDragging(false); addFiles(event.dataTransfer.files); }}>
      <strong>Upload EEG waveform images</strong>
      <span>Drag and drop or browse files</span>
      <button className="button button--outline" type="button" disabled={disabled}
        onClick={() => fileInput.current?.click()}>Browse files</button>
      <input ref={fileInput} type="file" accept=".png,.jpg,.jpeg" multiple hidden disabled={disabled}
        onChange={event => { addFiles(event.target.files); event.target.value = ''; }} />
      <small>PNG, JPG, JPEG · Up to 5 pages · 5 MB each</small>
    </div>
    {fileError && <p className="schizo-error" role="alert">{fileError}</p>}
    {files.length > 0 && <>
      <div className="schizo-files">
        {files.map((file, index) => <div className="schizo-file" key={`${file.name}-${index}`}>
          <ImagePreview file={file} />
          <span>Page {index + 1}</span>
          <button type="button" disabled={disabled} onClick={() => removeFile(index)}
            aria-label={`Remove EEG page ${index + 1}`}>Remove</button>
        </div>)}
      </div>
      <div className="schizo-calibration">
        <h3>Report calibration</h3>
        <p>Use the values on the original research image.</p>
        {EEG_FIELDS.map(([key, label]) => <label key={key}>{label}
          <input type="number" min="0.001" step="any" value={settings[key] ?? ''} disabled={disabled}
            onChange={event => updateSetting(key, event.target.value)} />
        </label>)}
        <label>Montage
          <select value={settings.montage ?? ''} disabled={disabled} onChange={event => updateSetting('montage', event.target.value)}>
            <option value="">Select montage</option>
            <option value="bipolar">Bipolar</option>
            <option value="referential">Referential</option>
          </select>
        </label>
        <label className="schizo-confirm">
          <input type="checkbox" checked={confirmed} disabled={disabled}
            onChange={event => onChange({ ...value, confirmed: event.target.checked })} />
          <span>I confirm these are de-identified research images from the same participant, with the same stated settings.</span>
        </label>
      </div>
      {validation && <p className="assessment-message assessment-message--error">{validation}</p>}
    </>}
  </section>;
}

export function UnifiedEegResult({ eeg }) {
  return <article className="assessment-report__section">
    <h3>{EEG_TITLE}</h3>
    {!eeg ? <p>Not performed</p> : eeg.error ? <p role="alert">{eeg.error}</p> : <>
      <p>{eeg.message}</p>
      <p>{eeg.pageSummary}</p>
      <ul className="assessment-report__claims">{eeg.pages.map(page => <li key={page}>{page}</li>)}</ul>
      <h4>Model limitations</h4>
      {eeg.limitations.map(limit => <p key={limit}>{limit}</p>)}
    </>}
  </article>;
}
