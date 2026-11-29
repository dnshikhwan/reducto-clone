import * as React from "react";
import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { NavHeader } from "./nav-header";
import { JobList } from "./job-list";
import { ResultView } from "./invoice-fields";
import { ExpenseCharts } from "./expense-charts";
import { ExpenseLedger } from "./expense-ledger";
import FinancePage from "@/app/finance/page";
import {
  breakdown,
  categorySpend,
  csvFileName,
  filterItems,
  monthlySeries,
  NO_FILTERS,
  summarize,
  toCsv,
  vendorSpend,
} from "@/lib/finance";
import type { ExpenseItem, ExpenseReport, Job, View } from "@/lib/api";
import * as api from "@/lib/api";

function makeJob(overrides: Partial<Job> = {}): Job {
  return {
    id: "j1",
    name: "inv-a.pdf",
    state: "done",
    stage: null,
    questions: 0,
    elapsed_seconds: 1,
    queue_position: null,
    status: "verified",
    to_check: 0,
    model_error: null,
    error: null,
    approval_status: "pending",
    ...overrides,
  };
}

const EMPTY_VIEW: View = {
  status: "verified",
  model_error: null,
  to_check: 0,
  findings: { not_found: [], doesnt_add_up: [], couldnt_check: [] },
  required: [],
  document: [],
  totals: [],
  line_items: [],
  charges: [],
  tax_summary: [],
  raw_tables: [],
};

describe("Navigation and approval", () => {
  beforeEach(() => {
    vi.restoreAllMocks();
  });

  it("the header links the three screens and marks the active one", () => {
    render(<NavHeader active="finance" title="Expenses" />);
    expect(screen.getByRole("link", { name: "Admin / Upload" })).toHaveAttribute("href", "/");
    expect(screen.getByRole("link", { name: "Accuracy" })).toHaveAttribute("href", "/accuracy/");
    const finance = screen.getByRole("link", { name: "Finance / Expenses" });
    expect(finance).toHaveAttribute("href", "/finance/");
    expect(finance).toHaveAttribute("aria-current", "page");
    expect(screen.getByRole("link", { name: "Accuracy" })).not.toHaveAttribute("aria-current");
  });

  it("the job list shows the approval badge of finished jobs only", () => {
    render(
      <JobList
        jobs={[
          makeJob({ id: "1", approval_status: "approved" }),
          makeJob({ id: "2", approval_status: "rejected" }),
          makeJob({ id: "3", state: "queued", status: null }),
        ]}
      />
    );
    expect(screen.getByText("Approved")).toBeInTheDocument();
    expect(screen.getByText("Rejected")).toBeInTheDocument();
    expect(screen.queryByText("Pending")).toBeNull();
  });

  it("the result screen shows the current decision and reports a new one", () => {
    const decide = vi.fn();
    render(
      <ResultView job={makeJob({ view: EMPTY_VIEW, pages: 1 })} onSetApproval={decide} />
    );
    const group = screen.getByRole("radiogroup", { name: "Approval status" });
    expect(group).toBeInTheDocument();
    expect(screen.getByRole("radio", { name: "Pending" })).toBeChecked();

    // choosing the decision already made is not a new one
    fireEvent.click(screen.getByRole("radio", { name: "Pending" }));
    expect(decide).not.toHaveBeenCalled();
    fireEvent.click(screen.getByRole("radio", { name: "Approved" }));
    expect(decide).toHaveBeenCalledWith("approved");
  });

  it("updateJobApproval sends a PATCH with the new status", async () => {
    const fetchMock = vi
      .spyOn(globalThis, "fetch")
      .mockResolvedValue(new Response(JSON.stringify(makeJob({ approval_status: "rejected" }))));

    const job = await api.updateJobApproval("j 1", "rejected");

    expect(job.approval_status).toBe("rejected");
    await waitFor(() => expect(fetchMock).toHaveBeenCalledTimes(1));
    const [url, init] = fetchMock.mock.calls[0];
    expect(url).toBe("/api/jobs/j%201/approval");
    expect(init?.method).toBe("PATCH");
    expect(JSON.parse(init?.body as string)).toEqual({ approval_status: "rejected" });
  });
});

