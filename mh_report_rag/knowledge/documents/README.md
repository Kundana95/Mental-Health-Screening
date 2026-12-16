# Put downloaded documents here

Run `python -m mh_report.knowledge status` to see which files are still needed,
with their links. Use exactly the file names it lists.

- Follow the exact registered filename and preserve the original format.
- If an official source is an HTML page and offers no PDF, save the publisher
  page as `.html`; do not make a print-to-PDF surrogate.
- Check the licence shown on the document matches `knowledge/sources.toml`.
- Never add NICE documents: their licence does not allow this use.

Then run `python -m mh_report.knowledge build`, and check each document with
`python -m mh_report.knowledge show SOURCE_ID`.
