# Invoice checking, revision 2: design

Date: 2026-11-28
Status: approved by the owner
Replaces the invoice parts of `2026-11-28-document-ingestion-design.md`. Statement checking is unchanged.

Items marked **(proposed)** are the builder's choices. Change any of them.

## Why

A real two-page invoice was read correctly but marked `low_confidence`, and no total was actually compared. The rules assume one table, fixed heading words and no section rows. They were tested only on invoices generated to those same assumptions.

## Goals

- That sample invoice comes out `verified`, with its line items and totals correct.
- A deleted line or a wrong figure on it is not `verified`.
- A small local model says what tables, columns and rows are. Code copies every value and does all checking.
- Keep each item's section (for later inventory use) and every printed number (for reporting).
- Produce one standard form whatever the layout.

Not in this change: database, reports, inventory checks, retry with the vision model, and statements.

## Approaches

| Approach | Trade-off |
|---|---|
| More word lists and arithmetic guessing, no model | Fast, no GPU, but each new layout tends to break it |
| **Model labels, code copies and checks (chosen)** | Copes with new wording. Slower, needs the GPU, and depends on label quality |
| Vision model writes the whole result | Least code, but it writes the digits itself |
| Model also judges correctness | Rejected: in testing it missed every changed digit and raised a false alarm on a correct invoice |

The owner chose the second.

## Evidence so far

Qwen3.5 4B on a GTX 1060 6 GB, one invoice, prompts adjusted on that same invoice:

| Labelled | Correct |
|---|---|
| Kind of table | 5 of 5 |
| Item columns | 17 of 18 |
| Item rows | 27 of 28 |
| Meaning of totals rows | 2 of 10 |

About 80 seconds per invoice, about 5.3 GB of GPU memory. With correct labels, every sum on the invoice holds.

## How it works

```
PDF → Docling → model labels → code copies values → code checks → standard form + status
```

### 1. Model labels

- **Each table:** line items, totals, tax summary, document details, or other.
- **Item tables:** what each column holds, and whether each row is the heading row, an item, a section title or a section subtotal.
- **Document details:** which field each label stands for.

The model chooses from fixed lists and never returns a value that is stored.

### 2. Code confirms the labels

Labels are treated as suggestions. **(proposed)**

- Quantity, unit price, discount and net columns must satisfy `quantity × price × (1 − discount) = net` on most item rows. If the model's choice does not, code tries the other numeric columns.
- A row with figures in the item columns is an item, whatever it was called.
- Item tables with the same columns are joined across pages.

Disagreements are recorded in the output.

### 3. Totals are found by position and sums

The model is weak here, so code does it, without word lists **(proposed)**:

- the totals row equal to the sum of item net amounts is the **net total**;
- rows above it must reconcile gross and discounts to it;
- the first later row equal to net total plus every row in between is the **invoice total**; those in-between rows are kept as charges with their printed labels;
- rows after it must add to the final **balance due**.

An invoice arranged differently stays `unverified`.

### 4. Checks

Tolerance 0.01 for a single line, 0.05 for sums.

- Each line: quantity × price less discount = net; net × rate = tax.
- Each section: items add up to its subtotal.
- All items add up to the net total.
- The totals chain above.
- Tax summary: taxable amount per code = that code's lines, plus any charges taxed at that code; tax per code = taxable × rate; taxes add up to total tax.
- Line numbers, where printed, have no gaps.

### 5. Status

| Status | Meaning |
|---|---|
| `verified` | Nothing failed, and every figure in the item tables, totals and tax summary took part in a passing check |
| `low_confidence` | A check failed |
| `unverified` | Nothing failed, but some figure could not be confirmed, or the model was unavailable |

`verified` says nothing about text: descriptions, codes, names, dates and reference numbers are not checked.

### 6. Standard form

```
document:   invoice_number, invoice_date, due_date, currency, po_number, vendor, customer
line_items: line, sku, description, section, qty, uom, unit_price, discount_pct,
            net_amount, tax_code, tax_amount
totals:     gross, discounts, net_total, total_tax, rounding, invoice_total,
            deposit, balance_due
charges:    [label, amount]
tax_summary, status, checks
```

- Only printed values are stored. A missing field is empty, never guessed.
- Extra description lines stay inside `description`, because Docling merges them.
- Figures that appear only in running text, such as an early payment discount, are not extracted.
- `vendor` and `customer` come from page text: the model picks a phrase and code accepts it only if it appears word for word. **This is untested.**

### Running the model

Qwen3.5 4B, installed by `scripts/setup_models.py`, started by the pipeline on `127.0.0.1` and stopped afterwards. It cannot share the card with the vision model. If it cannot start, the result is `unverified` with the reason.

## How we will know it works

- The sample invoice, run locally: `verified`; every line item and total matches the printed page. The sample's answer file disagrees with the printed tax summary for one code; the page is treated as correct.
- On that invoice, changing any one figure by more than the tolerance, or removing any line, gives a status other than `verified`.
- Automated tests use a recreated invoice with invented names and saved model answers, so they need no GPU. The owner's file is not committed.
- No word or value from the sample appears as a special case in the code.

**One invoice cannot show that this works generally.** Two or three invoices from other suppliers, not looked at until the work is done, are needed for an honest measure.

## Known limits

- Two errors that cancel out, or a change within tolerance, are not caught.
- Tax-inclusive prices, invoice-level discounts placed elsewhere, and multiple currencies are not handled.
- A table Docling reads badly stays bad until the vision retry exists.

## Open question for the owner

Should the later vision retry run on `unverified` results as well as `low_confidence`? It does not block this change.

## After this

A separate plan will compare this pipeline with uploading the same invoices straight to an LLM, on correct fields, unflagged wrong values, time and cost.
