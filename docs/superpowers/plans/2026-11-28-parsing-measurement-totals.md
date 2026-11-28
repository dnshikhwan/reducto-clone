# Parsing, Measurement and Total-Row Rules Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Parse invoices and financial statements with Docling, measure accuracy against known answers, and detect dropped numbers with total-row rules.

**Architecture:** A small Python package `ingest`. Docling output is converted at once into our own `Table` type, so that scoring, checks and (later) the vision model never depend on Docling's classes. Checks are pure functions over `Table`.

**Tech Stack:** Python 3.12, `uv`, Docling 2.154 (CPU), ReportLab, pypdfium2, Pillow, pytest, argparse.

**Spec:** `docs/superpowers/specs/2026-11-28-document-ingestion-design.md`

## Where this sits

| Plan | Delivers |
|---|---|
| **1 (this one)** | Docling parsing, test set, accuracy report, total-row rules |
| 2 | Field extraction (English and Malay) and the remaining quality rules: quantity × price, required fields, assets = liabilities + equity, empty-cell ratio, Docling confidence |
| 3 | PaddleOCR-VL fallback (GLM-OCR backup), then the API and job handling |

## Global Constraints

- Free and local only. No paid service or API.
- Licences must allow commercial use: Docling MIT, ReportLab BSD, pypdfium2 Apache-2.0/BSD, Pillow MIT-CMU. Check any new dependency.
- Python 3.12 via `uv` (`requires-python = ">=3.12,<3.13"`). The machine default is 3.14.
- Docling runs on CPU.
- Private documents stay under `data/private/`, which git ignores.
- Total-row tolerances: statements `Decimal("2")`, invoices `Decimal("0.05")`.
- A check that could not run is `unverified`, never `passed`.

## Review Focus

1. A statement with a second header row (`RM'000` under the years): must not be reported as unreadable values. (Task 5)
2. The only total row is lost from the output: the table must be `unverified`, never `passed`. (Task 5)
3. A dash (`-`) used for nil in a financial statement: counts as zero. (Task 1)
4. A corrupt or password-protected PDF: a clear error and non-zero exit, no traceback. (Task 2)
5. A document where no table is found: status `unverified`, never `verified`. (Task 7)

## Known limits of the total-row rules

These are not caught in this plan. State them wherever results are reported.

- A dropped value no larger than the tolerance.
- A whole column removed, heading and total included.
- Two errors that cancel out.
- A grand total row lost while its subtotals survive.
- Wrong text labels.
- Statements with unlabelled results such as "Gross profit" may be `unverified` or wrongly `failed`.

## File Structure

```
pyproject.toml, .gitignore
src/ingest/
  models.py     Table, ParsedDocument
  numbers.py    parse_number
  parse.py      Docling → ParsedDocument
  dataset.py    synthetic test documents with answers
  scoring.py    table accuracy
  otsl.py       PaddleOCR-VL table text → rows
  checks.py     total-row rules and statuses
  evaluate.py   run a dataset, write a report
  cli.py        parse | make-dataset | evaluate
tests/          one test file per module, plus tests/fixtures/
```

---

### Task 1: Project setup, table type, number parsing

**Files:**
- Create: `pyproject.toml`, `.gitignore`, `src/ingest/__init__.py`, `src/ingest/models.py`, `src/ingest/numbers.py`
- Test: `tests/test_numbers.py`

**Interfaces:**
- Produces: `Table(rows: list[list[str]], page: int = 1, bbox: tuple[float, float, float, float] | None = None)` (frozen dataclass)
- Produces: `ParsedDocument(source: str, markdown: str, tables: list[Table], page_count: int, page_grades: dict[int, str], seconds: float)` with `to_dict() -> dict`
- Produces: `parse_number(text: str) -> Decimal | None` (`None` for empty or non-numeric text)

- [ ] **Step 1: Create the project**

`pyproject.toml`: package `ingest` in `src/`, dependencies `docling>=2.154,<3`, `reportlab`, `pypdfium2`, `pillow`; dev group `pytest`; script `ingest = "ingest.cli:main"`; pytest marker `slow`. `.gitignore`: `.venv/`, `__pycache__/`, `data/`, `out/`.

