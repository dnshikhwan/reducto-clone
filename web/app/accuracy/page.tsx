"use client";

import * as React from "react";
import { AccuracyView } from "@/components/accuracy-report";
import {
  getReport,
  listReports,
  type Report,
  type ReportListItem,
} from "@/lib/api";

export default function AccuracyPage() {
  const [reports, setReports] = React.useState<ReportListItem[]>([]);
  const [selectedName, setSelectedName] = React.useState<string | null>(null);
  const [report, setReport] = React.useState<Report | null>(null);
  const [error, setError] = React.useState<string | null>(null);

  React.useEffect(() => {
    async function init() {
      try {
        const items = await listReports();
        setReports(items);
        if (items.length > 0) {
          setSelectedName(items[0].name);
          const first = await getReport(items[0].name);
          setReport(first);
        }
      } catch (err) {
        setError(err instanceof Error ? err.message : "Server not reachable");
      }
    }
    void init();
  }, []);

  async function handleSelect(name: string) {
    setSelectedName(name);
    try {
      const data = await getReport(name);
      setReport(data);
      setError(null);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not load report");
    }
  }

  return (
    <main className="mx-auto max-w-5xl space-y-6 p-6">
      <header className="flex flex-wrap items-center justify-between gap-4">
        <div>
          <nav className="mb-1">
            <a
              href="/"
              className="text-sm font-medium underline-offset-4 hover:underline"
            >
              ← Back to invoices
            </a>
          </nav>
          <h1 className="text-xl font-semibold tracking-tight">
            Accuracy reports
          </h1>
        </div>
      </header>

      {error && (
        <div
          role="alert"
          className="rounded-md border border-red-300 bg-red-50 p-3 text-sm text-red-800 dark:border-red-900 dark:bg-red-950/60 dark:text-red-200"
        >
          {error}
        </div>
      )}

      <AccuracyView
        reports={reports}
        selectedName={selectedName}
        report={report}
        onSelectReport={(name) => void handleSelect(name)}
      />
    </main>
  );
}
