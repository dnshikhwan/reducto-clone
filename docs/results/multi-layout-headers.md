# Multi-layout benchmark and free-text header extraction

Measured 2026-12-05 on Windows 11 (Ryzen 5 7500F CPU for Docling, GTX 1060 6 GB for `llama.cpp` b12823 with Qwen3.5 4B Q4_K_M).

## Motivation

Previously, `ingest.invoice.form` only read `invoice_number`, `invoice_date`, `due_date`, `currency`, and `po_number` from tables labelled `document_details`, and `ingest evaluate` only scored table cells—not extracted header fields or bounding-box provenance. Real supplier invoices commonly print header metadata as plain page text outside any table.

## Benchmark dataset (`--suite multi-layout`)

Reproduce with:

```sh
uv run ingest make-dataset data/multi-layout --suite multi-layout --seeds 2
uv run ingest evaluate data/multi-layout --out out/multi-layout-after.json
```

The suite generates **20 invoices** (5 distinct English & Malay layouts × 2 seeds × 2 variants: digital PDF + scanned image PDF) with **158 expected ground-truth fields** across 8 fields per invoice (`document.vendor`, `document.customer`, `document.invoice_number`, `document.invoice_date`, `document.due_date`, `document.po_number`, `document.currency`, `totals.invoice_total`):

| Layout | Language & currency | Header placement | Notable structure |
|---|---|---|---|
| `table-details` | English (MYR) | 2-column details table | Baseline gridded item table + trailing totals |
| `freetext-header` | English (USD) | Free page text | Line discounts (`Disc %`) + separate totals table |
| `malay-freetext` | Malay (MYR) | Malay free page text (`No. Invois`, `Tarikh Invois`, `No. Pesanan (PO)`) | Malay table headers (`Bil`, `Perihalan`, `Kuantiti`, `Jumlah Kecil`) |
| `sectioned-tax` | English (SGD) | Free page text | 2 titled sections (`HARDWARE`, `SERVICES`), section subtotals, tax summary (`SR` 9% / `ZR` 0%), freight charge |
| `compact-prose` | English (EUR) | Compact single-line prose (`Inv # \| Date \| Due Date`) | Borderless table (horizontal rules only), compound `qty + unit` (`2 unit`), `po_number` intentionally omitted on even seeds to test precision |

## Before vs. After: Verbatim free-text header extraction

Change measured: `src/ingest/invoice/form.py` reuses the single header-text LLM call (previously used only for `vendor` and `customer`) to also request any detail fields not already found in a `document_details` table. Every returned phrase is kept **only if it appears verbatim** (with word-boundary checks) in the first 1,500 characters of unescaped page text. `src/ingest/web/facts.py` resolves free-text `document.*` fields to their source `TextBlock` bounding boxes for dashboard highlighting.

### Overall field metrics (20 invoices, 158 expected fields)

| Metric | Before (tables only) | After (tables + verbatim free text) | Delta |
|---|---|---|---|
| **Field recall** | **50.6%** (80 / 158) | **100.0%** (158 / 158) | **+49.4 pp** |
| **Field precision** | 100.0% (80 / 80) | 100.0% (158 / 158) | 0.0 pp (0 false positives) |
| **Field F1** | **67.2%** | **100.0%** | **+32.8 pp** |
| **Bounding-box provenance** | 100.0% (80 / 80) | 100.0% (158 / 158) | 0.0 pp |
| **Avg model time / invoice** | 21.0 s | 23.7 s | +2.7 s (0 extra LLM calls) |
| **Parse / model errors** | 0 / 0 | 0 / 0 | — |

### Per-field breakdown

| Field | Expected | Before recall | After recall | After precision | After F1 | Box provenance |
|---|---|---|---|---|---|---|
| `document.vendor` | 20 | 100.0% (20/20) | 100.0% (20/20) | 100.0% | 100.0% | 100.0% |
| `document.customer` | 20 | 100.0% (20/20) | 100.0% (20/20) | 100.0% | 100.0% | 100.0% |
| `document.invoice_number` | 20 | **20.0%** (4/20) | **100.0%** (20/20) | 100.0% | 100.0% | 100.0% |
| `document.invoice_date` | 20 | **20.0%** (4/20) | **100.0%** (20/20) | 100.0% | 100.0% | 100.0% |
| `document.due_date` | 20 | **20.0%** (4/20) | **100.0%** (20/20) | 100.0% | 100.0% | 100.0% |
| `document.po_number` | 18 | **22.2%** (4/18) | **100.0%** (18/18) | 100.0% | 100.0% | 100.0% |
| `document.currency` | 20 | **20.0%** (4/20) | **100.0%** (20/20) | 100.0% | 100.0% | 100.0% |
| `totals.invoice_total` | 20 | 100.0% (20/20) | 100.0% (20/20) | 100.0% | 100.0% | 100.0% |

Note: On the 2 `compact-prose` invoices with no PO number printed, the model correctly returned empty (`0` false positives).

### Per-layout & variant breakdown (After)

| Layout | Cases | Before field recall | After field recall | Cell accuracy | Statuses |
|---|---|---|---|---|---|
| `table-details` | 4 | 100.0% | 100.0% | 100.00% | 4 verified |
| `freetext-header` | 4 | 37.5% | 100.0% | 98.21% | 4 verified |
| `malay-freetext` | 4 | 37.5% | 100.0% | 100.00% | 4 verified |
| `sectioned-tax` | 4 | 37.5% | 100.0% | 91.80% | 2 verified, 2 low_confidence |
| `compact-prose` | 4 | 40.0% | 100.0% | 98.61% | 4 verified |

| Variant | Cases | Field F1 | Cell accuracy | Number recall | Statuses | `verified_but_wrong` |
|---|---|---|---|---|---|---|
| Digital | 10 | 100.0% | 100.00% | 100.00% | 9 verified, 1 low_confidence | 0 of 9 (0.0%) |
| Scan | 10 | 100.0% | 94.34% | 95.78% | 9 verified, 1 low_confidence | 4 of 9 (44.4%) |

## Honest takeaways & limits

- **Synthetic layouts, not real third-party invoices.** These 20 invoices cover 5 distinct layouts in English and Malay, including borderless tables and scanned images, but real supplier templates with multi-column headers, logos, and heavy scan noise will score lower.
- **Harder scans expose where Docling alone drops cells.** On scanned variants of `sectioned-tax`, `freetext-header`, and `compact-prose`, Docling cell accuracy dropped to 94.34% (and `sectioned-tax` hit 2 `low_confidence` cases)—providing a concrete testbed for evaluating the planned PaddleOCR-VL vision fallback.
- **Arithmetic checks verify numbers, not text cells.** The 4 `verified_but_wrong` scanned cases reflect text/structural cell differences where all arithmetic sums still agreed.
