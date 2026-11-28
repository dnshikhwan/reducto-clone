# Invoice Dashboard Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** A local web dashboard where the owner uploads an invoice and sees what is not found, does not add up or could not be checked, beside the source page.

**Architecture:** FastAPI in `src/ingest/web/` serves an API and the static export of a Next.js app in `web/`. One worker thread takes jobs from SQLite, runs Docling and the invoice pipeline, and holds the model while work remains. All finding, outcome and highlight logic is Python; the browser only displays it.

**Tech Stack:** Python 3.12, `uv`, pytest, FastAPI, Uvicorn, python-multipart, SQLite, pypdfium2, Pillow; Next.js (static export), TypeScript, shadcn, Tailwind CSS, Vitest.

**Spec:** `docs/superpowers/specs/2026-11-28-dashboard-design.md`

## Start gate

**Approved by the owner.** Build it in one session, doing the tasks in order, with one review at the end. Keep everything local; do not push unless the owner asks.

**Do not start until issue #25 is merged.** Branch from the latest `origin/main`. This plan was written when only #20 and #21 were merged; Task 1 reconciles it with the code. Where merged code already does something here, use it and do not build it twice.

## Global Constraints

- Free and local only. Check the licence of every new direct dependency against the spec's table; stop and ask if one is not listed there.
- The server binds to `127.0.0.1`, port 8000 by default. There is no option to change the address.
- One job runs at a time; one model on the GPU at a time.
- Upload: PDF, PNG or JPEG judged by content, at most 50 MB (52,428,800 bytes).
- Required fields: `document.invoice_number`, `document.invoice_date`, `document.vendor`, `totals.invoice_total`. Optional, shown but never counted: `document.po_number`.
- Findings headings, exactly: `Not found`, `Doesn't add up`, `Couldn't be checked`.
- Figure outcomes, shown with symbol and word: `passed`, `failed`, `not checked`; an empty field is `not found` only if the model ran.
- Job data lives in `model_home()/jobs`, never in the repository. Tests and fixtures use invented data only.
- The browser loads nothing from outside `127.0.0.1`: no CDN, no web fonts, no analytics. Next.js telemetry off.
- Existing JSON keys keep their meaning; statement checking does not change.
- Python tests need no GPU. Tests that run Docling or a model are marked `slow`.
- Node.js 20.9 or later, to build only.
- Local commits per task. Push or open a PR only if the owner has asked.

## Review Focus

1. A result that is not `verified` but has no failed or unrun check (no item table, say): never "Nothing to check". (Task 2)
2. Ctrl+C or closing the server mid-job: `llama-server` is killed and the job shows "interrupted", not a finished `unverified` result. (Task 5)
3. A rotated PDF or a phone photo with an orientation tag: highlights land on the right figures. (Task 3)
4. File names with non-ASCII characters or path parts, and the same name twice: both jobs work, nothing is written outside the job folder. (Task 6)
5. Deleting a job while its files are held open: the owner is told; no invoice is silently left on disk. (Task 4)

## File Structure

```
src/ingest/invoice/completeness.py   required and optional fields
src/ingest/web/facts.py              pipeline output → one neutral type (only file that knows the form's shape)
src/ingest/web/view.py               findings, outcomes, highlights
src/ingest/web/pages.py              page images
src/ingest/web/store.py              SQLite job records and job folders
src/ingest/web/worker.py             queue, model, pause, progress
src/ingest/web/reports.py            list and read accuracy reports
src/ingest/web/gpu.py                nvidia-smi
src/ingest/web/app.py                API, safety rules, static files
src/ingest/web/serve.py              single instance, socket, uvicorn
web/                                 Next.js app: upload and list, job, accuracy
tests/web/                           pytest
```

## Merged interfaces

Compared against `origin/main` after issues #22–#25 merged:

