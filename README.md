# reducto-clone

A free, local document ingestion pipeline for invoices and financial reports in English and Malay, in the style of [Reducto](https://reducto.ai). It is a learning and portfolio project, not affiliated with Reducto.

It turns a PDF or image into Markdown and structured tables, then uses arithmetic to check whether the numbers it read can be trusted.

## How it works

```
file → Docling (text, tables, layout) → model labels (invoices) + arithmetic checks → JSON + Markdown + status
                                               ┊
                                               └┈ on failure: local vision model (planned)
```

- **Docling first.** A vision model on every page is slow on modest hardware and can invent digits even when a PDF already holds the exact text.
- **Model labels, code copies and checks (invoices).** A local Qwen3.5 4B model labels what each table, column and row is from fixed lists. Code confirms the figure columns by arithmetic, copies every value straight from Docling's cells, runs all checks and writes one standard invoice form. The model never writes a number that is stored.
- **Arithmetic quality checks.** Invoices and financial statements state their own totals, so many dropped or misread numbers can be found without knowing the right answers and without a person reviewing results.
- **Local vision-model fallback (not built yet).** Only the pages or tables that fail a check will be sent to it.
- **Free and local.** No paid service or API. Documents are processed on your machine.

### Result statuses

| Status | Meaning |
|---|---|
| `verified` | Every check passed, and for invoices every figure in the item tables, subtotals, totals and tax summary took part in a passing check |
| `unverified` | Nothing failed, but some figure could not be confirmed, the local model was unavailable, no checks were requested, or no table was found |
| `low_confidence` | At least one check failed; the output lists which |

`unverified` exists so that "could not check" is never counted as "correct". `verified` means the checked sums agree, not that every cell is right (see [what invoice checking does not cover](#known-limits-of-the-checks)).

### What is checked

- **Invoices** (`--type invoice`, tolerance `0.01` per line, `0.05` on sums):
  - each line: `quantity × unit price × (1 − discount) = net`, and `net × tax rate = tax`
  - each section: items add up to the section subtotal, across page breaks
  - line numbers, where printed, have no gaps
  - totals chain (found by position and sums, without word lists): item nets add up to the net total; gross and discounts above it reconcile to the net total; net total plus charges, total tax and rounding equals the invoice total; deposits after it reconcile to the final balance due
  - tax summary: taxable amount per tax code equals that code's items (plus any charges taxed at that code); `taxable × rate = tax`; taxes add up to total tax
  - coverage: every figure in the item tables, section subtotals, totals rows and tax summary must belong to a passing check; any leftover figure is listed in `unconfirmed` and keeps the status from being `verified`
- **Financial statements** (`--type statement`, tolerance 2 units in the report's own scale): the rows in each column of numbers add up to the stated subtotals and totals (note and quantity columns are skipped). A total may add up rows, all earlier subtotals, or only the latest ones, as "Total liabilities" does. English and Malay total labels are recognised (for example `Jumlah`, `Jumlah Kecil`, `Diskaun`, `Cukai`).

Numbers with common currency symbols or codes — such as `RM 99.00`, `$380.00`, `USD 1,234.50`, `(1,234)`, `-$85.00`, `($85.00)`, `$(85.00)` and `-` for nil — are understood.

## Status

| Part | State |
|---|---|
| Docling parsing of PDF, PNG and JPEG to JSON and Markdown | Built |
| Statement total-row checks and result statuses | Built |
| Invoice labelling, whole-document checks and standard form (`ingest.invoice`) | Built |
| Local web dashboard (`ingest serve`: upload, queue, GPU/model state, page highlights, accuracy view) | Built |
| Finance expense dashboard (approval status, per-currency totals, charts, ledger, CSV export) | Built |
| Local model setup script and `llama-server` client (`ingest.llm`) | Built (Qwen3.5 4B used by invoice checking) |
| Test-set generator and accuracy report | Built |
| Reader for PaddleOCR-VL table output (`ingest.otsl`) | Built, not yet connected to a model |
| Vision-model fallback | Not built (see [Roadmap](#roadmap)) |

## Requirements

- [uv](https://docs.astral.sh/uv/)
- Python 3.12 (3.13 and later are not supported; uv can install 3.12 for you)
- Node.js 20.9 or later (needed only to build the web dashboard frontend in `web/`)
- Developed and tested on Windows 11. On Linux only the tests that need no models are run (in CI).
- **CPU vs GPU:** Docling parsing and statement checking (`--type statement`) run on the CPU and need no GPU. Invoice checking (`--type invoice` and the web dashboard) runs Qwen3.5 4B through `llama.cpp` on an NVIDIA GPU (tested on a GTX 1060 6 GB, using about 4.6 GiB of VRAM). If the model is not installed or cannot start, `ingest parse --type invoice` and the dashboard still write the parsed files with status `unverified` and the reason.

## Install

```sh
git clone https://github.com/dnshikhwan/reducto-clone.git
cd reducto-clone
uv sync
cd web
npm ci
npm run build
cd ..
```

The dependencies are large, and Docling downloads its models the first time it parses a document.

To run invoice checking (`--type invoice`), also install `llama.cpp` and the local models (Windows with an NVIDIA GPU, about 6.3 GB of disk):

```sh
uv run python scripts/setup_models.py
```

See [Local models](#local-models) and [docs/local-models.md](docs/local-models.md) for options and where the files are stored.

## Usage

### Web dashboard

Build the static frontend once, then start the local server:

```sh
cd web
npm ci
npm run build
cd ..
uv run ingest serve
```

This starts the dashboard at `http://127.0.0.1:8000` (use `--port` to change the port, and `--reports` to point at an accuracy report folder other than `out`). The server always binds to `127.0.0.1` only.

- **Upload and queue:** Drop PDF, PNG or JPEG invoices (up to 50 MB each). Jobs run one at a time so only one model is loaded on the GPU.
- **Pause queue:** Stops new jobs from starting (after any running job finishes) and unloads the Qwen model to free GPU memory.
- **Result view:** Lists what is **Not found** (required fields: invoice number, invoice date, vendor, grand total; plus optional PO number, which is shown when missing but not counted in "things to check"), **Doesn't add up**, and **Couldn't be checked**, beside the rendered source page with clickable figure highlights.
- **Approval:** A finished invoice is **Pending** until someone marks it **Approved** or **Rejected**, either on the result view or in the finance ledger. Retrying a job puts it back to Pending, because the result it was decided on is replaced.
- **Where job files live:** Uploaded files, rendered page images, result JSON and `jobs.db` are stored in `%LOCALAPPDATA%\ingest\jobs\` (or `%INGEST_HOME%\jobs\` when `INGEST_HOME` is set), never inside the git repository. Files remain on local disk until you delete the job in the dashboard.

### Admin upload and finance expenses

The dashboard has three tabs. There are no user accounts: the tabs separate two jobs, not two sets of permissions.

1. **Admin / Upload** (`/`): upload invoices, watch the queue, open a result to compare the findings with the page, and optionally approve or reject it there.
2. **Finance / Expenses** (`/finance`): spending across every finished invoice.
3. **Accuracy** (`/accuracy`): the accuracy reports.

On **Finance / Expenses**:

- Pick a currency. Amounts in different currencies are never added together, and none are converted.
- Filter by verification (verified, or needs review), approval, invoice date range and vendor. The cards, charts and ledger all follow the filters.
- Cards show total spend (with its verified and needs-review shares), net and tax, invoice count and average, and how many await approval or review.
- Charts show monthly spend (net, tax and the rest of the grand total), spend by vendor, spend by line-item section, and net against tax, charges and discounts. They are plain SVG drawn in the browser; nothing is loaded from outside your PC.
- The ledger can be searched, has Approve / Reject / Pending buttons, links to each invoice's result view, and **Export CSV** downloads the rows it is showing as `expenses-<currency>-<date>.csv`.

How the figures are derived:

- **Amounts** are the printed ones. A figure that was not read is left out, not calculated; the total spend card says how many invoices have no grand total. Rejected invoices are included until you filter them out, and the card says how much they amount to.
- **Date:** the invoice date, in English or Malay (`27 Nov 2026`, `January 25, 2016`, `31 Disember 2026`, `25/01/2016`). Numbers are read day first unless only month first is possible. With no readable date, the upload date is used and the ledger says so.
- **Currency:** the invoice's currency field, or else the mark printed with its figures (`RM`, `$`, `S$`, `€`, `£` and others). A bare `$` is taken as USD. With neither, the invoice is listed under **Unknown**.
- **Needs review:** the status is not `verified`, or there is at least one thing to check.

The same data is available as JSON from `GET /api/finance/expenses`, and a decision is set with `PATCH /api/jobs/{job_id}/approval` and a body such as `{"approval_status": "approved"}`.

### Command line

Generate sample documents, then parse an invoice:

```sh
uv run ingest make-dataset data/synthetic
uv run ingest parse data/synthetic/invoice-1-digital.pdf --out out --type invoice
```

```
invoice-1-digital.pdf: 1 table(s) in 8.1s, verified
```

With `--type invoice`, this starts the local Qwen3.5 4B model, labels and checks the invoice, and writes three files:

- `out/invoice-1-digital.json`: tables (rows, page, position), Markdown, page grades, Docling timing, `status` and `checks`
- `out/invoice-1-digital.invoice.json`: the standard invoice form (`document`, `line_items`, `section_subtotals`, `totals`, `charges`, `tax_summary`, `status`, `checks`, `unconfirmed`, `sources` and `notes`)
- `out/invoice-1-digital.md`: the document as Markdown

For a financial statement (`--type statement`), no model is started and `.json` and `.md` are written. Without `--type` no checks run and the status is `unverified`. A file that cannot be parsed prints an error and exits with code 1.

### Library

To produce the standard invoice form with the local model:

```python
from pathlib import Path

from ingest.invoice.form import process_invoice
from ingest.llm import LocalModel
from ingest.parse import parse_file

document = parse_file(Path("data/synthetic/invoice-1-digital.pdf"))
with LocalModel() as model:
    form = process_invoice(document, model.ask)

print(form["status"], form["totals"]["invoice_total"])
```

Or to get `(status, checks)` for either document type:

```python
from ingest.checks import check_document

status, checks = check_document(document, "statement")
# For "invoice", pass ask=model.ask; without ask it returns ("unverified", ...).
```

`parse_file` raises `ingest.parse.ParseError` if the file cannot be converted, and `LocalModel` / `process_invoice` raise `ingest.llm.ModelError` if the model is missing or fails. To parse many files, create one converter with `build_converter()` and pass it as the second argument.

## Tests

```sh
uv run pytest                 # all tests (needs Docling weights and the local Qwen3.5 4B model)
uv run pytest -m "not slow"   # what CI runs: no models, GPU or network needed
```

Mark a test `@pytest.mark.slow` if it needs real models: Docling weights (downloaded on first use), or `llama-server` with the local model files and an NVIDIA GPU (see [Local models](#local-models)). Without the models these tests download them or fail; they are not skipped. A misspelled marker is an error.

[GitHub Actions](.github/workflows/tests.yml) runs the tests that are not `slow` on every pull request and on pushes to `main`, on Ubuntu with Python 3.12.

## Measuring accuracy

```sh
uv run ingest make-dataset data/synthetic
uv run ingest evaluate data/synthetic --out out/revised.json

# Multi-layout English & Malay invoice suite with ground-truth header fields:
uv run ingest make-dataset data/multi-layout --suite multi-layout --seeds 2
uv run ingest evaluate data/multi-layout --out out/multi-layout.json
```

`make-dataset` creates 18 documents with known answers by default (invoices and short and long statements, each as a digital PDF and as a scan-like image PDF), or `--suite multi-layout` creates 5 distinct English & Malay invoice layouts (table details, free-text headers, Malay free-text, sectioned tax summaries, and compact borderless prose) with ground-truth header fields. `evaluate` starts one local model for all invoice cases in the dataset and reports:

| Metric | Meaning |
|---|---|
| `cell_accuracy` | Share of expected non-empty cells read correctly in the right position (ignoring spaces, commas and case) |
| `number_recall` | Share of expected numbers found anywhere in the matching table |
| `field_metrics` | When `truth.json` includes `fields`: field-level precision, recall, F1 and bounding-box provenance across header fields (`vendor`, `customer`, `invoice_number`, `invoice_date`, `due_date`, `po_number`, `currency`) and `invoice_total` |
| `statuses` | How many documents got each status |
| `verified_but_wrong` | Share of `verified` documents with at least one wrong cell |
| `seconds_per_page` | Docling parsing time per page; depends on the machine |
| `errors` / `model_errors` | Documents that failed to parse, or where the local model failed |

The summary is also split into digital and scan results (and per layout when `layout` is present).

### Current results

On the 18 generated documents ([docs/results/baseline.md](docs/results/baseline.md) and [docs/results/invoice-checking.md](docs/results/invoice-checking.md)):

| | All (18) | Digital (9) | Scan (9) |
|---|---|---|---|
| Cells correct | 99.58% | 100% | 99.16% |
| Numbers found | 99.90% | 100% | 99.81% |

13 documents were `verified` (all 6 invoices and 7 statements; none with a wrong cell), 5 `unverified` (statement scans that lost the grand total label) and 0 `low_confidence`. Each single-page generated invoice takes about 28s in total (~4.8s Docling parsing on CPU + ~23.3s Qwen3.5 4B labelling on a GTX 1060 6 GB).

On the 20 multi-layout English & Malay invoices (`--suite multi-layout --seeds 2`, 158 ground-truth fields; [docs/results/multi-layout-headers.md](docs/results/multi-layout-headers.md)):

| Metric | Before (tables only) | After (tables + verbatim free text) | Delta |
|---|---|---|---|
| Field recall | 50.6% (80 / 158) | 100.0% (158 / 158) | +49.4 pp |
| Field precision | 100.0% (80 / 80) | 100.0% (158 / 158) | 0 false positives |
| Field F1 | 67.2% | 100.0% | +32.8 pp |
| Bounding-box provenance | 100.0% | 100.0% | 158 / 158 highlighted |
| Avg model time / invoice | 21.0 s | 23.7 s | +2.7 s (0 extra LLM calls) |

On the same 20 invoices, digital cell accuracy was 100.0% (`0 / 9` `verified_but_wrong`) and scan cell accuracy was 94.34% (`4 / 9` `verified_but_wrong` from non-numeric/structural cell differences, plus 2 `low_confidence` cases on `sectioned-tax`).

**Head-to-head: Direct LLM vs. Hybrid pipeline** on the exact same 20 multi-layout invoices + 20 OCR-corrupted copies (same Qwen3.5 4B model, temp 0, JSON-schema constrained; [docs/results/direct-llm-comparison.md](docs/results/direct-llm-comparison.md)):

| Metric | Direct LLM (`Markdown → JSON`) | Hybrid (`LLM labels → code copies & verifies`) |
|---|---|---|
| Header + total field F1 (20 clean) | 96.2% (152 / 158) | **100.0% (158 / 158)** |
| Line-item exact accuracy (96 items) | 60.4% (58 / 96) | **100.0% (96 / 96)** |
| Bounding-box provenance | 0.0% | **100.0%** |
| Silent numeric error rate (clean) | 40.0% (8 / 20) | **0.0% (0 / 18 verified)** |
| OCR-corruption catch rate (10 digit mutations + 10 dropped rows) | 0.0% (0 / 20) | **100.0% (20 / 20)** |
| Avg model time / invoice | 22.5 s | 23.6 s (+1.1 s) |

Reproduce with `uv run python scripts/compare_direct_llm.py data/multi-layout --out out/direct-llm-comparison.json`.

On the owner's real two-page sample invoice (5 tables, 18 line items across 4 sections, 4 tax codes, 10 totals rows; [docs/results/invoice-checking.md](docs/results/invoice-checking.md)):

- Status is `verified` with 0 unconfirmed figures, and every line item, section, subtotal, tax row, charge, total and header detail matches the printed page.
- Total time is ~103s (19.7s Docling parsing + 82.9s Qwen3.5 4B labelling across 8 calls), using ~4.6 GiB of VRAM.
- Changing any one of its 116 figure cells by 1, or removing any one of its 18 line items, never produces `verified` (0 of 134 corrupt copies).

**Read these with care.** The prompts were tuned on that single real invoice, and the generated datasets use synthetic templates and mild scan damage. Held-out real invoices from other suppliers have not been tested yet.

To measure on your own documents, put them in a folder with a `truth.json` in the same format as the generated one. Keep private documents under `data/private/`; `data/` and `out/` are ignored by git.

### Known limits of the checks and dashboard

What invoice and statement checking and the dashboard do **not** cover:

- **Text is not verified.** `verified` checks numbers only: item descriptions, product codes, units of measure, vendor and customer names, dates, currency codes and reference numbers are not checked. A wrong name, date or PO number that was read looks normal.
- **Free-text header extraction only inspects the first 1,500 characters.** Missing detail fields (`invoice_number`, `invoice_date`, `due_date`, `currency`, `po_number`) and vendor/customer names are looked for in the first 1,500 characters of Markdown and kept only if matched word for word; details printed only in a footer or on page 2 outside a `document_details` table will still be missed.
- **Only one real invoice layout tested.** Held-out real invoices from other suppliers have not been run yet.
- **Changes within tolerance or errors that cancel out.** A change no larger than the tolerance (`0.01` per invoice line, `0.05` on invoice sums, 2 units on statements) or two errors that offset each other are not caught.
- **Cleanly removed rows or columns.** Removing an invoice rounding row within `0.05`, removing the invoice total or balance due row when the remaining totals still form a valid sum chain, or removing a whole column or grand total row in a statement is not caught.
- **Other invoice pricing and discount layouts.** Tax-inclusive line prices (where net plus tax does not rebuild the total), invoice-level discounts placed outside the gross-to-net chain, and multiple currencies are not handled; those invoices come out `unverified` or `low_confidence`, never `verified`.
- **Figures in running text.** Numbers written only in notes or prose (such as an early-payment discount or a foreign-currency memo) are not extracted.
- **Statements with unlabelled results** such as "Gross profit" may be marked `unverified` or `low_confidence`, and any extra table in a statement with nothing to add up makes the statement `unverified`.
- **Tables Docling reads badly** stay `unverified` or `low_confidence` until the vision-model fallback is built.
- **GPU contention and force-kill.** Running `ingest parse` or a hand-started `llama-server` while the dashboard worker is running can exhaust GPU memory (the job then finishes as `unverified` with "model unavailable"). If the dashboard server is force-killed, `llama-server` may remain running and holding GPU memory.
- **Approval is a label, not a control.** The dashboard has no sign-in, so it does not record who decided or when, keeps no history, and does not stop an invoice that needs review from being approved.
- **Finance figures are only as good as the reading.** Dates, vendor names and currencies are not verified, the same invoice uploaded twice is counted twice, and a credit note is counted as the sign printed on it.
- **Table-only accuracy reports** (datasets without ground-truth `fields`) measure table reading and statuses, not whether invoice fields such as vendor or PO number are right.

## Local models

Invoice checking starts `llama-server` with Qwen3.5 4B on `127.0.0.1` (`-ngl 99 -np 1 -c 8192 --reasoning off`, temperature 0) and stops it when done. Only one model fits on the 6 GB GPU at a time. To install `llama.cpp` and the models (Windows with an NVIDIA GPU only, about 6.3 GB of disk):

```sh
uv run python scripts/setup_models.py
```

This installs PaddleOCR-VL-1.6 and Qwen3.5 4B; add `--with-glm` for GLM-OCR, the backup vision model. See [docs/local-models.md](docs/local-models.md) for options, where files go, how to start a model and GPU memory use.

## Roadmap

- Held-out real invoice evaluation across multiple suppliers
- Local vision-model fallback for failed pages and tables
- End-to-end latency & SQLite finance query optimization
- More statement checks: assets = liabilities + equity, empty-cell ratio, Docling confidence
- Editing invoice results in the dashboard, and spotting duplicate uploads
- An approval history with who decided and when

## Project layout

```
src/ingest/
  cli.py        parse | make-dataset | evaluate | serve
  parse.py      Docling → our own document types
  models.py     Box, TextBlock, Table, Source, ParsedDocument
  numbers.py    number formats
  checks.py     statement total-row checks and check_document entry point
  llm.py        local llama-server client (Qwen3.5 4B)
  invoice/
    labels.py   table, column, row and detail-field prompts and labelling
    items.py    item tables → items and section subtotals
    totals.py   totals chain by position and sums
    verify.py   whole-invoice checks, figure coverage and status
    form.py     standard invoice JSON form
    completeness.py required and optional invoice fields
  web/          FastAPI server, SQLite job store, worker queue, page renderer, result view,
                finance expense records
  otsl.py       PaddleOCR-VL table text → rows
  dataset.py    generated test documents with answers
  scoring.py    table accuracy
  evaluate.py   run a dataset and write a report
web/            Next.js + shadcn static frontend for the local dashboard
scripts/        install and check the local models
tests/          pytest tests and fixtures (including tests/web/)
docs/           local model guide, designs, plans and measured results
```

## Licences of key dependencies

| Component | Licence |
|---|---|
| [Docling](https://github.com/docling-project/docling) | MIT |
| ReportLab | BSD |
| pypdfium2 | BSD-3-Clause / Apache-2.0, plus those of its bundled PDFium dependencies |
| Pillow | MIT-CMU |
| FastAPI, Pydantic | MIT |
| Starlette, Uvicorn, httpx (tests) | BSD-3-Clause |
| python-multipart | Apache-2.0 |
| Next.js, React, shadcn, Tailwind CSS, clsx, tailwind-merge | MIT |
| lucide-react | ISC |
| class-variance-authority, TypeScript | Apache-2.0 |
| Vitest, Testing Library, jsdom (tests) | MIT |
| libvips (via optional Next.js `sharp` dependency; image optimisation is disabled and nothing is redistributed) | LGPL-3.0-or-later |
| caniuse-lite (transitive data package) | CC-BY-4.0 |
| llama.cpp | MIT |
| PaddleOCR-VL | Apache-2.0 |
| GLM-OCR weights | MIT |
| Qwen3.5 4B | Apache-2.0 |
| CUDA runtime DLLs | NVIDIA CUDA Toolkit EULA (not open source); downloaded for local use, not redistributed |

This table is not a full audit of transitive dependencies or downloaded models.
