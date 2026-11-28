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

## With verification statuses

Same 18 documents, with the total-row rules on.

| | Count |
|---|---|
| `verified` | 13 |
| `unverified` | 5 |
| `low_confidence` | 0 |
| `verified` results with a wrong cell | 0 of 13 |

The 5 `unverified` documents are the 5 that had wrong cells: all scans of statements that lost the grand total label. This relies on the rule that a row without a label makes a table `unverified`.

13 generated documents are too few to say how often `verified` is wrong in general.

## Known limits of the total-row rules

Not caught:

- A dropped value no larger than the tolerance (2 units for statements, 0.05 for invoices).
- A whole column removed, heading and total included.
- Two errors that cancel out.
- A grand total row removed entirely while its subtotals survive.
- Wrong text labels.

May be marked wrongly:

- Statements with unlabelled results such as "Gross profit" may be `unverified` or `low_confidence`.
- Tax-inclusive invoices are `low_confidence`.
- Any extra table with nothing to add up (an address block, for example) makes the document `unverified`.