- **Standard form keys (`src/ingest/invoice/form.py`):**
  - `document`: `{invoice_number, invoice_date, due_date, currency, po_number, vendor, customer}`
  - `line_items`: `[{line, sku, description, section, qty, uom, unit_price, discount_pct, net_amount, tax_code, tax_amount}]`
  - `totals`: `{gross, discounts, net_total, total_tax, rounding, invoice_total, deposit, balance_due}`
  - `charges`: `[{label, amount}]`
  - `tax_summary`: `[{code, taxable, rate, tax}]`
  - `section_subtotals`: `[{stated, items}]`
  - `status`: `"verified" | "unverified" | "low_confidence"`
  - `checks`: `[{rule, status, column, row, detail, table, figures}]`
  - `unconfirmed`: `[str]`
  - `unconfirmed_sources`: `[{page, table, row, column, bbox}]`
  - `sources`: `{value_id: {page, table, row, column, bbox}}` — already populated by `standard_form` for `document.<field>` (table details), `line_items.<i>.<field>`, `section_subtotals.<i>.stated`, `totals.<field>`, `charges.<i>.amount`, and `tax_summary.<i>.<field>`. `document.vendor` and `document.customer` are not in `sources` because they come from page text.
  - `notes`: `[str]`
- **Check cells and unconfirmed cells:**
  - Each check in `form["checks"]` carries `figures` (list of `Source` dicts with `page`, `table`, `row`, `column`, `bbox`) and the stated cell in `(check["table"], check["row"], check["column"])` when all three are not `None`.
  - Unconfirmed cells are in `form["unconfirmed_sources"]` as `Source` dicts (`(s["table"], s["row"], s["column"])`).
- **Check rule names emitted by the invoice pipeline:**
  - `unreadable`, `line_net`, `line_tax`, `section_subtotal`, `line_numbers`, `tax_taxable`, `tax_rate`, `blank_total`, `net_total`, `gross`, `invoice_total`, `balance_due`, `tax_total` (plus `model` in `unavailable_form`).
- **`ModelError` propagation:**
  - `process_invoice(doc, ask)` lets `ModelError` propagate to the caller without catching it.

---

### Task 1: Reconcile with the merged pipeline and define `Facts`

**Files:**
- Create: `src/ingest/web/__init__.py`, `src/ingest/web/facts.py`, `tests/web/__init__.py`, `tests/web/fixtures.py`
- Modify as needed: `src/ingest/models.py`, `src/ingest/parse.py`, `src/ingest/invoice/form.py`
- Test: `tests/web/test_facts.py`, `tests/test_parse.py`