Run: `uv sync` · Expected: resolves and installs without error.

- [ ] **Step 2: Write the failing test**

```python
@pytest.mark.parametrize("text,expected", [
    ("1,234.50", Decimal("1234.50")), ("(1,253)", Decimal("-1253")),
    ("RM 99.00", Decimal("99.00")), ("-45", Decimal("-45")),
    ("-", Decimal("0")), ("–", Decimal("0")),
    ("", None), ("   ", None), ("Total", None), ("1,2a4", None), ("RM'000", None),
])
def test_parse_number(text, expected):
    assert parse_number(text) == expected
```

- [ ] **Step 3: Run** `uv run pytest tests/test_numbers.py -v` · Expected: FAIL (module missing)
- [ ] **Step 4: Implement** `parse_number` and the two dataclasses
- [ ] **Step 5: Run** the same command · Expected: PASS
- [ ] **Step 6: Commit** `chore: set up project with table type and number parsing`

### Task 2: Docling parsing and `ingest parse`

**Files:**
- Create: `src/ingest/parse.py`, `src/ingest/cli.py`
- Test: `tests/test_parse.py`

**Interfaces:**
- Consumes: `Table`, `ParsedDocument`
- Produces: `build_converter() -> DocumentConverter`, `parse_file(path: Path, converter: DocumentConverter | None = None) -> ParsedDocument`, `class ParseError(Exception)`
- Produces: CLI `ingest parse FILE --out DIR`, writing `<stem>.json` and `<stem>.md`

**Docling facts (2.154):** `DocumentConverter(format_options={InputFormat.PDF: PdfFormatOption(pipeline_options=...), InputFormat.IMAGE: ImageFormatOption(pipeline_options=...)})`; `PdfPipelineOptions` has `do_ocr`, `do_table_structure`, `accelerator_options`; `AcceleratorOptions(device=AcceleratorDevice.CPU)`. Result: `result.document.export_to_markdown()`; each `result.document.tables[i]` has `.data.grid` (rows of cells with `.text`) and `.prov[0].page_no` / `.bbox`; `result.confidence.pages[n].mean_grade`. Keep default OCR options. The first run downloads Docling's models.

- [ ] **Step 1: Write the failing tests**

`simple_pdf` is a fixture that draws a bordered ReportLab table `[["Item","Amount"],["Paper","10.00"],["Toner","20.00"],["Total","30.00"]]`.

```python
@pytest.mark.slow
def test_parses_table(simple_pdf):
    doc = parse_file(simple_pdf)
    assert doc.page_count == 1
    assert doc.tables[0].rows[-1] == ["Total", "30.00"]
    assert "Toner" in doc.markdown

def test_corrupt_pdf_raises_parse_error(tmp_path):
    bad = tmp_path / "bad.pdf"; bad.write_bytes(b"not a pdf")
    with pytest.raises(ParseError, match="bad.pdf"):
        parse_file(bad)

def test_cli_reports_error_without_traceback(tmp_path, capsys):
    bad = tmp_path / "bad.pdf"; bad.write_bytes(b"not a pdf")
    assert main(["parse", str(bad), "--out", str(tmp_path)]) == 1
    err = capsys.readouterr().err
    assert "bad.pdf" in err and "Traceback" not in err
```

- [ ] **Step 2: Run** `uv run pytest tests/test_parse.py -v` · Expected: FAIL
- [ ] **Step 3: Implement** `parse.py` and `main(argv: list[str] | None = None) -> int`. Wrap any Docling conversion error, including password-protected files, in `ParseError` naming the file.
- [ ] **Step 4: Run** the same command · Expected: PASS
- [ ] **Step 5: Commit** `feat: parse documents with Docling`

### Task 3: Test set with known answers

**Files:**
- Create: `src/ingest/dataset.py`; Modify: `src/ingest/cli.py`
- Test: `tests/test_dataset.py`

