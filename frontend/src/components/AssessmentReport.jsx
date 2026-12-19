import { parsePublicReport } from '../lib/report.js';
import BotanicalMark from './BotanicalMark.jsx';

const REPORT_TITLES = [
  'Mental Health Assessment Overview',
  'Emotional and Psychological Well-being',
  'Areas of Concern',
  'How These Experiences May Affect Daily Life',
  'Personalized Recommendations',
  'When to Seek Professional Support',
  'Evidence and References',
];

const FALLBACK_MESSAGES = {
  not_configured: 'The external provider is not configured. Check the server’s provider and API key settings.',
  provider_quota_error: 'Gemini’s report-generation quota is currently unavailable. No All-in-One report was generated; please try again after quota is restored.',
  provider_http_error: 'The external provider rejected the request. Check API access, billing and rate limits.',
  provider_unavailable: 'The external provider could not be reached. Check the server’s network connection.',
  provider_incomplete: 'The external provider did not complete the response.',
  provider_refusal: 'The external provider declined the request.',
  provider_empty: 'The external provider returned no usable narrative.',
  provider_error: 'The external provider request failed.',
  validation_failed: 'The generated narrative did not pass the report’s safety and evidence checks.',
  setup_failed: 'The external report could not be initialized. Check the server configuration.',
  no_accepted_narrative: 'The provider returned no narrative that could be included.',
};

function Claims({ claims = [], prose = false }) {
  if (!claims.length) return <p className="assessment-report__insufficient">There is not enough information to make a specific statement here.</p>;
  if (prose) return <div className="assessment-report__prose">{claims.map((claim, index) =>
    <p key={`${claim.text}-${index}`}>{claim.text}</p>)}</div>;
  return <ul className="assessment-report__claims">{claims.map((claim, index) =>
    <li key={`${claim.text}-${index}`}>{claim.text}</li>)}</ul>;
}

function presentationSections(report) {
  if (report.status === 'not_available') return [];
  const layout = report.layout;
  if (report.combined_narrative || report.generation_mode === 'external_gemini_only' || (report.generation_mode === 'local_with_external_ai_narrative' && report.ai_section_numbers?.length)) {
    // Accepted narrative replaces the duplicated fixed summaries. Safety and
    // limitations are still rendered independently.
    return REPORT_TITLES.map((title, index) => ({
      title, claims: layout[index].claims,
      ai: (report.ai_section_numbers || []).includes(index + 1),
    }));
  }
  const results = report.results.map(result => ({
    text: `${result.heading}: your responses suggest a ${result.band} range. This is a screening result, not a diagnosis.`,
  }));
  const modelNotes = report.experimental.map(note => ({ text: note.statement }));
  const narrative = report.narrative.filter(item => item.status === 'supported');
  const resultExplanation = narrative.filter(item => item.slot === 'result_explanation').flatMap(item => item.claims);
  const recommendations = narrative.filter(item => item.slot === 'general_recommendations').flatMap(item => item.claims);

  const claims = [
    [...report.overview, ...layout[0].claims],
    [...results, ...(report.supplemental_summary || []).map(text => ({ text })), ...layout[1].claims, ...resultExplanation],
    [...report.patterns, ...layout[2].claims],
    layout[3].claims,
    [...layout[4].claims, ...recommendations],
    [...layout[5].claims, ...report.next_steps],
    [...layout[6].claims, ...modelNotes, ...report.limitations.map(text => ({ text }))],
  ];
  const seen = new Set();
  return REPORT_TITLES.map((title, index) => ({ title, claims: claims[index].filter(claim => {
    const key = claim.text.trim().toLowerCase().replace(/\s+/g, ' ');
    if (seen.has(key)) return false;
    seen.add(key);
    return true;
  }) }));
}

