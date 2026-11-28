# Document ingestion pipeline: design

Date: 2026-11-28
Status: approved for now by the owner

Amended by `2026-11-28-dashboard-design.md`, which adds a local, single-user web interface.

Items marked **(proposed)** are the builder's choices and have not been agreed. Change any of them.

## Intent

Build a Reducto-style ingestion pipeline for invoices and financial reports, to learn how such systems are designed and to have a strong resume project. The author of the architecture is the project owner; the builder is Claude.

These documents are heavy in text, tables and formatting. Their numbers can be cross-checked, so the pipeline can often detect its own mistakes.

## Goals

- Turn an invoice or financial report into structured output (text, tables, key fields).
- Use Docling first and fall back to a local vision model only where a quality check fails.
- Run without any person reviewing results.
- Cost nothing in licences or API fees.
- Measure accuracy, so improvements can be shown with numbers.

## Non-goals (proposed)

- Other document types.
- Describing charts and photos. Invoices and financial reports are covered by text and tables first.
- Training or fine-tuning models.
- User accounts or cloud deployment. (A web interface was also listed here; a local, single-user one is now a goal, see `2026-11-28-dashboard-design.md`.)

## Anti-goals

The project has failed if:

- it needs routine human review;
- it needs a paid service;
- it reports a wrong number as verified without any way to measure how often that happens.

## Constraints

- Free and local only.
- Hardware: GTX 1060 6 GB (about 1.6 GB already used by the desktop when measured), about 32 GB RAM, Windows 11.
- Licences must allow commercial use: Docling is MIT, PaddleOCR-VL-1.6 is Apache-2.0, GLM-OCR weights are MIT. Check any new dependency.

## Approaches

| Approach | Trade-off |
|---|---|
| Vision model on every page | Simplest, but slow on this GPU, and it can invent digits even when the PDF already holds the exact text |
| Find layout, then send each region to a chosen tool | Efficient and closest to public descriptions of Reducto, but needs routing logic before we know where Docling fails |
| **Docling first, quality check, vision model on failures (chosen)** | Fast on easy documents and measurable. Depends on the check being good: a mistake the check misses is never retried |

The owner chose the third.

## Pipeline

```
file
 → Docling (text, tables, layout, page positions)
 → field extraction
 → quality check ── pass ───────────────────────────→ output
        └── fail → vision model on the failing page or table
                      → quality check again → output with a status
```

### Quality check

Rules agreed as the starting point. Tolerances are **(proposed)** and configurable.

**Invoices** (a replacement is proposed in `2026-11-28-invoice-checking-design.md`)
- Line total = quantity × unit price, less any line discount (±0.01).
- Sum of lines = subtotal (±0.05).
- Subtotal − discount + tax + rounding adjustment = grand total (±0.05). Malaysian cash totals may be rounded to 5 sen.
- Required: invoice number, date, supplier, grand total.

**Financial reports**
- Rows add up to their stated subtotals.
- Assets = liabilities + equity.
- Tolerance of ±2 units in the report's own scale, to allow for rounded thousands.

**Both**
- Dates and amounts parse, including `(1,234)` as negative.
- A table with more than half its cells empty fails.
- Docling's confidence grade is poor.

Only the page or table behind a failed rule is sent to the vision model. If a failure cannot be traced to one place, the pages holding the related values are sent.

### Result status (no human review)

Every result is returned immediately with a status. Nothing waits in a queue for a person.

| Status | Meaning |
|---|---|
| `verified` | The arithmetic rules that apply ran and passed |
| `unverified` | Nothing failed, but there was nothing to cross-check |
| `low_confidence` | Something still fails after the fallback; the failed rules are listed |

`unverified` exists so that "could not check" is never counted as "correct". Whatever consumes the output decides what to do with each status.

When Docling and the vision model disagree, keep the one that passes more rules. On a tie, keep Docling for digital PDFs and the vision model for scans **(proposed)**.

## Vision model

PaddleOCR-VL-1.6, with GLM-OCR as the backup (chosen by the owner). Both run with `llama.cpp` (build b12823, CUDA 12.4) on the GTX 1060. The pipeline calls the model through one small interface, so either can be used.

### GTX 1060 test, 2026-11-28

Ten generated table images (invoice, 10-row and 30-row financial statement; clean and scan-like), prompt `Table Recognition:`.

| | PaddleOCR-VL-1.6 | GLM-OCR (Q8) |
|---|---|---|
| Invoice and aligned-heading statements, 6 images | all cells correct | all cells correct |
| Offset-heading statements, 4 images: cells correct | 286 of 348 | 180 of 348 |
| Same 4 images: numbers kept anywhere in output | 225 of 256 | 256 of 256 |
| Seconds per table | 4 to 14 | 5 to 20 |
| Peak video memory, including about 1.7 GB desktop use | about 4.0 GB | about 4.1 GB |

"Offset heading" means year headings left-aligned over right-aligned numbers. Both models then misplaced a column. PaddleOCR-VL also dropped values: 30 of 94 on one long clean statement, and 1 on a short one. GLM-OCR kept every number but in the wrong column.

PaddleOCR-VL was recommended because it placed more cells correctly and was faster. Its weakness is silent loss, which the total-row rules should catch but which has not been tested.

**Limits:** generated images in one font, cropped tables rather than full pages, no merged cells, no real documents, one run. Choose again once the test set of real documents exists.

## Implementation choices (all proposed)

- **Language:** Python 3.12, managed with `uv`. The machine's default is 3.14, which some machine-learning libraries may not support.
- **Input:** digital and scanned PDFs, plus PNG and JPEG images. English and Malay.
- **Field extraction:** rules that match labels and table headers in English and Malay. Docling gives text and tables, not invoice fields, so this is a separate step. It will struggle with unusual layouts; a small local language model is the likely later upgrade.
- **Output:** one JSON file (fields, tables, page and position, status, rule results) and one Markdown file.
- **Running it:** first a library and command-line tool. Then a FastAPI service where the caller submits a job and polls for the result, designed in `2026-11-28-dashboard-design.md`.
- **Storage:** original files and results on local disk; job records in SQLite.
- **GPU use:** Docling on CPU, vision model on GPU, one job at a time.
- **Failures:** a crashed stage marks the job failed with the reason. If only the vision model is unavailable, return the Docling result with its failed rules as `low_confidence`.

## Proof of quality (proposed)

- A test set of documents with hand-checked or generated answers. Private documents stay on this machine and out of git.
- Metrics: field accuracy, table cell accuracy, share of `verified` results that are actually wrong, share of pages needing fallback, seconds per page.
- Headline comparison: Docling alone against Docling with fallback.

## Build order (proposed)

1. ~~Run the GTX 1060 test~~ (done).
2. Docling parsing to JSON and Markdown.
3. Test set and measurement.
4. Field extraction and quality check.
5. Vision fallback.
6. API and job handling.

Measurement comes early so each later step has a before and after.

## Left to the builder

Module layout, data schema details, library choices within the constraints, and test structure.
