"use client";

import * as React from "react";
import { ApprovalBadge } from "@/components/approval";
import { Alert, AlertDescription } from "@/components/ui/alert";
import {
  AlertDialog,
  AlertDialogAction,
  AlertDialogCancel,
  AlertDialogContent,
  AlertDialogDescription,
  AlertDialogFooter,
  AlertDialogHeader,
  AlertDialogTitle,
  AlertDialogTrigger,
} from "@/components/ui/alert-dialog";
import { Button } from "@/components/ui/button";
import { Card } from "@/components/ui/card";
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
      <Card className="p-8 text-center text-sm text-muted-foreground">
        No invoices uploaded yet. Drop a PDF, PNG or JPEG above to begin.
      </Card>
    );
  }

  return (
    <div className="space-y-2">
      {error && (
        <Alert variant="destructive">
          <AlertDescription>{error}</AlertDescription>
        </Alert>
      )}
      <Card className="gap-0 overflow-hidden py-0">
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
                  <TableCell className="font-medium whitespace-normal">
                    <Button asChild variant="link" size="sm" className="h-auto px-0 text-left break-all whitespace-normal">
                      <a href={`/job/?id=${encodeURIComponent(job.id)}`}>{job.name}</a>
                    </Button>
                  </TableCell>
                  <TableCell className="whitespace-normal">{formatState(job)}</TableCell>
                  <TableCell className="whitespace-normal">{formatResult(job)}</TableCell>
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
                      <AlertDialog>
                        <AlertDialogTrigger asChild>
                          <Button variant="ghost" size="sm" disabled={job.state === "running"}>
                            Delete
                          </Button>
                        </AlertDialogTrigger>
                        <AlertDialogContent>
                          <AlertDialogHeader>
                            <AlertDialogTitle>Delete &quot;{job.name}&quot;?</AlertDialogTitle>
                            <AlertDialogDescription>
                              The invoice and its files are removed from this PC.
                            </AlertDialogDescription>
                          </AlertDialogHeader>
                          <AlertDialogFooter>
                            <AlertDialogCancel>Cancel</AlertDialogCancel>
                            <AlertDialogAction
                              variant="destructive"
                              onClick={() => void handleDelete(job)}
                            >
                              Delete invoice
                            </AlertDialogAction>
                          </AlertDialogFooter>
                        </AlertDialogContent>
                      </AlertDialog>
                    </div>
                  </TableCell>
                </TableRow>
              );
            })}
          </TableBody>
        </Table>
      </Card>
    </div>
  );
}
