# PDF Report Export — Decisions

## What was built

`GET /api/v1/organizations/{org_id}/reports/{report_id}/export?format=pdf`
now returns a real PDF generated server-side from the stored report
snapshot — the same real data the JSON/CSV exports use. The endpoint
that answered 422 `pdf_not_implemented` in Phase 11 is replaced; the
old test asserting the 422 was updated (`Backend/tests/test_reports.py`)
and content tests live in `Backend/tests/test_pdf_export.py`.

## Library choice: reportlab, not weasyprint

- **reportlab 4.x** (`reportlab>=4.0`, pinned in `Backend/pyproject.toml`).
  Pure Python, no system libraries, small, stable API, and its platypus
  flowables (tables with repeating headers, page templates with footers)
  fit a tabular report. It is the boring, reliable choice.
- **weasyprint was rejected**: it renders HTML/CSS beautifully, but it
  needs system libraries (Pango, Cairo, libffi) that are not installed
  in this VM and would complicate the Docker image and CI. The nicer
  typography was not worth the extra native dependency for a first PDF.
- **fpdf2 was considered** and rejected: its table support is thinner
  than platypus for multi-page tables with repeating headers.

## Layout

- A4, 20 mm side margins, DejaVu Sans (see Fonts below).
- Page 1: report title, a note that every number comes from the stored
  snapshot, a key/value header (report type, organisation, website,
  generated time, period, methodology) and the report's limitations.
- Then a Summary key/value table, then one section per report type:
  audit jobs, findings, funnel steps, DFG edges, risk assessments,
  recommendations, risk trend. Management summary includes all of
  them; improvement progress includes findings, recommendations and
  the risk trend.
- Footer on every page: "TrustCheckout — <title>" + page number.
- Detail tables are capped at 100 rows with a note pointing at the
  JSON/CSV export for the full table, so a report with thousands of
  rows stays a readable document.
- **No charts.** Only tables and values that exist in the snapshot.
  A section with no data prints "No data" instead of failing or
  inventing content.

## Fonts (Vietnamese)

reportlab's built-in Helvetica has no Vietnamese glyphs, so
`app/services/pdf_export.py` registers DejaVu Sans (regular + bold)
from `/usr/share/fonts/truetype/dejavu/` when present, and falls back
to Helvetica with a note in the PDF when it is not. The Docker image
installs `fonts-dejavu-core` (`Backend/Dockerfile`) so deployed
containers render Vietnamese. If the font is missing, ASCII content
is unaffected; non-ASCII text may render as missing glyphs.

## HTML export: not built

An HTML export would need a second renderer for the same content
(a template + its own layout work). PDF + CSV already cover "a file
a manager can read" and "a file a spreadsheet can open". HTML export
is deliberately not half-built; if it is wanted later it should reuse
the section builders in `pdf_export.py` rather than duplicating them.

## Performance

Generation is synchronous, like the other exports. On the fixture
data (10 findings, 7 recommendations, 20 DFG edges) it takes well
under a second. A very large report (thousands of findings) is
capped at 100 rows per table, so generation time stays bounded; the
cost is dominated by platypus layout, not by data fetching.

## What is NOT in the PDF

- No charts or sparklines (no data is visualised that is not already
  a table in the snapshot).
- No HTML export (see above).
- No per-user language selection for the PDF itself: labels are
  English; the data (names, URLs, matched text) is whatever language
  the stored snapshot holds.
- No email delivery of the PDF (Email phase sends notifications, not
  attachments).