**Interfaces:**
- Produces: `generate(out_dir: Path, seeds: tuple[int, ...] = (1, 2, 3)) -> Path` (returns `truth.json`)
- Produces: CLI `ingest make-dataset DIR`
- `truth.json`: `{"cases": [{"id", "file", "doc_type": "invoice"|"statement", "variant": "digital"|"scan", "tables": [rows, ...]}]}`

Per seed: an invoice (8 lines, `Subtotal`, `SST 8%`, `Grand Total`, some Malay descriptions), a statement with two year columns, two subtotals and a grand total, and a long statement (30 rows). Each as a digital PDF (ReportLab, real text layer) and a scan (rendered with pypdfium2, scaled to 75%, rotated 1.1°, blurred, noised, saved as an image-only PDF). Amounts and totals must be arithmetically exact. Right-align numeric headings.

Real documents use the same `truth.json` format under `data/private/`.

- [ ] **Step 1: Write the failing tests**

```python
def test_generates_all_cases(tmp_path):
    cases = json.loads(generate(tmp_path, seeds=(1,)).read_text())["cases"]
    assert {(c["doc_type"], c["variant"]) for c in cases} == {
        ("invoice", "digital"), ("invoice", "scan"), ("statement", "digital"), ("statement", "scan")}
    assert len(cases) == 6
    assert all((tmp_path / c["file"]).stat().st_size > 0 for c in cases)

def test_digital_has_text_layer_and_scan_does_not(tmp_path):
    cases = json.loads(generate(tmp_path, seeds=(1,)).read_text())["cases"]
    for c in cases:
        text = pypdfium2.PdfDocument(tmp_path / c["file"])[0].get_textpage().get_text_range()
        assert bool(text.strip()) == (c["variant"] == "digital")

def test_invoice_answers_add_up(tmp_path):
    case = next(c for c in json.loads(generate(tmp_path, seeds=(1,)).read_text())["cases"]
                if c["doc_type"] == "invoice")
    rows = case["tables"][0]
    lines = [parse_number(r[-1]) for r in rows[1:-3]]
    sub, tax, total = (parse_number(r[-1]) for r in rows[-3:])
    assert sum(lines) == sub and sub + tax == total
```

- [ ] **Step 2: Run** `uv run pytest tests/test_dataset.py -v` · Expected: FAIL
- [ ] **Step 3: Implement** `generate` and the command
- [ ] **Step 4: Run** the same command · Expected: PASS
- [ ] **Step 5: Commit** `feat: generate test documents with known answers`

### Task 4: Scoring and the Docling baseline

**Files:**
- Create: `src/ingest/scoring.py`, `src/ingest/evaluate.py`; Modify: `src/ingest/cli.py`
- Test: `tests/test_scoring.py`, `tests/test_evaluate.py`

**Interfaces:**
- Produces: `TableScore(cells: int, cells_ok: int, nums: int, nums_found: int)` and `score_tables(truth: list[list[list[str]]], predicted: list[list[list[str]]]) -> TableScore`
- Produces: `evaluate(dataset_dir: Path, parser: Callable[[Path], ParsedDocument] = parse_file) -> dict` with keys `cases` (id, variant, doc_type, score, seconds, pages, error) and `summary` (`cell_accuracy`, `number_recall`, `seconds_per_page`, `errors`, and the same split by variant under `by_variant`)
- Produces: CLI `ingest evaluate DATASET_DIR --out report.json`, also printing the summary

`tiny_dataset` (in `tests/conftest.py`) is a temp directory with one placeholder file and a `truth.json` holding one digital statement case whose table is `[["", "2025"], ["a", "11"], ["b", "19"], ["Total", "30"]]`. Task 7 reuses it.

Scoring: only non-empty truth cells count. Compare after removing whitespace and commas, ignoring case. Pair each truth table with the unused predicted table that gives the most correct cells. `number_recall` counts truth numbers found anywhere, each predicted cell used once.

- [ ] **Step 1: Write the failing tests**

