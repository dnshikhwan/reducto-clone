# Invoice checking results

Measured 2026-11-29 on Windows 11 (Ryzen 5 7500F CPU for Docling, GTX 1060 6 GB for `llama.cpp` b12823 with Qwen3.5 4B Q4_K_M).

Replaces the rule-based invoice checks from [baseline.md](baseline.md). Statement checking is unchanged.

## Owner's two-page sample invoice

The sample invoice (kept local, not committed) spans two pages and five tables:

- two line-item tables across pages 1 and 2 (18 billed and credit lines across four titled sections, with four section subtotals, line discounts, compound quantity units and four tax codes)
- a document-details table (invoice number, dates, PO number, currency and other reference rows)
- a four-row tax summary table
- a ten-row totals table (gross, line discounts, net total, two freight/insurance charges, total tax, rounding, invoice total, deposit and balance due)

Run with:

```sh
uv run ingest parse <sample.pdf> --type invoice --out out/acceptance
```

### Outcome

| Measure | Result |
|---|---|
| Status | `verified` |
| Unconfirmed figures | 0 |
| Line items copied | 18 of 18, with sections carried across the page break |
| Section subtotals confirmed | 4 of 4 |
| Tax summary rows confirmed | 4 of 4 |
| Totals and charges confirmed | 8 totals fields + 2 charges |
| Document details and names | All 5 detail fields + vendor and customer matched the printed page |
| Docling parsing time | 19.7s (2 pages, 9.9s per page) |
| Model labelling + checks | 82.9s (8 constrained calls to Qwen3.5 4B) |
| Total time for the invoice | 102.6s |
| GPU memory while running | ~4.6 GiB total (~3.4 GiB above the ~1.2 GiB desktop baseline; up to ~5.3 GB with a fuller context) |

On both item tables the model labelled the description column as `product_code` alongside the SKU column; code switched the longer text column to `description` and recorded the change in `notes`.

### Issues found and fixed during the run

Two general parser gaps appeared on the sample and were fixed with unit tests on invented data:

1. **Compound units in a quantity cell.** A quantity cell holding a hyphenated or wrapped multi-part unit (such as `man-day` or `sq. m`) was previously treated as an unreadable figure. `ingest.invoice.items` now accepts a short compound unit after whitespace in a quantity column while still rejecting ordinary prose after a number.
2. **Merged heading cells on one page of a multi-page table.** Docling merged two neighbouring column titles into one cell on page 1 while keeping them separate on page 2. Comparing heading rows cell-by-cell split the two item tables into separate groups and lost the active section title at the page break. Heading comparison now joins the words of the heading row so continuation tables stay grouped and keep their section.

### Corrupt copies

Reusing the model's labels for the sample invoice:

| Corruption | Cases | Marked `verified` |
|---|---|---|
| Add 1 to each figure cell in turn (quantities, unit prices, discounts, net amounts, tax amounts, section subtotals, tax summary figures and totals rows) | 116 | 0 |
| Remove each line-item row in turn | 18 | 0 |

Every single-figure change and every removed line came out `low_confidence` or `unverified`.

## Generated dataset

Reproduce with:

```sh
uv run ingest make-dataset data/synthetic
uv run ingest evaluate data/synthetic --out out/revised.json
```

The dataset has 18 single-page documents: 6 invoices (3 digital, 3 scan) and 12 financial statements (6 digital, 6 scan). `evaluate` starts one Qwen3.5 4B server for all 6 invoices and leaves statement checking on the existing CPU rules.

| | All (18) | Digital (9) | Scan (9) |
|---|---|---|---|
| Cells correct | 99.58% | 100% | 99.16% |
| Numbers found | 99.90% | 100% | 99.81% |
| `verified` | 13 (all 6 invoices, 7 statements) | 9 | 4 |
| `unverified` | 5 (all statement scans missing the grand total label) | 0 | 5 |
| `low_confidence` | 0 | 0 | 0 |
| `verified_but_wrong` | 0 of 13 (0.0%) | 0 of 9 | 0 of 4 |
| Docling parsing (`seconds_per_page`) | 5.5s | 4.8s | 6.2s |
| Model Errors | 0 | 0 | 0 |

For the 6 generated invoices (each 1 page with 1 table of 5 items and 3 totals rows under the items):

- **Docling parsing:** 4.8s per invoice on average (3.2s–8.1s digital including first-document warm-up; 4.5s–5.1s scan)
- **Model labelling + checks:** 23.3s per invoice on average (22.2s–24.5s for 3 constrained calls to Qwen3.5 4B)
- **Total time per generated invoice:** ~28s

## What invoice checking does not cover

- **Only one real layout tested so far.** The prompts were developed on the same two-page sample invoice, and the 6 generated invoices share one simple layout. Held-out invoices from other suppliers have not been tested yet and remain an open limit.
- **Numbers only.** `verified` means every figure in the item tables, section subtotals, totals and tax summary took part in a passing arithmetic check. It does not check descriptions, product codes, vendor or customer names, dates, currency codes or reference numbers.
- **Vendor and customer names.** The model picks an exact phrase from the first 1,500 characters of the Markdown and code keeps it only if it occurs there word for word. It worked on the sample invoice, but has not been tested across varied layouts.
- **Errors within tolerance or cancelling out.** A change within tolerance (`0.01` on a line, `0.05` on a sum) or two errors that offset each other are not caught.
- **Optional totals rows dropped cleanly.** Removing a rounding row whose value is within the `0.05` sum tolerance, or removing the invoice total or balance due row when the remaining totals still add up as a valid chain, is not caught.
- **Other pricing and discount structures.** Tax-inclusive line prices (where net plus tax does not rebuild the total), invoice-level discounts placed outside the gross-to-net chain, and multiple currencies are not handled; they come out `unverified` or `low_confidence`, never `verified`.
- **Figures in running text.** Numbers mentioned only in prose or notes (such as an early-payment discount or an indicative foreign-currency conversion) are not read or checked.
- **Docling table failures.** If Docling drops or scrambles a table before labelling, the invoice stays `unverified` or `low_confidence` until the vision-model fallback is built.
- **GPU availability.** Qwen3.5 4B needs an NVIDIA GPU with roughly 3.4–4.6 GiB of free VRAM and cannot share the 6 GB card with a vision model at the same time. When the model is not installed or fails to start, `ingest parse --type invoice` still writes its output with status `unverified` and the reason.
