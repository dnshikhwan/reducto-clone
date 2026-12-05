# Hybrid verification vs. Direct-LLM extraction

Measured 2026-12-05 on Windows 11 (Ryzen 5 7500F CPU for Docling, GTX 1060 6 GB for `llama.cpp` b12823 with Qwen3.5 4B Q4_K_M, temperature 0, JSON-schema constrained output).

## Experimental setup

Both pipelines receive the **exact same `ParsedDocument`** produced by one Docling pass and use the **exact same local Qwen3.5 4B model**:

- **Direct LLM baseline (`src/ingest/invoice/direct.py`):** 1 JSON-schema constrained call asks Qwen3.5 4B to extract `document` fields, all `line_items`, and `totals` directly from Docling's Markdown. No cell copying, no bounding-box provenance, and no arithmetic verification.
- **Hybrid pipeline (`src/ingest/invoice/form.py`):** Qwen3.5 4B only classifies table/column/row roles from fixed enums (plus verbatim-verified free-text header extraction). Python copies every number straight from Docling cells, preserves cell/page bounding boxes, and verifies line math, section subtotals, totals chains, tax summaries, and 100% figure coverage.

Reproduce with:

```sh
uv run ingest make-dataset data/multi-layout --suite multi-layout --seeds 2
uv run python scripts/compare_direct_llm.py data/multi-layout --out out/direct-llm-comparison.json
```

## 1. Clean benchmark (20 multi-layout English & Malay invoices)

158 ground-truth header/total fields + 96 billed line items (288 line-item numbers) across 5 distinct layouts (digital + scanned PDFs).

| Metric | Direct LLM (`Markdown → JSON`) | Hybrid (`LLM labels → code copies & verifies`) |
|---|---:|---:|
| **Header + total field F1** | 96.2% (152 / 158) | **100.0% (158 / 158)** |
| **`totals.invoice_total` exact match** | 70.0% (14 / 20) | **100.0% (20 / 20)** |
| **Line-item exact accuracy** | 60.4% (58 / 96 items) | **100.0% (96 / 96 items)** |
| **Line-item numeric accuracy** | 60.4% (174 / 288 nums) | **100.0% (288 / 288 nums)** |
| **Bounding-box provenance** | 0.0% (0 / 152) | **100.0% (158 / 158)** |
| **Silent numeric error rate** (accepted without warning) | **40.0% (8 / 20)** | **0.0% (0 / 18 verified)** |
| **Avg model time / invoice** | **22.5 s** | 23.6 s (+1.1 s / +4.7%) |
| **Parse / model errors** | 0 / 0 | 0 / 0 |

### Observed failure modes in Direct LLM (4B model)

All 8 clean Direct-LLM failures were accepted silently with no error or warning:

1. **Silent line-item omission (4 cases):** On `freetext-header-1` (digital & scan) and `table-details-2` (digital & scan), Qwen3.5 4B returned only **1 of 5** line items while still outputting a grand total.
2. **Schema-collapse / JSON-in-string output (6 cases):** Even with `llama.cpp` JSON-schema grammar constraints, asking a 4B model to generate a large nested schema caused it to emit JSON fragments inside string fields on `table-details-2`, `freetext-header-2`, and `malay-freetext-2` (for example `"{\"invoice_total\": 14791.90}"` inside `totals.invoice_total`), breaking downstream numeric parsing and causing latency spikes up to 39–45 s.
3. **Minimal speed advantage:** Direct LLM was only **1.1 s/invoice faster** on average (22.5 s vs. 23.6 s) because generating every line item's JSON fields consumes nearly as many output tokens as Hybrid's short enum-only labelling calls.

## 2. Adversarial OCR-corruption benchmark (20 corrupted copies)

Starting from the 10 digital invoices (all 5 layouts × 2 seeds), we generated **20 realistic OCR-corrupted copies** mutating both `doc.tables` and `doc.markdown` consistently:

- **10 single-digit mutations:** Added `+100.00` to one line item's net amount.
- **10 dropped line-item rows:** Removed one billed line-item row from the table and Markdown.

| Metric | Direct LLM | Hybrid |
|---|---:|---:|
| **Corrupted cases** | 20 | 20 |
| **Corruptions flagged (`!= verified`)** | **0 / 20 (0.0%)** | **20 / 20 (100.0%)** |
| **Silent error rate (wrong & unflagged)** | **20 / 20 (100.0%)** | **0 / 20 (0.0%)** |
| **Recovered original truth** | 0 / 20 | — (flagged `low_confidence` for review/fallback) |

## Honest takeaways & limits

- **Small local model (4B Q4_K_M):** Larger hosted models (e.g. 70B+ or frontier APIs) would make far fewer schema-collapse and omission errors in direct mode—though they still lack native cell-level bounding-box provenance and still cannot deterministically guarantee 0% silent errors on corrupted OCR without an external arithmetic verifier.
- **Hybrid false-alarm trade-off:** On the 20 clean invoices, Hybrid flagged 2 `sectioned-tax-1` cases as `low_confidence` (conservatively failing safe rather than emitting silent errors), while Direct LLM extracted 4/4 items on those two cases.
- **Synthetic layouts:** All 20 clean invoices are generated multi-layout English/Malay PDFs; held-out third-party supplier invoices remain future work.
