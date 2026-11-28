# Docling baseline

Measured 2026-11-28. Docling on CPU, default OCR.

**These documents are generated** (`ingest make-dataset`): one font family, simple layouts, mild scan damage. Real documents will score lower.

| | All (18) | Digital (9) | Scan (9) |
|---|---|---|---|
| Cells correct | 99.58% | 100% | 99.16% |
| Numbers found | 99.90% | 100% | 99.81% |
| Seconds per page | 5.1 | 4.6 | 5.6 |
| Documents that failed to parse | 0 | 0 | 0 |

Reproduce with `ingest make-dataset data/synthetic` and `ingest evaluate data/synthetic --out out/baseline.json`. Times depend on the machine.

## What went wrong

In the three scans inspected, every wrong cell was in the final grand total row of a statement: the "Total assets" label was lost, and in one document one of its two figures too.

## What this means

Docling alone leaves little for a vision model to fix on these documents. Harder or real documents are needed before the value of the fallback can be measured.
