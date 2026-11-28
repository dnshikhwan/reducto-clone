"use client";

import * as React from "react";
import { Badge } from "@/components/ui/badge";
import {
  Table,
  TableBody,
  TableCell,
  TableHead,
  TableHeader,
  TableRow,
} from "@/components/ui/table";
import type { Report, ReportListItem, ReportSummary } from "@/lib/api";

function formatPct(value: number | null | undefined): string {
  if (value === null || value === undefined) return "–";
  return `${(value * 100).toFixed(1)}%`;
}

function formatVerifiedButWrong(report: Report): string {
  const verifiedCases = report.cases.filter(
    (c) => c.error === null && c.status === "verified"
  );
  const totalVerified =
    verifiedCases.length > 0
      ? verifiedCases.length
      : report.summary.statuses?.verified ?? 0;
  if (totalVerified === 0) {
    return "no verified documents";
  }
  const wrongCount =
    verifiedCases.length > 0
      ? verifiedCases.filter((c) => c.score.cells_ok < c.score.cells).length
      : Math.round((report.summary.verified_but_wrong ?? 0) * totalVerified);
  return `${wrongCount} of ${totalVerified} verified`;
}

export interface AccuracyScreenProps {
  reports: ReportListItem[];
  selectedName: string | null;
  report: Report | null;
  onSelectReport?: (name: string) => void;
}

