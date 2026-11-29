"use client";

import * as React from "react";
import { ApprovalBadge } from "@/components/approval";
import { Button } from "@/components/ui/button";
import {
  Table,
  TableBody,
  TableCell,
  TableHead,
  TableHeader,
  TableRow,
} from "@/components/ui/table";
import { deleteJob, retryJob, type Job } from "@/lib/api";

export interface JobListProps {
  jobs: Job[];
  onRefresh?: () => void;
}

function ordinal(n: number): string {
  const s = ["th", "st", "nd", "rd"];
  const v = n % 100;
  return n + (s[(v - 20) % 10] || s[v] || s[0]);
}

const STAGE_NAMES: Record<NonNullable<Job["stage"]>, string> = {
  reading: "Reading page",
  loading_model: "Loading model",
  labelling: "Labelling",
  checking: "Checking",
};

function formatState(job: Job): string {
  if (job.state === "queued") {
    return job.queue_position ? `Queued (${ordinal(job.queue_position)})` : "Queued";
  }
  if (job.state === "running") {
    const parts: string[] = [];
    parts.push(job.stage ? STAGE_NAMES[job.stage] : "Running");
    if (job.questions > 0 || job.stage === "labelling") {
      parts.push(`${job.questions} ${job.questions === 1 ? "question" : "questions"}`);
    }
    if (job.elapsed_seconds !== null) {
      parts.push(`${job.elapsed_seconds} s`);
    }
    return parts.join(", ");
  }
  if (job.state === "failed") {
    return job.error ? `Failed: ${job.error}` : "Failed";
  }
  return "Done";
}

function formatResult(job: Job): string {
  if (job.state !== "done") {
    return "–";
  }
  const checkText =
    job.to_check && job.to_check > 0
      ? `${job.to_check} to check`
      : "Nothing to check";
  return job.status ? `${checkText} · ${job.status}` : checkText;
}

export function JobList({ jobs, onRefresh }: JobListProps) {
  const [error, setError] = React.useState<string | null>(null);

  async function handleRetry(job: Job) {
    setError(null);
    try {
      await retryJob(job.id);
      onRefresh?.();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not retry job");
    }
  }

  async function handleDelete(job: Job) {
    if (typeof window !== "undefined" && typeof window.confirm === "function") {
      if (!window.confirm(`Delete "${job.name}" and its files from this PC?`)) {
        return;
      }
    }
    setError(null);
    try {
      await deleteJob(job.id);
      onRefresh?.();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not delete job");
    }
  }

  if (jobs.length === 0) {
    return (
      <div className="rounded-lg border border-neutral-200 p-8 text-center text-sm text-neutral-500 dark:border-neutral-800">
        No invoices uploaded yet. Drop a PDF, PNG or JPEG above to begin.
      </div>
    );
  }

  return (
    <div className="space-y-2">
      {error && (
        <div role="alert" className="rounded-md border border-red-300 bg-red-50 p-3 text-sm text-red-800 dark:border-red-900 dark:bg-red-950/60 dark:text-red-200">
          {error}
        </div>
      )}
      <div className="rounded-lg border border-neutral-200 bg-white dark:border-neutral-800 dark:bg-neutral-900">
        <Table>
          <TableHeader>
            <TableRow>
              <TableHead>File</TableHead>
              <TableHead>State</TableHead>
              <TableHead>Result</TableHead>
              <TableHead>Approval</TableHead>
              <TableHead className="text-right">Actions</TableHead>
            </TableRow>
          </TableHeader>
          <TableBody>
            {jobs.map((job) => {
              const canRetry =
                job.state === "failed" ||
                (job.state === "done" && job.model_error !== null);
              return (
                <TableRow key={job.id}>
                  <TableCell className="font-medium">
                    <a
                      href={`/job/?id=${encodeURIComponent(job.id)}`}
                      className="underline-offset-4 hover:underline"
                    >
                      {job.name}
                    </a>
                  </TableCell>
                  <TableCell>{formatState(job)}</TableCell>
                  <TableCell>{formatResult(job)}</TableCell>
                  <TableCell>
                    {job.state === "done" ? <ApprovalBadge status={job.approval_status} /> : "–"}
                  </TableCell>
                  <TableCell className="text-right">
                    <div className="inline-flex items-center gap-2">
                      {canRetry && (
                        <Button
                          variant="outline"
                          size="sm"
                          onClick={() => void handleRetry(job)}
                        >
                          Retry
                        </Button>
                      )}
                      <Button
                        variant="ghost"
                        size="sm"
                        disabled={job.state === "running"}
                        onClick={() => void handleDelete(job)}
                      >
                        Delete
                      </Button>
                    </div>
                  </TableCell>
                </TableRow>
              );
            })}
          </TableBody>
        </Table>
      </div>
    </div>
  );
}
