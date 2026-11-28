"use client";

import * as React from "react";
import { UploadBox } from "@/components/upload-box";
import { GpuPanel } from "@/components/gpu-panel";
import { JobList } from "@/components/job-list";
import { getState, listJobs, type Job, type State } from "@/lib/api";

export default function DashboardPage() {
  const [jobs, setJobs] = React.useState<Job[]>([]);
  const [state, setState] = React.useState<State | null>(null);
  const [unreachable, setUnreachable] = React.useState(false);

  const refresh = React.useCallback(async () => {
    try {
      const [nextJobs, nextState] = await Promise.all([listJobs(), getState()]);
      setJobs(nextJobs);
      setState(nextState);
      setUnreachable(false);
    } catch {
      setUnreachable(true);
    }
  }, []);

  React.useEffect(() => {
    void refresh();
    const timer = setInterval(() => {
      void refresh();
    }, 1500);
    return () => clearInterval(timer);
  }, [refresh]);

  return (
    <main className="mx-auto max-w-5xl space-y-6 p-6">
      <header className="flex flex-wrap items-center justify-between gap-4">
        <div>
          <h1 className="text-xl font-semibold tracking-tight">Invoices</h1>
          <p className="text-sm text-neutral-500 dark:text-neutral-400">
            Upload an invoice to see what is not found, does not add up or could not be checked
          </p>
        </div>
        <a
          href="/accuracy/"
          className="text-sm font-medium underline-offset-4 hover:underline"
        >
          Accuracy →
        </a>
      </header>

      {unreachable && (
        <div
          role="alert"
          className="rounded-md border border-amber-300 bg-amber-50 p-3 text-sm text-amber-900 dark:border-amber-900 dark:bg-amber-950/60 dark:text-amber-200"
        >
          Server not reachable
        </div>
      )}

      <div className="grid gap-4 md:grid-cols-[1fr_auto] md:items-start">
        <UploadBox onUploaded={() => void refresh()} />
        <GpuPanel state={state} onStateChange={setState} />
      </div>

      <JobList jobs={jobs} onRefresh={() => void refresh()} />
    </main>
  );
}
