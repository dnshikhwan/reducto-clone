import * as React from "react";
import { fireEvent, render, screen } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import { ResultView } from "@/components/invoice-fields";
import type { Job, View } from "@/lib/api";

function makeView(overrides: Partial<View> = {}): View {
  return {
    status: "low_confidence",
    model_error: null,
    to_check: 2,
    findings: {
      not_found: [
        {
          text: "PO number (optional, not counted)",
          detail: "Not found on the invoice",
          optional: true,
          highlights: [],
        },
      ],
      doesnt_add_up: [
        {
          text: "Line 3: quantity × price less discount is not the net amount",
          detail: "stated 810.00, computed 800.00",
          optional: false,
          highlights: [
            { page: 2, x: 0.1, y: 0.2, w: 0.15, h: 0.05, primary: false },
            { page: 2, x: 0.5, y: 0.2, w: 0.2, h: 0.05, primary: true },
          ],
        },
      ],
      couldnt_check: [
        {
          text: "Figure 45.60 could not be checked",
          detail: "Table 2, row 5, column 9 was not confirmed by any sum",
          optional: false,
          highlights: [{ page: 2, x: 0.6, y: 0.4, w: 0.1, h: 0.05, primary: true }],
        },
      ],
    },
    required: [
      {
        id: "document.invoice_number",
        label: "Invoice number",
        text: "EX-001",
        outcome: "not_checked",
        boxes: [{ page: 1, x: 0.1, y: 0.1, w: 0.2, h: 0.05 }],
      },
      {
        id: "document.po_number",
        label: "PO number",
        text: null,
        outcome: "not_found",
        boxes: [],
      },
    ],
    document: [
      {
        id: "document.customer",
        label: "Customer",
        text: "Example Buyer Bhd",
        outcome: "not_checked",
        boxes: [],
      },
    ],
    totals: [
      {
        id: "totals.invoice_total",
        label: "Grand total",
        text: "1235.02",
        outcome: "passed",
        boxes: [{ page: 2, x: 0.7, y: 0.8, w: 0.2, h: 0.05 }],
      },
    ],
    line_items: [
      {
        section: "GOODS",
        values: [
          {
            id: "line_items.0.description",
            label: "Description",
            text: "Widget",
            outcome: "not_checked",
            boxes: [{ page: 1, x: 0.2, y: 0.3, w: 0.3, h: 0.05 }],
          },
          {
            id: "line_items.0.net_amount",
            label: "Net amount",
            text: "181.00",
            outcome: "failed",
            boxes: [{ page: 1, x: 0.6, y: 0.3, w: 0.1, h: 0.05 }],
          },
        ],
      },
      {
        section: "LABOUR",
        values: [
          {
            id: "line_items.1.description",
            label: "Description",
            text: "Installation",
            outcome: "not_checked",
            boxes: [{ page: 2, x: 0.2, y: 0.3, w: 0.3, h: 0.05 }],
          },
        ],
      },
    ],
    charges: [],
    tax_summary: [],
    raw_tables: [],
    ...overrides,
  };
}

function makeJob(viewOverrides: Partial<View> = {}): Job {
  return {
    id: "job123",
    name: "example-invoice.pdf",
    state: "done",
    stage: null,
    questions: 5,
    elapsed_seconds: 15,
    queue_position: null,
    status: "low_confidence",
    to_check: 2,
    model_error: null,
    error: null,
    approval_status: "pending",
    pages: 2,
    view: makeView(viewOverrides),
  };
}

