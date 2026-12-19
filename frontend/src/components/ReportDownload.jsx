import { useEffect } from 'react';
import { reportMarkdownHref } from '../lib/report.js';
import { clearPrintReport, printReportElement } from '../lib/printReport.js';

export default function ReportDownload({ markdown, printOnly = false }) {
  const href = reportMarkdownHref(markdown);
  useEffect(() => {
    const clear = () => {
      document.querySelectorAll('.is-printing-report').forEach(clearPrintReport);
    };
    window.addEventListener('afterprint', clear);
    return () => {
      window.removeEventListener('afterprint', clear);
      clear();
    };
  }, []);
  function printReport() {
    const printable = document.querySelector('.screening-results .assessment-report');
    void printReportElement(printable);
  }
  if (!href && !printOnly) return null;
  return <div className="screening-results__download-actions">
    {!printOnly && <a className="button button--outline screening-results__download"
      href={href} download="screening-report.md">Download report</a>}
    <button className="button button--outline screening-results__download" type="button" onClick={printReport}>
      Print / Save as PDF
    </button>
  </div>;
}
