# Invoice dashboard: design

Date: 2026-11-28
Status: approved by the owner
Amends `2026-11-28-document-ingestion-design.md` (see [Changes to the ingestion design](#changes-to-the-ingestion-design)). Depends on `2026-11-28-invoice-checking-design.md`.

Items marked **(proposed)** are the builder's choices. Change any of them. Where the owner accepted a proposal in discussion, the mark is removed.

## Intent

The owner uploads an invoice to see whether anything is missing: something the supplier left out, or something the reading lost. The dashboard answers that question first, and shows the source page so each finding can be checked by eye.

The project is also meant as a learning and resume piece (from the ingestion design).

## Goals

- Drop in a PDF, PNG or JPEG invoice and get a list of what to check.
- See the source page beside the extracted fields and tables, with each figure's check outcome.
- Say why a result is `unverified` or `low_confidence`.
- Run jobs one at a time, with visible progress.
- Show model and GPU state, and let the owner free the GPU.
- Show the accuracy reports.

## Non-goals

- Editing values, marking invoices as dealt with, or export (agreed: looking only in the first version).
- Statements. Invoices only.
- Accounts, logins, other users, access from other machines, cloud deployment, Electron.
- Using the vision model. The pipeline does not call it yet.
- Cancelling a running job.
- Running an evaluation from the browser.
- Searching or reporting across invoices.

## Anti-goals

The dashboard has failed if:

- a required field or PO number that is absent is not shown as "not found";
- it shows "not found" or a check outcome for something it never actually looked at;
- it makes an unchecked value look checked;
- an invoice, or anything read from it, leaves this machine or enters git.

## Constraints

- Free and local only. Every new dependency's licence is listed below.
- The server binds to `127.0.0.1` only. One user, no login.
- GTX 1060 6 GB: one model at a time (Qwen about 5.1 to 5.3 GB). An invoice takes about 80 s, so jobs queue.
- Python 3.12, Windows 11.
- **Building starts only after issue #25** (standard form and command wiring) is merged.

## Approaches

### Frontend

| Approach | Trade-off |
|---|---|
| React app | Easiest to keep findings, tables and page highlights in step; widely recognised. Needs Node.js and a build step |
| htmx with server templates | Almost all Python. Highlighting needs hand-written JavaScript |
| Plain HTML and JavaScript | Nothing added; gets hard to maintain |

The builder recommended React with Vite. **The owner chose Next.js with shadcn components**, which is React with a different build tool.

### Serving Next.js (proposed)

| Approach | Trade-off |
|---|---|
| **Static export served by FastAPI (chosen)** | One process, one address; Node.js needed only to build. No server-side Next features, which this app does not need |
| Next.js server beside FastAPI | All Next features, but two processes and a second open port |

### Running jobs (proposed)

| Approach | Trade-off |
|---|---|
| **One worker thread inside the server (chosen)** | Simple, and can keep the model loaded between jobs. A crash in parsing can take the server down |
| Separate worker process | Isolates crashes; needs process supervision |
| Run `ingest parse` per job | Reuses the command, but reloads Docling and the model every time and gives little progress |

## Required fields and findings

Every invoice must have the first four. Only some of the owner's invoices carry a PO number, so a missing one is shown but **not counted**.

| Field | Standard form |
|---|---|
| Invoice number | `document.invoice_number` |
| Invoice date | `document.invoice_date` |
| Vendor | `document.vendor` |
| Grand total | `totals.invoice_total` (not the balance due after a deposit) |
| PO number (optional) | `document.po_number` |

The result view groups findings under three headings:

| Heading | Contains |
|---|---|
| **Not found** | Each required field that is empty, and the PO number when empty, marked "optional, not counted" |
| **Doesn't add up** | Each failed check, including unreadable values |
| **Couldn't be checked** | Each check that could not run, and each figure in `unconfirmed` |

- Each problem is listed once **(proposed)**. A figure in a failed check is not repeated under "Couldn't be checked", and a figure already covered by a check that could not run is not listed again as unconfirmed. A figure's outcome is **failed** if any check using it failed, otherwise **passed** only if a passing check used it and it is not in `unconfirmed`, otherwise **not checked**. Names, dates and reference numbers are therefore always "not checked".
- A result that is not `verified` never reads "Nothing to check": if no finding explains the status, one is added under "Couldn't be checked".
- A blank field may mean the supplier left it out or the reader missed it. The wording is "not found", and the owner checks the page.
- Completeness is **separate** from the status. `verified`, `unverified` and `low_confidence` are about sums only, so a `verified` invoice can still lack an invoice date or a PO number. The job list shows both.
- Names, dates and reference numbers are not checked by any sum. These five values are always listed so they can be glanced over.
- If the model was unavailable, or the file could not be read, the required fields show **"not checked"**, never "not found".

## Screens

### Upload and job list

```
Upload [ drop PDF / PNG / JPEG here ]        GPU: Qwen loaded · 5.1 of 6 GB  [Pause queue]

File          State                          Result
inv-a.pdf     Done                           2 to check · low_confidence
inv-b.pdf     Labelling, 3 questions, 40 s   –
inv-c.png     Queued (1st)                   –
                                                                      Accuracy →
```

- Several files may be dropped at once; each becomes a job.
- "N to check" is the number of entries under the three headings, **leaving out a missing PO number**. At zero it reads "Nothing to check".
- A job can be deleted, which removes its files and results. A running job cannot.
- A failed job, or one that ran without the model, has **Retry**.

### Result

```
2 things to check · example-invoice.pdf · low_confidence
1 doesn't add up · 1 couldn't be checked

+---------------------+  NOT FOUND
|  source page        |    PO number (optional)
|                     |  DOESN'T ADD UP
|   3  50.00 [160.00] |    Line 2: 3 × 50.00 = 150.00, read 160.00
|                     |  COULDN'T BE CHECKED
|            10.00    |    Line 3 amount 10.00: no quantity or price
|  page 1 of 1  < >   |  Required fields · Line items · Totals · Charges · Tax summary
+---------------------+
```

- Choosing a finding or a value highlights its place on the page, turning to that page.
- A finding that involves several figures (quantity, price, net) highlights all of them, with the stated result emphasised. The dashboard does not claim to know which one is wrong.
- Each figure carries **passed**, **failed** or **not checked**, shown with a symbol and a word as well as colour.
- Each check is worded in plain English, with the pipeline's `detail` under it.
- Line items are grouped by section. All standard-form fields are shown, including due date, currency and customer.
- A value with no known position says so and highlights nothing. A "not found" field never has one.
- Without the model, the view shows the tables Docling read and the reason, with **Retry**.
- Below 900 px wide, the page and the details stack **(proposed)**.

### Accuracy

Read-only. Lists the reports written by `ingest evaluate` and shows, for the chosen one:

- cells correct and numbers found, for all documents and by digital and scan;
- how many documents got each status;
- `verified_but_wrong`, always with its count ("0 of 13 verified"), never a bare percentage;
- seconds per page, parse errors, and a row per case.

It says plainly what was measured: the dataset's name and whether its documents were generated. Generated results carry the warning that they are not accuracy on real invoices. It also states that these figures measure table reading and statuses, **not** whether invoice fields such as vendor or PO number are right.

## Queue and model

- One job runs at a time, oldest first.
- Stages shown: queued → reading the page (Docling, CPU) → loading the model → labelling (with a count of questions answered) → checking → done. Elapsed time is shown; no percentage or time estimate **(proposed)**.
- The model loads when a job needs it, stays loaded while the queue has jobs, and unloads when the queue is empty.
- There are **no start or stop buttons**.
- **Pause queue** stops new jobs from starting and unloads the model. If a job is running, it finishes first and the button reads "Pausing after this job" **(proposed)**. Uploads are still accepted while paused. **Resume** continues. The paused state survives a restart **(proposed)**.
- The GPU panel shows model state (not loaded, loading, loaded) and the card's used and total memory from `nvidia-smi`. If `nvidia-smi` fails, memory shows as unknown. The vision model is shown as "not used yet".

## How it is built (proposed)

```
browser ── HTTP on 127.0.0.1 ──> FastAPI ──> SQLite job records
                                    │
                                    └─> worker thread ─> Docling ─> LocalModel ─> process_invoice
                                                     └─> files under INGEST_HOME\jobs
```

- `uv run ingest serve` starts everything on `http://127.0.0.1:8000`. `--port` may change the port. There is **no option to change the address**.
- A second server on the same machine and data folder refuses to start, before it starts a worker. Two workers would load two models.
- Python code in `src/ingest/web/`; the Next.js app in `web/`. The built site is `web/out/`, not committed. If it is missing, the server says how to build it.
- The server computes the findings, the outcome of each figure and the highlight boxes. The browser only displays them, so the rules are tested with `pytest`.
- The browser asks for the job list and state every second or two. No websockets.

### API

| Request | Does |
|---|---|
| `POST /api/jobs` | Upload one file, create a job |
| `GET /api/jobs`, `GET /api/jobs/{id}` | List jobs; one job with its result view |
| `GET /api/jobs/{id}/pages/{n}.png` | A rendered source page |
| `DELETE /api/jobs/{id}` | Delete; refused while running |
| `POST /api/jobs/{id}/retry` | Queue it again |
| `GET /api/state` | Queue paused, model state, GPU memory |
| `PUT /api/queue` | Pause or resume |
| `GET /api/reports`, `GET /api/reports/{name}` | Accuracy reports |

Reports are read from the folder given by `ingest serve --reports`, default `out`.

### Storage

```
%LOCALAPPDATA%\ingest\jobs\        (INGEST_HOME\jobs when set)
  jobs.db
  <job id>\source.<pdf|png|jpg>
  <job id>\pages\<n>.png
  <job id>\result.json
```

This is outside the repository. The uploaded name is stored only as text in the database and is never used as a path. Files stay until the owner deletes the job.

### Failures

| What happens | Result |
|---|---|
| Not a PDF, PNG or JPEG (judged by content), or over 50 MB | Upload refused with the reason |
| Docling cannot read the file | Job `failed` with the reason |
| Model missing, does not start, or dies | Job done, `unverified`, with the reason and the Docling tables; fields "not checked". The next job tries a fresh model |
| Any other error in a job | Job `failed`; the queue carries on |
| Server stopped during a job | On the next start that job is `failed` ("interrupted"), with Retry |

### Safety

Binding to localhost does not stop a web page open in the same browser from sending requests to it. So the server:

- accepts only `Host` values of `127.0.0.1` or `localhost` with its own port;
- refuses requests that change anything unless their `Origin`, when present, is its own;
- sends no cross-origin permission headers.

The browser app loads nothing from the internet: no CDN, no web fonts, no analytics. Next.js build telemetry is turned off. Unoptimised images, system fonts.

## Changes needed in the pipeline

The standard form as first planned for #25 cannot drive the result view. The result view needs the following. Part of it is being built in the invoice checking issues; the dashboard plan adds the rest, after #25.

1. **Cell positions.** `parse.py` keeps only each table's box. Each cell's box is needed too (Docling provides one per cell, and it may be empty). The dashboard draws it as fractions of the page measured from the top left. Issue #22 is keeping each value's page and box; the dashboard plan adds only what that leaves out.
2. **Check-to-figure links (built in #24, the owner's decision).** A `CheckResult` names a row and column but no table. Each invoice check lists every cell and figure it used, and each unconfirmed figure its cell. The dashboard plan only consumes these.
3. **Value sources.** The output needs, for each value in the standard form, the cell it was copied from. Issue #22 is keeping each copied value's page, box and table, row and column. Vendor and customer come from page text, so their box is that of the text block holding the phrase.
4. **Required fields.** The check above: four required fields and the optional PO number.
5. **Progress.** The worker must know how many model questions have been answered. Counting calls to `ask` is enough.
6. **Report description.** `evaluate` records the dataset's name and whether `truth.json` marks it as generated; `make-dataset` adds that mark.

Existing JSON keys keep their meaning; additions are new keys. Statement checking does not change.

Issues #22 to #25 had not been merged when this was written, so the plan begins by comparing this list with what was actually merged, and does not build anything twice.

## Changes to the ingestion design

The ingestion design lists "A web interface, user accounts, or cloud deployment" as a non-goal. **A local, single-user web interface is now a goal.** User accounts and cloud deployment remain non-goals.

Its plan for "a FastAPI service where the caller submits a job and polls for the result", with job records in SQLite, is carried out by this design.

Its required fields for invoices ("invoice number, date, supplier, grand total") were dropped by the revised invoice checking. They return here with an optional PO number added, as a completeness list that does not change the status.

## New dependencies

| Package | Licence |
|---|---|
| FastAPI, Pydantic | MIT |
| Starlette, Uvicorn | BSD-3-Clause |
| python-multipart | Apache-2.0 |
| httpx (tests only) | BSD-3-Clause |
| Next.js, React, shadcn, Tailwind CSS, Radix UI or Base UI, clsx, tailwind-merge, tw-animate-css | MIT |
| lucide-react | ISC |
| class-variance-authority, TypeScript | Apache-2.0 |
| Vitest, Testing Library, jsdom (tests only) | MIT |

Two things come with Next.js that are not permissive in the same way:

- `sharp`, an optional image library, installs `libvips` under **LGPL-3.0-or-later**. Image optimisation is off, so it is not used, and nothing is redistributed.
- `caniuse-lite` is data under **CC-BY-4.0** (attribution).

Only direct packages and these two were checked, not the whole dependency tree. Node.js 20.9 or later is needed to build.

## How we will know it works

- Uploading the generated invoices gives a finding list that matches what `ingest parse --type invoice` reports.
- A generated invoice without a PO number shows "PO number: not found" and does not add to "things to check"; one without an invoice date does.
- Changing one figure in a test invoice puts it under "Doesn't add up" and highlights it.
- Several uploads run one after another; Pause queue frees the GPU memory.
- Requests with a foreign `Host` or `Origin` are refused.
- The browser makes no request outside `127.0.0.1`.
- The owner's sample invoice, checked by eye on this machine: highlights land on the right figures.
- Automated tests need no GPU and use invented data.

## Known limits

- **"Not found" may often be the reader's fault.** The invoice design reads invoice number, date and PO number only from a table of document details. When a supplier prints them as ordinary text, they will show as "not found" although they are on the page. Vendor reading is untested. How often this happens is unknown until real invoices are tried.
- A wrong name, date or PO number that was read looks normal.
- The limits of the sum checks apply (errors that cancel, changes within tolerance).
- Running `ingest parse` or a hand-started `llama-server` at the same time can exhaust the GPU. The job then comes out as "model unavailable".
- If the server is force-killed, `llama-server` may be left running and holding GPU memory.
- Accuracy reports do not measure invoice field accuracy.

## To confirm while building

- Cell boxes line up with the rendered page for digital PDFs, scans, rotated pages and phone photos with an orientation tag.
- The current Next.js and shadcn versions support a static export as assumed.

## Left to the builder

Module layout inside the folders above, database columns, visual styling within shadcn, exact wording of messages, page image resolution, and test structure.