function expense(overrides: Partial<ExpenseItem> = {}): ExpenseItem {
  return {
    job_id: "a",
    file_name: "a.pdf",
    queued_at: 0,
    verification_status: "verified",
    to_check: 0,
    needs_review: false,
    approval_status: "pending",
    invoice_number: "INV-A",
    vendor: "Acme Sdn Bhd",
    customer: "Buyer",
    po_number: "PO-1",
    invoice_date_raw: "5 Jan 2026",
    invoice_date_iso: "2026-01-05",
    month: "2026-01",
    date_source: "invoice",
    currency: "MYR",
    net_total: 100,
    total_tax: 6,
    invoice_total: 110,
    discounts: 5,
    charges_total: 4,
    categories: [
      { name: "HARDWARE", amount: 100 },
      { name: "Charges", amount: 4 },
    ],
    ...overrides,
  };
}

const A = expense();
const B = expense({
  job_id: "b",
  invoice_number: "INV-B",
  vendor: "Beta Trading",
  po_number: null,
  verification_status: "low_confidence",
  needs_review: true,
  approval_status: "approved",
  invoice_date_iso: "2026-03-20",
  month: "2026-03",
  net_total: 0.2,
  total_tax: null,
  invoice_total: 0.2,
  discounts: null,
  charges_total: null,
  categories: [{ name: "HARDWARE", amount: 0.2 }],
});
const USD = expense({
  job_id: "u",
  invoice_number: "INV-U",
  vendor: "Sliced",
  currency: "USD",
  net_total: 85,
  total_tax: 8.5,
  invoice_total: 93.5,
});

describe("Expense figures", () => {
  it("filters by currency, verification, approval, date range and vendor", () => {
    const all = [A, B, USD];
    const ids = (filters: Partial<typeof NO_FILTERS>) =>
      filterItems(all, "MYR", { ...NO_FILTERS, ...filters }).map((i) => i.job_id);
    expect(ids({})).toEqual(["a", "b"]);
    expect(ids({ verification: "verified" })).toEqual(["a"]);
    expect(ids({ verification: "needs_review" })).toEqual(["b"]);
    expect(ids({ approval: "approved" })).toEqual(["b"]);
    expect(ids({ from: "2026-02-01" })).toEqual(["b"]);
    expect(ids({ to: "2026-01-05" })).toEqual(["a"]);
    expect(ids({ vendor: "beta" })).toEqual(["b"]);
  });

  it("sums without floating point error and counts what needs action", () => {
    const noTotal = expense({ job_id: "n", net_total: null, total_tax: null, invoice_total: null });
    const sum = summarize([expense({ invoice_total: 0.1 }), B, noTotal]);
    expect(sum.totalSpend).toBe(0.3);
    expect(sum.verifiedSpend).toBe(0.1);
    expect(sum.reviewSpend).toBe(0.2);
    expect(sum.count).toBe(3);
    expect(sum.missingTotal).toBe(1);
    expect(sum.averageSpend).toBe(0.15);
    expect(sum.pending).toBe(2);
    expect(sum.needsReview).toBe(1);
  });

  it("splits each month into net, tax and the rest of the grand total, filling empty months", () => {
    expect(monthlySeries([B, A])).toEqual([
      { month: "2026-01", net: 100, tax: 6, other: 4, total: 110 },
      { month: "2026-02", net: 0, tax: 0, other: 0, total: 0 },
      { month: "2026-03", net: 0.2, tax: 0, other: 0, total: 0.2 },
    ]);
  });

  it("groups vendors ignoring case and folds the smallest into one row", () => {
    const vendors = vendorSpend(
      [
        expense({ vendor: "Acme", invoice_total: 50 }),
        expense({ vendor: "ACME", invoice_total: 25 }),
        expense({ vendor: null, invoice_total: 15 }),
        expense({ vendor: "Tiny", invoice_total: 6 }),
        expense({ vendor: "Tinier", invoice_total: 4 }),
      ],
      2
    );
    expect(vendors).toEqual([
      { name: "Acme", amount: 75, share: 0.75 },
      { name: "Unknown vendor", amount: 15, share: 0.15 },
      { name: "2 other vendors", amount: 10, share: 0.1 },
    ]);
  });

  it("adds up categories and the net, tax, charges and discounts parts", () => {
    expect(categorySpend([A, B])).toEqual([
      { name: "HARDWARE", amount: 100.2 },
      { name: "Charges", amount: 4 },
    ]);
    expect(breakdown([A, B])).toEqual({ net: 100.2, tax: 6, charges: 4, discounts: 5 });
  });

  it("writes CSV that a spreadsheet cannot run as a formula", () => {
    const csv = toCsv([
      expense({
        vendor: '=HYPERLINK("x")',
        customer: 'Say "hi", Ltd',
        net_total: -5,
        total_tax: null,
      }),
    ]);
    const [head, row] = csv.trim().split("\r\n");
    expect(head.startsWith("Invoice #,Date,")).toBe(true);
    expect(row).toContain(`"'=HYPERLINK(""x"")"`);
    expect(row).toContain('"Say ""hi"", Ltd"');
    expect(row).toContain(",-5.00,,");
    expect(csvFileName("UNSPECIFIED", new Date(2026, 10, 9))).toBe(
      "expenses-Unknown-2026-11-09.csv"
    );
  });
});

