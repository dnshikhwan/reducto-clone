import * as React from "react";
import { render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import { AccuracyView } from "@/components/accuracy-report";
import type { Report, ReportCase } from "@/lib/api";

function makeVerifiedCases(total: number, wrong: number): ReportCase[] {
  return Array.from({ length: total }, (_, idx) => ({
    id: `inv-${idx + 1}`,
    variant: idx % 2 === 0 ? "digital" : "scan",
    doc_type: "invoice",
    seconds: 1.5,
    pages: 1,
    error: null,
    status: "verified",
    score: {
      cells: 20,
      cells_ok: idx < wrong ? 18 : 20,
      nums: 10,
      nums_found: 10,
    },
  }));
}

function makeReport(overrides: Partial<Report> = {}): Report {
  const cases = makeVerifiedCases(13, 0);
  return {
    dataset: "synth-eval",
    generated: true,
    cases,
    summary: {
      statuses: { verified: 13, unverified: 2, low_confidence: 1 },
      verified_but_wrong: 0,
      cases: 16,
      errors: 1,
      cell_accuracy: 0.965,
      number_recall: 0.98,
      seconds_per_page: 2.35,
      by_variant: {
        digital: {
          statuses: { verified: 7, unverified: 1, low_confidence: 0 },
          verified_but_wrong: 0,
          cases: 8,
          errors: 0,
          cell_accuracy: 1.0,
          number_recall: 1.0,
          seconds_per_page: 0.9,
        },
        scan: {
          statuses: { verified: 6, unverified: 1, low_confidence: 1 },
          verified_but_wrong: 0,
          cases: 8,
          errors: 1,
          cell_accuracy: 0.93,
          number_recall: 0.96,
          seconds_per_page: 3.8,
        },
      },
    },
    ...overrides,
  };
}

describe("Accuracy report screen", () => {
  it('verified_but_wrong shows as "0 of 13 verified", never a bare percentage; "no verified documents" when none', () => {
    const report = makeReport();
    const { rerender } = render(
      <AccuracyView
        reports={[{ name: "eval.json", modified: "2026-11-28T00:00:00Z" }]}
        selectedName="eval.json"
        report={report}
      />
    );
    expect(screen.getByText("0 of 13 verified")).toBeInTheDocument();

    const noneVerified = makeReport({
      cases: [],
      summary: {
        ...report.summary,
        statuses: { verified: 0, unverified: 3, low_confidence: 0 },
        verified_but_wrong: null,
      },
    });
    rerender(
      <AccuracyView
        reports={[{ name: "eval.json", modified: "2026-11-28T00:00:00Z" }]}
        selectedName="eval.json"
        report={noneVerified}
      />
    );
    expect(screen.getByText("no verified documents")).toBeInTheDocument();
  });

  it('dataset name is shown; generated: "Generated documents: not accuracy on real invoices"', () => {
    render(
      <AccuracyView
        reports={[{ name: "eval.json", modified: "2026-11-28T00:00:00Z" }]}
        selectedName="eval.json"
        report={makeReport({ dataset: "synth-eval", generated: true })}
      />
    );
    expect(screen.getByText("synth-eval")).toBeInTheDocument();
    expect(
      screen.getByText("Generated documents: not accuracy on real invoices")
    ).toBeInTheDocument();
  });

  it('generated false: "Not marked as generated"', () => {
    render(
      <AccuracyView
        reports={[{ name: "real.json", modified: "2026-11-28T00:00:00Z" }]}
        selectedName="real.json"
        report={makeReport({ dataset: "real-set", generated: false })}
      />
    );
    expect(screen.getByText("Not marked as generated")).toBeInTheDocument();
  });

  it('the line "These figures measure table reading and statuses, not whether fields such as vendor or PO number are right." is always shown', () => {
    const { rerender } = render(
      <AccuracyView reports={[]} selectedName={null} report={null} />
    );
    expect(
      screen.getByText(
        "These figures measure table reading and statuses, not whether fields such as vendor or PO number are right."
      )
    ).toBeInTheDocument();

    rerender(
      <AccuracyView
        reports={[{ name: "eval.json", modified: "2026-11-28T00:00:00Z" }]}
        selectedName="eval.json"
        report={makeReport()}
      />
    );
    expect(
      screen.getByText(
        "These figures measure table reading and statuses, not whether fields such as vendor or PO number are right."
      )
    ).toBeInTheDocument();
  });

  it("cells correct and numbers found for all, digital and scan; status counts; seconds per page; errors; a row per case", () => {
    render(
      <AccuracyView
        reports={[{ name: "eval.json", modified: "2026-11-28T00:00:00Z" }]}
        selectedName="eval.json"
        report={makeReport()}
      />
    );
    expect(screen.getByText("All documents")).toBeInTheDocument();
    expect(screen.getByText("Digital")).toBeInTheDocument();
    expect(screen.getByText("Scan")).toBeInTheDocument();
    expect(screen.getByText("96.5%")).toBeInTheDocument();
    expect(screen.getByText("93.0%")).toBeInTheDocument();
    expect(
      screen.getByText(/verified: 13 · unverified: 2 · low_confidence: 1/)
    ).toBeInTheDocument();
    expect(screen.getByText("2.35 s")).toBeInTheDocument();
    expect(screen.getByText("inv-1")).toBeInTheDocument();
    expect(screen.getByText("inv-13")).toBeInTheDocument();
  });

  it('no reports: how to make one with "ingest evaluate"', () => {
    render(<AccuracyView reports={[]} selectedName={null} report={null} />);
    expect(screen.getByText(/ingest evaluate/)).toBeInTheDocument();
  });

  it("renders extracted field metrics and per-field table when field_metrics is present", () => {
    const base = makeReport();
    const withFields = makeReport({
      summary: {
        ...base.summary,
        field_metrics: {
          expected: 16,
          predicted: 16,
          correct: 15,
          with_box: 15,
          recall: 0.9375,
          precision: 0.9375,
          f1: 0.9375,
          provenance: 1.0,
          by_field: {
            "document.invoice_number": {
              expected: 8,
              predicted: 8,
              correct: 8,
              with_box: 8,
              recall: 1.0,
              precision: 1.0,
              f1: 1.0,
              provenance: 1.0,
            },
          },
        },
      },
    });
    render(
      <AccuracyView
        reports={[{ name: "multi.json", modified: "2026-12-05T00:00:00Z" }]}
        selectedName="multi.json"
        report={withFields}
      />
    );
    expect(screen.getByText("Extracted fields")).toBeInTheDocument();
    expect(screen.getByText("document.invoice_number")).toBeInTheDocument();
    expect(screen.getByText("8 / 8")).toBeInTheDocument();
  });
});
