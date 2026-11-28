# Invoice Checking Revision Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Invoices of varied layouts are labelled by a local model, copied and checked by code, and output in one standard form.

**Architecture:** A new package `ingest.invoice` works on our `Table` type. The model only picks from fixed lists (`ask(prompt, schema) -> dict`), so every other step is testable without a GPU. All values are copied from table cells.

**Tech Stack:** Python 3.12, `uv`, pytest, standard library, llama.cpp b12823 with Qwen3.5 4B (installed by `scripts/setup_models.py`).

**Spec:** `docs/superpowers/specs/2026-11-28-invoice-checking-design.md`

## Global Constraints

- Free and local only. No new dependencies.
- The model never returns a value that is stored, except choosing the vendor and customer phrase, accepted only if it appears word for word.
- No word or value from any sample invoice is special-cased. The public repo gets invented names only; the owner's files are never committed.
- Tolerance `Decimal("0.01")` for a single line, `Decimal("0.05")` for sums. Money is `Decimal`, rounded half up to 0.01.
- Statuses: `verified`, `unverified`, `low_confidence`. A figure no check confirmed means not `verified`.
- Server on `127.0.0.1`, `-ngl 99 -np 1 -c 8192 --reasoning off`, temperature 0, one model on the GPU at a time.
- Statement checking (`check_statement`) must not change.
- Unit tests need no GPU. Tests that do are marked `slow`.

## Review Focus

1. Model not installed or fails to start: `parse` still writes its output, `unverified`, with the reason. (Task 6)
2. No totals box and no totals under the items: `unverified`, never `verified`. (Task 5)
3. Tax-inclusive prices (net plus tax does not rebuild the total): not `verified`. (Task 5)
4. A table too long for the model's context: labelled in batches, no row lost. (Task 2)
5. The model returns truncated or invalid JSON: `ModelError`, then `unverified`. (Task 1)

## File Structure

```
src/ingest/llm.py              start the model, ask constrained questions
src/ingest/invoice/labels.py   prompts and labels
src/ingest/invoice/items.py    item tables → items, section subtotals
src/ingest/invoice/totals.py   totals chain
src/ingest/invoice/verify.py   checks, coverage, status
src/ingest/invoice/form.py     standard form
tests/invoice_fixture.py       the invented invoice and its labels
```

Each task is one branch and PR, closing its issue.

---

### Task 1: Local model client (#20)

**Files:** Create `src/ingest/llm.py`; Test `tests/test_llm.py`

**Interfaces:**
- Produces: `class ModelError(Exception)`; `Ask = Callable[[str, dict], dict]`
- Produces: `model_home(env: Mapping[str, str] = os.environ) -> Path` (`INGEST_HOME`, else `%LOCALAPPDATA%\ingest`; matches `scripts/setup_models.default_home`)
- Produces: `LocalModel(home: Path | None = None, popen=subprocess.Popen, timeout: float = 300)`: context manager; `.ask(prompt: str, schema: dict) -> dict`

`llama-server.exe` is at `home/llama.cpp-b12823/`, the model at `home/models/qwen3.5-4b/model.gguf`. Use a free port. Requests go to `/v1/chat/completions` with `temperature` 0, `max_tokens` 4000, `chat_template_kwargs: {"enable_thinking": false}` and `response_format: {"type": "json_schema", "json_schema": {"name": "r", "schema": schema}}`. Server output goes to `home/logs/pipeline.log`.

