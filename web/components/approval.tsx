import * as React from "react";
import { Badge } from "@/components/ui/badge";
import { cn } from "@/lib/utils";
import type { ApprovalStatus } from "@/lib/api";

export const APPROVAL_LABELS: Record<ApprovalStatus, string> = {
  pending: "Pending",
  approved: "Approved",
  rejected: "Rejected",
};

const VARIANTS = {
  pending: "warning",
  approved: "success",
  rejected: "destructive",
} as const;

export function ApprovalBadge({ status }: { status: ApprovalStatus }) {
  return <Badge variant={VARIANTS[status]}>{APPROVAL_LABELS[status]}</Badge>;
}

const PRESSED: Record<ApprovalStatus, string> = {
  pending: "bg-amber-100 text-amber-900 dark:bg-amber-950 dark:text-amber-200",
  approved: "bg-emerald-100 text-emerald-900 dark:bg-emerald-950 dark:text-emerald-200",
  rejected: "bg-red-100 text-red-900 dark:bg-red-950 dark:text-red-200",
};

/** Three buttons, one pressed. `labels` renames them, for use as actions in a table row. */
export function ApprovalControl({
  status,
  onChange,
  disabled = false,
  labels = APPROVAL_LABELS,
  groupLabel = "Approval status",
}: {
  status: ApprovalStatus;
  onChange: (status: ApprovalStatus) => void;
  disabled?: boolean;
  labels?: Record<ApprovalStatus, string>;
  groupLabel?: string;
}) {
  return (
    <div
      role="group"
      aria-label={groupLabel}
      className="inline-flex overflow-hidden rounded-md border border-neutral-300 dark:border-neutral-700"
    >
      {(Object.keys(labels) as ApprovalStatus[]).map((option) => (
        <button
          key={option}
          type="button"
          aria-pressed={status === option}
          disabled={disabled}
          onClick={() => {
            if (option !== status) onChange(option);
          }}
          className={cn(
            "px-2.5 py-1 text-xs font-medium focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-inset focus-visible:ring-neutral-400 disabled:opacity-50",
            status === option ? PRESSED[option] : "hover:bg-neutral-100 dark:hover:bg-neutral-800"
          )}
        >
          {labels[option]}
        </button>
      ))}
    </div>
  );
}
