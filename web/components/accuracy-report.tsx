"use client";

import * as React from "react";
import { Alert, AlertDescription } from "@/components/ui/alert";
import { Badge } from "@/components/ui/badge";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Tabs, TabsContent, TabsList, TabsTrigger } from "@/components/ui/tabs";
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

const CAVEAT =
  "These figures measure table reading and statuses, not whether fields such as vendor or PO number are right.";

function Stat({ label, children }: { label: string; children: React.ReactNode }) {
  return (
    <Card className="gap-1 p-4">
      <div className="text-xs text-muted-foreground">{label}</div>
      {children}
    </Card>
  );
}

function Section({ title, children }: { title: string; children: React.ReactNode }) {
  return (
    <Card className="gap-3 py-4">
      <CardHeader className="px-4">
        <CardTitle className="text-sm">
          <h2>{title}</h2>
        </CardTitle>
      </CardHeader>
      <CardContent className="px-4">{children}</CardContent>
    </Card>
  );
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
      <Card className="gap-3 p-6 text-sm">
        <p className="font-medium">No accuracy reports found.</p>
        <p className="text-muted-foreground">
          Generate one from the command line with{" "}
          <code className="rounded bg-muted px-1.5 py-0.5 font-mono text-xs">
            uv run ingest evaluate data/synth --out out/report.json
          </code>
        </p>
        <p className="text-xs text-muted-foreground">{CAVEAT}</p>
      </Card>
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
    <Tabs value={selectedName ?? ""} onValueChange={(name) => onSelectReport?.(name)} className="gap-6">
      <TabsList aria-label="Report" className="h-auto flex-wrap">
        {reports.map((item) => (
          <TabsTrigger key={item.name} value={item.name}>
            {item.name}
          </TabsTrigger>
        ))}
      </TabsList>

      <Alert role="note">
        <AlertDescription>{CAVEAT}</AlertDescription>
      </Alert>

      {report && (
        <TabsContent value={selectedName ?? ""} className="space-y-6">
          <Card className="flex-row flex-wrap items-center justify-between gap-4 p-4">
            <div>
              <div className="text-xs text-muted-foreground">Dataset</div>
              <div className="text-base font-semibold">{report.dataset}</div>
            </div>
            <div>
              {report.generated ? (
                <Badge variant="warning">Generated documents: not accuracy on real invoices</Badge>
              ) : (
                <Badge variant="secondary">Not marked as generated</Badge>
              )}
            </div>
          </Card>

          <div className="grid gap-4 sm:grid-cols-4">
            <Stat label="Verified but wrong">
              <div className="text-lg font-semibold">{formatVerifiedButWrong(report)}</div>
            </Stat>
            <Stat label="Statuses">
              <div className="text-sm font-medium">
                verified: {report.summary.statuses?.verified ?? 0} · unverified:{" "}
                {report.summary.statuses?.unverified ?? 0} · low_confidence:{" "}
                {report.summary.statuses?.low_confidence ?? 0}
              </div>
            </Stat>
            <Stat label="Seconds per page">
              <div className="text-lg font-semibold">
                {report.summary.seconds_per_page !== null &&
                report.summary.seconds_per_page !== undefined
                  ? `${report.summary.seconds_per_page.toFixed(2)} s`
                  : "–"}
              </div>
            </Stat>
            <Stat label="Parse errors">
              <div className="text-lg font-semibold">{report.summary.errors}</div>
            </Stat>
          </div>

          <Section title="Cells correct and numbers found">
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
          </Section>

          {report.summary.field_metrics && (
            <Section title="Extracted fields">
              <div className="mb-4 grid gap-3 sm:grid-cols-4">
                <Stat label="Field recall">
                  <div className="text-lg font-semibold">
                    {formatPct(report.summary.field_metrics.recall)}
                  </div>
                </Stat>
                <Stat label="Field precision">
                  <div className="text-lg font-semibold">
                    {formatPct(report.summary.field_metrics.precision)}
                  </div>
                </Stat>
                <Stat label="Field F1">
                  <div className="text-lg font-semibold">
                    {formatPct(report.summary.field_metrics.f1)}
                  </div>
                </Stat>
                <Stat label="Box provenance">
                  <div className="text-lg font-semibold">
                    {formatPct(report.summary.field_metrics.provenance)}
                  </div>
                </Stat>
              </div>
              <Table>
                <TableHeader>
                  <TableRow>
                    <TableHead>Field</TableHead>
                    <TableHead>Correct</TableHead>
                    <TableHead>Recall</TableHead>
                    <TableHead>Precision</TableHead>
                    <TableHead>F1</TableHead>
                    <TableHead>Provenance</TableHead>
                  </TableRow>
                </TableHeader>
                <TableBody>
                  {Object.entries(report.summary.field_metrics.by_field).map(
                    ([fieldId, metrics]) => (
                      <TableRow key={fieldId}>
                        <TableCell className="font-medium">{fieldId}</TableCell>
                        <TableCell>
                          {metrics.correct} / {metrics.expected}
                        </TableCell>
                        <TableCell>{formatPct(metrics.recall)}</TableCell>
                        <TableCell>{formatPct(metrics.precision)}</TableCell>
                        <TableCell>{formatPct(metrics.f1)}</TableCell>
                        <TableCell>{formatPct(metrics.provenance)}</TableCell>
                      </TableRow>
                    )
                  )}
                </TableBody>
              </Table>
            </Section>
          )}

          <Section title="Cases">
            <Table>
              <TableHeader>
                <TableRow>
                  <TableHead>Case</TableHead>
                  <TableHead>Variant</TableHead>
                  <TableHead>Type</TableHead>
                  <TableHead>Status</TableHead>
                  <TableHead>Cells</TableHead>
                  <TableHead>Numbers</TableHead>
                  {report.summary.field_metrics && <TableHead>Fields</TableHead>}
                  <TableHead>Time</TableHead>
                </TableRow>
              </TableHeader>
              <TableBody>
                {report.cases.map((c) => (
                  <TableRow key={c.id}>
                    <TableCell className="font-medium">{c.id}</TableCell>
                    <TableCell>{c.variant}</TableCell>
                    <TableCell>{c.doc_type}</TableCell>
                    <TableCell className="whitespace-normal">
                      {c.error ? `Error: ${c.error}` : c.status ?? "–"}
                    </TableCell>
                    <TableCell>
                      {c.score.cells_ok} / {c.score.cells}
                    </TableCell>
                    <TableCell>
                      {c.score.nums_found} / {c.score.nums}
                    </TableCell>
                    {report.summary.field_metrics && (
                      <TableCell>
                        {c.field_score
                          ? `${c.field_score.correct} / ${c.field_score.expected}`
                          : "–"}
                      </TableCell>
                    )}
                    <TableCell>{c.seconds.toFixed(1)} s</TableCell>
                  </TableRow>
                ))}
              </TableBody>
            </Table>
          </Section>
        </TabsContent>
      )}
    </Tabs>
  );
}