- [ ] **Step 1: Write the failing tests** (a fake `popen`; a local `http.server` thread stands in for the server's replies)

```python
def test_missing_model_is_model_error(tmp_path):
    with pytest.raises(ModelError, match="setup_models"):
        with LocalModel(tmp_path):
            pass

def test_server_that_exits_is_model_error(installed_home):
    with pytest.raises(ModelError, match="exited"):
        with LocalModel(installed_home, popen=Dead):
            pass

@pytest.mark.parametrize("content", ['{"a": ', "not json", ""])
def test_unreadable_answer_is_model_error(fake_server, content): ...   # ask() raises ModelError

def test_ask_sends_schema_and_returns_dict(fake_server): ...           # request has the fields above

def test_server_is_stopped_after_an_error(fake_server): ...            # kill() called when the body raises
```

- [ ] **Step 2:** `uv run pytest tests/test_llm.py -v` · Expected: FAIL
- [ ] **Step 3: Implement.** The missing-model message names `uv run python scripts/setup_models.py`.
- [ ] **Step 4:** same command · Expected: PASS
- [ ] **Step 5: Commit** `feat: add local model client`

### Task 2: Labels (#21)

**Files:** Create `src/ingest/invoice/__init__.py`, `labels.py`, `tests/invoice_fixture.py`; Test `tests/test_labels.py`

**Interfaces:**
- Consumes: `Ask`, `Table`
- Produces: `TableLabel(role: str, columns: dict[int, str], rows: list[str], fields: dict[int, str])`
- Produces: `label_tables(tables: list[Table], ask: Ask) -> list[TableLabel]`
- Roles: `line_items, totals, tax_summary, document_details, other`
- Column meanings: `description, quantity, unit_price, discount_percent, net_amount, tax_amount, line_number, product_code, unit_of_measure, tax_code, empty`
- Row kinds: `column_header, item, section_title, section_subtotal, other`
- Detail fields: `invoice_number, invoice_date, due_date, currency, po_number, other`

Prompts (these wordings were measured; keep them):

- Role: `Here is one table taken from an invoice:\n\n{rows}\n\nFirst describe in one sentence what its rows contain. Then choose its kind:\n- line_items: a list of products or services, each with quantity and price\n- totals: summary amounts such as subtotal, freight, tax, total, balance due\n- tax_summary: one row per tax code with taxable amount and rate\n- document_details: invoice number, dates, payment terms, references (no money)\n- other` with schema `{description, role}`. `{rows}` is `row i: [j] cell | ...`, cells cut to 60 characters, a row whose cells are all identical written once.
- Columns: `These are the columns of an invoice's item table. For each column, say what it holds. A column holding quantity and unit together counts as quantity.\n\ncolumn_0: heading '#'; example values: 1 ; 2 ...` (up to four non-collapsed data rows), schema with one required property per column.
- Rows: `Rows of an invoice's item table:\n\nrow 0: ...\n\nClassify every row.\ncolumn_header = the column titles; item = one billed line, starting with its line number; section_heading = a title for a group, with no amount; section_subtotal = a group's sum.` (distinct cells only, cut to 50), schema: array of `{row, starts_with, kind}`; at most 25 rows per call. Map `section_heading` to `section_title`.
- Detail fields: for a `document_details` table, one call: for each row, copy its label and choose a field.

`tests/invoice_fixture.py` provides `TABLES` (a `list[Table]`) and `LABELS` (the correct `list[TableLabel]`), imitating Docling: the title row `GOODS` repeated in every cell, and one section subtotal collapsed as `Section subtotal - Goods 330.00` in every cell.

```
Table 0 (page 1, items)  # | SKU | Description | Qty UoM | Unit Price | Disc % | Net Amt | Tax | Tax Amt
  GOODS
  1 | A-1 | Widget | 2 unit | 100.00 | 10% | 180.00 | SR | 14.40
  2 | A-2 | Bracket | 3 pcs | 50.00 | - | 150.00 | SR | 12.00
  Section subtotal - Goods 330.00
Table 1 (page 2, items, same headings)
  LABOUR
  3 | S-1 | Installation | 4 day | 200.00 | - | 800.00 | SV | 48.00
  4 | C-1 | Credit for return | (1) pcs | 30.00 | - | (30.00) | SR | (2.40)
  "" | "" | Section subtotal - Labour | ... | 770.00 (under Net Amt)
Table 2 (details)   Invoice No. | EX-001   (header row)   Invoice Date | 1 Jan 2030   Currency | MYR
Table 3 (tax)       Code | Description | Taxable | Rate | Tax
  SR | Sales tax | 300.00 | 8% | 24.00        SV | Service tax | 850.00 | 6% | 51.00
Table 4 (totals, no header)
  Gross before discounts 1,120.00 | Less discounts (20.00) | Net 1,100.00 | Freight 50.00 |
  Insurance 10.00 | Total tax 75.00 | Rounding 0.02 | TOTAL PAYABLE (MYR) 1,235.02 |
  Deposit received (200.00) | AMOUNT DUE 1,035.02
```

- [ ] **Step 1: Write the failing tests** with a scripted `ask` that answers by schema.

```python
def test_labels_each_kind_of_table():
    got = label_tables(TABLES, scripted(LABELS))
    assert [t.role for t in got] == ["line_items", "line_items", "document_details", "tax_summary", "totals"]
    assert got[0].columns[6] == "net_amount" and got[0].rows == LABELS[0].rows

def test_only_item_tables_get_column_and_row_questions(): ...   # count calls per role

def test_long_table_is_labelled_in_batches_without_losing_rows():
    table = Table([HEADER] + [item_row(i) for i in range(1, 61)])
    got = label_tables([table], recording)
    assert recording.row_calls == 3 and len(got[0].rows) == 61

@pytest.mark.slow
def test_real_model_finds_the_item_tables():
    with LocalModel() as model:
        got = label_tables(TABLES, model.ask)
    assert [t.role for t in got][:2] == ["line_items", "line_items"]
```

- [ ] **Step 2:** `uv run pytest tests/test_labels.py -v -m "not slow"` · Expected: FAIL
- [ ] **Step 3: Implement.** A row the model skips is `other`.
- [ ] **Step 4:** same command · Expected: PASS; then `uv run pytest tests/test_labels.py -m slow` · Expected: PASS
- [ ] **Step 5: Commit** `feat: label invoice tables with the local model`

### Task 3: Items (#22)

**Files:** Create `src/ingest/invoice/items.py`; Test `tests/test_items.py`

**Interfaces:**
- Consumes: `Table`, `TableLabel`, `parse_number`
- Produces: `Item(line, sku, description, section, uom, tax_code: str | None; qty, unit_price, discount_pct, net_amount, tax_amount: Decimal | None; source: tuple[int, int])`
- Produces: `Subtotal(stated: Decimal | None, items: list[int], source: tuple[int, int])`
- Produces: `Items(items: list[Item], subtotals: list[Subtotal], trailing: list[tuple[str, Decimal | None]], unreadable: list[tuple[int, int, str]], notes: list[str])`
- Produces: `read_items(tables: list[Table], labels: list[TableLabel]) -> Items`

Rules:
- A collapsed row (all cells identical) is a section title if it ends in no number, otherwise a subtotal with that trailing number.
- A row with numbers in the quantity, price and net columns is an item, whatever the label says. A non-item row with one money figure is a subtotal of the items since the previous subtotal.
- `2 unit` → qty 2, uom `unit`. `(1) pcs` → −1. `-` discount → 0. `10%` → 10.
- Columns: accept the model's quantity, price, discount and net columns if `qty × price × (1 − disc/100) = net` (±0.01) holds on more than half the rows. Otherwise try every assignment of the numeric columns and take the one holding on most rows, preferring the model's choices on ties. If none passes half, keep the model's choice. Record any change in `notes`.
- No column labelled `description`: take the text column with the longest average value.
- `trailing`: rows after the last item that are not its section's subtotal, as (label, figure). They serve as totals when there is no totals table.

- [ ] **Step 1: Write the failing tests**

```python
def test_reads_items_across_both_pages():
    got = read_items(TABLES, LABELS)
    assert [i.line for i in got.items] == ["1", "2", "3", "4"]
    assert [i.section for i in got.items] == ["GOODS", "GOODS", "LABOUR", "LABOUR"]
    assert (got.items[3].qty, got.items[3].net_amount, got.items[3].uom) == (D("-1"), D("-30.00"), "pcs")
    assert [(s.stated, s.items) for s in got.subtotals] == [(D("330.00"), [0, 1]), (D("770.00"), [2, 3])]

def test_wrong_column_labels_are_corrected_by_arithmetic():
    wrong = relabel(LABELS, 0, {4: "net_amount", 6: "unit_price"})
    got = read_items(TABLES, wrong)
    assert got.items[0].net_amount == D("180.00") and got.notes

def test_missing_description_label_uses_longest_text_column(): ...   # column 2 relabelled product_code

def test_item_labelled_as_something_else_is_still_an_item(): ...

def test_unreadable_figure_is_reported():
    got = read_items(edit(TABLES, 0, 2, 6, "18O.00"), LABELS)
    assert got.unreadable == [(0, 2, "18O.00")]

def test_totals_under_the_items_become_trailing_rows(): ...   # generated layout: Subtotal, SST 8%, Grand Total
```

- [ ] **Step 2:** `uv run pytest tests/test_items.py -v` · Expected: FAIL
- [ ] **Step 3: Implement**
- [ ] **Step 4:** same command · Expected: PASS
- [ ] **Step 5: Commit** `feat: read invoice items across tables`

### Task 4: Totals (#23)

**Files:** Create `src/ingest/invoice/totals.py`; Test `tests/test_totals.py`

**Interfaces:**
- Consumes: `Item`, `CheckResult`, `CheckStatus`
- Produces: `Totals(gross, discounts, net_total, total_tax, rounding, invoice_total, deposit, balance_due: Decimal | None; charges: list[tuple[str, Decimal]])`
- Produces: `find_totals(rows: list[tuple[str, Decimal | None]], items: list[Item], tax_amounts: list[Decimal]) -> tuple[Totals, list[CheckResult]]`, `tax_amounts` being the tax summary's tax column, or empty

Algorithm (position and sums, no word lists):

```python
S = sum(item.net_amount)
anchor = first row i with value ≈ S                      # none: net_total UNVERIFIED, stop
before = rows[:anchor]                                   # two rows: [gross, discounts]
    # gross ≈ Σ round(qty × price) and gross + discounts ≈ S, else FAILED; any other non-zero count: UNVERIFIED
j = first j >= anchor + 2 with value[j] ≈ S + sum(values[anchor+1:j])
    # else anchor + 1 if value[anchor+1] ≈ S; else invoice_total UNVERIFIED, stop
between = rows[anchor+1:j]
total_tax = the row ≈ sum(tax_amounts), or ≈ sum(item.tax_amount) when there is no summary
rounding  = a remaining row after total_tax with abs(value) <= 0.05
charges   = the rest, with their printed labels
after = rows[j+1:]                                       # non-empty: value[j] + sum(after[:-1]) ≈ after[-1], else FAILED
deposit = sum(after[:-1]); balance_due = after[-1]
```

A blank value in any row is `UNVERIFIED`.

- [ ] **Step 1: Write the failing tests** (`rows`, `items` from the fixture; `tax_amounts = [24.00, 51.00]`)

```python
def test_fixture_totals_chain_passes():
    totals, checks = find_totals(rows, items, tax_amounts)
    assert {c.status for c in checks} == {CheckStatus.PASSED}
    assert (totals.net_total, totals.total_tax, totals.rounding) == (D("1100.00"), D("75.00"), D("0.02"))
    assert [v for _, v in totals.charges] == [D("50.00"), D("10.00")]
    assert (totals.invoice_total, totals.deposit, totals.balance_due) == (D("1235.02"), D("-200.00"), D("1035.02"))

def test_labels_do_not_matter():
    assert find_totals([("x", v) for _, v in rows], items, tax_amounts)[0].invoice_total == D("1235.02")

@pytest.mark.parametrize("index", range(10))
def test_changing_any_total_is_never_all_passed(index):
    _, checks = find_totals(bump(rows, index, D("1.00")), items, tax_amounts)
    assert any(c.status is not CheckStatus.PASSED for c in checks)

def test_totals_under_items():
    rows = [("Subtotal", D("100")), ("SST 8%", D("8")), ("Grand Total", D("108"))]
    totals, checks = find_totals(rows, one_item(net="100", tax=None), [])
    assert totals.invoice_total == D("108") and all(c.status is CheckStatus.PASSED for c in checks)

def test_no_rows_is_unverified(): ...
```

With no tax figures anywhere, a single in-between row that makes the sum work is `total_tax`.

- [ ] **Step 2:** `uv run pytest tests/test_totals.py -v` · Expected: FAIL
- [ ] **Step 3: Implement**
- [ ] **Step 4:** same command · Expected: PASS
- [ ] **Step 5: Commit** `feat: find invoice totals by position and sums`

### Task 5: Checks, coverage and status (#24)

**Files:** Create `src/ingest/invoice/verify.py`; Test `tests/test_verify.py`

**Interfaces:**
- Consumes: Tasks 2–4
- Produces: `TaxRow(code: str, taxable, rate, tax: Decimal | None)`
- Produces: `InvoiceResult(status: str, items: Items, totals: Totals, tax_summary: list[TaxRow], checks: list[CheckResult], unconfirmed: list[str])`
- Produces: `verify_invoice(tables: list[Table], labels: list[TableLabel]) -> InvoiceResult`

Rules:
- Tax summary columns are found by code: the rate column holds percentages; of the two money columns the larger is taxable.
- `line_net`: qty × price × (1 − disc) ≈ net. `line_tax`: net × the code's rate ≈ tax. `section_subtotal`. `line_numbers`: consecutive integers. `unreadable`: failed.
- `tax_taxable`: taxable ≈ that code's item nets plus some subset of charges (try subsets; more than 6 charges: nets only). `tax_rate`: taxable × rate ≈ tax (±0.05). `tax_total` comes from `find_totals`.
- Totals rows come from the `totals` table, else from `items.trailing`.
- Coverage: every figure in item rows, subtotals, totals rows and tax summary must be part of a passing check; list the others in `unconfirmed`.
- Status: any failed → `low_confidence`; else any unverified, anything unconfirmed, or no items → `unverified`; else `verified`.

- [ ] **Step 1: Write the failing tests**

```python
def test_fixture_is_verified():
    result = verify_invoice(TABLES, LABELS)
    assert result.status == "verified" and result.unconfirmed == []

@pytest.mark.parametrize("table,row,column", list(figure_cells(TABLES, LABELS)))
def test_changing_any_figure_is_not_verified(table, row, column):
    assert verify_invoice(bump_cell(TABLES, table, row, column), LABELS).status != "verified"

@pytest.mark.parametrize("table,row", [(0, 2), (0, 3), (1, 2), (1, 3)])
def test_removing_any_line_is_not_verified(table, row): ...

def test_without_totals_is_unverified():
    assert verify_invoice(TABLES[:4], LABELS[:4]).status == "unverified"

def test_tax_inclusive_prices_are_not_verified(): ...   # totals where net total already includes tax

def test_no_item_table_is_unverified(): ...
```

`figure_cells` yields each cell holding a quantity, price, discount, money or rate; `bump_cell` adds 1 to it, keeping its format (for a collapsed row, in every cell; for `-`, writes `1%`).

- [ ] **Step 2:** `uv run pytest tests/test_verify.py -v` · Expected: FAIL
- [ ] **Step 3: Implement.** If a mutation test shows a figure that can change unnoticed, fix the coverage rule, not the test.
- [ ] **Step 4:** same command · Expected: PASS
- [ ] **Step 5: Commit** `feat: verify invoices across the whole document`

### Task 6: Standard form and wiring (#25)

**Files:** Create `src/ingest/invoice/form.py`; Modify `src/ingest/checks.py`, `cli.py`, `evaluate.py`; Delete `tests/test_checks_invoice.py`; Test `tests/test_form.py`, `tests/test_status.py`

**Interfaces:**
- Produces: `standard_form(doc: ParsedDocument, labels: list[TableLabel], result: InvoiceResult, ask: Ask) -> dict` with keys `document, line_items, totals, charges, tax_summary, status, checks, unconfirmed`, fields named as in the spec. Money is written as a string (`"1235.02"`).
- Produces: `process_invoice(doc: ParsedDocument, ask: Ask) -> dict`
- Changes: `check_document(doc, doc_type, ask: Ask | None = None)` keeps its return type; for invoices it uses `verify_invoice`, and without `ask` returns `("unverified", [[...reason]])`. `check_invoice` and its patterns are removed.

`document` fields come from the details table by the model's field labels. `vendor` and `customer`: ask for the exact phrase from the first 1,500 characters of the Markdown; store it only if it occurs there word for word, else `None`.

`ingest parse --type invoice` starts `LocalModel`, writes `<stem>.invoice.json` beside the existing files and puts the status in the main JSON. `ModelError` gives `unverified` with the reason and exit code 0. `evaluate` starts one model for all invoice cases; statement cases need none.

- [ ] **Step 1: Write the failing tests**

```python
def test_standard_form_holds_only_printed_values():
    form = process_invoice(fixture_doc(), scripted(LABELS))
    assert form["status"] == "verified"
    assert form["document"]["invoice_number"] == "EX-001"
    expected = {"section": "GOODS", "qty": "2", "net_amount": "180.00"}
    assert expected.items() <= form["line_items"][0].items()
    assert form["totals"]["balance_due"] == "1035.02"

def test_vendor_not_in_the_text_is_dropped(): ...

def test_parse_without_model_writes_unverified_with_reason(tmp_path, monkeypatch):
    # LocalModel raises ModelError("not installed")
    assert cli.main(["parse", "x.pdf", "--type", "invoice", "--out", str(tmp_path)]) == 0
    written = json.loads((tmp_path / "x.json").read_text(encoding="utf-8"))
    assert written["status"] == "unverified" and "not installed" in str(written["checks"])
```

- [ ] **Step 2:** `uv run pytest tests/test_form.py tests/test_status.py -v` · Expected: FAIL
- [ ] **Step 3: Implement and remove the old invoice rules**
- [ ] **Step 4:** `uv run pytest` · Expected: PASS, including every statement test unchanged
- [ ] **Step 5: Commit** `feat: write the standard invoice form`

### Task 7: Acceptance and documentation (#26)

**Files:** Create `docs/results/invoice-checking.md`; Modify `README.md`

- [ ] **Step 1: Run the owner's sample** (local only, from `data/private/` or `out/`)

Run: `uv run ingest parse <sample.pdf> --type invoice --out out/acceptance`
Expected: `verified`; every line item and total equals the printed page. Record time and GPU peak.
If not `verified`, find the cause and fix it generally with a new test using invented data. Do not special-case the sample.

- [ ] **Step 2: Corrupt copies.** In the parsed tables of the sample, change each figure and remove each line in turn, reusing the saved labels. Expected: never `verified`. Keep the script out of git.
- [ ] **Step 3: Generated set.** `uv run ingest evaluate data/synthetic --out out/revised.json` · Expected: statement results as before; invoice statuses and `verified_but_wrong` recorded.
- [ ] **Step 4: Document** the results (no names or figures from the sample), the limits from the spec, and in the README that invoice checking needs `scripts/setup_models.py`.
- [ ] **Step 5: Commit** `docs: record invoice checking results`

**Not part of this plan:** held-out invoices from other suppliers (run once the owner supplies them), and the LLM comparison.
