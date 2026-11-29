"use client";

import * as React from "react";
import { Alert, AlertDescription } from "@/components/ui/alert";
import { UploadBox } from "@/components/upload-box";
import { GpuPanel } from "@/components/gpu-panel";
import { JobList } from "@/components/job-list";
import { NavHeader } from "@/components/nav-header";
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
      <NavHeader
        active="upload"
        title="Invoices"
        description="Upload an invoice to see what is not found, does not add up or could not be checked"
      />

      {unreachable && (
        <Alert className="border-amber-300 text-amber-900 dark:border-amber-900 dark:text-amber-200">
          <AlertDescription className="text-current">Server not reachable</AlertDescription>
        </Alert>
      )}

      <div className="grid gap-4 md:grid-cols-[1fr_auto] md:items-start">
        <UploadBox onUploaded={() => void refresh()} />
        <GpuPanel state={state} onStateChange={setState} />
      </div>

      <JobList jobs={jobs} onRefresh={() => void refresh()} />
    </main>
  );
}