export default function AssessmentReport({ report: rawReport, mode, title = 'Screening Report', beforeNarrative }) {
  const report = parsePublicReport(rawReport, mode);
  const sections = presentationSections(report);
  const allInOne = mode === 'all_in_one';
  return <section className={`assessment-report${allInOne ? ' assessment-report--all-in-one' : ''}`} aria-labelledby="assessment-report-heading">
    {allInOne && <div className="assessment-report__print-brand"><BotanicalMark small /> Mindful</div>}
    <aside className={`assessment-report__safety${report.safety.urgent ? ' is-urgent' : ''}`} role={report.safety.urgent ? 'alert' : 'note'}>
      <h3>{report.safety.urgent ? 'Support is available' : 'Support information'}</h3>
      <p>{report.safety.message}</p>
      <ul>{report.safety.helplines.map(item => <li key={item.number}><a href={`tel:${item.number.replace(/[^+\d]/g, '')}`}>{item.name}: {item.number}</a></li>)}</ul>
    </aside>
    <h2 id="assessment-report-heading">{title}</h2>
    {beforeNarrative}
    <p className="assessment-report__generation-note" role="note">
      {report.generation_mode === 'external_gemini_only'
        ? 'All seven narrative sections were generated by Google Gemini after your consent and checked automatically against retrieved evidence and permitted assessment facts. Deterministic safety guidance and screening classifications remain separate. No person reviewed the generated narrative.'
        : report.generation_mode === 'local_with_external_ai_narrative'
        ? report.narrative_provider === 'gemini' && report.ai_section_numbers?.length === 7
          ? 'All seven narrative sections were generated by Google Gemini after your consent and checked automatically against retrieved evidence and permitted assessment facts. Deterministic safety guidance and screening classifications remain separate. No person reviewed the generated narrative.'
          : 'This report includes narrative drafted by an external AI service after your consent and checked automatically against retrieved evidence and permitted assessment facts. Other sections may use local guidance. It has not been reviewed by a person.'
        : report.generation_mode === 'local_with_external_ai_notes'
        ? 'This report was generated locally and includes supplementary narrative notes drafted by an external AI service after consent. The notes were checked automatically, not by a person.'
        : report.external_request_attempted
          ? 'This report was generated locally. A request containing the limited summary was attempted after consent; the provider may have received it, but no AI-written narrative was included.'
          : 'This report was generated locally. No external AI service was contacted.'}
      {report.external_fallback_reason && <> {FALLBACK_MESSAGES[report.external_fallback_reason] || 'External generation was unavailable.'}</>}
    </p>
    {report.status === 'not_available' ? <div className="assessment-report__overview"><Claims claims={report.overview} /></div> : <>
      {sections.map((section, index) => <article className="assessment-report__section" key={section.title}>
        <h3>{section.title}</h3>
        {section.ai !== undefined && <p className="assessment-report__section-origin">
          {section.ai ? `${report.narrative_provider === 'gemini' ? 'Gemini' : 'External AI'}-generated narrative` : 'Local guidance'}
          {section.ai && report.ai_evidence_section_numbers?.includes(index + 1) ? ' · Evidence linked' : ''}
        </p>}
        <Claims claims={section.claims} prose={report.combined_narrative && index !== 4 && index !== 6} />
        {index !== 6 && report.section_evidence?.filter(item => item.section === index + 1)
          .flatMap(item => item.references).map(reference => <p className="assessment-report__section-origin" key={reference.title}>
            Source: {reference.url ? <a href={reference.url} target="_blank" rel="noreferrer">{reference.title}</a> : reference.title}
          </p>)}
        {index === sections.length - 1 && report.references.length > 0 && <ul className="assessment-report__references">
          {report.references.map((reference, referenceIndex) => <li key={`${reference.title}-${referenceIndex}`}>
            {reference.url ? <a href={reference.url} target="_blank" rel="noreferrer">{reference.title}</a> : reference.title}
            {reference.year ? ` (${reference.year})` : ''}{reference.limitations ? ` — ${reference.limitations}` : ''}
          </li>)}
        </ul>}
      </article>)}
    </>}
    <p className="assessment-report__disclaimer">{report.disclaimer}</p>
  </section>;
}