```python
TRUTH = [[["A", "2025"], ["x", "1,000"], ["y", ""]]]

def test_exact_match_ignores_commas():
    s = score_tables(TRUTH, [[["A", "2025"], ["x", "1000"], ["y", ""]]])
    assert (s.cells, s.cells_ok, s.nums, s.nums_found) == (5, 5, 2, 2)

def test_shifted_column_keeps_number_but_not_cell():
    s = score_tables(TRUTH, [[["A", "2025"], ["x", "", "1,000"], ["y", ""]]])
    assert (s.cells_ok, s.nums_found) == (4, 2)

def test_missing_table_scores_zero():
    s = score_tables(TRUTH, [])
    assert (s.cells, s.cells_ok, s.nums_found) == (5, 0, 0)

def test_failed_case_counts_against_accuracy(tiny_dataset):
    def broken(path): raise ParseError(f"{path.name}: boom")
    report = evaluate(tiny_dataset, parser=broken)
    assert report["summary"]["errors"] == 1
    assert report["summary"]["cell_accuracy"] == 0
```

- [ ] **Step 2: Run** `uv run pytest tests/test_scoring.py tests/test_evaluate.py -v` · Expected: FAIL
- [ ] **Step 3: Implement** both modules and the command, reusing one converter across cases
- [ ] **Step 4: Run** the same command · Expected: PASS
- [ ] **Step 5: Measure the baseline**

Run: `uv run ingest make-dataset data/synthetic` then `uv run ingest evaluate data/synthetic --out out/baseline.json`
Expected: 18 cases, 0 errors. Record the summary in `docs/results/baseline.md`, noting that the documents are generated.

- [ ] **Step 6: Commit** `feat: measure Docling accuracy`

### Task 5: Statement total-row rules and dropped-number tests

**Files:**
- Create: `src/ingest/otsl.py`, `src/ingest/checks.py`, `tests/fixtures/*.otsl.txt` (copy the three files in `docs/superpowers/plans/fixtures/`)
- Test: `tests/test_checks_statement.py`

**Interfaces:**
- Consumes: `Table`, `parse_number`
- Produces: `parse_otsl(text: str) -> list[list[str]]`: rows split on `<nl>`; `<fcel>` carries text; `<ecel>`, `<lcel>`, `<ucel>`, `<xcel>` are empty cells
- Produces: `CheckStatus(str, Enum)`: `PASSED`, `FAILED`, `UNVERIFIED`
- Produces: `CheckResult(rule: str, status: CheckStatus, column: int | None, row: int | None, detail: str)`
- Produces: `check_statement(table: Table, tolerance: Decimal = Decimal("2")) -> list[CheckResult]`
- Produces: `table_status(results: list[CheckResult]) -> CheckStatus`: any failed → `FAILED`; else any unverified, or no results → `UNVERIFIED`; else `PASSED`

The three fixtures are real PaddleOCR-VL output from the GTX 1060 test: one correct, one that dropped one value, one that lost a whole year column.

- [ ] **Step 1: Write the failing tests**

`load(name)` returns `Table(parse_otsl(fixture text))`. `status(t)` is `table_status(check_statement(t))`. `edit(t, r, c, v)` returns a copy with one cell replaced. In these fixtures columns 2 and 3 are the years and the last row is the total.