export function AccuracyView({
  reports,
  selectedName,
  report,
  onSelectReport,
}: AccuracyScreenProps) {
  if (reports.length === 0) {
    return (
      <div className="space-y-3 rounded-lg border border-neutral-200 bg-white p-6 text-sm dark:border-neutral-800 dark:bg-neutral-900">
        <p className="font-medium">No accuracy reports found.</p>
        <p className="text-neutral-600 dark:text-neutral-400">
          Generate one from the command line with{" "}
          <code className="rounded bg-neutral-100 px-1.5 py-0.5 font-mono text-xs dark:bg-neutral-800">
            uv run ingest evaluate data/synth --out out/report.json
          </code>
        </p>
        <p className="text-xs text-neutral-500">
          These figures measure table reading and statuses, not whether fields such as vendor or PO number are right.
        </p>
      </div>
    );
  }

  const variants: { key: string; label: string; summary: ReportSummary | undefined }[] =
    report
      ? [
          { key: "all", label: "All documents", summary: report.summary },
          {
            key: "digital",
            label: "Digital",
            summary: report.summary.by_variant?.digital,
          },
          {
            key: "scan",
            label: "Scan",
            summary: report.summary.by_variant?.scan,
          },
        ]
      : [];

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-center gap-2">
        {reports.map((item) => (
          <button
            key={item.name}
            type="button"
            onClick={() => onSelectReport?.(item.name)}
            className={`rounded-md border px-3 py-1.5 text-sm font-medium transition-colors ${
              selectedName === item.name
                ? "border-neutral-900 bg-neutral-900 text-neutral-50 dark:border-neutral-100 dark:bg-neutral-100 dark:text-neutral-900"
                : "border-neutral-300 bg-white hover:bg-neutral-100 dark:border-neutral-700 dark:bg-neutral-900 dark:hover:bg-neutral-800"
            }`}
          >
            {item.name}
          </button>
        ))}
      </div>

      <div className="rounded-md border border-neutral-200 bg-neutral-100 p-3 text-xs text-neutral-700 dark:border-neutral-800 dark:bg-neutral-900 dark:text-neutral-300">
        These figures measure table reading and statuses, not whether fields such as vendor or PO number are right.
      </div>

      {report && (
        <div className="space-y-6">
          <div className="flex flex-wrap items-center justify-between gap-4 rounded-lg border border-neutral-200 bg-white p-4 dark:border-neutral-800 dark:bg-neutral-900">
            <div>
              <div className="text-xs text-neutral-500">Dataset</div>
              <div className="text-base font-semibold">{report.dataset}</div>
            </div>
            <div>
              {report.generated ? (
                <Badge variant="warning">
                  Generated documents: not accuracy on real invoices
                </Badge>
              ) : (
                <Badge variant="secondary">Not marked as generated</Badge>
              )}
            </div>
          </div>

          <div className="grid gap-4 sm:grid-cols-4">
            <div className="rounded-lg border border-neutral-200 bg-white p-4 dark:border-neutral-800 dark:bg-neutral-900">
              <div className="text-xs text-neutral-500">Verified but wrong</div>
              <div className="mt-1 text-lg font-semibold">
                {formatVerifiedButWrong(report)}
              </div>
            </div>
            <div className="rounded-lg border border-neutral-200 bg-white p-4 dark:border-neutral-800 dark:bg-neutral-900">
              <div className="text-xs text-neutral-500">Statuses</div>
              <div className="mt-1 text-sm font-medium">
                verified: {report.summary.statuses?.verified ?? 0} · unverified:{" "}
                {report.summary.statuses?.unverified ?? 0} · low_confidence:{" "}
                {report.summary.statuses?.low_confidence ?? 0}
              </div>
            </div>
            <div className="rounded-lg border border-neutral-200 bg-white p-4 dark:border-neutral-800 dark:bg-neutral-900">
              <div className="text-xs text-neutral-500">Seconds per page</div>
              <div className="mt-1 text-lg font-semibold">
                {report.summary.seconds_per_page !== null &&
                report.summary.seconds_per_page !== undefined
                  ? `${report.summary.seconds_per_page.toFixed(2)} s`
                  : "–"}
              </div>
            </div>
            <div className="rounded-lg border border-neutral-200 bg-white p-4 dark:border-neutral-800 dark:bg-neutral-900">
              <div className="text-xs text-neutral-500">Parse errors</div>
              <div className="mt-1 text-lg font-semibold">
                {report.summary.errors}
              </div>
            </div>
          </div>

          <section className="rounded-lg border border-neutral-200 bg-white p-4 dark:border-neutral-800 dark:bg-neutral-900">
            <h2 className="mb-3 text-sm font-semibold">
              Cells correct and numbers found
            </h2>
            <Table>
              <TableHeader>
                <TableRow>
                  <TableHead>Group</TableHead>
                  <TableHead>Cases</TableHead>
                  <TableHead>Cells correct</TableHead>
                  <TableHead>Numbers found</TableHead>
                </TableRow>
              </TableHeader>
              <TableBody>
                {variants.map(({ key, label, summary }) =>
                  summary ? (
                    <TableRow key={key}>
                      <TableCell className="font-medium">{label}</TableCell>
                      <TableCell>{summary.cases}</TableCell>
                      <TableCell>{formatPct(summary.cell_accuracy)}</TableCell>
                      <TableCell>{formatPct(summary.number_recall)}</TableCell>
                    </TableRow>
                  ) : null
                )}
              </TableBody>
            </Table>
          </section>

          <section className="rounded-lg border border-neutral-200 bg-white p-4 dark:border-neutral-800 dark:bg-neutral-900">
            <h2 className="mb-3 text-sm font-semibold">Cases</h2>
            <Table>
              <TableHeader>
                <TableRow>
                  <TableHead>Case</TableHead>
                  <TableHead>Variant</TableHead>
                  <TableHead>Type</TableHead>
                  <TableHead>Status</TableHead>
                  <TableHead>Cells</TableHead>
                  <TableHead>Numbers</TableHead>
                  <TableHead>Time</TableHead>
                </TableRow>
              </TableHeader>
              <TableBody>
                {report.cases.map((c) => (
                  <TableRow key={c.id}>
                    <TableCell className="font-medium">{c.id}</TableCell>
                    <TableCell>{c.variant}</TableCell>
                    <TableCell>{c.doc_type}</TableCell>
                    <TableCell>
                      {c.error ? `Error: ${c.error}` : c.status ?? "–"}
                    </TableCell>
                    <TableCell>
                      {c.score.cells_ok} / {c.score.cells}
                    </TableCell>
                    <TableCell>
                      {c.score.nums_found} / {c.score.nums}
                    </TableCell>
                    <TableCell>{c.seconds.toFixed(1)} s</TableCell>
                  </TableRow>
                ))}
              </TableBody>
            </Table>
          </section>
        </div>
      )}
    </div>
  );
}