describe("Charts and ledger", () => {
  beforeEach(() => {
    vi.restoreAllMocks();
  });

  it("draws the charts with local SVG, names every bar and offers the months as a table", () => {
    const { container } = render(<ExpenseCharts items={[A, B]} currency="MYR" />);
    for (const name of [
      "Monthly expense trend",
      "Spend by vendor",
      "Spend by category",
      "Net, tax, charges and discounts",
    ]) {
      expect(screen.getByRole("heading", { name })).toBeInTheDocument();
    }
    expect(container.querySelectorAll("svg.recharts-surface").length).toBeGreaterThanOrEqual(4);
    expect(container.querySelector("image, [href^='http']")).toBeNull();
    expect(screen.getByLabelText("Acme Sdn Bhd: MYR 110.00, 99.8% of spend")).toBeInTheDocument();

    fireEvent.click(screen.getByRole("button", { name: "Show as a table" }));
    const row = screen.getByRole("cell", { name: "2026-01" }).closest("tr") as HTMLElement;
    expect(within(row).getAllByRole("cell").map((cell) => cell.textContent)).toEqual([
      "2026-01",
      "MYR 100.00",
      "MYR 6.00",
      "MYR 4.00",
      "MYR 110.00",
    ]);
  });

  it("charts say so when nothing matches", () => {
    render(<ExpenseCharts items={[]} currency="MYR" />);
    expect(screen.getAllByText("Nothing to chart")).toHaveLength(4);
  });

  it("the ledger links to the invoice, approves from the row and searches", () => {
    const decide = vi.fn();
    render(<ExpenseLedger items={[A, B]} currency="MYR" onSetApproval={decide} />);
    expect(screen.getAllByRole("link", { name: "View invoice" })[0]).toHaveAttribute(
      "href",
      "/job/?id=a"
    );
    const row = screen.getByText("INV-A").closest("tr") as HTMLElement;
    fireEvent.click(within(row).getByRole("radio", { name: "Approve" }));
    expect(decide).toHaveBeenCalledWith("a", "approved");
    fireEvent.click(within(row).getByRole("radio", { name: "Reject" }));
    expect(decide).toHaveBeenCalledWith("a", "rejected");

    fireEvent.change(screen.getByRole("searchbox", { name: "Search ledger" }), {
      target: { value: "beta" },
    });
    expect(screen.queryByText("INV-A")).toBeNull();
    expect(screen.getByText("INV-B")).toBeInTheDocument();
  });

  it("Export CSV downloads only the rows the ledger is showing", async () => {
    let blob: Blob | undefined;
    let fileName = "";
    URL.createObjectURL = vi.fn((b: Blob | MediaSource) => {
      blob = b as Blob;
      return "blob:x";
    });
    URL.revokeObjectURL = vi.fn();
    vi.spyOn(HTMLAnchorElement.prototype, "click").mockImplementation(function (
      this: HTMLAnchorElement
    ) {
      fileName = this.download;
    });
    render(<ExpenseLedger items={[A, B]} currency="MYR" onSetApproval={vi.fn()} />);
    fireEvent.change(screen.getByRole("searchbox", { name: "Search ledger" }), {
      target: { value: "INV-B" },
    });
    fireEvent.click(screen.getByRole("button", { name: "Export CSV" }));

    expect(fileName).toMatch(/^expenses-MYR-\d{4}-\d{2}-\d{2}\.csv$/);
    const text = await new Promise<string>((resolve) => {
      const reader = new FileReader();
      reader.onload = () => resolve(reader.result as string);
      reader.readAsText(blob as Blob);
    });
    expect(text).toContain("INV-B");
    expect(text).not.toContain("INV-A");
  });
});

