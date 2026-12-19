import { useEffect, useRef } from 'react';
import { reportMarkdownHref } from '../lib/report.js';
import { parseIndividualReport } from '../lib/individualReport.js';
import { clearPrintReport, printReportElement } from '../lib/printReport.js';
import BotanicalMark from './BotanicalMark.jsx';

export default function IndividualReport({ report: rawReport, markdown, expectedModule, printOnly = false, children }) {
  const report = parseIndividualReport(rawReport, markdown, expectedModule);
  const href = printOnly ? '' : reportMarkdownHref(markdown);
  const printable = useRef(null);
  const eeg = expectedModule === 'schizophrenia_eeg';
  const schizophreniaText = expectedModule === 'schizophrenia_text';
  const branded = schizophreniaText || eeg;
  const sections = eeg ? [] : schizophreniaText ? [report.sections[2], report.sections[4]] : report.sections.slice(1);

  useEffect(() => {
    const clear = () => {
      clearPrintReport(printable.current);
    };
    window.addEventListener('afterprint', clear);
    return () => {
      window.removeEventListener('afterprint', clear);
      clear();
    };
  }, []);

  function printReport() {
    void printReportElement(printable.current);
  }

  return <section className="individual-report" aria-label={`${report.title} report`} ref={printable}>
    {branded && <div className="assessment-report__print-brand"><BotanicalMark small /> Mindful</div>}
    <h2>{branded ? eeg ? 'EEG Research Screening Report' : 'MentalBERT V6 Text Screening Report' : 'Screening Report'}</h2>
    <p className="assessment-report__generation-note" role="note">
      {schizophreniaText && report.external_report_unavailable
        ? 'Local report · AI narrative unavailable. The classification and local guidance are shown below.'
        : schizophreniaText && report.generation_mode === 'local_with_external_ai_narrative'
        ? 'Includes AI explanations checked against reported text themes and retrieved evidence. No person reviewed the generated explanations. The model classification and safety guidance are provided separately.'
        : report.generation_mode === 'local_with_external_ai_narrative'
        ? 'This report’s narrative was drafted by an external AI service after your consent and checked automatically against retrieved evidence and permitted assessment facts. It has not been reviewed by a person.'
        : report.external_request_attempted
          ? 'This report was generated locally. An external request was attempted after consent; the provider may have received the permitted summary, but no generated narrative was included.'
          : 'This report was generated locally. No external AI service was contacted.'}
    </p>
    <article className="screening-result-card individual-report__result" role="status">
      <h3>{report.result_label}</h3>
      <p>{report.sections[0].text}</p>
    </article>
    {children}
    {sections.length > 0 && <div className="individual-report__sections">
      {sections.map(section => <article key={section.title}>
        <h3>{section.title}</h3>
        <p>{section.text}</p>
      </article>)}
    </div>}
    {report.references?.length > 0 && <section className="assessment-report__evidence">
      <h3>Evidence and References</h3>
      <ul className="assessment-report__references">{report.references.map((reference, index) => <li key={`${reference.title}-${index}`}>
        {reference.url ? <a href={reference.url} target="_blank" rel="noreferrer">{reference.title}</a> : reference.title}
        {reference.year ? ` (${reference.year})` : ''}{reference.limitations ? ` — ${reference.limitations}` : ''}
      </li>)}</ul>
    </section>}
    <p className="screening-results__disclaimer">{report.disclaimer}</p>
    <div className="individual-report__actions">
      {href && <a className="button button--outline" href={href} download="screening-report.md">Download report</a>}
      <button className="button button--outline" type="button" onClick={printReport}>Print / Save as PDF</button>
    </div>
  </section>;
}
