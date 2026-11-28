# reducto-clone

A free, local document ingestion pipeline for invoices and financial reports in English and Malay, in the style of [Reducto](https://reducto.ai). It is a learning and portfolio project, not affiliated with Reducto.

It turns a PDF or image into Markdown and structured tables, then uses arithmetic to check whether the numbers it read can be trusted.

## How it works

```
file → Docling (text, tables, layout) → arithmetic checks → JSON + Markdown with a status
                                              ┊
                                              └┈ on failure: local vision model (planned)
```

- **Docling first.** A vision model on every page is slow on modest hardware and can invent digits even when a PDF already holds the exact text.
- **Arithmetic quality checks.** Invoices and financial statements state their own totals, so many dropped or misread numbers can be found without knowing the right answers and without a person reviewing results.
- **Local vision-model fallback (not built yet).** Only the pages or tables that fail a check will be sent to it.
- **Free and local.** No paid service or API. Documents are processed on your machine.

### Result statuses

| Status | Meaning |
|---|---|
| `verified` | Every table's checks ran and passed |
| `unverified` | Nothing failed, but something could not be checked (or no checks were requested, or no table was found) |
| `low_confidence` | At least one check failed; the output lists which |

`unverified` exists so that "could not check" is never counted as "correct". `verified` means the checked sums agree, not that every cell is right (see [known limits](#known-limits-of-the-checks)).

### What is checked

- **Invoices** (`--type invoice`, tolerance 0.05): line amounts add up to the subtotal, and the subtotal plus tax, service charge and rounding, less discount, equals the grand total.
- **Financial statements** (`--type statement`, tolerance 2 units in the report's own scale): the rows in each column of numbers add up to the stated subtotals and totals (note and quantity columns are skipped). A total may add up rows, all earlier subtotals, or only the latest ones, as "Total liabilities" does.

English and Malay total labels are recognised (for example `Jumlah`, `Jumlah Kecil`, `Diskaun`, `Cukai`). Numbers such as `(1,234)`, `RM 99.00` and `-` for nil are understood.

## Status

| Part | State |
|---|---|
| Docling parsing of PDF, PNG and JPEG to JSON and Markdown | Built |
| Total-row checks and result statuses | Built |
| Test-set generator and accuracy report | Built |
| Reader for PaddleOCR-VL table output (`ingest.otsl`) | Built, not yet connected to a model |
| Local model setup script | Built, not yet used by the pipeline |
| Field extraction, vision-model fallback, API | Not built (see [Roadmap](#roadmap)) |

## Requirements

- [uv](https://docs.astral.sh/uv/)
- Python 3.12 (3.13 and later are not supported; uv can install 3.12 for you)
- Developed and tested on Windows 11. On Linux only the tests that need no models are run (in CI).
- No GPU needed for what is built today: Docling runs on the CPU. The target GPU for the future vision model is a GTX 1060 6 GB.

## Install

```sh
git clone https://github.com/dnshikhwan/reducto-clone.git
cd reducto-clone
uv sync
```

The dependencies are large, and Docling downloads its models the first time it parses a document.

## Usage

### Command line

Generate sample documents, then parse one:

```sh
uv run ingest make-dataset data/synthetic
uv run ingest parse data/synthetic/invoice-1-digital.pdf --out out --type invoice
```

```
invoice-1-digital.pdf: 1 table(s) in 8.9s, verified
```

This writes two files:

- `out/invoice-1-digital.json`: tables (rows, page, position), Markdown, page grades, timing, `status` and `checks`
- `out/invoice-1-digital.md`: the document as Markdown

Without `--type` no checks run and the status is `unverified`. A file that cannot be parsed prints an error and exits with code 1.

### Library

```python
from pathlib import Path

from ingest.checks import check_document
from ingest.parse import parse_file

document = parse_file(Path("data/synthetic/invoice-1-digital.pdf"))
status, checks = check_document(document, "invoice")  # or "statement"

print(status, len(document.tables))
for table in checks:
    for result in table:
        print(result.rule, result.status.value, result.detail)
```

`parse_file` raises `ingest.parse.ParseError` if the file cannot be converted. To parse many files, create one converter with `build_converter()` and pass it as the second argument.

## Tests

```sh
uv run pytest                 # all tests
uv run pytest -m "not slow"   # what CI runs: no models, GPU or network needed
```

Mark a test `@pytest.mark.slow` if it needs real models: Docling weights (downloaded on first use), or `llama-server` with the local model files and an NVIDIA GPU (see [Local vision model](#local-vision-model)). Without the models these tests download them or fail; they are not skipped. A misspelled marker is an error.

[GitHub Actions](.github/workflows/tests.yml) runs the tests that are not `slow` on every pull request and on pushes to `main`, on Ubuntu with Python 3.12.

## Measuring accuracy

```sh
uv run ingest make-dataset data/synthetic
uv run ingest evaluate data/synthetic --out out/baseline.json
```

`make-dataset` creates 18 documents with known answers: invoices and short and long statements, each as a digital PDF and as a scan-like image PDF. `evaluate` reports:

| Metric | Meaning |
|---|---|
| `cell_accuracy` | Share of expected non-empty cells read correctly in the right position (ignoring spaces, commas and case) |
| `number_recall` | Share of expected numbers found anywhere in the matching table |
| `statuses` | How many documents got each status |
| `verified_but_wrong` | Share of `verified` documents with at least one wrong cell |
| `seconds_per_page` | Parsing time; depends on the machine |
| `errors` | Documents that failed to parse |

The summary is also split into digital and scan results.

### Current results

| | All (18) | Digital (9) | Scan (9) |
|---|---|---|---|
| Cells correct | 99.58% | 100% | 99.16% |
| Numbers found | 99.90% | 100% | 99.81% |

13 documents were `verified` (none of them with a wrong cell), 5 `unverified` and 0 `low_confidence`.

**Read these with care.** The documents are generated, with one font family, simple layouts and mild scan damage. Real documents will score lower, and 13 verified documents are too few to say how often `verified` is wrong in general. Details are in [docs/results/baseline.md](docs/results/baseline.md).

To measure on your own documents, put them in a folder with a `truth.json` in the same format as the generated one. Keep private documents under `data/private/`; `data/` and `out/` are ignored by git.

### Known limits of the checks

Not caught:

- A dropped value no larger than the tolerance
- A whole column removed, heading and total included
- Two errors that cancel out
- A grand total row removed while its subtotals survive
- Wrong text labels

May be marked wrongly:

- Statements with unlabelled results such as "Gross profit" may be `unverified` or `low_confidence`
- Tax-inclusive invoices come out as `low_confidence`
- Any extra table with nothing to add up, such as an address block, makes the document `unverified`

## Local vision model

The pipeline does not call a model yet, and nothing above needs one. To install `llama.cpp` and the models in advance (Windows with an NVIDIA GPU only, about 6.3 GB of disk):

```sh
uv run python scripts/setup_models.py
```

This installs PaddleOCR-VL-1.6 and a Qwen3.5 4B chat model; add `--with-glm` for GLM-OCR, the backup vision model. See [docs/local-models.md](docs/local-models.md) for options, where files go, how to start a model and GPU memory use.

## Roadmap

- Field extraction (invoice number, date, supplier, totals) in English and Malay
- More checks: quantity × unit price, required fields, assets = liabilities + equity, empty-cell ratio, Docling confidence
- Local vision-model fallback for failed pages and tables
- API service with job handling

## Project layout

```
src/ingest/
  cli.py        parse | make-dataset | evaluate
  parse.py      Docling → our own document types
  models.py     Table, ParsedDocument
  numbers.py    number formats
  checks.py     total-row checks and statuses
  otsl.py       PaddleOCR-VL table text → rows
  dataset.py    generated test documents with answers
  scoring.py    table accuracy
  evaluate.py   run a dataset and write a report
scripts/        install and check the local models
tests/          pytest tests and fixtures
docs/           local model guide, designs, plans and measured results
```

## Licences of key dependencies

| Component | Licence |
|---|---|
| [Docling](https://github.com/docling-project/docling) | MIT |
| ReportLab | BSD |
| pypdfium2 | BSD-3-Clause / Apache-2.0, plus those of its bundled PDFium dependencies |
| Pillow | MIT-CMU |
| llama.cpp | MIT |
| PaddleOCR-VL | Apache-2.0 |
| GLM-OCR weights | MIT |
| Qwen3.5 4B | Apache-2.0 |
| CUDA runtime DLLs | NVIDIA CUDA Toolkit EULA (not open source); downloaded for local use, not redistributed |

This table is not a full audit of transitive dependencies or downloaded models.