describe("Invoice result screen", () => {
  it('headline: "2 things to check · name · low_confidence"', () => {
    render(<ResultView job={makeJob()} />);
    expect(
      screen.getByRole("heading", {
        name: "2 things to check · example-invoice.pdf · low_confidence",
      })
    ).toBeInTheDocument();
  });

  it('three headings with their exact names; the optional PO entry reads "optional, not counted"', () => {
    render(<ResultView job={makeJob()} />);
    expect(screen.getByRole("heading", { name: "Not found" })).toBeInTheDocument();
    expect(screen.getByRole("heading", { name: "Doesn't add up" })).toBeInTheDocument();
    expect(screen.getByRole("heading", { name: "Couldn't be checked" })).toBeInTheDocument();
    expect(screen.getByText(/PO number \(optional, not counted\)/)).toBeInTheDocument();
  });

  it("choosing a finding on page 2 shows page 2 and draws its boxes, the primary one marked", () => {
    render(<ResultView job={makeJob()} />);
    expect(screen.getByText("Page 1 of 2")).toBeInTheDocument();

    const findingButton = screen.getByRole("button", {
      name: /Line 3: quantity × price less discount is not the net amount/,
    });
    fireEvent.click(findingButton);

    expect(screen.getByText("Page 2 of 2")).toBeInTheDocument();
    const primary = screen.getByTestId("highlight-primary");
    const secondary = screen.getByTestId("highlight-box");
    expect(primary).toHaveAttribute("data-primary", "true");
    expect(secondary).toHaveAttribute("data-primary", "false");
  });

  it("a highlight is positioned by percentages: x 0.1 → left 10%", () => {
    render(<ResultView job={makeJob()} />);
    fireEvent.click(
      screen.getByRole("button", {
        name: /Line 3: quantity × price less discount is not the net amount/,
      })
    );
    const secondary = screen.getByTestId("highlight-box");
    expect(secondary).toHaveStyle({
      left: "10%",
      top: "20%",
      width: "15%",
      height: "5%",
    });
  });

  it("choosing a value with no box says its position is not known and draws nothing", () => {
    render(<ResultView job={makeJob()} />);
    fireEvent.click(screen.getByRole("button", { name: /Example Buyer Bhd/ }));
    expect(screen.getByText(/Position on the page is not known/)).toBeInTheDocument();
    expect(screen.queryByTestId("highlight-primary")).toBeNull();
    expect(screen.queryByTestId("highlight-box")).toBeNull();
  });

  it('outcomes render as "✓ passed", "✗ failed", "? not checked", "not found"', () => {
    render(<ResultView job={makeJob()} />);
    expect(screen.getByText("✓ passed")).toBeInTheDocument();
    expect(screen.getByText("✗ failed")).toBeInTheDocument();
    expect(screen.getAllByText("? not checked").length).toBeGreaterThan(0);
    expect(screen.getByText("not found")).toBeInTheDocument();
  });

  it("line items are grouped under their section", () => {
    render(<ResultView job={makeJob()} />);
    expect(screen.getByRole("heading", { name: "GOODS" })).toBeInTheDocument();
    expect(screen.getByRole("heading", { name: "LABOUR" })).toBeInTheDocument();
  });

  it('with model_error: the reason, the raw tables, "not checked" fields, a Retry button, and no "not found"', () => {
    const onRetry = vi.fn();
    const noModelJob = makeJob({
      status: "unverified",
      model_error: "llama-server is not installed",
      to_check: 1,
      findings: {
        not_found: [],
        doesnt_add_up: [],
        couldnt_check: [
          {
            text: "The model was unavailable",
            detail: "llama-server is not installed",
            optional: false,
            highlights: [],
          },
        ],
      },
      required: [
        {
          id: "document.invoice_number",
          label: "Invoice number",
          text: null,
          outcome: "not_checked",
          boxes: [],
        },
      ],
      document: [],
      totals: [],
      line_items: [],
      raw_tables: [[["Invoice No.", "EX-001"]]],
    });

    render(<ResultView job={noModelJob} onRetry={onRetry} />);
    expect(screen.getAllByText(/llama-server is not installed/).length).toBeGreaterThan(0);
    expect(screen.getByText("EX-001")).toBeInTheDocument();
    expect(screen.getByText("? not checked")).toBeInTheDocument();
    expect(screen.queryByText("not found")).toBeNull();
    const retryBtn = screen.getByRole("button", { name: "Retry" });
    fireEvent.click(retryBtn);
    expect(onRetry).toHaveBeenCalledTimes(1);
  });

  it("findings and values are reachable and selectable by keyboard", () => {
    render(<ResultView job={makeJob()} />);
    const findingBtn = screen.getByRole("button", {
      name: /Line 3: quantity × price less discount is not the net amount/,
    });
    const valueBtn = screen.getByRole("button", { name: /1235\.02/ });
    expect(findingBtn.tagName).toBe("BUTTON");
    expect(valueBtn.tagName).toBe("BUTTON");
    findingBtn.focus();
    expect(document.activeElement).toBe(findingBtn);
  });
});
