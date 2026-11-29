"use client";

import * as React from "react";
import { Suspense } from "react";
import { useSearchParams } from "next/navigation";
import { ResultView } from "@/components/invoice-fields";
import { NavHeader } from "@/components/nav-header";
import { getJob, retryJob, updateJobApproval, type ApprovalStatus, type Job } from "@/lib/api";

function JobScreenInner() {
  const searchParams = useSearchParams();
  const jobId = searchParams.get("id");
  const [job, setJob] = React.useState<Job | null>(null);
  const [error, setError] = React.useState<string | null>(null);
  const [saving, setSaving] = React.useState(false);

  const loadJob = React.useCallback(async () => {
    if (!jobId) return;
    try {
      const data = await getJob(jobId);
      setJob(data);
      setError(null);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Server not reachable");
    }
  }, [jobId]);

  React.useEffect(() => {
    void loadJob();
  }, [loadJob]);

  React.useEffect(() => {
    if (!job || (job.state !== "queued" && job.state !== "running")) return;
    const timer = setInterval(() => {
      void loadJob();
    }, 1500);
    return () => clearInterval(timer);
  }, [job, loadJob]);

  async function handleRetry() {
    if (!job) return;
    const updated = await retryJob(job.id);
    setJob(updated);
    void loadJob();
  }

  async function handleApproval(status: ApprovalStatus) {
    if (!job) return;
    setSaving(true);
    try {
      const updated = await updateJobApproval(job.id, status);
      // the reply has no pages or view, so keep the ones already shown
      setJob((current) => current && { ...current, approval_status: updated.approval_status });
      setError(null);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not save the decision");
    } finally {
      setSaving(false);
    }
  }

  return (
    <main className="mx-auto max-w-6xl space-y-6 p-6">
      <NavHeader />
      {error && (
        <div
          role="alert"
          className="rounded-md border border-red-300 bg-red-50 p-3 text-sm text-red-800 dark:border-red-900 dark:bg-red-950/60 dark:text-red-200"
        >
          {error}
        </div>
      )}
      {!jobId ? (
        <p className="text-sm text-neutral-500">No job ID specified.</p>
      ) : !job ? (
        <p className="text-sm text-neutral-500">Loading job…</p>
      ) : (
        <ResultView
          job={job}
          onRetry={() => void handleRetry()}
          onSetApproval={(status) => void handleApproval(status)}
          savingApproval={saving}
        />
      )}
    </main>
  );
}

export default function JobPage() {
  return (
    <Suspense fallback={<main className="p-6 text-sm">Loading…</main>}>
      <JobScreenInner />
    </Suspense>
  );
}