describe("Finance screen", () => {
  const summary = {
    total_spend: 0,
    net_total: 0,
    total_tax: 0,
    missing_total: 0,
    pending: 0,
    needs_review: 0,
  };
  const report: ExpenseReport = {
    currencies: [
      { code: "MYR", count: 2, ...summary },
      { code: "USD", count: 1, ...summary },
    ],
    items: [A, B, USD],
  };

  function serve() {
    return vi.spyOn(globalThis, "fetch").mockImplementation(async (_url, init) => {
      const body =
        init?.method === "PATCH"
          ? makeJob({ id: "a", approval_status: JSON.parse(init.body as string).approval_status })
          : report;
      return new Response(JSON.stringify(body));
    });
  }

  beforeEach(() => {
    vi.restoreAllMocks();
  });

  const kpi = (name: string) => screen.getByRole("group", { name });

  /** Open a shadcn select by its label and take one of its options, by keyboard. */
  function choose(label: string, option: string) {
    fireEvent.keyDown(screen.getByRole("combobox", { name: label }), { key: "Enter" });
    fireEvent.keyDown(screen.getByRole("option", { name: option }), { key: "Enter" });
  }

  it("keeps currencies apart and re-sums when the filters change", async () => {
    serve();
    render(<FinancePage />);
    expect(await screen.findByRole("tab", { name: "MYR (2)" })).toHaveAttribute(
      "aria-selected",
      "true"
    );
    expect(kpi("Total spend")).toHaveTextContent("MYR 110.20");
    expect(screen.queryByText("INV-U")).toBeNull();

    choose("Verification", "Needs review");
    expect(kpi("Total spend")).toHaveTextContent("MYR 0.20");
    expect(kpi("Invoices processed")).toHaveTextContent("1");

    // Radix tabs choose on mouse down
    fireEvent.mouseDown(screen.getByRole("tab", { name: "USD (1)" }));
    choose("Verification", "All");
    expect(kpi("Total spend")).toHaveTextContent("USD 93.50");
    expect(screen.getByText("INV-U")).toBeInTheDocument();
  });

  it("an approval from the ledger updates the pending count", async () => {
    const fetchMock = serve();
    render(<FinancePage />);
    await screen.findByText("INV-A");
    expect(kpi("Action required")).toHaveTextContent("1 pending approval");

    const row = screen.getByText("INV-A").closest("tr") as HTMLElement;
    fireEvent.click(within(row).getByRole("radio", { name: "Approve" }));

    await waitFor(() => expect(kpi("Action required")).toHaveTextContent("0 pending approval"));
    expect(
      fetchMock.mock.calls.some(
        ([url, init]) => url === "/api/jobs/a/approval" && init?.method === "PATCH"
      )
    ).toBe(true);
  });

  it("says what to do when there are no invoices yet", async () => {
    vi.spyOn(globalThis, "fetch").mockResolvedValue(
      new Response(JSON.stringify({ currencies: [], items: [] }))
    );
    render(<FinancePage />);
    expect(await screen.findByText(/No finished invoices yet/)).toBeInTheDocument();
  });
});