```python
def failed_columns(t):
    return {r.column for r in check_statement(t) if r.status is CheckStatus.FAILED}

def test_correct_output_passes():
    assert status(load("paddle_correct")) is CheckStatus.PASSED

@pytest.mark.parametrize("name", ["paddle_dropped_one", "paddle_dropped_column"])
def test_catches_recorded_silent_drop(name):
    assert failed_columns(load(name)) == {2, 3}

def test_catches_every_single_dropped_value():
    t = load("paddle_correct")
    for r in range(1, len(t.rows) - 1):
        for c in (2, 3):
            assert failed_columns(edit(t, r, c, "")) == {c}, (r, c)

def test_catches_every_dropped_row():
    t = load("paddle_correct")
    for r in range(1, len(t.rows) - 1):
        assert status(Table(t.rows[:r] + t.rows[r + 1:])) is CheckStatus.FAILED, r

def test_dropped_total_is_unverified():
    t = load("paddle_correct")
    for c in (2, 3):
        assert status(edit(t, len(t.rows) - 1, c, "")) is CheckStatus.UNVERIFIED

def test_lost_total_row_is_unverified():
    assert status(Table(load("paddle_correct").rows[:-1])) is CheckStatus.UNVERIFIED

def test_subtotals_and_grand_total():
    t = Table([["", "2025"], ["a", "10"], ["b", "20"], ["Total non-current", "30"],
               ["c", "5"], ["d", "-"], ["Total current", "5"], ["Total assets", "35"]])
    assert status(t) is CheckStatus.PASSED
    assert status(edit(t, 4, 1, "")) is CheckStatus.FAILED

def test_second_header_row_is_not_a_value():
    t = Table([["", "2025"], ["", "RM'000"], ["a", "10"], ["b", "20"], ["Jumlah", "30"]])
    assert status(t) is CheckStatus.PASSED

def test_garbled_value_fails():
    assert status(edit(load("paddle_correct"), 3, 2, "4G,642")) is CheckStatus.FAILED

def test_known_limit_drop_within_tolerance_passes():
    t = Table([["", "2025"], ["a", "100"], ["b", "2"], ["Total", "102"]])
    assert status(edit(t, 2, 1, "")) is CheckStatus.PASSED
```

- [ ] **Step 2: Run** `uv run pytest tests/test_checks_statement.py -v` · Expected: FAIL
- [ ] **Step 3: Implement** `parse_otsl`, the types and `check_statement`

Row label: first cell containing letters. Total row: label starts with `total`, `sub-total`, `subtotal`, `grand total` or `jumlah` (any case). Value columns: heading has a year (`20\d\d`), `amount`, `jumlah` or `total`, or some total row has a number there; never headings with `note`, `nota`, `no`, `qty`, `kuantiti`, `unit price`, `harga`. Header rows: leading rows where no value column holds a number other than a year. One `CheckResult` per value column per total row. Non-empty unparseable text in a value column fails that column.

The walk down each value column (blank cells add nothing):

```python
pending, subtotals = [], []
for row, label, value in column:            # value: Decimal | None
    if not is_total(label):
        if value is not None: pending.append(value)
        continue
    if value is None:                       # total cell blank
        report(UNVERIFIED); subtotals.append(sum(pending)); pending = []
        continue
    # a stated total with nothing to add must still be compared (lost column)
    if (pending or not subtotals) and abs(sum(pending) - value) <= tolerance:
        report(PASSED); subtotals.append(value)
    elif subtotals and abs(sum(subtotals) + sum(pending) - value) <= tolerance:
        report(PASSED); subtotals = [value]
    else:
        report(FAILED); subtotals.append(value)
    pending = []
if pending: report(UNVERIFIED)              # rows with no total after them
```

- [ ] **Step 4: Run** the same command · Expected: PASS
- [ ] **Step 5: Commit** `feat: catch dropped numbers with statement total rules`

### Task 6: Invoice total rules

**Files:**
- Modify: `src/ingest/checks.py`
- Test: `tests/test_checks_invoice.py`

**Interfaces:**
- Consumes: `CheckStatus`, `CheckResult`, `table_status`
- Produces: `check_invoice(table: Table, tolerance: Decimal = Decimal("0.05")) -> list[CheckResult]` with rules `lines_subtotal` and `grand_total`

Amount column: the last heading containing `amount`, `amaun` or `jumlah`, otherwise the last column. Subtotal row: `subtotal`, `sub-total`, `jumlah kecil`. Grand total row: `grand total`, `total`, `jumlah`. Between them, adjustment rows (`sst`, `gst`, `tax`, `cukai`, `service charge`, `rounding`, `pembundaran`) are added and `discount` / `diskaun` is subtracted whatever its sign. Without a subtotal row, compare the grand total with lines plus adjustments. A missing stated figure is `UNVERIFIED`.

- [ ] **Step 1: Write the failing tests**