**Interfaces:**
- Consumes: `process_invoice(doc: ParsedDocument, ask: Ask) -> dict` (#25). From #22 as drafted: `Box(left, top, right, bottom, origin)` with `origin` `"TOPLEFT"` or `"BOTTOMLEFT"`, `Source(page, table, row, column, bbox)`, `source_of(tables, t, r, c)`, `Table.cell_boxes`, `Item.sources`, `Subtotal.stated_source`, `Items.trailing_sources`. From #24: each check lists the cells it used; each unconfirmed figure lists its cell.
- Produces:

```python
Cell = tuple[int, int, int]  # table, row, column

@dataclass(frozen=True)
class PageBox:            # fractions of the page, from the top left
    page: int; x: float; y: float; w: float; h: float

@dataclass(frozen=True)
class Value:
    id: str               # "document.po_number", "line_items.0.net_amount", "totals.invoice_total",
    text: str | None      # "charges.0.amount", "tax_summary.0.tax"
    cell: Cell | None = None
    box: PageBox | None = None

@dataclass(frozen=True)
class Check:
    rule: str
    status: str           # "passed" | "failed" | "unverified"
    detail: str
    cells: tuple[Cell, ...] = ()
    stated: Cell | None = None   # the printed result being compared

@dataclass
class Facts:
    status: str
    values: list[Value]
    checks: list[Check]
    unconfirmed: list[Cell]
    cell_boxes: dict[Cell, PageBox]
    raw_tables: list[list[list[str]]]
    model_error: str | None = None

def page_box(box: Box | None, page: int, size: tuple[float, float]) -> PageBox | None
def facts_from(doc: ParsedDocument, form: dict) -> Facts
def facts_without_model(doc: ParsedDocument, reason: str) -> Facts  # status "unverified", no values or checks
```

- [ ] **Step 1: Compare and record.** Read the merged `models.py`, `invoice/*.py`, `cli.py`, `evaluate.py`. Add a section "Merged interfaces" to this plan listing: the form's keys, how it carries sources, check cells and unconfirmed cells, every check rule name, and whether `process_invoice` lets `ModelError` propagate (the worker in Task 5 needs it to; if it does not, make it). Correct any name in later tasks. If check-to-cell links are absent, stop and tell the owner: they belong to #24.

- [ ] **Step 2: Write the failing tests.** `tests/web/fixtures.py` provides `fixture_doc()` (the tables of `tests/invoice_fixture.py`, with cell boxes, page sizes `{1: (600, 800), 2: (600, 800)}` and a text block holding the vendor name) and `fixture_form()` = `process_invoice(fixture_doc(), scripted(LABELS))`.

```python
def test_page_box_converts_both_origins():
    size = (600.0, 800.0)
    top = page_box(Box(60, 80, 120, 160, "TOPLEFT"), 1, size)
    bottom = page_box(Box(60, 720, 120, 640, "BOTTOMLEFT"), 1, size)
    assert top == bottom == PageBox(1, 0.1, 0.1, 0.1, 0.1)
    assert page_box(None, 1, size) is None

def test_every_printed_value_has_its_cell_and_box():
    facts = facts_from(fixture_doc(), fixture_form())
    values = {v.id: v for v in facts.values}
    assert values["line_items.0.net_amount"].text == "180.00"
    assert values["line_items.0.net_amount"].cell == (0, 2, 6)
    assert values["totals.invoice_total"].cell == (4, 7, 1)
    assert values["document.invoice_number"].cell == (2, 0, 1)
    assert all(v.box for v in facts.values if v.text and v.id != "document.customer")

def test_checks_point_at_their_cells():
    facts = facts_from(fixture_doc(), fixture_form())
    line = next(c for c in facts.checks if c.rule == "line_net")
    assert line.stated in line.cells and all(c in facts.cell_boxes for c in line.cells)

def test_vendor_box_is_the_text_block_with_the_phrase(): ...   # box of that block, cell None
def test_empty_field_is_a_value_without_text(): ...            # "document.po_number": text None
def test_without_model_has_tables_and_reason(): ...
```

In `tests/test_parse.py` (`slow`): a parsed document has `page_sizes` for every page and `texts` with page and box.

- [ ] **Step 3:** `uv run pytest tests/web/test_facts.py -v` · Expected: FAIL
- [ ] **Step 4: Implement.** Add to `ParsedDocument`, with empty defaults: `page_sizes: dict[int, tuple[float, float]]` (from `document.pages[n].size`) and `texts: list[TextBlock]`, `TextBlock(text: str, page: int, bbox: Box | None)` (from `document.texts`). Where the form lacks a source for a value (totals, charges, tax summary, document, vendor, customer), carry it through under a new `sources` key keyed by value id, using `source_of`. A charge or total whose source is unknown gets `cell=None`, never a guess.
- [ ] **Step 5:** `uv run pytest -m "not slow"` then `uv run pytest tests/test_parse.py -m slow` · Expected: PASS
- [ ] **Step 6: Commit** `feat: describe invoice results with their positions`

### Task 2: Required fields and the result view

**Files:**
- Create: `src/ingest/invoice/completeness.py`, `src/ingest/web/view.py`
- Test: `tests/web/test_view.py`

**Interfaces:**
- Consumes: `Facts` and friends (Task 1)
- Produces: `REQUIRED: tuple[str, ...]`, `OPTIONAL: tuple[str, ...]`; `missing_fields(values: dict[str, str | None]) -> list[tuple[str, bool]]` (id, optional)
- Produces: `build_view(facts: Facts) -> dict`:

```
{status, model_error, to_check,
 findings: {not_found: [Finding], doesnt_add_up: [Finding], couldnt_check: [Finding]},
 required:  [Value]           # the four required, then PO number
 document, totals: [Value]
 line_items: [{section, values: [Value]}]
 charges: [{label, value: Value}]
 tax_summary: [[Value]]
 raw_tables}                  # filled only when model_error is set
Finding   = {text, detail, optional, highlights: [{page, x, y, w, h, primary}]}
Value     = {id, label, text, outcome, boxes: [{page, x, y, w, h}]}
outcome   = "passed" | "failed" | "not_checked" | "not_found"
```

Rules:
- `not_found`: from `missing_fields`; a missing optional field has `optional: true` and text `PO number (optional, not counted)`. No highlights.
- `doesnt_add_up`: one per failed check. `couldnt_check`: one per unverified check, then one per unconfirmed cell not used by any failed or unverified check.
- Highlights are the check's cells; `primary` is the `stated` cell.
- Value outcome: `failed` if any check using its cell failed; else `passed` only if a passing check used it and it is not unconfirmed; else `not_checked`.
- `to_check` = entries in all three lists with `optional` false.
- If `status != "verified"` and the other two lists are empty and no unrun check explains it, add to `couldnt_check`: `No line items could be checked` when there are no line items, else `The result could not be verified`.
- With `model_error`: `not_found` empty, every field `not_checked` with no text, one `couldnt_check` finding `The model was unavailable` with the reason as detail.
- Check wording: a dict from rule name to a plain sentence naming the line where known, e.g. `Line 2: quantity × price less discount is not the net amount`; `detail` is the pipeline's own. Unknown rule: its name with underscores as spaces.

- [ ] **Step 1: Write the failing tests**

```python
def test_missing_po_number_is_listed_but_not_counted():
    view = build_view(facts_with(po_number=None))
    [finding] = view["findings"]["not_found"]
    assert finding["optional"] and "PO number" in finding["text"]
    assert view["to_check"] == 0

@pytest.mark.parametrize("field", REQUIRED)
def test_missing_required_field_is_counted(field):
    assert build_view(facts_without_value(field))["to_check"] == 1

def test_failed_check_is_listed_once_with_its_figures_highlighted():
    view = build_view(facts_from_edited(table=0, row=2, column=6, text="181.00"))
    assert view["findings"]["doesnt_add_up"]
    assert any(h["primary"] for h in view["findings"]["doesnt_add_up"][0]["highlights"])
    assert value(view, "line_items.0.net_amount")["outcome"] == "failed"

def test_names_and_dates_are_never_passed():
    view = build_view(facts_from(fixture_doc(), fixture_form()))
    assert value(view, "document.invoice_date")["outcome"] == "not_checked"
    assert value(view, "totals.invoice_total")["outcome"] == "passed"

def test_unconfirmed_figure_in_a_failed_check_is_not_repeated(): ...

@pytest.mark.parametrize("status", ["unverified", "low_confidence"])
def test_unexplained_status_is_never_nothing_to_check(status):
    view = build_view(Facts(status, all_required_values(), [], [], {}, []))
    assert view["to_check"] >= 1 and view["findings"]["couldnt_check"]

def test_no_model_never_says_not_found():
    view = build_view(facts_without_model(fixture_doc(), "not installed"))
    assert view["findings"]["not_found"] == []
    assert {v["outcome"] for v in view["required"]} == {"not_checked"}
    assert view["to_check"] == 1 and view["raw_tables"]

def test_every_rule_the_pipeline_emits_has_wording(): ...   # rule names recorded in Task 1
```

- [ ] **Step 2:** `uv run pytest tests/web/test_view.py -v` · Expected: FAIL
- [ ] **Step 3: Implement**
- [ ] **Step 4:** same command · Expected: PASS
- [ ] **Step 5: Commit** `feat: build the invoice result view`

### Task 3: Page images and accuracy reports

**Files:**
- Create: `src/ingest/web/pages.py`, `src/ingest/web/reports.py`
- Modify: `src/ingest/dataset.py:107`, `src/ingest/evaluate.py` (`evaluate`)
- Test: `tests/web/test_pages.py`, `tests/web/test_reports.py`, `tests/test_dataset.py`, `tests/test_evaluate.py`

**Interfaces:**
- Produces: `render_pages(source: Path, out_dir: Path, scale: float = 2.0) -> int` writing `1.png`, `2.png`, …; returns the page count
- Produces: `list_reports(folder: Path) -> list[dict]` (`{name, modified}`); `read_report(folder: Path, name: str) -> dict`, raising `KeyError` for a name not in the list
- Produces: `truth.json` has `"generated": true` from `make-dataset`; `evaluate` reports add `dataset` (folder name) and `generated` (bool, false when unmarked)

- [ ] **Step 1: Write the failing tests**

```python
def test_renders_every_pdf_page(two_page_pdf, tmp_path):
    assert render_pages(two_page_pdf, tmp_path) == 2
    assert {p.name for p in tmp_path.glob("*.png")} == {"1.png", "2.png"}

def test_rotated_pdf_page_is_rendered_upright(rotated_pdf, tmp_path): ...    # width > height

def test_photo_orientation_tag_is_applied(tmp_path):
    save_jpeg(tmp_path / "p.jpg", size=(200, 100), exif_orientation=6)
    render_pages(tmp_path / "p.jpg", tmp_path / "out")
    assert Image.open(tmp_path / "out" / "1.png").size == (100, 200)

def test_reports_lists_only_evaluation_reports(tmp_path): ...   # other and broken JSON ignored
@pytest.mark.parametrize("name", ["../secret.json", "nope.json", "C:/x.json"])
def test_report_name_outside_the_list_is_refused(tmp_path, name): ...        # KeyError

def test_report_says_what_was_measured(tiny_dataset):
    report = evaluate(tiny_dataset, parser=...)
    assert report["dataset"] == tiny_dataset.name and report["generated"] is False
```

`slow`: for a generated invoice, a rotated copy and an EXIF-rotated photo of it, crop the rendered page at one known cell's `PageBox` and check the cell has ink and matches the figure on the upright page. If Docling and the renderer disagree on orientation, fix it in `parse.py` or `pages.py` so both use the upright image.

- [ ] **Step 2:** `uv run pytest tests/web/test_pages.py tests/web/test_reports.py tests/test_dataset.py tests/test_evaluate.py -v -m "not slow"` · Expected: FAIL
- [ ] **Step 3: Implement.** PDFs with pypdfium2; images with Pillow and `ImageOps.exif_transpose`.
- [ ] **Step 4:** same command, then with `-m slow` · Expected: PASS
- [ ] **Step 5: Commit** `feat: render source pages and describe accuracy reports`

### Task 4: Job store

**Files:**
- Create: `src/ingest/web/store.py`
- Test: `tests/web/test_store.py`

**Interfaces:**
- Produces: `Job(id, name, suffix, state, stage, questions, queued_at, started_at, finished_at, error, status, to_check, model_error)`; `state` in `queued, running, done, failed`; `stage` in `reading, loading_model, labelling, checking` or `None`
- Produces: `JobStore(root: Path)` with `add(name, suffix, data: bytes) -> Job`, `get(id) -> Job | None`, `list() -> list[Job]` (newest first), `claim_next() -> Job | None`, `set_stage(id, stage)`, `set_questions(id, n)`, `finish(id, view: dict)`, `fail(id, error)`, `retry(id) -> bool`, `delete(id) -> bool`, `recover() -> int`, `has_queued() -> bool`, `paused` (read/write property), `folder(id) -> Path`, `view(id) -> dict | None`

Layout: `root/jobs.db`, `root/<uuid4 hex>/source<suffix>`, `pages/<n>.png`, `result.json`. A connection per call (used from several threads).

- [ ] **Step 1: Write the failing tests**

```python
def test_jobs_are_claimed_oldest_first_and_only_once(store): ...
def test_name_is_never_used_as_a_path(store):
    job = store.add("..\\..\\évil — invois.pdf", ".pdf", b"%PDF-1")
    assert store.folder(job.id).parent == store.root
    assert [p.name for p in store.folder(job.id).iterdir()] == ["source.pdf"]
def test_running_job_cannot_be_deleted(store): ...        # delete() is False
def test_delete_removes_the_files(store): ...
def test_delete_that_cannot_remove_files_keeps_the_job(store, monkeypatch):
    job = store.add("a.pdf", ".pdf", b"%PDF-1"); fail_rmtree(monkeypatch)
    with pytest.raises(OSError):
        store.delete(job.id)
    assert store.get(job.id) is not None
def test_recover_fails_interrupted_jobs(store):
    ...                                                   # running → failed, error "interrupted"
@pytest.mark.parametrize("state,model_error,allowed", [
    ("failed", None, True), ("done", "no model", True), ("done", None, False), ("running", None, False)])
def test_retry(store, state, model_error, allowed): ...   # allowed: queued again at the back, old results removed
def test_paused_survives_reopening(tmp_path): ...
```

- [ ] **Step 2:** `uv run pytest tests/web/test_store.py -v` · Expected: FAIL
- [ ] **Step 3: Implement.** `claim_next` and `delete` change state in one conditional `UPDATE`, so a job cannot be claimed and deleted at once. `finish` takes `status`, `to_check` and `model_error` from the view. A failed file removal restores the job's earlier state.
- [ ] **Step 4:** same command · Expected: PASS
- [ ] **Step 5: Commit** `feat: store dashboard jobs`

### Task 5: Worker

**Files:**
- Create: `src/ingest/web/worker.py`
- Test: `tests/web/test_worker.py`

**Interfaces:**
- Consumes: `JobStore`, `render_pages`, `facts_from`, `facts_without_model`, `build_view`, `LocalModel`, `parse_file`, `build_converter`, `process_invoice`
- Produces: `Worker(store, model_factory=LocalModel, parse=parse_file, process=process_invoice, render=render_pages)` with `step() -> bool` (run at most one job; unload when there is nothing to do), `start()`, `stop()`, `wake()`, `model_state -> "not_loaded" | "loading" | "loaded"`

- [ ] **Step 1: Write the failing tests** (fake model that records enter and exit; no threads, call `step()`)

```python
def test_model_is_loaded_once_for_a_queue_and_unloaded_after(worker, store, models):
    add(store, 2)
    while worker.step(): pass
    assert (models.entered, models.exited) == (1, 1)

def test_pause_finishes_the_running_job_then_unloads(worker, store, models):
    add(store, 2)
    worker_pauses_during_processing(store)
    worker.step(); worker.step()
    assert [j.state for j in reversed(store.list())] == ["done", "queued"] and models.exited == 1

def test_missing_model_gives_a_done_job_with_reason_and_tables(...):
    ...   # ModelError on enter → state done, status unverified, model_error set, view raw_tables

def test_model_dying_mid_job_loads_a_fresh_one_next_time(...): ...
def test_unreadable_file_fails_the_job(...): ...                    # ParseError → failed with message
def test_any_other_error_fails_the_job_and_the_queue_continues(...): ...
def test_stages_and_question_count_are_recorded(...): ...           # reading, loading_model, labelling, checking

def test_stopping_mid_job_kills_the_model_and_records_no_result(worker, store, models):
    process_blocks_until_stop(worker)
    worker.start(); wait_for_state(store, "running"); worker.stop()
    assert models.exited == 1
    [job] = store.list()
    assert job.state == "running" and store.view(job.id) is None
    assert store.recover() == 1
```

- [ ] **Step 2:** `uv run pytest tests/web/test_worker.py -v` · Expected: FAIL
- [ ] **Step 3: Implement.** One daemon thread, woken by an `Event`. The Docling converter is built once. Parsing and page rendering both run on this thread (pypdfium2 is not thread-safe). Count questions by wrapping `model.ask`; the stage is `labelling` from the first question, `checking` after `process` returns. `stop()` sets a flag first, then exits the model; once the flag is set the thread writes nothing to the store.
- [ ] **Step 4:** same command · Expected: PASS
- [ ] **Step 5: Commit** `feat: run dashboard jobs one at a time`

### Task 6: API and `ingest serve`

**Files:**
- Create: `src/ingest/web/app.py`, `src/ingest/web/gpu.py`, `src/ingest/web/serve.py`
- Modify: `src/ingest/cli.py`, `pyproject.toml`
- Test: `tests/web/test_app.py`, `tests/web/test_serve.py`

**Interfaces:**
- Consumes: Tasks 3 to 5
- Produces: `create_app(store, worker, reports: Path, port: int, site: Path, dev_origin: str | None = None, gpu=read_gpu) -> FastAPI`
- Produces: `read_gpu(run=subprocess.run) -> dict | None` as `{used_mib, total_mib}`, from `nvidia-smi --query-gpu=memory.used,memory.total --format=csv,noheader,nounits`
- Produces: `ingest serve [--port 8000] [--reports out] [--dev-origin URL]`
- Produces JSON: Job = `{id, name, state, stage, questions, elapsed_seconds, queue_position, status, to_check, model_error, error}`; `GET /api/jobs/{id}` adds `{pages, view}`; State = `{paused, pausing, model, gpu, vision_model: "not used yet"}`; `PUT /api/queue` body `{paused: bool}`; the other routes as in the spec's table. Errors are `{detail: str}`.

Status codes: bad upload 400, too large 413, unknown 404, delete or retry not allowed 409, file removal failed 500, foreign host or origin 403.

- [ ] **Step 1: Write the failing tests** (`TestClient(app, base_url="http://127.0.0.1:8000")`, worker not started)

```python
@pytest.mark.parametrize("data", [b"%PDF-1.7 x", PNG_BYTES, JPEG_BYTES])
def test_upload_queues_a_job(client, data): ...
def test_content_decides_the_type(client):
    assert upload(client, "invoice.pdf", b"MZ not a pdf").status_code == 400
def test_over_50_mb_is_refused(client): ...                          # 413, nothing stored
@pytest.mark.parametrize("name", ["invois — Syarikat é.pdf", "../../x.pdf", "发票.pdf"])
def test_awkward_names_work_and_repeat(client, store, name): ...    # twice: two jobs, name shown as sent without path parts
def test_foreign_host_is_refused(client):
    assert client.get("/api/jobs", headers={"host": "evil.example:8000"}).status_code == 403
@pytest.mark.parametrize("origin", ["http://evil.example", "null", "http://127.0.0.1:9999"])
def test_foreign_origin_cannot_change_anything(client, origin): ...  # POST, PUT, DELETE → 403
def test_no_cross_origin_headers(client): ...
def test_running_job_delete_is_409(client, store): ...
def test_page_number_outside_the_document_is_404(client): ...
def test_state_without_a_gpu_reports_null(client): ...
def test_missing_site_says_how_to_build(client): ...                 # GET / mentions "npm run build"
def test_second_server_on_the_same_folder_is_refused(tmp_path): ...  # before any worker starts
def test_serve_binds_only_to_localhost(tmp_path): ...                # socket address "127.0.0.1"; parser has no --host
```

- [ ] **Step 2:** `uv add fastapi uvicorn python-multipart` and `uv add --dev httpx`. If `TestClient` asks for another package, check its licence first.
- [ ] **Step 3:** `uv run pytest tests/web/test_app.py tests/web/test_serve.py -v` · Expected: FAIL
- [ ] **Step 4: Implement.** `serve`: take a lock file in the jobs folder (`msvcrt.locking`, `fcntl.flock` elsewhere), bind the socket to `127.0.0.1` itself, then `store.recover()`, `worker.start()`, `uvicorn.Server(...).run(sockets=[sock])`, and `worker.stop()` in a `finally`. Static files from `web/out` with `html=True`. `cli.py` imports `ingest.web` only inside the command.
- [ ] **Step 5:** `uv run pytest -m "not slow"` · Expected: PASS
- [ ] **Step 6: Commit** `feat: serve the dashboard API on localhost`

### Task 7: Next.js app, upload and job list

**Files:**
- Create: `web/` (scaffold), `web/lib/api.ts`, `web/app/page.tsx`, `web/components/upload-box.tsx`, `job-list.tsx`, `gpu-panel.tsx`, `web/scripts/next.mjs`
- Modify: `.gitignore` (`node_modules/`, `.next/`)
- Test: `web/components/*.test.tsx`

**Interfaces:**
- Consumes: the JSON of Task 6
- Produces: `lib/api.ts` with types `Job`, `State`, `View`, `Finding`, `Value`, `Report` mirroring the Python JSON, and one function per route

Setup: `create-next-app` (TypeScript, App Router, Tailwind, npm), then `shadcn init`; commit `package-lock.json`. `next.config`: `output: "export"` and `trailingSlash: true`; images unoptimised; in development only, no export and a rewrite of `/api/*` to `http://127.0.0.1:8000` (run the server with `--dev-origin http://localhost:3000`). Remove `next/font` from the scaffold and use system fonts. `scripts/next.mjs` sets `NEXT_TELEMETRY_DISABLED=1` and runs Next; `dev` and `build` go through it. Read the installed Next.js version's static-export documentation before relying on any of this.

- [ ] **Step 1: Scaffold** and check the licences of what was added against the spec's table.
- [ ] **Step 2:** `cd web && npm run build` · Expected: `web/out/index.html` exists
- [ ] **Step 3: Write the failing tests** (Vitest, Testing Library, API mocked)

```
job list shows "2 to check · low_confidence" for a done job
job list shows "Nothing to check · verified" when to_check is 0
queued job shows "Queued (1st)"; running shows the stage, question count and elapsed seconds
failed job and model_error job offer Retry; running job has Delete disabled
dropping three files, one refused: two are uploaded and the refusal's reason is shown
gpu panel: "5.1 of 6 GB"; "memory unknown" when gpu is null; "Vision model: not used yet"
pause button reads "Pause queue", "Pausing after this job" while pausing, "Resume" when paused
there is no control that starts or stops the model
```

- [ ] **Step 4:** `npm test` · Expected: FAIL
- [ ] **Step 5: Implement.** Poll jobs and state every 1.5 s; show "Server not reachable" when a request fails. Delete asks for confirmation. Read shadcn's own component docs for the components used.
- [ ] **Step 6:** `npm test && npm run build` · Expected: PASS
- [ ] **Step 7: Commit** `feat: add the dashboard upload and job list`

### Task 8: Result screen

**Files:**
- Create: `web/app/job/page.tsx`, `web/components/page-viewer.tsx`, `findings.tsx`, `invoice-fields.tsx`
- Test: `web/components/result.test.tsx`

**Interfaces:**
- Consumes: `View`, `Finding`, `Value` (Task 7)

The job id is a query parameter (`/job/?id=…`), because the export is static; `useSearchParams` needs a `Suspense` boundary.

- [ ] **Step 1: Write the failing tests**

```
headline: "2 things to check · name · low_confidence"
three headings with their exact names; the optional PO entry reads "optional, not counted"
choosing a finding on page 2 shows page 2 and draws its boxes, the primary one marked
a highlight is positioned by percentages: x 0.1 → left 10%
choosing a value with no box says its position is not known and draws nothing
outcomes render as "✓ passed", "✗ failed", "? not checked", "not found"
line items are grouped under their section
with model_error: the reason, the raw tables, "not checked" fields, a Retry button, and no "not found"
findings and values are reachable and selectable by keyboard
```

- [ ] **Step 2:** `npm test` · Expected: FAIL
- [ ] **Step 3: Implement.** Page image from `/api/jobs/{id}/pages/{n}.png` with absolutely positioned boxes. Two columns; stacked below 900 px. While the job is queued or running, show its stage and poll.
- [ ] **Step 4:** `npm test && npm run build` · Expected: PASS
- [ ] **Step 5: Look at it.** Run `uv run ingest serve`, upload a generated invoice, and check the screen in a browser in light and dark and at a narrow width.
- [ ] **Step 6: Commit** `feat: show invoice findings beside the page`

### Task 9: Accuracy screen, acceptance and documentation

**Files:**
- Create: `web/app/accuracy/page.tsx`, `web/components/report.test.tsx`
- Modify: `README.md`

- [ ] **Step 1: Write the failing tests**

```
verified_but_wrong shows as "0 of 13 verified", never a bare percentage; "no verified documents" when none
dataset name is shown; generated: "Generated documents: not accuracy on real invoices"
generated false: "Not marked as generated"
the line "These figures measure table reading and statuses, not whether fields such as vendor or PO number are right." is always shown
cells correct and numbers found for all, digital and scan; status counts; seconds per page; errors; a row per case
no reports: how to make one with "ingest evaluate"
```

- [ ] **Step 2:** `npm test` · Expected: FAIL
- [ ] **Step 3: Implement** with plain tables, no chart library. The count behind `verified_but_wrong` comes from the cases: verified ones with `cells_ok < cells`.
- [ ] **Step 4:** `npm test && npm run build && uv run pytest` · Expected: PASS
- [ ] **Step 5: Acceptance**, on this machine, recording each outcome:
  - Generated invoices: findings agree with `ingest parse --type invoice`. One edited to drop the PO number shows it uncounted; one without a date counts it.
  - Three uploads run in turn; `nvidia-smi` shows memory freed after Pause queue and after the queue empties.
  - Ctrl+C mid-job leaves no `llama-server` process; restart shows "interrupted".
  - Browser network panel: no request leaves `127.0.0.1`.
  - Owner's sample invoice (local only): highlights land on the right figures; note any field shown "not found" that is on the page.
  - `git status`: nothing from the invoices.
- [ ] **Step 6: Document** in the README: building (`cd web; npm ci; npm run build`), `uv run ingest serve`, where job files are, the known limits from the spec, the new licences (including libvips LGPL-3.0-or-later and caniuse-lite CC-BY-4.0), and update the status table and roadmap. If the repository has CI by now, add `npm ci && npm test && npm run build`.
- [ ] **Step 7: Commit** `feat: show accuracy reports and document the dashboard`

**Not part of this plan:** editing, marking or export; statements; the vision model; running evaluations from the browser; reading invoice number, date or PO number from ordinary text (see the spec's known limits).