```python
T = Table([["No", "Description", "Qty", "Unit Price (RM)", "Amount (RM)"],
           ["1", "Kertas A4", "2", "10.00", "20.00"], ["2", "Toner", "1", "150.00", "150.00"],
           ["3", "Cable", "3", "10.00", "30.00"], ["", "Subtotal", "", "", "200.00"],
           ["", "SST 8%", "", "", "16.00"], ["", "Grand Total", "", "", "216.00"]])
# status(t) = table_status(check_invoice(t)); edit() as in the statement tests

def test_correct_invoice_passes():
    assert status(T) is CheckStatus.PASSED

@pytest.mark.parametrize("row", [1, 2, 3, 5])
def test_catches_dropped_amount(row):
    assert status(edit(T, row, 4, "")) is CheckStatus.FAILED

@pytest.mark.parametrize("row", [1, 2, 3, 5])
def test_catches_dropped_row(row):
    assert status(Table(T.rows[:row] + T.rows[row + 1:])) is CheckStatus.FAILED

@pytest.mark.parametrize("row", [4, 6])
def test_dropped_stated_total_is_not_passed(row):
    assert status(edit(T, row, 4, "")) is CheckStatus.UNVERIFIED

def test_discount_is_subtracted():
    t = Table(T.rows[:5] + [["", "Diskaun", "", "", "20.00"], ["", "Total", "", "", "180.00"]])
    assert status(t) is CheckStatus.PASSED
```

- [ ] **Step 2: Run** `uv run pytest tests/test_checks_invoice.py -v` · Expected: FAIL
- [ ] **Step 3: Implement** `check_invoice`
- [ ] **Step 4: Run** `uv run pytest -m "not slow" -v` · Expected: PASS
- [ ] **Step 5: Commit** `feat: add invoice total rules`

### Task 7: Statuses in output and in the report

**Files:**
- Modify: `src/ingest/checks.py`, `src/ingest/cli.py`, `src/ingest/evaluate.py`
- Test: `tests/test_status.py`

**Interfaces:**
- Produces: `check_document(doc: ParsedDocument, doc_type: Literal["invoice", "statement"]) -> tuple[str, list[list[CheckResult]]]`; status is `low_confidence` if any table failed, else `unverified` if any table is unverified or there are no tables, else `verified`
- Produces: `ingest parse` gains `--type invoice|statement`; the JSON gains `status` and `checks`. Without `--type` the status is `unverified`.
- Produces: report `summary` gains `statuses` (count of each) and `verified_but_wrong` (verified cases with any wrong cell ÷ verified cases; `None` if there are none)

With no fallback yet, a failed check goes straight to `low_confidence`.

- [ ] **Step 1: Write the failing tests**

```python
def doc(tables):
    return ParsedDocument("x.pdf", "", tables, 1, {}, 0.0)

GOOD = Table([["", "2025"], ["a", "10"], ["b", "20"], ["Total", "30"]])
BAD = Table([["", "2025"], ["a", "10"], ["b", ""], ["Total", "30"]])

@pytest.mark.parametrize("tables,expected", [
    ([GOOD], "verified"), ([GOOD, BAD], "low_confidence"), ([], "unverified")])
def test_document_status(tables, expected):
    assert check_document(doc(tables), "statement")[0] == expected

def test_report_counts_verified_but_wrong(tiny_dataset):
    # tiny_dataset truth is [["", "2025"], ["a", "11"], ["b", "19"], ["Total", "30"]]
    report = evaluate(tiny_dataset, parser=lambda path: doc([GOOD]))
    assert report["summary"]["statuses"]["verified"] == 1
    assert report["summary"]["verified_but_wrong"] == 1.0
```

- [ ] **Step 2: Run** `uv run pytest tests/test_status.py -v` · Expected: FAIL
- [ ] **Step 3: Implement** the wiring
- [ ] **Step 4: Run** `uv run pytest -v` · Expected: PASS
- [ ] **Step 5: Re-measure**

Run: `uv run ingest evaluate data/synthetic --out out/checked.json`
Expected: report includes `statuses` and `verified_but_wrong`. Add both, and the known limits above, to `docs/results/baseline.md`.

- [ ] **Step 6: Commit** `feat: report verification status`
